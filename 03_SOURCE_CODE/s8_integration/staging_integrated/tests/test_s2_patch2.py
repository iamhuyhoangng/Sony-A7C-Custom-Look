#!/usr/bin/env python3
"""S2 patch2 builder tests.

HIGH: protected-evidence incomplete orphan / legacy recovered_orphan
record tombstones instead of recovery quarantining the files and
freeing the id for unprotected re-export + delete.
MED: trash modal binds exporter existence/protect/epoch (exporter-only
ABA flip or exporter delete mid-modal refuses first confirm, pointer
gesture swallowed); poisoned protect_epoch never bricks protect
(meta epoch far ahead of index not adopted, wrap-reset at exhaustion
in both stores); dangling protected record and dangling modal have
explicit exits.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests
-p 'test_s2_patch2.py' -v
"""
import json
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
MAX_EPOCH = 10 ** 18


def session(root):
    s = IntegratedSession(root / "exp", root / "store")
    s.capture(source_rgb=PX, shot_id=A, display_name="A.JPG", record={})
    s.capture(source_rgb=PX, shot_id=B, display_name="B.JPG", record={})
    s.playback.refresh()
    s.playback._index = 1  # B
    return s


class TestProtectedOrphanTombstone(unittest.TestCase):
    def test_protected_jpeg_orphan_tombstones(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = cap.SafeExporter(root / "exp")
            (root / f"exp/protected/{X}.jpg").write_bytes(b"PROTECTED")
            report = e.recover_index()
            self.assertEqual(report["protected_tombstones"], [X])
            self.assertEqual(report["quarantined_orphans"], [])
            self.assertTrue((root / f"exp/protected/{X}.jpg").exists())
            rec = e.exported_record(X)
            self.assertTrue(rec["protect"])
            self.assertTrue(rec["protected_tombstone"])
            self.assertFalse(e.delete_exported(X))
            with self.assertRaises(cap.DuplicateShot):
                e.export(pixels_u8=PX, shot_id=X, record={})
            with self.assertRaises(cap.CorruptIndex):
                e.validate_exported(X)
            # Complete tombstone is stable: second recovery is none.
            self.assertEqual(e.recover_index()["action"], "none")
            # Only explicit unprotect exits; then delete works.
            self.assertFalse(e.set_protected(X, False)["protect"])
            self.assertTrue((root / f"exp/captures/{X}.jpg").exists())
            self.assertTrue(e.delete_exported(X))

    def test_protected_meta_only_orphan_tombstones(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = cap.SafeExporter(root / "exp")
            (root / f"exp/captures/{X}.json").write_text(json.dumps({
                "shot_id": X, "protect": True, "protect_epoch": 5,
                "jpeg_rel": f"protected/{X}.jpg",
                "meta_rel": f"protected/{X}.json"}))
            report = e.recover_index()
            self.assertEqual(report["protected_tombstones"], [X])
            self.assertTrue((root / f"exp/protected/{X}.json").exists())
            self.assertFalse(e.delete_exported(X))
            with self.assertRaises(cap.DuplicateShot):
                e.export(pixels_u8=PX, shot_id=X, record={})
            # Dangling tombstone exit: unprotect, then delete drops it.
            self.assertFalse(e.set_protected(X, False)["protect"])
            self.assertTrue(e.delete_exported(X))
            self.assertIsNone(e.exported_record(X))

    def test_legacy_protected_recovered_orphan_tombstones(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = cap.SafeExporter(root / "exp")
            (root / f"exp/protected/{X}.jpg").write_bytes(b"LEGACY")
            e.index_path.write_text(json.dumps({
                "schema_version": 1, "next_seq": 10, "shots": [{
                    "shot_id": X, "recovered_orphan": True,
                    "protect": True, "protect_epoch": 3,
                    "jpeg_rel": f"protected/{X}.jpg",
                    "meta_rel": f"protected/{X}.json"}]}))
            report = e.recover_index()
            self.assertEqual(report["protected_tombstones"], [X])
            self.assertEqual(report["dropped_orphan_records"], [])
            self.assertTrue((root / f"exp/protected/{X}.jpg").exists())
            self.assertFalse(e.delete_exported(X))
            with self.assertRaises(cap.DuplicateShot):
                e.export(pixels_u8=PX, shot_id=X, record={})
            self.assertEqual(e.recover_index()["action"], "none")

    def test_corrupt_protected_meta_preserved_in_tombstone(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = cap.SafeExporter(root / "exp")
            (root / f"exp/protected/{X}.jpg").write_bytes(b"X")
            (root / f"exp/protected/{X}.json").write_bytes(b"{bad")
            e.recover_index()
            self.assertEqual(
                (root / f"exp/protected/{X}.json").read_bytes(), b"{bad")
            self.assertFalse(e.delete_exported(X))
            # Explicit exit quarantines the corrupt meta byte-identical.
            e.set_protected(X, False)
            quarantined = list((root / "exp/quarantine").glob(f"*{X}.json"))
            self.assertTrue(any(p.read_bytes() == b"{bad"
                                for p in quarantined))

    def test_unprotected_orphan_still_retryable(self):
        # Patch1 contract unchanged for no protected evidence.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = cap.SafeExporter(root / "exp")
            (root / f"exp/captures/{X}.jpg").write_bytes(b"orphan")
            report = e.recover_index()
            self.assertEqual(report["quarantined_orphans"], [X])
            self.assertEqual(report["protected_tombstones"], [])
            e.export(pixels_u8=PX, shot_id=X, record={})
            self.assertTrue(e.delete_exported(X))


class TestModalExporterState(unittest.TestCase):
    def test_exporter_aba_refuses_first_confirm(self):
        with tempfile.TemporaryDirectory() as td:
            s = session(Path(td))
            self.assertEqual(s.playback.key_trash(), "pb_open_trash")
            s.exporter.set_protected(B, True)
            s.exporter.set_protected(B, False)
            self.assertEqual(s.playback.key_trash(), "")
            self.assertEqual(s.playback.banner,
                             "EXPORTER CHANGED - CONFIRM AGAIN")
            self.assertIn(B, s.store.index())
            self.assertEqual(s.playback.key_trash(),
                             "trash_confirm_delete")
            self.assertNotIn(B, s.store.index())

    def test_exporter_delete_mid_modal_refuses_first_confirm(self):
        with tempfile.TemporaryDirectory() as td:
            s = session(Path(td))
            s.playback.key_trash()
            s.exporter.delete_exported(B)
            self.assertEqual(s.playback.key_trash(), "")
            self.assertEqual(s.playback.banner,
                             "EXPORTER CHANGED - CONFIRM AGAIN")
            self.assertIn(B, s.store.index())
            self.assertEqual(s.playback.key_trash(),
                             "trash_confirm_delete")

    def test_exporter_protect_mid_modal_blocks(self):
        with tempfile.TemporaryDirectory() as td:
            s = session(Path(td))
            s.playback.key_trash()
            s.exporter.set_protected(B, True)
            self.assertEqual(s.playback.key_trash(), "")
            self.assertEqual(s.playback.banner,
                             "PROTECT ON - DELETE BLOCKED")
            # Fresh confirm still cannot delete a protected exporter.
            self.assertEqual(s.playback.key_trash(), "")
            self.assertIn(B, s.store.index())

    def test_pointer_gesture_exporter_aba_swallowed(self):
        with tempfile.TemporaryDirectory() as td:
            s = session(Path(td))
            s.playback.render()
            s.playback.tap_region("pb_open_trash")
            s.playback.render()
            x, y = s.playback.region_center("trash_confirm_delete")
            s.playback.pointer_down(x, y, pointer_id=0)
            s.exporter.set_protected(B, True)
            s.exporter.set_protected(B, False)
            self.assertEqual(s.playback.pointer_up(x, y, pointer_id=0), "")
            self.assertIn(B, s.store.index())
            self.assertEqual(s.playback.modal, "trash")


class TestEpochPoisoning(unittest.TestCase):
    def test_poisoned_meta_epoch_not_adopted(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = cap.SafeExporter(root / "exp")
            e.export(pixels_u8=PX, shot_id=A, record={})
            meta = json.loads((root / f"exp/captures/{A}.json").read_text())
            meta["protect_epoch"] = MAX_EPOCH
            (root / f"exp/captures/{A}.json").write_text(json.dumps(meta))
            self.assertEqual(e.exported_record(A)["protect_epoch"], 0)
            self.assertTrue(e.set_protected(A, True)["protect"])
            self.assertFalse(e.set_protected(A, False)["protect"])

    def test_poisoned_index_and_pair_epochs_wrap_reset(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = cap.SafeExporter(root / "exp")
            e.export(pixels_u8=PX, shot_id=A, record={})
            idx = json.loads(e.index_path.read_text())
            idx["shots"][0]["protect_epoch"] = MAX_EPOCH
            e.index_path.write_text(json.dumps(idx))
            self.assertEqual(e.exported_record(A)["protect_epoch"], 0)
            self.assertTrue(e.set_protected(A, True)["protect"])
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = cap.SafeExporter(root / "exp")
            e.export(pixels_u8=PX, shot_id=A, record={})
            meta = json.loads((root / f"exp/captures/{A}.json").read_text())
            meta["protect_epoch"] = MAX_EPOCH
            (root / f"exp/captures/{A}.json").write_text(json.dumps(meta))
            e.index_path.write_bytes(b"{corrupt")
            e.recover_index()
            self.assertEqual(e.exported_record(A)["protect_epoch"], 0)
            self.assertTrue(e.set_protected(A, True)["protect"])

    def test_poisoned_store_epoch_never_bricks_protect(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = session(root)
            mf = root / f"store/captures/{B}/manifest.json"
            m = json.loads(mf.read_text())
            m["protect_epoch"] = MAX_EPOCH
            mf.write_text(json.dumps(m))
            self.assertTrue(s._set_protect_both(B, True))
            self.assertTrue(s.store.index()[B]["protect"])
            self.assertTrue(s.exporter.exported_record(B)["protect"])
            # And a poisoned protected manifest can still unprotect.
            m = json.loads(mf.read_text())
            m["protect_epoch"] = MAX_EPOCH
            mf.write_text(json.dumps(m))
            self.assertTrue(s._set_protect_both(B, False))
            self.assertFalse(s.store.index()[B]["protect"])


class TestDanglingExit(unittest.TestCase):
    def test_dangling_protected_unprotect_exit(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = session(root)
            self.assertTrue(s._set_protect_both(B, True))
            (root / f"exp/protected/{B}.jpg").rename(root / "gone.jpg")
            (root / f"exp/protected/{B}.json").rename(root / "gone.json")
            self.assertFalse(s._delete_both(B))
            self.assertTrue(s._set_protect_both(B, False))
            self.assertFalse(s.store.index()[B]["protect"])
            self.assertTrue(s._delete_both(B))

    def test_dangling_modal_closes_on_refresh_and_render(self):
        with tempfile.TemporaryDirectory() as td:
            s = session(Path(td))
            s.playback.key_trash()
            self.assertTrue(s._delete_both(B))
            s.playback.refresh()
            self.assertIsNone(s.playback.modal)
            self.assertEqual(s.playback.banner, "SHOT GONE - MODAL CLOSED")
            self.assertEqual(s.playback.current_shot_id(), A)
        with tempfile.TemporaryDirectory() as td:
            s = session(Path(td))
            s.playback.key_trash()
            self.assertTrue(s._delete_both(B))
            rendered = s.playback.render()  # no refresh first
            self.assertIsNone(rendered["modal"])
            self.assertEqual(s.playback.banner, "SHOT GONE - MODAL CLOSED")


if __name__ == "__main__":
    unittest.main(verbosity=2)
