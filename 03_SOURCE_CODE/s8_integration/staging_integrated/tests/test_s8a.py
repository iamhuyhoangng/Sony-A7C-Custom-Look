#!/usr/bin/env python3
"""S8-A stat fail-safe tests (VM staging, synthetic only).

HIGH: only ENOENT/ENOTDIR prove absence; EACCES/EPERM/EIO/ELOOP
lstat/iterdir errors are typed stat_error/scan_error => FAIL-SAFE
PROTECT (no orphan quarantine, no shot_id release, no delete=True,
live/protected until the error clears + explicit unprotect).
MED/LOW: record-only strict-invalid index tombstone, tetra_fast pts
snapshot, fault_hook test-flag lock, exact chunk_rows type, modal
identity stat/oversize/stat_error verify-before-confirm.
Injection is by monkeypatching os.lstat / Path.iterdir / os.open for
exact paths (VM runs as root, chmod EACCES would not bite).
Locks: 0/18 body-verified; REAL CAMERA NO-GO; isp_sync_gate=0.
"""
import errno
import inspect
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import capture_candidate as cap  # noqa: E402
import integrated as integ  # noqa: E402
import tetra_fast  # noqa: E402
from capture_candidate import SafeExporter  # noqa: E402
from playback import PlaybackController  # noqa: E402
from shot_store import Conflict, ShotStore  # noqa: E402

A, B, X = "SIM_000001_A", "SIM_000002_B", "SIM_000009_X"
PX = np.full((16, 16, 3), 120, np.uint8)
REAL_LSTAT = os.lstat
REAL_OPEN = os.open
REAL_ITERDIR = Path.iterdir


def lstat_eacces(*suffixes, err=errno.EACCES):
    def fake(path, *a, **k):
        if any(str(path).endswith(s) for s in suffixes):
            raise PermissionError(err, "injected stat error", str(path))
        return REAL_LSTAT(path, *a, **k)
    return fake


def iterdir_eacces(*dirs):
    targets = {str(d) for d in dirs}

    def fake(self):
        if str(self) in targets:
            raise PermissionError(errno.EACCES, "injected scan error",
                                  str(self))
        return REAL_ITERDIR(self)
    return fake


def quarantine_files(root):
    q = root / "exp/quarantine"
    return sorted(p.name for p in q.iterdir() if p.is_file()) \
        if q.is_dir() else []


class TestFileStateErrno(unittest.TestCase):
    def test_only_enoent_enotdir_absent(self):
        for err, want in ((errno.ENOENT, "absent"),
                          (errno.ENOTDIR, "absent"),
                          (errno.EACCES, "stat_error"),
                          (errno.EPERM, "stat_error"),
                          (errno.EIO, "stat_error"),
                          (errno.ELOOP, "stat_error")):
            with mock.patch.object(os, "lstat",
                                   lstat_eacces("meta.json", err=err)):
                self.assertEqual(
                    SafeExporter._file_state(Path("/x/meta.json")), want,
                    errno.errorcode[err])


class TestMetaEacces(unittest.TestCase):
    def test_protected_meta_eacces_fail_safe_then_exit(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = SafeExporter(root / "exp")
            e.export(pixels_u8=PX, shot_id=A, record={})
            e.set_protected(A, True)
            q0 = quarantine_files(root)
            with mock.patch.object(
                    os, "lstat", lstat_eacces(f"protected/{A}.json")):
                rep = e.recover_index()
                self.assertIn(A, rep["fail_safe_protected"])
                self.assertTrue(rep["stat_errors"])
                self.assertEqual(rep["quarantined_orphans"], [])
                self.assertEqual(quarantine_files(root), q0)
                self.assertFalse(e.delete_exported(A))  # no delete thru
                with self.assertRaises(cap.DuplicateShot):
                    e.export(pixels_u8=PX, shot_id=A, record={})
                with self.assertRaises(cap.StatUnreadable):
                    e.set_protected(A, False)  # exit only after clear
            # Error cleared: shot intact in live/protected set, still
            # protected until explicit unprotect.
            rec = e.exported_record(A)
            self.assertTrue(rec["protect"])
            self.assertTrue((root / f"exp/protected/{A}.jpg").is_file())
            self.assertTrue((root / f"exp/protected/{A}.json").is_file())
            self.assertFalse(e.delete_exported(A))
            self.assertFalse(e.set_protected(A, False)["protect"])
            self.assertTrue(e.delete_exported(A))

    def test_meta_open_eacces_under_valid_unprotected_index(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = SafeExporter(root / "exp")
            e.export(pixels_u8=PX, shot_id=A, record={})
            meta = root / f"exp/captures/{A}.json"

            def fake_open(path, flags, *a, **k):
                if str(path) == str(meta):
                    raise PermissionError(errno.EACCES, "injected",
                                          str(path))
                return REAL_OPEN(path, flags, *a, **k)

            with mock.patch.object(os, "open", fake_open):
                rep = e.recover_index()
                self.assertIn(A, rep["fail_safe_protected"])
                self.assertEqual(rep["quarantined_orphans"], [])
                self.assertFalse(e.delete_exported(A))
            rec = e.exported_record(A)
            self.assertTrue(rec["protect"])
            self.assertFalse(e.set_protected(A, False)["protect"])
            self.assertTrue(e.delete_exported(A))


class TestIterdirEacces(unittest.TestCase):
    def test_exporter_protected_iterdir_eacces(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = SafeExporter(root / "exp")
            e.export(pixels_u8=PX, shot_id=A, record={})
            e.set_protected(A, True)
            e.export(pixels_u8=PX, shot_id=B, record={})
            q0 = quarantine_files(root)
            with mock.patch.object(
                    Path, "iterdir",
                    iterdir_eacces(root / "exp/protected")):
                rep = e.recover_index()  # typed, no crash
                self.assertTrue(rep["scan_errors"])
                self.assertEqual(rep["scan_errors"][0]["errno"],
                                 errno.EACCES)
                self.assertIn(A, rep["fail_safe_protected"])
                self.assertIn(B, rep["fail_safe_protected"])
                self.assertEqual(rep["quarantined_orphans"], [])
                self.assertEqual(quarantine_files(root), q0)
                self.assertFalse(e.delete_exported(A))
                self.assertFalse(e.delete_exported(B))
                with self.assertRaises(cap.DuplicateShot):
                    e.export(pixels_u8=PX, shot_id=A, record={})
                with self.assertRaises(cap.StatUnreadable):
                    e.next_seq_floor()
            # Cleared: both intact live; A protected, B tombstoned
            # until explicit unprotect.
            self.assertTrue(e.exported_record(A)["protect"])
            self.assertTrue((root / f"exp/protected/{A}.jpg").is_file())
            self.assertTrue(e.exported_record(B)["protect"])
            self.assertFalse(e.delete_exported(B))
            self.assertFalse(e.set_protected(B, False)["protect"])
            self.assertTrue(e.delete_exported(B))
            self.assertFalse(e.delete_exported(A))

    def test_store_captures_iterdir_eacces_keeps_live_set(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = integ.IntegratedSession(root / "exp", root / "store")
            s.capture(source_rgb=PX, shot_id=A, display_name="A.JPG",
                      record={})
            self.assertTrue(s._set_protect_both(A, True))
            self.assertIn(A, s.store.index())  # prime last-good
            with mock.patch.object(
                    Path, "iterdir",
                    iterdir_eacces(root / "store/captures")):
                idx = s.store.index()  # no crash, not swallowed
                self.assertIn(A, idx)
                self.assertTrue(idx[A]["protect"])
                self.assertEqual(
                    s.store.last_index_errors[0]["code"],
                    "STAT_UNREADABLE")
                s.playback.refresh()
                self.assertEqual(s.playback.current_shot_id(), A)
                self.assertFalse(s._delete_both(A))
            self.assertIn(A, s.store.index())
            self.assertTrue(s.store.index()[A]["protect"])


class TestRecordOnlyStrictInvalidIndex(unittest.TestCase):
    def test_record_only_protected_id_not_freed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = SafeExporter(root / "exp")
            e.export(pixels_u8=PX, shot_id=A, record={})
            idx = root / "exp/session_index.json"
            data = json.loads(idx.read_text())
            tomb = {"shot_id": X, "protect": True, "protect_epoch": 3,
                    "jpeg_rel": f"protected/{X}.jpg",
                    "meta_rel": f"protected/{X}.json",
                    "protected_tombstone": True}
            data["shots"].append(tomb)
            raw = json.dumps(data).encode().replace(
                b'"shots":', b'"shots":[],"shots":', 1)  # duplicate key
            idx.write_bytes(raw)
            rep = e.recover_index()
            self.assertIn(X, rep["fail_safe_protected"])
            rec = e.exported_record(X)
            self.assertTrue(rec["protect"])
            self.assertTrue(rec["protected_tombstone"])
            self.assertFalse(e.delete_exported(X))
            with self.assertRaises(cap.DuplicateShot):
                e.export(pixels_u8=PX, shot_id=X, record={})
            self.assertFalse(e.set_protected(X, False)["protect"])
            self.assertTrue(e.delete_exported(X))


class TestIndexStatError(unittest.TestCase):
    def test_index_eacces_nothing_touched(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = SafeExporter(root / "exp")
            e.export(pixels_u8=PX, shot_id=A, record={})
            e.set_protected(A, True)
            idx_bytes = (root / "exp/session_index.json").read_bytes()
            q0 = quarantine_files(root)
            with mock.patch.object(
                    os, "lstat", lstat_eacces("session_index.json")):
                rep = e.recover_index()  # structured, no crash
                self.assertEqual(rep["action"], "stat_error_fail_safe")
                self.assertTrue(rep["stat_errors"])
                self.assertFalse(e.delete_exported(A))
                with self.assertRaises(cap.StatUnreadable):
                    e.export(pixels_u8=PX, shot_id=B, record={})
            self.assertEqual(
                (root / "exp/session_index.json").read_bytes(), idx_bytes)
            self.assertEqual(quarantine_files(root), q0)
            self.assertTrue(e.exported_record(A)["protect"])
            self.assertFalse(e.delete_exported(A))


class TestLockedSurfaces(unittest.TestCase):
    def test_fault_hook_requires_explicit_test_flag(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = SafeExporter(root / "exp")
            with self.assertRaises(TypeError):
                e.export(pixels_u8=PX, shot_id=A, record={},
                         fault_hook=lambda stage: None)
            self.assertIsNone(e.exported_record(A))  # nothing committed
            res = e.export(pixels_u8=PX, shot_id=A, record={},
                           fault_hook=lambda stage: None,
                           _test_only_fault_hook=True)
            self.assertTrue(res.jpeg_path.is_file())
            core = cap.CaptureCore(exporter=e)
            snap = cap.CaptureSnapshot(look_id="stock", strength=1.0,
                                       params=None, source_rgb=PX)
            with self.assertRaises(TypeError):
                core.capture(snap, lut=None, shot_id=B,
                             fault_hook=lambda stage: None)
            # Public integrated capture never exposes fault_hook.
            self.assertNotIn(
                "fault_hook",
                inspect.signature(integ.IntegratedSession.capture)
                .parameters)

    def test_chunk_rows_exact_type(self):
        for bad in (True, False, 32.0, "32", None, np.int64(32), 0, 17,
                    128):
            with self.assertRaises(cap.InvalidChunkRows, msg=repr(bad)):
                cap.validate_chunk_rows(bad)
        for good in (16, 32, 48, 64):
            self.assertEqual(cap.validate_chunk_rows(good), good)

    def test_tetra_pts_snapshot_and_exact_types(self):
        lut = np.linspace(0, 1, 8 * 3, dtype=np.float32) \
            .reshape(2, 2, 2, 3)
        pts = np.full((4, 4, 3), 0.5, np.float32)
        out = tetra_fast.apply_cube_tetrahedral_fast(pts, lut, 1.0)
        pts[:] = 0.0  # mutation after call cannot change output
        self.assertTrue(np.all(out > 0))
        with self.assertRaises(TypeError):
            tetra_fast.apply_cube_tetrahedral_fast(
                [[[0.5, 0.5, 0.5]]], lut, 1.0)  # list pts refused
        for bad in (True, "1", None, float("nan")):
            with self.assertRaises(ValueError, msg=repr(bad)):
                tetra_fast.apply_cube_tetrahedral_fast(pts, lut, bad)


class TestModalIdentityS8(unittest.TestCase):
    def test_oversize_regular_and_symlink_stat_identity(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            big = root / "big.jpg"
            with open(big, "wb") as f:
                f.truncate(65 * 1024 * 1024)
            fid = PlaybackController._file_identity
            before = fid(big)
            self.assertEqual(before[4], "unhashed-oversize")
            link = root / "link.jpg"
            link.symlink_to(big)
            link_before = fid(link)
            self.assertEqual(link_before[-1][-1], "unhashed")
            st = big.stat()
            with open(big, "r+b") as f:  # in-place mutate, restore mtime
                f.seek(1024)
                f.write(b"Z")
            os.utime(big, ns=(st.st_atime_ns, st.st_mtime_ns))
            self.assertNotEqual(fid(big), before)  # ctime moved
            self.assertNotEqual(fid(link), link_before)

    def test_stat_error_identity_refuses_confirm(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = integ.IntegratedSession(root / "exp", root / "store")
            s.capture(source_rgb=PX, shot_id=A, display_name="A.JPG",
                      record={})
            s.playback.refresh()
            self.assertEqual(s.playback.key_trash(), "pb_open_trash")
            with mock.patch.object(
                    os, "lstat",
                    lstat_eacces(f"store/captures/{A}/image.jpg")):
                self.assertEqual(s.playback.key_trash(), "")
                self.assertEqual(s.playback.banner,
                                 "DELETE FAILED - SHOT KEPT")
            self.assertIn(A, s.store.index())  # kept
            self.assertEqual(s.playback.key_trash(),
                             "trash_confirm_delete")
            self.assertNotIn(A, s.store.index())


# ------------------------------------------------------------------
# S8-A ONE small patch round regressions (QA HIGH-1 + Critic
# HIGH-1/2/3, MED-1..5). Mirror the QA/Critic probes that found
# them; each asserts 0 orphan-quarantine, 0 delete-through,
# 0 id release, intact after clear, explicit unprotect exit.
# ------------------------------------------------------------------

def _plant_orphan(root, sid=X):
    (root / f"exp/captures/{sid}.jpg").write_bytes(b"\xff\xd8fake")
    (root / f"exp/captures/{sid}.json").write_text(json.dumps(
        {"shot_id": sid, "protect": True, "protect_epoch": 5,
         "jpeg_rel": f"protected/{sid}.jpg",
         "meta_rel": f"protected/{sid}.json"}))


class TestScanErrorOrphanBypass(unittest.TestCase):
    """Critic HIGH-1: unindexed protected orphan hidden in an
    unscannable directory must not delete / release its id."""

    def test_exporter_delete_refused_during_scan_then_tombstone(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = SafeExporter(root / "exp")
            e.export(pixels_u8=PX, shot_id=A, record={})
            _plant_orphan(root)
            q0 = quarantine_files(root)
            with mock.patch.object(
                    Path, "iterdir",
                    iterdir_eacces(root / "exp/captures")):
                self.assertFalse(e.delete_exported(X))
                self.assertEqual(quarantine_files(root), q0)
                self.assertTrue(
                    (root / f"exp/captures/{X}.jpg").is_file())
            # After clear: orphan tombstones protected; delete and
            # re-export still refused until explicit unprotect.
            self.assertFalse(e.delete_exported(X))
            self.assertTrue(e.exported_record(X)["protect"])
            with self.assertRaises(cap.DuplicateShot):
                e.export(pixels_u8=PX, shot_id=X, record={})
            self.assertFalse(e.set_protected(X, False)["protect"])
            self.assertTrue(e.delete_exported(X))

    def test_integrated_delete_refused_during_scan(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = integ.IntegratedSession(root / "exp", root / "store")
            s.capture(source_rgb=PX, shot_id=A, display_name="A.JPG",
                      record={})
            _plant_orphan(root)
            with mock.patch.object(
                    Path, "iterdir",
                    iterdir_eacces(root / "exp/captures")):
                self.assertFalse(s._delete_both(X))
            with self.assertRaises(cap.DuplicateShot):
                s.exporter.export(pixels_u8=PX, shot_id=X, record={})

    def test_unprotect_and_export_new_refused_during_scan(self):
        """Critic MED-2: transitions refuse typed on scan_error."""
        for loc in ("protected", "captures"):
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                e = SafeExporter(root / "exp")
                e.export(pixels_u8=PX, shot_id=A, record={})
                e.set_protected(A, True)
                with mock.patch.object(
                        Path, "iterdir",
                        iterdir_eacces(root / f"exp/{loc}")):
                    with self.assertRaises(cap.StatUnreadable):
                        e.set_protected(A, False)
                    with self.assertRaises(cap.StatUnreadable):
                        e.export(pixels_u8=PX, shot_id=B, record={})
                    self.assertFalse(e.delete_exported(A))
                self.assertTrue(e.exported_record(A)["protect"])
                self.assertIsNone(e.exported_record(B))
                self.assertFalse(e.set_protected(A, False)["protect"])


class TestStoreManifestImageUnreadable(unittest.TestCase):
    """QA HIGH-1 / Critic HIGH-2: store manifest/image lstat/open
    EACCES keeps last-good + typed error, recover never
    quarantines, intact live after clear, unprotect exit."""

    def _store(self, root):
        s = ShotStore(root / "store")
        s.capture(A, "A.JPG", b"\xff\xd8imgA", {}, protect=True)
        s.capture(B, "B.JPG", b"\xff\xd8imgB", {}, protect=False)
        self.assertIn(A, s.index())  # prime last-good
        return s

    def _assert_fail_safe(self, root, s):
        idx = s.index()
        self.assertIn(A, idx)  # not swallowed, not poisoned to {}
        self.assertTrue(idx[A]["protect"])
        self.assertTrue(any(
            err.get("code") == "STAT_UNREADABLE"
            for err in s.last_index_errors), s.last_index_errors)
        self.assertFalse(s.delete(A))
        with self.assertRaises(Conflict) as cm:
            s.set_protect(A, False)
        self.assertEqual(cm.exception.code, "STAT_UNREADABLE")
        s.recover()  # must NOT quarantine the protected shot
        self.assertTrue((root / f"store/captures/{A}").is_dir())
        self.assertEqual(
            sorted(p.name for p in (root / "store/quarantine")
                   .iterdir()), [])
        self.assertTrue(any(
            err.get("code") == "STAT_UNREADABLE"
            for err in s.last_recovery_errors),
            s.last_recovery_errors)

    def _assert_intact_exit(self, root, s):
        idx = s.index()
        self.assertIn(A, idx)
        self.assertTrue(idx[A]["protect"])
        self.assertFalse(s.delete(A))
        self.assertFalse(s.set_protect(A, False)["protect"])
        self.assertTrue(s.delete(A))

    def test_manifest_lstat_eacces(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); s = self._store(root)
            with mock.patch.object(
                    os, "lstat",
                    lstat_eacces(f"captures/{A}/manifest.json")):
                self._assert_fail_safe(root, s)
            self._assert_intact_exit(root, s)

    def test_image_lstat_eacces(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); s = self._store(root)
            with mock.patch.object(
                    os, "lstat",
                    lstat_eacces(f"captures/{A}/image.jpg")):
                self._assert_fail_safe(root, s)
            self._assert_intact_exit(root, s)

    def test_manifest_and_image_open_eacces(self):
        for target in ("manifest.json", "image.jpg"):
            with tempfile.TemporaryDirectory() as td:
                root = Path(td); s = self._store(root)
                suffix = f"captures/{A}/{target}"

                def fake_open(path, flags, *a, _s=suffix, **k):
                    if str(path).endswith(_s):
                        raise PermissionError(
                            errno.EACCES, "injected", str(path))
                    return REAL_OPEN(path, flags, *a, **k)

                with mock.patch.object(os, "open", fake_open):
                    self._assert_fail_safe(root, s)
                self._assert_intact_exit(root, s)

    def test_store_delete_refused_during_captures_scan(self):
        """Critic MED-5: direct store delete during scan_error."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); s = self._store(root)
            with mock.patch.object(
                    Path, "iterdir",
                    iterdir_eacces(root / "store/captures")):
                self.assertFalse(s.delete(B))  # readable+unprotected
                with self.assertRaises(Conflict) as cm:
                    s.set_protect(A, False)
                self.assertEqual(cm.exception.code, "STAT_UNREADABLE")
            self.assertIn(B, s.index())  # intact
            self.assertTrue(s.delete(B))


class TestRecordOnlyCaseVariantAndEscapes(unittest.TestCase):
    """Critic HIGH-3/MED-1: casefold-colliding and unicode-escaped
    record-only ids stay tombstoned across recoveries, including
    the missing-index path; no silent persist drop frees ids."""

    def _corrupt_index_with(self, root, e, sids, mutate=None):
        idx = root / "exp/session_index.json"
        data = json.loads(idx.read_text())
        for sid in sids:
            data["shots"].append(
                {"shot_id": sid, "protect": True, "protect_epoch": 3,
                 "jpeg_rel": f"protected/{sid}.jpg",
                 "meta_rel": f"protected/{sid}.json",
                 "protected_tombstone": True})
        raw = json.dumps(data).encode().replace(
            b'"shots":', b'"shots":[],"shots":', 1)
        if mutate is not None:
            raw = mutate(raw)
        idx.write_bytes(raw)
        return idx

    def test_case_variant_pair_double_recover_and_missing_index(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = SafeExporter(root / "exp")
            e.export(pixels_u8=PX, shot_id=A, record={})
            idx = self._corrupt_index_with(root, e, [X, X.lower()])
            rep1 = e.recover_index()
            self.assertIn(X, rep1["fail_safe_protected"])
            self.assertTrue(idx.exists())  # rebuilt index persisted
            rep2 = e.recover_index()  # second recovery: still held
            self.assertTrue(e.exported_record(X)["protect"])
            for sid in (X, X.lower()):
                self.assertFalse(e.delete_exported(sid), sid)
                with self.assertRaises(cap.DuplicateShot):
                    e.export(pixels_u8=PX, shot_id=sid, record={})
            # Missing-index path re-enumerates quarantined evidence.
            idx.unlink()
            e.recover_index()
            self.assertTrue(e.exported_record(X)["protect"])
            self.assertFalse(e.delete_exported(X))
            with self.assertRaises(cap.DuplicateShot):
                e.export(pixels_u8=PX, shot_id=X, record={})
            # Explicit unprotect of the kept spelling is the exit.
            self.assertFalse(e.set_protected(X, False)["protect"])
            self.assertTrue(e.delete_exported(X))

    def test_unicode_escaped_key_and_value_enumerated(self):
        for mutate in (
                lambda r: r.replace(
                    f'"shot_id": "{X}"'.encode(),
                    f'"\\u0073hot_id": "{X}"'.encode()),
                lambda r: r.replace(
                    f'"{X}"'.encode(), b'"SIM_000009_\\u0058"', 1)):
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                e = SafeExporter(root / "exp")
                e.export(pixels_u8=PX, shot_id=A, record={})
                self._corrupt_index_with(root, e, [X], mutate)
                rep = e.recover_index()
                self.assertIn(X, rep["fail_safe_protected"])
                self.assertFalse(e.delete_exported(X))
                with self.assertRaises(cap.DuplicateShot):
                    e.export(pixels_u8=PX, shot_id=X, record={})
                self.assertFalse(e.set_protected(X, False)["protect"])


class TestTetraObjectInjection(unittest.TestCase):
    """Critic MED-3: object/list/subclass pts+LUT refused typed;
    no caller __float__ runs; pts snapshot before LUT copy."""

    def test_object_and_wrong_type_refused(self):
        lut = np.linspace(0, 1, 24, dtype=np.float32) \
            .reshape(2, 2, 2, 3)
        pts = np.full((2, 2, 3), 0.5, np.float32)

        class Evil:
            def __init__(self, arr):
                self.arr = arr
                self.ran = False

            def __float__(self):
                self.ran = True
                self.arr[:] = 0.0
                return 0.5

        pts_obj = np.empty((2, 2, 3), dtype=object)
        pts_obj[:] = 0.5
        evil_pts = Evil(pts_obj)
        pts_obj[0, 0, 0] = evil_pts
        with self.assertRaises(TypeError):
            tetra_fast.apply_cube_tetrahedral_fast(pts_obj, lut, 1.0)
        self.assertFalse(evil_pts.ran)

        lut_obj = np.empty((2, 2, 2, 3), dtype=object)
        lut_obj[:] = 0.5
        evil_lut = Evil(pts)
        lut_obj[0, 0, 0, 0] = evil_lut
        with self.assertRaises(TypeError):
            tetra_fast.apply_cube_tetrahedral_fast(pts, lut_obj, 1.0)
        self.assertFalse(evil_lut.ran)
        self.assertTrue(np.all(pts == 0.5))  # pts untouched

        class SubArr(np.ndarray):
            pass

        for bad_pts, bad_lut in (
                (pts.astype(np.float64), lut),
                (np.ones((2, 3), np.int64), lut),
                (pts.view(SubArr), lut),
                (pts, lut.tolist()),
                (pts, lut.view(SubArr)),
                (pts, lut.astype(np.float64))):
            with self.assertRaises(TypeError):
                tetra_fast.apply_cube_tetrahedral_fast(
                    bad_pts, bad_lut, 1.0)
        # Exact float32 path unchanged.
        const_lut = np.full((2, 2, 2, 3), 0.5, np.float32)
        out = tetra_fast.apply_cube_tetrahedral_fast(
            pts, const_lut, 1.0)
        self.assertTrue(np.allclose(out, 0.5))


class TestIntegratedDeleteTypedFalse(unittest.TestCase):
    """Critic MED-4: _delete_both returns False (typed, nothing
    touched) on unreadable evidence instead of raising."""

    def test_exporter_index_eacces_returns_false(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = integ.IntegratedSession(root / "exp", root / "store")
            s.capture(source_rgb=PX, shot_id=A, display_name="A.JPG",
                      record={})
            with mock.patch.object(
                    os, "lstat", lstat_eacces("session_index.json")):
                self.assertFalse(s._delete_both(A))
            self.assertIn(A, s.store.index())  # nothing touched
            self.assertTrue(s._delete_both(A))

    def test_store_manifest_open_eacces_returns_false(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = integ.IntegratedSession(root / "exp", root / "store")
            s.capture(source_rgb=PX, shot_id=A, display_name="A.JPG",
                      record={})
            suffix = f"captures/{A}/manifest.json"

            def fake_open(path, flags, *a, **k):
                if str(path).endswith(suffix):
                    raise PermissionError(
                        errno.EACCES, "injected", str(path))
                return REAL_OPEN(path, flags, *a, **k)

            with mock.patch.object(os, "open", fake_open):
                self.assertFalse(s._delete_both(A))
            self.assertIn(A, s.store.index())
            self.assertTrue(s._delete_both(A))



class TestPatchGuards(unittest.TestCase):
    """Export scan precheck writes nothing; case-variant
    transitions refuse instead of reporting absent."""

    def test_export_new_during_scan_quarantines_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = SafeExporter(root / "exp")
            e.export(pixels_u8=PX, shot_id=A, record={})
            e.set_protected(A, True)
            q0 = quarantine_files(root)
            with mock.patch.object(
                    Path, "iterdir",
                    iterdir_eacces(root / "exp/protected")):
                with self.assertRaises(cap.StatUnreadable):
                    e.export(pixels_u8=PX, shot_id=B, record={})
                with self.assertRaises(cap.DuplicateShot):
                    e.export(pixels_u8=PX, shot_id=A, record={})
            self.assertEqual(quarantine_files(root), q0)
            self.assertIsNone(e.exported_record(B))

    def test_case_variant_set_protected_refused_not_absent(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = SafeExporter(root / "exp")
            e.export(pixels_u8=PX, shot_id=A, record={})
            e.set_protected(A, True)
            with self.assertRaises(cap.CorruptIndex):
                e.set_protected(A.lower(), False)
            self.assertTrue(e.exported_record(A)["protect"])
            self.assertFalse(e.set_protected(A, False)["protect"])

    def test_store_case_variant_sibling_blocks_delete(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = ShotStore(root / "store")
            s.capture(B, "B.JPG", b"\xff\xd8imgB", {},
                      protect=False)
            (root / f"store/captures/{B.lower()}").mkdir()
            self.assertFalse(s.delete(B))
            with self.assertRaises(Conflict):
                s.set_protect(B, True)
            self.assertIn(B, s.index())



if __name__ == "__main__":
    unittest.main()
