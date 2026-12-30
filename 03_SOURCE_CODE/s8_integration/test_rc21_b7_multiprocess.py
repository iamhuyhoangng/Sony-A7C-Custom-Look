"""RC2.1 Section II (B7) & Section I (A16) Real Multi-Process Windows & Packaged Tree Tests.

Spawns real independent Python OS processes via subprocess.Popen in isolated
temp directories on Windows to prove:
(a) Process 2 cannot acquire lock while Process 1 holds it.
(b) Process 2 cannot unlink/replace lock file while Process 1 holds it (Windows
    OS non-delete-sharing semantics).
(c) Even under forced file rotation (FILE_SHARE_DELETE handle), GetFileInformationByHandle
    immediately detects loss of ownership (verify_lock_held=False, LockLostError),
    and Process 1 aborts before committing (0 split-brain commits).
(d) A16 apply, verify, rollback, and GATE-02 intake dry_run_merge_apply PASS on
    the REAL packaged s8_integration/staging_integrated/ tree via
    CANDIDATE_APPLIED_MANIFEST.json while golden S8 stays 100% immutable.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

S8_ROOT = Path(__file__).resolve().parent
REPO_ROOT = S8_ROOT.parent
STAGING_ROOT = S8_ROOT / "staging_integrated"

for _p in (S8_ROOT, S8_ROOT / "intake_sandbox", STAGING_ROOT, REPO_ROOT):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import applied_inventory as ai
import intake_gate02_runner as gate02
import portable_lock as pl


def test_b7_windows_real_separate_os_processes_mutual_exclusion(tmp_path: Path):
    """(a) Real Process 1 & Process 2 (distinct OS PIDs) enforce mutual exclusion."""
    lockp = tmp_path / "b7_xproc.lock"
    ready_file = tmp_path / "p1_ready.txt"
    release_file = tmp_path / "p1_release.txt"

    p1_code = f"""
import os, pathlib, sys, time
sys.path.insert(0, {str(S8_ROOT)!r})
import portable_lock as pl
lp = pathlib.Path({str(lockp)!r})
fd = pl.acquire_lock_fd(lp, timeout_s=3.0)
assert pl.verify_lock_held(lp, fd) is True
pathlib.Path({str(ready_file)!r}).write_text(str(os.getpid()), encoding='utf-8')
deadline = time.monotonic() + 10.0
while not pathlib.Path({str(release_file)!r}).exists() and time.monotonic() < deadline:
    time.sleep(0.02)
pl.assert_lock_held(lp, fd)
pl.release_lock_fd(fd)
print("P1_OK", os.getpid(), flush=True)
"""
    p2_code = f"""
import os, pathlib, sys
sys.path.insert(0, {str(S8_ROOT)!r})
import portable_lock as pl
lp = pathlib.Path({str(lockp)!r})
try:
    fd = pl.acquire_lock_fd(lp, timeout_s=0.25, poll_interval_s=0.01)
    pl.release_lock_fd(fd)
    print("P2_ACQUIRED_BAD", os.getpid(), flush=True)
    sys.exit(9)
except TimeoutError:
    print("P2_BLOCKED_OK", os.getpid(), flush=True)
"""
    p1 = subprocess.Popen(
        [sys.executable, "-c", p1_code],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        text=True,
    )
    try:
        deadline = time.monotonic() + 5.0
        while not ready_file.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert ready_file.exists(), "Process 1 did not acquire lock in time"
        p1_pid = int(ready_file.read_text(encoding="utf-8").strip())
        assert p1_pid != os.getpid()

        # Process 2 (separate OS process) MUST be blocked
        p2 = subprocess.run(
            [sys.executable, "-c", p2_code],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            text=True,
            timeout=10,
        )
        assert p2.returncode == 0, f"P2 stderr={p2.stderr} stdout={p2.stdout}"
        assert "P2_BLOCKED_OK" in p2.stdout
        p2_pid = int(p2.stdout.strip().split()[-1])
        assert p2_pid != p1_pid

        # On Windows, external rename/unlink by another process MUST also be blocked
        if os.name == "nt":
            p_ren = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    (
                        f"import os, pathlib; "
                        f"lp = pathlib.Path({str(lockp)!r}); "
                        f"os.rename(lp, lp.with_suffix('.renamed'))"
                    ),
                ],
                capture_output=True,
                stdin=subprocess.DEVNULL,
                text=True,
                timeout=10,
            )
            assert p_ren.returncode != 0, "Windows OS must block renaming active lock file"
    finally:
        release_file.write_text("go", encoding="utf-8")
        out1, err1 = p1.communicate(timeout=10)
    assert p1.returncode == 0, f"P1 failed: {err1}"
    assert "P1_OK" in out1


def test_b7_forced_lock_rotation_aborts_before_commit_zero_split_brain(tmp_path: Path):
    """(b) If lock file is forcibly rotated/replaced, P1 detects LockLostError & aborts (0 split-brain)."""
    lockp = tmp_path / "b7_rotate.lock"
    commit_log = tmp_path / "commits.jsonl"
    p1_ready = tmp_path / "rot_ready.txt"
    p2_done = tmp_path / "rot_p2_done.txt"

    # Process 1 opens lockp with FILE_SHARE_DELETE on Windows (or normal on POSIX)
    # to simulate an adversarial/forced OS-level file rotation while locked, then
    # MUST check verify_lock_held / assert_lock_held before committing!
    p1_code = f"""
import ctypes, json, os, pathlib, sys, time
sys.path.insert(0, {str(S8_ROOT)!r})
import portable_lock as pl

lp = pathlib.Path({str(lockp)!r})
commit_log = pathlib.Path({str(commit_log)!r})
if os.name == 'nt':
    import msvcrt
    k32 = ctypes.windll.kernel32
    k32.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    k32.CreateFileW.restype = ctypes.c_void_p
    GENERIC_RW = 0x80000000 | 0x40000000
    SHARE_ALL = 0x1 | 0x2 | 0x4
    OPEN_ALWAYS = 4
    h = k32.CreateFileW(str(lp), GENERIC_RW, SHARE_ALL, None, OPEN_ALWAYS, 0x80, None)
    assert h and h != ctypes.c_void_p(-1).value
    fd = msvcrt.open_osfhandle(h, os.O_RDWR)
    pl.try_lock_exclusive(fd)
else:
    fd = pl.acquire_lock_fd(lp, timeout_s=2.0)

assert pl.verify_lock_held(lp, fd) is True
pathlib.Path({str(p1_ready)!r}).write_text(str(os.getpid()), encoding='utf-8')

deadline = time.monotonic() + 10.0
while not pathlib.Path({str(p2_done)!r}).exists() and time.monotonic() < deadline:
    time.sleep(0.02)

# Before committing, Process 1 MUST verify ownership
try:
    pl.assert_lock_held(lp, fd)
    # Would be split-brain if reached!
    with open(commit_log, 'a', encoding='utf-8') as fh:
        fh.write(json.dumps({{"writer": "P1_SPLIT_BRAIN", "pid": os.getpid()}}) + "\\n")
    print("P1_SPLIT_BRAIN_BAD", flush=True)
    sys.exit(9)
except pl.LockLostError as exc:
    print("P1_ABORTED_LOCK_LOST", str(exc), flush=True)
finally:
    pl.release_lock_fd(fd)
"""

    p2_code = f"""
import json, os, pathlib, sys
sys.path.insert(0, {str(S8_ROOT)!r})
import portable_lock as pl

lp = pathlib.Path({str(lockp)!r})
old_lp = pathlib.Path({str(tmp_path / 'b7_rotate.lock.rotated')!r})
commit_log = pathlib.Path({str(commit_log)!r})
# Forcibly rotate/replace lock file on disk
os.rename(lp, old_lp)
# Acquire fresh lock on new file and commit legitimately
with pl.portable_file_lock(lp, timeout_s=2.0) as fd2:
    pl.assert_lock_held(lp, fd2)
    with open(commit_log, 'a', encoding='utf-8') as fh:
        fh.write(json.dumps({{"writer": "P2_OWNER", "pid": os.getpid()}}) + "\\n")
pathlib.Path({str(p2_done)!r}).write_text(str(os.getpid()), encoding='utf-8')
print("P2_COMMITTED_OK", os.getpid(), flush=True)
"""
    p1 = subprocess.Popen(
        [sys.executable, "-c", p1_code],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        text=True,
    )
    try:
        deadline = time.monotonic() + 5.0
        while not p1_ready.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert p1_ready.exists(), "P1 did not signal ready"

        p2 = subprocess.run(
            [sys.executable, "-c", p2_code],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            text=True,
            timeout=10,
        )
        assert p2.returncode == 0, f"P2 failed: {p2.stderr} {p2.stdout}"
        assert "P2_COMMITTED_OK" in p2.stdout
    finally:
        if not p2_done.exists():
            p2_done.write_text("abort", encoding="utf-8")
        out1, err1 = p1.communicate(timeout=10)

    assert p1.returncode == 0, f"P1 failed: {err1} {out1}"
    assert "P1_ABORTED_LOCK_LOST" in out1

    # Verify ZERO split-brain commits: only P2_OWNER committed
    commits = [
        json.loads(line)
        for line in commit_log.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(commits) == 1
    assert commits[0]["writer"] == "P2_OWNER"


def test_a16_packaged_staging_tree_apply_verify_rollback_and_intake(tmp_path: Path):
    """Section I (A16): REAL packaged staging_integrated/ tree reconciles, applies, verifies & rolls back."""
    inv = ai.build_applied_inventory(STAGING_ROOT)
    assert inv["reconciled"] is True, f"packaged staging not reconciled: {inv['anomalies']}"
    assert inv["counts"]["golden_total"] == 164
    assert inv["counts"]["excluded_count"] == 111
    assert inv["counts"]["included_golden_count"] == 53
    assert inv["counts"]["extra_applied_count"] == 1
    assert inv["counts"]["applied_total"] == 54
    assert inv["counts"]["intentional_patches_count"] == 5
    assert inv["counts"]["anomaly_total"] == 0
    assert inv["candidate_manifest"] == "CANDIDATE_APPLIED_MANIFEST.json"
    assert len(inv["candidate_manifest_sha256"]) == 64

    # Pure golden mode (without candidate manifest) still transparently sees the 5 patched files
    pure_inv = ai.build_applied_inventory(STAGING_ROOT, use_candidate_manifest=False)
    assert pure_inv["reconciled"] is False
    assert pure_inv["counts"]["modified_from_golden_count"] == 5
    assert sorted(pure_inv["anomalies"]["modified"]) == sorted(inv["intentional_patches"].keys())

    # Apply -> Verify -> Rollback on REAL packaged STAGING_ROOT
    target = tmp_path / "packaged_apply_test"
    dest = target / "staging_integrated"
    applied_inv = ai.apply_staging_tree(STAGING_ROOT, dest)
    assert applied_inv["reconciled"] is True
    ver = ai.verify_applied_tree(dest, applied_inv)
    assert ver["ok"] is True
    assert ver["expected_count"] == 54
    assert ver["present_count"] == 54
    assert ver["anomaly_total"] == 0

    rb = ai.rollback_applied_tree(target, applied_inv)
    assert rb["ok"] is True
    assert rb["removed"] == 54
    assert not dest.exists()

    # GATE-02 intake() on REAL packaged STAGING_ROOT:
    # dry_run_merge_apply=True, rollback_dry_run_temp=True, owner_sign_off=False, verdict=NO-GO
    snap = gate02.make_synthetic_snapshot(tmp_path / "snap_real_staging", variant="go")
    report = gate02.intake(snap, do_import=True, full_dry_run=False, staging_root=STAGING_ROOT)
    by = {c["check"]: c for c in report["checks"]}
    assert by["dry_run_merge_apply"]["ok"] is True, by["dry_run_merge_apply"]["detail"]
    assert by["rollback_dry_run_temp"]["ok"] is True, by["rollback_dry_run_temp"]["detail"]
    assert by["owner_sign_off"]["ok"] is False
    assert report["verdict"] == "NO-GO"
