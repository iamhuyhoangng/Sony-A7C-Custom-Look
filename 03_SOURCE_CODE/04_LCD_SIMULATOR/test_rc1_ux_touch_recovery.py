"""Comprehensive RC1 verification suite for Sections III.2, IV, V, and VII.

Covers:
- III.2: LUT import integrity (17/32/33/65), single immutable byte snapshot, pre-read size check,
  bounded chunked read catching growing files, mid-import TOCTOU file mutation immunity,
  corrupted/NaN/Inf/bad-domain/unsupported-size/missing-points/extra-points/Unicode/binary-NUL,
  duplicate LUT import idempotency, and atomic rollback preserving active LUT.
- IV: All 9 screens (01, 01b, 02, 03, 04, 05, 06, 07, 08) x all 9 edge conditions
  (no image, landscape, portrait, long filename >120 chars, Vietnamese filename, multiple images,
  during processing, missing metadata, read/write error) + full interactive flow + strict 7-bit ASCII.
- V: Unified LCD coordinate system (640x480 <-> 3:2 viewport <-> norm [0..1]), Windows simulation
  disclaimer metadata, and all 15 touch/gesture cases.
- VII: All 16 offline recovery & stability fault scenarios (atomic temp writes, orphan .tmp cleanup,
  pre-commit JPEG decode verification, corrupt session_index rebuild, corrupt per-shot quarantine
  preserving unknown files, missing custom LUT safe revert, unwritable dir, ENOSPC, zero source
  overwrite, zero wrong-image, zero wrong-Look, stale async drop, inverted async order, idempotency,
  mid-flight cancel, shutdown & session reopen).
"""
from __future__ import annotations

import hashlib
import importlib
import json
import sys
import threading
from pathlib import Path
from unittest import mock

import numpy as np
import pytest
from PIL import Image, ImageDraw

SIM_DIR = Path(__file__).resolve().parent
REPO_ROOT = SIM_DIR.parents[0]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

pkg = importlib.import_module("04_LCD_SIMULATOR")
cp = importlib.import_module("04_LCD_SIMULATOR.color_pipeline")
idisp = importlib.import_module("04_LCD_SIMULATOR.input_dispatch")
li = importlib.import_module("04_LCD_SIMULATOR.lut_importer")
lr = importlib.import_module("04_LCD_SIMULATOR.lcd_renderer")
ss = importlib.import_module("04_LCD_SIMULATOR.session_storage")
sm_mod = importlib.import_module("04_LCD_SIMULATOR.simulator_state")


def _write_synth_cube(path: Path, size: int, *, mode: str = "warm", title: str = "SynthLUT") -> Path:
    denom = float(size - 1)
    idx = np.arange(size, dtype=np.float32) / denom
    b, g, r = np.meshgrid(idx, idx, idx, indexing="ij")
    if mode == "identity":
        ro, go, bo = r, g, b
    elif mode == "warm":
        ro = np.clip(r * 1.08, 0.0, 1.0)
        go = g
        bo = np.clip(b * 0.86, 0.0, 1.0)
    else:
        ro = np.clip(r * 0.86, 0.0, 1.0)
        go = g
        bo = np.clip(b * 1.08, 0.0, 1.0)
    flat = np.stack([ro.ravel(), go.ravel(), bo.ravel()], axis=1)
    header = (
        f'TITLE "{title}"\n'
        f"LUT_3D_SIZE {size}\n"
        "DOMAIN_MIN 0.0 0.0 0.0\n"
        "DOMAIN_MAX 1.0 1.0 1.0\n"
    )
    body = "\n".join(f"{row[0]:.5f} {row[1]:.5f} {row[2]:.5f}" for row in flat)
    path.write_text(header + body + "\n", encoding="ascii")
    return path


def _make_image(path: Path, size_wh: tuple[int, int] = (600, 400), *, seed: int = 0) -> Path:
    w, h = size_wh
    y = np.linspace(0, 255, h, dtype=np.float32)[:, None]
    x = np.linspace(0, 255, w, dtype=np.float32)[None, :]
    r = np.clip(np.broadcast_to(x, (h, w)) + seed * 17, 0, 255)
    g = np.clip(np.broadcast_to(y, (h, w)) + seed * 11, 0, 255)
    b = np.clip(255.0 - 0.5 * (x + y) + seed * 7, 0, 255)
    rgb = np.stack([r, g, b], axis=2).astype(np.uint8)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb, mode="RGB").save(path, format="JPEG", quality=95, subsampling=0)
    return path


def _make_sample_dir(tmp_path: Path, *, size_wh: tuple[int, int] = (600, 400), count: int = 1) -> Path:
    sdir = tmp_path / "samples"
    sdir.mkdir(parents=True, exist_ok=True)
    for i in range(count):
        _make_image(sdir / f"SCENE_{i:02d}_{size_wh[0]}x{size_wh[1]}.jpg", size_wh=size_wh, seed=i)
    return sdir


# ===========================================================================
# SECTION III.2 — LUT Import Integrity (17/32/33/65, Single Snapshot, TOCTOU)
# ===========================================================================
def test_iii2_lut_sizes_17_32_33_65_and_duplicate_idempotency(tmp_path: Path):
    sdir = _make_sample_dir(tmp_path)
    sm = sm_mod.SimulatorStateMachine(sample_dir=sdir, session_output_dir=tmp_path / "sess")
    try:
        for sz in (17, 32, 33, 65):
            cpath = _write_synth_cube(tmp_path / f"lut_{sz}.cube", sz, mode="warm", title=f"Warm{sz}")
            ok, rec, _ = sm.import_custom_lut_file(cpath, activate=True)
            assert ok and rec is not None
            assert rec.size == sz and rec.point_count == sz ** 3
            assert rec.sha256 == hashlib.sha256(cpath.read_bytes()).hexdigest()
            assert rec.grid_bgr_f32.shape == (sz, sz, sz, 3)
            assert not rec.grid_bgr_f32.flags.writeable

        # Duplicate LUT import (same SHA-256) is idempotent & deduped cleanly
        c17 = tmp_path / "lut_17.cube"
        ok1, rec1, _ = sm.import_custom_lut_file(c17, activate=True)
        assert ok1 and rec1 is not None
        # Customize its strength and capture state before duplicate import
        sm.pipeline.set_params(rec1.look_id, cp.LookParams(strength_pct=60))
        gen_before = sm.pipeline.generation_id
        count_before = len(sm.pipeline.list_available_looks())
        hist_before = list(sm.pipeline._look_history)

        c17_copy = tmp_path / "lut_17_duplicate_copy.cube"
        c17_copy.write_bytes(c17.read_bytes())
        ok2, rec2, _ = sm.import_custom_lut_file(c17_copy, activate=True)
        assert ok2 and rec2 is not None
        assert rec2.look_id == rec1.look_id
        assert rec2.sha256 == rec1.sha256
        assert len(sm.pipeline.list_available_looks()) == count_before
        assert sm.pipeline.generation_id == gen_before
        assert sm.pipeline.get_params(rec1.look_id).strength_pct == 60
        assert sm.pipeline._look_history == hist_before
    finally:
        sm.shutdown()


def test_iii2_single_immutable_snapshot_toctou_and_size_guards(tmp_path: Path):
    c17 = _write_synth_cube(tmp_path / "toctou_17.cube", 17, mode="warm", title="OrigWarm")
    orig_bytes = c17.read_bytes()
    orig_sha = hashlib.sha256(orig_bytes).hexdigest()

    # 1. Simulate mid-import file mutation on disk RIGHT AFTER bounded snapshot read,
    # BEFORE app.core.validate_custom_cube executes.
    orig_read_snap = li._read_bounded_snapshot

    def _mutate_after_snapshot(path: Path, max_bytes: int = li.MAX_CUSTOM_CUBE_BYTES) -> bytes:
        snap = orig_read_snap(path, max_bytes)
        # Mutate the original file on disk to corrupted garbage mid-import!
        path.write_bytes(b"CORRUPTED_MID_IMPORT_TOCTOU_PAYLOAD\x00\xff")
        return snap

    with mock.patch.object(li, "_read_bounded_snapshot", side_effect=_mutate_after_snapshot):
        rec = li.load_and_validate_custom_cube(c17)
        # Must succeed cleanly from the single immutable snapshot without re-opening c17!
        assert rec.sha256 == orig_sha
        assert rec.size == 17
        assert rec.point_count == 17 ** 3

    # 2. Pre-read stat() size guard (> MAX_CUSTOM_CUBE_BYTES)
    c_small = _write_synth_cube(tmp_path / "oversize_stat.cube", 17, mode="identity")
    with mock.patch.object(li, "MAX_CUSTOM_CUBE_BYTES", 100):
        with pytest.raises(li.CustomLutValidationError, match="safety limit"):
            li.load_and_validate_custom_cube(c_small)

    # 3. Growing file during chunked read (stat says small, stream returns > limit)
    c_grow = tmp_path / "growing.cube"
    c_grow.write_bytes(b"LUT_3D_SIZE 17\n" + b"0.0 0.0 0.0\n" * 40)
    fake_stat = mock.MagicMock()
    fake_stat.st_size = 50
    with mock.patch.object(Path, "stat", return_value=fake_stat):
        with pytest.raises(li.CustomLutValidationError, match="during read"):
            li._read_bounded_snapshot(c_grow, max_bytes=128)

    # 4. Binary NUL byte past byte 8192 is still rejected
    nul_late = tmp_path / "late_nul.cube"
    nul_late.write_bytes(b"LUT_3D_SIZE 17\n" + b"0.0 0.0 0.0\n" * 900 + b"\x00")
    with pytest.raises(li.CustomLutValidationError, match="NUL"):
        li.load_and_validate_custom_cube(nul_late)

    # 5. Unsupported sizes (16, 64) rejected
    for bad_sz in (16, 64):
        bp = tmp_path / f"bad_{bad_sz}.cube"
        bp.write_text(f"LUT_3D_SIZE {bad_sz}\n" + "0.0 0.0 0.0\n" * (bad_sz ** 3), encoding="ascii")
        with pytest.raises(li.CustomLutValidationError, match="unsupported LUT_3D_SIZE"):
            li.load_and_validate_custom_cube(bp)


# ===========================================================================
# SECTION IV — All 9 Screens x All 9 Edge Conditions + Full Flow + 7-bit ASCII
# ===========================================================================
def test_iv_all_9_screens_x_9_edge_conditions_and_ascii(tmp_path: Path):
    def _assert_all_9_screens(sm: sm_mod.SimulatorStateMachine, label: str, *, allow_empty_07: bool = True):
        drawn: list[tuple[str, str]] = []
        orig_text = ImageDraw.ImageDraw.text

        def _spy_text(ctx: str):
            def _fn(self, xy, text, *args, **kwargs):
                drawn.append((ctx, str(text)))
                return orig_text(self, xy, text, *args, **kwargs)
            return _fn

        for sid in pkg.SCREEN_IDS:
            sm.go_to_screen(sid)
            if sid == "07" and not sm.storage.shots and allow_empty_07:
                sm.screen_id = "07"
            with mock.patch.object(ImageDraw.ImageDraw, "text", _spy_text(f"{label}:{sid}")):
                img, hist = sm.render_frame()
                assert img.size == (640, 480), f"{label}:{sid} bad canvas size {img.size}"
                assert hist.bins == 96
                rx0, ry0, rw, rh = sm.last_img_rect
                assert 0 <= rx0 < 640 and 0 <= ry0 < pkg.LV_H
                assert rw > 0 and rh > 0 and (rx0 + rw) <= 640 and (ry0 + rh) <= pkg.LV_H

        non_ascii = [(ctx, s) for ctx, s in drawn if any(ord(c) >= 128 for c in s)]
        assert not non_ascii, f"Non-ASCII in {label}: {non_ascii}"

    # (a) No image
    empty_dir = tmp_path / "empty_samples"
    empty_dir.mkdir()
    sm_a = sm_mod.SimulatorStateMachine(sample_dir=empty_dir, session_output_dir=tmp_path / "sess_a")
    try:
        _assert_all_9_screens(sm_a, "edge_a_no_image")
    finally:
        sm_a.shutdown()

    # (b) Landscape 3:2
    land_dir = _make_sample_dir(tmp_path / "land", size_wh=(900, 600))
    sm_b = sm_mod.SimulatorStateMachine(sample_dir=land_dir, session_output_dir=tmp_path / "sess_b")
    try:
        assert sm_b.full_press_capture(auto_open_playback=False)[0]
        _assert_all_9_screens(sm_b, "edge_b_landscape")
        sm_b.go_to_screen("01")
        sm_b.render_frame()
        assert sm_b.last_img_rect[2:] == (639, 426)
    finally:
        sm_b.shutdown()

    # (c) Portrait 2:3
    port_dir = _make_sample_dir(tmp_path / "port", size_wh=(600, 900))
    sm_c = sm_mod.SimulatorStateMachine(sample_dir=port_dir, session_output_dir=tmp_path / "sess_c")
    try:
        assert sm_c.full_press_capture(auto_open_playback=False)[0]
        _assert_all_9_screens(sm_c, "edge_c_portrait")
        sm_c.go_to_screen("01")
        sm_c.render_frame()
        assert sm_c.last_img_rect == (178, 0, 284, 426)
    finally:
        sm_c.shutdown()

    # (d) Long filename (>120 chars)
    long_dir = tmp_path / "long_samples"
    long_name = "A" * 135 + "_very_long_filename_for_lcd_truncation_test.jpg"
    assert len(long_name) > 120
    _make_image(long_dir / long_name, size_wh=(600, 400))
    sm_d = sm_mod.SimulatorStateMachine(sample_dir=long_dir, session_output_dir=tmp_path / "sess_d")
    try:
        sm_d.step_scene(0)
        assert sm_d.full_press_capture(auto_open_playback=False)[0]
        _assert_all_9_screens(sm_d, "edge_d_long_filename")
    finally:
        sm_d.shutdown()

    # (e) Vietnamese filename (ASCII-sanitized cleanly)
    vn_dir = tmp_path / "vn_samples"
    vn_name = "Ảnh_Đẹp_Tiếng_Việt_Thử_Nghiệm_Hoàng_Phố_Cổ.jpg"
    _make_image(vn_dir / vn_name, size_wh=(600, 400))
    sm_e = sm_mod.SimulatorStateMachine(sample_dir=vn_dir, session_output_dir=tmp_path / "sess_e")
    try:
        sm_e.step_scene(0)
        assert "Anh_Dep_Tieng_Viet" in lr.to_ascii_osd(vn_name)
        assert sm_e.full_press_capture(auto_open_playback=False)[0]
        _assert_all_9_screens(sm_e, "edge_e_vietnamese_filename")
    finally:
        sm_e.shutdown()

    # (f) Multiple images
    multi_dir = _make_sample_dir(tmp_path / "multi", size_wh=(600, 400), count=3)
    sm_f = sm_mod.SimulatorStateMachine(sample_dir=multi_dir, session_output_dir=tmp_path / "sess_f")
    try:
        for _ in range(3):
            assert sm_f.full_press_capture(auto_open_playback=False)[0]
            sm_f.step_scene(1)
        assert len(sm_f.storage.shots) == 3
        _assert_all_9_screens(sm_f, "edge_f_multiple_images")
    finally:
        sm_f.shutdown()

    # (g) During processing
    sm_g = sm_mod.SimulatorStateMachine(sample_dir=land_dir, session_output_dir=tmp_path / "sess_g")
    try:
        assert sm_g.full_press_capture(auto_open_playback=False)[0]
        sm_g.processing_active = True
        _assert_all_9_screens(sm_g, "edge_g_processing")
        sm_g.processing_active = False
    finally:
        sm_g.shutdown()

    # (h) Missing metadata (playback record stripped of optional keys + null AF)
    sm_h = sm_mod.SimulatorStateMachine(sample_dir=land_dir, session_output_dir=tmp_path / "sess_h")
    try:
        ok, rec, _ = sm_h.full_press_capture(auto_open_playback=False)
        assert ok and rec is not None
        rec.af_x = rec.af_y = rec.af_w = rec.af_h = None
        rec.af_source = "MISSING"
        _assert_all_9_screens(sm_h, "edge_h_missing_metadata")
        # Also verify direct render_lcd_frame with minimal dict missing shutter/iso/shot_id
        img_min, _, _, _ = lr.render_lcd_frame(
            screen_id="06",
            post_look_rgb_u8=sm_h.get_live_post_look_rgb(),
            clean_preview_rgb_u8=sm_h.get_live_post_look_rgb(),
            look_id="stock",
            look_badge="STOCK",
            params=cp.LookParams(),
            param_index=0,
            selector_index=0,
            selector_thumbs={},
            calibration=cp.DisplayCalibration(),
            touch_enabled=sm_h.touch_enabled,
            af_x=0.5, af_y=0.5, af_w=0.08, af_h=0.12, af_locked=False,
            processing_active=False, roll_deg=0.0, pitch_deg=0.0,
            shutter="1/125", aperture="F2.8", iso="ISO 100", ev="+/-0.0",
            shots_count=1, hud_opacity_pct=75, protect_default_guard=False,
            startup_look="clear_v5", settings_row=0,
            playback_record={"protected": False},
            playback_index=0, playback_zoom_100=False,
            playback_zoom_crop_box=(0, 0, 600, 400), playback_full_size=(600, 400),
            delete_hold_progress=0.0, error_banner="", toast_msg="",
            touch_ripple_xy=None, device_profile=pkg.TARGET_DEVICE_PROFILE,
            freeze_summary="OK",
        )
        assert img_min.size == (640, 480)
    finally:
        sm_h.shutdown()

    # (i) Read/write error
    sm_i = sm_mod.SimulatorStateMachine(sample_dir=land_dir, session_output_dir=tmp_path / "sess_i")
    try:
        bad_img = tmp_path / "broken_read.jpg"
        bad_img.write_bytes(b"NOT_A_VALID_JPEG")
        assert not sm_i.load_sample_path(bad_img)
        assert sm_i.sample_broken
        _assert_all_9_screens(sm_i, "edge_i_rw_error")
    finally:
        sm_i.shutdown()


def test_iv_full_user_flow_startup_to_recovery(tmp_path: Path):
    sdir = _make_sample_dir(tmp_path, size_wh=(900, 600), count=2)
    sess_dir = tmp_path / "sess_flow"
    sm = sm_mod.SimulatorStateMachine(sample_dir=sdir, session_output_dir=sess_dir)
    try:
        # Startup -> Live View DISP 1 -> DISP 2 -> Fn Quick Look -> STOCK/CLEAR/FL/Custom
        assert sm.screen_id == "01"
        sm.handle_key(idisp.LogicalKey.DISP)
        assert sm.screen_id == "01b"
        sm.handle_key(idisp.LogicalKey.FN)
        assert sm.screen_id == "02"
        sm.handle_key(idisp.LogicalKey.WHEEL_NEXT)
        sm.handle_key(idisp.LogicalKey.OK)
        assert sm.screen_id == "01b"

        c17 = _write_synth_cube(tmp_path / "flow_17.cube", 17, mode="warm")
        assert sm.import_custom_lut_file(c17, activate=True)[0]
        # C1 -> Runtime Amount -> Reset -> Rollback
        sm.handle_key(idisp.LogicalKey.C1)
        assert sm.screen_id == "03"
        sm.handle_key(idisp.LogicalKey.LEFT)
        assert sm.pipeline.get_params().strength_pct == 95
        sm.handle_key(idisp.LogicalKey.C1)
        assert sm.pipeline.get_params().strength_pct == 100
        sm.rollback_look()
        assert sm.pipeline.active_look in pkg.LOOK_ORDER

        # Half shutter -> Full shutter -> Playback -> Zoom & Pan -> AF Frame -> Protect -> Trash
        sm.handle_key(idisp.LogicalKey.SHUTTER_HALF)
        assert sm.af_locked
        ok, shot, err = sm.full_press_capture(auto_open_playback=True)
        assert ok and shot is not None, err
        assert sm.screen_id == "06"
        assert sm.toggle_playback_zoom() is True
        sm.handle_key(idisp.LogicalKey.RIGHT)
        assert sm.toggle_playback_af() is False
        assert sm.toggle_playback_af() is True
        sm.handle_key(idisp.LogicalKey.PROTECT)
        assert sm.storage.shots[0].protected is True
        sm.handle_key(idisp.LogicalKey.TRASH)
        assert sm.screen_id == "07"
        # Protected delete blocked
        sm.handle_key(idisp.LogicalKey.TRASH)
        assert len(sm.storage.shots) == 1
        # Unlock & delete in simulated session
        sm.handle_key(idisp.LogicalKey.PROTECT)
        sm.handle_key(idisp.LogicalKey.TRASH)
        assert len(sm.storage.shots) == 0

        # Capture another shot and verify exit + session recovery
        sm.handle_key(idisp.LogicalKey.BACK)
        ok2, shot2, _ = sm.full_press_capture(auto_open_playback=False)
        assert ok2 and shot2 is not None
    finally:
        assert sm.shutdown()

    sm2 = sm_mod.SimulatorStateMachine(sample_dir=sdir, session_output_dir=sess_dir)
    try:
        assert len(sm2.storage.shots) == 1
        assert sm2.storage.shots[0].shot_id == shot2.shot_id
    finally:
        sm2.shutdown()


# ===========================================================================
# SECTION V — Unified Touch & Navigation (Coordinate System + All 15 Cases)
# ===========================================================================
def test_v_unified_coordinate_system_and_disclaimer():
    assert idisp.TOUCH_SIMULATION_METADATA["simulated_input"] is True
    assert idisp.TOUCH_SIMULATION_METADATA["real_ilce_7c_fw_2_03_hardware_touch"] is False
    assert "NOT_REAL_ILCE_7C_FW_2_03_HARDWARE_TOUCH" in idisp.TOUCH_SIMULATION_DISCLAIMER

    coords = idisp.LCDCoordinateSystem()
    land_rect = (0, 0, 639, 426)
    port_rect = (178, 0, 284, 426)

    # Round-trip landscape center
    nx, ny = coords.lcd_to_norm(320, 240, land_rect)
    lx, ly = coords.norm_to_lcd(nx, ny, land_rect)
    assert abs(lx - 320) <= 1 and abs(ly - 240) <= 1

    # Portrait pillarbox outside image rect -> None
    assert coords.lcd_to_norm(50, 240, port_rect) is None
    assert coords.lcd_to_norm(320, 240, port_rect) is not None
    # Top & bottom letterbox bars -> outside image rect
    assert coords.lcd_to_norm(320, 10, land_rect) is None
    assert coords.lcd_to_norm(320, 470, land_rect) is None


def test_v_all_15_touch_and_gesture_cases(tmp_path: Path):
    sdir = _make_sample_dir(tmp_path, size_wh=(600, 900), count=2)  # portrait to test pillarbox too
    sm = sm_mod.SimulatorStateMachine(sample_dir=sdir, session_output_dir=tmp_path / "sess_touch")
    try:
        # Capture 2 shots for playback gestures
        assert sm.full_press_capture(auto_open_playback=False)[0]
        sm.step_scene(1)
        assert sm.full_press_capture(auto_open_playback=False)[0]
        sm.go_to_screen("01")
        sm.render_frame()

        # 1. tap & 9. AF point select (inside portrait 3:2 rect: x in [178..462], y in [27..453])
        sm.handle_touch_press(320, 240, timestamp_ms=100.0)
        res_tap = sm.handle_touch_release(320, 240, timestamp_ms=150.0)
        assert res_tap == "touch_af"
        assert sm.last_gesture is not None and sm.last_gesture.kind == idisp.GestureKind.TAP
        assert abs(sm.af_x - 0.5) < 0.05 and abs(sm.af_y - 0.5) < 0.05

        # 2. double_tap (Live View -> toggles AF lock; Playback -> toggles zoom 100%)
        sm.handle_touch_press(320, 240, timestamp_ms=260.0)
        res_dt = sm.handle_touch_release(320, 240, timestamp_ms=300.0)
        assert res_dt == "double_tap_af_lock"
        assert sm.last_gesture.kind == idisp.GestureKind.DOUBLE_TAP
        assert sm.af_locked is True

        # 3. long_press (Live View -> AF lock at new point)
        sm.af_locked = False
        sm.handle_touch_press(350, 200, timestamp_ms=1000.0)
        res_lp = sm.handle_touch_release(350, 200, timestamp_ms=1700.0)
        assert res_lp == "long_press_af_lock"
        assert sm.last_gesture.kind == idisp.GestureKind.LONG_PRESS
        assert sm.af_locked is True

        # 4. drag (Live View -> moves AF point smoothly)
        sm.handle_touch_press(300, 200, timestamp_ms=2000.0)
        res_mv = sm.handle_touch_move(340, 260, timestamp_ms=2600.0)
        assert res_mv == "drag_af"
        res_dr = sm.handle_touch_release(340, 260, timestamp_ms=2700.0)
        assert res_dr == "drag_af"
        assert sm.last_gesture.kind == idisp.GestureKind.DRAG

        # 5. swipe (Live View swipe up -> DISP toggle; Playback swipe left -> next shot)
        sm.handle_touch_press(320, 320, timestamp_ms=3000.0)
        res_sw_up = sm.handle_touch_release(320, 220, timestamp_ms=3120.0)
        assert res_sw_up == "swipe_disp_toggle"
        assert sm.screen_id == "01b"

        sm.enter_playback(0)
        sm.render_frame()
        sm.handle_touch_press(420, 240, timestamp_ms=4000.0)
        res_sw_l = sm.handle_touch_release(260, 240, timestamp_ms=4120.0)
        assert res_sw_l == "swipe_next_shot"
        assert sm.playback_index == 1

        # 6. zoom (pinch zoom in & out + double-tap zoom)
        res_zi = sm.handle_touch_zoom(320, 240, 2.0, timestamp_ms=4500.0)
        assert res_zi == "pinch_zoom_in" and sm.playback_zoom_100 is True

        # 7. pan (drag while zoomed 100%)
        cx0, cy0 = sm.zoom_center_x, sm.zoom_center_y
        sm.handle_touch_press(320, 240, timestamp_ms=5000.0)
        res_pan = sm.handle_touch_move(260, 210, timestamp_ms=5500.0)
        assert res_pan == "drag_pan"
        assert (sm.zoom_center_x, sm.zoom_center_y) != (cx0, cy0)
        sm.handle_touch_release(260, 210, timestamp_ms=5600.0)

        res_zo = sm.handle_touch_zoom(320, 240, 0.5, timestamp_ms=5700.0)
        assert res_zo == "pinch_zoom_out" and sm.playback_zoom_100 is False

        # 8. Fn interaction (tap Fn hit region on Live View -> opens Screen 02)
        sm.go_to_screen("01")
        sm.render_frame()
        fn_regions = [r for r in sm.last_hit_regions if r.region_id == "open_selector"]
        assert fn_regions
        fr = fn_regions[-1]
        fx, fy = (fr.x0 + fr.x1) // 2, (fr.y0 + fr.y1) // 2
        sm.handle_touch_press(fx, fy, timestamp_ms=6000.0)
        res_fn = sm.handle_touch_release(fx, fy, timestamp_ms=6040.0)
        assert res_fn == "open_selector" and sm.screen_id == "02"

        # 10. tap outside image rect (portrait pillarbox x=30, y=240 and top bar y=10)
        sm.go_to_screen("01")
        sm.render_frame()
        af_before = (sm.af_x, sm.af_y)
        sm.handle_touch_press(30, 240, timestamp_ms=7000.0)
        assert sm.handle_touch_release(30, 240, timestamp_ms=7050.0) == "outside_image"
        assert (sm.af_x, sm.af_y) == af_before
        sm.handle_touch_press(320, 10, timestamp_ms=7500.0)
        assert sm.handle_touch_release(320, 10, timestamp_ms=7550.0) == "outside_image"
        assert (sm.af_x, sm.af_y) == af_before

        # 11. tap at all 4 screen edges (0,0), (639,0), (0,479), (639,479) + out-of-bounds clamp
        for idx, (ex, ey) in enumerate([(0, 0), (639, 0), (0, 479), (639, 479), (-20, 999)]):
            t = 8000.0 + idx * 500.0
            sm.handle_touch_press(ex, ey, timestamp_ms=t)
            out = sm.handle_touch_release(ex, ey, timestamp_ms=t + 30.0)
            assert isinstance(out, str)

        # 12. touch during processing -> deterministically ignored without corrupting state
        sm.go_to_screen("01")
        sm.render_frame()
        af_proc = (sm.af_x, sm.af_y)
        look_proc = sm.pipeline.active_look
        sm.processing_active = True
        assert sm.handle_touch_press(320, 240, timestamp_ms=11000.0) == "blocked_processing"
        assert sm.handle_touch_release(320, 240, timestamp_ms=11040.0) == "blocked_processing"
        assert sm.handle_lcd_tap(320, 240) == "blocked_processing"
        assert sm.screen_id == "01"
        assert (sm.af_x, sm.af_y) == af_proc
        assert sm.pipeline.active_look == look_proc
        assert all(ord(c) < 128 for c in sm.toast_msg)
        sm.processing_active = False

        # 13. rapid consecutive taps (5 fast taps do not crash or corrupt state)
        for k in range(5):
            t = 12000.0 + k * 40.0
            sm.handle_touch_press(320, 240, timestamp_ms=t)
            sm.handle_touch_release(320, 240, timestamp_ms=t + 15.0)
        assert sm.screen_id == "01"

        # 14. simultaneous touch + physical key event -> cleanly cancels active gesture
        sm.handle_touch_press(320, 240, timestamp_ms=13000.0)
        assert sm.gesture_recognizer.is_active is True
        sm.handle_key(idisp.LogicalKey.MENU)
        assert sm.gesture_recognizer.is_active is False
        assert sm.screen_id == "08"
        assert sm.last_gesture.kind == idisp.GestureKind.CANCELLED
        assert sm.last_gesture.cancelled_reason == "physical_key_interrupt"
        # Releasing after cancel is a safe no-op
        assert sm.handle_touch_release(320, 240, timestamp_ms=13050.0) == ""

        # 15. screen switch mid-gesture -> cleanly cancels active gesture
        sm.go_to_screen("01")
        sm.render_frame()
        sm.handle_touch_press(320, 240, timestamp_ms=14000.0)
        assert sm.gesture_recognizer.is_active is True
        sm.go_to_screen("06")
        assert sm.gesture_recognizer.is_active is False
        assert sm.last_gesture.kind == idisp.GestureKind.CANCELLED
        assert sm.last_gesture.cancelled_reason == "screen_switch"
        assert sm.handle_touch_release(320, 240, timestamp_ms=14050.0) == ""
    finally:
        sm.shutdown()


# ===========================================================================
# SECTION VII — Stability & Offline Recovery (All 16 Fault Scenarios)
# ===========================================================================
def test_vii_recovery_orphan_tmp_corrupt_jpeg_index_and_metadata(tmp_path: Path):
    sdir = _make_sample_dir(tmp_path, size_wh=(600, 400))
    src_file = next(sdir.iterdir())
    src_sha_before = ss.sha256_file_readonly(src_file)
    sess_dir = tmp_path / "sess_rec"

    sm = sm_mod.SimulatorStateMachine(sample_dir=sdir, session_output_dir=sess_dir)
    try:
        # Capture 2 valid shots
        ok1, s1, _ = sm.full_press_capture(auto_open_playback=False)
        ok2, s2, _ = sm.full_press_capture(auto_open_playback=False)
        assert ok1 and ok2 and s1 and s2

        # Fault 2: Corrupt/truncated JPEG written during export -> rejected, NEVER committed
        sm.storage.inject_corrupt_jpeg(True)
        ok_bad, rec_bad, err_bad = sm.full_press_capture(auto_open_playback=False)
        assert not ok_bad and rec_bad is None
        assert len(sm.storage.shots) == 2
        assert list(sm.storage.captures_dir.glob("*.tmp")) == []
        sm.storage.inject_corrupt_jpeg(False)

        # Fault 8: Simulated disk-full (ENOSPC) -> zero partial JPEGs, shots & seq intact
        seq_before = sm.storage._next_seq
        sm.storage.inject_export_error("ENOSPC: No space left on device")
        ok_full, rec_full, _ = sm.full_press_capture(auto_open_playback=False)
        assert not ok_full and rec_full is None
        assert len(sm.storage.shots) == 2
        assert sm.storage._next_seq == seq_before
        assert list(sm.storage.captures_dir.glob("*.tmp")) == []
        sm.storage.inject_export_error(None)
    finally:
        sm.shutdown()

    # Inject on-disk faults before reopen:
    # - Fault 1: Orphaned simulator-owned .tmp files (cleaned) + unrelated user .tmp (MUST be preserved!)
    orphan_a = sess_dir / ".a7csim_tmp_orphan_index.json.tmp"
    orphan_b = sess_dir / "captures" / ".a7csim_jpg_stale.jpg.tmp"
    user_tmp_file = sess_dir / "captures" / "user_keep.tmp"
    orphan_a.write_bytes(b"partial")
    orphan_b.write_bytes(b"partial_jpg")
    user_tmp_file.write_bytes(b"user temp must survive")
    # - Unknown user file (MUST NOT be deleted!)
    unknown_user_file = sess_dir / "captures" / "user_notes.txt"
    unknown_user_file.write_text("keep me safe", encoding="utf-8")
    # - Fault 3: Corrupt session_index.json
    (sess_dir / "session_index.json").write_text("{corrupt_json!!!", encoding="utf-8")
    # - Fault 4: Corrupt per-shot metadata JSON
    corrupt_meta = sess_dir / "captures" / "SIM_9999_CORRUPT.json"
    corrupt_meta.write_text("{not_valid_json", encoding="utf-8")

    # Reopen session -> must clean simulator orphans, preserve user .tmp & .txt, quarantine corrupt index & meta, rebuild 2 valid shots!
    reopened = ss.SessionStorage(sess_dir)
    assert not orphan_a.exists()
    assert not orphan_b.exists()
    assert user_tmp_file.is_file() and user_tmp_file.read_bytes() == b"user temp must survive"
    assert unknown_user_file.is_file() and unknown_user_file.read_text(encoding="utf-8") == "keep me safe"
    assert not corrupt_meta.exists()
    assert (sess_dir / "quarantine" / "SIM_9999_CORRUPT.json").is_file()
    assert len(reopened.shots) == 2
    assert {s.shot_id for s in reopened.shots} == {s1.shot_id, s2.shot_id}
    # Rebuilt session_index.json is valid JSON
    idx_data = json.loads((sess_dir / "session_index.json").read_text(encoding="utf-8"))
    assert len(idx_data["shots"]) == 2

    # Fault 9: Zero source overwrite
    assert ss.sha256_file_readonly(src_file) == src_sha_before


def test_vii_missing_custom_lut_unwritable_dir_and_async_race_guards(tmp_path: Path):
    sdir = _make_sample_dir(tmp_path, size_wh=(600, 400), count=2)
    sm = sm_mod.SimulatorStateMachine(sample_dir=sdir, session_output_dir=tmp_path / "sess_async")
    try:
        # Fault 5: Missing custom LUT path -> safe revert to stock with clear ASCII warning
        sm.select_look_now("clear_v5")
        ok_m, warn_m = sm.recover_missing_custom_lut(tmp_path / "does_not_exist_33.cube")
        assert not ok_m
        assert sm.pipeline.active_look == "stock"
        assert "STOCK" in warn_m and all(ord(c) < 128 for c in warn_m)

        # Fault 6: Missing active custom LUT in pipeline -> safe revert to stock
        sm.pipeline._active_look = "custom:deadbeef0000"
        ok_v, warn_v = sm.recover_missing_custom_lut()
        assert not ok_v
        assert sm.pipeline.active_look == "stock"
        assert "STOCK" in warn_v and all(ord(c) < 128 for c in warn_v)

        # Fault 7: Unwritable output dir handled cleanly without crashing
        blocker_file = tmp_path / "not_a_dir"
        blocker_file.write_text("file blocks mkdir", encoding="utf-8")
        unwritable_storage = ss.SessionStorage(blocker_file / "sub_sess")
        assert unwritable_storage.storage_error != ""
        assert unwritable_storage.shots == []

        # Fault 10 & 12: Zero wrong-image return & stale async snapshot dropped
        sm.select_look_now("clear_v5")
        sample_a = sm.current_sample
        assert sample_a is not None
        gen_a = sm.pipeline.generation_id
        out_a = sm.pipeline.render_snapshot(sample_a.preview_rgb_u8, expected_generation=gen_a)
        assert out_a.accepted

        # Switch to Scene B -> bumps generation_id so out_a is now stale!
        sm.step_scene(1)
        px_b = sm.get_live_post_look_rgb().copy()
        stale_before = sm.pipeline.stale_dropped_count
        assert sm.apply_async_render_result(out_a) is False
        assert sm.pipeline.stale_dropped_count == stale_before + 1
        assert np.array_equal(sm.get_live_post_look_rgb(), px_b)

        # Fault 13: Inverted async completion order (Task 2 completes before Task 1)
        g1 = sm.pipeline.select_look("clear_v5")
        g2 = sm.pipeline.select_look("fl_v5")
        src = sm.current_sample.preview_rgb_u8
        res2 = sm.pipeline.render_snapshot(src, look_id="fl_v5", expected_generation=g2)
        res1 = sm.pipeline.render_snapshot(src, look_id="clear_v5", expected_generation=g1)
        assert res2.accepted and res2.pixels_u8 is not None
        assert not res1.accepted and res1.pixels_u8 is None
        assert sm.apply_async_render_result(res2) is True
        assert sm.apply_async_render_result(res1) is False
        assert np.array_equal(sm.get_live_post_look_rgb(), res2.pixels_u8)

        # Fault 11: Zero wrong-Look return on LUT error during capture
        shots_before = len(sm.storage.shots)
        sm.pipeline.inject_lut_error("SIMULATED_LUT_FAILURE")
        ok_err, rec_err, msg_err = sm.full_press_capture(auto_open_playback=False)
        assert not ok_err and rec_err is None
        assert "NO wrong-Look" in msg_err
        assert len(sm.storage.shots) == shots_before
        sm.pipeline.inject_lut_error(None)

        # Fault 14: Duplicate actions idempotent
        sm.select_look_now("clear_v5")
        h_before = list(sm.pipeline._look_history)
        sm.select_look_now("clear_v5")
        assert sm.pipeline._look_history == h_before
        sm.safe_default_reset()
        sm.safe_default_reset()
        assert sm.pipeline.active_look == "stock"
        ok_s, shot_s, _ = sm.full_press_capture(auto_open_playback=False)
        assert ok_s and shot_s is not None
        assert sm.storage.set_protect(0, True) is True
        assert sm.storage.set_protect(0, True) is True
        assert sm.storage.delete_shot(0)[0] is False  # protected
        assert sm.storage.set_protect(0, False) is False
        assert sm.storage.delete_shot(0)[0] is True
        assert sm.storage.delete_shot(0)[0] is False  # already deleted, no crash

        # Fault 15: Mid-flight cancel leaves zero partial .tmp or JPEG
        cancel_ev = threading.Event()
        cancel_ev.set()
        with pytest.raises(ss.CaptureCancelledError):
            sm.storage.export_capture(
                pixels_u8=sm.current_sample.full_rgb_u8,
                sample=sm.current_sample,
                look_id="stock",
                look_label="STOCK",
                strength_pct=0,
                params={},
                af_x=0.5, af_y=0.5, af_w=0.08, af_h=0.12,
                hist_luma_median=128.0,
                cancel_event=cancel_ev,
            )
        assert list(sm.storage.captures_dir.glob("*.tmp")) == []
        assert len(sm.storage.shots) == 0
    finally:
        sm.shutdown()
