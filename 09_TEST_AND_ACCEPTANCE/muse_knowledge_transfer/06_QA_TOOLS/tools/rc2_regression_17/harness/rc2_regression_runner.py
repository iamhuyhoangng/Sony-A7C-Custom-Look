#!/usr/bin/env python3
"""RC2 regression runner — 17 probe FAIL của RC1 qa_part2, chạy trên candidate RC2 tương lai.

Fail-closed / truthiness:
- executed/status/pass phải là bool/enum thật; "false"/"true"/1/0/null bị reject khi validate.
- PASS tổng chỉ khi đủ 17 case, mọi case executed is True và status PASS.
- BLOCKED (chưa chạy được) không bao giờ thành PASS; verdict tổng FAIL/BLOCKED, exit != 0.
- Candidate mode từ chối: reference_mock/mock/synthetic/fixture, đường dẫn RC1 QA cũ
  (không rerun RC1 acceptance), checkpoint rỗng/unknown, root nằm trong pack này.
- Không inject stub thay deps thiếu trong candidate mode; import fail -> BLOCKED.
- Self-test dùng fixture synthetic tách riêng (fixtures_synthetic/), verdict gắn nhãn
  SELFTEST_*_NOT_CANDIDATE, không bao giờ là bằng chứng candidate.

Locks: REAL CAMERA NO-GO, isp_sync_gate=0, body 0/18, COLOR FREEZE ACTIVE,
FIRMWARE FROZEN, GATE-02 NO-GO (không tạo OWNER_SIGN_OFF). Không Adobe/laptop.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import math
import os
import platform
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

PACK_ROOT = Path(__file__).resolve().parent.parent
MATRIX_PATH = PACK_ROOT / "cases" / "case_matrix.json"
LOCKS = {
    "real_camera_deployment": "NO-GO",
    "isp_sync_gate": 0,
    "body_verified": "0/18",
    "color_freeze": "ACTIVE",
    "firmware": "FROZEN",
    "gate02": "NO-GO",
}
STATUSES = ("PASS", "FAIL", "ERROR", "BLOCKED")
FORBIDDEN_CANDIDATE_TOKENS = ("reference_mock", "mock", "synthetic", "fixture", "hoang_a7c_rc1_qa")


class BlockedError(RuntimeError):
    """Case chưa chạy được (thiếu module/nền tảng/phụ thuộc) -> BLOCKED, executed=False."""


class SchemaError(ValueError):
    pass


# Khi chạy dạng script (__main__), fixture import rc2_regression_runner phải
# nhận cùng class BlockedError, tránh nhân đôi class làm except không bắt.
sys.modules.setdefault("rc2_regression_runner", sys.modules[__name__])


# ---------------------------------------------------------------- matrix
def load_matrix() -> dict:
    data = json.loads(MATRIX_PATH.read_text(encoding="utf-8"))
    cases = data["cases"]
    ids = [c["case_id"] for c in cases]
    if len(cases) != 17 or len(set(ids)) != 17:
        raise SchemaError(f"case matrix phải có đúng 17 case duy nhất, thấy {len(cases)}/{len(set(ids))}")
    for c in cases:
        for key in ("case_id", "source_probe", "module_function", "severity",
                    "expected_vi", "rc1_actual", "repro", "pass_criterion"):
            if key not in c or c[key] in ("", [], None):
                raise SchemaError(f"case {c.get('case_id')} thiếu trường {key}")
    return data


# ---------------------------------------------------------------- strict helpers
def is_true(v) -> bool:
    return v is True


def is_false(v) -> bool:
    return v is False


def is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def check_observation(obs, case_id: str) -> dict:
    if not isinstance(obs, dict):
        raise SchemaError(f"{case_id}: observation không phải dict")
    def walk(v, path="obs"):
        if isinstance(v, float) and not math.isfinite(v):
            raise SchemaError(f"{case_id}: số không hữu hạn tại {path}")
        if isinstance(v, dict):
            for k, x in v.items():
                if not isinstance(k, str):
                    raise SchemaError(f"{case_id}: key không phải str tại {path}")
                walk(x, f"{path}.{k}")
        elif isinstance(v, (list, tuple)):
            for i, x in enumerate(v):
                walk(x, f"{path}[{i}]")
        elif v is not None and not isinstance(v, (str, bool, int, float)):
            raise SchemaError(f"{case_id}: kiểu không JSON được tại {path}: {type(v).__name__}")
    walk(obs)
    json.dumps(obs)  # phải serialize được
    return obs


# ---------------------------------------------------------------- evaluators
# Mỗi evaluator nhận observation dict, trả True chỉ khi tiêu chí đạt với kiểu chặt.
def ev_a0(o): return o.get("exception") is None and is_true(o.get("build_ok")) and isinstance(o.get("counts"), dict)
def ev_a0b(o): return is_true(o.get("manifest_present")) and is_true(o.get("manifest_parse_ok")) and is_int(o.get("entry_count")) and o["entry_count"] >= 1
def ev_a10(o): return is_false(o.get("reconciled")) or is_true(o.get("rogue_named"))
def ev_a11(o): return is_false(o.get("reconciled")) and is_int(o.get("modified_count")) and o["modified_count"] >= 1
def ev_a12(o): return is_false(o.get("ok")) and isinstance(o.get("unexpected"), list) and any(x in o["unexpected"] for x in ("evil.pyc", "link.txt"))
def ev_a13(o):
    if is_true(o.get("mangled")):
        return False
    return is_true(o.get("rejected")) or (is_true(o.get("preserved_exact")) and is_true(o.get("dup_not_overwritten")))
def ev_a14(o): return is_true(o.get("outside_kept"))
def ev_a15(o): return o.get("exception") is None and o.get("verdict") == "NO-GO" and is_false(o.get("owner_sign_off"))
def ev_a16(o): return is_true(o.get("dry_run_merge_apply")) and is_true(o.get("rollback_dry_run_temp"))
def ev_b7(o): return is_false(o.get("split_brain"))
def ev_c4(o): return is_true(o.get("strange_tmp_kept"))
def ev_c7(o): return is_false(o.get("corrupt_jpeg_in_captures"))
def ev_c11(o):
    if is_true(o.get("raised")):
        return o.get("left") == []
    return is_false(o.get("raised")) and is_true(o.get("committed_pair")) and is_int(o.get("shots")) and o["shots"] >= 1
def ev_c19(o): return is_true(o.get("rejected")) or is_false(o.get("has_valid_af"))
def ev_d2(o): return is_int(o.get("land_x")) and is_int(o.get("land_y")) and o["land_x"] < 639 and o["land_y"] < 453
def ev_d7(o): return is_number(o.get("scale_nan")) and is_number(o.get("scale_inf"))
def ev_d8(o): return o.get("start_xy") == [100, 100]

EVALUATORS = {
    "RC2-REG-A0": ev_a0, "RC2-REG-A0b": ev_a0b, "RC2-REG-A10": ev_a10,
    "RC2-REG-A11": ev_a11, "RC2-REG-A12": ev_a12, "RC2-REG-A13": ev_a13,
    "RC2-REG-A14": ev_a14, "RC2-REG-A15": ev_a15, "RC2-REG-A16": ev_a16,
    "RC2-REG-B7": ev_b7, "RC2-REG-C4": ev_c4, "RC2-REG-C7": ev_c7,
    "RC2-REG-C11": ev_c11, "RC2-REG-C19": ev_c19, "RC2-REG-D2": ev_d2,
    "RC2-REG-D7": ev_d7, "RC2-REG-D8": ev_d8,
}
METHODS = {cid: "case_" + cid.replace("RC2-REG-", "").lower() for cid in EVALUATORS}


# ---------------------------------------------------------------- result build/validate
def run_cases(adapter, matrix: dict, provenance: dict, verdict_pass: str, verdict_fail: str) -> dict:
    results = []
    shared: dict = {}
    for case in matrix["cases"]:
        cid = case["case_id"]
        method = getattr(adapter, METHODS[cid], None)
        base = {"case_id": cid, "source_probe": case["source_probe"],
                "severity": case["severity"], "expected_vi": case["expected_vi"],
                "rc1_actual": case["rc1_actual"], "pass_criterion": case["pass_criterion"]}
        if method is None:
            results.append({**base, "status": "BLOCKED", "executed": False,
                            "actual": None, "detail": f"adapter thiếu method {METHODS[cid]}"})
            continue
        try:
            obs = check_observation(method(shared), cid)
        except BlockedError as e:
            results.append({**base, "status": "BLOCKED", "executed": False,
                            "actual": None, "detail": str(e)})
            continue
        except Exception as e:  # adapter/candidate nổ ngoài dự kiến
            results.append({**base, "status": "ERROR", "executed": True,
                            "actual": None, "detail": f"{type(e).__name__}: {e}"})
            continue
        shared[cid] = obs
        try:
            ok = EVALUATORS[cid](obs) is True
        except Exception as e:
            results.append({**base, "status": "ERROR", "executed": True,
                            "actual": obs, "detail": f"evaluator: {type(e).__name__}: {e}"})
            continue
        results.append({**base, "status": "PASS" if ok else "FAIL", "executed": True,
                        "actual": obs, "detail": ""})
    counts = {s: sum(1 for r in results if r["status"] == s) for s in STATUSES}
    counts["executed"] = sum(1 for r in results if r["executed"] is True)
    counts["total"] = len(results)
    if counts["PASS"] == 17 and counts["executed"] == 17:
        verdict = verdict_pass
    elif counts["FAIL"] or counts["ERROR"]:
        verdict = verdict_fail
    else:
        verdict = "BLOCKED"
    return {
        "schema": "hoang-a7c-rc2-regression-result/v1",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "locks": dict(LOCKS),
        "provenance": provenance,
        "counts": counts,
        "verdict": verdict,
        "cases": results,
    }


def validate_result(data, matrix: dict) -> None:
    """Fail-closed: mọi lệch schema/truthiness/count đều raise SchemaError."""
    if not isinstance(data, dict):
        raise SchemaError("result không phải object")
    if data.get("schema") != "hoang-a7c-rc2-regression-result/v1":
        raise SchemaError("schema không khớp")
    if data.get("locks") != LOCKS:
        raise SchemaError("locks lệch (NO-GO/isp0/0-18/freeze phải nguyên)")
    prov = data.get("provenance")
    if not isinstance(prov, dict) or prov.get("adapter_kind") not in ("candidate", "synthetic_selftest"):
        raise SchemaError("provenance.adapter_kind không hợp lệ")
    if prov["adapter_kind"] == "candidate":
        root = str(prov.get("candidate_root", "")).lower()
        ckpt = str(prov.get("checkpoint", "")).strip().lower()
        if not root or any(t in root for t in FORBIDDEN_CANDIDATE_TOKENS):
            raise SchemaError("candidate_root bị cấm/thiếu (mock/synthetic/RC1)")
        if not ckpt or ckpt in ("unknown", "none", "null") or "mock" in ckpt:
            raise SchemaError("checkpoint thiếu/không hợp lệ")
    cases = data.get("cases")
    if not isinstance(cases, list):
        raise SchemaError("cases không phải list")
    expected_ids = [c["case_id"] for c in matrix["cases"]]
    ids = [c.get("case_id") if isinstance(c, dict) else None for c in cases]
    if ids != expected_ids:
        raise SchemaError(f"case_id list lệch/thiếu/trùng/thừa: {ids}")
    for c in cases:
        if c.get("status") not in STATUSES:
            raise SchemaError(f"{c['case_id']}: status không hợp lệ {c.get('status')!r}")
        if not isinstance(c.get("executed"), bool):
            raise SchemaError(f"{c['case_id']}: executed phải là bool thật, thấy {c.get('executed')!r}")
        if c["status"] == "BLOCKED" and c["executed"] is not False:
            raise SchemaError(f"{c['case_id']}: BLOCKED phải executed=false")
        if c["status"] in ("PASS", "FAIL", "ERROR") and c["executed"] is not True:
            raise SchemaError(f"{c['case_id']}: {c['status']} phải executed=true")
        if c.get("actual") is not None:
            check_observation(c["actual"], c["case_id"])
    counts = data.get("counts")
    if not isinstance(counts, dict):
        raise SchemaError("counts thiếu")
    for s in STATUSES:
        want = sum(1 for c in cases if c["status"] == s)
        if counts.get(s) != want or not is_int(counts.get(s)):
            raise SchemaError(f"counts.{s} lệch: ghi {counts.get(s)!r}, thật {want}")
    if counts.get("executed") != sum(1 for c in cases if c["executed"] is True):
        raise SchemaError("counts.executed lệch")
    if counts.get("total") != 17:
        raise SchemaError("counts.total phải là 17")
    verdict = data.get("verdict")
    all_pass = counts["PASS"] == 17 and counts["executed"] == 17
    if prov["adapter_kind"] == "candidate":
        want = "PASS" if all_pass else ("FAIL" if counts["FAIL"] or counts["ERROR"] else "BLOCKED")
        if verdict != want:
            raise SchemaError(f"verdict candidate lệch: ghi {verdict!r}, thật {want!r}")
    else:
        if verdict == "PASS" or not str(verdict).startswith("SELFTEST_"):
            raise SchemaError("self-test không được mang verdict candidate PASS")
    # re-evaluate: status PASS/FAIL phải khớp observation, chống ghi tay
    for c in cases:
        if c["status"] in ("PASS", "FAIL") and isinstance(c.get("actual"), dict):
            ok = EVALUATORS[c["case_id"]](c["actual"]) is True
            if ok != (c["status"] == "PASS"):
                raise SchemaError(f"{c['case_id']}: status {c['status']} không khớp observation")


def load_result_strict(path: Path) -> dict:
    def reject_const(x):
        raise SchemaError(f"hằng số JSON không hợp lệ: {x}")
    return json.loads(Path(path).read_text(encoding="utf-8"), parse_constant=reject_const)


# ---------------------------------------------------------------- candidate adapter
def discover_candidate_root(raw: Path) -> Path:
    root = raw.expanduser().resolve()
    lowered = str(root).lower()
    for token in FORBIDDEN_CANDIDATE_TOKENS:
        if token in lowered:
            raise BlockedError(f"candidate root chứa token bị cấm '{token}': không chạy mock/synthetic/RC1")
    if not root.is_dir():
        raise BlockedError(f"candidate root không tồn tại: {root}")
    if PACK_ROOT == root or PACK_ROOT in root.parents:
        raise BlockedError("candidate root nằm trong regression pack — từ chối")
    def is_root(p: Path) -> bool:
        return (p / "s8_integration").is_dir() and (p / "04_LCD_SIMULATOR").is_dir()
    if is_root(root):
        return root
    children = [p for p in sorted(root.iterdir()) if p.is_dir() and is_root(p)]
    if len(children) == 1:
        return children[0]
    raise BlockedError(
        f"không xác định duy nhất candidate root dưới {root} "
        f"(cần s8_integration/ + 04_LCD_SIMULATOR/, thấy {len(children)} ứng viên)")


def candidate_tree_digest(root: Path) -> dict:
    h = hashlib.sha256()
    n = 0
    for sub in ("s8_integration", "04_LCD_SIMULATOR"):
        for p in sorted((root / sub).rglob("*")):
            if p.is_symlink() or not p.is_file():
                continue
            n += 1
            if n > 5000:
                raise BlockedError("candidate tree quá 5000 file trong phạm vi hash — dừng fail-closed")
            h.update(p.relative_to(root).as_posix().encode())
            h.update(b"\0")
            h.update(hashlib.sha256(p.read_bytes()).digest())
    return {"files_hashed": n, "tree_sha256": h.hexdigest(),
            "scope": "s8_integration/ + 04_LCD_SIMULATOR/ (file thường, không symlink)"}


class CandidateAdapter:
    """Adapter thật cho RC2: import code candidate, không stub, dữ liệu tmp synthetic.

    Staging/session fixture là dữ liệu đầu vào synthetic (như probe RC1);
    code dưới test là của candidate. Thiếu deps -> BlockedError, không vá stub.
    """

    def __init__(self, root: Path):
        self.root = root
        self.s8 = root / "s8_integration"
        for p in (str(root), str(self.s8)):
            if p not in sys.path:
                sys.path.insert(0, p)
        self._mods: dict = {}

    def mod(self, name: str):
        if name not in self._mods:
            try:
                self._mods[name] = importlib.import_module(name)
            except Exception as e:
                raise BlockedError(f"import {name} fail (không stub): {type(e).__name__}: {e}") from e
        return self._mods[name]

    # ---- staging fixture (dữ liệu synthetic, code candidate) ----
    def _staging_fixture(self, tmp: Path):
        staging = tmp / "staging"
        files = {}
        for i in range(53):
            files[f"mod_{i:02d}.py"] = f"# included {i}\n".encode()
        for i in range(111):
            d = ["perf_s1", "perf_s5", "perf_s7", "s2", "__pycache__", "logs_run"][i % 6]
            files[f"{d}/excl_{i:03d}.txt"] = f"excluded {i}\n".encode()
        lines = []
        for rel, content in sorted(files.items()):
            p = staging / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(content)
            lines.append(f"{hashlib.sha256(content).hexdigest()}  {rel}")
        (staging / "MANIFEST.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return staging, files

    def case_a0(self, shared):
        ai = self.mod("applied_inventory")
        try:
            inv = ai.build_applied_inventory(self.s8 / "staging_integrated")
            return {"exception": None, "build_ok": True,
                    "counts": inv.get("counts") if isinstance(inv, dict) else None,
                    "reconciled": inv.get("reconciled") if isinstance(inv, dict) else None}
        except Exception as e:
            return {"exception": f"{type(e).__name__}: {e}", "build_ok": False, "counts": None}

    def case_a0b(self, shared):
        ai = self.mod("applied_inventory")
        json_manifest = self.s8 / "staging_164_manifest.json"
        sha_manifest = self.s8 / "staging_integrated" / "MANIFEST.sha256"
        if json_manifest.is_file():
            try:
                parsed = ai.load_golden_manifest(json_manifest)
                return {"manifest_present": True, "manifest_parse_ok": True,
                        "entry_count": len(parsed), "which": "staging_164_manifest.json"}
            except Exception as e:
                return {"manifest_present": True, "manifest_parse_ok": False,
                        "entry_count": 0, "which": "staging_164_manifest.json",
                        "exception": f"{type(e).__name__}: {e}"}
        if sha_manifest.is_file():
            lines = [ln for ln in sha_manifest.read_text(encoding="utf-8", errors="replace").splitlines()
                     if re.match(r"^[0-9a-fA-F]{64}\s+\S", ln.strip())]
            return {"manifest_present": True, "manifest_parse_ok": len(lines) >= 1,
                    "entry_count": len(lines), "which": "staging_integrated/MANIFEST.sha256"}
        return {"manifest_present": False, "manifest_parse_ok": False, "entry_count": 0, "which": None}

    def case_a10(self, shared):
        ai = self.mod("applied_inventory")
        with tempfile.TemporaryDirectory(prefix="rc2reg_") as td:
            staging, _ = self._staging_fixture(Path(td))
            (staging / "rogue_source.py").write_text("not in golden", encoding="utf-8")
            inv = ai.build_applied_inventory(staging)
            return {"reconciled": inv.get("reconciled"),
                    "rogue_named": "rogue_source.py" in json.dumps(inv, default=str),
                    "applied_total": (inv.get("counts") or {}).get("applied_total")}

    def case_a11(self, shared):
        ai = self.mod("applied_inventory")
        with tempfile.TemporaryDirectory(prefix="rc2reg_") as td:
            staging, _ = self._staging_fixture(Path(td))
            (staging / "mod_02.py").write_text("modified vs golden", encoding="utf-8")
            inv = ai.build_applied_inventory(staging)
            return {"reconciled": inv.get("reconciled"),
                    "modified_count": (inv.get("counts") or {}).get("modified_from_golden_count")}

    def case_a12(self, shared):
        ai = self.mod("applied_inventory")
        with tempfile.TemporaryDirectory(prefix="rc2reg_") as td:
            tmp = Path(td)
            staging, _ = self._staging_fixture(tmp)
            dest = tmp / "t3" / "staging_integrated"
            inv = ai.apply_staging_tree(staging, dest)
            (dest / "evil.pyc").write_bytes(b"x")
            try:
                os.symlink("/etc/hostname", dest / "link.txt")
            except OSError as e:
                raise BlockedError(f"không tạo được symlink fixture: {e}") from e
            ver = ai.verify_applied_tree(dest, inv)
            return {"ok": ver.get("ok"), "unexpected": ver.get("unexpected")}

    def case_a13(self, shared):
        ai = self.mod("applied_inventory")
        with tempfile.TemporaryDirectory(prefix="rc2reg_") as td:
            gm = Path(td) / "g.json"
            gm.write_text(json.dumps({"files": {"./a.py": "a" * 64, ".hidden/b.py": "b" * 64,
                                                 "../evil.py": "c" * 64, "a.py": "d" * 64}}),
                          encoding="utf-8")
            try:
                parsed = ai.load_golden_manifest(gm)
            except Exception as e:
                return {"rejected": True, "mangled": False, "preserved_exact": False,
                        "dup_not_overwritten": False, "exception": f"{type(e).__name__}: {e}"}
            preserved = set(parsed) == {"a.py", ".hidden/b.py", "../evil.py"}
            return {"rejected": False, "preserved_exact": preserved,
                    "dup_not_overwritten": parsed.get("a.py") == "a" * 64,
                    "mangled": not preserved, "parsed_keys": sorted(parsed)}

    def case_a14(self, shared):
        ai = self.mod("applied_inventory")
        with tempfile.TemporaryDirectory(prefix="rc2reg_") as td:
            tmp = Path(td)
            staging, files = self._staging_fixture(tmp)
            dest = tmp / "t3" / "staging_integrated"
            inv = ai.apply_staging_tree(staging, dest)
            outside = tmp / "outside"
            outside.mkdir()
            (outside / "mod_00.py").write_bytes(files["mod_00.py"])
            try:
                r = ai.rollback_applied_tree(tmp / "t3", inv, staging_dir_name="../outside")
                return {"outside_kept": (outside / "mod_00.py").exists(),
                        "removed": r.get("removed") if isinstance(r, dict) else None,
                        "refused": False}
            except Exception as e:
                return {"outside_kept": (outside / "mod_00.py").exists(), "refused": True,
                        "exception": f"{type(e).__name__}: {e}"}

    def _gate_report(self, shared):
        if "_gate" not in shared:
            intake_dir = self.s8 / "intake_sandbox"
            if str(intake_dir) not in sys.path:
                sys.path.insert(0, str(intake_dir))
            gate = self.mod("intake_gate02_runner")
            with tempfile.TemporaryDirectory(prefix="rc2reg_gate_") as td:
                try:
                    snap = gate.make_synthetic_snapshot(Path(td) / "snap_unsigned", variant="go")
                    rep = gate.intake(snap, do_import=True, full_dry_run=False)
                    by = {x["check"]: x["ok"] for x in rep["checks"]}
                    shared["_gate"] = {"exception": None, "verdict": rep.get("verdict"),
                                       "owner_sign_off": by.get("owner_sign_off"),
                                       "dry_run_merge_apply": by.get("dry_run_merge_apply"),
                                       "rollback_dry_run_temp": by.get("rollback_dry_run_temp")}
                except Exception as e:
                    shared["_gate"] = {"exception": f"{type(e).__name__}: {e}", "verdict": None,
                                       "owner_sign_off": None}
        return shared["_gate"]

    def case_a15(self, shared):
        g = self._gate_report(shared)
        return {"exception": g["exception"], "verdict": g["verdict"],
                "owner_sign_off": g["owner_sign_off"]}

    def case_a16(self, shared):
        g = self._gate_report(shared)
        if g["exception"] is not None:
            raise BlockedError(f"phụ thuộc A15: intake crash ({g['exception']}) — chưa executed")
        return {"dry_run_merge_apply": g.get("dry_run_merge_apply"),
                "rollback_dry_run_temp": g.get("rollback_dry_run_temp")}

    def case_b7(self, shared):
        if os.name != "posix":
            raise BlockedError("B7 chỉ verify trên POSIX/fcntl; Windows msvcrt UNVERIFIED")
        pl = self.mod("portable_lock")
        with tempfile.TemporaryDirectory(prefix="rc2reg_") as td:
            lockp = Path(td) / "x.lock"
            fd1 = pl.acquire_lock_fd(lockp, timeout_s=1.0)
            split = False
            try:
                os.rename(lockp, Path(td) / "x.lock.old")
                try:
                    fd2 = pl.acquire_lock_fd(lockp, timeout_s=0.5)
                    split = True
                    pl.release_lock_fd(fd2)
                except Exception:
                    split = False
            finally:
                pl.release_lock_fd(fd1)
            return {"split_brain": split, "backend": getattr(pl, "LOCK_BACKEND", None)}

    # ---- session helpers ----
    def _session(self):
        ss = self.mod("04_LCD_SIMULATOR.session_storage")
        try:
            import numpy as np
            from PIL import Image
        except Exception as e:
            raise BlockedError(f"thiếu numpy/PIL cho fixture session: {e}") from e
        return ss, np, Image

    def _sample(self, ss, np, Image, tmp: Path):
        sdir = tmp / "samples"
        sdir.mkdir(parents=True, exist_ok=True)
        rgb = np.full((400, 600, 3), 128, dtype=np.uint8)
        src = sdir / "SCENE_00.jpg"
        Image.fromarray(rgb).save(src, format="JPEG", quality=95)
        return ss.load_sample_readonly(src)

    def _export(self, ss, storage, sample, **kw):
        args = dict(pixels_u8=sample.full_rgb_u8, sample=sample, look_id="stock",
                    look_label="STOCK", strength_pct=0, params={},
                    af_x=.5, af_y=.5, af_w=.1, af_h=.1, hist_luma_median=128)
        args.update(kw)
        return storage.export_capture(**args)

    def _session_with_bad_files(self, tmp: Path):
        ss, np, Image = self._session()
        sample = self._sample(ss, np, Image, tmp)
        sess = tmp / "sess"
        st = ss.SessionStorage(sess)
        rec = self._export(ss, st, sample)
        (sess / "captures" / "strange.tmp").write_bytes(b"user tmp data")
        badjpg = sess / "captures" / "SIM_9998_BAD.jpg"
        badjpg.write_bytes(b"\xff\xd8corrupt")
        (sess / "captures" / "SIM_9998_BAD.json").write_text(json.dumps(
            {**rec.to_dict(), "shot_id": "SIM_9998_BAD",
             "jpeg_rel": "captures/SIM_9998_BAD.jpg",
             "meta_rel": "captures/SIM_9998_BAD.json"}), encoding="utf-8")
        (sess / "session_index.json").write_text("{corrupt", encoding="utf-8")
        ss.SessionStorage(sess)  # recovery/cleanup
        return sess, badjpg

    def case_c4(self, shared):
        with tempfile.TemporaryDirectory(prefix="rc2reg_") as td:
            sess, _ = self._session_with_bad_files(Path(td))
            return {"strange_tmp_kept": (sess / "captures" / "strange.tmp").exists()}

    def case_c7(self, shared):
        with tempfile.TemporaryDirectory(prefix="rc2reg_") as td:
            _, badjpg = self._session_with_bad_files(Path(td))
            return {"corrupt_jpeg_in_captures": badjpg.exists()}

    def case_c11(self, shared):
        ss, np, Image = self._session()
        with tempfile.TemporaryDirectory(prefix="rc2reg_") as td:
            tmp = Path(td)
            sample = self._sample(ss, np, Image, tmp)
            st = ss.SessionStorage(tmp / "sess_crash")
            st._save_index = lambda: (_ for _ in ()).throw(OSError("simulated crash in index save"))
            raised = False
            try:
                self._export(ss, st, sample)
            except OSError:
                raised = True
            left = sorted(p.name for p in (tmp / "sess_crash" / "captures").glob("*"))
            return {"raised": raised, "left": left, "shots": len(st.shots),
                    "committed_pair": any(n.endswith(".jpg") for n in left)
                    and any(n.endswith(".json") for n in left)}

    def case_c19(self, shared):
        ss, np, Image = self._session()
        with tempfile.TemporaryDirectory(prefix="rc2reg_") as td:
            tmp = Path(td)
            sample = self._sample(ss, np, Image, tmp)
            st = ss.SessionStorage(tmp / "sess_af")
            try:
                rec = self._export(ss, st, sample, af_x=float("nan"), af_w=float("inf"))
            except Exception as e:
                return {"rejected": True, "has_valid_af": False,
                        "exception": f"{type(e).__name__}: {e}"}
            return {"rejected": False, "has_valid_af": bool(ss.has_valid_af_frame(rec)),
                    "af": [rec.af_x, rec.af_y, rec.af_w, rec.af_h],
                    "af_source": getattr(rec, "af_source", None)}

    # ---- input ----
    def case_d2(self, shared):
        idisp = self.mod("04_LCD_SIMULATOR.input_dispatch")
        coords = idisp.LCDCoordinateSystem()
        land = coords.norm_to_lcd(1, 1, (0, 0, 639, 426))
        port = coords.norm_to_lcd(1, 1, (178, 0, 284, 426))
        return {"land_x": int(land[0]), "land_y": int(land[1]),
                "port_x": int(port[0]), "port_y": int(port[1])}

    def case_d7(self, shared):
        idisp = self.mod("04_LCD_SIMULATOR.input_dispatch")
        r = idisp.TouchGestureRecognizer()
        s_nan = r.on_zoom(320, 240, float("nan")).scale
        s_inf = r.on_zoom(320, 240, float("inf")).scale
        # scale không hữu hạn là defect: ghi chuỗi để observation JSON sạch,
        # evaluator is_number sẽ FAIL đúng (chuỗi không phải số).
        def clean(v):
            return v if is_number(v) else f"non-finite:{v!r}"
        return {"scale_nan": clean(s_nan), "scale_inf": clean(s_inf)}

    def case_d8(self, shared):
        idisp = self.mod("04_LCD_SIMULATOR.input_dispatch")
        r = idisp.TouchGestureRecognizer()
        r.on_press(100, 100, timestamp_ms=0)
        r.on_press(500, 400, timestamp_ms=10)
        ev = r.on_release(500, 400, timestamp_ms=60)
        return {"start_xy": [int(ev.start_xy[0]), int(ev.start_xy[1])]}


# ---------------------------------------------------------------- self-test
def run_selftest(matrix: dict) -> int:
    sys.path.insert(0, str(PACK_ROOT / "fixtures_synthetic"))
    import synthetic_adapters as syn  # fixture synthetic, tách riêng, không phải candidate

    failures = []

    def expect(name, cond):
        print(f"{'OK  ' if cond else 'FAIL'} selftest {name}")
        if not cond:
            failures.append(name)

    good = run_cases(syn.GoodSyntheticAdapter(), matrix,
                     {"adapter_kind": "synthetic_selftest", "fixture": "GoodSyntheticAdapter"},
                     "SELFTEST_PASS_NOT_CANDIDATE", "SELFTEST_FAIL_NOT_CANDIDATE")
    expect("good synthetic 17 PASS, verdict gắn nhãn selftest",
           good["counts"]["PASS"] == 17 and good["verdict"] == "SELFTEST_PASS_NOT_CANDIDATE")
    validate_result(good, matrix)

    broken = run_cases(syn.BrokenSyntheticAdapter(), matrix,
                       {"adapter_kind": "synthetic_selftest", "fixture": "BrokenSyntheticAdapter"},
                       "SELFTEST_PASS_NOT_CANDIDATE", "SELFTEST_FAIL_NOT_CANDIDATE")
    expect("broken synthetic (mô phỏng observation RC1) bị bắt: 16 FAIL + 1 BLOCKED (A16 dây chuyền)",
           broken["counts"]["FAIL"] == 16 and broken["counts"]["BLOCKED"] == 1
           and broken["verdict"] == "SELFTEST_FAIL_NOT_CANDIDATE")
    validate_result(broken, matrix)

    # truthiness/schema negatives — mỗi bản sao hỏng phải bị validate reject
    import copy
    def rejects(name, mutate):
        data = copy.deepcopy(good)
        data["provenance"] = {"adapter_kind": "candidate",
                              "candidate_root": "/tmp/rc2_candidate", "checkpoint": "abc123"}
        data["verdict"] = "PASS"
        mutate(data)
        try:
            validate_result(data, matrix)
            expect(name, False)
        except SchemaError:
            expect(name, True)

    rejects("executed='false' (chuỗi) bị reject",
            lambda d: d["cases"][0].update(executed="false"))
    rejects("executed=1 (int) bị reject",
            lambda d: d["cases"][0].update(executed=1))
    rejects("PASS nhưng executed=false bị reject",
            lambda d: d["cases"][0].update(executed=False))
    rejects("counts ghi sai bị reject",
            lambda d: d["counts"].update(PASS=17, FAIL=0, executed=16))
    rejects("case trùng/thiếu bị reject",
            lambda d: d["cases"].__setitem__(1, dict(d["cases"][0])))
    rejects("verdict PASS khi có FAIL bị reject",
            lambda d: (d["cases"][0].update(status="FAIL", actual={"exception": "x", "build_ok": False, "counts": None}),
                       d["counts"].update(PASS=16, FAIL=1)))
    rejects("status PASS nhưng observation FAIL bị reject (ghi tay)",
            lambda d: d["cases"][0].update(actual={"exception": "x", "build_ok": False, "counts": None}))
    rejects("candidate reference_mock bị reject",
            lambda d: d["provenance"].update(candidate_root="/tmp/reference_mock"))
    rejects("checkpoint unknown bị reject",
            lambda d: d["provenance"].update(checkpoint="unknown"))
    rejects("locks bị nới (isp=1) bị reject",
            lambda d: d["locks"].update(isp_sync_gate=1))
    rejects("owner_sign_off='false' chuỗi trong A15 observation -> FAIL khi re-evaluate",
            lambda d: [c.update(actual={**c["actual"], "owner_sign_off": "false"})
                       for c in d["cases"] if c["case_id"] == "RC2-REG-A15"])

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "bad.json"
        p.write_text('{"x": NaN}', encoding="utf-8")
        try:
            load_result_strict(p)
            expect("JSON chứa NaN bị reject", False)
        except SchemaError:
            expect("JSON chứa NaN bị reject", True)

    # candidate discovery refusals (không chạy candidate nào)
    for name, path in (("reference_mock path bị từ chối", "/tmp/reference_mock"),
                       ("RC1 QA path bị từ chối (không rerun RC1)", "/tmp/HOANG_A7C_RC1_QA/rc1")):
        try:
            discover_candidate_root(Path(path))
            expect(name, False)
        except BlockedError:
            expect(name, True)

    print(f"SELFTEST {'PASS' if not failures else 'FAIL'}: "
          f"{'mọi kỳ vọng đạt' if not failures else failures} "
          f"(synthetic only — không phải bằng chứng candidate, locks NO-GO/isp0/0-18 giữ nguyên)")
    return 0 if not failures else 1


# ---------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--candidate", type=Path, help="root candidate RC2 (chứa s8_integration/ + 04_LCD_SIMULATOR/)")
    ap.add_argument("--checkpoint", help="checkpoint/commit của candidate (bắt buộc với --candidate)")
    ap.add_argument("--out", type=Path, help="file JSON kết quả")
    ap.add_argument("--self-test", action="store_true", help="chạy self-test synthetic (không phải candidate)")
    ap.add_argument("--validate", type=Path, help="validate một file kết quả có sẵn (fail-closed)")
    args = ap.parse_args(argv)
    matrix = load_matrix()

    if args.self_test:
        return run_selftest(matrix)
    if args.validate:
        try:
            data = load_result_strict(args.validate)
            validate_result(data, matrix)
        except (SchemaError, json.JSONDecodeError, OSError) as e:
            print(f"INVALID: {e}")
            return 2
        print(f"VALID verdict={data['verdict']} counts={data['counts']}")
        return 0 if data["verdict"] == "PASS" else 1
    if not args.candidate:
        ap.error("cần --candidate + --checkpoint, hoặc --self-test, hoặc --validate")
    ckpt = (args.checkpoint or "").strip()
    if not ckpt or ckpt.lower() in ("unknown", "none", "null") or "mock" in ckpt.lower():
        print("BLOCKED: --checkpoint bắt buộc và phải là checkpoint thật của candidate")
        return 2
    try:
        root = discover_candidate_root(args.candidate)
        digest = candidate_tree_digest(root)
    except BlockedError as e:
        print(f"BLOCKED: {e}")
        return 2
    provenance = {
        "adapter_kind": "candidate",
        "candidate_root": str(root),
        "checkpoint": ckpt,
        "tree": digest,
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "note_vi": "Kết quả chỉ nói về đúng checkpoint/root này; không suy sang RC1 hay body thật (0/18, NO-GO).",
    }
    t0 = time.monotonic()
    result = run_cases(CandidateAdapter(root), matrix, provenance, "PASS", "FAIL")
    result["elapsed_s"] = round(time.monotonic() - t0, 3)
    validate_result(result, matrix)
    out = args.out or Path.cwd() / "rc2_regression_result.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for c in result["cases"]:
        print(f"{c['status']:7} {c['case_id']} {c['detail']}".rstrip())
    print(f"VERDICT {result['verdict']} counts={result['counts']} -> {out}")
    print("Locks: REAL CAMERA NO-GO, isp_sync_gate=0, body 0/18, freeze ACTIVE — "
          "PASS ở đây không mở GATE-02/body.")
    return 0 if result["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
