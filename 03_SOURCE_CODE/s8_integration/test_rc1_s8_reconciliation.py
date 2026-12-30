"""RC1 S8 Windows Lock, Applied Inventory Reconciliation, Provenance & GATE-02 tests."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

S8_ROOT = Path(__file__).resolve().parent
REPO_ROOT = S8_ROOT.parent
STAGING_ROOT = S8_ROOT / "staging_integrated"

for p in (S8_ROOT, S8_ROOT / "adapters", S8_ROOT / "intake_sandbox", STAGING_ROOT, REPO_ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import portable_lock
import applied_inventory as ai
import app.core as real_core
import app_core_s8_adapter as adapter
import intake_gate02_runner as gate02
from shot_store import Conflict, ShotStore

EXPECTED_APP_CORE_LF_SHA256 = (
    "7eebd725e455999ffddc6a11c2cc9d126f62b91c774f327baac0abff209ad774"
)


# ---------------------------------------------------------------------------
# III.1 — Cross-platform file lock tests (Windows msvcrt & POSIX fcntl)
# ---------------------------------------------------------------------------

def test_portable_lock_backend_matches_platform():
    if os.name == "nt":
        assert portable_lock.LOCK_BACKEND == "msvcrt"
    else:
        assert portable_lock.LOCK_BACKEND == "fcntl"


def test_portable_lock_contention_and_release(tmp_path: Path):
    lock_file = tmp_path / ".rc1.lock"
    with portable_lock.portable_file_lock(lock_file, timeout_s=1.0) as fd1:
        assert fd1 >= 0
        # Contending acquire on another handle must time out fail-closed
        with pytest.raises(TimeoutError):
            with portable_lock.portable_file_lock(lock_file, timeout_s=0.15, poll_interval_s=0.01):
                pass
    # After exit, lock must be released and immediately re-acquirable
    with portable_lock.portable_file_lock(lock_file, timeout_s=0.5) as fd2:
        assert fd2 >= 0


def test_portable_lock_releases_on_exception(tmp_path: Path):
    lock_file = tmp_path / ".exc.lock"

    class _Boom(RuntimeError):
        pass

    with pytest.raises(_Boom):
        with portable_lock.portable_file_lock(lock_file, timeout_s=1.0):
            raise _Boom("simulated failure inside critical section")

    # Lock must have been unlocked & closed in finally
    with portable_lock.portable_file_lock(lock_file, timeout_s=0.5) as fd:
        assert fd >= 0


def test_portable_lock_concurrent_thread_serialization(tmp_path: Path):
    lock_file = tmp_path / ".concurrent.lock"
    events: list[str] = []

    def holder():
        with portable_lock.portable_file_lock(lock_file, timeout_s=2.0):
            events.append("holder_acquired")
            time.sleep(0.25)
            events.append("holder_releasing")

    t = threading.Thread(target=holder)
    t.start()
    while "holder_acquired" not in events:
        time.sleep(0.01)

    t0 = time.monotonic()
    with portable_lock.portable_file_lock(lock_file, timeout_s=2.0, poll_interval_s=0.01):
        elapsed = time.monotonic() - t0
        events.append("waiter_acquired")
    t.join(timeout=2.0)

    assert elapsed >= 0.15
    assert events == ["holder_acquired", "holder_releasing", "waiter_acquired"]


def test_shot_store_uses_portable_lock_on_windows(tmp_path: Path):
    store = ShotStore(tmp_path / "store", lock_timeout_s=0.2)
    valid_cube = (
        b'TITLE "rc1"\nLUT_3D_SIZE 2\n'
        b"0 0 0\n1 0 0\n0 1 0\n1 1 0\n0 0 1\n1 0 1\n0 1 1\n1 1 1\n"
    )
    store.import_cube("rc1_look", "v0", valid_cube, {"source": "test"})
    # Hold the store lock externally and verify ShotStore fails closed with STORE_LOCK_TIMEOUT
    lock_path = tmp_path / "store" / ".store.lock"
    with portable_lock.portable_file_lock(lock_path, timeout_s=1.0):
        with pytest.raises(Conflict) as exc_info:
            store.import_cube("rc1_look", "v1", valid_cube, {"source": "test"})
        assert exc_info.value.code == "STORE_LOCK_TIMEOUT"
    # After lock release, import succeeds
    store.import_cube("rc1_look", "v1", valid_cube, {"source": "test"})
    assert store.current_cube("rc1_look")["version"] == "v1"


# ---------------------------------------------------------------------------
# III.3 — Applied Inventory reconciliation, tamper detection & rollback cycle
# ---------------------------------------------------------------------------

def _make_clean_164_staging(base: Path) -> Path:
    """Build an isolated clean 164-golden / 111-excluded / 53+1=54-applied tree."""
    staging = base / "clean_staging"
    staging.mkdir(parents=True, exist_ok=True)
    files: dict[str, bytes] = {"integrated.py": b"# integrated entry\n"}
    for i in range(52):
        files[f"mod_{i:02d}.py"] = f"# included {i}\n".encode()
    excl_dirs = ("perf_s1", "perf_s5", "perf_s7", "s2", "__pycache__", "logs_run")
    for i in range(111):
        files[f"{excl_dirs[i % len(excl_dirs)]}/excl_{i:03d}.txt"] = (
            f"excluded {i}\n".encode()
        )
    lines: list[str] = []
    for rel, content in sorted(files.items()):
        p = staging / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)
        lines.append(f"{hashlib.sha256(content).hexdigest()}  {rel}")
    (staging / "MANIFEST.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return staging


def test_applied_inventory_dynamic_reconciliation(tmp_path: Path):
    # 1. Real STAGING_ROOT: golden 164 preserved untouched; with RC2.1
    #    CANDIDATE_APPLIED_MANIFEST.json + LF normalization, packaged tree
    #    reconciles cleanly (0 anomalies, 5 declared intentional patches), while
    #    strict golden-only mode (use_candidate_manifest=False) still transparently
    #    reports the 5 intentionally patched files.
    golden_entries = ai.load_golden_manifest(STAGING_ROOT / "MANIFEST.sha256")
    real_inv = ai.build_applied_inventory(STAGING_ROOT)
    assert ai.verify_inventory_digest(real_inv) is True
    assert real_inv["counts"]["golden_total"] == len(golden_entries) == 164
    assert real_inv["counts"]["excluded_count"] == 111
    assert real_inv["counts"]["included_golden_count"] == 53
    assert real_inv["counts"]["extra_applied_count"] == 1
    assert real_inv["counts"]["applied_total"] == 54
    assert real_inv["counts"]["missing_from_staging_count"] == 0
    assert real_inv["counts"]["intentional_patches_count"] == 5
    assert real_inv["counts"]["modified_from_golden_count"] == 0
    assert real_inv["reconciled"] is True
    assert len(ai.load_golden_manifest(S8_ROOT / "staging_164_manifest.json")) == len(golden_entries)

    pure_inv = ai.build_applied_inventory(STAGING_ROOT, use_candidate_manifest=False)
    assert pure_inv["reconciled"] is False
    assert pure_inv["counts"]["modified_from_golden_count"] == 5

    # 2. Clean 164/111/53+1=54 tree reconciles cleanly with zero anomalies.
    clean_staging = _make_clean_164_staging(tmp_path)
    inv = ai.build_applied_inventory(clean_staging)
    assert inv["reconciled"] is True
    assert ai.verify_inventory_digest(inv) is True
    counts = inv["counts"]
    assert counts["golden_total"] == 164
    assert counts["included_golden_count"] + counts["excluded_count"] == counts["golden_total"]
    assert counts["applied_total"] == counts["included_golden_count"] + counts["extra_applied_count"] == 54
    assert counts["missing_from_staging_count"] == 0
    assert counts["anomaly_total"] == 0
    assert "MANIFEST.sha256" in inv["applied_files"]

    for rel in inv["excluded_by_policy"]:
        excluded, reason = ai.is_excluded_rel(rel)
        assert excluded is True and reason is not None
    assert set(inv["applied_files"]).isdisjoint(set(inv["excluded_by_policy"]))


def test_applied_inventory_tamper_detection(tmp_path: Path):
    inv = ai.build_applied_inventory(STAGING_ROOT)
    inv_path, sha_path = ai.write_applied_inventory(inv, tmp_path / "applied_inventory.json")
    assert inv_path.is_file() and sha_path.is_file()

    loaded = ai.load_and_verify_applied_inventory(inv_path)
    assert loaded["inventory_sha256"] == inv["inventory_sha256"]

    # Tamper with a file hash in JSON without updating inventory_sha256
    tampered = json.loads(inv_path.read_text(encoding="utf-8"))
    first_key = next(iter(tampered["applied_files"]))
    tampered["applied_files"][first_key] = "0" * 64
    inv_path.write_text(json.dumps(tampered, indent=2, sort_keys=True), encoding="utf-8")

    with pytest.raises(ValueError, match="tamper|mismatch"):
        ai.load_and_verify_applied_inventory(inv_path)


def test_apply_verify_rollback_cycle_and_tamper_refusal(tmp_path: Path):
    clean_staging = _make_clean_164_staging(tmp_path)
    target = tmp_path / "sandbox"
    staging_dest = target / "staging_integrated"
    inv = ai.apply_staging_tree(clean_staging, staging_dest)
    inv_path, _ = ai.write_applied_inventory(inv, tmp_path / "applied_inventory.json")

    # Verify passes on clean applied tree
    ver = ai.verify_applied_tree(staging_dest, inv)
    assert ver["ok"] is True
    assert ver["expected_count"] == len(inv["applied_files"])
    assert ver["present_count"] == len(inv["applied_files"])
    assert ver["missing"] == [] and ver["mismatch"] == [] and ver["unexpected"] == []

    # Rollback CLI dry-run keeps files intact
    cmd_dry = [
        sys.executable,
        str(S8_ROOT / "rollback_s8_staging.py"),
        str(target),
        "--applied-inventory",
        str(inv_path),
        "--dry-run",
    ]
    out_dry = json.loads(subprocess.check_output(cmd_dry, text=True))
    assert out_dry["ok"] is True
    assert out_dry["removed"] == len(inv["applied_files"])
    assert staging_dest.is_dir()

    # Real rollback removes all applied files and staging_integrated dir
    cmd_real = cmd_dry[:-1]
    out_real = json.loads(subprocess.check_output(cmd_real, text=True))
    assert out_real["ok"] is True
    assert out_real["removed"] == len(inv["applied_files"])
    assert not staging_dest.exists()


def test_dynamic_reconciliation_on_synthetic_golden_manifest(tmp_path: Path):
    """Prove reconciliation works dynamically for ANY golden manifest size (no hardcoded 54/164)."""
    staging = tmp_path / "staging"
    (staging / "perf_s1").mkdir(parents=True)
    (staging / "s2").mkdir(parents=True)
    files = {
        "alpha.py": b"print('alpha')\n",
        "beta.py": b"print('beta')\n",
        "perf_s1/bench.json": b"{}\n",
        "s2/report.md": b"# report\n",
    }
    manifest_lines = []
    for rel, content in sorted(files.items()):
        p = staging / rel
        p.write_bytes(content)
        manifest_lines.append(f"{hashlib.sha256(content).hexdigest()}  {rel}")
    (staging / "MANIFEST.sha256").write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")

    inv = ai.build_applied_inventory(staging)
    assert inv["reconciled"] is True
    assert inv["counts"]["golden_total"] == 4
    assert inv["counts"]["excluded_count"] == 2
    assert inv["counts"]["included_golden_count"] == 2
    assert inv["counts"]["extra_applied_count"] == 1
    assert inv["counts"]["applied_total"] == 3


# ---------------------------------------------------------------------------
# III.4 — app/core.py provenance & read-only integrity
# ---------------------------------------------------------------------------

def test_app_core_provenance_and_readonly_adapter(tmp_path: Path):
    core_path = REPO_ROOT / "app" / "core.py"
    raw_before = core_path.read_bytes()
    raw_sha_before = hashlib.sha256(raw_before).hexdigest()
    lf_sha = hashlib.sha256(raw_before.replace(b"\r\n", b"\n")).hexdigest()

    # Exact canonical LF SHA-256 provenance check
    assert lf_sha == EXPECTED_APP_CORE_LF_SHA256

    # Exact API identity binding (no monkey-patching or shadowing of app.core)
    assert adapter.validate_custom_cube is real_core.validate_custom_cube
    assert adapter.LookManager is real_core.LookManager

    # Exercise adapter operations in isolated state dir and verify app/core.py untouched
    os.environ["A7C_GATE02_ADAPTER_STATE"] = str(tmp_path / "adapter_state")
    cube_bytes = (
        b'TITLE "prov"\nLUT_3D_SIZE 2\n'
        b"0 0 0\n1 0 0\n0 1 0\n1 1 0\n0 0 1\n1 0 1\n0 1 1\n1 1 1\n"
    )
    assert adapter.validate_cube(cube_bytes) is not None
    adapter.import_cube("prov_test", "v1", cube_bytes)
    assert adapter.rollback_cube("prov_test")

    raw_after = core_path.read_bytes()
    assert hashlib.sha256(raw_after).hexdigest() == raw_sha_before


# ---------------------------------------------------------------------------
# GATE-02 fail-closed check (NO-GO when OWNER_SIGN_OFF is unsigned)
# ---------------------------------------------------------------------------

def test_gate02_fail_closed_when_owner_signoff_unsigned(tmp_path: Path):
    clean_staging = _make_clean_164_staging(tmp_path)
    snap = gate02.make_synthetic_snapshot(tmp_path / "snap_unsigned", variant="go")
    # Synthetic snapshot has no OWNER_SIGNED_OFF marker -> must be NO-GO
    report = gate02.intake(
        snap, do_import=True, full_dry_run=False, staging_root=clean_staging
    )
    checks_by_name = {c["check"]: c for c in report["checks"]}

    assert report["verdict"] == "NO-GO"
    assert checks_by_name["owner_sign_off"]["ok"] is False
    # Meanwhile dry_run_merge_apply and applied_inventory_summary must succeed cleanly
    assert checks_by_name["dry_run_merge_apply"]["ok"] is True
    assert checks_by_name["rollback_dry_run_temp"]["ok"] is True
    summary = report["meta"]["applied_inventory_summary"]
    assert summary["reconciled"] is True
    assert summary["counts"]["applied_total"] == report["meta"]["applied_staging_files"]
