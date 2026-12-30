#!/usr/bin/env python3
"""S0 patch round2 regression tests (critic_rerun HIGH/MED closures).

Run from staging_integrated/: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest
discover -s tests -p 'test_critic_s0_patch2.py' -v
"""
import sys
from pathlib import Path as _P
_pl_dir = str(_P(__file__).resolve().parents[2])
if _pl_dir not in sys.path:
    sys.path.append(_pl_dir)
from portable_lock import lock_exclusive_blocking as _lock_ex, release_lock_fd as _release_fd
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import capture_candidate as cap  # noqa: E402
import shot_store as g1  # noqa: E402
from integrated import IntegratedSession  # noqa: E402
from playback import PlaybackController  # noqa: E402

JPEG = b"\xff\xd8SYNTH\xff\xd9"
PX = np.zeros((8, 8, 3), dtype=np.uint8)


class TestIntegratedOrdering(unittest.TestCase):
    def make(self, tmp):
        sess = IntegratedSession(Path(tmp) / "exp", Path(tmp) / "st")
        sess.capture(source_rgb=PX, shot_id="SIM_1_a",
                     display_name="IMG", record={})
        return sess

    def test_delete_vs_protect_nested_never_half_deletes(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = self.make(tmp)
            orig = sess.store.delete
            seen = {}

            def paused(sid):
                seen["protect"] = sess._set_protect_both(sid, True)
                return orig(sid)

            sess.store.delete = paused
            deleted = sess._delete_both("SIM_1_a")
            # Nested protect refused busy; delete completes whole.
            self.assertIs(seen["protect"], False)
            self.assertIs(deleted, True)
            self.assertEqual(sess.store.index(), {})
            idx = json.loads(
                (Path(tmp) / "exp/session_index.json").read_text())
            self.assertEqual(idx["shots"], [])

    def test_protect_vs_delete_nested_and_threaded_consistency(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = self.make(tmp)
            orig = sess.store.set_protect
            seen = {}

            def paused(sid, value):
                seen["delete"] = sess._delete_both(sid)
                return orig(sid, value)

            sess.store.set_protect = paused
            self.assertIs(sess._set_protect_both("SIM_1_a", True), True)
            self.assertIs(seen["delete"], False)
            self.assertTrue(sess.store.index()["SIM_1_a"]["protect"])
            self.assertTrue(
                (Path(tmp) / "exp/protected/SIM_1_a.jpg").exists())
        with tempfile.TemporaryDirectory() as tmp:
            sess = self.make(tmp)
            other = IntegratedSession(Path(tmp) / "exp", Path(tmp) / "st")
            results = {}
            threads = [
                threading.Thread(target=lambda: results.__setitem__(
                    "protect", sess._set_protect_both("SIM_1_a", True))),
                threading.Thread(target=lambda: results.__setitem__(
                    "delete", other._delete_both("SIM_1_a"))),
            ]
            for t in threads:
                t.start()
            for t in threads:
                t.join(20)
            kept = "SIM_1_a" in sess.store.index()
            exp_kept = (Path(tmp) / "exp/protected/SIM_1_a.jpg").exists()
            if kept:  # protect won: delete blocked, both copies protected
                self.assertEqual(results, {"protect": True, "delete": False})
                self.assertTrue(exp_kept)
            else:  # delete won: protect refused, both copies gone
                self.assertEqual(results, {"protect": False, "delete": True})
                self.assertFalse(exp_kept)
                self.assertFalse(
                    (Path(tmp) / "exp/captures/SIM_1_a.jpg").exists())

    def test_delete_idempotent_and_never_existed(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = self.make(tmp)
            self.assertTrue(sess._delete_both("SIM_1_a"))
            self.assertTrue(sess._delete_both("SIM_1_a"))  # not NotFound
            with self.assertRaises(g1.NotFound):
                sess._delete_both("SIM_404_x")

    def test_reserved_record_keys_stripped_from_store_meta(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = IntegratedSession(Path(tmp) / "exp", Path(tmp) / "st")
            sess.capture(source_rgb=PX, shot_id="SIM_1_a",
                         display_name="IMG",
                         record={"protect": True, "shot_id": "EVIL",
                                 "width": 1})
            m = sess.store.index()["SIM_1_a"]
            self.assertFalse(m["protect"])
            self.assertNotIn("protect", m["meta"])
            self.assertNotIn("shot_id", m["meta"])
            self.assertEqual(m["meta"]["width"], 8)


class TestNextSeqCap(unittest.TestCase):
    def test_max_seq_export_no_self_corrupt_loop(self):
        with tempfile.TemporaryDirectory() as tmp:
            e = cap.SafeExporter(Path(tmp) / "exp")
            e.export(pixels_u8=PX, shot_id="SIM_999999999_x", record={})
            idx = json.loads(
                (Path(tmp) / "exp/session_index.json").read_text())
            self.assertEqual(idx["next_seq"], 999_999_999)
            self.assertEqual(e.recover_index()["action"], "none")
            self.assertEqual(e.recover_index()["action"], "none")
            self.assertEqual(e.next_seq_floor(), 999_999_999)

    def test_scan_floor_clamps_and_schema_precommit(self):
        with tempfile.TemporaryDirectory() as tmp:
            exp = Path(tmp) / "exp"
            (exp / "captures").mkdir(parents=True)
            (exp / "captures/SIM_999999999_x.jpg").write_bytes(JPEG)
            (exp / "session_index.json").write_text("{corrupt")
            e = cap.SafeExporter(exp)
            rep = e.recover_index()
            self.assertEqual(rep["next_seq"], 999_999_999)
            # No quarantine loop: orphan jpeg is reported, index kept.
            self.assertNotEqual(e.recover_index()["action"],
                                "quarantine_and_rebuild")
            with self.assertRaises(cap.InvalidRecord):
                e._index_bytes_checked(
                    {"schema_version": 1, "next_seq": 1_000_000_000,
                     "shots": []})


class TestLockTimeoutAndStageCleanup(unittest.TestCase):
    def test_store_mutated_nan_timeout_typed_not_hang(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = g1.ShotStore(Path(tmp) / "st", lock_timeout_s=0.3)
            s.capture("SHOT1", "IMG", JPEG, {})
            s.lock_timeout_s = float("nan")
            with self.assertRaises(g1.Conflict) as ctx:
                s.delete("SHOT1")
            self.assertEqual(ctx.exception.code, "STORE_LOCK_TIMEOUT")
            self.assertIn("SHOT1", s.index())

    def test_capture_lock_timeout_stage_cleaned_id_reusable(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = g1.ShotStore(Path(tmp) / "st", lock_timeout_s=0.3)
            s.capture("SHOT0", "IMG", JPEG, {})
            fd = os.open(Path(tmp) / "st/.store.lock", os.O_RDWR)
            _lock_ex(fd)
            try:
                with self.assertRaises(g1.Conflict):
                    s.capture("SHOT1", "IMG", JPEG, {})
            finally:
                _release_fd(fd)
            self.assertFalse((Path(tmp) / "st/staging/SHOT1").exists())
            s.capture("SHOT1", "IMG", JPEG, {})  # retry succeeds
            self.assertIn("SHOT1", s.index())

    def test_alias_nested_delete_busy_false(self):
        with tempfile.TemporaryDirectory() as tmp:
            seen = {}

            def hook(step):
                if step == "protect_tmp_written":
                    alias = g1.ShotStore(
                        Path(tmp) / "st/../st", lock_timeout_s=0.3)
                    seen["r"] = alias.delete("SHOT1")

            s = g1.ShotStore(Path(tmp) / "st", hook=hook)
            s.capture("SHOT1", "IMG", JPEG, {})
            s.set_protect("SHOT1", True)
            self.assertIs(seen["r"], False)


class TestModalAndSurrogate(unittest.TestCase):
    def test_modal_external_unprotect_first_confirm_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = g1.ShotStore(Path(tmp) / "st")
            s.capture("SHOT1", "IMG", JPEG, {"width": 6000, "height": 4000})
            s.set_protect("SHOT1", True)
            pb = PlaybackController(s)
            pb.render()
            pb.tap_region("pb_open_trash")
            self.assertEqual(pb.banner, "PROTECT ON - DELETE BLOCKED")
            s.set_protect("SHOT1", False)  # external change mid-modal
            pb.render()
            self.assertEqual(pb.tap_region("trash_confirm_delete"), "")
            self.assertIn("SHOT1", s.index())
            pb.render()  # fresh confirm against rebound snapshot deletes
            self.assertEqual(pb.tap_region("trash_confirm_delete"),
                             "trash_confirm_delete")
            self.assertNotIn("SHOT1", s.index())

    def test_confirm_corrupt_exporter_banner_not_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = IntegratedSession(Path(tmp) / "exp", Path(tmp) / "st")
            sess.capture(source_rgb=PX, shot_id="SIM_1_a",
                         display_name="IMG", record={})
            os.rename(Path(tmp) / "exp/protected",
                      Path(tmp) / "exp/protected.real")
            (Path(tmp) / "exp/protected").symlink_to(
                Path(tmp) / "exp/protected.real", target_is_directory=True)
            sess.playback.render()
            sess.playback.tap_region("pb_open_trash")
            sess.playback.render()
            self.assertEqual(
                sess.playback.tap_region("trash_confirm_delete"), "")
            self.assertEqual(sess.playback.modal, "trash")
            self.assertEqual(sess.playback.banner,
                             "DELETE FAILED - SHOT KEPT")
            self.assertIn("SIM_1_a", sess.store.index())

    def test_surrogate_typed_everywhere_id_reusable(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = IntegratedSession(Path(tmp) / "exp", Path(tmp) / "st")
            with self.assertRaises(cap.InvalidRecord):
                sess.capture(source_rgb=PX, shot_id="SIM_1_a",
                             display_name="IMG", record={"x": "\ud800"})
            self.assertEqual(sess.store.index(), {})
            self.assertEqual(list((Path(tmp) / "exp/captures").iterdir()), [])
            sess.capture(source_rgb=PX, shot_id="SIM_1_a",
                         display_name="IMG", record={})
            s = g1.ShotStore(Path(tmp) / "st2")
            with self.assertRaises(g1.Conflict):
                s.capture("SHOT1", "IMG\ud800", JPEG, {"x": "\ud800"})
            s.capture("SHOT1", "IMG", JPEG, {})
            e = cap.SafeExporter(Path(tmp) / "exp2")
            with self.assertRaises(cap.InvalidRecord):
                e.export(pixels_u8=PX, shot_id="SIM_1_a",
                         record={"\ud800": 1})


class TestExporterReconcileAndCaps(unittest.TestCase):
    def test_set_protected_lock_replaced_reconciles_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            e = cap.SafeExporter(Path(tmp) / "exp")
            e.export(pixels_u8=PX, shot_id="SIM_1_a", record={})
            real_replace = os.replace
            done = {}

            def paused(src, dst, *a, **k):
                if not done and Path(dst) == Path(tmp) / "exp/session_index.json":
                    done["x"] = True
                    lock = Path(tmp) / "exp/.session_index.lock"
                    os.rename(lock, Path(tmp) / "exp/.session_index.lock.old")
                    lock.write_bytes(b"")
                    cap.SafeExporter(Path(tmp) / "exp").export(
                        pixels_u8=PX, shot_id="SIM_2_b", record={})
                return real_replace(src, dst, *a, **k)

            os.replace = paused
            try:
                e.set_protected("SIM_1_a", True)
            finally:
                os.replace = real_replace
            idx = json.loads(
                (Path(tmp) / "exp/session_index.json").read_text())
            self.assertEqual([r["shot_id"] for r in idx["shots"]],
                             ["SIM_1_a", "SIM_2_b"])
            self.assertEqual(e.recover_index()["action"], "none")

    def test_exact_cap_meta_protectable_and_typed_encode_args(self):
        with tempfile.TemporaryDirectory() as tmp:
            e = cap.SafeExporter(Path(tmp) / "exp")
            committed = {"big": "", "shot_id": "SIM_1_a", "width": 8,
                         "height": 8, "jpeg_rel": "captures/SIM_1_a.jpg",
                         "meta_rel": "captures/SIM_1_a.json",
                         "protect": False, "protect_epoch": 0}
            n = cap._MAX_RECORD_BYTES - len(cap._strict_json_bytes(committed))
            e.export(pixels_u8=PX, shot_id="SIM_1_a",
                     record={"big": "x" * n})
            e.set_protected("SIM_1_a", True)
            self.assertTrue((Path(tmp) / "exp/protected/SIM_1_a.jpg").exists())
            self.assertEqual(e.recover_index()["action"], "none")
            with self.assertRaises(ValueError):
                e.export(pixels_u8=PX, shot_id="SIM_2_b", record={},
                         quality=True)
            with self.assertRaises(ValueError):
                e.export(pixels_u8=np.zeros((8, 65501, 3), dtype=np.uint8),
                         shot_id="SIM_2_b", record={})
            self.assertFalse((Path(tmp) / "exp/captures/SIM_2_b.jpg").exists())

    def test_zoom_center_mutated_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = g1.ShotStore(Path(tmp) / "st")
            s.capture("SHOT1", "IMG", JPEG, {"width": 6000, "height": 4000})
            pb = PlaybackController(s)
            pb.key_zoom()
            for center in [(float("nan"), 0.5), ("x", 0.5),
                           (float("inf"), 0.5), None, (0.5,)]:
                pb.zoom_center = center
                self.assertIsNone(pb.zoom_crop_box())


if __name__ == "__main__":
    unittest.main(verbosity=2)
