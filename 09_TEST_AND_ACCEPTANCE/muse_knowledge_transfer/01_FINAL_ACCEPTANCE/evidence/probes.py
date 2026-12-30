#!/usr/bin/env python3
import sys
sys.dont_write_bytecode = True
import csv, hashlib, json, os, re, shutil, subprocess, tempfile, zipfile
from pathlib import Path

ROOT = Path("<extracted>")
ZIP = Path.home() / "uploads/50d723fb-a5f1-420f-afa2-65e35508b07d/HOANG_A7C_RC21_HOTFIX_FINAL.zip"
R = {}
def sha(b): return hashlib.sha256(b).hexdigest()
def fsha(p): return sha(Path(p).read_bytes())

# --- zip / manifest / CRC
z = zipfile.ZipFile(ZIP)
names = [i.filename for i in z.infolist()]
R["zip"] = {"size": ZIP.stat().st_size, "sha256": fsha(ZIP), "entries": len(names),
            "testzip": z.testzip(), "duplicates": len(names)-len(set(names)),
            "traversal": [n for n in names if n.startswith("/") or ".." in Path(n).parts],
            "symlinks": [i.filename for i in z.infolist() if (i.external_attr >> 16) & 0o170000 == 0o120000]}
man = {}
for line in (ROOT/"MANIFEST_SHA256.txt").read_text().splitlines():
    h, p = line.split("  ", 1); man[p] = h
disk = {str(p.relative_to(ROOT)): fsha(p) for p in ROOT.rglob("*") if p.is_file()}
R["manifest"] = {"entries": len(man), "ok": sum(1 for p,h in man.items() if disk.get(p)==h),
                 "mismatch": [p for p,h in man.items() if disk.get(p)!=h],
                 "extra_on_disk": sorted(set(disk)-set(man)), "missing": sorted(set(man)-set(disk))}
# CRC per entry recomputed vs stored
import binascii
crc_ok = 0
for i in z.infolist():
    if binascii.crc32(z.read(i.filename)) & 0xffffffff == i.CRC: crc_ok += 1
R["zip"]["crc_ok"] = crc_ok
exts = {}
for n in names: exts[Path(n).suffix] = exts.get(Path(n).suffix,0)+1
R["zip"]["extensions"] = exts
R["source_file_counts"] = {"py": exts.get(".py",0),
    "py_json_sh_sha256": exts.get(".py",0)+exts.get(".json",0)+exts.get(".sh",0)+exts.get(".sha256",0),
    "non_media_non_doc": sum(1 for n in names if Path(n).suffix not in (".png",".mp4",".md",".txt",".csv",".diff"))}
R["has_git"] = (ROOT/".git").exists()

# --- checkpoint table 14 files
ckpt = (ROOT/"HOANG_A7C_RC21_HOTFIX_FINAL/02_GIT_CHECKPOINT.md").read_text()
rows = re.findall(r"\| `([^`]+)` \| (\d+) \| `([0-9a-f]{64})`", ckpt)
tab = []
for p, b, h in rows:
    fp = ROOT/p
    tab.append({"path":p,"claimed_bytes":int(b),"disk_bytes":fp.stat().st_size if fp.exists() else None,
                "claimed_sha256":h,"disk_sha256":fsha(fp) if fp.exists() else None,
                "match": fp.exists() and fp.stat().st_size==int(b) and fsha(fp)==h})
R["checkpoint_table"] = {"rows":len(tab),"match":sum(t["match"] for t in tab),"detail":tab}
alltext = ""
for p in ROOT.rglob("*"):
    if p.is_file() and p.suffix in (".md",".txt",".json",".csv"):
        try: alltext += p.read_text(errors="ignore")
        except Exception: pass
for label, s in [("source_e6f68dce","e6f68dce2fab56e1c2a97ead294fe8a4e5070f6e"),
                 ("head_9e04ba93","9e04ba939d95e088ecb92b30b2c2e1f4f41affa8"),
                 ("tag","checkpoint-dec29-rc2.1-hotfix"),("base_5c0f1327","5c0f1327e71242cb6a2288e9a7b26d05085955fd")]:
    R.setdefault("provenance_strings",{})[label] = s in alltext
diffp = ROOT/"HOANG_A7C_RC21_HOTFIX_FINAL/source_diff_rc21_to_hotfix.diff"
R["diff"] = {"disk_bytes": diffp.stat().st_size, "claimed_bytes_in_checkpoint": 85496,
             "files_in_diff": len(re.findall(r"^diff --git", diffp.read_text(errors="ignore"), re.M)),
             "diff_paths": re.findall(r"^diff --git a/(.*?) b/", diffp.read_text(errors="ignore"), re.M)}

# compare vs RC2.1 candidate tree on VM (common paths)
rc21 = Path.home()/"workspace/HOANG_A7C_RC21_QA_DEC29/candidate"
if rc21.exists():
    old = {str(p.relative_to(rc21)): fsha(p) for p in rc21.rglob("*") if p.is_file()}
    common = set(old)&set(disk)
    R["vs_rc21_tree"] = {"common":len(common),"identical":sum(1 for p in common if old[p]==disk[p]),
        "changed":sorted(p for p in common if old[p]!=disk[p]),
        "only_hotfix":sorted(set(disk)-set(old)),"only_rc21":sorted(set(old)-set(disk))}

# --- policy / golden
sys.path.insert(0, str(ROOT/"s8_integration"))
import applied_inventory as ai, patch_authorization as pa
pol = json.loads((ROOT/"s8_integration/AUTHORIZED_PATCH_POLICY.json").read_text())
cand = json.loads((ROOT/"s8_integration/CANDIDATE_APPLIED_MANIFEST.json").read_text())
golden = {}
for line in (ROOT/"s8_integration/staging_integrated/MANIFEST.sha256").read_text().splitlines():
    parts=line.split()
    if len(parts)>=2: golden[parts[1].lstrip("*")] = parts[0]
R["golden"] = {"entries":len(golden),
  "manifest_sha256_file_hash": fsha(ROOT/"s8_integration/staging_integrated/MANIFEST.sha256"),
  "staging164_file_hash": fsha(ROOT/"s8_integration/staging_164_manifest.json")}
pol_detail=[]
for rel,info in sorted(pol["authorized_patches"].items()):
    diskp = ROOT/"s8_integration/staging_integrated"/rel
    pol_detail.append({"path":rel,"golden_in_policy":info["golden_sha256"],
      "golden_in_manifest":golden.get(rel),"golden_match":golden.get(rel)==info["golden_sha256"],
      "authorized":info["authorized_sha256"],"disk":fsha(diskp),
      "authorized_match_disk":fsha(diskp)==info["authorized_sha256"],
      "candidate_applied":cand["applied_files"].get(rel),
      "candidate_intentional":cand["intentional_patches"].get(rel,{}).get("candidate_sha256")})
R["policy"] = {"paths":sorted(pol["authorized_patches"]),"count":len(pol["authorized_patches"]),
  "max":pol["max_authorized_files"],"approval_source":pol["approval_source"],
  "policy_sha256_claimed":pol["policy_sha256"],"policy_sha256_recomputed":pa.compute_policy_sha256(pol),
  "policy_file_sha256":fsha(ROOT/"s8_integration/AUTHORIZED_PATCH_POLICY.json"),
  "golden_manifest_sha256_in_policy":pol["golden_manifest_sha256"],
  "golden_json_sha256_in_policy":pol["golden_manifest_json_sha256"],
  "strict_allowlist_in_code":sorted(pa.STRICT_ALLOWED_PATCH_PATHS),
  "detail":pol_detail,
  "candidate_manifest_sha256_claimed":cand["manifest_sha256"],
  "candidate_manifest_sha256_recomputed":ai.compute_candidate_manifest_sha256(cand),
  "candidate_applied_count":len(cand["applied_files"]),
  "candidate_intentional_count":len(cand["intentional_patches"])}

# --- A16 packaged + tamper preserve
tmp = Path(tempfile.mkdtemp(prefix="rc21hotfix_probe_"))
inv = ai.build_applied_inventory(ROOT/"s8_integration/staging_integrated")
R["a16_build"] = {"reconciled":inv["reconciled"],"patch_authorization_verified":inv.get("patch_authorization_verified"),
                  "counts":inv["counts"],"anomalies":{k:v for k,v in inv["anomalies"].items() if v}}
dest = tmp/"applied"
applied = ai.apply_staging_tree(ROOT/"s8_integration/staging_integrated", dest)
ver = ai.verify_applied_tree(dest, applied)
R["a16_apply_verify"] = {"verify_ok":ver["ok"],"anomaly_total":ver["anomaly_total"],
                         "files_on_disk":sum(1 for p in dest.rglob("*") if p.is_file())}
# tamper + unknown, rollback must preserve
(dest/"playback.py").write_bytes((dest/"playback.py").read_bytes()+b"\n# tamper\n")
(dest/"unknown_keep.txt").write_text("keep")
ver2 = ai.verify_applied_tree(dest, applied)
rb = ai.rollback_applied_tree(tmp, applied, staging_dir_name="applied")
R["a16_tamper_rollback"] = {"verify_ok":ver2["ok"],"rollback_ok":rb["ok"],"removed":rb["removed"],
  "tampered_preserved":(dest/"playback.py").exists(),"unknown_preserved":(dest/"unknown_keep.txt").exists()}
# clean cycle
dest2 = tmp/"applied2"
applied2 = ai.apply_staging_tree(ROOT/"s8_integration/staging_integrated", dest2)
rb2 = ai.rollback_applied_tree(tmp, applied2, staging_dir_name="applied2")
R["a16_clean_rollback"] = {"ok":rb2["ok"],"removed":rb2["removed"],"dest_gone":not dest2.exists()}

# --- independence probes on copies
def clone_env(name):
    work = tmp/name; work.mkdir()
    shutil.copytree(ROOT/"s8_integration/staging_integrated", work/"staging_integrated",
                    ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
    shutil.copy2(ROOT/"s8_integration/staging_164_manifest.json", work/"staging_164_manifest.json")
    shutil.copy2(ROOT/"s8_integration/CANDIDATE_APPLIED_MANIFEST.json", work/"CANDIDATE_APPLIED_MANIFEST.json")
    shutil.copy2(ROOT/"s8_integration/AUTHORIZED_PATCH_POLICY.json", work/"AUTHORIZED_PATCH_POLICY.json")
    return work
def resign_cand(work, data):
    data["manifest_sha256"]=ai.compute_candidate_manifest_sha256(data)
    (work/"CANDIDATE_APPLIED_MANIFEST.json").write_text(json.dumps(data,indent=2,sort_keys=True)+"\n")
def build(work):
    return ai.build_applied_inventory(work/"staging_integrated",
        candidate_manifest_path=work/"CANDIDATE_APPLIED_MANIFEST.json",
        patch_policy_path=work/"AUTHORIZED_PATCH_POLICY.json")
# sixth self-declared
w=clone_env("sixth"); sixth=w/"staging_integrated/strict_json.py"
orig=ai.sha256_file(sixth); sixth.write_bytes(sixth.read_bytes()+b"\n# sixth\n"); new=ai.sha256_file(sixth)
c=json.loads((w/"CANDIDATE_APPLIED_MANIFEST.json").read_text())
c["applied_files"]["strict_json.py"]=new
c["intentional_patches"]["strict_json.py"]={"golden_sha256":orig,"candidate_sha256":new,
  "commit":"deadbeef"*5,"golden_commit":"7b5cafdfef9f9f46cbc042ce85d6dc97b31ae451","reason":"probe sixth"}
resign_cand(w,c); inv6=build(w)
R["probe_sixth_self_declared"]={"reconciled":inv6["reconciled"],"auth_verified":inv6["patch_authorization_verified"],
  "unknown_provenance":inv6["anomalies"]["unknown_provenance"]}
# policy edited+resigned to authorize changed authorized-path hash (independence boundary)
w=clone_env("policy_resign"); tgt=w/"staging_integrated/shot_store.py"
tgt.write_bytes(tgt.read_bytes()+b"\n# changed authorized file\n"); nh=ai.sha256_file(tgt)
c=json.loads((w/"CANDIDATE_APPLIED_MANIFEST.json").read_text())
c["applied_files"]["shot_store.py"]=nh; c["intentional_patches"]["shot_store.py"]["candidate_sha256"]=nh
resign_cand(w,c)
p=json.loads((w/"AUTHORIZED_PATCH_POLICY.json").read_text())
p["authorized_patches"]["shot_store.py"]["authorized_sha256"]=nh
p["policy_sha256"]=pa.compute_policy_sha256(p)
(w/"AUTHORIZED_PATCH_POLICY.json").write_text(json.dumps(p,indent=2,sort_keys=True)+"\n")
invp=build(w)
R["probe_policy_edit_resign_authorized_hash"]={"reconciled":invp["reconciled"],
  "auth_verified":invp["patch_authorization_verified"],
  "note":"policy file itself edited+self-digest recomputed; external pin (zip/checkpoint hash) is the anchor"}
# policy edited to add sixth path + resign
w=clone_env("policy_sixth"); sixth=w/"staging_integrated/strict_json.py"
orig=ai.sha256_file(sixth); sixth.write_bytes(sixth.read_bytes()+b"\n# sixth\n"); new=ai.sha256_file(sixth)
c=json.loads((w/"CANDIDATE_APPLIED_MANIFEST.json").read_text())
c["applied_files"]["strict_json.py"]=new
c["intentional_patches"]["strict_json.py"]={"golden_sha256":orig,"candidate_sha256":new,
  "commit":"deadbeef"*5,"golden_commit":"7b5cafdfef9f9f46cbc042ce85d6dc97b31ae451","reason":"probe"}
resign_cand(w,c)
p=json.loads((w/"AUTHORIZED_PATCH_POLICY.json").read_text())
p["authorized_patches"]["strict_json.py"]={"golden_sha256":orig,"authorized_sha256":new,"scope_reason":"probe"}
p["policy_sha256"]=pa.compute_policy_sha256(p)
(w/"AUTHORIZED_PATCH_POLICY.json").write_text(json.dumps(p,indent=2,sort_keys=True)+"\n")
invp6=build(w)
R["probe_policy_add_sixth_resign"]={"reconciled":invp6["reconciled"],"auth_verified":invp6["patch_authorization_verified"],
  "unknown_provenance":invp6["anomalies"]["unknown_provenance"]}

# --- readiness CSV
rows=list(csv.reader(open(ROOT/"HOANG_A7C_DEC29_PRODUCT_RC21/04_18_FEATURE_READINESS.csv")))
R["readiness"]={"rows":len(rows),"cols":sorted(set(len(r) for r in rows)),
  "ids":[r[0] for r in rows[1:]],
  "offline_status":{r[0]:r[8] for r in rows[1:]},"body_status":{r[0]:r[9] for r in rows[1:]},
  "counts":{s:sum(1 for r in rows[1:] if r[8]==s) for s in sorted(set(r[8] for r in rows[1:]))}}

# preflight standalone (frozen absent Option B)
pr=subprocess.run([sys.executable,"rc2_preflight.py"],cwd=ROOT,capture_output=True,text=True,timeout=60,
                  env={**os.environ,"PYTHONDONTWRITEBYTECODE":"1"})
R["preflight"]={"exit":pr.returncode,"stdout_tail":pr.stdout[-500:],"stderr_tail":pr.stderr[-300:]}

print(json.dumps(R,indent=2,ensure_ascii=False))
Path("<qa_tmp>/evidence/probes_result.json").write_text(json.dumps(R,indent=2,ensure_ascii=False)+"\n")
