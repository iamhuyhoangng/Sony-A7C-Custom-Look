#!/usr/bin/env python3
"""S2.3 builder tests (Neon VM-only, 3 surgical points + prescan).

1. Dangling-exit convergence: set_protected(False) idempotent on an
   already-unprotected dangling record; ENOSPC between exporter exit
   and store half converges on retry; real Protect never bypassed.
2. Modal ABA identity: delete+re-export same-id, symlink swap and
   store-target swap mid-modal refuse the first confirm (inode/size/
   hash/type rechecked), fresh confirm required.
3. Store-absent tombstone unprotect converges exporter-only; a
   failed-exit revert preserves tombstone marker+protection.
4. Prescan separation: per-metadata caps unchanged, index prescan
   counts per shot; >150-shot sessions (normal and breadth-large)
   and a 1000-shot prescan design point.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests
-p 'test_s2_3.py' -v
"""
import errno
import hashlib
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
PX2 = np.full((8, 8, 3), 200, dtype=np.uint8)
A, B, X = "SIM_000001_A", "SIM_000002_B", "SIM_000009_X"


def session(root):
    s = IntegratedSession(root / "exp", root / "store")
    s.capture(source_rgb=PX, shot_id=A, display_name="A.JPG", record={})
    s.capture(source_rgb=PX, shot_id=B, display_name="B.JPG", record={})
    s.playback.refresh()
    s.playback._index = 1  # B
    return s


def dangling_protected(root, s):
    assert s._set_protect_both(B, True)
    (root / f"exp/protected/{B}.jpg").rename(root / "gone.jpg")
    (root / f"exp/protected/{B}.json").rename(root / "gone.json")


class TestDanglingExitConvergence(unittest.TestCase):
    def test_idempotent_retry_and_delete(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); s = session(root)
            store_sha = hashlib.sha256(
                (root / f"store/captures/{B}/image.jpg")
                .read_bytes()).hexdigest()
            dangling_protected(root, s)
            self.assertTrue(s._set_protect_both(B, False))
            # Retry of the exited half state: idempotent success.
            self.assertTrue(s._set_protect_both(B, False))
            self.assertFalse(
                s.exporter.set_protected(B, False)["protect"])
            self.assertFalse(s.store.index()[B]["protect"])
            self.assertEqual(store_sha, hashlib.sha256(
                (root / f"store/captures/{B}/image.jpg")
                .read_bytes()).hexdigest())  # 0 byte loss
            self.assertTrue(s._delete_both(B))

    def test_enospc_store_half_then_retry_converges(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); s = session(root)
            dangling_protected(root, s)
            orig = s.store.set_protect
            calls = {"n": 0}

            def fail_once(sid, value):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise OSError(errno.ENOSPC, "manifest")
                return orig(sid, value)
            s.store.set_protect = fail_once
            self.assertFalse(s._set_protect_both(B, False))
            s.store.set_protect = orig
            # Exporter half exited, store still protected: retry via
            # completion ops only must converge (was stuck forever).
            self.assertTrue(s.store.index()[B]["protect"])
            self.assertFalse(s.exporter.exported_record(B)["protect"])
            self.assertTrue(s._set_protect_both(B, False))
            self.assertTrue(s._delete_both(B))

    def test_no_bypass_real_protect(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); s = session(root)
            dangling_protected(root, s)
            # Protecting a dangling record still refuses.
            with self.assertRaises(cap.CorruptIndex):
                s.exporter.set_protected(B, True)
            self.assertTrue(s._set_protect_both(B, False))
            # A protected-location file reappearing is real protect
            # evidence: delete blocks again (only an explicit
            # unprotect -- the owner exit -- may clear it).
            (root / f"exp/protected/{B}.jpg").write_bytes(b"PLANT")
            self.assertFalse(s.exporter.delete_exported(B))
            self.assertFalse(s._delete_both(B))
            self.assertTrue(s._set_protect_both(B, False))
            self.assertTrue(s._set_protect_both(B, False))
            # Symlink meta is never accepted as dangling-exited.
            meta = root / f"exp/captures/{B}.json"
            meta.rename(root / "saved.json")
            os.symlink(root / "saved.json", meta)
            with self.assertRaises(cap.CorruptIndex):
                s.exporter.set_protected(B, False)


class TestModalIdentity(unittest.TestCase):
    def test_reexport_aba_refuses_first_confirm(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); s = session(root)
            s.playback.key_trash()
            s.exporter.delete_exported(B)
            s.exporter.export(pixels_u8=PX2, shot_id=B,
                              record={"new": 1})
            s.playback.render()
            self.assertEqual(s.playback.banner,
                             "EXPORTER CHANGED - CONFIRM AGAIN")
            self.assertEqual(s.playback.key_trash(), "")
            self.assertIn(B, s.store.index())
            # Fresh confirm against the rebound target deletes.
            self.assertEqual(s.playback.key_trash(),
                             "trash_confirm_delete")
            self.assertNotIn(B, s.store.index())

    def test_symlink_swap_refuses_first_confirm(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); (root / "victim").write_bytes(b"VICTIM")
            s = session(root); s.playback.key_trash()
            (root / f"exp/captures/{B}.jpg").rename(root / "saved.jpg")
            os.symlink(root / "victim", root / f"exp/captures/{B}.jpg")
            self.assertEqual(s.playback.key_trash(), "")
            self.assertIn(B, s.store.index())
            self.assertEqual((root / "victim").read_bytes(), b"VICTIM")

    def test_store_target_swap_refuses_first_confirm(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); s = session(root)
            # A consistent replacement store copy (same id, protect
            # and epoch, different pixels/manifest) from elsewhere.
            other = root / "other"
            s2 = IntegratedSession(other / "exp", other / "store")
            s2.capture(source_rgb=PX2, shot_id=B,
                       display_name="B.JPG", record={})
            s.playback.key_trash()
            (root / f"store/captures/{B}").rename(root / "old_B")
            (other / f"store/captures/{B}").rename(
                root / f"store/captures/{B}")
            self.assertEqual(s.playback.key_trash(), "")
            self.assertEqual(s.playback.banner,
                             "SHOT CHANGED - CONFIRM AGAIN")
            self.assertIn(B, s.store.index())
            self.assertEqual(s.playback.key_trash(),
                             "trash_confirm_delete")


class TestStoreAbsentTombstone(unittest.TestCase):
    def _tombstone(self, root, s):
        (root / f"exp/protected/{X}.jpg").write_bytes(b"ORPHAN-PROT")
        s.exporter.recover_index()
        rec = s.exporter.exported_record(X)
        assert rec and rec.get("protected_tombstone")
        return rec

    def test_store_absent_unprotect_and_delete_converge(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); s = session(root)
            self._tombstone(root, s)
            self.assertNotIn(X, s.store.index())
            self.assertFalse(s._delete_both(X))  # protect blocks
            self.assertTrue(s._set_protect_both(X, False))
            after = s.exporter.exported_record(X)
            self.assertFalse(after["protect"])
            self.assertFalse(after.get("protected_tombstone"))
            self.assertTrue(s._delete_both(X))
            self.assertIsNone(s.exporter.exported_record(X))
            # Orphan bytes preserved in quarantine (zero-unlink).
            kept = [p.read_bytes() for p in
                    (root / "exp/quarantine").iterdir() if p.is_file()]
            self.assertIn(b"ORPHAN-PROT", kept)

    def test_failed_exit_revert_preserves_marker(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); s = session(root)
            # Store copy of X present, exporter copy tombstoned.
            s.capture(source_rgb=PX, shot_id=X,
                      display_name="X.JPG", record={})
            s.store.set_protect(X, True)
            self.assertTrue(s.exporter.delete_exported(X))
            self._tombstone(root, s)
            orig = s.store.set_protect
            calls = {"n": 0}

            def fail_once(sid, value):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise OSError(errno.ENOSPC, "manifest")
                return orig(sid, value)
            s.store.set_protect = fail_once
            self.assertFalse(s._set_protect_both(X, False))
            s.store.set_protect = orig
            after = s.exporter.exported_record(X)
            self.assertTrue(after["protect"])
            self.assertTrue(after.get("protected_tombstone"))
            self.assertFalse(s.exporter.delete_exported(X))
            with self.assertRaises(cap.CorruptIndex):
                s.exporter.validate_exported(X)
            # Retry exits cleanly.
            self.assertTrue(s._set_protect_both(X, False))
            self.assertFalse(
                s.exporter.exported_record(X)["protect"])

    def test_protect_again_tombstone_store_fail_no_exit(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); s = session(root)
            s.capture(source_rgb=PX, shot_id=X,
                      display_name="X.JPG", record={})
            self.assertTrue(s.exporter.delete_exported(X))
            self._tombstone(root, s)
            orig = s.store.set_protect
            s.store.set_protect = lambda sid, value: (_ for _ in ()).throw(
                OSError(errno.ENOSPC, "manifest"))
            self.assertFalse(s._set_protect_both(X, True))
            s.store.set_protect = orig
            after = s.exporter.exported_record(X)
            self.assertTrue(after["protect"])
            self.assertTrue(after.get("protected_tombstone"))


class TestPrescanSeparation(unittest.TestCase):
    def test_prescan_1000_shots_and_caps(self):
        shot = {"shot_id": "SIM_000001_A", "protect": False,
                **{f"k{i}": 0 for i in range(200)}}
        idx = {"schema_version": 1, "next_seq": 1001,
               "shots": [dict(shot, shot_id=f"SIM_{i:06d}_A")
                         for i in range(1, 1001)]}
        raw = json.dumps(idx).encode()
        self.assertTrue(cap._prescan_index(raw))
        # One shot over the per-metadata token cap still rejects.
        big = {"schema_version": 1, "next_seq": 2, "shots": [
            {"shot_id": A, **{f"k{i}": 0 for i in range(11000)}}]}
        self.assertFalse(cap._prescan_index(json.dumps(big).encode()))
        # Depth over 66 rejects; overhead scalar flood rejects;
        # unbalanced rejects.
        deep = b'{"shots":[{"a":' + b"[" * 70 + b"]" * 70 + b"}]}"
        self.assertFalse(cap._prescan_index(deep))
        flood = b'{"x":[' + b"0," * 5000 + b"0]}"
        self.assertFalse(cap._prescan_index(flood))
        self.assertFalse(cap._prescan_index(b'{"shots":[{"a":1}]'))

    def test_long_session_over_150_integrated(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = IntegratedSession(root / "exp", root / "store")
            for i in range(1, 161):
                sid = f"SIM_{i:06d}_S"
                s.capture(source_rgb=PX, shot_id=sid,
                          display_name=f"{sid}.JPG", record={"i": i})
            self.assertEqual(len(s.store.index()), 160)
            self.assertEqual(s.exporter.recover_index()["action"],
                             "none")
            last = "SIM_000160_S"
            self.assertTrue(s._set_protect_both(last, True))
            self.assertFalse(s._delete_both(last))
            self.assertTrue(s._set_protect_both(last, False))
            self.assertTrue(s._delete_both(last))
            self.assertEqual(len(s.store.index()), 159)

    def test_over_150_breadth_large_shots(self):
        # Prebuild 151 breadth-large (9990 user keys) exporter shots
        # directly -- exporting them one by one is O(n^2) index
        # rewrites -- then prove recover + one more export + toggle
        # work past the old ~99-shot aggregate prescan ceiling.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); e = cap.SafeExporter(root / "exp")
            shots = []
            for i in range(1, 152):
                sid = f"SIM_{i:06d}_L"
                rec = {f"k{j:04d}": 0 for j in range(9990)}
                rec.update({"shot_id": sid, "width": 8, "height": 8,
                            "jpeg_rel": f"captures/{sid}.jpg",
                            "meta_rel": f"captures/{sid}.json",
                            "protect": False, "protect_epoch": 0})
                (root / f"exp/captures/{sid}.jpg").write_bytes(b"J")
                (root / f"exp/captures/{sid}.json").write_bytes(
                    cap._compact_json_bytes(rec))
                shots.append(rec)
            e.index_path.write_bytes(cap._compact_json_bytes(
                {"schema_version": 1, "next_seq": 152,
                 "shots": shots}))
            self.assertEqual(e.recover_index()["action"], "none")
            big = {f"k{j:04d}": 0 for j in range(9990)}
            e.export(pixels_u8=PX, shot_id="SIM_000152_L",
                     record=big)
            self.assertEqual(e.recover_index()["action"], "none")
            self.assertTrue(
                e.set_protected("SIM_000152_L", True)["protect"])
            self.assertFalse(
                e.set_protected("SIM_000152_L", False)["protect"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
