"""RC1 Long-Run Stress/Soak Test, 640x480 LCD Screenshots & Live Walkthrough Video Harness.

GOVERNANCE INVARIANTS (HARD):
- COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO
- isp_sync_gate = 0 | BODY VERIFIED = 0/18 | YICHEN = HIBERNATED
- Windows RSS measurements are strictly Windows-only (Windows RSS != BIONZ X RAM).
- Approved source sample images are strictly READ-ONLY (SHA-256 verified before & after; 0 sidecars).
- All temporary soak artifacts live inside a TemporaryDirectory and are cleaned up on exit.

Usage:
    python 04_LCD_SIMULATOR/stress_soak_rc1.py
"""
from __future__ import annotations

import csv
import gc
import hashlib
import importlib
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import psutil
from PIL import Image, ImageDraw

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

LogicalKey = idisp.LogicalKey
SimulatorStateMachine = sm_mod.SimulatorStateMachine
SessionStorage = ss.SessionStorage

OUT_ROOT = REPO_ROOT / "HOANG_A7C_DEC29_PRODUCT_RC1"
EVIDENCE_DIR = OUT_ROOT / "evidence"
SCREENSHOTS_DIR = OUT_ROOT / "screenshots"
MEDIA_DIR = OUT_ROOT / "media"

RAM_CSV_PATH = EVIDENCE_DIR / "rc1_stress_soak_ram_log.csv"
REPORT_JSON_PATH = EVIDENCE_DIR / "rc1_stress_soak_report.json"
VIDEO_MP4_PATH = MEDIA_DIR / "rc1_live_lcd_walkthrough.mp4"

SAMPLE_DIR = pkg.DEFAULT_SAMPLE_DIR
SAMPLE_24MP = SAMPLE_DIR / "P17B_S07_ooc.jpg"


class RamLogger:
    """Periodic Windows RSS/VMS sampler across the entire stress/soak run."""

    def __init__(self) -> None:
        self._proc = psutil.Process(os.getpid())
        self._t0 = time.perf_counter()
        self.rows: list[dict[str, Any]] = []

    def sample(self, phase: str, step: int) -> dict[str, Any]:
        mi = self._proc.memory_info()
        rss_mb = round(mi.rss / (1024.0 * 1024.0), 3)
        vms_mb = round(mi.vms / (1024.0 * 1024.0), 3)
        elapsed_s = round(time.perf_counter() - self._t0, 3)
        row = {
            "phase": phase,
            "step": int(step),
            "rss_mb": rss_mb,
            "vms_mb": vms_mb,
            "elapsed_s": elapsed_s,
        }
        self.rows.append(row)
        return row

    def write_csv(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=["phase", "step", "rss_mb", "vms_mb", "elapsed_s"])
            writer.writeheader()
            writer.writerows(self.rows)

    def summary(self, post_gc_end_rss_mb: float) -> dict[str, Any]:
        rss_vals = [float(r["rss_mb"]) for r in self.rows]
        vms_vals = [float(r["vms_mb"]) for r in self.rows]
        return {
            "disclaimer": "Windows RSS != BIONZ X RAM (offline Windows PC process memory only)",
            "sample_count": len(rss_vals),
            "start_rss_mb": round(rss_vals[0], 3) if rss_vals else 0.0,
            "min_rss_mb": round(min(rss_vals), 3) if rss_vals else 0.0,
            "median_rss_mb": round(float(statistics.median(rss_vals)), 3) if rss_vals else 0.0,
            "max_rss_mb": round(max(rss_vals), 3) if rss_vals else 0.0,
            "end_rss_mb": round(rss_vals[-1], 3) if rss_vals else 0.0,
            "post_gc_end_rss_mb": round(float(post_gc_end_rss_mb), 3),
            "max_vms_mb": round(max(vms_vals), 3) if vms_vals else 0.0,
        }


def snapshot_sample_dir(sample_dir: Path) -> tuple[dict[str, str], list[str]]:
    """Compute read-only SHA-256 for every image and record exact directory entries."""
    entries = sorted(p.name for p in sample_dir.iterdir())
    hashes: dict[str, str] = {}
    for p in sorted(sample_dir.iterdir()):
        if p.is_file():
            hashes[p.name] = ss.sha256_file_readonly(p)
    return hashes, entries


def create_synthetic_cube_lut(dest: Path, size: int = 17, title: str = "RC1 SYNTH WARM 17") -> Path:
    """Create a valid 17^3 synthetic 3D .cube LUT with a subtle warm film shift."""
    lines: list[str] = [
        f'TITLE "{title}"',
        f"LUT_3D_SIZE {size}",
        "DOMAIN_MIN 0.0 0.0 0.0",
        "DOMAIN_MAX 1.0 1.0 1.0",
    ]
    denom = float(size - 1)
    for b_i in range(size):
        b = b_i / denom
        for g_i in range(size):
            g = g_i / denom
            for r_i in range(size):
                r = r_i / denom
                # Gentle monotonic warm shift strictly within [0, 1]
                r_out = min(1.0, max(0.0, r * 0.96 + 0.04 * (r ** 0.9)))
                g_out = min(1.0, max(0.0, g * 0.99 + 0.01 * (g ** 0.95)))
                b_out = min(1.0, max(0.0, b * 0.92 + 0.02 * (b ** 1.1)))
                lines.append(f"{r_out:.6f} {g_out:.6f} {b_out:.6f}")
    dest.write_text("\n".join(lines) + "\n", encoding="ascii")
    return dest


def verify_jpeg_with_srgb_icc(jpg_path: Path, expected_size: tuple[int, int] | None = None) -> tuple[bool, str]:
    """Decode JPEG from disk and verify dimensions + embedded sRGB ICC profile."""
    try:
        if not jpg_path.is_file() or jpg_path.stat().st_size <= 0:
            return False, "missing or 0-byte JPEG"
        with Image.open(jpg_path) as im:
            im.load()
            if expected_size is not None and im.size != expected_size:
                return False, f"size {im.size} != {expected_size}"
            icc = im.info.get("icc_profile")
            if not icc or len(icc) < 64:
                return False, "missing sRGB ICC profile"
        return True, ""
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def verify_png_screenshot(png_path: Path) -> tuple[bool, str]:
    """Verify 640x480 RGB PNG decodes cleanly and carries sRGB ICC profile."""
    try:
        with Image.open(png_path) as im:
            im.load()
            if im.size != (640, 480):
                return False, f"expected 640x480, got {im.size}"
            icc = im.info.get("icc_profile")
            if not icc or len(icc) < 64:
                return False, "missing sRGB ICC profile"
        return True, ""
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def render_frame_and_verify_ascii(sm: SimulatorStateMachine) -> tuple[Image.Image, list[str]]:
    """Render 640x480 LCD frame while intercepting ImageDraw.text to verify 100% 7-bit ASCII OSD."""
    non_ascii_found: list[str] = []
    orig_text = ImageDraw.ImageDraw.text

    def _checked_text(self_draw, xy, text, *args, **kwargs):
        s = str(text)
        if any(ord(ch) >= 128 for ch in s):
            non_ascii_found.append(s)
        return orig_text(self_draw, xy, text, *args, **kwargs)

    ImageDraw.ImageDraw.text = _checked_text  # type: ignore[assignment]
    try:
        img, _hist = sm.render_frame()
    finally:
        ImageDraw.ImageDraw.text = orig_text  # type: ignore[assignment]
    return img, non_ascii_found


# ==============================================================================
# WORKLOADS 1..8
# ==============================================================================
def run_workload_1_state_transitions(sm: SimulatorStateMachine, ram: RamLogger, count: int = 10_000) -> dict[str, Any]:
    """10,000 logic state transitions (screens, keys, params, calib, touch toggles, AF moves, reset)."""
    t0 = time.perf_counter()
    ram.sample("w1_state_transitions", 0)
    screens = ("01", "01b", "02", "03", "04", "05", "08")
    nav_keys = (
        LogicalKey.UP,
        LogicalKey.DOWN,
        LogicalKey.LEFT,
        LogicalKey.RIGHT,
        LogicalKey.WHEEL_PREV,
        LogicalKey.WHEEL_NEXT,
        LogicalKey.DISP,
        LogicalKey.FN,
        LogicalKey.C1,
        LogicalKey.MENU,
        LogicalKey.BACK,
        LogicalKey.OK,
        LogicalKey.PROTECT,
    )
    touch_keys = ("touch_menu", "touch_fn", "touch_playback", "touch_af")

    # Temporarily avoid re-running full preview LUT pixel math on every single logic step
    # only where state transitions don't require pixel recompute? No: call real SimulatorStateMachine methods!
    # Note: render_live_now() is cached when look/params unchanged, and fast on 640x426 preview when changed.
    for i in range(1, count + 1):
        mod = i % 10
        if mod == 0:
            sm.go_to_screen(screens[(i // 10) % len(screens)])
        elif mod in (1, 2, 3):
            sm.handle_key(nav_keys[i % len(nav_keys)])
        elif mod == 4:
            sm.param_index = (sm.param_index + 1) % 6
            sm.adjust_active_param(1 if (i % 20 == 4) else -1)
        elif mod == 5:
            sm.calib_index = (sm.calib_index + 1) % 4
            sm.adjust_calibration(1 if (i % 20 == 5) else -1)
            if i % 100 == 5:
                sm.toggle_calib_before_after()
        elif mod == 6:
            tk = touch_keys[(i // 10) % len(touch_keys)]
            sm.touch_enabled[tk] = not sm.touch_enabled[tk]
        elif mod == 7:
            sm.af_x = 0.15 + ((i * 37) % 70) / 100.0
            sm.af_y = 0.15 + ((i * 53) % 70) / 100.0
            sm.af_locked = bool(i % 2 == 0)
        elif mod == 8:
            sm.half_press()
        else:
            if i % 500 == 9:
                sm.safe_default_reset()
            else:
                sm.go_to_screen("01" if (i % 20 == 9) else "01b")

        if i % 2000 == 0:
            ram.sample("w1_state_transitions", i)

    # Verify post-state is valid and renders cleanly
    sm.safe_default_reset()
    sm.go_to_screen("01")
    img, non_ascii = render_frame_and_verify_ascii(sm)
    assert img.size == (640, 480)
    assert not non_ascii, f"Non-ASCII OSD found: {non_ascii}"
    ram.sample("w1_state_transitions_end", count)
    return {
        "target_count": count,
        "executed_count": count,
        "passed": True,
        "elapsed_s": round(time.perf_counter() - t0, 3),
    }


def run_workload_2_look_switches(
    sm: SimulatorStateMachine,
    ram: RamLogger,
    custom_lut_path: Path,
    count: int = 1_000,
) -> dict[str, Any]:
    """1,000 alternating Look switches (stock, clear_v5, fl_v5, plus validated synthetic custom .cube LUT)."""
    t0 = time.perf_counter()
    ram.sample("w2_look_switches", 0)
    ok, rec, msg = sm.import_custom_lut_file(custom_lut_path, display_name="RC1 SYNTH 17", activate=True)
    assert ok and rec is not None, f"Failed to import synthetic custom LUT: {msg}"
    custom_id = rec.look_id
    looks = ("stock", "clear_v5", "fl_v5", custom_id)

    for i in range(1, count + 1):
        lid = looks[i % len(looks)]
        sm.select_look_now(lid)
        assert sm.pipeline.active_look == lid, f"Expected active_look={lid}, got {sm.pipeline.active_look}"
        assert sm._live_post_look_rgb is not None and sm._live_post_look_rgb.ndim == 3
        if i % 250 == 0:
            ram.sample("w2_look_switches", i)

    ram.sample("w2_look_switches_end", count)
    return {
        "target_count": count,
        "executed_count": count,
        "custom_look_id": custom_id,
        "passed": True,
        "elapsed_s": round(time.perf_counter() - t0, 3),
    }


def run_workload_3_seeded_touch_and_keys(
    sm: SimulatorStateMachine,
    ram: RamLogger,
    count: int = 500,
    seed: int = 20261229,
) -> dict[str, Any]:
    """500 seeded random touch + physical key events via TouchGestureRecognizer & handle_key."""
    t0 = time.perf_counter()
    ram.sample("w3_seeded_touch_keys", 0)
    rng = random.Random(seed)
    safe_keys = [
        LogicalKey.UP,
        LogicalKey.DOWN,
        LogicalKey.LEFT,
        LogicalKey.RIGHT,
        LogicalKey.WHEEL_PREV,
        LogicalKey.WHEEL_NEXT,
        LogicalKey.OK,
        LogicalKey.FN,
        LogicalKey.DISP,
        LogicalKey.C1,
        LogicalKey.SHUTTER_HALF,
        LogicalKey.PLAY,
        LogicalKey.PROTECT,
        LogicalKey.MENU,
        LogicalKey.BACK,
    ]
    ts_ms = 10_000.0
    touch_events = 0
    key_events = 0

    # Render once so last_hit_regions and last_img_rect are populated
    sm.go_to_screen("01")
    sm.render_frame()

    for i in range(1, count + 1):
        choice = rng.random()
        if choice < 0.45:
            # Physical key event
            key = rng.choice(safe_keys)
            sm.handle_key(key)
            key_events += 1
        elif choice < 0.70:
            # Tap or double-tap
            x = rng.randint(-10, 650)
            y = rng.randint(-10, 490)
            sm.handle_touch_press(x, y, timestamp_ms=ts_ms)
            ts_ms += rng.uniform(20.0, 120.0)
            sm.handle_touch_release(x + rng.randint(-3, 3), y + rng.randint(-3, 3), timestamp_ms=ts_ms)
            ts_ms += rng.uniform(50.0, 400.0)
            touch_events += 1
        elif choice < 0.85:
            # Swipe or drag
            x0 = rng.randint(40, 600)
            y0 = rng.randint(40, 440)
            dx = rng.randint(-160, 160)
            dy = rng.randint(-120, 120)
            sm.handle_touch_press(x0, y0, timestamp_ms=ts_ms)
            ts_ms += 40.0
            sm.handle_touch_move(x0 + dx // 2, y0 + dy // 2, timestamp_ms=ts_ms)
            ts_ms += rng.uniform(40.0, 220.0)
            sm.handle_touch_release(x0 + dx, y0 + dy, timestamp_ms=ts_ms)
            ts_ms += 100.0
            touch_events += 1
        elif choice < 0.93:
            # Long press
            x = rng.randint(20, 620)
            y = rng.randint(35, 445)
            sm.handle_touch_press(x, y, timestamp_ms=ts_ms)
            ts_ms += 650.0
            sm.handle_touch_release(x, y, timestamp_ms=ts_ms)
            ts_ms += 100.0
            touch_events += 1
        else:
            # Pinch zoom
            x = rng.randint(80, 560)
            y = rng.randint(80, 400)
            scale = rng.choice([0.7, 1.5, 2.0])
            sm.handle_touch_zoom(x, y, scale, timestamp_ms=ts_ms)
            ts_ms += 100.0
            touch_events += 1

        if i % 25 == 0:
            sm.render_frame()
        if i % 100 == 0:
            ram.sample("w3_seeded_touch_keys", i)

    assert not sm.gesture_recognizer.is_active
    ram.sample("w3_seeded_touch_keys_end", count)
    return {
        "target_count": count,
        "executed_count": count,
        "seed": seed,
        "touch_events": touch_events,
        "key_events": key_events,
        "passed": True,
        "elapsed_s": round(time.perf_counter() - t0, 3),
    }


def run_workload_4_playback_cycles(sm: SimulatorStateMachine, ram: RamLogger, count: int = 100) -> dict[str, Any]:
    """100 Playback cycles (enter playback, toggle zoom 100%, pan, toggle AF overlay, next/prev shot, exit)."""
    t0 = time.perf_counter()
    ram.sample("w4_playback_cycles", 0)

    # Ensure at least 2 real shots exist on disk in the isolated session
    sm.go_to_screen("01")
    for lid in ("clear_v5", "fl_v5"):
        if len(sm.storage.shots) >= 2:
            break
        sm.select_look_now(lid)
        ok, rec, err = sm.full_press_capture(auto_open_playback=False)
        assert ok and rec is not None, f"Seed capture for playback failed: {err}"

    for i in range(1, count + 1):
        sm.enter_playback()
        assert sm.screen_id == "06"
        assert sm._playback_disk_rgb is not None
        # Toggle zoom 100% ON
        assert sm.toggle_playback_zoom() is True
        # Pan in two directions
        sm.pan_zoom(0.08, -0.05)
        sm.pan_zoom(-0.04, 0.06)
        # Toggle AF overlay OFF then ON
        sm.toggle_playback_af()
        sm.toggle_playback_af()
        # Exit zoom 100%
        assert sm.toggle_playback_zoom() is False
        # Next / Prev shot
        sm.handle_key(LogicalKey.RIGHT)
        sm.handle_key(LogicalKey.LEFT)
        if i % 20 == 0:
            img, _ = sm.render_frame()
            assert img.size == (640, 480)
            ram.sample("w4_playback_cycles", i)
        # Exit playback
        sm.handle_key(LogicalKey.PLAY)
        assert sm.screen_id in ("01", "01b")

    ram.sample("w4_playback_cycles_end", count)
    return {
        "target_count": count,
        "executed_count": count,
        "shots_in_session": len(sm.storage.shots),
        "passed": True,
        "elapsed_s": round(time.perf_counter() - t0, 3),
    }


def run_workload_5_mixed_capture_cancel(
    sm: SimulatorStateMachine,
    ram: RamLogger,
    count: int = 50,
) -> dict[str, Any]:
    """50 mixed Capture/Cancel cycles (interleaved normal capture and mid-render/mid-encode cancel).

    Verifies zero corrupt JPEGs committed, zero leftover .tmp files, and zero wrong-Look outputs.
    """
    t0 = time.perf_counter()
    ram.sample("w5_capture_cancel", 0)
    looks = ("stock", "clear_v5", "fl_v5")
    completed_count = 0
    cancelled_count = 0
    wrong_look_count = 0
    corrupt_jpeg_count = 0

    sm.go_to_screen("01")
    for i in range(1, count + 1):
        intended_look = looks[i % len(looks)]
        sm.select_look_now(intended_look)
        is_cancel_cycle = (i % 2 == 0)

        if not is_cancel_cycle:
            accepted, cap_id, msg = sm.start_capture_async(auto_open_playback=False)
            assert accepted, f"Normal capture {i} rejected: {msg}"
            # Switch live look WHILE background capture is running to verify snapshot isolation!
            other_look = looks[(i + 1) % len(looks)]
            sm.select_look_now(other_look)
            ev = sm.wait_for_capture(timeout=60.0)
            assert ev is not None and ev.kind == "completed" and ev.record is not None, f"Capture {i} failed: {ev}"
            rec = ev.record
            completed_count += 1
            if rec.look_id != intended_look:
                wrong_look_count += 1
            jpg_path = sm.storage.get_jpeg_path(rec)
            ok_jpg, err_jpg = verify_jpeg_with_srgb_icc(jpg_path)
            if not ok_jpg:
                corrupt_jpeg_count += 1
                raise AssertionError(f"Corrupt JPEG on cycle {i}: {err_jpg}")
        else:
            shots_before = len(sm.storage.shots)
            accepted, cap_id, msg = sm.start_capture_async(auto_open_playback=False)
            assert accepted, f"Cancel-target capture {i} rejected: {msg}"
            # Delay briefly (0ms, 5ms, 20ms, 50ms) to hit different stages (pre-render / mid-render / mid-encode)
            delay_s = (0.0, 0.005, 0.02, 0.05)[(i // 2) % 4]
            if delay_s > 0:
                time.sleep(delay_s)
            ok_cancel = sm.cancel_active_capture(timeout=20.0)
            assert ok_cancel, f"cancel_active_capture timed out on cycle {i}"
            # Note: if worker finished right before cancel_event was set (race on very fast stock look),
            # verify the committed shot is STILL valid and matches intended_look; otherwise verify 0 shots added.
            shots_after = len(sm.storage.shots)
            if shots_after > shots_before:
                rec = sm.storage.shots[-1]
                if rec.look_id != intended_look:
                    wrong_look_count += 1
                ok_jpg, err_jpg = verify_jpeg_with_srgb_icc(sm.storage.get_jpeg_path(rec))
                if not ok_jpg:
                    corrupt_jpeg_count += 1
                    raise AssertionError(f"Corrupt JPEG on raced cancel cycle {i}: {err_jpg}")
                completed_count += 1
            else:
                cancelled_count += 1

        # Verify zero leftover .tmp files
        leftover_tmp = list(sm.storage.output_dir.rglob("*.tmp"))
        assert not leftover_tmp, f"Leftover temp files on cycle {i}: {leftover_tmp}"

        # Keep disk footprint bounded: retain at most 3 recent shots during soak
        while len(sm.storage.shots) > 3:
            if sm.storage.shots[0].protected:
                sm.storage.toggle_protect(0)
            ok_del, del_msg = sm.storage.delete_shot(0)
            assert ok_del, f"Cleanup delete failed: {del_msg}"

        if i % 10 == 0:
            ram.sample("w5_capture_cancel", i)

    assert wrong_look_count == 0
    assert corrupt_jpeg_count == 0
    assert cancelled_count > 0, "Expected at least one cancelled capture in mixed cancel suite"
    ram.sample("w5_capture_cancel_end", count)
    return {
        "target_count": count,
        "executed_count": count,
        "completed_captures": completed_count,
        "cancelled_captures": cancelled_count,
        "wrong_look_outputs": wrong_look_count,
        "corrupt_jpegs": corrupt_jpeg_count,
        "passed": True,
        "elapsed_s": round(time.perf_counter() - t0, 3),
    }


def run_workload_6_fullres_24mp_captures(
    sm: SimulatorStateMachine,
    ram: RamLogger,
    count: int = 20,
) -> dict[str, Any]:
    """20 full-resolution 24MP captures on approved 6000x4000 sample P17B_S07_ooc.jpg.

    Verifies every JPEG decodes cleanly as 6000x4000 with sRGB ICC, deleting older temp captures
    to keep disk footprint bounded.
    """
    t0 = time.perf_counter()
    ram.sample("w6_24mp_captures", 0)
    assert SAMPLE_24MP.is_file(), f"24MP sample missing: {SAMPLE_24MP}"
    ok_load = sm.load_sample_path(SAMPLE_24MP)
    assert ok_load and sm.current_sample is not None
    assert sm.current_sample.full_rgb_u8.shape == (4000, 6000, 3)

    looks = ("clear_v5", "fl_v5", "stock")
    verified = 0
    jpeg_sizes_kb: list[float] = []

    for i in range(1, count + 1):
        lid = looks[i % len(looks)]
        sm.select_look_now(lid)
        ok, rec, err = sm.full_press_capture(auto_open_playback=False, timeout=90.0)
        assert ok and rec is not None, f"24MP capture {i} failed: {err}"
        jpg_path = sm.storage.get_jpeg_path(rec)
        ok_jpg, err_jpg = verify_jpeg_with_srgb_icc(jpg_path, expected_size=(6000, 4000))
        assert ok_jpg, f"24MP JPEG verification failed on shot {i}: {err_jpg}"
        jpeg_sizes_kb.append(round(jpg_path.stat().st_size / 1024.0, 1))
        verified += 1

        # Keep max 2 captures on disk at any time to bound disk footprint
        while len(sm.storage.shots) > 2:
            if sm.storage.shots[0].protected:
                sm.storage.toggle_protect(0)
            ok_del, del_msg = sm.storage.delete_shot(0)
            assert ok_del, f"Failed deleting older 24MP temp capture: {del_msg}"

        if i % 5 == 0:
            ram.sample("w6_24mp_captures", i)

    ram.sample("w6_24mp_captures_end", count)
    return {
        "target_count": count,
        "executed_count": verified,
        "sample_file": SAMPLE_24MP.name,
        "expected_resolution": "6000x4000",
        "srgb_icc_verified_count": verified,
        "median_jpeg_kb": round(float(statistics.median(jpeg_sizes_kb)), 1),
        "passed": True,
        "elapsed_s": round(time.perf_counter() - t0, 3),
    }


def run_workload_7_save_reopen_session(
    session_dir: Path,
    sm: SimulatorStateMachine,
    ram: RamLogger,
    count: int = 20,
) -> dict[str, Any]:
    """20 save/reopen session cycles: close SessionStorage, reopen from disk, verify index & metadata."""
    t0 = time.perf_counter()
    ram.sample("w7_session_reopen", 0)

    # Make sure we have 2 shots on disk
    assert len(sm.storage.shots) >= 1, "Need at least 1 shot before session reopen cycles"
    expected_ids = [s.shot_id for s in sm.storage.shots]
    expected_looks = [s.look_id for s in sm.storage.shots]

    for i in range(1, count + 1):
        # Toggle protect on shot 0 every cycle to mutate & atomically save session_index.json
        expected_protect = sm.storage.toggle_protect(0)
        # Drop storage handle and reopen fresh from disk
        sm.storage.clear_playback_cache()
        reopened = SessionStorage(session_dir)
        assert len(reopened.shots) == len(expected_ids), (
            f"Cycle {i}: shot count mismatch {len(reopened.shots)} != {len(expected_ids)}"
        )
        assert [s.shot_id for s in reopened.shots] == expected_ids
        assert [s.look_id for s in reopened.shots] == expected_looks
        assert reopened.shots[0].protected == expected_protect
        # Verify disk read works on reopened storage
        arr, fsize = reopened.load_playback_image_from_disk(reopened.shots[0])
        assert arr.ndim == 3 and fsize[0] > 0 and fsize[1] > 0
        sm.storage = reopened
        if i % 5 == 0:
            ram.sample("w7_session_reopen", i)

    ram.sample("w7_session_reopen_end", count)
    return {
        "target_count": count,
        "executed_count": count,
        "verified_shots_per_cycle": len(expected_ids),
        "passed": True,
        "elapsed_s": round(time.perf_counter() - t0, 3),
    }


def run_workload_8_invalid_input_fuzz(
    sm: SimulatorStateMachine,
    tmp_root: Path,
    ram: RamLogger,
) -> dict[str, Any]:
    """Invalid input fuzz/edge suite: missing file, corrupt JPEG, bad .cube, corrupt session_index, OOB coords."""
    t0 = time.perf_counter()
    ram.sample("w8_invalid_fuzz", 0)
    checks: dict[str, bool] = {}
    fuzz_dir = tmp_root / "fuzz_inputs"
    fuzz_dir.mkdir(parents=True, exist_ok=True)

    # 8.1 Missing image file
    missing_jpg = fuzz_dir / "does_not_exist.jpg"
    ok_missing = sm.load_sample_path(missing_jpg)
    assert ok_missing is False and sm.sample_broken is True
    checks["missing_image_rejected"] = True

    # 8.2 Corrupt JPEG
    corrupt_jpg = fuzz_dir / "corrupt.jpg"
    corrupt_jpg.write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF_CORRUPT_GARBAGE")
    ok_corrupt = sm.load_sample_path(corrupt_jpg)
    assert ok_corrupt is False and sm.sample_broken is True
    # Recover valid sample
    assert sm.load_sample_path(SAMPLE_24MP) is True and sm.sample_broken is False
    checks["corrupt_jpeg_rejected_and_recovered"] = True

    # 8.3 Bad .cube files (NaN, Inf, truncated, non-ASCII, binary NUL, missing file)
    sm.select_look_now("clear_v5")
    bad_cubes: dict[str, bytes] = {
        "nan.cube": b"LUT_3D_SIZE 17\n" + b"0.5 NaN 0.5\n" * (17 ** 3),
        "inf.cube": b"LUT_3D_SIZE 17\n" + b"0.5 Inf 0.5\n" * (17 ** 3),
        "truncated.cube": b"LUT_3D_SIZE 17\n0.0 0.0 0.0\n1.0 1.0 1.0\n",
        "non_ascii.cube": "LUT_3D_SIZE 17\n# Tiếng Việt\n0.0 0.0 0.0\n".encode("utf-8"),
        "nul_binary.cube": b"LUT_3D_SIZE 17\n\x00\x01\x02\x03",
        "lut_1d.cube": b"LUT_1D_SIZE 17\n0.0 0.0 0.0\n",
    }
    for fname, raw in bad_cubes.items():
        p = fuzz_dir / fname
        p.write_bytes(raw)
        ok_lut, rec_lut, _err = sm.import_custom_lut_file(p, activate=True)
        assert ok_lut is False and rec_lut is None, f"Bad cube {fname} was unexpectedly accepted!"
        assert sm.pipeline.active_look == "clear_v5", f"Active look mutated after rejecting {fname}!"
    ok_mlut, _ = sm.recover_missing_custom_lut(fuzz_dir / "missing.cube")
    assert ok_mlut is False and sm.pipeline.active_look == "stock"
    checks["bad_cube_suite_rejected_atomically"] = True

    # 8.4 Corrupt session_index.json recovery
    corrupt_sess_dir = tmp_root / "corrupt_session_test"
    corrupt_sess_dir.mkdir(parents=True, exist_ok=True)
    (corrupt_sess_dir / "session_index.json").write_text("{corrupt_json:::[[[", encoding="utf-8")
    recovered_storage = SessionStorage(corrupt_sess_dir)
    assert isinstance(recovered_storage.shots, list)
    assert len(recovered_storage.quarantined_files) >= 1, "Corrupt session_index.json should be quarantined"
    checks["corrupt_session_index_quarantined"] = True

    # 8.5 Out-of-bounds coordinates
    sm.go_to_screen("01")
    sm.render_frame()
    oob_coords = [(-9999, -9999), (-1, 240), (640, 480), (9999, 9999), (320, -50), (320, 999)]
    for x, y in oob_coords:
        sm.handle_touch_press(x, y, timestamp_ms=100.0)
        sm.handle_touch_move(x + 10, y + 10, timestamp_ms=150.0)
        sm.handle_touch_release(x + 10, y + 10, timestamp_ms=200.0)
        sm.handle_lcd_tap(x, y)
    assert 0.0 <= sm.af_x <= 1.0 and 0.0 <= sm.af_y <= 1.0
    checks["oob_coordinates_clamped_safely"] = True

    ram.sample("w8_invalid_fuzz_end", len(checks))
    return {
        "checks": checks,
        "total_checks": len(checks),
        "passed": all(checks.values()),
        "elapsed_s": round(time.perf_counter() - t0, 3),
    }


# ==============================================================================
# KEY-STATE 640x480 SCREENSHOTS (11 PNGs)
# ==============================================================================
def generate_key_state_screenshots(tmp_root: Path) -> dict[str, Any]:
    """Render all 11 required 640x480 PNG screenshots with sRGB ICC & 7-bit ASCII verification."""
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    sess_dir = tmp_root / "screenshots_session"
    sm = SimulatorStateMachine(sample_dir=SAMPLE_DIR, session_output_dir=sess_dir, repo_root=REPO_ROOT)
    icc_bytes = ss.get_srgb_icc_bytes()
    saved: list[dict[str, Any]] = []

    def _capture_png(filename: str) -> None:
        img, non_ascii = render_frame_and_verify_ascii(sm)
        assert not non_ascii, f"Non-ASCII OSD detected in {filename}: {non_ascii}"
        assert img.size == (640, 480), f"Expected 640x480 for {filename}, got {img.size}"
        out_path = SCREENSHOTS_DIR / filename
        img.save(out_path, format="PNG", icc_profile=icc_bytes)
        ok_png, err_png = verify_png_screenshot(out_path)
        assert ok_png, f"PNG verify failed for {filename}: {err_png}"
        saved.append({
            "filename": filename,
            "size": "640x480",
            "bytes": out_path.stat().st_size,
            "srgb_icc": True,
            "ascii_osd_verified": True,
        })

    try:
        sm.load_sample_path(SAMPLE_24MP)
        sm.select_look_now("clear_v5")

        # 01_disp1_live.png
        sm.go_to_screen("01")
        sm.af_x, sm.af_y, sm.af_locked = 0.50, 0.44, True
        sm.toast_msg = ""
        sm.error_banner = ""
        _capture_png("01_disp1_live.png")

        # 01b_disp2_hist_level.png
        sm.go_to_screen("01b")
        sm.roll_deg = 1.2
        sm.pitch_deg = -0.4
        _capture_png("01b_disp2_hist_level.png")
        sm.roll_deg = 0.0
        sm.pitch_deg = 0.0

        # 02_quick_look_selector.png
        sm.go_to_screen("02")
        _capture_png("02_quick_look_selector.png")

        # 03_params_custom_lut.png
        synth_cube = create_synthetic_cube_lut(tmp_root / "rc1_synth_warm17.cube", size=17, title="RC1 SYNTH WARM")
        ok_lut, rec_lut, msg_lut = sm.import_custom_lut_file(synth_cube, display_name="RC1 SYNTH 17", activate=True)
        assert ok_lut and rec_lut is not None, f"Custom LUT import failed: {msg_lut}"
        sm.go_to_screen("03")
        sm.param_index = 0
        _capture_png("03_params_custom_lut.png")

        # Switch back to CLEAR v5.1 for remaining screenshots
        sm.select_look_now("clear_v5")

        # 04_touch_control.png
        sm.go_to_screen("04")
        sm.touch_ripple_xy = (0.58, 0.42)
        _capture_png("04_touch_control.png")
        sm.touch_ripple_xy = None

        # 05_display_cal_after.png & 05b_display_cal_before.png
        sm.go_to_screen("05")
        sm.calibration = cp.DisplayCalibration(temp=2, tint=-1, contrast=1, brightness=1, mode="Standard")
        sm.calib_show_before = False
        _capture_png("05_display_cal_after.png")

        sm.calib_show_before = True
        _capture_png("05b_display_cal_before.png")
        sm.reset_calibration()

        # 06_playback_af_frame.png (real capture with valid AF Frame)
        sm.go_to_screen("01")
        sm.af_x, sm.af_y = 0.52, 0.42
        ok_cap, rec_af, err_cap = sm.full_press_capture(auto_open_playback=True)
        assert ok_cap and rec_af is not None, f"Capture for 06_playback_af_frame failed: {err_cap}"
        sm.playback_show_af = True
        sm.toast_msg = ""
        _capture_png("06_playback_af_frame.png")

        # 06b_playback_no_af_data.png (real export with af_x/y/w/h=None, af_source="MISSING")
        assert sm.current_sample is not None
        out_px, ok_r, err_r = sm.pipeline.render_for_capture(
            sm.current_sample.full_rgb_u8,
            look_id="fl_v5",
            params=sm.pipeline.get_params("fl_v5"),
        )
        assert ok_r, err_r
        h_stats = cp.compute_histogram_stats(out_px[::4, ::4, :], bins=96, source_tag="fl_v5")
        rec_no_af = sm.storage.export_capture(
            pixels_u8=out_px,
            sample=sm.current_sample,
            look_id="fl_v5",
            look_label=sm.pipeline.format_badge_label("fl_v5"),
            strength_pct=100,
            params=sm.pipeline.get_params("fl_v5").to_dict(),
            af_x=None,
            af_y=None,
            af_w=None,
            af_h=None,
            af_source="MISSING",
            af_coord_space="display",
            lut_provenance=sm.pipeline.get_lut_provenance("fl_v5"),
            hist_luma_median=h_stats.luma_median,
            protected=False,
        )
        del out_px
        sm.enter_playback(len(sm.storage.shots) - 1)
        sm.playback_show_af = True
        sm.toast_msg = ""
        assert rec_no_af.af_x is None
        _capture_png("06b_playback_no_af_data.png")

        # 07_protect_delete_guard.png (Protected shot -> Delete blocked)
        sm.enter_playback(0)
        if not sm.storage.shots[0].protected:
            sm.storage.toggle_protect(0)
        sm.go_to_screen("07")
        sm.handle_key(LogicalKey.TRASH)  # triggers PROTECTED: DELETE BLOCKED!
        _capture_png("07_protect_delete_guard.png")

        # 08_settings_governance.png
        sm.error_banner = ""
        sm.go_to_screen("08")
        sm.settings_row = 1
        _capture_png("08_settings_governance.png")
    finally:
        sm.shutdown()

    return {
        "count": len(saved),
        "all_verified_640x480_srgb_ascii": True,
        "files": saved,
    }


# ==============================================================================
# REAL-OPERATION DEMO VIDEO (640x480 H.264 yuv420p via ffmpeg)
# ==============================================================================
def generate_live_walkthrough_video(tmp_root: Path) -> dict[str, Any]:
    """Drive SimulatorStateMachine through real state transitions and pipe frames into ffmpeg."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return {"video_status": "SKIPPED_NO_FFMPEG_INSTALLED"}

    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    fps = 15
    sess_dir = tmp_root / "video_session"
    sm = SimulatorStateMachine(sample_dir=SAMPLE_DIR, session_output_dir=sess_dir, repo_root=REPO_ROOT)

    cmd = [
        ffmpeg_bin,
        "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", "640x480",
        "-r", str(fps),
        "-i", "-",
        "-an",
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(VIDEO_MP4_PATH),
    ]
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    total_frames = 0

    def _emit(seconds: float) -> None:
        nonlocal total_frames
        n = max(1, int(round(seconds * fps)))
        img, non_ascii = render_frame_and_verify_ascii(sm)
        assert not non_ascii, f"Non-ASCII OSD in video frame: {non_ascii}"
        raw_rgb = img.convert("RGB").tobytes()
        assert proc.stdin is not None
        for _ in range(n):
            proc.stdin.write(raw_rgb)
            total_frames += 1

    try:
        sm.load_sample_path(SAMPLE_24MP)
        sm.select_look_now("clear_v5")

        # 1. DISP1 Live
        sm.go_to_screen("01")
        _emit(1.5)

        # 2. DISP2 Histogram + Level
        sm.handle_key(LogicalKey.DISP)
        sm.roll_deg = 1.0
        _emit(1.5)
        sm.roll_deg = 0.0

        # 3. Quick Look Selector: CLEAR -> FL
        sm.handle_key(LogicalKey.FN)
        _emit(0.8)
        sm.handle_key(LogicalKey.RIGHT)  # FL
        _emit(1.0)
        sm.handle_key(LogicalKey.OK)  # back to live with FL
        _emit(1.0)

        # 4. Custom LUT + Params
        synth_cube = create_synthetic_cube_lut(tmp_root / "video_synth17.cube", size=17, title="RC1 SYNTH 17")
        ok_lut, _, _ = sm.import_custom_lut_file(synth_cube, display_name="RC1 SYNTH 17", activate=True)
        assert ok_lut
        sm.handle_key(LogicalKey.C1)  # Screen 03 Params
        _emit(1.0)
        sm.handle_key(LogicalKey.RIGHT)  # tweak strength
        _emit(0.7)
        sm.handle_key(LogicalKey.DOWN)   # move to EV/Contrast
        sm.handle_key(LogicalKey.RIGHT)
        _emit(0.8)
        sm.handle_key(LogicalKey.OK)     # back to live

        # 5. Touch Control & Touch AF
        sm.select_look_now("clear_v5")
        sm.go_to_screen("04")
        _emit(1.0)
        sm.handle_lcd_tap(380, 220)
        _emit(0.8)
        sm.handle_key(LogicalKey.OK)  # back to live
        sm.handle_lcd_tap(310, 210)
        _emit(0.8)

        # 6. Capture / Processing -> Playback
        accepted, _, _ = sm.start_capture_async(auto_open_playback=True)
        assert accepted
        _emit(1.2)  # renders live PROCESSING overlay while real 24MP capture runs
        ev = sm.wait_for_capture(timeout=60.0)
        assert ev is not None and ev.kind == "completed"
        _emit(1.2)  # auto-opened Screen 06 Playback with AF Frame

        # 7. Playback AF toggle + Zoom 100% + Pan
        sm.toggle_playback_af()
        _emit(0.6)
        sm.toggle_playback_af()
        _emit(0.6)
        sm.toggle_playback_zoom()
        _emit(0.8)
        sm.pan_zoom(0.08, -0.04)
        _emit(0.7)
        sm.toggle_playback_zoom()
        _emit(0.6)

        # 8. Display Calibration Before/After
        sm.go_to_screen("05")
        sm.calibration = cp.DisplayCalibration(temp=2, tint=0, contrast=1, brightness=1, mode="Standard")
        sm.calib_show_before = False
        _emit(1.0)
        sm.toggle_calib_before_after()  # BEFORE
        _emit(1.0)
        sm.toggle_calib_before_after()  # AFTER
        _emit(0.8)
        sm.reset_calibration()

        # 9. Protect Guard
        sm.enter_playback(0)
        sm.handle_key(LogicalKey.PROTECT)  # ON
        _emit(0.8)
        sm.handle_key(LogicalKey.TRASH)    # Screen 07
        _emit(0.8)
        sm.handle_key(LogicalKey.TRASH)    # Blocked!
        _emit(1.0)
        sm.handle_key(LogicalKey.BACK)     # Cancel back to Playback

        # 10. Settings -> Safe Reset
        sm.handle_key(LogicalKey.MENU)     # Screen 08
        sm.settings_row = 4
        _emit(1.0)
        sm.handle_key(LogicalKey.OK)       # Safe Reset
        _emit(0.8)
        sm.handle_key(LogicalKey.BACK)     # Back to Live STOCK
        _emit(1.2)

        assert proc.stdin is not None
        proc.stdin.close()
        stderr_out = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        rc = proc.wait(timeout=60)
        if rc != 0:
            raise RuntimeError(f"ffmpeg exited with code {rc}: {stderr_out[-400:]}")
    finally:
        if proc.poll() is None:
            proc.kill()
        sm.shutdown()

    duration_s = round(total_frames / float(fps), 2)
    return {
        "video_status": "GENERATED_OK",
        "path": str(VIDEO_MP4_PATH.relative_to(REPO_ROOT)).replace("\\", "/"),
        "ffmpeg_path": ffmpeg_bin,
        "resolution": "640x480",
        "fps": fps,
        "frames": total_frames,
        "duration_s": duration_s,
        "bytes": VIDEO_MP4_PATH.stat().st_size,
    }


def main() -> int:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)

    # Pre-check approved sample images (read-only SHA-256)
    hashes_before, entries_before = snapshot_sample_dir(SAMPLE_DIR)
    assert len(hashes_before) == 8, f"Expected 8 approved sample images, found {len(hashes_before)}"

    ram = RamLogger()
    ram.sample("init_start", 0)
    run_t0 = time.perf_counter()

    with tempfile.TemporaryDirectory(prefix="a7c_rc1_soak_") as tmp_str:
        tmp_root = Path(tmp_str)
        soak_session_dir = tmp_root / "soak_session"
        custom_lut_path = create_synthetic_cube_lut(tmp_root / "soak_synth17.cube", size=17)

        sm = SimulatorStateMachine(
            sample_dir=SAMPLE_DIR,
            session_output_dir=soak_session_dir,
            repo_root=REPO_ROOT,
        )
        try:
            w1 = run_workload_1_state_transitions(sm, ram, count=10_000)
            w2 = run_workload_2_look_switches(sm, ram, custom_lut_path, count=1_000)
            w3 = run_workload_3_seeded_touch_and_keys(sm, ram, count=500, seed=20261229)
            w4 = run_workload_4_playback_cycles(sm, ram, count=100)
            w5 = run_workload_5_mixed_capture_cancel(sm, ram, count=50)
            w6 = run_workload_6_fullres_24mp_captures(sm, ram, count=20)
            w7 = run_workload_7_save_reopen_session(soak_session_dir, sm, ram, count=20)
            w8 = run_workload_8_invalid_input_fuzz(sm, tmp_root, ram)
        finally:
            sm.shutdown()
            del sm

        gc.collect()
        post_gc_row = ram.sample("soak_post_gc_end", 1)

        # Generate 11 key-state 640x480 screenshots
        screenshots_report = generate_key_state_screenshots(tmp_root)
        ram.sample("screenshots_done", screenshots_report["count"])

        # Generate real-operation walkthrough video (if ffmpeg installed)
        video_report = generate_live_walkthrough_video(tmp_root)
        ram.sample("video_done", 1)

    # Temp dir is now deleted automatically; run final GC
    gc.collect()
    final_gc_row = ram.sample("final_post_gc", 1)

    # Post-check approved sample images (read-only SHA-256 & 0 sidecars)
    hashes_after, entries_after = snapshot_sample_dir(SAMPLE_DIR)
    unchanged_count = sum(1 for k, v in hashes_before.items() if hashes_after.get(k) == v)
    sidecars_created = len(set(entries_after) - set(entries_before))
    source_integrity_ok = (
        unchanged_count == len(hashes_before)
        and entries_after == entries_before
        and sidecars_created == 0
    )
    assert source_integrity_ok, (
        f"Source integrity FAILED: unchanged={unchanged_count}/{len(hashes_before)}, sidecars={sidecars_created}"
    )

    ram.write_csv(RAM_CSV_PATH)
    ram_summary = ram.summary(post_gc_end_rss_mb=final_gc_row["rss_mb"])
    ram_summary["soak_post_gc_rss_mb"] = post_gc_row["rss_mb"]

    workloads = {
        "1_state_transitions_10000": w1,
        "2_look_switches_1000": w2,
        "3_seeded_touch_keys_500": w3,
        "4_playback_cycles_100": w4,
        "5_mixed_capture_cancel_50": w5,
        "6_fullres_24mp_captures_20": w6,
        "7_save_reopen_session_20": w7,
        "8_invalid_input_fuzz": w8,
    }
    all_workloads_passed = all(bool(w["passed"]) for w in workloads.values())

    report: dict[str, Any] = {
        "schema_version": 1,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "governance": {
            "color_design_freeze": pkg.COLOR_DESIGN_FREEZE,
            "firmware_engineering": pkg.FIRMWARE_ENGINEERING,
            "real_camera_deployment": pkg.REAL_CAMERA_DEPLOYMENT,
            "isp_sync_gate": pkg.ISP_SYNC_GATE,
            "body_verified": "0/18",
            "yichen": "HIBERNATED",
        },
        "overall_status": "PASS" if (all_workloads_passed and source_integrity_ok) else "FAIL",
        "total_elapsed_s": round(time.perf_counter() - run_t0, 3),
        "workloads": workloads,
        "windows_memory_rss": ram_summary,
        "screenshots": screenshots_report,
        "video": video_report,
        "video_status": video_report["video_status"],
        "source_integrity": {
            "sample_dir": str(SAMPLE_DIR),
            "total_samples": len(hashes_before),
            "unchanged_sha256_count": unchanged_count,
            "sidecars_created": sidecars_created,
            "passed": source_integrity_ok,
        },
    }

    REPORT_JSON_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({
        "overall_status": report["overall_status"],
        "total_elapsed_s": report["total_elapsed_s"],
        "windows_memory_rss": ram_summary,
        "screenshots_count": screenshots_report["count"],
        "video_status": report["video_status"],
        "video_duration_s": video_report.get("duration_s"),
        "source_integrity": f"{unchanged_count}/{len(hashes_before)} unchanged, {sidecars_created} sidecars",
    }, indent=2))
    return 0 if report["overall_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
