"""RC1 12-Stage Performance Benchmark & Bit-Exact Verification Harness (Windows-only).

Measures all 12 pipeline stages + end-to-end metrics on real approved 24MP Sony A7C
OOC JPEG (P17B_S07_ooc.jpg, 6000x4000) under strict Color Freeze compliance.

GOVERNANCE:
- COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO
- Windows RSS measurements are strictly Windows-only (NEVER extrapolated to BIONZ X RAM).
- Every optimization MUST preserve MAE == 0.0 and max_abs_diff == 0 vs Before baseline.

Usage:
    python 04_LCD_SIMULATOR/benchmark_rc1_12stages.py --phase before
    python 04_LCD_SIMULATOR/benchmark_rc1_12stages.py --phase after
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
import statistics
import sys
import tempfile
import time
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

SAMPLE_PATH = pkg.DEFAULT_SAMPLE_DIR / "P17B_S07_ooc.jpg"
CSV_OUT = SIM_DIR / "rc1_12stage_benchmark.csv"
JSON_OUT = SIM_DIR / "rc1_12stage_benchmark.json"

TONE_TEST_PARAMS = cp.LookParams(
    strength_pct=75,
    exposure_ev=0.5,
    contrast=10,
    highlights=-15,
    shadows=15,
    saturation=10,
)
STOCK_TONE_PARAMS = cp.LookParams(
    strength_pct=0,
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
    peak = getattr(mi, "peak_wset", mi.rss)
    return peak / (1024.0 * 1024.0)


def _stats(times_ms: list[float], rss_samples: list[float]) -> dict[str, Any]:
    s = sorted(times_ms)
    n = len(s)
    med = float(statistics.median(s))
    # Linear-interpolated p95 (exact for small N)
    if n == 1:
        p95 = s[0]
    else:
        idx = 0.95 * (n - 1)
        lo = int(idx)
        hi = min(n - 1, lo + 1)
        frac = idx - lo
        p95 = s[lo] + frac * (s[hi] - s[lo])
    return {
        "sample_count": n,
        "median_ms": round(med, 3),
        "p95_ms": round(float(p95), 3),
        "min_ms": round(float(s[0]), 3),
        "max_ms": round(float(s[-1]), 3),
        "peak_rss_mb": round(float(max(rss_samples) if rss_samples else _rss_mb()), 2),
    }


def _measure(fn, n: int, *, warmup: int = 1) -> tuple[dict[str, Any], Any]:
    last_res = None
    for _ in range(warmup):
        last_res = fn()
    times: list[float] = []
    rss_vals: list[float] = []
    for _ in range(n):
        t0 = time.perf_counter()
        last_res = fn()
        dt = (time.perf_counter() - t0) * 1000.0
        times.append(dt)
        rss_vals.append(_rss_mb())
    return _stats(times, rss_vals), last_res


def run_benchmark(phase: str, ref_dir: Path) -> dict[str, Any]:
    if not SAMPLE_PATH.is_file():
        raise FileNotFoundError(f"24MP approved sample not found: {SAMPLE_PATH}")

    ref_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, dict[str, Any]] = {}
    rss_start = _rss_mb()

    # ------------------------------------------------------------------
    # Stage 1: read_input (N=5)
    # ------------------------------------------------------------------
    def _s1():
        return ss.sha256_file_readonly(SAMPLE_PATH)

    results["1_read_input"], sample_sha = _measure(_s1, n=5, warmup=1)

    # ------------------------------------------------------------------
    # Stage 2: decode (N=5)
    # ------------------------------------------------------------------
    def _s2():
        with Image.open(SAMPLE_PATH) as raw:
            oriented = ImageOps.exif_transpose(raw).convert("RGB")
            arr = np.array(oriented, dtype=np.uint8, copy=True)
        return arr

    results["2_decode"], full_rgb = _measure(_s2, n=5, warmup=1)
    assert full_rgb.shape == (4000, 6000, 3), f"Expected 24MP (4000,6000,3), got {full_rgb.shape}"
    full_rgb.flags.writeable = False

    # ------------------------------------------------------------------
    # Stage 3: resize_preview (N=5)
    # ------------------------------------------------------------------
    full_pil = Image.fromarray(full_rgb, mode="RGB")
    _, _, pw, ph = idisp.resolve_aspect_rect(pkg.LV_W, pkg.LV_H, 6000, 4000)

    def _s3():
        prev_im = full_pil.resize((pw, ph), Image.Resampling.LANCZOS)
        arr = np.array(prev_im, dtype=np.uint8, copy=True)
        return arr

    results["3_resize_preview"], preview_rgb = _measure(_s3, n=5, warmup=1)
    del full_pil
    gc.collect()

    # Initialize pipeline & state machine in isolated temp session dir
    pipeline = cp.SimulatorColorPipeline(repo_root=REPO_ROOT)

    # ------------------------------------------------------------------
    # Stage 4: lut_interpolation (24MP full-res, clear_v5 @ 75%, N=3)
    # ------------------------------------------------------------------
    clear_default = cp.LookParams.default_for("clear_v5")

    def _s4():
        out, ok, err = pipeline.render_for_capture(full_rgb, look_id="clear_v5", params=clear_default)
        assert ok, err
        return out

    results["4_lut_interpolation"], lut_24mp_out = _measure(_s4, n=3, warmup=1)
    lut_sha256 = hashlib.sha256(lut_24mp_out.tobytes()).hexdigest()

    # Also compute fused LUT+tone 24MP reference for bit-exact verification
    fused_24mp_out, ok_fused, err_fused = pipeline.render_for_capture(
        full_rgb, look_id="clear_v5", params=TONE_TEST_PARAMS
    )
    assert ok_fused, err_fused
    fused_sha256 = hashlib.sha256(fused_24mp_out.tobytes()).hexdigest()

    # ------------------------------------------------------------------
    # Stage 5: tone_processing (24MP full-res, stock + all tone deltas, N=3)
    # ------------------------------------------------------------------
    def _s5():
        out, ok, err = pipeline.render_for_capture(full_rgb, look_id="stock", params=STOCK_TONE_PARAMS)
        assert ok, err
        return out

    results["5_tone_processing"], tone_24mp_out = _measure(_s5, n=3, warmup=1)
    tone_sha256 = hashlib.sha256(tone_24mp_out.tobytes()).hexdigest()

    # Save / verify exact 24MP pixel references
    ref_lut_path = ref_dir / "ref_before_lut_24mp.npy"
    ref_fused_path = ref_dir / "ref_before_fused_24mp.npy"
    ref_tone_path = ref_dir / "ref_before_tone_24mp.npy"
    pixel_check: dict[str, Any] = {
        "lut_24mp_sha256": lut_sha256,
        "fused_24mp_sha256": fused_sha256,
        "tone_24mp_sha256": tone_sha256,
        "mae": 0.0,
        "max_abs_diff": 0,
    }
    if phase == "before":
        np.save(ref_lut_path, lut_24mp_out)
        np.save(ref_fused_path, fused_24mp_out)
        np.save(ref_tone_path, tone_24mp_out)
    else:
        maes: list[float] = []
        max_diffs: list[int] = []
        for label, arr, rpath in (
            ("lut_24mp", lut_24mp_out, ref_lut_path),
            ("fused_24mp", fused_24mp_out, ref_fused_path),
            ("tone_24mp", tone_24mp_out, ref_tone_path),
        ):
            ref = np.load(rpath)
            diff = np.abs(arr.astype(np.int16) - ref.astype(np.int16))
            mae_v = float(np.mean(diff))
            max_v = int(np.max(diff))
            maes.append(mae_v)
            max_diffs.append(max_v)
            pixel_check[f"{label}_mae"] = mae_v
            pixel_check[f"{label}_max_diff"] = max_v
            del ref, diff
        pixel_check["mae"] = max(maes)
        pixel_check["max_abs_diff"] = max(max_diffs)

    del fused_24mp_out, tone_24mp_out
    gc.collect()

    # ------------------------------------------------------------------
    # Stage 6: histogram (live preview RGB, N=10)
    # ------------------------------------------------------------------
    def _s6():
        return cp.compute_histogram_stats(preview_rgb, bins=96, source_tag="clear_v5")

    results["6_histogram"], _ = _measure(_s6, n=10, warmup=2)

    # ------------------------------------------------------------------
    # Stage 7: osd_compositing (640x480 Screen 01b full HUD + histogram, N=10)
    # ------------------------------------------------------------------
    touch_flags = {"touch_menu": True, "touch_fn": True, "touch_playback": True, "touch_af": True}
    calib = cp.DisplayCalibration()

    def _s7():
        return lr.render_lcd_frame(
            screen_id="01b",
            post_look_rgb_u8=preview_rgb,
            clean_preview_rgb_u8=preview_rgb,
            look_id="clear_v5",
            look_badge="HOANG CLEAR 75%",
            params=clear_default,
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

    results["7_osd_compositing"], _ = _measure(_s7, n=10, warmup=2)

    # ------------------------------------------------------------------
    # Stage 8: jpeg_encode (24MP full-res with sRGB ICC, Q95 4:4:4, N=3)
    # ------------------------------------------------------------------
    icc = ss.get_srgb_icc_bytes()

    def _s8():
        buf = io.BytesIO()
        im = Image.fromarray(lut_24mp_out, mode="RGB")
        im.save(buf, format="JPEG", quality=95, subsampling=0, icc_profile=icc)
        return buf.getvalue()

    results["8_jpeg_encode"], encoded_jpg_bytes = _measure(_s8, n=3, warmup=1)
    del lut_24mp_out
    gc.collect()

    # ------------------------------------------------------------------
    # Stage 9: file_write (atomic write + fsync + os.replace, N=5)
    # ------------------------------------------------------------------
    with tempfile.TemporaryDirectory(prefix="rc1_bench_io_") as tmpd:
        io_target = Path(tmpd) / "bench_24mp.jpg"

        def _s9():
            ss._atomic_write_bytes(io_target, encoded_jpg_bytes)

        results["9_file_write"], _ = _measure(_s9, n=5, warmup=1)

    del encoded_jpg_bytes
    gc.collect()

    # ------------------------------------------------------------------
    # Stages 10, 11, 12 + End-to-End via SimulatorStateMachine
    # ------------------------------------------------------------------
    with tempfile.TemporaryDirectory(prefix="rc1_bench_sm_") as sm_tmp:
        sm = sm_mod.SimulatorStateMachine(
            sample_dir=pkg.DEFAULT_SAMPLE_DIR,
            session_output_dir=Path(sm_tmp) / "sess",
            repo_root=REPO_ROOT,
        )
        try:
            # Ensure exact sample P17B_S07_ooc.jpg is active
            assert sm.current_sample is not None and sm.current_sample.name == "P17B_S07_ooc.jpg"
            sm.select_look_now("clear_v5")
            sm.go_to_screen("01")
            sm.render_frame()

            # Stage 10: ui_event_loop_latency (key/touch dispatch + render_frame, N=10)
            toggle_keys = [
                idisp.LogicalKey.DISP,
                idisp.LogicalKey.OK,
                idisp.LogicalKey.DISP,
                idisp.LogicalKey.OK,
            ]
            k_idx = [0]

            def _s10():
                k = toggle_keys[k_idx[0] % len(toggle_keys)]
                k_idx[0] += 1
                sm.handle_key(k)
                return sm.render_frame()

            results["10_ui_event_loop_latency"], _ = _measure(_s10, n=10, warmup=2)

            # End-to-End: look_switch_ms (cycle clear_v5 -> fl_v5 -> stock + render_frame, N=9)
            looks = ["fl_v5", "stock", "clear_v5"]
            l_idx = [0]

            def _e2e_look():
                lid = looks[l_idx[0] % len(looks)]
                l_idx[0] += 1
                sm.select_look_now(lid)
                return sm.render_frame()

            results["e2e_look_switch"], _ = _measure(_e2e_look, n=9, warmup=3)
            sm.select_look_now("clear_v5")

            # End-to-End: full_capture_24mp_ms (full_press_capture on 24MP clear_v5 75%, N=3)
            def _e2e_cap():
                ok, rec, err = sm.full_press_capture(auto_open_playback=False)
                assert ok and rec is not None, err
                return rec

            results["e2e_full_capture_24mp"], cap_rec = _measure(_e2e_cap, n=3, warmup=0)

            # Stage 11a: playback_decode_cold (N=5, cache cleared before each read)
            def _s11_cold():
                if hasattr(sm.storage, "clear_playback_cache"):
                    sm.storage.clear_playback_cache()
                return sm.storage.load_playback_image_from_disk(cap_rec)

            results["11a_playback_decode_cold"], _ = _measure(_s11_cold, n=5, warmup=1)

            # Stage 11b: playback_decode_warm (N=5, repeated read on same unmodified shot)
            sm.storage.load_playback_image_from_disk(cap_rec)

            def _s11_warm():
                return sm.storage.load_playback_image_from_disk(cap_rec)

            results["11b_playback_decode_warm"], _ = _measure(_s11_warm, n=5, warmup=1)

            # Stage 12: cleanup (buffer release & gc, N=5)
            def _s12():
                # Populate small temp buffers and release cleanly
                sm._live_post_look_rgb = preview_rgb.copy()
                sm._playback_disk_rgb = preview_rgb.copy()
                sm.release_buffers(run_gc=True)

            results["12_cleanup"], _ = _measure(_s12, n=5, warmup=1)
        finally:
            sm.shutdown()

    del full_rgb, preview_rgb
    gc.collect()

    peak_rss_win = round(_peak_wset_mb(), 2)
    cur_rss_win = round(_rss_mb(), 2)
    return {
        "phase": phase,
        "sample_image": SAMPLE_PATH.name,
        "sample_sha256": sample_sha,
        "sample_resolution": "6000x4000 (24.0 MP)",
        "cpu_count": os.cpu_count(),
        "rss_start_mb_windows_only": round(rss_start, 2),
        "rss_end_mb_windows_only": cur_rss_win,
        "peak_rss_mb_windows_only": peak_rss_win,
        "ram_disclaimer": "Windows-only RSS; NEVER extrapolate to Sony BIONZ X hardware RAM.",
        "pixel_verification": pixel_check,
        "stages": results,
    }


def write_unified_report(before_data: dict[str, Any], after_data: dict[str, Any]) -> None:
    stage_order = [
        ("1_read_input", "Read 24MP JPEG + SHA-256"),
        ("2_decode", "PIL decode + EXIF orient + uint8 RGB"),
        ("3_resize_preview", "Resize 24MP -> 639x426 LANCZOS"),
        ("4_lut_interpolation", "24MP clear_v5 75% tetrahedral LUT"),
        ("5_tone_processing", "24MP stock + all tone deltas"),
        ("6_histogram", "Preview 96-bin RGB+Luma histogram"),
        ("7_osd_compositing", "640x480 Screen 01b full HUD + hist"),
        ("8_jpeg_encode", "24MP JPEG Q95 4:4:4 + sRGB ICC"),
        ("9_file_write", "Atomic tmp + fsync + os.replace"),
        ("10_ui_event_loop_latency", "Key dispatch + render_frame"),
        ("11a_playback_decode_cold", "Cold disk JPEG decode -> 639x426"),
        ("11b_playback_decode_warm", "Warm playback decode (bounded LRU)"),
        ("12_cleanup", "release_buffers + gc.collect"),
        ("e2e_look_switch", "End-to-end Look switch + LCD render"),
        ("e2e_full_capture_24mp", "End-to-end 24MP capture + verify + atomic save"),
    ]

    pv = after_data["pixel_verification"]
    rows: list[dict[str, Any]] = []
    for key, note in stage_order:
        b = before_data["stages"][key]
        a = after_data["stages"][key]
        spd = round(b["median_ms"] / a["median_ms"], 2) if a["median_ms"] > 0 else 0.0
        rows.append(
            {
                "stage": key,
                "sample_count": a["sample_count"],
                "before_median_ms": b["median_ms"],
                "before_p95_ms": b["p95_ms"],
                "after_median_ms": a["median_ms"],
                "after_p95_ms": a["p95_ms"],
                "speedup_x": spd,
                "before_peak_rss_mb": b["peak_rss_mb"],
                "after_peak_rss_mb": a["peak_rss_mb"],
                "pixel_mae": pv["mae"],
                "pixel_max_diff": pv["max_abs_diff"],
                "notes": note,
            }
        )

    # Add overall peak RSS summary row
    rows.append(
        {
            "stage": "peak_rss_mb_windows_only",
            "sample_count": 1,
            "before_median_ms": 0.0,
            "before_p95_ms": 0.0,
            "after_median_ms": 0.0,
            "after_p95_ms": 0.0,
            "speedup_x": 1.0,
            "before_peak_rss_mb": before_data["peak_rss_mb_windows_only"],
            "after_peak_rss_mb": after_data["peak_rss_mb_windows_only"],
            "pixel_mae": pv["mae"],
            "pixel_max_diff": pv["max_abs_diff"],
            "notes": "Windows-only process Peak Working Set (NOT BIONZ X RAM)",
        }
    )

    fieldnames = [
        "stage",
        "sample_count",
        "before_median_ms",
        "before_p95_ms",
        "after_median_ms",
        "after_p95_ms",
        "speedup_x",
        "before_peak_rss_mb",
        "after_peak_rss_mb",
        "pixel_mae",
        "pixel_max_diff",
        "notes",
    ]
    with CSV_OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

    unified = {
        "governance": {
            "color_design_freeze": pkg.COLOR_DESIGN_FREEZE,
            "firmware_engineering": pkg.FIRMWARE_ENGINEERING,
            "real_camera_deployment": pkg.REAL_CAMERA_DEPLOYMENT,
            "isp_sync_gate": pkg.ISP_SYNC_GATE,
            "ram_disclaimer": "Windows-only RSS; NEVER extrapolate to Sony BIONZ X hardware RAM.",
        },
        "sample_image": after_data["sample_image"],
        "sample_resolution": after_data["sample_resolution"],
        "sample_sha256": after_data["sample_sha256"],
        "pixel_verification": pv,
        "before": before_data,
        "after": after_data,
        "comparison_rows": rows,
    }
    JSON_OUT.write_text(json.dumps(unified, indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=("before", "after"), required=True)
    ap.add_argument(
        "--ref-dir",
        type=Path,
        default=Path(tempfile.gettempdir()) / "rc1_12stage_bench_refs",
    )
    args = ap.parse_args()

    data = run_benchmark(args.phase, args.ref_dir)
    phase_json = args.ref_dir / f"bench_{args.phase}.json"
    phase_json.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"=== RC1 12-STAGE BENCHMARK ({args.phase.upper()}) ===")
    print(f"Sample: {data['sample_image']} ({data['sample_resolution']}) | Peak RSS (Win): {data['peak_rss_mb_windows_only']} MB")
    for k, v in data["stages"].items():
        print(f"  {k:28s} | N={v['sample_count']:2d} | med={v['median_ms']:8.2f} ms | p95={v['p95_ms']:8.2f} ms | rss={v['peak_rss_mb']:6.1f} MB")

    if args.phase == "after":
        before_json = args.ref_dir / "bench_before.json"
        if not before_json.is_file():
            raise FileNotFoundError(f"Missing Before baseline JSON: {before_json}")
        before_data = json.loads(before_json.read_text(encoding="utf-8"))
        pv = data["pixel_verification"]
        print(f"Pixel Verification: MAE={pv['mae']}, max_abs_diff={pv['max_abs_diff']}")
        write_unified_report(before_data, data)
        print(f"Wrote: {CSV_OUT}")
        print(f"Wrote: {JSON_OUT}")
        if pv["mae"] != 0.0 or pv["max_abs_diff"] != 0:
            print("ERROR: PIXEL BIT-EXACTNESS VIOLATION!")
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
