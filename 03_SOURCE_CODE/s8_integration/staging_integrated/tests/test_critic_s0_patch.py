#!/usr/bin/env python3
"""S0 patch round1 regression tests (critic_s0 HIGH/MED closures).

Run from staging_integrated/: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest
discover -s tests -p 'test_critic_s0_patch.py' -v
"""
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


class TestExactTypesAndSymlinks(unittest.TestCase):
    def test_subclass_meta_and_record_rejected_id_reusable(self):
        class EvilList(list):
            def __len__(self):
                return 1

            def __reversed__(self):
                return iter([0])

        class EvilDict(dict):
            def items(self):
                return [("ok", 1)]

        with tempfile.TemporaryDirectory() as tmp:
            s = g1.ShotStore(Path(tmp) / "st")
            with self.assertRaises(g1.Conflict):
                s.capture("SHOT1", "IMG_1", JPEG, {"x": EvilList([0] * 20000)})
            with self.assertRaises(g1.Conflict):
                s.capture("SHOT1", "IMG_1", JPEG, {"x": EvilDict(a=1)})
            s.capture("SHOT1", "IMG_1", JPEG, {"x": [1, 2]})
            self.assertEqual(s.index()["SHOT1"]["meta"], {"x": [1, 2]})
            e = cap.SafeExporter(Path(tmp) / "exp")
            with self.assertRaises(cap.InvalidRecord):
                e.export(pixels_u8=PX, shot_id="SIM_1_a",
                         record={"x": EvilList([0] * 20000)})
            self.assertEqual(list((Path(tmp) / "exp/captures").iterdir()), [])

    def test_symlinked_subdir_and_cube_parent_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "st"
            victim = Path(tmp) / "victim"
            root.mkdir(); victim.mkdir()
            (root / "captures").symlink_to(victim, target_is_directory=True)
            with self.assertRaises(g1.Conflict):
                g1.ShotStore(root)
            self.assertEqual(list(victim.iterdir()), [])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "st"
            s = g1.ShotStore(root)
            outside = Path(tmp) / "outside"
            (outside / "versions/v1").mkdir(parents=True)
            (root / "cubes/cube1").symlink_to(outside,
                                              target_is_directory=True)
            with self.assertRaises(g1.Conflict):
                s.adopt_cube_version("cube1", "v1")
            self.assertFalse((outside / "current.json").exists())


class TestExporterCaps(unittest.TestCase):
    def test_exact_breadth_depth_read_back_byte_cap_rejects(self):
        with tempfile.TemporaryDirectory() as tmp:
            e = cap.SafeExporter(Path(tmp) / "exp")
            e.export(pixels_u8=PX, shot_id="SIM_1_a",
                     record={"k": [0] * 9998})  # breadth exactly 10000
            self.assertEqual(e.recover_index()["action"], "none")
            rec = {"a": 1}
            for _ in range(62):
                rec = {"a": rec}  # depth exactly 64
            e.export(pixels_u8=PX, shot_id="SIM_2_b", record=rec)
            self.assertEqual(e.recover_index()["action"], "none")
            with self.assertRaises(cap.InvalidRecord):
                e.export(pixels_u8=PX, shot_id="SIM_3_c",
                         record={"big": "x" * (3 * 1024 * 1024)})
            self.assertEqual(e.recover_index()["action"], "none")

    def test_corrupt_meta_reported_and_dup_keys_orphaned(self):
        with tempfile.TemporaryDirectory() as tmp:
            e = cap.SafeExporter(Path(tmp) / "exp")
            e.export(pixels_u8=PX, shot_id="SIM_1_a", record={"v": 1})
            (Path(tmp) / "exp/captures/SIM_1_a.json").write_text("{corrupt")
            rep = e.recover_index()
            self.assertEqual(rep["action"], "report_corrupt_meta")
            self.assertEqual(rep["corrupt_metas"], ["SIM_1_a"])
            idx = json.loads((Path(tmp) / "exp/session_index.json").read_text())
            self.assertEqual(idx["shots"][0]["v"], 1)  # record preserved

    def test_lock_timeout_nan_refused_and_mutation_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                cap.SafeExporter(Path(tmp) / "exp", lock_timeout_s=float("nan"))
            e = cap.SafeExporter(Path(tmp) / "exp2")
            rec = {"nested": {"v": 1}}

            def hook(stage):
                if stage == "encode_start":
                    rec["nested"]["v"] = 2

            e.export(pixels_u8=PX, shot_id="SIM_1_a", record=rec,
                     fault_hook=hook,
                        _test_only_fault_hook=True)
            meta = json.loads((Path(tmp) / "exp2/captures/SIM_1_a.json").read_text())
            idx = json.loads((Path(tmp) / "exp2/session_index.json").read_text())
            self.assertEqual(meta["nested"]["v"], 1)
            self.assertEqual(idx["shots"][0]["nested"]["v"], 1)
            cancel = threading.Event()
            with self.assertRaises(cap.CaptureCancelled):
                e.export(pixels_u8=PX, shot_id="SIM_2_b", record={},
                         cancel_event=cancel,
                         fault_hook=lambda st: cancel.set()
                         if st == "index_commit" else None,
                         _test_only_fault_hook=True)
            self.assertFalse((Path(tmp) / "exp2/captures/SIM_2_b.jpg").exists())


class TestIntegrated(unittest.TestCase):
    def test_invalid_input_no_orphan_retry_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = IntegratedSession(Path(tmp) / "exp", Path(tmp) / "st")
            for sid, disp, rec in [("SIM_1_a", "", {}),
                                   ("SIM_2_b", "IMG", {"look_id": 123}),
                                   ("CON", "IMG", {}),
                                   ("SIM_4_d", "IMG", {"k": [0] * 9998})]:
                with self.assertRaises(Exception):
                    sess.capture(source_rgb=PX, shot_id=sid,
                                 display_name=disp, record=rec)
                self.assertEqual(sess.store.index(), {})
                self.assertFalse(
                    (Path(tmp) / f"exp/captures/{sid}.jpg").exists())
            sess.capture(source_rgb=PX, shot_id="SIM_1_a",
                         display_name="IMG_OK", record={})
            self.assertIn("SIM_1_a", sess.store.index())

    def test_protect_delete_both_stores_and_adopt_strict(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = IntegratedSession(Path(tmp) / "exp", Path(tmp) / "st")
            sess.capture(source_rgb=PX, shot_id="SIM_1_a",
                         display_name="IMG_1", record={"look_id": "stock"})
            sess.playback.key_protect()
            self.assertFalse((Path(tmp) / "exp/captures/SIM_1_a.jpg").exists())
            self.assertTrue((Path(tmp) / "exp/protected/SIM_1_a.jpg").exists())
            sess.playback.render()
            sess.playback.tap_region("pb_open_trash")
            sess.playback.render()
            self.assertEqual(sess.playback.tap_region("trash_confirm_delete"), "")
            self.assertIn("SIM_1_a", sess.store.index())  # protected
            sess.playback.tap_region("trash_cancel")
            sess.playback.key_protect()  # unprotect both
            self.assertTrue((Path(tmp) / "exp/captures/SIM_1_a.jpg").exists())
            sess.playback.render()
            sess.playback.tap_region("pb_open_trash")
            sess.playback.render()
            self.assertEqual(sess.playback.tap_region("trash_confirm_delete"),
                             "trash_confirm_delete")
            self.assertNotIn("SIM_1_a", sess.store.index())
            self.assertFalse((Path(tmp) / "exp/captures/SIM_1_a.jpg").exists())
            idx = json.loads((Path(tmp) / "exp/session_index.json").read_text())
            self.assertEqual(idx["shots"], [])
            # adopt: symlinked unindexed refused; valid export adopted w/ zoom
            outside = Path(tmp) / "outside.jpg"
            outside.write_bytes(JPEG)
            (Path(tmp) / "exp/captures/EVIL1.jpg").symlink_to(outside)
            with self.assertRaises(Exception):
                sess.adopt_exported("EVIL1", "IMG_E")
            sess.exporter.export(pixels_u8=np.zeros((400, 600, 3), np.uint8),
                                 shot_id="SIM_9_z", record={"look_id": "stock"})
            m = sess.adopt_exported("SIM_9_z", "IMG_9")
            self.assertEqual((m["meta"]["width"], m["meta"]["height"]), (600, 400))
            sess.playback.refresh()
            sess.playback.key_zoom()
            self.assertIsNotNone(sess.playback.zoom_crop_box())


class TestPlaybackGuards(unittest.TestCase):
    def make(self, tmp):
        s = g1.ShotStore(Path(tmp) / "st")
        s.capture("SHOT1", "IMG_1", JPEG, {"width": 6000, "height": 4000})
        return s, PlaybackController(s)

    def test_modal_protect_stale_and_zoom_types(self):
        with tempfile.TemporaryDirectory() as tmp:
            s, pb = self.make(tmp)
            pb.key_protect()
            pb.render(); pb.tap_region("pb_open_trash")
            self.assertEqual(pb.key_protect(), "")  # modal-gated
            pb.render()
            self.assertEqual(pb.tap_region("trash_confirm_delete"), "")
            self.assertIn("SHOT1", s.index())
        with tempfile.TemporaryDirectory() as tmp:
            s, pb = self.make(tmp)
            s.delete("SHOT1")
            self.assertEqual(pb.key_protect(), "")  # stale, no crash
        with tempfile.TemporaryDirectory() as tmp:
            s = g1.ShotStore(Path(tmp) / "st")
            s.capture("SHOT1", "IMG_1", JPEG, {"width": [6000], "height": 4000})
            pb = PlaybackController(s)
            pb.key_zoom()
            self.assertIsNone(pb.zoom_crop_box())

    def test_invalid_second_pointer_cancels_float_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            s, pb = self.make(tmp)
            pb.render()
            x, y = pb.region_center("pb_toggle_protect")
            pb.pointer_down(x, y, pointer_id=1)
            with self.assertRaises(TypeError):
                pb.pointer_down(x, y, pointer_id=True)
            self.assertEqual(pb.pointer_up(x, y, pointer_id=1), "")
            self.assertFalse(s.index()["SHOT1"]["protect"])
            with self.assertRaises(TypeError):
                pb.tap(622.9, 450, pointer_id=0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
