"""RC2 Full 14-Stage, Matrix & Windows RAM/Worker Benchmark Harness.

GOVERNANCE & HARD LOCKS:
- COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO
- isp_sync_gate = 0 | BODY VERIFIED = 0/18 | YICHEN = HIBERNATED
- NEVER trades color quality, resolution, JPEG quality (Q95 4:4:4), or sRGB ICC for speed.
- NEVER copies MAE=0 across rows: computes pixel equivalence (mae, max_abs_diff)
  independently against a 1-worker reference for EVERY processing path & matrix cell.
- ALWAYS reports true End-to-End from disk input to verified JPEG on disk.
- Windows RSS / Peak Working Set are strictly Windows-only (NEVER extrapolated to BIONZ X RAM).

Outputs written to HOANG_A7C_DEC29_PRODUCT_RC2/evidence/:
- rc2_benchmark_14stages.csv
- rc2_benchmark_matrix.csv
- rc2_ram_worker_comparison.csv
- rc2_benchmark_raw.json
"""
from __future__ import annotations

import argparse
import csv
import gc
import hashlib
import importlib
import io
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import psutil
from PIL import Image, ImageOps

SIM_DIR = Path(__file__).resolve().parent
REPO_ROOT = SIM_DIR.parents[0]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

pkg = importlib.import_module("04_LCD_SIMULATOR")
cp = importlib.import_module("04_LCD_SIMULATOR.color_pipeline")
idisp = importlib.import_module("04_LCD_SIMULATOR.input_dispatch")
lr = importlib.import_module("04_LCD_SIMULATOR.lcd_renderer")
ss = importlib.import_module("04_LCD_SIMULATOR.session_storage")
sm_mod = importlib.import_module("04_LCD_SIMULATOR.simulator_state")

LANDSCAPE_SAMPLE = pkg.DEFAULT_SAMPLE_DIR / "P17B_S07_ooc.jpg"  # 6000x4000
PORTRAIT_SAMPLE = pkg.DEFAULT_SAMPLE_DIR / "P17B_S01_ooc.jpg"   # 4000x6000 (EXIF oriented)
EVIDENCE_DIR = REPO_ROOT / "HOANG_A7C_DEC29_PRODUCT_RC2" / "evidence"

TONE_ON_PARAMS_BASE = dict(
    exposure_ev=0.5,
    contrast=10,
    highlights=-15,
    shadows=15,
    saturation=10,
)


def _rss_mb() -> float:
    return psutil.Process(os.getpid()).memory_info().rss / (1024.0 * 1024.0)


def _peak_wset_mb() -> float:
    mi = psutil.Process(os.getpid()).memory_info()
    return getattr(mi, "peak_wset", mi.rss) / (1024.0 * 1024.0)


def _stats(times_ms: list[float], rss_samples: list[float]) -> dict[str, Any]:
    s = sorted(times_ms)
    n = len(s)
    med = float(statistics.median(s))
    if n == 1:
        p95 = s[0]
    else:
        idx = 0.95 * (n - 1)
        lo = int(idx)
        hi = min(n - 1, lo + 1)
        p95 = s[lo] + (idx - lo) * (s[hi] - s[lo])
    return {
        "sample_count": n,
        "median_ms": round(med, 3),
        "p95_ms": round(float(p95), 3),
        "min_ms": round(float(s[0]), 3),
        "max_ms": round(float(s[-1]), 3),
        "rss_mb_windows_only": round(float(max(rss_samples) if rss_samples else _rss_mb()), 2),
        "peak_wset_mb_windows_only": round(_peak_wset_mb(), 2),
    }


def _pixel_equiv(a: np.ndarray, b: np.ndarray) -> tuple[float, int]:
    """Compute exact MAE and max_abs_diff in compact row chunks (low validation RAM)."""
    if a.shape != b.shape or a.dtype != np.uint8 or b.dtype != np.uint8:
        raise ValueError(f"Shape/dtype mismatch: {a.shape}/{a.dtype} vs {b.shape}/{b.dtype}")
    total_abs = 0
    max_diff = 0
    h = int(a.shape[0])
    for y0 in range(0, h, 256):
        y1 = min(h, y0 + 256)
        d = np.abs(a[y0:y1].astype(np.int16) - b[y0:y1].astype(np.int16))
        total_abs += int(d.sum())
        m = int(d.max())
        if m > max_diff:
            max_diff = m
    return round(total_abs / float(a.size), 8), max_diff


def _write_synthetic_cube33(path: Path) -> Path:
    size = 33
    lines = [
        'TITLE "RC2_SYNTH_33"',
        f"LUT_3D_SIZE {size}",
        "DOMAIN_MIN 0.0 0.0 0.0",
        "DOMAIN_MAX 1.0 1.0 1.0",
    ]
    vals = np.linspace(0.0, 1.0, size)
    for b in vals:
        for g in vals:
            for r in vals:
                rr = min(1.0, max(0.0, float(r) * 0.96 + 0.03))
                gg = min(1.0, max(0.0, float(g) * 0.98 + 0.01))
                bb = min(1.0, max(0.0, float(b) * 0.94 + 0.02))
                lines.append(f"{rr:.6f} {gg:.6f} {bb:.6f}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _disk_to_jpeg_e2e(
    src_path: Path,
    out_path: Path,
    pipeline: Any,
    *,
    look_id: str,
    params: Any,
    icc_bytes: bytes,
    strip_rows: int,
) -> tuple[dict[str, float], np.ndarray]:
    """True End-to-End: disk read -> decode + EXIF -> LUT+tone -> JPEG Q95 4:4:4 + ICC -> atomic write + verify."""
    t0 = time.perf_counter()
    raw_bytes = src_path.read_bytes()
    t_read = time.perf_counter()

    with Image.open(io.BytesIO(raw_bytes)) as raw_im:
        oriented = ImageOps.exif_transpose(raw_im).convert("RGB")
        full_rgb = np.array(oriented, dtype=np.uint8, copy=True)
    del raw_bytes
    t_decode = time.perf_counter()

    out_rgb, ok, err = pipeline.render_for_capture(
        full_rgb, look_id=look_id, params=params, strip_rows=strip_rows
    )
    if not ok:
        raise RuntimeError(f"render_for_capture failed: {err}")
    h, w = int(out_rgb.shape[0]), int(out_rgb.shape[1])
    del full_rgb
    t_render = time.perf_counter()

    buf = io.BytesIO()
    Image.fromarray(out_rgb, mode="RGB").save(
        buf, format="JPEG", quality=95, subsampling=0, icc_profile=icc_bytes
    )
    jpg_bytes = buf.getvalue()
    del buf
    t_encode = time.perf_counter()

    ss._atomic_write_bytes(out_path, jpg_bytes)
    del jpg_bytes
    ver_ok, ver_err = ss._verify_jpeg_file(out_path, expected_size=(w, h))
    if not ver_ok:
        raise RuntimeError(f"JPEG verify failed: {ver_err}")
    t_write = time.perf_counter()

    timings = {
        "read_ms": round((t_read - t0) * 1000.0, 3),
        "decode_ms": round((t_decode - t_read) * 1000.0, 3),
        "render_ms": round((t_render - t_decode) * 1000.0, 3),
        "encode_ms": round((t_encode - t_render) * 1000.0, 3),
        "write_verify_ms": round((t_write - t_encode) * 1000.0, 3),
        "e2e_ms": round((t_write - t0) * 1000.0, 3),
    }
    return timings, out_rgb


# ---------------------------------------------------------------------------
# Subprocess workers for isolated Windows RAM & Worker-Count measurements
# ---------------------------------------------------------------------------
def _subproc_ram_components() -> dict[str, Any]:
    r0, p0 = _rss_mb(), _peak_wset_mb()
    pipe = cp.SimulatorColorPipeline(repo_root=REPO_ROOT)
    r_eng, p_eng = _rss_mb(), _peak_wset_mb()

    with Image.open(LANDSCAPE_SAMPLE) as im:
        full_rgb = np.array(ImageOps.exif_transpose(im).convert("RGB"), dtype=np.uint8, copy=True)
    r_full, p_full = _rss_mb(), _peak_wset_mb()

    _, _, pw, ph = idisp.resolve_aspect_rect(pkg.LV_W, pkg.LV_H, 6000, 4000)
    prev_rgb = np.array(Image.fromarray(full_rgb).resize((pw, ph), Image.Resampling.LANCZOS), dtype=np.uint8)
    r_prev, p_prev = _rss_mb(), _peak_wset_mb()

    with tempfile.TemporaryDirectory(prefix="rc2_ram_pb_") as td:
        st = ss.SessionStorage(Path(td) / "sess")
        for i in range(4):
            st._playback_preview_cache[(str(Path(td) / f"c{i}.jpg"), i, 100, (pw, ph))] = prev_rgb.copy()
        r_pb, p_pb = _rss_mb(), _peak_wset_mb()

    # Simulate RC1 benchmark validation-reference spike (3x 24MP outputs + ref + int16 diff held together)
    a1 = full_rgb.copy()
    a2 = full_rgb.copy()
    a3 = full_rgb.copy()
    ref = full_rgb.copy()
    diff = np.abs(a1.astype(np.int16) - ref.astype(np.int16))
    r_val, p_val = _rss_mb(), _peak_wset_mb()
    del diff, ref, a1, a2, a3, full_rgb, prev_rgb
    gc.collect()
    pipe.shutdown_pool()

    return {
        "ram_disclaimer": "Windows-only RSS/Peak Working Set; NEVER extrapolate to Sony BIONZ X hardware RAM.",
        "components": [
            {"component": "base_python_numpy_pil", "rss_mb": round(r0, 2), "delta_rss_mb": round(r0, 2), "peak_wset_mb": round(p0, 2), "scope": "process_base"},
            {"component": "engine_luts_duallooksession", "rss_mb": round(r_eng, 2), "delta_rss_mb": round(r_eng - r0, 2), "peak_wset_mb": round(p_eng, 2), "scope": "production"},
            {"component": "decoded_24mp_rgb_buffer", "rss_mb": round(r_full, 2), "delta_rss_mb": round(r_full - r_eng, 2), "peak_wset_mb": round(p_full, 2), "scope": "production_transient"},
            {"component": "preview_buffer_639x426", "rss_mb": round(r_prev, 2), "delta_rss_mb": round(r_prev - r_full, 2), "peak_wset_mb": round(p_prev, 2), "scope": "production"},
            {"component": "playback_cache_4entry_lru", "rss_mb": round(r_pb, 2), "delta_rss_mb": round(r_pb - r_prev, 2), "peak_wset_mb": round(p_pb, 2), "scope": "production"},
            {"component": "rc1_validation_ref_spike_benchmark_only", "rss_mb": round(r_val, 2), "delta_rss_mb": round(r_val - r_pb, 2), "peak_wset_mb": round(p_val, 2), "scope": "benchmark_only_not_production"},
        ],
    }


def _subproc_worker_profile(workers: int, strip_rows: int, tone_on: bool, ref_sha_path: str) -> dict[str, Any]:
    cp.DEFAULT_STRIP_WORKERS = workers
    cp.DEFAULT_STRIP_ROWS = strip_rows
    pipe = cp.SimulatorColorPipeline(repo_root=REPO_ROOT)
    params = (
        cp.LookParams(strength_pct=75, **TONE_ON_PARAMS_BASE)
        if tone_on
        else cp.LookParams.default_for("clear_v5")
    )
    icc = ss.get_srgb_icc_bytes()
    render_times: list[float] = []
    e2e_times: list[float] = []
    out_sha = ""
    with tempfile.TemporaryDirectory(prefix=f"rc2_w{workers}_r{strip_rows}_") as td:
        for i in range(3):
            out_p = Path(td) / f"cap_{i}.jpg"
            timings, out_rgb = _disk_to_jpeg_e2e(
                LANDSCAPE_SAMPLE,
                out_p,
                pipe,
                look_id="clear_v5",
                params=params,
                icc_bytes=icc,
                strip_rows=strip_rows,
            )
            render_times.append(timings["render_ms"])
            e2e_times.append(timings["e2e_ms"])
            if i == 0:
                out_sha = hashlib.sha256(out_rgb.tobytes()).hexdigest()
                if workers == 1 and ref_sha_path:
                    Path(ref_sha_path).write_bytes(out_rgb.tobytes())
            del out_rgb
            gc.collect()

    rss_end = round(_rss_mb(), 2)
    peak_wset = round(_peak_wset_mb(), 2)
    pipe.shutdown_pool()

    # Independent pixel equivalence vs 1-worker reference (if ref file exists)
    mae = 0.0
    max_diff = 0
    if workers > 1 and ref_sha_path and Path(ref_sha_path).is_file():
        ref_arr = np.frombuffer(Path(ref_sha_path).read_bytes(), dtype=np.uint8).reshape((4000, 6000, 3))
        # Re-render once cleanly to compare pixel-for-pixel
        pipe2 = cp.SimulatorColorPipeline(repo_root=REPO_ROOT)
        with Image.open(LANDSCAPE_SAMPLE) as im:
            src_arr = np.array(ImageOps.exif_transpose(im).convert("RGB"), dtype=np.uint8, copy=True)
        cand_arr, ok, err = pipe2.render_for_capture(src_arr, look_id="clear_v5", params=params, strip_rows=strip_rows)
        assert ok, err
        mae, max_diff = _pixel_equiv(cand_arr, ref_arr)
        del ref_arr, src_arr, cand_arr
        pipe2.shutdown_pool()
        gc.collect()

    return {
        "workers": workers,
        "strip_rows": strip_rows,
        "tone": "ON" if tone_on else "OFF",
        "sample_count": 3,
        "render_median_ms": round(float(statistics.median(render_times)), 3),
        "e2e_disk_to_jpeg_median_ms": round(float(statistics.median(e2e_times)), 3),
        "e2e_disk_to_jpeg_p95_ms": _stats(e2e_times, [])["p95_ms"],
        "rss_end_mb_windows_only": rss_end,
        "peak_wset_mb_windows_only": peak_wset,
        "output_sha256": out_sha,
        "pixel_mae_vs_1w": mae,
        "pixel_max_diff_vs_1w": max_diff,
        "ram_note": "Windows-only RSS/PeakWSet (!= BIONZ X RAM)",
    }


# ---------------------------------------------------------------------------
# 14-Stage Benchmark
# ---------------------------------------------------------------------------
def run_14_stages() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    icc = ss.get_srgb_icc_bytes()

    # 1. input_read (N=5, cold + warm)
    t_read_cold_0 = time.perf_counter()
    raw_bytes = LANDSCAPE_SAMPLE.read_bytes()
    t_read_cold = (time.perf_counter() - t_read_cold_0) * 1000.0
    read_times: list[float] = []
    read_rss: list[float] = []
    for _ in range(5):
        t0 = time.perf_counter()
        raw_bytes = LANDSCAPE_SAMPLE.read_bytes()
        read_times.append((time.perf_counter() - t0) * 1000.0)
        read_rss.append(_rss_mb())
    st = _stats(read_times, read_rss)
    rows.append({
        "stage_num": 1, "stage": "input_read", "cold_warm": "warm (cold_ms recorded)",
        "cold_ms": round(t_read_cold, 3), **st, "pixel_mae": "", "pixel_max_diff": "",
        "notes": "Read 24MP OOC JPEG bytes from disk (P17B_S07_ooc.jpg)",
    })

    # 2. decode (N=5)
    dec_times: list[float] = []
    dec_rss: list[float] = []
    full_rgb = None
    for _ in range(5):
        t0 = time.perf_counter()
        with Image.open(io.BytesIO(raw_bytes)) as im:
            full_rgb = np.array(ImageOps.exif_transpose(im).convert("RGB"), dtype=np.uint8, copy=True)
        dec_times.append((time.perf_counter() - t0) * 1000.0)
        dec_rss.append(_rss_mb())
    del raw_bytes
    assert full_rgb is not None and full_rgb.shape == (4000, 6000, 3)
    full_rgb.flags.writeable = False
    st = _stats(dec_times, dec_rss)
    rows.append({
        "stage_num": 2, "stage": "decode", "cold_warm": "warm",
        "cold_ms": round(dec_times[0], 3), **st, "pixel_mae": "", "pixel_max_diff": "",
        "notes": "PIL decode + EXIF transpose + uint8 RGB (6000x4000)",
    })

    # 3. preview (N=5)
    _, _, pw, ph = idisp.resolve_aspect_rect(pkg.LV_W, pkg.LV_H, 6000, 4000)
    full_pil = Image.fromarray(full_rgb, mode="RGB")
    prev_times: list[float] = []
    prev_rss: list[float] = []
    preview_rgb = None
    for _ in range(5):
        t0 = time.perf_counter()
        preview_rgb = np.array(full_pil.resize((pw, ph), Image.Resampling.LANCZOS), dtype=np.uint8, copy=True)
        prev_times.append((time.perf_counter() - t0) * 1000.0)
        prev_rss.append(_rss_mb())
    del full_pil
    assert preview_rgb is not None
    st = _stats(prev_times, prev_rss)
    rows.append({
        "stage_num": 3, "stage": "preview", "cold_warm": "warm",
        "cold_ms": round(prev_times[0], 3), **st, "pixel_mae": "", "pixel_max_diff": "",
        "notes": f"Resize 24MP -> {pw}x{ph} LANCZOS",
    })

    pipeline = cp.SimulatorColorPipeline(repo_root=REPO_ROOT)
    try:
        # 4. lut (N=3, 24MP clear_v5 75%, tone OFF, independent MAE vs 1-worker ref)
        clear_def = cp.LookParams.default_for("clear_v5")
        lut_ref = pipeline._compute_pure(full_rgb, "clear_v5", clear_def, use_pool=False)
        lut_times: list[float] = []
        lut_rss: list[float] = []
        lut_out = None
        for _ in range(3):
            t0 = time.perf_counter()
            lut_out, ok, err = pipeline.render_for_capture(full_rgb, look_id="clear_v5", params=clear_def)
            assert ok, err
            lut_times.append((time.perf_counter() - t0) * 1000.0)
            lut_rss.append(_rss_mb())
        assert lut_out is not None
        lut_mae, lut_max = _pixel_equiv(lut_out, lut_ref)
        del lut_ref
        gc.collect()
        st = _stats(lut_times, lut_rss)
        rows.append({
            "stage_num": 4, "stage": "lut", "cold_warm": "cold+warm (N=3)",
            "cold_ms": round(lut_times[0], 3), **st, "pixel_mae": lut_mae, "pixel_max_diff": lut_max,
            "notes": f"24MP clear_v5 75% tone OFF (workers={cp.DEFAULT_STRIP_WORKERS}, rows={cp.DEFAULT_STRIP_ROWS})",
        })

        # 5. tone (N=3, 24MP stock + all tone deltas, independent MAE vs 1-worker ref)
        stock_tone = cp.LookParams(strength_pct=0, **TONE_ON_PARAMS_BASE)
        tone_ref = pipeline._compute_pure(full_rgb, "stock", stock_tone, use_pool=False)
        tone_times: list[float] = []
        tone_rss: list[float] = []
        tone_out = None
        for _ in range(3):
            t0 = time.perf_counter()
            tone_out, ok, err = pipeline.render_for_capture(full_rgb, look_id="stock", params=stock_tone)
            assert ok, err
            tone_times.append((time.perf_counter() - t0) * 1000.0)
            tone_rss.append(_rss_mb())
        assert tone_out is not None
        tone_mae, tone_max = _pixel_equiv(tone_out, tone_ref)
        del tone_ref, tone_out
        gc.collect()
        st = _stats(tone_times, tone_rss)
        rows.append({
            "stage_num": 5, "stage": "tone", "cold_warm": "cold+warm (N=3)",
            "cold_ms": round(tone_times[0], 3), **st, "pixel_mae": tone_mae, "pixel_max_diff": tone_max,
            "notes": "24MP stock + EV/Contrast/Highlights/Shadows/Sat",
        })

        # 6. histogram (N=10)
        hist_times: list[float] = []
        hist_rss: list[float] = []
        for _ in range(10):
            t0 = time.perf_counter()
            cp.compute_histogram_stats(preview_rgb, bins=96, source_tag="clear_v5")
            hist_times.append((time.perf_counter() - t0) * 1000.0)
            hist_rss.append(_rss_mb())
        st = _stats(hist_times, hist_rss)
        rows.append({
            "stage_num": 6, "stage": "histogram", "cold_warm": "warm",
            "cold_ms": round(hist_times[0], 3), **st, "pixel_mae": "", "pixel_max_diff": "",
            "notes": "96-bin RGB + BT.709 Luma histogram on live preview",
        })

        # 7. osd (N=10)
        touch_flags = {"touch_menu": True, "touch_fn": True, "touch_playback": True, "touch_af": True}
        calib = cp.DisplayCalibration()
        osd_times: list[float] = []
        osd_rss: list[float] = []
        for _ in range(10):
            t0 = time.perf_counter()
            lr.render_lcd_frame(
                screen_id="01b",
                post_look_rgb_u8=preview_rgb,
                clean_preview_rgb_u8=preview_rgb,
                look_id="clear_v5",
                look_badge="HOANG CLEAR 75%",
                params=clear_def,
                param_index=0,
                selector_index=1,
                selector_thumbs={},
                calibration=calib,
                touch_enabled=touch_flags,
                af_x=0.5, af_y=0.44, af_w=0.08, af_h=0.12, af_locked=True,
                processing_active=False, roll_deg=1.5, pitch_deg=-0.5,
                shutter="1/250", aperture="F2.8", iso="ISO 100", ev="+/-0.0",
                shots_count=1, hud_opacity_pct=75, protect_default_guard=False,
                startup_look="clear_v5", settings_row=0,
                playback_record=None, playback_index=0, playback_zoom_100=False,
                playback_zoom_crop_box=(0, 0, 6000, 4000), playback_full_size=(6000, 4000),
                delete_hold_progress=0.0, error_banner="", toast_msg="",
                touch_ripple_xy=None, device_profile=pkg.TARGET_DEVICE_PROFILE,
                freeze_summary=pipeline.freeze_summary,
            )
            osd_times.append((time.perf_counter() - t0) * 1000.0)
            osd_rss.append(_rss_mb())
        st = _stats(osd_times, osd_rss)
        rows.append({
            "stage_num": 7, "stage": "osd", "cold_warm": "warm",
            "cold_ms": round(osd_times[0], 3), **st, "pixel_mae": "", "pixel_max_diff": "",
            "notes": "640x480 Screen 01b full HUD + histogram compositing",
        })

        # 8. jpeg_encode (N=3, 24MP Q95 4:4:4 + sRGB ICC)
        enc_times: list[float] = []
        enc_rss: list[float] = []
        jpg_bytes = b""
        for _ in range(3):
            t0 = time.perf_counter()
            buf = io.BytesIO()
            Image.fromarray(lut_out, mode="RGB").save(
                buf, format="JPEG", quality=95, subsampling=0, icc_profile=icc
            )
            jpg_bytes = buf.getvalue()
            del buf
            enc_times.append((time.perf_counter() - t0) * 1000.0)
            enc_rss.append(_rss_mb())
        del lut_out
        gc.collect()
        st = _stats(enc_times, enc_rss)
        rows.append({
            "stage_num": 8, "stage": "jpeg_encode", "cold_warm": "warm",
            "cold_ms": round(enc_times[0], 3), **st, "pixel_mae": "", "pixel_max_diff": "",
            "notes": "24MP JPEG Q95 4:4:4 + embedded sRGB ICC profile",
        })

        # 9. file_write (N=5, atomic tmp + fsync + os.replace)
        with tempfile.TemporaryDirectory(prefix="rc2_s9_") as td:
            target_p = Path(td) / "bench_24mp.jpg"
            fw_times: list[float] = []
            fw_rss: list[float] = []
            for _ in range(5):
                t0 = time.perf_counter()
                ss._atomic_write_bytes(target_p, jpg_bytes)
                fw_times.append((time.perf_counter() - t0) * 1000.0)
                fw_rss.append(_rss_mb())
        del jpg_bytes
        gc.collect()
        st = _stats(fw_times, fw_rss)
        rows.append({
            "stage_num": 9, "stage": "file_write", "cold_warm": "warm",
            "cold_ms": round(fw_times[0], 3), **st, "pixel_mae": "", "pixel_max_diff": "",
            "notes": "Atomic temp write + fsync + os.replace (~18MB 24MP JPEG)",
        })

        # 10. ui_idle, 11. ui_busy, 12. playback_cold, 13. playback_cache_hit
        with tempfile.TemporaryDirectory(prefix="rc2_sm_") as sm_tmp:
            sm = sm_mod.SimulatorStateMachine(
                sample_dir=pkg.DEFAULT_SAMPLE_DIR,
                session_output_dir=Path(sm_tmp) / "sess",
                repo_root=REPO_ROOT,
            )
            try:
                # Select P17B_S07_ooc.jpg
                sm.load_sample_path(LANDSCAPE_SAMPLE)
                sm.select_look_now("clear_v5")
                sm.go_to_screen("01")
                sm.render_frame()

                toggle_keys = [
                    idisp.LogicalKey.DISP,
                    idisp.LogicalKey.OK,
                    idisp.LogicalKey.DISP,
                    idisp.LogicalKey.OK,
                ]

                # 10. ui_idle (N=10)
                ui_idle_times: list[float] = []
                ui_idle_rss: list[float] = []
                for i in range(10):
                    t0 = time.perf_counter()
                    sm.handle_key(toggle_keys[i % len(toggle_keys)])
                    sm.render_frame()
                    ui_idle_times.append((time.perf_counter() - t0) * 1000.0)
                    ui_idle_rss.append(_rss_mb())
                st = _stats(ui_idle_times, ui_idle_rss)
                rows.append({
                    "stage_num": 10, "stage": "ui_idle", "cold_warm": "warm",
                    "cold_ms": round(ui_idle_times[0], 3), **st, "pixel_mae": "", "pixel_max_diff": "",
                    "notes": "Key dispatch + render_frame while capture pool is idle",
                })

                # 11. ui_busy (N=10 while 24MP capture worker is actively saturating strip pool!)
                busy_started = threading.Event()
                busy_stop = threading.Event()
                busy_params = cp.LookParams(strength_pct=75, **TONE_ON_PARAMS_BASE)

                def _bg_capture_loop() -> None:
                    busy_started.set()
                    while not busy_stop.is_set():
                        sm.pipeline.render_for_capture(
                            full_rgb, look_id="clear_v5", params=busy_params, cancel_event=busy_stop
                        )

                bg_thr = threading.Thread(target=_bg_capture_loop, daemon=True)
                bg_thr.start()
                busy_started.wait(timeout=2.0)
                time.sleep(0.08)  # let capture saturate strip pool
                ui_busy_times: list[float] = []
                ui_busy_rss: list[float] = []
                try:
                    for i in range(10):
                        t0 = time.perf_counter()
                        sm.handle_key(toggle_keys[i % len(toggle_keys)])
                        sm.render_frame()
                        ui_busy_times.append((time.perf_counter() - t0) * 1000.0)
                        ui_busy_rss.append(_rss_mb())
                finally:
                    busy_stop.set()
                    bg_thr.join(timeout=15.0)
                st = _stats(ui_busy_times, ui_busy_rss)
                rows.append({
                    "stage_num": 11, "stage": "ui_busy", "cold_warm": "warm (under 24MP capture load)",
                    "cold_ms": round(ui_busy_times[0], 3), **st, "pixel_mae": "", "pixel_max_diff": "",
                    "notes": "UI dispatch + render_frame while 24MP capture worker runs (isolated from capture pool)",
                })

                # Produce a real exported capture for playback cold vs cache hit
                ok_cap, cap_rec, err_cap = sm.full_press_capture(auto_open_playback=False)
                assert ok_cap and cap_rec is not None, err_cap

                # 12. playback_cold (N=5, cache cleared before every read)
                pb_cold_times: list[float] = []
                pb_cold_rss: list[float] = []
                for _ in range(5):
                    sm.storage.clear_playback_cache()
                    t0 = time.perf_counter()
                    sm.storage.load_playback_image_from_disk(cap_rec, use_cache=False)
                    pb_cold_times.append((time.perf_counter() - t0) * 1000.0)
                    pb_cold_rss.append(_rss_mb())
                st = _stats(pb_cold_times, pb_cold_rss)
                rows.append({
                    "stage_num": 12, "stage": "playback_cold", "cold_warm": "cold (disk decode)",
                    "cold_ms": round(pb_cold_times[0], 3), **st, "pixel_mae": "", "pixel_max_diff": "",
                    "notes": "True cold disk JPEG decode -> 639x426 preview (cache bypassed)",
                })

                # 13. playback_cache_hit (N=5, bounded 4-entry LRU cache hit)
                sm.storage.clear_playback_cache()
                sm.storage.load_playback_image_from_disk(cap_rec, use_cache=True)  # prime cache
                pb_hit_times: list[float] = []
                pb_hit_rss: list[float] = []
                for _ in range(5):
                    t0 = time.perf_counter()
                    sm.storage.load_playback_image_from_disk(cap_rec, use_cache=True)
                    pb_hit_times.append((time.perf_counter() - t0) * 1000.0)
                    pb_hit_rss.append(_rss_mb())
                st = _stats(pb_hit_times, pb_hit_rss)
                rows.append({
                    "stage_num": 13, "stage": "playback_cache_hit", "cold_warm": "warm (LRU cache hit)",
                    "cold_ms": round(pb_hit_times[0], 3), **st, "pixel_mae": "", "pixel_max_diff": "",
                    "notes": "Bounded 4-entry LRU preview cache hit (keyed by path/mtime/size/box)",
                })
            finally:
                sm.shutdown()

        # 14. end_to_end_disk_to_jpeg (N=3, TRUE full pipeline from disk -> verified JPEG on disk, CLEAR 75 + tone ON)
        e2e_params = cp.LookParams(strength_pct=75, **TONE_ON_PARAMS_BASE)
        e2e_ref = pipeline._compute_pure(full_rgb, "clear_v5", e2e_params, use_pool=False)
        e2e_times: list[float] = []
        e2e_rss: list[float] = []
        e2e_mae, e2e_max = -1.0, -1
        with tempfile.TemporaryDirectory(prefix="rc2_s14_") as td:
            for i in range(3):
                out_p = Path(td) / f"e2e_{i}.jpg"
                timings, out_rgb = _disk_to_jpeg_e2e(
                    LANDSCAPE_SAMPLE,
                    out_p,
                    pipeline,
                    look_id="clear_v5",
                    params=e2e_params,
                    icc_bytes=icc,
                    strip_rows=cp.DEFAULT_STRIP_ROWS,
                )
                e2e_times.append(timings["e2e_ms"])
                e2e_rss.append(_rss_mb())
                if i == 0:
                    e2e_mae, e2e_max = _pixel_equiv(out_rgb, e2e_ref)
                del out_rgb
                gc.collect()
        del e2e_ref, full_rgb, preview_rgb
        gc.collect()
        st = _stats(e2e_times, e2e_rss)
        rows.append({
            "stage_num": 14, "stage": "end_to_end_disk_to_jpeg", "cold_warm": "cold+warm (N=3)",
            "cold_ms": round(e2e_times[0], 3), **st, "pixel_mae": e2e_mae, "pixel_max_diff": e2e_max,
            "notes": "TRUE full E2E: disk read -> decode -> CLEAR 75% + tone ON -> JPEG Q95+ICC -> atomic write + verify",
        })
    finally:
        pipeline.shutdown_pool()

    return rows


# ---------------------------------------------------------------------------
# Full Matrix Benchmark (4 Looks x 2 Tone x 3 Orientations/Sizes, Cold vs Warm)
# ---------------------------------------------------------------------------
def run_matrix() -> list[dict[str, Any]]:
    icc = ss.get_srgb_icc_bytes()
    rows: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="rc2_matrix_") as td:
        td_path = Path(td)
        # Create odd-dimension 1999x1333 temp crop from approved landscape sample
        odd_path = td_path / "odd_1999x1333_crop.jpg"
        with Image.open(LANDSCAPE_SAMPLE) as im:
            oriented = ImageOps.exif_transpose(im).convert("RGB")
            cropped = oriented.crop((0, 0, 1999, 1333))
            cropped.save(odd_path, format="JPEG", quality=95, subsampling=0, icc_profile=icc)

        # Create synthetic 33^3 custom .cube LUT
        custom_cube_path = _write_synthetic_cube33(td_path / "rc2_synth_33.cube")

        pipeline = cp.SimulatorColorPipeline(repo_root=REPO_ROOT)
        try:
            custom_rec = pipeline.import_custom_lut(custom_cube_path, display_name="RC2_SYNTH33", activate=False)
            looks = [
                ("STOCK", "stock", 0),
                ("CLEAR 75", "clear_v5", 75),
                ("FL 100", "fl_v5", 100),
                ("Custom LUT 33^3", custom_rec.look_id, 100),
            ]
            sources = [
                ("Landscape_24MP_6000x4000", LANDSCAPE_SAMPLE, "6000x4000"),
                ("Portrait_24MP_4000x6000", PORTRAIT_SAMPLE, "4000x6000"),
                ("Odd_1999x1333", odd_path, "1999x1333"),
            ]

            for src_label, src_path, res_str in sources:
                # Decode clean reference source once per orientation for independent 1-worker reference
                with Image.open(src_path) as im:
                    clean_src = np.array(ImageOps.exif_transpose(im).convert("RGB"), dtype=np.uint8, copy=True)
                clean_src.flags.writeable = False

                for look_label, look_id, strength in looks:
                    for tone_on in (False, True):
                        params = (
                            cp.LookParams(strength_pct=strength, **TONE_ON_PARAMS_BASE)
                            if tone_on
                            else cp.LookParams(strength_pct=strength)
                        )
                        # Independent 1-worker reference for THIS exact (source, look, tone) cell
                        ref_1w = pipeline._compute_pure(
                            clean_src, look_id, params, strip_rows=cp.DEFAULT_STRIP_ROWS, use_pool=False
                        )

                        # Cold run (first execution for this cell)
                        safe_look = look_id.replace(":", "_")
                        out_cold = td_path / f"out_{src_label}_{safe_look}_{int(tone_on)}_cold.jpg"
                        cold_t, cold_rgb = _disk_to_jpeg_e2e(
                            src_path,
                            out_cold,
                            pipeline,
                            look_id=look_id,
                            params=params,
                            icc_bytes=icc,
                            strip_rows=cp.DEFAULT_STRIP_ROWS,
                        )
                        cold_mae, cold_max = _pixel_equiv(cold_rgb, ref_1w)
                        del cold_rgb
                        out_cold.unlink(missing_ok=True)

                        # Warm runs (N=2 for 24MP, N=3 for odd crop)
                        warm_n = 3 if src_label.startswith("Odd") else 2
                        warm_e2e: list[float] = []
                        warm_render: list[float] = []
                        warm_mae, warm_max = -1.0, -1
                        for wi in range(warm_n):
                            out_warm = td_path / f"out_{src_label}_{safe_look}_{int(tone_on)}_w{wi}.jpg"
                            wt, wrgb = _disk_to_jpeg_e2e(
                                src_path,
                                out_warm,
                                pipeline,
                                look_id=look_id,
                                params=params,
                                icc_bytes=icc,
                                strip_rows=cp.DEFAULT_STRIP_ROWS,
                            )
                            warm_e2e.append(wt["e2e_ms"])
                            warm_render.append(wt["render_ms"])
                            if wi == 0:
                                warm_mae, warm_max = _pixel_equiv(wrgb, ref_1w)
                            del wrgb
                            out_warm.unlink(missing_ok=True)

                        del ref_1w
                        gc.collect()

                        row = {
                            "orientation_size": src_label,
                            "resolution": res_str,
                            "look": look_label,
                            "tone": "ON" if tone_on else "OFF",
                            "cold_render_ms": cold_t["render_ms"],
                            "cold_e2e_disk_to_jpeg_ms": cold_t["e2e_ms"],
                            "warm_sample_count": warm_n,
                            "warm_render_median_ms": round(float(statistics.median(warm_render)), 3),
                            "warm_e2e_disk_to_jpeg_median_ms": round(float(statistics.median(warm_e2e)), 3),
                            "cold_mae_vs_1w": cold_mae,
                            "cold_max_abs_diff_vs_1w": cold_max,
                            "warm_mae_vs_1w": warm_mae,
                            "warm_max_abs_diff_vs_1w": warm_max,
                            "rss_mb_windows_only": round(_rss_mb(), 2),
                        }
                        rows.append(row)
                        print(
                            f"  [MATRIX] {src_label:24s} | {look_label:15s} | tone={'ON ' if tone_on else 'OFF'} "
                            f"| cold_e2e={cold_t['e2e_ms']:8.1f}ms | warm_e2e={row['warm_e2e_disk_to_jpeg_median_ms']:8.1f}ms "
                            f"| mae={warm_mae} max={warm_max}",
                            flush=True,
                        )
                del clean_src
                gc.collect()
        finally:
            pipeline.shutdown_pool()

    return rows


def run_ram_and_workers() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    comp_out = subprocess.check_output(
        [sys.executable, __file__, "--subproc", "components"], text=True
    )
    comp_data = json.loads(comp_out)

    worker_rows: list[dict[str, Any]] = []
    configs = [
        (1, 32, False),
        (2, 32, False),
        (4, 32, False),
        (4, 64, False),
        (1, 32, True),
        (2, 32, True),
        (4, 32, True),
        (4, 64, True),
    ]
    with tempfile.TemporaryDirectory(prefix="rc2_wref_") as td:
        for tone_on in (False, True):
            ref_file = str(Path(td) / f"ref_1w_tone{int(tone_on)}.bin")
            for w, r, t in [c for c in configs if c[2] == tone_on]:
                out = subprocess.check_output(
                    [
                        sys.executable,
                        __file__,
                        "--subproc",
                        "worker",
                        "--workers",
                        str(w),
                        "--strip-rows",
                        str(r),
                        "--tone-on",
                        "1" if t else "0",
                        "--ref-file",
                        ref_file,
                    ],
                    text=True,
                )
                row = json.loads(out)
                worker_rows.append(row)
                print(
                    f"  [WORKER] w={w} rows={r} tone={'ON ' if t else 'OFF'} "
                    f"| e2e={row['e2e_disk_to_jpeg_median_ms']:8.1f}ms "
                    f"| peak_wset={row['peak_wset_mb_windows_only']:6.2f}MB "
                    f"| mae={row['pixel_mae_vs_1w']} max={row['pixel_max_diff_vs_1w']}",
                    flush=True,
                )
    return comp_data, worker_rows


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--subproc", choices=("components", "worker"), default=None)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--strip-rows", type=int, default=32)
    ap.add_argument("--tone-on", type=int, default=0)
    ap.add_argument("--ref-file", type=str, default="")
    args = ap.parse_args()

    if args.subproc == "components":
        print(json.dumps(_subproc_ram_components()))
        return 0
    if args.subproc == "worker":
        print(json.dumps(_subproc_worker_profile(args.workers, args.strip_rows, bool(args.tone_on), args.ref_file)))
        return 0

    if not LANDSCAPE_SAMPLE.is_file() or not PORTRAIT_SAMPLE.is_file():
        raise FileNotFoundError(f"Approved samples missing in {pkg.DEFAULT_SAMPLE_DIR}")

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()

    print("=== [1/3] Windows RAM Components & 1/2/4 Worker Comparison ===", flush=True)
    ram_components, worker_rows = run_ram_and_workers()

    print("=== [2/3] Full 14-Stage Pipeline Benchmark ===", flush=True)
    stage_rows = run_14_stages()
    for r in stage_rows:
        print(
            f"  [STAGE {r['stage_num']:2d}] {r['stage']:24s} | N={r['sample_count']:2d} "
            f"| med={r['median_ms']:8.2f}ms | p95={r['p95_ms']:8.2f}ms | peak={r['peak_wset_mb_windows_only']:6.1f}MB",
            flush=True,
        )

    print("=== [3/3] Matrix Benchmark (4 Looks x 2 Tone x 3 Orientations, Independent MAE) ===", flush=True)
    matrix_rows = run_matrix()

    # Verify 100% pixel equivalence across ALL worker & matrix rows
    for wr in worker_rows:
        if wr["pixel_mae_vs_1w"] != 0.0 or wr["pixel_max_diff_vs_1w"] != 0:
            raise AssertionError(f"Worker pixel equivalence violation: {wr}")
    for mr in matrix_rows:
        if (
            mr["cold_mae_vs_1w"] != 0.0
            or mr["cold_max_abs_diff_vs_1w"] != 0
            or mr["warm_mae_vs_1w"] != 0.0
            or mr["warm_max_abs_diff_vs_1w"] != 0
        ):
            raise AssertionError(f"Matrix pixel equivalence violation: {mr}")

    csv_14 = EVIDENCE_DIR / "rc2_benchmark_14stages.csv"
    csv_mat = EVIDENCE_DIR / "rc2_benchmark_matrix.csv"
    csv_ram = EVIDENCE_DIR / "rc2_ram_worker_comparison.csv"
    json_raw = EVIDENCE_DIR / "rc2_benchmark_raw.json"

    _write_csv(csv_14, stage_rows)
    _write_csv(csv_mat, matrix_rows)
    _write_csv(csv_ram, worker_rows)

    raw_payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "duration_sec": round(time.perf_counter() - t_all, 2),
        "governance": {
            "color_design_freeze": pkg.COLOR_DESIGN_FREEZE,
            "firmware_engineering": pkg.FIRMWARE_ENGINEERING,
            "real_camera_deployment": pkg.REAL_CAMERA_DEPLOYMENT,
            "isp_sync_gate": pkg.ISP_SYNC_GATE,
            "body_verified": "0/18",
            "ram_disclaimer": "Windows-only RSS/Peak Working Set; NEVER extrapolate to Sony BIONZ X hardware RAM.",
        },
        "environment": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "cpu_count": os.cpu_count(),
            "default_strip_workers": cp.DEFAULT_STRIP_WORKERS,
            "default_strip_rows": cp.DEFAULT_STRIP_ROWS,
            "parallel_pixel_threshold": cp._PARALLEL_PIXEL_THRESHOLD,
            "landscape_sample": LANDSCAPE_SAMPLE.name,
            "portrait_sample": PORTRAIT_SAMPLE.name,
        },
        "ram_components_windows_only": ram_components,
        "worker_comparison": worker_rows,
        "stages_14": stage_rows,
        "matrix": matrix_rows,
    }
    json_raw.write_text(json.dumps(raw_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"=== RC2 BENCHMARK COMPLETE ({raw_payload['duration_sec']}s) ===", flush=True)
    print(f"Wrote: {csv_14}")
    print(f"Wrote: {csv_mat}")
    print(f"Wrote: {csv_ram}")
    print(f"Wrote: {json_raw}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
