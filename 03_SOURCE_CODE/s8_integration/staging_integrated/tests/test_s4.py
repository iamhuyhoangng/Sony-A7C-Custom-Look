#!/usr/bin/env python3
"""S4 builder tests: protected-rel / epoch / tombstone residuals.

1. Protected-rel evidence (jpeg_rel OR meta_rel = protected/, in
   index or meta, protect=False) reconciles protected, blocks
   delete, exits only via explicit unprotect.
2. Epoch MAX+1/invalid (store manifest, exporter index/meta/both)
   sanitises to 0 explicitly, protect preserved, healed on disk.
3. Corrupt/missing/symlink/duplicate tombstone: explicit quarantine
   (redundant extras on recover, sole evidence never), public
   deterministic unprotect exit, zero-unlink, victim intact.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests
-p 'test_s4.py' -v
"""
import errno
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import capture_candidate as cap  # noqa: E402
from integrated import IntegratedSession  # noqa: E402

PX = np.zeros((8, 8, 3), dtype=np.uint8)
A, B, X = "SIM_000001_A", "SIM_000002_B", "SIM_000009_X"
MAXE = 10 ** 18


def meta(sid, protect, epoch=0, loc=None, **kw):
    loc = loc or ("protected" if protect else "captures")
    d = {"shot_id": sid, "protect": protect, "protect_epoch": epoch,
         "jpeg_rel": f"{loc}/{sid}.jpg", "meta_rel": f"{loc}/{sid}.json"}
    d.update(kw)
    return d


def write_index(e, shots):
    e.index_path.write_text(json.dumps(
        {"schema_version": 1, "next_seq": 10, "shots": shots}))


def session(root):
    s = IntegratedSession(root / "exp", root / "store")
    s.capture(source_rgb=PX, shot_id=A, display_name="A.JPG", record={})
    s.capture(source_rgb=PX, shot_id=B, display_name="B.JPG", record={})
    return s


class TestProtectedRel(unittest.TestCase):
    def _case(self, setup):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = cap.SafeExporter(root / "exp")
            setup(root, e)
            e.recover_index()
            record = e.exported_record(X)
            self.assertTrue(record and record["protect"] is True)
            self.assertFalse(e.delete_exported(X))
            self.assertFalse(e.set_protected(X, False)["protect"])
            self.assertTrue(e.delete_exported(X))

    def test_x1_unindexed_pair_rel_protected(self):
        self._case(lambda root, e: (
            (root / f"exp/captures/{X}.jpg").write_bytes(b"J"),
            (root / f"exp/captures/{X}.json").write_text(
                json.dumps(meta(X, False, loc="protected")))))

    def test_x2_indexed_rel_protected(self):
        def setup(root, e):
            (root / f"exp/captures/{X}.jpg").write_bytes(b"J")
            (root / f"exp/captures/{X}.json").write_text(
                json.dumps(meta(X, False, loc="protected")))
            write_index(e, [meta(X, False, loc="protected")])
        self._case(setup)

    def test_x3_orphan_meta_meta_rel_only(self):
        def setup(root, e):
            m = meta(X, False)
            m["meta_rel"] = f"protected/{X}.json"
            (root / f"exp/captures/{X}.json").write_text(json.dumps(m))
        self._case(setup)

    def test_index_meta_rel_only_and_dangling_rel(self):
        def setup(root, e):
            (root / f"exp/captures/{X}.jpg").write_bytes(b"J")
            (root / f"exp/captures/{X}.json").write_text(
                json.dumps(meta(X, False)))
            m = meta(X, False)
            m["meta_rel"] = f"protected/{X}.json"
            write_index(e, [m])
        self._case(setup)
        self._case(lambda root, e: write_index(
            e, [meta(X, False, loc="protected")]))


class TestEpoch(unittest.TestCase):
    def test_store_manifest_invalid_epochs(self):
        for val in (MAXE + 1, -1, True, 1.5, "7"):
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                s = session(root)
                self.assertTrue(s._set_protect_both(B, True))
                mf = root / f"store/captures/{B}/manifest.json"
                m = json.loads(mf.read_text())
                m["protect_epoch"] = val
                mf.write_text(json.dumps(m))
                self.assertTrue(s.store.index()[B]["protect"])
                self.assertFalse(s._delete_both(B))
                s.store.recover()
                self.assertEqual(
                    json.loads(mf.read_text())["protect_epoch"], 0)
                self.assertTrue(any(
                    "epoch" in e["error"]
                    for e in s.store.last_recovery_errors))
                self.assertTrue(s._set_protect_both(B, False))
                self.assertTrue(s._delete_both(B))

    def test_exporter_invalid_epochs(self):
        for where in ("index", "meta", "both"):
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                e = cap.SafeExporter(root / "exp")
                e.export(pixels_u8=PX, shot_id=A, record={})
                e.set_protected(A, True)
                if where in ("index", "both"):
                    idx = json.loads(e.index_path.read_text())
                    idx["shots"][0]["protect_epoch"] = MAXE + 1
                    e.index_path.write_text(json.dumps(idx))
                if where in ("meta", "both"):
                    mp = root / f"exp/protected/{A}.json"
                    m = json.loads(mp.read_text())
                    m["protect_epoch"] = "bad"
                    mp.write_text(json.dumps(m))
                report = e.recover_index()
                self.assertEqual(report["epoch_sanitized"], [A])
                self.assertEqual(e.recover_index()["action"], "none")
                self.assertTrue(e.exported_record(A)["protect"])
                self.assertFalse(e.delete_exported(A))
                self.assertFalse(e.set_protected(A, False)["protect"])


class TestTombstoneExit(unittest.TestCase):
    def _case(self, setup):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "victim").write_bytes(b"VICTIM")
            e = cap.SafeExporter(root / "exp")
            setup(root, e)
            e.recover_index()
            record = e.exported_record(X)
            self.assertTrue(record and record["protect"] is True)
            self.assertFalse(e.delete_exported(X))
            self.assertFalse(e.set_protected(X, False)["protect"])
            self.assertTrue(e.delete_exported(X))
            self.assertEqual((root / "victim").read_bytes(), b"VICTIM")
            for suffix in (".jpg", ".json"):
                p = root / f"exp/protected/{X}{suffix}"
                self.assertFalse(p.exists() or p.is_symlink())

    def test_symlink_only_and_directory(self):
        self._case(lambda root, e: os.symlink(
            root / "victim", root / f"exp/protected/{X}.jpg"))
        self._case(lambda root, e: (
            root / f"exp/protected/{X}.jpg").mkdir())

    def test_duplicates(self):
        self._case(lambda root, e: (
            (root / f"exp/captures/{X}.jpg").write_bytes(b"C"),
            (root / f"exp/protected/{X}.jpg").write_bytes(b"P")))
        self._case(lambda root, e: (
            (root / f"exp/captures/{X}.jpg").write_bytes(b"C"),
            (root / f"exp/captures/{X}.json").write_text(
                json.dumps(meta(X, False))),
            (root / f"exp/protected/{X}.jpg").write_bytes(b"P"),
            (root / f"exp/protected/{X}.json").write_text(
                json.dumps(meta(X, True)))))

    def test_symlink_meta_and_protected_extra(self):
        self._case(lambda root, e: (
            (root / f"exp/protected/{X}.jpg").write_bytes(b"P"),
            os.symlink(root / "victim",
                       root / f"exp/protected/{X}.json")))

        def extra(root, e):
            (root / f"exp/captures/{X}.jpg").write_bytes(b"J")
            (root / f"exp/captures/{X}.json").write_text(
                json.dumps(meta(X, False)))
            write_index(e, [meta(X, False)])
            os.symlink(root / "victim", root / f"exp/protected/{X}.jpg")
        self._case(extra)

    def test_duplicate_index_tombstone_salvage(self):
        def setup(root, e):
            (root / f"exp/captures/{X}.jpg").write_bytes(b"J")
            (root / f"exp/captures/{X}.json").write_text(
                json.dumps(meta(X, False)))
            write_index(e, [meta(X, False),
                            meta(X, True, 3, protected_tombstone=True)])
        self._case(setup)

    def test_exit_enospc_rollback_then_retry(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = cap.SafeExporter(root / "exp")
            (root / f"exp/captures/{X}.jpg").write_bytes(b"C")
            (root / f"exp/protected/{X}.jpg").write_bytes(b"P")
            e.exported_record(X)  # tombstone-convert
            orig = os.replace
            calls = [0]

            def fail_second(*a, **k):
                calls[0] += 1
                if calls[0] == 2:
                    raise OSError(errno.ENOSPC, "replace")
                return orig(*a, **k)
            os.replace = fail_second
            try:
                with self.assertRaises(OSError):
                    e.set_protected(X, False)
            finally:
                os.replace = orig
            # Rolled back: still protected, delete blocked, retry exits.
            self.assertTrue(e.exported_record(X)["protect"])
            self.assertFalse(e.delete_exported(X))
            self.assertFalse(e.set_protected(X, False)["protect"])
            self.assertTrue(e.delete_exported(X))


if __name__ == "__main__":
    unittest.main()
