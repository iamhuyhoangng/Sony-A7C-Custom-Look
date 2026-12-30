#!/usr/bin/env python3
import sys
sys.dont_write_bytecode=True
import json, os, subprocess, tempfile, time
from pathlib import Path
ROOT=Path("<extracted>")
S8=ROOT/"s8_integration"; ST=S8/"staging_integrated"
for p in (str(S8),str(ST)): sys.path.insert(0,p)
from shot_store import ShotStore
from portable_lock import LockLostError, ConcurrentWriteError
R={}
tmp=Path(tempfile.mkdtemp(prefix="b7_probe_"))
env={**os.environ,"PYTHONPATH":os.pathsep.join([str(S8),str(ST)]),"PYTHONDONTWRITEBYTECODE":"1"}

# 1 exact rotation multiprocess (independent re-implementation of Muse repro)
store=tmp/"store"; sid="SHOT_B7_0001"
ShotStore(store).capture(sid,"IMG_0001.JPG",b"\xff\xd8\xff\xe0dummy\xff\xd9",{"look_id":"CLEAR"},protect=False)
ready,go,res=tmp/"ready",tmp/"go",tmp/"p1.json"
p1code=f'''
import json,time
from pathlib import Path
from portable_lock import LockLostError,ConcurrentWriteError
from shot_store import ShotStore
ready,go,out=Path({str(ready)!r}),Path({str(go)!r}),Path({str(res)!r})
def hook(step):
    if step=="protect_tmp_written":
        ready.write_text("READY")
        t=time.monotonic()+15
        while not go.exists():
            if time.monotonic()>t: raise TimeoutError("go")
            time.sleep(0.02)
try:
    m=ShotStore(Path({str(store)!r}),hook=hook).set_protect({sid!r},True)
    out.write_text(json.dumps({{"outcome":"COMMITTED","protect":m["protect"],"epoch":m["protect_epoch"]}}))
except (LockLostError,ConcurrentWriteError) as e:
    out.write_text(json.dumps({{"outcome":"ABORTED","exc":type(e).__name__}}))
'''
p1=subprocess.Popen([sys.executable,"-c",p1code],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env)
try:
    t=time.monotonic()+15
    while not ready.exists():
        if p1.poll() is not None: raise RuntimeError(p1.communicate())
        if time.monotonic()>t: raise TimeoutError("ready")
        time.sleep(0.02)
    os.replace(store/".store.lock", store/".store.lock.rotated")
    p2=subprocess.run([sys.executable,"-c",
      f"import json;from pathlib import Path;from shot_store import ShotStore;"
      f"m=ShotStore(Path({str(store)!r})).set_protect({sid!r},False);"
      f"print(json.dumps({{'protect':m['protect'],'epoch':m['protect_epoch']}}))"],
      capture_output=True,text=True,timeout=15,env=env)
    go.write_text("GO"); o,e=p1.communicate(timeout=15)
    final=json.loads((store/"captures"/sid/"manifest.json").read_text())
    R["rotation_multiprocess"]={"p2_rc":p2.returncode,"p2":json.loads(p2.stdout) if p2.stdout.strip() else p2.stderr,
      "p1":json.loads(res.read_text()),"p1_rc":p1.returncode,
      "final":{"protect":final["protect"],"epoch":final["protect_epoch"]},
      "leftover_tmp":[p.name for p in (store/"captures"/sid).glob("*.tmp")],
      "quarantine":[p.name for p in (store/"quarantine").rglob("*") if p.is_file()] if (store/"quarantine").exists() else []}
finally:
    if p1.poll() is None: p1.kill()

# 2 CAS mismatch without rotation (external writer at hook)
store2=tmp/"store_cas"; sid2="SHOT_CAS_0001"
ShotStore(store2).capture(sid2,"IMG_0002.JPG",b"\xff\xd8\xff\xe0cas\xff\xd9",{"look_id":"FL"},protect=False)
mp=store2/"captures"/sid2/"manifest.json"
def tamper(step):
    if step=="protect_tmp_written":
        cur=json.loads(mp.read_text()); cur["protect"]=True; cur["protect_epoch"]=7
        mp.write_text(json.dumps(cur,sort_keys=True))
try:
    ShotStore(store2,hook=tamper).set_protect(sid2,False); outcome="COMMITTED"
except ConcurrentWriteError: outcome="ConcurrentWriteError"
except LockLostError: outcome="LockLostError"
fin=json.loads(mp.read_text())
R["cas_no_rotation"]={"outcome":outcome,"final":{"protect":fin["protect"],"epoch":fin["protect_epoch"]}}

# 3 normal concurrent exclusion: P2 blocks while P1 holds lock in hook, then commits after (no rotation)
store3=tmp/"store_conc"; sid3="SHOT_CONC_0001"
ShotStore(store3).capture(sid3,"IMG_0003.JPG",b"\xff\xd8\xff\xe0c\xff\xd9",{"look_id":"CLEAR"},protect=False)
ready3,go3=tmp/"ready3",tmp/"go3"
p1code3=f'''
import time
from pathlib import Path
from shot_store import ShotStore
def hook(step):
    if step=="protect_tmp_written":
        Path({str(ready3)!r}).write_text("R")
        t=time.monotonic()+15
        while not Path({str(go3)!r}).exists(): time.sleep(0.02)
m=ShotStore(Path({str(store3)!r}),hook=hook).set_protect({sid3!r},True)
print(m["protect"],m["protect_epoch"])
'''
p1=subprocess.Popen([sys.executable,"-c",p1code3],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env)
t=time.monotonic()+15
while not ready3.exists() and time.monotonic()<t: time.sleep(0.02)
p2code=(f"import json,time;from pathlib import Path;from shot_store import ShotStore;"
        f"s=time.monotonic();m=ShotStore(Path({str(store3)!r})).set_protect({sid3!r},False);"
        f"print(json.dumps({{'protect':m['protect'],'epoch':m['protect_epoch'],'waited_s':round(time.monotonic()-s,2)}}))")
p2=subprocess.Popen([sys.executable,"-c",p2code],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env)
time.sleep(1.0); p2_blocked = p2.poll() is None
go3.write_text("GO"); o1,e1=p1.communicate(timeout=15); o2,e2=p2.communicate(timeout=15)
fin=json.loads((store3/"captures"/sid3/"manifest.json").read_text())
R["normal_concurrent"]={"p2_blocked_while_p1_held":p2_blocked,"p1_out":o1.strip(),"p2_out":o2.strip(),
  "final":{"protect":fin["protect"],"epoch":fin["protect_epoch"]}}

# 4 sequential lifecycle
store4=tmp/"store_seq"; st=ShotStore(store4); sid4="SHOT_SEQ_0001"
m0=st.capture(sid4,"IMG_0010.JPG",b"\xff\xd8\xff\xe0s\xff\xd9",{"look_id":"CLEAR"},protect=False)
m1=st.set_protect(sid4,True); del_prot=st.delete(sid4); m2=st.set_protect(sid4,False); del_ok=st.delete(sid4)
R["sequential"]={"epochs":[m0["protect_epoch"],m1["protect_epoch"],m2["protect_epoch"]],
  "delete_while_protected":del_prot,"delete_after_unprotect":del_ok}

# 5 TOCTOU window: hostile writer swaps manifest AFTER CAS check, at os.replace instant
# (monkeypatch os.replace in-process to simulate the race window; measures residual, not normal path)
store5=tmp/"store_toctou"; sid5="SHOT_TOC_0001"
ShotStore(store5).capture(sid5,"IMG_0005.JPG",b"\xff\xd8\xff\xe0t\xff\xd9",{"look_id":"CLEAR"},protect=False)
mp5=store5/"captures"/sid5/"manifest.json"
import shot_store as ss
real_replace=os.replace; fired={"v":False}
def racing_replace(src,dst):
    if Path(dst).name=="manifest.json" and not fired["v"]:
        fired["v"]=True
        cur=json.loads(mp5.read_text()); cur["protect"]=False; cur["protect_epoch"]=99
        mp5.write_text(json.dumps(cur,sort_keys=True))  # P2 commit lands in check->replace window
    return real_replace(src,dst)
ss.os.replace=racing_replace
try:
    m=ShotStore(store5).set_protect(sid5,True); outcome=f"COMMITTED epoch={m['protect_epoch']}"
except Exception as e: outcome=f"{type(e).__name__}: {e}"
finally:
    ss.os.replace=real_replace
fin=json.loads(mp5.read_text())
R["toctou_window_simulated"]={"outcome":outcome,"final":{"protect":fin["protect"],"epoch":fin["protect_epoch"]},
  "p2_epoch99_preserved":fin["protect_epoch"]==99,
  "note":"writer must land between CAS digest check and os.replace (no hook there in product); window is the check->replace gap only"}

print(json.dumps(R,indent=2))
Path("<qa_tmp>/evidence/b7_probes_result.json").write_text(json.dumps(R,indent=2)+"\n")
