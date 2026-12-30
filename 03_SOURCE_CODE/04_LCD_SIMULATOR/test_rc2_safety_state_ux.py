"""RC2 Corrective Engineering Regression Suite — P0 Data Safety, State Recovery & P1 LCD/Touch.

Covers every simulator-side defect from Muse's Independent Acceptance Audit:
- II.2 (D-08, Probe C4): cleanup_temp_files ownership proof (preserves user .tmp, unknown, other-session, in-use)
- II.3 (D-09, D-10, Probes C7, C11): atomic session transaction + corrupt JPEG quarantine
- II.4 (D-09, Probe C19): strict AF metadata validation (rejects NaN/Inf/out-of-range, renders NO AF DATA)
- IV (D-01, D-11, Harness v2 HELLO-01 / STATE-RECOVERY / STATE-RECOVERY-CORRUPT): full state export/restore
- VI (a)-(i) (D-12, D-14, Probes D2, D7, D8): AF pixel alignment, Look selector contrast, Touch Fn real actions,
  viewport bounds [x0, x1) x [y0, y1), 2nd-press rejection, non-finite pinch rejection, SIM telemetry labels,
  PROT ON/OFF transparency, empty-history rollback feedback.
"""
from __future__ import annotations

import base64
import importlib
import json
import math
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

SIM_DIR = Path(__file__).resolve().parent
REPO_ROOT = SIM_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

pkg = importlib.import_module("04_LCD_SIMULATOR")
cp = importlib.import_module("04_LCD_SIMULATOR.color_pipeline")
idisp = importlib.import_module("04_LCD_SIMULATOR.input_dispatch")
lr = importlib.import_module("04_LCD_SIMULATOR.lcd_renderer")
ss = importlib.import_module("04_LCD_SIMULATOR.session_storage")
sm_mod = importlib.import_module("04_LCD_SIMULATOR.simulator_state")


def _make_sample(path: Path, size_wh: tuple[int, int] = (600, 400)) -> Path:
    w, h = size_wh
    y = np.linspace(20, 235, h, dtype=np.float32)[:, None]
    x = np.linspace(20, 235, w, dtype=np.float32)[None, :]
    rgb = np.stack(
        [
            np.broadcast_to(x, (h, w)),
            np.broadcast_to(y, (h, w)),
            np.full((h, w), 120.0, dtype=np.float32),
        ],
        axis=2,
    ).astype(np.uint8)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb, mode="RGB").save(path, format="JPEG", quality=95, subsampling=0)
    return path


def _write_valid_cube(path: Path, size: int = 17, shift: float = 0.04) -> Path:
    lines = [f'TITLE "RC2_SYNTH_{size}"', f"LUT_3D_SIZE {size}", "DOMAIN_MIN 0.0 0.0 0.0", "DOMAIN_MAX 1.0 1.0 1.0"]
    vals = np.linspace(0.0, 1.0, size)
    for b in vals:
        for g in vals:
            for r in vals:
                rr = min(1.0, max(0.0, float(r) + shift))
                gg = min(1.0, max(0.0, float(g)))
                bb = min(1.0, max(0.0, float(b) - shift * 0.5))
                lines.append(f"{rr:.6f} {gg:.6f} {bb:.6f}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# ===========================================================================
# II.2 — cleanup_temp_files Ownership Proof (D-08, Probe C4)
# ===========================================================================
def test_ii2_cleanup_temp_files_preserves_user_other_session_and_in_use(tmp_path: Path):
    sess_dir = tmp_path / "sess_cleanup"
    st = ss.SessionStorage(sess_dir)

    # 1. User arbitrary .tmp files MUST be preserved
    user_root_tmp = sess_dir / "user_backup.tmp"
    user_cap_tmp = sess_dir / "captures" / "strange.tmp"
    unknown_txt = sess_dir / "captures" / "notes.txt"
    user_root_tmp.write_bytes(b"user root tmp")
    user_cap_tmp.write_bytes(b"user cap tmp")
    unknown_txt.write_text("do not delete", encoding="utf-8")

    # 2. Other live session's temp file (different owner id, live current PID) MUST be preserved
    other_live_tmp = sess_dir / "captures" / f".a7csim_jpg_ownffffffffffff_pid{os.getpid()}_live.jpg.tmp"
    other_live_tmp.write_bytes(b"other live session")

    # 3. Currently open/in-use temp file registered by THIS session MUST be preserved
    in_use_tmp = sess_dir / "captures" / f".a7csim_jpg_{st._owner_tag}inuse.jpg.tmp"
    in_use_tmp.write_bytes(b"currently writing")
    st._active_temp_files.add(in_use_tmp.resolve(strict=False))

    # 4. Simulator-owned orphaned temp files (this session or legacy .a7csim_*) MUST be cleaned
    orphan_owned = sess_dir / "captures" / f".a7csim_jpg_{st._owner_tag}orphan.jpg.tmp"
    orphan_legacy = sess_dir / "captures" / ".a7csim_jpg_x.jpg.tmp"
    orphan_meta = sess_dir / ".a7csim_tmp_stale.json.tmp"
    orphan_owned.write_bytes(b"stale1")
    orphan_legacy.write_bytes(b"stale2")
    orphan_meta.write_bytes(b"stale3")

    removed = st.cleanup_temp_files()
    assert removed == 3
    assert not orphan_owned.exists()
    assert not orphan_legacy.exists()
    assert not orphan_meta.exists()

    # Preserved files
    assert user_root_tmp.read_bytes() == b"user root tmp"
    assert user_cap_tmp.read_bytes() == b"user cap tmp"
    assert unknown_txt.read_text(encoding="utf-8") == "do not delete"
    assert other_live_tmp.read_bytes() == b"other live session"
    assert in_use_tmp.read_bytes() == b"currently writing"

    # Once released from active set, in-use temp can be cleaned
    st._active_temp_files.discard(in_use_tmp.resolve(strict=False))
    assert st.cleanup_temp_files() == 1
    assert not in_use_tmp.exists()


# ===========================================================================
# II.3 — Atomic Session Transaction & Corrupt JPEG Quarantine (D-09, D-10, C7, C11)
# ===========================================================================
def test_ii3_atomic_transaction_rollback_on_index_save_failure_probe_c11(tmp_path: Path):
    sdir = tmp_path / "samples"
    src = _make_sample(sdir / "SCENE_00.jpg")
    sample = ss.load_sample_readonly(src)

    sess_dir = tmp_path / "sess_tx"
    st = ss.SessionStorage(sess_dir)
    seq_before = st._next_seq

    # Fault at _save_index() after JPEG and meta are replaced
    def _boom():
        raise OSError("simulated crash in _save_index")

    st._save_index = _boom  # type: ignore[method-assign]
    raised = False
    try:
        st.export_capture(
            pixels_u8=np.array(sample.full_rgb_u8),
            sample=sample,
            look_id="stock",
            look_label="STOCK",
            strength_pct=0,
            params={},
            af_x=0.5,
            af_y=0.5,
            af_w=0.1,
            af_h=0.1,
            hist_luma_median=128.0,
        )
    except OSError:
        raised = True

    assert raised is True
    assert len(st.shots) == 0
    assert st._next_seq == seq_before
    # ZERO dangling .jpg, .json, or .tmp files left behind!
    assert list(st.captures_dir.glob("*")) == []

    # Reopen confirms 0 shots and clean state
    st_reopen = ss.SessionStorage(sess_dir)
    assert len(st_reopen.shots) == 0


def test_ii3_corrupt_jpeg_quarantined_with_meta_probe_c7(tmp_path: Path):
    sdir = tmp_path / "samples"
    src = _make_sample(sdir / "SCENE_00.jpg")
    sample = ss.load_sample_readonly(src)
    sess_dir = tmp_path / "sess_q"
    st = ss.SessionStorage(sess_dir)
    rec = st.export_capture(
        pixels_u8=np.array(sample.full_rgb_u8),
        sample=sample,
        look_id="stock",
        look_label="STOCK",
        strength_pct=0,
        params={},
        af_x=0.5,
        af_y=0.5,
        af_w=0.1,
        af_h=0.1,
        hist_luma_median=128.0,
    )

    # Plant corrupt JPEG + matching metadata AND an unknown user file
    bad_jpg = sess_dir / "captures" / "SIM_9998_BAD.jpg"
    bad_meta = sess_dir / "captures" / "SIM_9998_BAD.json"
    bad_jpg.write_bytes(b"\xff\xd8corrupt_truncated")
    bad_meta.write_text(
        json.dumps({**rec.to_dict(), "shot_id": "SIM_9998_BAD", "jpeg_rel": "captures/SIM_9998_BAD.jpg", "meta_rel": "captures/SIM_9998_BAD.json"}),
        encoding="utf-8",
    )
    unknown_jpg = sess_dir / "captures" / "user_unknown.jpg"
    unknown_jpg.write_bytes(b"not a SIM_ file")

    st2 = ss.SessionStorage(sess_dir)
    assert len(st2.shots) == 1
    assert not bad_jpg.exists()
    assert not bad_meta.exists()
    assert (sess_dir / "quarantine" / "SIM_9998_BAD.jpg").is_file()
    assert (sess_dir / "quarantine" / "SIM_9998_BAD.json").is_file()
    # Unknown-source file untouched!
    assert unknown_jpg.is_file() and unknown_jpg.read_bytes() == b"not a SIM_ file"


# ===========================================================================
# II.4 — Strict AF Metadata Validation (D-09, Probe C19)
# ===========================================================================
def test_ii4_invalid_af_rejected_and_displays_no_af_data_probe_c19(tmp_path: Path):
    sdir = tmp_path / "samples"
    src = _make_sample(sdir / "SCENE_00.jpg")
    sm = sm_mod.SimulatorStateMachine(sample_dir=sdir, session_output_dir=tmp_path / "sess_af")
    try:
        # Invalid AF tuples MUST NOT be coerced into valid coordinates
        invalid_cases = [
            (float("nan"), 0.5, 0.1, 0.1),
            (0.5, float("inf"), 0.1, 0.1),
            (0.5, 0.5, float("-inf"), 0.1),
            (-0.1, 0.5, 0.1, 0.1),
            (1.2, 0.5, 0.1, 0.1),
            (0.5, 0.5, 0.0, 0.1),
            (0.5, 0.5, 0.1, -0.05),
            ("bad", 0.5, 0.1, 0.1),
            (True, 0.5, 0.1, 0.1),
        ]
        for ax, ay, aw, ah in invalid_cases:
            assert ss.validate_af_coords(ax, ay, aw, ah) is None
            assert sm.set_af_point(ax, ay, aw, ah) is False

        # Exporting with NaN/Inf AF MUST store None + MISSING (Probe C19)
        rec_nan = sm.storage.export_capture(
            pixels_u8=np.array(sm.current_sample.full_rgb_u8),
            sample=sm.current_sample,
            look_id="stock",
            look_label="STOCK",
            strength_pct=0,
            params={},
            af_x=float("nan"),
            af_y=0.5,
            af_w=float("inf"),
            af_h=0.1,
            hist_luma_median=128.0,
        )
        assert not ss.has_valid_af_frame(rec_nan)
        assert rec_nan.af_x is None and rec_nan.af_y is None and rec_nan.af_w is None and rec_nan.af_h is None
        assert rec_nan.af_source == "MISSING"
        assert ss.resolve_playback_display_af(rec_nan) is None

        # Live View with corrupted AF state renders NO AF DATA and 0 AF boxes
        sm.af_x = float("nan")
        sm.go_to_screen("01")
        texts: list[str] = []
        drawn_boxes: list[object] = []
        orig_text = ImageDraw.ImageDraw.text
        orig_draw_af = lr._draw_af_box
        ImageDraw.ImageDraw.text = lambda s, xy, t, *a, **k: (texts.append(str(t)), orig_text(s, xy, t, *a, **k))[1]
        lr._draw_af_box = lambda *a, **k: (drawn_boxes.append(orig_draw_af(*a, **k)), drawn_boxes[-1])[1]
        try:
            sm.render_frame()
        finally:
            ImageDraw.ImageDraw.text = orig_text
            lr._draw_af_box = orig_draw_af
        assert any("NO AF DATA" in t for t in texts)
        assert len(drawn_boxes) == 0
    finally:
        sm.shutdown()


# ===========================================================================
# IV — State Recovery (HELLO-01, STATE-RECOVERY, STATE-RECOVERY-CORRUPT)
# ===========================================================================
def test_iv_harness_v2_hello_state_recovery_and_corrupt(tmp_path: Path):
    # HELLO-01: state_recovery capability declared
    assert "state_recovery" in pkg.SIMULATOR_CAPABILITIES
    assert "state_recovery" in cp.SimulatorColorPipeline.get_capabilities()
    assert "NOT_REAL_ILCE_7C_BODY" in pkg.STATE_RECOVERY_BOUNDARY_NOTE

    cube_path = _write_valid_cube(tmp_path / "rc2_custom_17.cube", size=17, shift=0.05)

    p1 = cp.SimulatorColorPipeline()
    p2 = cp.SimulatorColorPipeline()
    try:
        # Build non-trivial state with custom LUT + params + history
        p1.reset_all(default_look="stock")
        p1.select_look("clear_v5")
        rec = p1.import_custom_lut(cube_path, display_name="RC2_CUSTOM")
        p1.set_params(rec.look_id, cp.LookParams(strength_pct=85, contrast=15, saturation=-10))

        exported_dict = p1.export_look_state(session_id="sess-rc2-01")
        # Verify all required contract sections
        for sec in (
            "schema_version",
            "offline_recovery_boundary",
            "look_identity",
            "amount",
            "runtime_parameters",
            "lut_provenance",
            "snapshot_consistency",
            "session_compatibility",
            "integrity_validation",
            "error_reporting",
        ):
            assert sec in exported_dict

        # STATE-RECOVERY: export blob -> restore into fresh session p2
        blob_res = p1.export_state_blob_b64(session_id="sess-rc2-01")
        assert blob_res["ok"] is True
        blob_b64 = blob_res["state_blob_b64"]
        digest_before = blob_res["state_digest"]

        restore_res = p2.restore_state_blob_b64(blob_b64)
        assert restore_res["ok"] is True
        assert restore_res["state_digest"] == digest_before
        assert p2.active_look == rec.look_id
        assert p2.get_params(rec.look_id) == p1.get_params(rec.look_id)
        assert p2.compute_state_digest() == digest_before
        assert p2.get_look_history() == p1.get_look_history()

        # Render parity between original and restored session
        probe = np.full((8, 8, 3), 120, dtype=np.uint8)
        out1, ok1, _ = p1.render_for_capture(probe, look_id=p1.active_look, params=p1.get_params())
        out2, ok2, _ = p2.render_for_capture(probe, look_id=p2.active_look, params=p2.get_params())
        assert ok1 and ok2 and np.array_equal(out1, out2)

        # History survives restore: rollback works cleanly!
        rolled, prev_look, code = p2.rollback_look_status()
        assert rolled is True and prev_look == "clear_v5" and code == "OK"

        # STATE-RECOVERY-CORRUPT: truncated, flipped, garbage, empty, tampered
        active_before = p2.active_look
        digest_p2_before = p2.compute_state_digest()

        raw_bytes = base64.b64decode(blob_b64)
        flipped = bytearray(raw_bytes)
        flipped[len(flipped) // 2] ^= 0xFF
        tampered_obj = json.loads(raw_bytes.decode("utf-8"))
        tampered_obj["amount"]["strength_pct"] = 10
        tampered_b64 = base64.b64encode(json.dumps(tampered_obj).encode("utf-8")).decode("ascii")

        corrupt_blobs = [
            "",
            "!!!not-base64!!!",
            base64.b64encode(b"garbage bytes").decode("ascii"),
            base64.b64encode(raw_bytes[: len(raw_bytes) // 2]).decode("ascii"),
            base64.b64encode(bytes(flipped)).decode("ascii"),
            tampered_b64,
        ]
        for bad in corrupt_blobs:
            res = p2.restore_state_blob_b64(bad)
            assert res["ok"] is False
            assert res["error_code"] == "STATE_CORRUPT"
            assert res["error_reporting"]["error_code"] == "STATE_CORRUPT"
            # Current active state MUST be preserved untouched
            assert p2.active_look == active_before
            assert p2.compute_state_digest() == digest_p2_before
    finally:
        p1.shutdown_pool()
        p2.shutdown_pool()


# ===========================================================================
# VI (a)-(i) — P1 LCD & Touch Visual Audit Fixes (D-12, D-14, D2, D7, D8)
# ===========================================================================
def test_vi_coords_gestures_pinch_and_2nd_press_probes_d2_d7_d8():
    coords = idisp.LCDCoordinateSystem()
    land = (0, 0, 639, 426)
    port = (178, 0, 284, 426)

    # Probe D2: norm(1, 1) strictly inside [x0, x0+w-1] x [y0, y0+h-1]
    lx_l, ly_l = coords.norm_to_lcd(1.0, 1.0, land)
    assert lx_l == 638 and ly_l == 27 + 425
    assert coords.is_inside_image_rect(lx_l, ly_l, land) is True
    assert coords.is_inside_image_rect(639, 27 + 426, land) is False

    lx_p, ly_p = coords.norm_to_lcd(1.0, 1.0, port)
    assert lx_p == 178 + 283 and ly_p == 27 + 425
    assert coords.is_inside_image_rect(lx_p, ly_p, port) is True
    assert coords.is_inside_image_rect(178 + 284, 27 + 426, port) is False

    # Probe D7: non-finite & <=0 pinch scales rejected cleanly with finite scale
    rec = idisp.TouchGestureRecognizer()
    for bad_scale in (float("nan"), float("inf"), float("-inf"), 0.0, -2.0, True):
        ev = rec.on_zoom(320, 240, bad_scale)
        assert math.isfinite(ev.scale)
        assert ev.kind == idisp.GestureKind.NONE
        assert ev.cancelled_reason == "invalid_pinch_scale"

    # Probe D8: competing 2nd press mid-gesture does NOT hijack start_xy
    rec2 = idisp.TouchGestureRecognizer()
    rec2.on_press(100, 100, timestamp_ms=0.0)
    rec2.on_press(500, 400, timestamp_ms=10.0)
    rel = rec2.on_release(500, 400, timestamp_ms=60.0)
    assert rel.start_xy == (100, 100)


def test_vi_lcd_visual_af_pixels_look_selector_touch_fn_telemetry_protect_rollback(tmp_path: Path):
    sdir = tmp_path / "samples"
    _make_sample(sdir / "SCENE_00.jpg", (600, 400))
    sm = sm_mod.SimulatorStateMachine(sample_dir=sdir, session_output_dir=tmp_path / "sess_ux")
    try:
        # (i) Empty-history rollback gives explicit ASCII toast feedback
        sm.pipeline.reset_all(default_look="stock")
        sm.rollback_look()
        assert "NO PREVIOUS LOOK" in sm.toast_msg
        assert all(ord(c) < 128 for c in sm.toast_msg)

        # (a) Rendered-pixel verification of AF frame center & green bracket pixels
        assert sm.set_af_point(0.35, 0.40, 0.10, 0.12) is True
        sm.af_locked = True
        sm.go_to_screen("01")
        drawn: list[object] = []
        orig_draw = lr._draw_af_box
        lr._draw_af_box = lambda *a, **k: (drawn.append(orig_draw(*a, **k)), drawn[-1])[1]
        texts_01: list[str] = []
        orig_text = ImageDraw.ImageDraw.text
        ImageDraw.ImageDraw.text = lambda s, xy, t, *a, **k: (texts_01.append(str(t)), orig_text(s, xy, t, *a, **k))[1]
        try:
            frame01, _ = sm.render_frame()
        finally:
            lr._draw_af_box = orig_draw
            ImageDraw.ImageDraw.text = orig_text

        assert frame01.size == (640, 480)
        assert drawn and drawn[0] is not None
        rx0, ry0, rw, rh = sm.last_img_rect
        exp_cx = rx0 + 0.35 * (rw - 1)
        exp_cy = pkg.LV_Y0 + ry0 + 0.40 * (rh - 1)
        box = drawn[0]
        bcx = (box[0] + box[2]) / 2.0
        bcy = (box[1] + box[3]) / 2.0
        assert abs(bcx - exp_cx) <= 1.5 and abs(bcy - exp_cy) <= 1.5
        arr01 = np.asarray(frame01)
        green_px = np.argwhere((arr01[:, :, 1] > 180) & (arr01[:, :, 0] < 110) & (arr01[:, :, 2] < 180))
        in_box = [(int(y), int(x)) for y, x in green_px if box[0] - 2 <= x <= box[2] + 2 and box[1] - 2 <= y <= box[3] + 2]
        assert len(in_box) >= 8

        # (g) Unlabeled mock telemetry is now explicitly labeled SIM in 7-bit ASCII
        assert any("SIM 84%" in t for t in texts_01)
        assert any("SIM SD:" in t for t in texts_01)
        assert any("SIM AWB" in t for t in texts_01)
        assert all(all(ord(c) < 128 for c in t) for t in texts_01)

        # (b) Look selector Screen 02 shows clear ACTIVE + SELECT badges & distinct card rendering
        sm.go_to_screen("02")
        texts_02: list[str] = []
        ImageDraw.ImageDraw.text = lambda s, xy, t, *a, **k: (texts_02.append(str(t)), orig_text(s, xy, t, *a, **k))[1]
        try:
            frame02, _ = sm.render_frame()
        finally:
            ImageDraw.ImageDraw.text = orig_text
        assert frame02.size == (640, 480)
        assert any("ACTIVE" in t for t in texts_02)
        assert any("SELECT" in t for t in texts_02)

        # (c) Touch Fn triggers REAL Fn actions (not just ON/OFF toggle)
        sm.go_to_screen("04")
        sm.render_frame()
        fn_hits = [r for r in sm.last_hit_regions if r.region_id.startswith("fn_action:")]
        assert len(fn_hits) == 4
        # Cycle look via Touch Fn tap
        cycle_r = next(r for r in fn_hits if r.region_id == "fn_action:cycle_look")
        before_look = sm.pipeline.active_look
        res_cycle = sm.handle_lcd_tap((cycle_r.x0 + cycle_r.x1) // 2, (cycle_r.y0 + cycle_r.y1) // 2)
        assert res_cycle == "fn_cycle_look"
        assert sm.pipeline.active_look != before_look
        # Disable Touch Fn -> action blocked cleanly
        sm.touch_enabled["touch_fn"] = False
        assert sm.trigger_touch_fn("open_look") == "touch_fn_disabled"
        sm.touch_enabled["touch_fn"] = True
        assert sm.trigger_touch_fn("open_params") == "fn_open_params" and sm.screen_id == "03"

        # (h) Protect status transparency: PROT OFF -> toggle -> PROT ON in Playback & Delete
        ok_cap, rec_cap, err_cap = sm.full_press_capture(auto_open_playback=True)
        assert ok_cap and rec_cap is not None and err_cap == ""
        texts_06_off: list[str] = []
        ImageDraw.ImageDraw.text = lambda s, xy, t, *a, **k: (texts_06_off.append(str(t)), orig_text(s, xy, t, *a, **k))[1]
        try:
            sm.render_frame()
        finally:
            ImageDraw.ImageDraw.text = orig_text
        assert any("PROT OFF" in t for t in texts_06_off)

        sm.handle_key(idisp.LogicalKey.PROTECT)
        assert "PROT ON" in sm.toast_msg
        texts_06_on: list[str] = []
        ImageDraw.ImageDraw.text = lambda s, xy, t, *a, **k: (texts_06_on.append(str(t)), orig_text(s, xy, t, *a, **k))[1]
        try:
            sm.render_frame()
        finally:
            ImageDraw.ImageDraw.text = orig_text
        assert any("PROT ON" in t for t in texts_06_on)

        # Delete modal also displays PROT ON (LOCKED)
        sm.go_to_screen("07")
        texts_07: list[str] = []
        ImageDraw.ImageDraw.text = lambda s, xy, t, *a, **k: (texts_07.append(str(t)), orig_text(s, xy, t, *a, **k))[1]
        try:
            sm.render_frame()
        finally:
            ImageDraw.ImageDraw.text = orig_text
        assert any("PROT ON (LOCKED)" in t for t in texts_07)
    finally:
        sm.shutdown()
