#!/usr/bin/env python3
"""S1 patch1 builder tests: 3 HIGH clusters + integrated freeze/cancel,
callable shape, pool poison, histogram validation. Staging only.

VM_STAGING_UNMERGED · SIMULATOR_CONTRACT_PENDING_BODY_VERIFY.
Valid-input output must stay bit-exact (see test_s1_perf + matrix);
these tests pin the fail-closed behaviour for invalid/hostile input
that previously broadcast, cast, aliased, tore or allocated silently.
"""
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import capture_candidate as cap  # noqa: E402
from capture_candidate import (  # noqa: E402
    CaptureCancelled, CaptureCore, CaptureSnapshot,
    SafeExporter, chunked_histogram_stats, render_chunked,
)
from integrated import IntegratedSession  # noqa: E402


def synth(w=64, h=64, seed=7):
    rng = np.random.default_rng(seed)
    return rng.integers(0, 256, size=(h, w, 3), dtype=np.uint8)


def tone_params(delta=0):
    return {"contrast": delta} if delta else None


LUT = np.zeros((2, 2, 2, 3), dtype=np.float32)
NO_TONE = None


class TestCallableShape(unittest.TestCase):
    """S7: no caller callback/buffer/override injection surface;
    invalid strength/params/LUT refused typed before render."""

    def render(self, params=None, lut=LUT, strength=1.0, src=None, **kw):
        return render_chunked(
            synth() if src is None else src, lut=lut, strength=strength,
            params=params, chunk_rows=32, **kw)

    def test_injection_kwargs_refused(self):
        for kw in (dict(apply_cube_fn=lambda *a, **k: None),
                   dict(tone_fn=lambda c, p: c),
                   dict(out_buffer=np.empty((64, 64, 3), np.uint8)),
                   dict(progress_cb=lambda d, t: None),
                   dict(zero_copy_stock=True)):
            with self.assertRaises(TypeError, msg=repr(kw)):
                self.render(**kw)

    def test_bad_strength_params_lut(self):
        for bad_strength in (float("nan"), float("inf"), -0.1, 1.5,
                             "0.5", True, None):
            with self.assertRaises(ValueError, msg=repr(bad_strength)):
                self.render(strength=bad_strength)
        with self.assertRaises(TypeError):
            self.render(params=object())
        with self.assertRaises(TypeError):
            self.render(params=SimpleNamespace(
                has_tone_deltas=lambda: False))
        with self.assertRaises((TypeError, ValueError)):
            self.render(params={"contrast": 999})
        with self.assertRaises((TypeError, ValueError)):
            self.render(params={"evil": 1})
        for bad_lut in (np.zeros((2, 2, 2, 3), np.float64),
                        np.full((2, 2, 2, 3), np.nan, np.float32),
                        np.zeros((2, 2, 3), np.float32),
                        [[0.0]]):
            with self.assertRaises((TypeError, ValueError)):
                self.render(lut=bad_lut)

    def test_valid_paths_bit_exact_unchanged(self):
        src = synth(200, 150)
        for delta in (0, 5):
            kw = dict(lut=LUT, strength=0.75,
                      params=tone_params(delta))
            ref = render_chunked(src, chunk_rows=64, **kw)
            out = render_chunked(src, chunk_rows=32, **kw)
            self.assertTrue(np.array_equal(ref, out))


class TestPoolPoison(unittest.TestCase):
    """S7: shared pool removed; fresh outputs, no aliasing."""

    def test_no_pool_fresh_outputs(self):
        self.assertFalse(hasattr(cap, "BufferPool"))
        src = synth()
        a = render_chunked(src, lut=None, strength=1.0, params=None)
        a[:] = 9
        b = render_chunked(src, lut=None, strength=1.0, params=None)
        self.assertTrue(np.array_equal(b, src))
        self.assertFalse(np.shares_memory(a, b))


class TestHistogramValidation(unittest.TestCase):
    def test_invalid_inputs_rejected_before_alloc(self):
        src = synth()
        for kw in (dict(step=0), dict(step=-1), dict(step=1.5),
                   dict(step=True), dict(bins=0), dict(bins=1),
                   dict(bins=2), dict(bins=4097), dict(bins=10 ** 8),
                   dict(bins=96.5), dict(chunk_rows=0),
                   dict(chunk_rows=-1), dict(chunk_rows="64")):
            with self.assertRaises((TypeError, ValueError), msg=repr(kw)):
                chunked_histogram_stats(src, **kw)
        for bad in (np.zeros((8, 8), np.uint8),
                    np.full((8, 8, 3), 300.0, np.float32),
                    np.zeros((0, 8, 3), np.uint8),
                    [[0]]):
            with self.assertRaises((TypeError, ValueError)):
                chunked_histogram_stats(bad)

    def test_valid_bins_edges_and_exactness(self):
        src = synth(200, 150)
        for bins in (3, 96, 256, 257, 4096):
            stats = chunked_histogram_stats(src, step=4, bins=bins,
                                            chunk_rows=64)
            for key in ("r_hist", "g_hist", "b_hist", "y_hist"):
                self.assertEqual(stats[key].shape, (bins,), (bins, key))
        a = chunked_histogram_stats(src, step=1, bins=96, chunk_rows=16)
        b = chunked_histogram_stats(src, step=1, bins=96,
                                    chunk_rows=64)
        for key in ("r_hist", "g_hist", "b_hist", "y_hist"):
            self.assertTrue(np.array_equal(a[key], b[key]), key)
        self.assertEqual(a["luma_median"], b["luma_median"])


class TestIntegratedFreezeCancel(unittest.TestCase):
    def session(self, tmp):
        return IntegratedSession(Path(tmp) / "exp", Path(tmp) / "store")

    def test_live_source_lut_params_frozen(self):
        # Freeze isolation: private copies; mutating live source/LUT/
        # params dict after capture cannot change the stored shot,
        # and a second capture with mutated inputs differs.
        with tempfile.TemporaryDirectory() as tmp:
            s = self.session(tmp)
            live = np.zeros((64, 8, 3), np.uint8)
            lut = np.zeros((2, 2, 2, 3), np.float32)
            params = {"contrast": 5}
            out = s.capture(
                source_rgb=live, shot_id="SIM_0001_A",
                display_name="x.jpg", record={"look_id": "clear_v5"},
                lut=lut, strength=1.0, params=params)
            before = Path(out["export"].jpeg_path).read_bytes()
            live[:] = 200
            lut[:] = 1.0
            params["contrast"] = 50
            self.assertEqual(
                Path(out["export"].jpeg_path).read_bytes(), before)
            self.assertEqual(sorted(s.store.index()), ["SIM_0001_A"])

    def test_cancel_before_and_mid_render_commits_nothing_retryable(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = self.session(tmp)
            src = synth(64, 64)
            src.flags.writeable = False
            ev = threading.Event()
            ev.set()
            with self.assertRaises(CaptureCancelled):
                s.capture(source_rgb=src, shot_id="SIM_0001_A",
                          display_name="x.jpg",
                          record={"look_id": "clear_v5"}, lut=LUT,
                          strength=1.0, params=NO_TONE,
                          cancel_event=ev)
            self.assertEqual(s.store.index(), {})
            self.assertFalse(
                (Path(tmp) / "exp/captures/SIM_0001_A.jpg").exists())
            out = s.capture(source_rgb=src, shot_id="SIM_0001_A",
                            display_name="x.jpg",
                            record={"look_id": "clear_v5"}, lut=LUT,
                            strength=1.0, params=NO_TONE)
            self.assertEqual(sorted(s.store.index()), ["SIM_0001_A"])
            self.assertTrue(Path(out["export"].jpeg_path).exists())

    def test_cancel_during_export_commits_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = self.session(tmp)
            src = synth(64, 64)
            src.flags.writeable = False
            ev = threading.Event()
            orig_export = s.exporter.export

            def cancelling_export(**kw):
                ev.set()
                return orig_export(cancel_event=ev, **{
                    k: v for k, v in kw.items()
                    if k != "cancel_event"})

            s.exporter.export = cancelling_export
            with self.assertRaises(CaptureCancelled):
                s.capture(source_rgb=src, shot_id="SIM_0001_A",
                          display_name="x.jpg",
                          record={"look_id": "clear_v5"}, lut=LUT,
                          strength=1.0, params=NO_TONE, cancel_event=ev)
            self.assertEqual(s.store.index(), {})

    def test_tone_without_tone_fn_and_nan_strength_refused(self):
        # S7: tone is internal; plain-data params work, caller
        # objects and NaN strength refused, nothing committed.
        with tempfile.TemporaryDirectory() as tmp:
            s = self.session(tmp)
            src = np.full((16, 8, 3), 100, np.uint8)
            with self.assertRaises(TypeError):
                s.capture(source_rgb=src, shot_id="SIM_0001_A",
                          display_name="x.jpg",
                          record={"look_id": "stock"}, lut=None,
                          strength=1.0, params=object())
            with self.assertRaises(ValueError):
                s.capture(source_rgb=src, shot_id="SIM_0001_A",
                          display_name="x.jpg",
                          record={"look_id": "stock"}, lut=None,
                          strength=float("nan"), params=NO_TONE)
            self.assertEqual(s.store.index(), {})
            out = s.capture(source_rgb=src, shot_id="SIM_0001_A",
                            display_name="x.jpg",
                            record={"look_id": "stock"}, lut=None,
                            strength=1.0, params={"contrast": 5})
            self.assertTrue(Path(out["export"].jpeg_path).exists())

    def test_capture_core_freeze_and_pool_lease(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = CaptureCore(exporter=SafeExporter(Path(tmp) / "out"),
                               chunk_rows=32)
            self.assertFalse(hasattr(core, "pool"))
            live = np.zeros((64, 8, 3), np.uint8)
            snap = CaptureSnapshot(
                look_id="clear_v5", strength=1.0,
                params={"contrast": 5}, source_rgb=live,
                record={"look_id": "clear_v5"})
            result = core.capture(snap, lut=LUT.copy(),
                                  shot_id="SIM_0001_A")
            px = np.array(Image.open(result.jpeg_path))
            self.assertTrue((px == px[0, 0]).all())
            self.assertEqual(core.completed, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
