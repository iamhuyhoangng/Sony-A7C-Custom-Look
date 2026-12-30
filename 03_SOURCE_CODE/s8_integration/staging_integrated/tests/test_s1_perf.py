#!/usr/bin/env python3
"""S1 builder perf-optimization tests (synthetic, no color change).

VM_STAGING_UNMERGED · SIMULATOR_CONTRACT_PENDING_BODY_VERIFY.
Covers: chunk sweep {16,32,48,64} bit-exact vs single-chunk reference
for looks x strengths x tone, orientations 1-8, in-place postprocess
never mutating LUT/source, no shared pool, integrated chunk
set, histogram exactness vs the naive formula.
Real-LUT 24MP evidence is in perf_s1.py / perf_s1/results_*.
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
    ALLOWED_CHUNK_ROWS, DEFAULT_CHUNK_ROWS,
    chunked_histogram_stats, load_oriented_rgb, render_chunked,
)
from integrated import IntegratedSession  # noqa: E402


def synth(w=640, h=426, seed=7):
    rng = np.random.default_rng(seed)
    x = np.linspace(0, 255, w, dtype=np.float32)[None, :, None]
    y = np.linspace(0, 255, h, dtype=np.float32)[:, None, None]
    arr = np.concatenate([np.broadcast_to(x, (h, w, 1)),
                          np.broadcast_to(y, (h, w, 1)),
                          np.broadcast_to((x + y) / 2, (h, w, 1))], axis=2)
    arr = arr.astype(np.uint8)
    arr[h // 4:h // 2, w // 4:w // 2] = (220, 60, 90)
    noise = rng.integers(0, 9, size=(h, w, 1), dtype=np.uint8)
    return np.clip(arr.astype(np.int16) + noise, 0, 255).astype(np.uint8)


def tone_params(delta=0):
    return {"contrast": delta} if delta else None


class TestS1Render(unittest.TestCase):
    def test_default_chunk_is_sweep_winner(self):
        self.assertEqual(DEFAULT_CHUNK_ROWS, 32)
        self.assertEqual(ALLOWED_CHUNK_ROWS, (16, 32, 48, 64))

    def test_chunk_sweep_bit_exact_looks_strengths_tone(self):
        src = synth()
        src_before = src.copy()
        lut = np.zeros((2, 2, 2, 3), dtype=np.float32)
        for look_lut in (None, lut):  # stock + graded look
            for strength in (0.0, 0.5, 1.0):
                for delta in (0, 5):
                    kw = dict(lut=look_lut, strength=strength,
                              params=tone_params(delta))
                    ref = render_chunked(src, chunk_rows=64, **kw)
                    for rows in ALLOWED_CHUNK_ROWS:
                        out = render_chunked(src, chunk_rows=rows, **kw)
                        maxdiff = int(np.abs(
                            ref.astype(np.int16)
                            - out.astype(np.int16)).max())
                        self.assertEqual(
                            maxdiff, 0,
                            (look_lut is None, strength, delta, rows))
        self.assertTrue(np.array_equal(src, src_before))

    def test_orientations_1_to_8_bit_exact(self):
        stored = synth(320, 213)
        lut = np.zeros((2, 2, 2, 3), dtype=np.float32)
        with tempfile.TemporaryDirectory() as tmp:
            for orient in range(1, 9):
                exif = Image.Exif()
                exif[274] = orient
                path = Path(tmp) / f"o{orient}.jpg"
                Image.fromarray(stored).save(
                    path, quality=95, exif=exif.tobytes())
                sample = load_oriented_rgb(path)
                if orient in (5, 6, 7, 8):
                    self.assertEqual((sample.width, sample.height),
                                     (213, 320), orient)
                else:
                    self.assertEqual((sample.width, sample.height),
                                     (320, 213), orient)
                for strength in (0.0, 0.5, 1.0):
                    kw = dict(lut=lut, strength=strength, params=tone_params(3))
                    ref = render_chunked(sample.full_rgb_u8,
                                         chunk_rows=64, **kw)
                    out = render_chunked(sample.full_rgb_u8, **kw)
                    self.assertTrue(np.array_equal(ref, out),
                                    (orient, strength))

    def test_inplace_never_mutates_lut_or_source(self):
        src = synth(200, 150)
        src_before = src.copy()
        lut = np.full((2, 2, 2, 3), 0.5, dtype=np.float32)
        lut_before = lut.copy()
        out = render_chunked(src, lut=lut, strength=1.0, params=None,
                             chunk_rows=32)
        self.assertTrue(np.array_equal(lut, lut_before))
        self.assertTrue(np.array_equal(src, src_before))
        self.assertTrue((out == 128).all())  # rint(0.5*255) = 128

    def test_tone_identity_and_stock_paths(self):
        src = synth(200, 150)
        out = render_chunked(src, lut=None, strength=0.0, params=None, chunk_rows=32)
        self.assertTrue(np.array_equal(out, src))
        out2 = render_chunked(src, lut=None, strength=0.0, params=None,
                              chunk_rows=32)
        self.assertTrue(np.array_equal(out2, src))
        self.assertIsNot(out2, src)

    def test_pool_checkout_safe(self):
        # S7: no shared BufferPool at all; outputs are fresh local
        # arrays that never alias each other or the source.
        self.assertFalse(hasattr(cap, "BufferPool"))
        src = synth(64, 64)
        a = render_chunked(src, lut=None, strength=1.0, params=None)
        b = render_chunked(src, lut=None, strength=1.0, params=None)
        self.assertIsNot(a, b)
        self.assertFalse(np.shares_memory(a, b))
        self.assertFalse(np.shares_memory(a, src))

    def test_histogram_exact_vs_naive(self):
        src = synth(800, 600)
        stats = chunked_histogram_stats(src, step=4, bins=96, chunk_rows=64)
        sub = src[::4, ::4].astype(np.float32)
        luma = np.clip(0.2126 * sub[:, :, 0] + 0.7152 * sub[:, :, 1]
                       + 0.0722 * sub[:, :, 2], 0, 255)
        kernel = np.array([0.15, 0.70, 0.15], dtype=np.float32)
        for ch, key in enumerate(("r_hist", "g_hist", "b_hist")):
            hist, _ = np.histogram(sub[:, :, ch], bins=96, range=(0, 256))
            expect = np.convolve(hist.astype(np.float32), kernel,
                                 mode="same")
            self.assertTrue(np.array_equal(stats[key], expect), key)
        y_hist, _ = np.histogram(luma, bins=96, range=(0, 256))
        self.assertTrue(np.array_equal(
            stats["y_hist"],
            np.convolve(y_hist.astype(np.float32), kernel, mode="same")))
        self.assertEqual(stats["luma_median"],
                         round(float(np.median(luma)), 2))
        self.assertEqual(
            stats["clip_hi_pct"],
            round(float((sub >= 252.0).any(axis=2).sum())
                  / stats["subsampled_pixels"] * 100, 4))
        self.assertEqual(
            stats["clip_lo_pct"],
            round(float((sub <= 3.0).all(axis=2).sum())
                  / stats["subsampled_pixels"] * 100, 4))


class TestS1Integrated(unittest.TestCase):
    def test_chunk_set_and_meta(self):
        src = synth(320, 213)
        src.flags.writeable = False
        lut = np.zeros((2, 2, 2, 3), dtype=np.float32)
        params = None
        with tempfile.TemporaryDirectory() as tmp:
            s = IntegratedSession(Path(tmp) / "exp", Path(tmp) / "store")
            for i, rows in enumerate(ALLOWED_CHUNK_ROWS):
                out = s.capture(
                    source_rgb=src, shot_id=f"SIM_{i + 1:04d}_X",
                    display_name="IMG.JPG", record={"look_id": "clear_v5"},
                    lut=lut, strength=0.75, params=params, chunk_rows=rows)
                self.assertEqual(out["manifest"]["meta"]["chunk_rows"], rows)
            # No full-res buffer retained between captures (S1 probe).
            self.assertFalse(hasattr(s, "_render_pool"))
            for bad in (0, 128, 256, 1000, "32", 32.0, True, None):
                with self.assertRaises(ValueError, msg=repr(bad)):
                    s.capture(source_rgb=src, shot_id="SIM_0009_X",
                              display_name="IMG.JPG",
                              record={"look_id": "clear_v5"}, lut=lut,
                              strength=0.75, params=params, chunk_rows=bad)

    def test_concurrent_captures_distinct_buffers(self):
        src = synth(640, 426)
        src.flags.writeable = False
        lut = np.zeros((2, 2, 2, 3), dtype=np.float32)
        with tempfile.TemporaryDirectory() as tmp:
            s = IntegratedSession(Path(tmp) / "exp", Path(tmp) / "store")
            errors = []

            def run(shot):
                try:
                    s.capture(source_rgb=src, shot_id=shot,
                              display_name="IMG.JPG",
                              record={"look_id": "clear_v5"}, lut=lut,
                              strength=0.75, params=None)
                except Exception as e:  # noqa: BLE001
                    errors.append(e)

            threads = [threading.Thread(target=run, args=(shot,))
                       for shot in ("SIM_0001_A", "SIM_0002_B")]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=30)
            self.assertEqual(errors, [])
            self.assertEqual(sorted(s.store.index()),
                             ["SIM_0001_A", "SIM_0002_B"])
            a = (Path(tmp) / "exp/captures/SIM_0001_A.jpg").read_bytes()
            b = (Path(tmp) / "exp/captures/SIM_0002_B.jpg").read_bytes()
            self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main(verbosity=2)
