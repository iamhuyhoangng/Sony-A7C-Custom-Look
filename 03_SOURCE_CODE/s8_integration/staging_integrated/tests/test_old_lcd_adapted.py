#!/usr/bin/env python3
"""Old LCD adverse/G4 relevant cases adapted to staging: guard cases A1-A7
(now with explicit pointer_id) and playback adverse equivalents B2/B8/B10/
B11/B12/B15 on PlaybackController. Renderer/hit-map/AF-grid cases are not
carried (renderer not in staging; geometry contract is in playback.py).
"""
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import input_dispatch as lcd  # noqa: E402
from integrated import IntegratedSession  # noqa: E402


class TestGuardAdverseOld(unittest.TestCase):
    def test_A1_far_second_pointer_cancels(self):
        g = lcd.TouchPolicyGuard(drag_threshold_px=8)
        g.on_press(100, 100, pointer_id=1)
        g.on_press(400, 300, pointer_id=2)
        self.assertEqual(g.state, "CANCELLED")
        self.assertEqual(g.on_release(102, 101, pointer_id=1), (False, 100, 100))
        self.assertEqual(g.state, "CANCELLED")  # pointer 2 still down (S0)
        self.assertFalse(g.on_release(400, 300, pointer_id=2)[0])
        self.assertEqual(g.state, "IDLE")

    def test_A2_duplicate_same_pointer_within_slop_ignored(self):
        g = lcd.TouchPolicyGuard()
        g.on_press(100, 100, pointer_id=1)
        g.on_press(104, 103, pointer_id=1)
        self.assertEqual(g.on_release(105, 102, pointer_id=1), (True, 100, 100))

    def test_A2b_second_pointer_within_slop_also_cancels(self):
        g = lcd.TouchPolicyGuard()
        g.on_press(100, 100, pointer_id=1)
        g.on_press(104, 103, pointer_id=2)  # distinct contact = multi-touch
        self.assertEqual(g.state, "CANCELLED")
        self.assertFalse(g.on_release(105, 102, pointer_id=1)[0])
        self.assertFalse(g.on_release(104, 103, pointer_id=2)[0])

    def test_A3_cancelled_not_revived_next_tap_ok(self):
        g = lcd.TouchPolicyGuard()
        g.on_press(100, 100, pointer_id=1)
        g.on_press(400, 300, pointer_id=2)
        g.on_press(101, 100, pointer_id=1)
        self.assertFalse(g.on_release(101, 100, pointer_id=1)[0])
        self.assertFalse(g.on_release(400, 300, pointer_id=2)[0])
        g.on_press(200, 200, pointer_id=1)
        self.assertEqual(g.on_release(201, 200, pointer_id=1), (True, 200, 200))

    def test_A4_drag_double_release_no_stuck_lock(self):
        g = lcd.TouchPolicyGuard()
        g.on_press(100, 100, pointer_id=1)
        self.assertFalse(g.on_release(130, 100, pointer_id=1)[0])
        self.assertFalse(g.on_release(100, 100, pointer_id=1)[0])
        g.on_press(100, 100, pointer_id=1)
        self.assertEqual(g.on_release(103, 100, pointer_id=1), (True, 100, 100))

    def test_A5_reset_from_down_and_cancelled(self):
        g = lcd.TouchPolicyGuard()
        g.on_press(100, 100, pointer_id=1)
        g.reset()
        self.assertFalse(g.on_release(100, 100, pointer_id=1)[0])
        g.on_press(100, 100, pointer_id=1)
        g.on_press(400, 300, pointer_id=2)
        g.reset()
        self.assertFalse(g.on_release(400, 300, pointer_id=2)[0])
        g.on_press(50, 50, pointer_id=1)
        self.assertEqual(g.on_release(50, 50, pointer_id=1), (True, 50, 50))
        self.assertEqual(g.state, "IDLE")

    def test_A6_slop_boundary(self):
        g = lcd.TouchPolicyGuard()
        g.on_press(100, 100, pointer_id=1)
        self.assertTrue(g.on_release(108, 108, pointer_id=1)[0])
        g.on_press(100, 100, pointer_id=1)
        self.assertFalse(g.on_release(109, 100, pointer_id=1)[0])

    def test_A7_gate_map_total_fail_closed(self):
        gate = lcd.region_touch_gate
        self.assertEqual(gate("open_selector"), "touch_fn")
        self.assertEqual(gate("select_look:stock"), "touch_fn")
        self.assertEqual(gate("param_bar:0"), "touch_fn")
        self.assertEqual(gate("toggle_disp"), "touch_menu")
        self.assertEqual(gate("settings_row:4"), "touch_menu")
        self.assertEqual(gate("calib_select:1"), "touch_menu")
        self.assertEqual(gate("pb_open_trash"), "touch_playback")
        self.assertEqual(gate("trash_confirm_delete"), "touch_playback")
        self.assertIsNone(gate("trash_cancel"))
        self.assertIsNone(gate("toggle_touch:touch_fn"))
        self.assertEqual(gate("bogus_region"), "")
        self.assertEqual(gate(None), "")

    def test_pointer_id_and_coords_typed(self):
        g = lcd.TouchPolicyGuard()
        with self.assertRaises(TypeError):
            g.on_press(100, 100)  # explicit pointer_id required
        with self.assertRaises(TypeError):
            g.on_press(100, 100, pointer_id=True)
        with self.assertRaises(TypeError):
            g.on_press("100", 100, pointer_id=1)
        with self.assertRaises(TypeError):
            g.on_press(float("nan"), 100, pointer_id=1)
        with self.assertRaises(TypeError):
            g.on_press(100, float("inf"), pointer_id=1)


class TestPlaybackAdverseOld(unittest.TestCase):
    def make(self, tmp):
        s = IntegratedSession(Path(tmp) / "exp", Path(tmp) / "store")
        src = (np.arange(800 * 1200 * 3) % 256).astype(np.uint8).reshape(800, 1200, 3)
        s.capture(source_rgb=src, shot_id="SIM_0001_X",
                  display_name="IMG_0001.JPG", record={"look_id": "stock"})
        return s

    def test_B2_playback_off_blocks_cancel_escapes(self):
        with tempfile.TemporaryDirectory() as tmp:
            pb = self.make(tmp).playback
            pb.touch_enabled["touch_playback"] = False
            self.assertEqual(pb.tap_region("pb_toggle_zoom"), "")
            self.assertEqual(pb.tap_region("pb_toggle_protect"), "")
            self.assertEqual(pb.tap_region("pb_open_trash"), "")
            self.assertIsNone(pb.modal)
            pb.key_trash()
            self.assertEqual(pb.tap_region("trash_confirm_delete"), "")
            self.assertEqual(pb.current_shot_id(), "SIM_0001_X")
            self.assertEqual(pb.tap_region("trash_cancel"), "trash_cancel")

    def test_B8_stale_frame_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            pb = self.make(tmp).playback
            pb.render()
            x, y = pb.region_center("pb_open_trash")
            pb.key_zoom()  # generation flips, no re-render
            self.assertEqual(pb.tap(x, y, pointer_id=1), "")
            self.assertIsNone(pb.modal)
            self.assertEqual(pb.tap_region("pb_open_trash"), "pb_open_trash")

    def test_B10_mid_gesture_toggle_flip_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            pb = self.make(tmp).playback
            pb.render()
            x, y = pb.region_center("pb_open_trash")
            pb.pointer_down(x, y, pointer_id=1)
            pb.touch_enabled["touch_playback"] = False
            self.assertEqual(pb.pointer_up(x, y, pointer_id=1), "")
            self.assertIsNone(pb.modal)
            pb.touch_enabled["touch_playback"] = True
            self.assertEqual(pb.tap_region("pb_open_trash"), "pb_open_trash")

    def test_B11_mid_gesture_modal_change_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            pb = self.make(tmp).playback
            pb.render()
            x, y = pb.region_center("pb_toggle_protect")
            pb.pointer_down(x, y, pointer_id=1)
            pb.key_trash()  # modal flips mid-gesture
            self.assertEqual(pb.pointer_up(x, y, pointer_id=1), "")
            self.assertFalse(pb.current_manifest()["protect"])

    def test_B12_unknown_region_no_fallthrough(self):
        with tempfile.TemporaryDirectory() as tmp:
            pb = self.make(tmp).playback
            pb.render()
            pb._rendered_regions.append(
                lcd.TouchHitRegion("bogus_region", 300, 200, 340, 240))
            self.assertEqual(pb.tap(320, 220, pointer_id=1), "")
            self.assertIsNone(pb.modal)

    def test_B15_reenable_mid_modal_fresh_confirm_deletes(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = self.make(tmp)
            pb = s.playback
            pb.touch_enabled["touch_playback"] = False
            pb.key_trash()
            self.assertEqual(pb.tap_region("trash_confirm_delete"), "")
            self.assertEqual(pb.current_shot_id(), "SIM_0001_X")
            pb.touch_enabled["touch_playback"] = True
            self.assertEqual(pb.tap_region("trash_confirm_delete"),
                             "trash_confirm_delete")
            self.assertIsNone(pb.current_shot_id())
            self.assertTrue((Path(tmp) / "store/trash/SIM_0001_X").is_dir())

    def test_out_of_bounds_tap_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            pb = self.make(tmp).playback
            pb.render()
            for x, y in ((-1, 240), (640, 240), (320, -1), (320, 480)):
                self.assertEqual(pb.tap(x, y, pointer_id=1), "")
            self.assertIsNone(pb.modal)


if __name__ == "__main__":
    unittest.main(verbosity=2)
