#!/usr/bin/env python3
"""Old capture relevant tests adapted to staging (synthetic, no LUT repo:
per-pixel fake cube/tone stand in for injected baseline callables; render
chunking math is the candidate's unchanged code). Corrupt-index case is
adapted to the S0 contract: quarantine + structured recovery instead of
refusal, still no overwrite / no seq reset. Baseline-bug documentation
tests are not carried (baseline immutable, already evidenced).
"""
import errno
import hashlib
import io
import json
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
from capture_candidate import (  # noqa: E402
    CaptureBusy, CaptureCancelled, CaptureCore, CaptureSnapshot,
    DuplicateShot, SafeExporter, chunked_histogram_stats, enospc_hook,
    load_oriented_rgb, render_chunked, sanitize_exif,
)


def synth(w=640, h=480, seed=7):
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


class TestRenderOld(unittest.TestCase):
    def test_bit_exact_chunks_strengths_tone(self):
        src = synth(900, 700)
        lut = np.zeros((2, 2, 2, 3), dtype=np.float32)
        for strength in (0.0, 0.75, 1.0):
            for delta in (0, 5, -7):
                ref = render_chunked(src, lut=lut, strength=strength,
                                     params=tone_params(delta),
                                     chunk_rows=64)
                for rows in (16, 32, 48, 64):
                    out = render_chunked(src, lut=lut, strength=strength,
                                         params=tone_params(delta), chunk_rows=rows)
                    self.assertTrue(np.array_equal(ref, out),
                                    (strength, delta, rows))

    def test_stock_and_zero_copy_guard(self):
        src = synth(120, 90)
        out = render_chunked(src, lut=None, strength=1.0, params=None,
                             chunk_rows=64)
        self.assertTrue(np.array_equal(out, src))
        self.assertIsNot(out, src)
        self.assertFalse(np.shares_memory(out, src))
        ro = src.copy()
        ro.flags.writeable = False
        out2 = render_chunked(ro, lut=None, strength=1.0, params=None,
                              chunk_rows=64)
        self.assertIsNot(out2, ro)  # S7: no zero-copy aliasing
        with self.assertRaises(TypeError):
            render_chunked(src, lut=None, strength=1.0, params=None,
                           chunk_rows=64, zero_copy_stock=True)

    def test_chunk_rows_typing(self):
        src = synth(30, 20)
        for bad, exc in ((0, ValueError), (-1, ValueError), (2.5, TypeError),
                         ("64", TypeError), (None, TypeError), (True, TypeError)):
            with self.assertRaises(exc, msg=repr(bad)):
                render_chunked(src, lut=None, strength=1.0, params=None,
                               chunk_rows=bad)

    def test_source_not_mutated_pool_reuse(self):
        src = synth(200, 150)
        before = hashlib.sha256(src.tobytes()).hexdigest()
        out = render_chunked(src, lut=np.zeros((2, 2, 2, 3), np.float32),
                             strength=0.75, params=None, chunk_rows=64)
        self.assertEqual(hashlib.sha256(src.tobytes()).hexdigest(), before)
        self.assertFalse(np.array_equal(out, src))
        self.assertFalse(np.shares_memory(out, src))
        with self.assertRaises(TypeError):  # no caller buffer injection
            render_chunked(src, lut=None, strength=1.0, params=None,
                           chunk_rows=64, out_buffer=np.empty_like(src))

    def test_histogram_chunked_equals_naive(self):
        src = synth(800, 600)
        stats = chunked_histogram_stats(src, step=4, bins=96, chunk_rows=64)
        sub = src[::4, ::4].astype(np.float32)
        luma = np.clip(0.2126 * sub[:, :, 0] + 0.7152 * sub[:, :, 1]
                       + 0.0722 * sub[:, :, 2], 0, 255)
        self.assertEqual(stats["subsampled_pixels"], sub.shape[0] * sub.shape[1])
        self.assertAlmostEqual(stats["luma_median"],
                               round(float(np.median(luma)), 2), places=6)
        total = sub.shape[0] * sub.shape[1]
        self.assertAlmostEqual(
            stats["clip_hi_pct"],
            round(float((sub >= 252.0).any(axis=2).sum()) / total * 100, 4),
            places=6)

    def test_cancel_mid_render(self):
        src = synth(900, 700)
        ev = threading.Event()
        ev.set()
        with self.assertRaises(CaptureCancelled):
            render_chunked(src, lut=np.zeros((2, 2, 2, 3), np.float32),
                           strength=0.75, params=None,
                           chunk_rows=64, cancel_event=ev)

    def test_max_in_flight_busy_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = CaptureCore(exporter=SafeExporter(Path(tmp) / "out"),
                               chunk_rows=64)
            src = synth(640, 480)
            src.flags.writeable = False
            snap = CaptureSnapshot(look_id="clear_v5", strength=0.75,
                                   params=None, source_rgb=src,
                                   record={"look_id": "clear_v5"})
            started = threading.Event()
            release = threading.Event()
            orig_export = core.exporter.export

            def slow_export(**kw):
                started.set()
                release.wait(timeout=10)
                return orig_export(**kw)

            core.exporter.export = slow_export
            lut = np.zeros((2, 2, 2, 3), np.float32)
            t = threading.Thread(target=lambda: core.capture(
                snap, lut=lut, shot_id="SIM_0001_X"))
            t.start()
            self.assertTrue(started.wait(timeout=10))
            with self.assertRaises(CaptureBusy):
                core.capture(snap, lut=lut, shot_id="SIM_0002_X")
            release.set()
            t.join(timeout=30)
            self.assertEqual(core.max_in_flight_observed, 1)
            self.assertEqual(core.completed, 1)
            self.assertEqual(core.rejected_busy, 1)


class TestExportOld(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.exporter = SafeExporter(self.root / "out")
        self.pixels = synth()

    def tearDown(self):
        self.tmp.cleanup()

    def export(self, shot_id="SIM_0001_CLEAR75", **kw):
        return self.exporter.export(pixels_u8=self.pixels, shot_id=shot_id,
                                    record={"look_id": "clear_v5"}, **kw)

    def assert_no_partials(self):
        leftovers = [p.name for p in (self.root / "out" / "captures").iterdir()
                     if ".tmp" in p.name or p.name.startswith(".cand")]
        leftovers += [p.name for p in (self.root / "out").iterdir()
                      if ".tmp" in p.name]
        self.assertEqual(leftovers, [])

    def test_jpeg_integrity_444_fullres(self):
        res = self.export()
        with Image.open(res.jpeg_path) as im:
            self.assertEqual(im.format, "JPEG")
            self.assertEqual(im.size, (640, 480))
            im.load()
        data = res.jpeg_path.read_bytes()
        i = 2
        factors = None
        while i < len(data) - 9:
            if data[i] == 0xFF and data[i + 1] in (0xC0, 0xC2):
                factors = [data[i + 11 + 3 * k] for k in range(data[i + 9])]
                break
            i += 2 + int.from_bytes(data[i + 2:i + 4], "big")
        self.assertEqual(factors, [0x11, 0x11, 0x11])  # 4:4:4
        meta = json.loads(res.meta_path.read_text())
        self.assertEqual((meta["width"], meta["height"]), (640, 480))
        self.assert_no_partials()

    def test_duplicate_and_preexisting_never_overwritten(self):
        res = self.export()
        before = hashlib.sha256(res.jpeg_path.read_bytes()).hexdigest()
        with self.assertRaises(DuplicateShot):
            self.export()
        self.assertEqual(hashlib.sha256(res.jpeg_path.read_bytes()).hexdigest(),
                         before)
        other = self.root / "out" / "captures" / "SIM_0002_CLEAR75.jpg"
        other.write_bytes(b"PREEXISTING")
        with self.assertRaises(DuplicateShot):
            self.export("SIM_0002_CLEAR75")
        self.assertEqual(other.read_bytes(), b"PREEXISTING")
        self.assert_no_partials()

    def test_corrupt_index_quarantine_recovery_not_reset(self):
        # S0-adapted: was refusal; now quarantine+rebuild, still no reset.
        res = self.export()
        before = hashlib.sha256(res.jpeg_path.read_bytes()).hexdigest()
        (self.root / "out" / "session_index.json").write_text("{corrupt")
        r2 = self.export("SIM_0002_CLEAR75")
        self.assertEqual(r2.recovery["action"], "quarantine_and_rebuild")
        # S7 fail-safe: pre-existing shot protected (moved to
        # protected/, bytes identical, delete refused).
        prot = self.root / "out/protected/SIM_0001_CLEAR75.jpg"
        self.assertEqual(hashlib.sha256(prot.read_bytes()).hexdigest(),
                         before)
        self.assertIn("SIM_0001_CLEAR75",
                      r2.recovery["fail_safe_protected"])
        self.assertFalse(
            self.exporter.delete_exported("SIM_0001_CLEAR75"))
        idx = json.loads((self.root / "out" / "session_index.json").read_text())
        self.assertEqual(sorted(s["shot_id"] for s in idx["shots"]),
                         ["SIM_0001_CLEAR75", "SIM_0002_CLEAR75"])
        self.assertGreaterEqual(self.exporter.next_seq_floor(), 3)
        self.assert_no_partials()

    def test_enospc_each_stage_rolls_back_retry_ok(self):
        for stage in ("encode_start", "encode_done", "meta_write",
                      "index_write", "commit", "index_commit"):
            with tempfile.TemporaryDirectory() as tmp:
                exporter = SafeExporter(Path(tmp) / "out")
                with self.assertRaises(OSError) as ctx:
                    exporter.export(pixels_u8=self.pixels,
                                    shot_id="SIM_0001_CLEAR75",
                                    record={"look_id": "clear_v5"},
                                    fault_hook=enospc_hook(stage),
                                    _test_only_fault_hook=True)
                self.assertEqual(ctx.exception.errno, errno.ENOSPC, stage)
                self.assertEqual(
                    list((Path(tmp) / "out" / "captures").iterdir()), [], stage)
                self.assertFalse(
                    (Path(tmp) / "out" / "session_index.json").exists(), stage)
                res = exporter.export(pixels_u8=self.pixels,
                                      shot_id="SIM_0001_CLEAR75",
                                      record={"look_id": "clear_v5"})
                self.assertTrue(res.jpeg_path.is_file(), stage)

    def test_metadata_nonserializable_writes_nothing(self):
        with self.assertRaises(TypeError):
            self.exporter.export(pixels_u8=self.pixels,
                                 shot_id="SIM_0001_CLEAR75",
                                 record={"bad": object()})
        self.assertEqual(list((self.root / "out" / "captures").iterdir()), [])

    def test_cancel_after_encode_writes_nothing(self):
        ev = threading.Event()

        def hook(stage):
            if stage == "encode_done":
                ev.set()

        with self.assertRaises(CaptureCancelled):
            self.export(cancel_event=ev, fault_hook=hook,
                        _test_only_fault_hook=True)
        self.assertEqual(list((self.root / "out" / "captures").iterdir()), [])
        self.assert_no_partials()

    def test_raw_output_and_unsafe_id_refused(self):
        for bad in ("SIM_0001.ARW", "../evil", "a/b", "", ".hidden"):
            with self.assertRaises((ValueError, DuplicateShot)):
                self.export(bad)


class TestOrientationOld(unittest.TestCase):
    def test_orientations_1_to_8_transposed_and_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            for orient in range(1, 9):
                img = Image.new("RGB", (60, 40), (200, 30, 30))
                for x in range(30):
                    for y in range(40):
                        img.putpixel((x, y), (30, 30, 200))
                exif = Image.Exif()
                exif[274] = orient
                path = Path(tmp) / f"o{orient}.jpg"
                img.save(path, exif=exif.tobytes(), quality=95)
                before = hashlib.sha256(path.read_bytes()).hexdigest()
                sample = load_oriented_rgb(path)
                if orient in (5, 6, 7, 8):
                    self.assertEqual((sample.width, sample.height), (40, 60), orient)
                else:
                    self.assertEqual((sample.width, sample.height), (60, 40), orient)
                out_exif = Image.Exif()
                out_exif.load(sample.exif_bytes_reset)
                self.assertEqual(out_exif[274], 1)
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),
                                 before)  # source untouched

    def test_sanitize_exif_stale_dimensions(self):
        exif = Image.Exif()
        exif[274] = 6
        exif[256] = 40
        exif[257] = 60
        out = sanitize_exif(exif.tobytes(), 1200, 800)
        got = Image.Exif()
        got.load(out)
        self.assertEqual((got[274], got[256], got[257]), (1, 1200, 800))
        self.assertIsNone(sanitize_exif(b"not exif", 10, 10))
        self.assertIsNone(sanitize_exif(None, 10, 10))

    def test_raw_sample_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "x.ARW"
            p.write_bytes(b"raw")
            with self.assertRaises(ValueError):
                load_oriented_rgb(p)
            self.assertEqual(p.read_bytes(), b"raw")


if __name__ == "__main__":
    unittest.main(verbosity=2)
