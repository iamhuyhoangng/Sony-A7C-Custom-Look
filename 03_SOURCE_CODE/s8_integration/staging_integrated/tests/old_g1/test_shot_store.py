#!/usr/bin/env python3
"""Tests written BEFORE shot_store.py: old QA40 + a-d translated to dir design.
Explicit regressions NR2 NR3 NR5 NR8 NR9 CD2. Run: python3 test_shot_store.py"""
import hashlib, json, random, shutil, sys, tempfile
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # S0 staging root
from shot_store import ShotStore, PowerCut, Conflict, NotFound, STEPS

JPEG=b"\xff\xd8"+b"SYNTH"*200+b"\xff\xd9"; META={"look_id":"clear_v5","orientation":1,"strength_pct":75}
R=[]
def case(name):
    def deco(fn):
        root=Path(tempfile.mkdtemp(prefix="g1v2_"))
        try: fn(root); R.append((name,"PASS","")); print("PASS",name)
        except Exception as e: R.append((name,"FAIL",f"{type(e).__name__}: {e}")); print("FAIL",name,e)
        finally: shutil.rmtree(root,ignore_errors=True)
        return fn
    return deco
def vis(root,*ids):
    st=ShotStore(root); idx=st.recover()
    for i in ids:
        assert i in idx, f"{i} lost idx={sorted(idx)}"
        p=root/"captures"/i/"image.jpg"; assert p.exists()
        assert hashlib.sha256(p.read_bytes()).hexdigest()==idx[i]["sha256"]
    return st,idx
def absent(root,*ids):
    idx=ShotStore(root).recover()
    for i in ids: assert i not in idx, f"{i} phantom {sorted(idx)}"
    return idx
def cut_capture(root,sid,step,payload=JPEG,name="IMG_0001.JPG"):
    def hook(s):
        if s==step: raise PowerCut(s)
    try: ShotStore(root,hook).capture(sid,name,payload,META)
    except PowerCut: return
    raise AssertionError(f"hook {step} never fired")
def cut_delete(root,sid):
    def hook(s):
        if s=="delete_renamed": raise PowerCut(s)
    try: ShotStore(root,hook).delete(sid)
    except PowerCut: return
    raise AssertionError("delete hook never fired")
def expect(exc,fn):
    try: fn()
    except exc: return
    raise AssertionError(f"expected {exc.__name__}")

# ---- a-d ----
@case("a_delete_t1_capture_t2_same_display_recover")
def _(r):
    st=ShotStore(r); st.capture("t1","IMG_0001.JPG",JPEG,META); assert st.delete("t1")
    st.capture("t2","IMG_0001.JPG",JPEG+b"NEW",META); vis(r,"t2")
    assert (r/"trash/t1/image.jpg").read_bytes()==JPEG
@case("b_no_journal_garbage_then_capture_recover_both")
def _(r):
    st=ShotStore(r); st.capture("t1","IMG_0001.JPG",JPEG,META)
    (r/"index.journal").write_bytes(b'{"rec":{"op":"indexed","txid":"txX')
    ShotStore(r).capture("t2","IMG_0002.JPG",JPEG+b"B",META); vis(r,"t1","t2")
@case("c_powercut_image_writing_retry_same_id_explicit")
def _(r):
    cut_capture(r,"t1","image_writing")
    expect(Conflict,lambda: ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META))
    ShotStore(r).recover(); ShotStore(r).recover()
    # S2 patch1: staging quarantined unique/non-burning, bytes kept,
    # retry of the same id after recover succeeds (kill convergence).
    assert list((r/"quarantine").glob("t1__recovered-*"))
    ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META); vis(r,"t1")
@case("d_delete_then_protect_explicit_stays_trash_not_index")
def _(r):
    st=ShotStore(r); st.capture("t1","IMG_0001.JPG",JPEG,META); cut_delete(r,"t1")
    expect(NotFound,lambda: ShotStore(r).set_protect("t1",True))
    absent(r,"t1"); assert (r/"trash/t1/image.jpg").read_bytes()==JPEG

# ---- NR1-9 ----
@case("NR1_reuse_diff_protect_recover_x2")
def _(r):
    st=ShotStore(r); st.capture("t1","IMG_0001.JPG",JPEG,META); st.delete("t1")
    st.capture("t2","IMG_0001.JPG",JPEG+b"NEW",META); st.set_protect("t2",True)
    _,i=vis(r,"t2"); assert i["t2"]["protect"]; vis(r,"t2")
@case("NR2_reuse_IDENTICAL_bytes")
def _(r):
    st=ShotStore(r); st.capture("t1","IMG_0001.JPG",JPEG,META); st.delete("t1")
    assert st.capture("t2","IMG_0001.JPG",JPEG,META); vis(r,"t2")
    assert (r/"trash/t1/image.jpg").read_bytes()==JPEG
@case("NR3_reuse_IDENTICAL_protected")
def _(r):
    st=ShotStore(r); st.capture("t1","IMG_0001.JPG",JPEG,META); st.delete("t1")
    st.capture("t2","IMG_0001.JPG",JPEG,META); st.set_protect("t2",True)
    _,i=vis(r,"t2"); assert i["t2"]["protect"]; assert ShotStore(r).delete("t2") is False; vis(r,"t2")
@case("NR4_triple_reuse_diff")
def _(r):
    st=ShotStore(r)
    for sid,p in [("t1",JPEG),("t2",JPEG+b"B")]:
        st.capture(sid,"IMG_0001.JPG",p,META); assert st.delete(sid)
    st.capture("t3","IMG_0001.JPG",JPEG+b"C",META)
    assert sorted(vis(r,"t3")[1])==["t3"]
@case("NR5_triple_t3_bytes_eq_deleted_t1")
def _(r):
    st=ShotStore(r); st.capture("t1","IMG_0001.JPG",JPEG,META); st.delete("t1")
    st.capture("t2","IMG_0001.JPG",JPEG+b"B",META); st.delete("t2")
    st.capture("t3","IMG_0001.JPG",JPEG,META); assert sorted(vis(r,"t3")[1])==["t3"]
@case("NR6_reuse_cut_at_renamed")
def _(r):
    st=ShotStore(r); st.capture("t1","IMG_0001.JPG",JPEG,META); st.delete("t1")
    cut_capture(r,"t2","renamed",JPEG+b"NEW"); vis(r,"t2")
@case("NR7_reuse_then_delete_gone_trash_kept")
def _(r):
    st=ShotStore(r); st.capture("t1","IMG_0001.JPG",JPEG,META); st.delete("t1")
    st.capture("t2","IMG_0001.JPG",JPEG+b"NEW",META); assert st.delete("t2")
    absent(r,"t1","t2"); assert (r/"trash/t2/image.jpg").exists()
@case("NR8_stale_protect_deleted_no_phantom")
def _(r):
    st=ShotStore(r); st.capture("t1","IMG_0001.JPG",JPEG,META); st.delete("t1")
    expect(NotFound,lambda: ShotStore(r).set_protect("t1",True))
    ShotStore(r).capture("t2","IMG_0001.JPG",JPEG,META)
    assert sorted(vis(r,"t2")[1])==["t2"]
@case("NR9_retry_same_id_after_delete_explicit_conflict")
def _(r):
    st=ShotStore(r); st.capture("t1","IMG_0001.JPG",JPEG,META); st.delete("t1")
    expect(Conflict,lambda: ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META))
    absent(r,"t1"); assert (r/"trash/t1/image.jpg").read_bytes()==JPEG

# ---- TJ1-10 translated: no journal; garbage/forged files ignored, torn staging quarantined ----
@case("TJ1_garbage_journal_then_capture")
def _(r):
    ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META)
    (r/"index.journal").write_bytes(b'{"op":"indexed","txid":"zz","sum":"'+b"0"*64+b'"}\n')
    ShotStore(r).capture("t2","IMG_0002.JPG",JPEG+b"B",META); vis(r,"t1","t2")
@case("TJ2_forged_delete_file_then_protect")
def _(r):
    ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META)
    (r/"index.journal").write_bytes(b'{"op":"delete_intent","txid":"t1"}\n')
    ShotStore(r).set_protect("t1",True); _,i=vis(r,"t1"); assert i["t1"]["protect"]
@case("TJ3_torn_staging_then_delete_other")
def _(r):
    st=ShotStore(r); st.capture("t1","IMG_0001.JPG",JPEG,META); st.capture("t2","IMG_0002.JPG",JPEG+b"B",META)
    d=r/"staging/torn"; d.mkdir(parents=True); (d/"image.jpg").write_bytes(b"\xff\xd8part")
    assert ShotStore(r).delete("t1"); vis(r,"t2")
    assert list((r/"quarantine").glob("torn__recovered-*/image.jpg"))
@case("TJ4_torn_staging_then_protect")
def _(r):
    ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META)
    d=r/"staging/torn"; d.mkdir(parents=True); (d/"manifest.json").write_bytes(b'{"shot')
    ShotStore(r).set_protect("t1",True); _,i=vis(r,"t1"); assert i["t1"]["protect"]
    assert ShotStore(r).delete("t1") is False
@case("TJ5_garbage_binary_root_then_capture")
def _(r):
    ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META)
    (r/"garbage.bin").write_bytes(b"\x00\xff\xfe no newline")
    ShotStore(r).capture("t2","IMG_0002.JPG",JPEG+b"B",META); vis(r,"t1","t2")
@case("TJ6_cut_protect_tmp_old_value_then_reprotect")
def _(r):
    ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META)
    def hook(s):
        if s=="protect_tmp_written": raise PowerCut(s)
    try: ShotStore(r,hook).set_protect("t1",True)
    except PowerCut: pass
    _,i=vis(r,"t1"); assert i["t1"]["protect"] is False
    ShotStore(r).set_protect("t1",True); _,i=vis(r,"t1"); assert i["t1"]["protect"]
@case("TJ7_cut_delete_renamed_durable_redelete_notfound")
def _(r):
    ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META); cut_delete(r,"t1")
    absent(r,"t1"); expect(NotFound,lambda: ShotStore(r).delete("t1"))
    assert (r/"trash/t1/image.jpg").read_bytes()==JPEG
@case("TJ8_corrupt_capture_manifest_quarantined_others_ok")
def _(r):
    st=ShotStore(r); st.capture("t1","IMG_0001.JPG",JPEG,META); st.capture("t2","IMG_0002.JPG",JPEG+b"B",META)
    (r/"captures/t1/manifest.json").write_bytes(b'{"shot_id":"t1"')
    idx=ShotStore(r).recover(); assert "t2" in idx and "t1" not in idx
    assert (r/"quarantine/t1/image.jpg").read_bytes()==JPEG
    ShotStore(r).recover(); vis(r,"t2")
@case("TJ9_forged_unprotect_ignored_delete_blocked")
def _(r):
    st=ShotStore(r); st.capture("t1","IMG_0001.JPG",JPEG,META); st.set_protect("t1",True)
    (r/"index.journal").write_bytes(b'{"op":"protect","txid":"t1","value":false}\n')
    assert ShotStore(r).delete("t1") is False; _,i=vis(r,"t1"); assert i["t1"]["protect"]
@case("TJ10_torn_staging_twice_then_capture")
def _(r):
    ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META)
    for n in ("x1","x2"):
        d=r/"staging"/n; d.mkdir(parents=True); (d/"image.jpg").write_bytes(b"part")
        vis(r,"t1")
    ShotStore(r).capture("t2","IMG_0002.JPG",JPEG+b"B",META); vis(r,"t1","t2")

# ---- R: cut at every step, retry explicit-or-durable, never None/false success ----
for step in STEPS:
    @case(f"R_retry_after_cut@{step}")
    def _(r,step=step):
        cut_capture(r,"t1",step)
        idx=ShotStore(r).recover(); ShotStore(r).recover()
        if "t1" in idx:  # cut at/after rename = committed
            vis(r,"t1")
            expect(Conflict,lambda: ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META))
        else:
            # S2 patch1: uncommitted staging quarantines unique /
            # non-burning on recover; same-id retry succeeds.
            assert list((r/"quarantine").glob("t1*")), "staging bytes not preserved"
            ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META); vis(r,"t1")
@case("R_retry_diff_after_cut_renamed_conflict_intact")
def _(r):
    cut_capture(r,"t1","renamed")
    expect(Conflict,lambda: ShotStore(r).capture("t1","IMG_0001.JPG",JPEG+b"DIFF",META))
    _,i=vis(r,"t1"); assert (r/"captures/t1/image.jpg").read_bytes()==JPEG
@case("R_retry_diff_after_cut_writing_conflict_then_new_id")
def _(r):
    cut_capture(r,"t1","image_writing")
    expect(Conflict,lambda: ShotStore(r).capture("t1","IMG_0001.JPG",JPEG+b"DIFF",META))
    # S2 patch1: after recover the uncommitted id is retryable.
    ShotStore(r).recover(); ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META); vis(r,"t1")
@case("R_retry_same_id_after_cut_delete_conflict")
def _(r):
    ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META); cut_delete(r,"t1")
    expect(Conflict,lambda: ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META))
    absent(r,"t1")

# ---- PD1-6 translated (no delete_intent; delete = atomic rename) ----
@case("PD1_cut_delete_protect_notfound_trash_kept")
def _(r):
    ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META); cut_delete(r,"t1")
    expect(NotFound,lambda: ShotStore(r).set_protect("t1",True)); absent(r,"t1")
    assert (r/"trash/t1/image.jpg").exists()
@case("PD2_protect_unprotect_delete")
def _(r):
    st=ShotStore(r); st.capture("t1","IMG_0001.JPG",JPEG,META); st.set_protect("t1",True)
    st.set_protect("t1",False); assert ShotStore(r).delete("t1"); absent(r,"t1")
@case("PD3_protect_delete_attempt_refused")
def _(r):
    st=ShotStore(r); st.capture("t1","IMG_0001.JPG",JPEG,META); st.set_protect("t1",True)
    assert ShotStore(r).delete("t1") is False; _,i=vis(r,"t1"); assert i["t1"]["protect"]
@case("PD4_protect_attempt_unprotect_recover_delete")
def _(r):
    st=ShotStore(r); st.capture("t1","IMG_0001.JPG",JPEG,META); st.set_protect("t1",True)
    assert st.delete("t1") is False; st.set_protect("t1",False); vis(r,"t1")
    assert ShotStore(r).delete("t1"); absent(r,"t1")
@case("PD5_cut_protect_replaced_value_durable")
def _(r):
    ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META)
    def hook(s):
        if s=="protect_replaced": raise PowerCut(s)
    try: ShotStore(r,hook).set_protect("t1",True)
    except PowerCut: pass
    _,i=vis(r,"t1"); assert i["t1"]["protect"]; assert ShotStore(r).delete("t1") is False
@case("PD6_two_protected_survive_recover_x2")
def _(r):
    st=ShotStore(r); st.capture("t1","IMG_0001.JPG",JPEG,META); st.set_protect("t1",True)
    st.capture("t2","IMG_0002.JPG",JPEG+b"B",META); st.set_protect("t2",True)
    _,i=vis(r,"t1","t2"); assert i["t1"]["protect"] and i["t2"]["protect"]; vis(r,"t1","t2")

# ---- CD1-5 ----
@case("CD1_same_display_diff_after_cut_delete")
def _(r):
    ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META); cut_delete(r,"t1")
    ShotStore(r).capture("t2","IMG_0001.JPG",JPEG+b"NEW",META)
    assert sorted(vis(r,"t2")[1])==["t2"]
@case("CD2_same_display_IDENTICAL_after_cut_delete")
def _(r):
    ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META); cut_delete(r,"t1")
    ShotStore(r).capture("t2","IMG_0001.JPG",JPEG,META)
    assert sorted(vis(r,"t2")[1])==["t2"]; assert (r/"trash/t1/image.jpg").read_bytes()==JPEG
@case("CD3_protected_same_display_new_shot_allowed")
def _(r):
    st=ShotStore(r); st.capture("t1","IMG_0001.JPG",JPEG,META); st.set_protect("t1",True)
    st.capture("t2","IMG_0001.JPG",JPEG+b"NEW",META); vis(r,"t1","t2")
@case("CD4_cut_delete_reuse_delete_reuse")
def _(r):
    ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META); cut_delete(r,"t1")
    st=ShotStore(r); st.capture("t2","IMG_0001.JPG",JPEG+b"B",META); assert st.delete("t2")
    ShotStore(r).capture("t3","IMG_0001.JPG",JPEG+b"C",META)
    assert sorted(vis(r,"t3")[1])==["t3"]
@case("CD5_cut_delete_reuse_protect_recover_x2")
def _(r):
    ShotStore(r).capture("t1","IMG_0001.JPG",JPEG,META); cut_delete(r,"t1")
    st=ShotStore(r); st.capture("t2","IMG_0001.JPG",JPEG+b"NEW",META); st.set_protect("t2",True)
    _,i=vis(r,"t2"); assert i["t2"]["protect"]; vis(r,"t2")

# ---- ID03 cube ----
CUBE=b'TITLE "x"\nLUT_3D_SIZE 2\n0 0 0\n1 1 1\n'
@case("CUBE_import_version_pointer_rollback_no_overwrite")
def _(r):
    st=ShotStore(r)
    assert st.import_cube("clear","v1",CUBE,{"source":"synthetic"})["version"]=="v1"
    assert st.import_cube("clear","v2",CUBE+b"#2\n",{"source":"synthetic"})["version"]=="v2"
    assert st.current_cube("clear")["version"]=="v2"
    expect(Conflict,lambda: st.import_cube("clear","v2",CUBE,{}))
    assert st.rollback_cube("clear")["version"]=="v1"
    assert (r/"cubes/clear/versions/v2/profile.cube").read_bytes()==CUBE+b"#2\n"
    assert st.rollback_cube("clear")["version"]=="v2"
@case("CUBE_cut_staging_quarantine_pointer_intact")
def _(r):
    ShotStore(r).import_cube("clear","v1",CUBE,{})
    def hook(s):
        if s=="cube_manifest_fsynced": raise PowerCut(s)
    try: ShotStore(r,hook).import_cube("clear","v2",CUBE+b"#2",{})
    except PowerCut: pass
    st=ShotStore(r); st.recover(); st.recover()
    assert st.current_cube("clear")["version"]=="v1"
    assert list((r/"quarantine").glob("*v2*"))
    # S0 contract: quarantined uncommitted stage does NOT burn the version;
    # retry after recover succeeds (was: Conflict / burned).
    assert st.import_cube("clear","v2",CUBE+b"#2",{})["version"]=="v2"
    assert st.current_cube("clear")["version"]=="v2"

# ---- property: duplicate payloads, retry-after-delete, cuts, recover x2 ----
@case("PROP_seeded_duplicate_payloads_no_committed_byte_destroyed")
def _(r):
    payloads=[JPEG,JPEG,JPEG+b"B",JPEG]  # duplicates deliberate
    committed=Counter(); protected=set(); live={}
    for seed in range(40):
        rng=random.Random(20261223+seed); root=r/f"s{seed}"; committed=Counter(); protected=set(); live={}
        for n in range(50):
            op=rng.choice(["capture","capture","delete","protect","unprotect","cut","recover","retry_deleted"])
            sid=f"s{seed}_{n}"
            try:
                if op=="capture":
                    p=rng.choice(payloads)
                    ShotStore(root).capture(sid,f"IMG_{rng.randint(1,3):04d}.JPG",p,META)
                    committed[hashlib.sha256(p).hexdigest()]+=1; live[sid]=p
                elif op=="delete" and live:
                    t=rng.choice(list(live))
                    if ShotStore(root).delete(t): del live[t]; protected.discard(t)
                    else: assert t in protected
                elif op in ("protect","unprotect") and live:
                    t=rng.choice(list(live)); ShotStore(root).set_protect(t,op=="protect")
                    (protected.add if op=="protect" else protected.discard)(t)
                elif op=="cut":
                    step=rng.choice(STEPS); p=rng.choice(payloads)
                    try: cut_capture(root,sid,step,p)
                    except AssertionError: pass
                    idx=ShotStore(root).recover()
                    if sid in idx: committed[hashlib.sha256(p).hexdigest()]+=1; live[sid]=p
                elif op=="retry_deleted":
                    trash=list((root/"trash").glob("*")) if (root/"trash").exists() else []
                    if trash: expect(Conflict,lambda: ShotStore(root).capture(trash[0].name,"IMG_0001.JPG",JPEG,META))
                else:
                    ShotStore(root).recover(); ShotStore(root).recover()
            except (Conflict,NotFound):
                pass
            idx=ShotStore(root).recover()
            for t in protected: assert t in idx and idx[t]["protect"], f"seed{seed} protected {t} lost"
            for t,p in live.items():
                assert t in idx, f"seed{seed} live {t} lost op={op}"
                assert (root/"captures"/t/"image.jpg").read_bytes()==p
            ondisk=Counter()
            for f in root.rglob("image.jpg"):
                ondisk[hashlib.sha256(f.read_bytes()).hexdigest()]+=1
            for h,c in committed.items():
                assert ondisk[h]>=c, f"seed{seed} committed bytes destroyed {h} {ondisk[h]}<{c}"

if __name__=="__main__":
    fails=[x for x in R if x[1]!="PASS"]
    print(f"\n{len(R)-len(fails)}/{len(R)} PASS; FAILs={[f[0] for f in fails]}")
    raise SystemExit(1 if fails else 0)
