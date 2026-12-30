#!/usr/bin/env python3
"""S3 patch1 APP_CORE contract tests (staging core, synthetic only).

Pins the public surface documented in contracts/APP_CORE_CONTRACT.md:
module labels/locks, chunk/cap constants, strict-JSON rejection,
integrated capture -> protect -> delete, cancel-commits-nothing,
render bit-exactness across chunk rows, EXIF sanitisation, cube
import/rollback (ID03 mechanism) and touch-region fail-closed.
This does NOT describe or replace app/core.py (absent on VM, ID03
THEO HO SO) and proves nothing about a real body: 0/18
body-verified, REAL CAMERA NO-GO, isp_sync_gate=0.
"""
import inspect
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image

_here = Path(__file__).resolve()
ROOT = next(p for p in (_here.parents[1],
                        _here.parents[1] / "staging_integrated",
                        _here.parents[2] / "staging_integrated")
            if (p / "shot_store.py").is_file())
sys.path.insert(0, str(ROOT))

import capture_candidate as cap  # noqa: E402
import input_dispatch as inp  # noqa: E402
import integrated as integ  # noqa: E402
import playback as pb  # noqa: E402
import shot_store as ss  # noqa: E402
from capture_candidate import (  # noqa: E402
    CaptureCancelled, CaptureCore, SafeExporter, render_chunked,
    sanitize_exif)
from integrated import IntegratedSession  # noqa: E402
from shot_store import Conflict, ShotStore  # noqa: E402

NO_TONE = None
LUT = np.zeros((2, 2, 2, 3), dtype=np.float32)




def synth(w=64, h=64, seed=7):
    rng = np.random.default_rng(seed)
    return rng.integers(0, 256, size=(h, w, 3), dtype=np.uint8)


class TestSurfaceAndLocks(unittest.TestCase):
    def test_labels(self):
        for mod in (ss, inp, pb, integ):
            self.assertEqual(mod.STAGING_LABEL, "VM_STAGING_UNMERGED")
        self.assertEqual(inp.CONTRACT_LABEL,
                         "SIMULATOR_CONTRACT_PENDING_BODY_VERIFY")
        self.assertEqual(integ.LABEL,
                         "SIMULATOR_CONTRACT_PENDING_BODY_VERIFY")

    def test_public_surface(self):
        for name in ("capture", "recover", "index", "set_protect",
                     "delete", "restore_from_trash", "import_cube",
                     "current_cube", "rollback_cube",
                     "adopt_cube_version"):
            self.assertTrue(callable(getattr(ShotStore, name)), name)
        for name in ("export", "set_protected", "delete_exported",
                     "validate_exported", "exported_record",
                     "recover_index", "next_seq_floor"):
            self.assertTrue(callable(getattr(SafeExporter, name)), name)
        for name in ("capture", "adopt_exported"):
            self.assertTrue(callable(getattr(IntegratedSession, name)),
                            name)
        for name in ("render", "refresh", "key_trash", "key_back",
                     "key_protect", "key_zoom", "pointer_down",
                     "pointer_up", "tap", "tap_region", "zoom_crop_box"):
            self.assertTrue(callable(getattr(pb.PlaybackController, name)),
                            name)
        self.assertTrue(callable(CaptureCore.capture))
        sig = inspect.signature(IntegratedSession.capture)
        for p in ("source_rgb", "shot_id", "record", "lut", "strength",
                  "params", "chunk_rows", "cancel_event"):
            self.assertIn(p, sig.parameters)
        # S7: no caller callback/buffer/override injection surface.
        for p in ("apply_cube_fn", "tone_fn", "out_buffer",
                  "progress_cb", "zero_copy_stock"):
            self.assertNotIn(p, sig.parameters)

    def test_caps_and_chunks(self):
        self.assertEqual(cap.DEFAULT_CHUNK_ROWS, 32)
        self.assertEqual(cap.ALLOWED_CHUNK_ROWS, (16, 32, 48, 64))
        self.assertEqual(ss._MAX_JSON, 2 * 1024 * 1024)
        self.assertEqual(ss._MAX_META_DEPTH, 64)
        self.assertEqual(ss._MAX_META_BREADTH, 10000)
        self.assertEqual(cap._MAX_RECORD_BYTES, 2 * 1024 * 1024)
        self.assertEqual(cap._MAX_NEXT_SEQ, 999_999_999)


class TestDataContract(unittest.TestCase):
    def test_strict_json_meta_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ShotStore(Path(tmp) / "store")
            for bad in ({"x": float("nan")}, {"x": (1, 2)},
                        {1: "int-key"}, {"x": b"bytes"},
                        {"x": {"y": float("inf")}}):
                with self.assertRaises(Conflict):
                    store.capture("SIM_0001_A", "x.jpg", b"\xff\xd8\xff",
                                  bad)
            self.assertEqual(store.index(), {})

    def test_cube_import_rollback_id03_mechanism(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ShotStore(Path(tmp) / "store")
            store.import_cube("clear_v5", "v1", b"cube-v1-bytes",
                              {"look": "clear"})
            self.assertEqual(store.current_cube("clear_v5")["version"],
                             "v1")
            store.import_cube("clear_v5", "v2", b"cube-v2-bytes",
                              {"look": "clear"})
            self.assertEqual(store.current_cube("clear_v5")["version"],
                             "v2")
            store.rollback_cube("clear_v5")
            self.assertEqual(store.current_cube("clear_v5")["version"],
                             "v1")


class TestRenderContract(unittest.TestCase):
    def test_chunk_rows_bit_exact(self):
        src = synth(96, 80)
        outs = [render_chunked(src, lut=LUT, strength=0.75,
                               params=NO_TONE, chunk_rows=r)
                for r in cap.ALLOWED_CHUNK_ROWS]
        for out in outs[1:]:
            self.assertTrue(np.array_equal(outs[0], out))
            self.assertEqual(int(np.abs(
                outs[0].astype(int) - out.astype(int)).max()), 0)

    def test_exif_sanitize_orientation_dims(self):
        exif = Image.Exif()
        exif[274] = 6          # orientation
        exif[256] = 4000       # stale width
        exif[257] = 6000       # stale height
        exif[271] = "SONY"     # make preserved, nothing fabricated
        out = sanitize_exif(exif.tobytes(), 6000, 4000)
        got = Image.Exif()
        got.load(out)
        self.assertEqual(got[274], 1)
        self.assertEqual((got[256], got[257]), (6000, 4000))
        self.assertEqual(got[271], "SONY")
        self.assertNotIn(37500, got)  # no fabricated MakerNote


class TestIntegratedContract(unittest.TestCase):
    def session(self, tmp):
        return IntegratedSession(Path(tmp) / "exp", Path(tmp) / "store")

    def capture(self, s, sid="SIM_0001_A", **kw):
        return s.capture(source_rgb=synth(), shot_id=sid,
                         display_name="x.jpg",
                         record={"look_id": "clear_v5"}, lut=LUT,
                         strength=1.0, params=NO_TONE, **kw)

    def test_capture_protect_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = self.session(tmp)
            out = self.capture(s)
            self.assertTrue(Path(out["export"].jpeg_path).is_file())
            self.assertEqual(sorted(s.store.index()), ["SIM_0001_A"])
            self.assertTrue(s._set_protect_both("SIM_0001_A", True))
            self.assertFalse(s._delete_both("SIM_0001_A"))
            self.assertTrue(s._set_protect_both("SIM_0001_A", False))
            self.assertTrue(s._delete_both("SIM_0001_A"))
            self.assertEqual(s.store.index(), {})

    def test_cancel_commits_nothing_retryable(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = self.session(tmp)
            ev = threading.Event()
            ev.set()
            with self.assertRaises(CaptureCancelled):
                self.capture(s, cancel_event=ev)
            self.assertEqual(s.store.index(), {})
            self.capture(s)  # same id retries cleanly
            self.assertEqual(sorted(s.store.index()), ["SIM_0001_A"])

    def test_recover_never_crashes_on_corrupt_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = self.session(tmp)
            self.capture(s)
            idx = Path(tmp) / "exp" / "session_index.json"
            if not idx.is_file():
                idx = next((Path(tmp) / "exp").glob("*.json"))
            idx.write_bytes(b"{not json!!")
            report = s.exporter.recover_index()
            self.assertIsInstance(report, dict)
            self.assertEqual(sorted(s.store.index()), ["SIM_0001_A"])


class TestTouchContract(unittest.TestCase):
    def test_region_suffix_fail_closed(self):
        self.assertTrue(inp.validate_region_id("select_look:clear_v5"))
        self.assertEqual(inp.region_touch_gate("select_look:clear_v5"),
                         "touch_fn")
        self.assertFalse(inp.validate_region_id("select_look:evil"))
        self.assertFalse(inp.validate_region_id("../trash"))
        self.assertEqual(inp.region_touch_gate("unknown_region_xyz"), "")


if __name__ == "__main__":
    unittest.main()
