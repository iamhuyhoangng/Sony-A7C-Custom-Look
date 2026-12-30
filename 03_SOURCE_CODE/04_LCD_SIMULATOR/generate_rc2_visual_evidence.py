#!/usr/bin/env python3
"""Generate RC2 fresh 640x480 LCD screenshots (sRGB ICC + 7-bit ASCII OSD)
and BT.709/sRGB-tagged walkthrough MP4 directly from RC2 04_LCD_SIMULATOR.
"""
from __future__ import annotations

import importlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageCms, ImageDraw

SIM_DIR = Path(__file__).resolve().parent
REPO_ROOT = SIM_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

cp = importlib.import_module("04_LCD_SIMULATOR.color_pipeline")
idisp = importlib.import_module("04_LCD_SIMULATOR.input_dispatch")
sm_mod = importlib.import_module("04_LCD_SIMULATOR.simulator_state")
soak_rc1 = importlib.import_module("04_LCD_SIMULATOR.stress_soak_rc1")

RC2_DIR = REPO_ROOT / "HOANG_A7C_DEC29_PRODUCT_RC2"
SCREENSHOTS_DIR = RC2_DIR / "screenshots"
MEDIA_DIR = RC2_DIR / "media"
EVIDENCE_DIR = RC2_DIR / "evidence"
VIDEO_MP4_PATH = MEDIA_DIR / "rc2_live_lcd_walkthrough.mp4"
REPORT_JSON_PATH = EVIDENCE_DIR / "rc2_visual_evidence_report.json"

SAMPLE_DIR = soak_rc1.SAMPLE_DIR
SAMPLE_24MP = soak_rc1.SAMPLE_24MP


def _find_ffmpeg() -> str | None:
    found = shutil.which("ffmpeg")
    if found:
        return found
    winget = Path.home() / "AppData/Local/Microsoft/WinGet/Packages"
    if winget.is_dir():
        for p in winget.rglob("ffmpeg.exe"):
            return str(p)
    return None


def _render_and_verify_ascii(sm: Any) -> tuple[Image.Image, list[str]]:
    non_ascii: list[str] = []
    orig_text = ImageDraw.ImageDraw.text

    def _checked_text(self: Any, xy: Any, text: Any, *args: Any, **kwargs: Any) -> Any:
        s = str(text)
        if any(ord(c) >= 128 for c in s):
            non_ascii.append(s)
        return orig_text(self, xy, text, *args, **kwargs)

    ImageDraw.ImageDraw.text = _checked_text  # type: ignore[assignment]
    try:
        img, _ = sm.render_frame()
    finally:
        ImageDraw.ImageDraw.text = orig_text  # type: ignore[assignment]
    return img, non_ascii


def _verify_png(path: Path) -> tuple[bool, str]:
    try:
        with Image.open(path) as im:
            if im.size != (640, 480):
                return False, f"expected 640x480, got {im.size}"
            if "icc_profile" not in im.info or not im.info["icc_profile"]:
                return False, "missing sRGB ICC profile"
        return True, "ok"
    except Exception as exc:
        return False, str(exc)


def generate_screenshots(tmp_root: Path) -> dict[str, Any]:
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    icc_bytes = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    sess_dir = tmp_root / "rc2_shots_session"
    sm = sm_mod.SimulatorStateMachine(
        sample_dir=SAMPLE_DIR, session_output_dir=sess_dir, repo_root=REPO_ROOT
    )
    saved: list[dict[str, Any]] = []

    def _capture(filename: str) -> None:
        img, non_ascii = _render_and_verify_ascii(sm)
        assert not non_ascii, f"Non-ASCII OSD in {filename}: {non_ascii}"
        out_path = SCREENSHOTS_DIR / filename
        img.save(out_path, format="PNG", icc_profile=icc_bytes)
        ok, err = _verify_png(out_path)
        assert ok, f"PNG verify failed for {filename}: {err}"
        saved.append(
            {
                "filename": filename,
                "size": "640x480",
                "bytes": out_path.stat().st_size,
                "srgb_icc": True,
                "ascii_osd_verified": True,
            }
        )

    try:
        sm.load_sample_path(SAMPLE_24MP)
        sm.select_look_now("clear_v5")

        # 01_disp1_live.png (aligned AF box + SIM telemetry labels)
        sm.go_to_screen("01")
        sm.af_x, sm.af_y, sm.af_locked = 0.50, 0.44, True
        sm.toast_msg = ""
        sm.error_banner = ""
        _capture("01_disp1_live.png")

        # 01b_disp2_hist_level.png
        sm.go_to_screen("01b")
        sm.roll_deg = 1.2
        sm.pitch_deg = -0.4
        _capture("01b_disp2_hist_level.png")
        sm.roll_deg = 0.0
        sm.pitch_deg = 0.0

        # 02_quick_look_selector.png (RC2 high-contrast ACTIVE/SELECT cards)
        sm.go_to_screen("02")
        _capture("02_quick_look_selector.png")

        # 03_params_custom_lut.png
        synth_cube = soak_rc1.create_synthetic_cube_lut(
            tmp_root / "rc2_synth_warm17.cube", size=17, title="RC2 SYNTH WARM"
        )
        ok_lut, rec_lut, msg_lut = sm.import_custom_lut_file(
            synth_cube, display_name="RC2 SYNTH 17", activate=True
        )
        assert ok_lut and rec_lut is not None, f"Custom LUT import failed: {msg_lut}"
        sm.go_to_screen("03")
        sm.param_index = 0
        _capture("03_params_custom_lut.png")

        sm.select_look_now("clear_v5")

        # 04_touch_control.png (RC2 4-button Touch Fn action bar + toggles)
        sm.go_to_screen("04")
        sm.touch_ripple_xy = (0.58, 0.42)
        _capture("04_touch_control.png")
        sm.touch_ripple_xy = None

        # 05_display_cal_after.png & 05b_display_cal_before.png
        sm.go_to_screen("05")
        sm.calibration = cp.DisplayCalibration(
            temp=2, tint=-1, contrast=1, brightness=1, mode="Standard"
        )
        sm.calib_show_before = False
        _capture("05_display_cal_after.png")

        sm.calib_show_before = True
        _capture("05b_display_cal_before.png")
        sm.reset_calibration()

        # 06_playback_af_frame.png (PROT OFF badge + AF frame)
        sm.go_to_screen("01")
        sm.af_x, sm.af_y = 0.52, 0.42
        ok_cap, rec_af, err_cap = sm.full_press_capture(auto_open_playback=True)
        assert ok_cap and rec_af is not None, f"Capture failed: {err_cap}"
        sm.playback_show_af = True
        sm.toast_msg = ""
        _capture("06_playback_af_frame.png")

        # 06b_playback_no_af_data.png (NO AF DATA badge)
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
        _capture("06b_playback_no_af_data.png")

        # 07_protect_delete_guard.png (PROT ON (LOCKED) + Delete blocked)
        sm.enter_playback(0)
        if not sm.storage.shots[0].protected:
            sm.storage.toggle_protect(0)
        sm.go_to_screen("07")
        sm.handle_key(idisp.LogicalKey.TRASH)
        _capture("07_protect_delete_guard.png")

        # 08_settings_governance.png
        sm.error_banner = ""
        sm.go_to_screen("08")
        sm.settings_row = 1
        _capture("08_settings_governance.png")
    finally:
        sm.shutdown()

    return {
        "count": len(saved),
        "all_verified_640x480_srgb_ascii": True,
        "files": saved,
    }


def generate_walkthrough_video(tmp_root: Path) -> dict[str, Any]:
    ffmpeg_bin = _find_ffmpeg()
    if not ffmpeg_bin:
        return {"video_status": "SKIPPED_NO_FFMPEG_INSTALLED"}

    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    fps = 15
    sess_dir = tmp_root / "rc2_video_session"
    sm = sm_mod.SimulatorStateMachine(
        sample_dir=SAMPLE_DIR, session_output_dir=sess_dir, repo_root=REPO_ROOT
    )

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
        "-colorspace", "bt709",
        "-color_primaries", "bt709",
        "-color_trc", "iec61966-2-1",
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
        img, non_ascii = _render_and_verify_ascii(sm)
        assert not non_ascii, f"Non-ASCII OSD in video frame: {non_ascii}"
        raw_rgb = img.convert("RGB").tobytes()
        assert proc.stdin is not None
        for _ in range(n):
            proc.stdin.write(raw_rgb)
            total_frames += 1

    try:
        sm.load_sample_path(SAMPLE_24MP)
        sm.go_to_screen("01")
        # Show empty-history rollback toast cleanly before switching looks
        sm.rollback_look()
        _emit(1.2)

        sm.select_look_now("clear_v5")
        sm.toast_msg = ""
        _emit(1.2)

        # DISP2 Histogram + Level
        sm.handle_key(idisp.LogicalKey.DISP)
        sm.roll_deg = 1.0
        _emit(1.2)
        sm.roll_deg = 0.0

        # Quick Look Selector
        sm.handle_key(idisp.LogicalKey.FN)
        _emit(1.0)
        sm.handle_key(idisp.LogicalKey.RIGHT)
        _emit(1.0)
        sm.handle_key(idisp.LogicalKey.OK)
        _emit(0.8)

        # Custom LUT + Params
        synth_cube = soak_rc1.create_synthetic_cube_lut(
            tmp_root / "video_rc2_synth17.cube", size=17, title="RC2 SYNTH 17"
        )
        ok_lut, _, _ = sm.import_custom_lut_file(
            synth_cube, display_name="RC2 SYNTH 17", activate=True
        )
        assert ok_lut
        sm.handle_key(idisp.LogicalKey.C1)
        _emit(1.0)
        sm.handle_key(idisp.LogicalKey.RIGHT)
        _emit(0.8)
        sm.handle_key(idisp.LogicalKey.OK)

        # Touch Control + Touch Fn action bar
        sm.select_look_now("clear_v5")
        sm.go_to_screen("04")
        _emit(1.0)
        sm.trigger_touch_fn("cycle_look")
        _emit(1.0)
        sm.handle_key(idisp.LogicalKey.OK)

        # Capture -> Playback (PROT OFF -> PROT ON) -> Delete Guard
        ok_cap, _, err_cap = sm.full_press_capture(auto_open_playback=True)
        assert ok_cap, err_cap
        _emit(1.2)
        sm.handle_key(idisp.LogicalKey.PROTECT)
        _emit(1.2)
        sm.go_to_screen("07")
        sm.handle_key(idisp.LogicalKey.TRASH)
        _emit(1.2)

        # Settings & Governance
        sm.go_to_screen("08")
        _emit(1.2)
    finally:
        sm.shutdown()
        if proc.stdin is not None:
            proc.stdin.close()
        _, stderr_bytes = proc.communicate(timeout=60)

    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({proc.returncode}): {stderr_bytes.decode('utf-8', errors='replace')}")

    return {
        "video_status": "GENERATED",
        "path": str(VIDEO_MP4_PATH.relative_to(REPO_ROOT)).replace("\\", "/"),
        "bytes": VIDEO_MP4_PATH.stat().st_size,
        "frames": total_frames,
        "fps": fps,
        "duration_s": round(total_frames / fps, 3),
        "color_tags": "bt709/iec61966-2-1",
    }


def main() -> int:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="rc2_vis_") as td:
        tmp_root = Path(td)
        shots = generate_screenshots(tmp_root)
        video = generate_walkthrough_video(tmp_root)
    report = {"screenshots": shots, "video": video}
    REPORT_JSON_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
