#!/usr/bin/env python3
"""RC2.1 Final Hotfix — Section I (B7 Integrated Write Safety) regression tests.

Proves end-to-end write safety closing the check-to-write gap in ShotStore and
SafeExporter using REAL separate OS processes (subprocess.Popen) in isolated
temp directories on Windows (Win32 GetFileInformationByHandle + CAS digest).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
S8_DIR = REPO_ROOT / "s8_integration"
STAGING_DIR = S8_DIR / "staging_integrated"
for _p in (str(S8_DIR), str(STAGING_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from portable_lock import ConcurrentWriteError, LockLostError
from shot_store import ShotStore
from capture_candidate import SafeExporter


def _run_py(code: str, timeout: float = 20.0) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(S8_DIR), str(STAGING_DIR)])
    return subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
    )


def test_b7_shotstore_set_protect_multiprocess_rotation_no_lost_update(tmp_path: Path):
    """Exact Muse repro across REAL OS processes:
    P1 acquires .store.lock and pauses at protect_tmp_written (trying protect=True).
    Lock file is rotated/replaced; P2 acquires new lock and commits protect=False (epoch 1).
    P1 resumes -> MUST fail with LockLostError/ConcurrentWriteError and NEVER overwrite P2!
    """
    store_root = tmp_path / "store"
    shot_id = "SHOT_B7_0001"
    st = ShotStore(store_root)
    st.capture(shot_id, "IMG_0001.JPG", b"\xff\xd8\xff\xe0dummyjpeg\xff\xd9", {"look_id": "CLEAR"}, protect=False)

    ready_file = tmp_path / "p1_ready.flag"
    go_file = tmp_path / "p1_go.flag"
    p1_result = tmp_path / "p1_result.json"

    p1_code = f"""
import ctypes, json, os, sys, time
from pathlib import Path
from portable_lock import LockLostError, ConcurrentWriteError
import shot_store as ss_mod
from shot_store import ShotStore

ready = Path({str(ready_file)!r})
go = Path({str(go_file)!r})
out = Path({str(p1_result)!r})

# On Windows, os.open() denies FILE_SHARE_DELETE so the OS blocks external rename.
# To exercise the adversarial rotation path (identical to POSIX rename-while-locked)
# on Windows too, open ONLY .store.lock with FILE_SHARE_DELETE inside this test child.
if os.name == "nt":
    import msvcrt
    _orig_open = os.open
    k32 = ctypes.windll.kernel32
    k32.CreateFileW.argtypes = [
        ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
        ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
    ]
    k32.CreateFileW.restype = ctypes.c_void_p
    def _share_delete_open(path, flags, mode=0o777):
        if Path(path).name == ".store.lock":
            h = k32.CreateFileW(str(path), 0x80000000 | 0x40000000, 0x1 | 0x2 | 0x4, None, 4, 0x80, None)
            if not h or h == ctypes.c_void_p(-1).value:
                raise OSError("CreateFileW failed for .store.lock")
            return msvcrt.open_osfhandle(h, os.O_RDWR)
        return _orig_open(path, flags, mode)
    os.open = _share_delete_open

def hook(step):
    if step == "protect_tmp_written":
        ready.write_text("READY", encoding="utf-8")
        deadline = time.monotonic() + 15.0
        while not go.exists():
            if time.monotonic() > deadline:
                raise TimeoutError("P1 timed out waiting for go signal")
            time.sleep(0.02)

st = ShotStore(Path({str(store_root)!r}), hook=hook)
try:
    m = st.set_protect({shot_id!r}, True)
    out.write_text(json.dumps({{"outcome": "COMMITTED", "protect": m["protect"], "epoch": m["protect_epoch"]}}), encoding="utf-8")
except (LockLostError, ConcurrentWriteError) as exc:
    out.write_text(json.dumps({{"outcome": "ABORTED", "exc_type": type(exc).__name__, "msg": str(exc)}}), encoding="utf-8")
"""

    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(S8_DIR), str(STAGING_DIR)])
    p1 = subprocess.Popen(
        [sys.executable, "-c", p1_code],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        # 1. Wait for P1 to acquire lock, read epoch=0, write tmp, and pause before os.replace
        deadline = time.monotonic() + 15.0
        while not ready_file.exists():
            if p1.poll() is not None:
                out_s, err_s = p1.communicate(timeout=5)
                raise AssertionError(f"P1 exited early ({p1.returncode}): stdout={out_s!r} stderr={err_s!r}")
            if time.monotonic() > deadline:
                raise TimeoutError("Timed out waiting for P1 ready")
            time.sleep(0.02)

        # 2. Rotate/replace .store.lock while P1 holds the old file handle
        lock_file = store_root / ".store.lock"
        rotated_lock = store_root / ".store.lock.rotated"
        assert lock_file.exists(), ".store.lock must exist while P1 holds it"
        os.replace(lock_file, rotated_lock)

        # 3. Spawn P2 (separate OS process) to acquire the new .store.lock and commit protect=False (epoch 1)
        p2_code = f"""
import json
from pathlib import Path
from shot_store import ShotStore
st = ShotStore(Path({str(store_root)!r}))
m = st.set_protect({shot_id!r}, False)
print(json.dumps({{"outcome": "P2_COMMITTED", "protect": m["protect"], "epoch": m["protect_epoch"]}}))
"""
        p2 = _run_py(p2_code, timeout=15.0)
        assert p2.returncode == 0, f"P2 failed: stdout={p2.stdout!r} stderr={p2.stderr!r}"
        p2_data = json.loads(p2.stdout.strip())
        assert p2_data == {"outcome": "P2_COMMITTED", "protect": False, "epoch": 1}

        # 4. Resume P1; it must abort and NEVER overwrite P2's commit
        go_file.write_text("GO", encoding="utf-8")
        p1_out, p1_err = p1.communicate(timeout=15.0)
        assert p1.returncode == 0, f"P1 crashed: stdout={p1_out!r} stderr={p1_err!r}"
        assert p1_result.exists(), "P1 did not write result file"
        p1_data = json.loads(p1_result.read_text(encoding="utf-8"))
        assert p1_data["outcome"] == "ABORTED", f"Lost update! P1 was not aborted: {p1_data}"
        assert p1_data["exc_type"] in ("LockLostError", "ConcurrentWriteError")

        # 5. Verify final on-disk manifest still reflects P2's commit (protect=False, epoch=1)
        final_manifest = json.loads((store_root / "captures" / shot_id / "manifest.json").read_text(encoding="utf-8"))
        assert final_manifest["protect"] is False, f"P2 commit overwritten! {final_manifest}"
        assert final_manifest["protect_epoch"] == 1, f"Unexpected epoch: {final_manifest}"

        # 6. Verify P1's aborted tmp file was quarantined (no leftover .tmp in shot dir)
        leftover_tmps = list((store_root / "captures" / shot_id).glob("*.tmp"))
        assert leftover_tmps == [], f"Leftover tmp files in shot dir: {leftover_tmps}"
    finally:
        if p1.poll() is None:
            p1.kill()
            p1.wait(timeout=5)


def test_b7_shotstore_cas_digest_mismatch_aborts_without_rotation(tmp_path: Path):
    """Defense-in-depth CAS check: even without lock rotation, if on-disk manifest.json
    changes between locked read and os.replace, set_protect raises ConcurrentWriteError
    and never overwrites the newer manifest."""
    store_root = tmp_path / "store_cas"
    shot_id = "SHOT_CAS_0001"
    st_setup = ShotStore(store_root)
    st_setup.capture(shot_id, "IMG_0002.JPG", b"\xff\xd8\xff\xe0casjpeg\xff\xd9", {"look_id": "FL"}, protect=False)
    manifest_path = store_root / "captures" / shot_id / "manifest.json"

    def tamper_hook(step: str) -> None:
        if step == "protect_tmp_written":
            # Simulate an external writer committing a newer revision on disk
            cur = json.loads(manifest_path.read_text(encoding="utf-8"))
            cur["protect"] = True
            cur["protect_epoch"] = 7
            manifest_path.write_text(json.dumps(cur, sort_keys=True), encoding="utf-8")

    st = ShotStore(store_root, hook=tamper_hook)
    with pytest.raises(ConcurrentWriteError):
        st.set_protect(shot_id, False)

    # Newer external manifest (protect=True, epoch=7) must remain untouched
    final_m = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert final_m["protect"] is True
    assert final_m["protect_epoch"] == 7


def test_b7_shotstore_sequential_lifecycle_intact(tmp_path: Path):
    """Normal sequential capture -> set_protect(True) -> delete refused -> set_protect(False)
    -> delete succeeds -> import_cube -> rollback_cube remains 100% intact."""
    store_root = tmp_path / "store_seq"
    st = ShotStore(store_root)
    shot_id = "SHOT_SEQ_0001"

    m0 = st.capture(shot_id, "IMG_0010.JPG", b"\xff\xd8\xff\xe0seqjpeg\xff\xd9", {"look_id": "CLEAR"}, protect=False)
    assert m0["protect"] is False
    assert m0["protect_epoch"] == 0

    m1 = st.set_protect(shot_id, True)
    assert m1["protect"] is True
    assert m1["protect_epoch"] == 1
    assert st.delete(shot_id) is False  # protected shot cannot be deleted

    m2 = st.set_protect(shot_id, False)
    assert m2["protect"] is False
    assert m2["protect_epoch"] == 2
    assert st.delete(shot_id) is True
    assert shot_id not in st.index()
    assert (store_root / "trash" / shot_id).is_dir()

    # Cube import + pointer swap + rollback
    st.import_cube("CLEAR", "v1", b"TITLE v1\nLUT_3D_SIZE 2\n")
    st.import_cube("CLEAR", "v2", b"TITLE v2\nLUT_3D_SIZE 2\n")
    assert st.current_cube("CLEAR")["version"] == "v2"
    rb = st.rollback_cube("CLEAR")
    assert rb["version"] == "v1"
    assert st.current_cube("CLEAR")["version"] == "v1"


def test_b7_safe_exporter_persist_index_aborts_on_lock_lost(tmp_path: Path):
    """SafeExporter._persist_index verifies lock ownership before os.replace."""
    exp_dir = tmp_path / "exporter"
    exp = SafeExporter(exp_dir)
    from portable_lock import release_lock_fd, try_lock_exclusive

    if os.name == "nt":
        import ctypes, msvcrt
        k32 = ctypes.windll.kernel32
        k32.CreateFileW.argtypes = [
            ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
            ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
        ]
        k32.CreateFileW.restype = ctypes.c_void_p
        h = k32.CreateFileW(str(exp.lock_path), 0x80000000 | 0x40000000, 0x1 | 0x2 | 0x4, None, 4, 0x80, None)
        assert h and h != ctypes.c_void_p(-1).value
        fd = msvcrt.open_osfhandle(h, os.O_RDWR)
        try_lock_exclusive(fd)
    else:
        fd = exp._acquire_flock()

    try:
        idx0 = {"schema_version": 1, "next_seq": 1, "shots": []}
        exp._persist_index(idx0, lock_fd=fd)
        orig_bytes = exp.index_path.read_bytes()

        # Rotate lock file while fd is held
        os.replace(exp.lock_path, exp.output_dir / ".session_index.lock.rotated")
        idx1 = {"schema_version": 1, "next_seq": 2, "shots": []}
        with pytest.raises(LockLostError):
            exp._persist_index(idx1, lock_fd=fd)
        assert exp.index_path.read_bytes() == orig_bytes
    finally:
        release_lock_fd(fd)
