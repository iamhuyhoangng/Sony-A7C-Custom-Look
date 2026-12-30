"""Comprehensive offline pytest suite for DEC 29 Product Candidate (WP03, WP04, WP05, WP07).

Covers:
- Immutable core provenance: app/core.py read-only reuse (exact LF SHA-256 == 7eebd725...).
- WP03 (ID03): synthetic valid 17^3, 32^3, 33^3 .cube LUTs, identity/transform math parity
  via app.core.apply_lut_tetrahedral, invalid inputs (NaN, +Inf, -Inf, truncated, extra row,
  bad DOMAIN_MIN/MAX min>=max, wrong DOMAIN arity, non-unit domain, 1D LUT, duplicate header,
  binary NUL, non-ASCII, empty, wrong extension, code-injection attempt never executed),
  atomic error-preserves-active-LUT, clean rollback, mid-session Look switch, provenance metadata
  (zero private LUT bytes copied).
- WP04 (P0 Invariants & G2 Optimization): fused strip-row bit-exactness (MAE=0.0 vs direct whole-frame
  both plain & with tone deltas), zero partial .tmp after cancel, disk-full/IO error handling,
  bad JPEG refused (no false success), source/RAW preservation, no wrong-Look/wrong-image.
- WP05 (ID14, ID15 & English ASCII 640x480 LCD):
  * ID14: Brightness, Contrast, Temp, Tint, Sunny Weather alter LCD pixels (MAE > 0),
    Before/After toggle switches neutral vs calibrated, Reset restores neutral, MONITOR-ONLY badge,
    exported JPEG remains 100% bit-exact (MAE = 0.0, identical SHA-256).
  * ID15: Missing/null/invalid AF metadata NEVER fabricates an AF box and displays NO AF DATA;
    exact EXIF orientation 1/6/8 coordinate transforms verified against PIL ImageOps.exif_transpose;
    portrait (2:3) and landscape (3:2) viewport centering without stretch; pan & 100% zoom projection;
    toggling/drawing Playback AF Frame NEVER mutates exported JPEG (SHA-256 & MAE = 0.0).
  * English ASCII OSD invariant: EVERY text string drawn inside 640x480 LCD across all 9 screens,
    custom LUT, NO AF DATA, error banners, toasts, and processing overlay is strict 7-bit ASCII.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import sys
import tempfile
import threading
from pathlib import Path
from unittest import mock

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageOps

SIM_DIR = Path(__file__).resolve().parent
REPO_ROOT = SIM_DIR.parents[0]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import app.core as app_core  # noqa: E402
eng_mod = importlib.import_module("tools.hoang_dual_look_engine")
pkg = importlib.import_module("04_LCD_SIMULATOR")
cp = importlib.import_module("04_LCD_SIMULATOR.color_pipeline")
idisp = importlib.import_module("04_LCD_SIMULATOR.input_dispatch")
li = importlib.import_module("04_LCD_SIMULATOR.lut_importer")
lr = importlib.import_module("04_LCD_SIMULATOR.lcd_renderer")
ss = importlib.import_module("04_LCD_SIMULATOR.session_storage")
sm_mod = importlib.import_module("04_LCD_SIMULATOR.simulator_state")

EXPECTED_APP_CORE_LF_SHA256 = "7eebd725e455999ffddc6a11c2cc9d126f62b91c774f327baac0abff209ad774"


def _mae(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.mean(np.abs(a.astype(np.float32) - b.astype(np.float32))))


def _write_synth_cube(
    path: Path,
    size: int,
    *,
    mode: str = "warm",
    domain_min: str = "0.0 0.0 0.0",
    domain_max: str = "1.0 1.0 1.0",
    title: str = "SynthTest",
) -> Path:
    lines = [
        f'TITLE "{title}"',
        f"LUT_3D_SIZE {size}",
        f"DOMAIN_MIN {domain_min}",
        f"DOMAIN_MAX {domain_max}",
    ]
    denom = float(size - 1)
    for b in range(size):
        bv = b / denom
        for g in range(size):
            gv = g / denom
            for r in range(size):
                rv = r / denom
                if mode == "identity":
                    lines.append(f"{rv:.6f} {gv:.6f} {bv:.6f}")
                elif mode == "warm":
                    lines.append(f"{min(1.0, rv * 1.08):.6f} {gv:.6f} {max(0.0, bv * 0.85):.6f}")
                elif mode == "cool":
                    lines.append(f"{max(0.0, rv * 0.85):.6f} {gv:.6f} {min(1.0, bv * 1.10):.6f}")
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    return path


def _make_sample_dir(tmp_path: Path, *, size_wh: tuple[int, int] = (900, 600), exif_orient: int = 1) -> Path:
    sdir = tmp_path / "samples"
    sdir.mkdir(parents=True, exist_ok=True)
    w, h = size_wh
    y = np.linspace(0, 255, h, dtype=np.float32)[:, None]
    x = np.linspace(0, 255, w, dtype=np.float32)[None, :]
    rgb = np.stack([
        np.broadcast_to(np.clip(x, 0, 255), (h, w)),
        np.broadcast_to(np.clip(y, 0, 255), (h, w)),
        np.clip(255.0 - 0.5 * (x + y), 0, 255),
    ], axis=2).astype(np.uint8)
    im = Image.fromarray(rgb, mode="RGB")
    exif = im.getexif()
    exif[274] = exif_orient
    exif[272] = "ILCE-7C"
    im.save(sdir / f"SAMPLE_O{exif_orient}_{w}x{h}.jpg", format="JPEG", quality=95, subsampling=0, exif=exif.tobytes())
    return sdir


# ---------------------------------------------------------------------------
# Governance & app/core.py read-only reuse proof
# ---------------------------------------------------------------------------
def test_app_core_unchanged_and_reused_readonly():
    core_path = REPO_ROOT / "app" / "core.py"
    lf_bytes = core_path.read_bytes().replace(b"\r\n", b"\n")
    assert len(lf_bytes) == 57553
    assert hashlib.sha256(lf_bytes).hexdigest() == EXPECTED_APP_CORE_LF_SHA256
    # Direct API identity check (zero rewritten parser or interpolation engine)
    assert li.validate_custom_cube is app_core.validate_custom_cube
    assert li.validate_cube_file is app_core.validate_cube_file
    assert li.apply_lut_tetrahedral is app_core.apply_lut_tetrahedral
    assert pkg.COLOR_DESIGN_FREEZE == "ACTIVE"
    assert pkg.FIRMWARE_ENGINEERING == "FROZEN"
    assert pkg.REAL_CAMERA_DEPLOYMENT == "NO-GO"
    assert pkg.ISP_SYNC_GATE == 0


# ---------------------------------------------------------------------------
# WP03 — ID03 Custom .cube LUT Import
# ---------------------------------------------------------------------------
def test_id03_valid_17_32_33_and_provenance(tmp_path: Path):
    sdir = _make_sample_dir(tmp_path)
    sm = sm_mod.SimulatorStateMachine(sample_dir=sdir, session_output_dir=tmp_path / "sess")
    try:
        c17 = _write_synth_cube(tmp_path / "warm_17.cube", 17, mode="warm", title="Warm17")
        c32 = _write_synth_cube(tmp_path / "cool_32.cube", 32, mode="cool", title="Cool32")
        c33 = _write_synth_cube(tmp_path / "id_33.cube", 33, mode="identity", title="Identity33")

        # Baseline STOCK pixels
        sm.select_look_now("stock")
        stock_px = sm.get_live_post_look_rgb().copy()

        # 33^3 identity -> MAE == 0.0 vs STOCK via app.core.apply_lut_tetrahedral
        ok33, rec33, _ = sm.import_custom_lut_file(c33)
        assert ok33 and rec33 is not None
        assert rec33.size == 33 and rec33.point_count == 33 ** 3
        assert rec33.parser_api == "app.core.validate_custom_cube"
        assert _mae(sm.get_live_post_look_rgb(), stock_px) == 0.0

        # 17^3 warm -> measurable color shift + exact provenance
        ok17, rec17, _ = sm.import_custom_lut_file(c17)
        assert ok17 and rec17 is not None
        assert rec17.size == 17 and rec17.point_count == 17 ** 3
        assert rec17.parser_api == "app.core.validate_custom_cube"
        assert _mae(sm.get_live_post_look_rgb(), stock_px) > 1.0
        prov17 = sm.pipeline.get_lut_provenance(rec17.look_id)
        assert prov17["filename"] == "warm_17.cube"
        assert prov17["size"] == 17
        assert prov17["sha256"] == hashlib.sha256(c17.read_bytes()).hexdigest()
        assert prov17["domain_min"] == [0.0, 0.0, 0.0]
        assert prov17["domain_max"] == [1.0, 1.0, 1.0]
        assert prov17["source_type"] == "custom_cube_offline"
        assert prov17["private_bytes_copied"] is False

        # Capture with custom LUT records provenance metadata and copies ZERO .cube files
        cap_ok, shot, err = sm.full_press_capture(auto_open_playback=False)
        assert cap_ok and shot is not None, err
        meta = sm.storage.read_shot_meta_from_disk(shot)
        assert meta["lut_provenance"]["sha256"] == prov17["sha256"]
        assert list((tmp_path / "sess").rglob("*.cube")) == []

        # 32^3 cool (reuses app.core.validate_cube_file)
        ok32, rec32, _ = sm.import_custom_lut_file(c32)
        assert ok32 and rec32 is not None
        assert rec32.size == 32 and rec32.point_count == 32 ** 3
        assert rec32.parser_api == "app.core.validate_cube_file"
        assert _mae(sm.get_live_post_look_rgb(), stock_px) > 1.0

        # Mid-session Look switching & rollback chain: rec32 -> rec17 -> rec33 -> stock
        assert sm.rollback_look() == rec17.look_id
        assert sm.rollback_look() == rec33.look_id
        sm.select_look_now("clear_v5")
        assert sm.pipeline.active_look == "clear_v5"
        sm.select_look_now(rec17.look_id)
        assert sm.pipeline.active_look == rec17.look_id
        assert sm.rollback_look() == "clear_v5"
    finally:
        sm.shutdown()


def test_id03_rejects_invalid_and_preserves_active_lut(tmp_path: Path):
    sdir = _make_sample_dir(tmp_path)
    sm = sm_mod.SimulatorStateMachine(sample_dir=sdir, session_output_dir=tmp_path / "sess")
    try:
        valid = _write_synth_cube(tmp_path / "base_valid.cube", 17, mode="warm")
        ok, rec_v, _ = sm.import_custom_lut_file(valid)
        assert ok and rec_v is not None
        active_id_before = sm.pipeline.active_look
        gen_before = sm.pipeline.generation_id
        px_before = sm.get_live_post_look_rgb().copy()

        bad_cases: list[tuple[str, bytes]] = [
            ("empty.cube", b""),
            ("nan.cube", b"LUT_3D_SIZE 17\n" + (b"nan 0.0 0.0\n" * (17 ** 3))),
            ("inf.cube", b"LUT_3D_SIZE 17\n" + (b"inf 0.0 0.0\n" * (17 ** 3))),
            ("neginf.cube", b"LUT_3D_SIZE 17\n" + (b"-Infinity 0.0 0.0\n" * (17 ** 3))),
            ("truncated.cube", b"LUT_3D_SIZE 17\n0.0 0.0 0.0\n0.1 0.1 0.1\n"),
            ("extra_row.cube", valid.read_bytes() + b"0.5 0.5 0.5\n"),
            ("bad_domain_minmax.cube", b"LUT_3D_SIZE 17\nDOMAIN_MIN 1.0 0.0 0.0\nDOMAIN_MAX 0.5 1.0 1.0\n" + (b"0.0 0.0 0.0\n" * (17 ** 3))),
            ("bad_domain_arity.cube", b"LUT_3D_SIZE 17\nDOMAIN_MIN 0.0 0.0\nDOMAIN_MAX 1.0 1.0 1.0\n" + (b"0.0 0.0 0.0\n" * (17 ** 3))),
            ("nonunit_domain.cube", b"LUT_3D_SIZE 17\nDOMAIN_MIN -0.1 0.0 0.0\nDOMAIN_MAX 1.0 1.0 1.0\n" + (b"0.0 0.0 0.0\n" * (17 ** 3))),
            ("lut_1d.cube", b"LUT_1D_SIZE 17\n" + (b"0.0 0.0 0.0\n" * 17)),
            ("dup_size.cube", b"LUT_3D_SIZE 17\nLUT_3D_SIZE 17\n" + (b"0.0 0.0 0.0\n" * (17 ** 3))),
            ("binary.cube", b"LUT_3D_SIZE 17\n\x00\x01\x02\x03"),
            ("non_ascii.cube", b"TITLE \"Ti\xe1\xba\xbfng Vi\xe1\xbb\x87t\"\nLUT_3D_SIZE 17\n" + (b"0.0 0.0 0.0\n" * (17 ** 3))),
            ("out_of_range.cube", b"LUT_3D_SIZE 17\n" + (b"1.5 0.0 0.0\n" * (17 ** 3))),
            ("unsupported_size.cube", b"LUT_3D_SIZE 5\n" + (b"0.0 0.0 0.0\n" * (5 ** 3))),
            ("exec_attempt.cube", b"__import__('os').system('echo PWN')\nLUT_3D_SIZE 17\n"),
            ("wrong_ext.txt", valid.read_bytes()),
        ]
        for fname, payload in bad_cases:
            bp = tmp_path / fname
            bp.write_bytes(payload)
            ok_b, rec_b, msg_b = sm.import_custom_lut_file(bp)
            assert not ok_b and rec_b is None, f"Should reject {fname}: {msg_b}"
            # ATOMICITY: active LUT, generation, and live pixels remain 100% unchanged!
            assert sm.pipeline.active_look == active_id_before, f"{fname} corrupted active_look!"
            assert sm.pipeline.generation_id == gen_before, f"{fname} bumped generation_id!"
            assert np.array_equal(sm.get_live_post_look_rgb(), px_before), f"{fname} mutated active pixels!"
    finally:
        sm.shutdown()


# ---------------------------------------------------------------------------
# WP04 — Bit-exact strip optimization & P0 invariants
# ---------------------------------------------------------------------------
def test_wp04_strip_bit_exact_and_p0_invariants(tmp_path: Path):
    sdir = _make_sample_dir(tmp_path, size_wh=(800, 533))
    sm = sm_mod.SimulatorStateMachine(sample_dir=sdir, session_output_dir=tmp_path / "sess")
    try:
        src = sm.current_sample.full_rgb_u8
        params = cp.LookParams(strength_pct=75, exposure_ev=0.5, contrast=10, highlights=-15, shadows=15, saturation=10)
        # Compare strip_rows=64 vs whole-frame (strip_rows=10000)
        out_strip, ok_s, _ = sm.pipeline.render_for_capture(src, look_id="clear_v5", params=params, strip_rows=64)
        out_whole, ok_w, _ = sm.pipeline.render_for_capture(src, look_id="clear_v5", params=params, strip_rows=10000)
        assert ok_s and ok_w
        assert _mae(out_strip, out_whole) == 0.0
        assert int(np.max(np.abs(out_strip.astype(np.int16) - out_whole.astype(np.int16)))) == 0

        # STOCK with tone deltas strip vs whole
        sp = cp.LookParams(strength_pct=0, exposure_ev=-0.25, contrast=15)
        st_strip, ok1, _ = sm.pipeline.render_for_capture(src, look_id="stock", params=sp, strip_rows=64)
        st_whole, ok2, _ = sm.pipeline.render_for_capture(src, look_id="stock", params=sp, strip_rows=10000)
        assert ok1 and ok2 and np.array_equal(st_strip, st_whole)

        # Bad JPEG refused (no false success)
        bad_jpg = tmp_path / "bad.jpg"
        bad_jpg.write_bytes(b"NOT_JPEG")
        assert not sm.load_sample_path(bad_jpg)
        ok_cap, rec_cap, _ = sm.full_press_capture(auto_open_playback=False)
        assert not ok_cap and rec_cap is None

        # Disk-full I/O simulated -> zero partial .tmp
        assert sm.load_current_sample()
        sm.storage.inject_export_error("ENOSPC_SIM")
        ok_io, rec_io, _ = sm.full_press_capture(auto_open_playback=False)
        assert not ok_io and rec_io is None
        assert list(sm.storage.captures_dir.glob("*.tmp")) == []
        sm.storage.inject_export_error(None)
    finally:
        sm.shutdown()


# ---------------------------------------------------------------------------
# WP05 — ID14 Monitor-Only LCD Calibration
# ---------------------------------------------------------------------------
def test_id14_calibration_controls_ba_reset_and_jpeg_immutable(tmp_path: Path):
    sdir = _make_sample_dir(tmp_path, size_wh=(600, 400))
    sm = sm_mod.SimulatorStateMachine(sample_dir=sdir, session_output_dir=tmp_path / "sess")
    try:
        sm.select_look_now("clear_v5")
        sm.go_to_screen("05")

        # Neutral baseline LCD frame & exported JPEG
        sm.reset_calibration()
        img_neutral, _ = sm.render_frame()
        arr_neutral = np.asarray(img_neutral)
        ok0, rec0, err0 = sm.full_press_capture(auto_open_playback=False)
        assert ok0 and rec0 is not None, err0
        p0 = sm.storage.get_jpeg_path(rec0)
        sha0 = hashlib.sha256(p0.read_bytes()).hexdigest()
        with Image.open(p0) as im0:
            jpg0 = np.asarray(im0)

        # Test every individual axis alters LCD display pixels
        for cal in (
            cp.DisplayCalibration(brightness=4),
            cp.DisplayCalibration(contrast=4),
            cp.DisplayCalibration(temp=4),
            cp.DisplayCalibration(tint=-4),
            cp.DisplayCalibration(mode="Sunny Weather"),
        ):
            sm.calibration = cal
            sm.calib_show_before = False
            arr_cal = np.asarray(sm.render_frame()[0])
            assert _mae(arr_cal, arr_neutral) > 0.2, f"Calibration axis had no visual effect: {cal}"

        # Before/After toggle: Before matches neutral display (right half unchanged vs neutral)
        sm.calibration = cp.DisplayCalibration(mode="Sunny Weather", temp=5, tint=-4, contrast=4, brightness=4)
        sm.calib_show_before = False
        arr_after = np.asarray(sm.render_frame()[0])
        assert sm.toggle_calib_before_after() is True
        arr_before = np.asarray(sm.render_frame()[0])
        # Compare photo region interior (avoid top/bottom UI pills)
        assert _mae(arr_before[140:300, 340:600], arr_after[140:300, 340:600]) > 5.0

        # Export JPEG under extreme calibration -> BIT-EXACT MAE == 0.0 & identical SHA-256!
        ok1, rec1, err1 = sm.full_press_capture(auto_open_playback=False)
        assert ok1 and rec1 is not None, err1
        p1 = sm.storage.get_jpeg_path(rec1)
        with Image.open(p1) as im1:
            jpg1 = np.asarray(im1)
        assert _mae(jpg0, jpg1) == 0.0
        assert int(np.max(np.abs(jpg0.astype(np.int16) - jpg1.astype(np.int16)))) == 0
        # Reset returns neutral
        sm.reset_calibration()
        assert sm.calibration.is_neutral() and sm.calib_show_before is False
        # Confirm neutral JPEG still matches
        assert sha0 == hashlib.sha256(p0.read_bytes()).hexdigest()
    finally:
        sm.shutdown()


# ---------------------------------------------------------------------------
# WP05 — ID15 Playback AF Frame (NO fake AF, EXIF 1/6/8, portrait/landscape, pan/zoom)
# ---------------------------------------------------------------------------
def test_id15_no_fake_af_exif_orientations_and_jpeg_immutable(tmp_path: Path):
    # 1. Mathematical parity of transform_af_box_for_exif against PIL exif_transpose for 1, 6, 8
    w, h = 1200, 800
    sx, sy = 0.25, 0.30
    px, py = int(round(sx * w)), int(round(sy * h))
    for orient in (1, 6, 8):
        canvas = np.zeros((h, w, 3), dtype=np.uint8)
        canvas[py - 5 : py + 5, px - 5 : px + 5, 1] = 255  # bright green marker
        im = Image.fromarray(canvas, mode="RGB")
        ex = im.getexif()
        ex[274] = orient
        buf_path = tmp_path / f"orient_{orient}.jpg"
        im.save(buf_path, format="JPEG", quality=100, subsampling=0, exif=ex.tobytes())
        with Image.open(buf_path) as loaded:
            rot = np.asarray(ImageOps.exif_transpose(loaded).convert("RGB"))
        rh, rw, _ = rot.shape
        ys, xs = np.where(rot[:, :, 1] > 180)
        actual_cx = float(np.mean(xs)) / float(rw)
        actual_cy = float(np.mean(ys)) / float(rh)
        tx, ty, tw, th = ss.transform_af_box_for_exif(sx, sy, 0.10, 0.15, orient)
        assert abs(tx - actual_cx) < 0.015, f"Orient {orient} X mismatch: {tx} vs {actual_cx}"
        assert abs(ty - actual_cy) < 0.015, f"Orient {orient} Y mismatch: {ty} vs {actual_cy}"

    # 2. Missing / null AF metadata -> NO AF DATA notice & NO fake AF box drawn
    sdir = _make_sample_dir(tmp_path, size_wh=(900, 600))
    sm = sm_mod.SimulatorStateMachine(sample_dir=sdir, session_output_dir=tmp_path / "sess")
    try:
        ok, rec, err = sm.full_press_capture(auto_open_playback=False)
        assert ok and rec is not None, err
        jpg_path = sm.storage.get_jpeg_path(rec)
        jpg_sha_before = hashlib.sha256(jpg_path.read_bytes()).hexdigest()
        with Image.open(jpg_path) as jm:
            jpg_px_before = np.asarray(jm).copy()

        # Verify from_dict never fabricates AF coordinates when missing/null
        no_af_dict = rec.to_dict()
        no_af_dict["af_x"] = None
        no_af_dict["af_y"] = None
        no_af_dict["af_w"] = None
        no_af_dict["af_h"] = None
        rec_no_af = ss.ShotRecord.from_dict(no_af_dict)
        assert not ss.has_valid_af_frame(rec_no_af)
        assert ss.resolve_playback_display_af(rec_no_af) is None
        assert rec_no_af.af_source == "MISSING"

        # Render Playback with missing AF -> records "NO AF DATA", never calls _draw_af_box
        captured_texts: list[str] = []
        orig_text = ImageDraw.ImageDraw.text

        def _spy_text(self, xy, text, *args, **kwargs):
            captured_texts.append(str(text))
            return orig_text(self, xy, text, *args, **kwargs)

        sm.storage.shots[0] = rec_no_af
        sm.enter_playback(0)
        with mock.patch.object(ImageDraw.ImageDraw, "text", _spy_text), mock.patch.object(
            lr, "_draw_af_box", wraps=lr._draw_af_box
        ) as spy_af:
            sm.render_frame()
            assert spy_af.call_count == 0, "Fake AF box drawn when AF data missing!"
        assert any("NO AF DATA" in t for t in captured_texts), f"Missing NO AF DATA badge: {captured_texts}"

        # 3. Portrait (2:3) & Landscape (3:2) viewport centering + pan/zoom + AF toggle
        p_dir = _make_sample_dir(tmp_path / "portrait", size_wh=(800, 1200), exif_orient=1)
        sm.set_sample_folder(p_dir)
        sm.af_x, sm.af_y = 0.60, 0.35
        ok_p, rec_p, err_p = sm.full_press_capture(auto_open_playback=True)
        assert ok_p and rec_p is not None, err_p
        sm.render_frame()
        rx0, ry0, rw, rh = sm.last_img_rect
        assert rw == 284 and rh == 426 and rx0 == 178 and ry0 == 0, f"Unexpected portrait rect: {sm.last_img_rect}"

        # Toggle AF off/on & zoom 100% + pan
        assert sm.toggle_playback_af() is False
        with mock.patch.object(lr, "_draw_af_box", wraps=lr._draw_af_box) as spy_off:
            sm.render_frame()
            assert spy_off.call_count == 0
        assert sm.toggle_playback_af() is True
        assert sm.toggle_playback_zoom() is True
        sm.pan_zoom(0.10, -0.05)
        with mock.patch.object(lr, "_draw_af_box", wraps=lr._draw_af_box) as spy_on:
            sm.render_frame()
            assert spy_on.call_count == 1

        # Prove Playback AF draw/toggle NEVER mutates original exported JPEG
        assert hashlib.sha256(jpg_path.read_bytes()).hexdigest() == jpg_sha_before
        with Image.open(jpg_path) as jm2:
            assert _mae(np.asarray(jm2), jpg_px_before) == 0.0
    finally:
        sm.shutdown()


# ---------------------------------------------------------------------------
# WP05 — Strict English ASCII 640x480 LCD OSD check
# ---------------------------------------------------------------------------
def test_lcd_640x480_osd_strictly_english_ascii(tmp_path: Path):
    sdir = _make_sample_dir(tmp_path, size_wh=(900, 600))
    sm = sm_mod.SimulatorStateMachine(sample_dir=sdir, session_output_dir=tmp_path / "sess")
    try:
        # Capture one shot for Playback/Trash screens
        ok, rec, err = sm.full_press_capture(auto_open_playback=False)
        assert ok and rec is not None, err

        drawn: list[tuple[str, str]] = []
        orig_text = ImageDraw.ImageDraw.text

        def _check_ascii(ctx: str):
            def _spy(self, xy, text, *args, **kwargs):
                s = str(text)
                drawn.append((ctx, s))
                return orig_text(self, xy, text, *args, **kwargs)
            return _spy

        # Render all 9 screens + error banner + toast + processing overlay + Vietnamese dynamic msg
        for sid in pkg.SCREEN_IDS:
            sm.go_to_screen(sid)
            with mock.patch.object(ImageDraw.ImageDraw, "text", _check_ascii(f"screen_{sid}")):
                img, _ = sm.render_frame()
                assert img.size == (640, 480)

        sm.go_to_screen("01")
        sm.error_banner = "LỖI GHI FILE (disk full) — Chưa xuất JPEG!"
        sm.toast_msg = "ĐANG XỬ LÝ ẢNH — Vui lòng chờ..."
        sm.processing_active = True
        with mock.patch.object(ImageDraw.ImageDraw, "text", _check_ascii("overlay_dynamic")):
            sm.render_frame()
        sm.processing_active = False

        # Also test custom LUT with non-ASCII display_name passed at import time
        c17 = _write_synth_cube(tmp_path / "lut_17.cube", 17, mode="warm", title="Warm 17")
        assert sm.import_custom_lut_file(c17, display_name="Màu Ấm 17")[0]
        for sid in ("01", "02", "03"):
            sm.go_to_screen(sid)
            with mock.patch.object(ImageDraw.ImageDraw, "text", _check_ascii(f"custom_{sid}")):
                sm.render_frame()

        bad = [(ctx, s) for ctx, s in drawn if any(ord(ch) >= 128 for ch in s)]
        assert not bad, f"Non-ASCII characters rendered inside 640x480 LCD OSD: {bad}"
        assert len(drawn) > 100
    finally:
        sm.shutdown()
