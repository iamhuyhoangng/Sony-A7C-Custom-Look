"""RC2.1 Section IV — Minor Corrections Verification (ID18 CSV 10-col & AF Ground-Truth).

1. Verifies HOANG_A7C_DEC29_PRODUCT_RC21/04_18_FEATURE_READINESS.csv has exact
   10 columns on ALL 19 lines (header + ID01..ID18, including ID18) via csv.reader.
2. Verifies AF Frame position in lcd_renderer.py using known synthetic ground-truth
   coordinates (0.35, 0.42) and (0.65, 0.28) — asserts rendered AF box center matches
   the synthetic marker pixel coordinates on 640x480 LCD within <= 1.0 px (no eye guessing).
3. Verifies AF OSD clearly labels simulated AF ("SIM AF" / "1:1 SIM AF").
"""
from __future__ import annotations

import csv
import importlib
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
import pytest

SIM_ROOT = Path(__file__).resolve().parent
REPO_ROOT = SIM_ROOT.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

lr = importlib.import_module("04_LCD_SIMULATOR.lcd_renderer")


def _make_synthetic_marker_image(
    width: int, height: int, norm_x: float, norm_y: float
) -> Image.Image:
    """Create a dark synthetic image with a crisp bright magenta marker at (norm_x, norm_y)."""
    img = Image.new("RGB", (width, height), (12, 16, 22))
    d = ImageDraw.Draw(img)
    px = int(round(norm_x * (width - 1)))
    py = int(round(norm_y * (height - 1)))
    # Crisp 3x3 bright magenta marker at exact ground-truth pixel
    d.rectangle((px - 1, py - 1, px + 1, py + 1), fill=(255, 0, 255))
    return img


def _find_marker_centroid(canvas_rgb: np.ndarray) -> tuple[float, float]:
    """Locate the bright magenta synthetic marker (R>200, G<60, B>200) on 640x480 LCD."""
    mask = (
        (canvas_rgb[:, :, 0] > 200)
        & (canvas_rgb[:, :, 1] < 80)
        & (canvas_rgb[:, :, 2] > 200)
    )
    ys, xs = np.where(mask)
    assert len(xs) > 0, "synthetic ground-truth marker not found on rendered 640x480 LCD"
    return float(xs.mean()), float(ys.mean())


@pytest.mark.parametrize(
    "norm_x,norm_y",
    [
        (0.35, 0.42),
        (0.65, 0.28),
    ],
)
def test_af_frame_ground_truth_pixel_alignment_within_1px(norm_x: float, norm_y: float):
    """Rendered AF box center must match synthetic ground-truth marker within <= 1.0 px."""
    img = _make_synthetic_marker_image(600, 400, norm_x, norm_y)
    arr_u8 = np.asarray(img, dtype=np.uint8)

    # 1. Embed synthetic marker image into LCD live-view viewport via real renderer helper
    vp_img, img_rect = lr._embed_photo_in_viewport(arr_u8)
    canvas_base = Image.new("RGBA", (lr.LCD_W, lr.LCD_H), (0, 0, 0, 255))
    canvas_base.paste(vp_img, (0, lr.LV_Y0))

    # Measure ground-truth marker centroid directly from the pasted 640x480 LCD pixels
    gt_cx, gt_cy = _find_marker_centroid(np.asarray(canvas_base.convert("RGB")))

    # 2. Render AF box on top using _draw_af_box and check exact center vs ground-truth marker
    box = lr._draw_af_box(
        canvas_base,
        img_rect,
        norm_x,
        norm_y,
        0.10,
        0.10,
        locked=True,
        label="SIM AF",
    )
    assert box is not None
    x0, y0, x1, y1 = box
    af_cx = (x0 + x1) / 2.0
    af_cy = (y0 + y1) / 2.0

    err_x = abs(af_cx - gt_cx)
    err_y = abs(af_cy - gt_cy)
    assert err_x <= 1.0, f"AF box X center {af_cx:.2f} deviates from marker {gt_cx:.2f} by {err_x:.2f} px"
    assert err_y <= 1.0, f"AF box Y center {af_cy:.2f} deviates from marker {gt_cy:.2f} by {err_y:.2f} px"

    # 3. Also verify end-to-end Screen 06 render_lcd_frame places green SIM AF center tick on marker
    cp = importlib.import_module("04_LCD_SIMULATOR.color_pipeline")
    rec = {
        "shot_id": "SIM_GT_0001",
        "jpeg_path": "SIM_GT_0001.jpg",
        "meta_path": "SIM_GT_0001.json",
        "created_at": "2026-12-29T00:00:00Z",
        "look_id": "clear_v5",
        "look_name": "HOANG CLEAR v5",
        "strength_pct": 100,
        "protected": False,
        "af_x": norm_x,
        "af_y": norm_y,
        "af_w": 0.10,
        "af_h": 0.10,
        "af_coord_space": "display",
        "exif_orientation": 1,
        "width": 600,
        "height": 400,
    }
    lcd_out, _, _, out_rect = lr.render_lcd_frame(
        screen_id="06",
        post_look_rgb_u8=arr_u8,
        clean_preview_rgb_u8=arr_u8,
        look_id="clear_v5",
        look_badge="CL5",
        params=cp.LookParams(),
        param_index=0,
        selector_index=0,
        selector_thumbs={},
        calibration=cp.DisplayCalibration(),
        calib_show_before=False,
        touch_enabled={"menu": True, "touch_fn": True, "playback": True},
        af_x=norm_x,
        af_y=norm_y,
        af_w=0.10,
        af_h=0.10,
        af_locked=True,
        processing_active=False,
        roll_deg=0.0,
        pitch_deg=0.0,
        shutter="1/250",
        aperture="F2.8",
        iso="ISO 100",
        ev="+0.0",
        shots_count=1,
        hud_opacity_pct=85,
        protect_default_guard=False,
        startup_look="clear_v5",
        settings_row=0,
        playback_record=rec,
        playback_index=0,
        playback_zoom_100=False,
        playback_show_af=True,
        playback_zoom_crop_box=(0, 0, 600, 400),
        playback_full_size=(600, 400),
        delete_hold_progress=0.0,
        error_banner="",
        toast_msg="",
        touch_ripple_xy=None,
        device_profile={"model": "Sony A7C (SIM)"},
        freeze_summary="COLOR FREEZE ACTIVE",
    )
    assert lcd_out.size == (640, 480)
    assert out_rect == img_rect
    arr = np.asarray(lcd_out.convert("RGB"))
    # At (round(af_cx), round(af_cy)) the green SIM AF center crosshair pixel must be drawn
    px_c = arr[int(round(af_cy)), int(round(af_cx))]
    assert px_c[1] > 180 and px_c[1] > px_c[0], (
        f"Expected green SIM AF center tick at ({af_cx:.1f}, {af_cy:.1f}), got RGB={px_c.tolist()}"
    )


def test_af_osd_explicitly_labels_simulated_af():
    """AF OSD in lcd_renderer.py must clearly label simulated AF ('SIM AF')."""
    src = (SIM_ROOT / "lcd_renderer.py").read_text(encoding="utf-8")
    assert 'label="SIM AF"' in src
    assert 'label="1:1 SIM AF"' in src


def test_readiness_csv_rc21_all_19_rows_exact_10_columns():
    """ID18 CSV fix: header + all 18 rows (ID01..ID18) must parse to exact 10 columns."""
    csv_path = REPO_ROOT / "HOANG_A7C_DEC29_PRODUCT_RC21" / "04_18_FEATURE_READINESS.csv"
    if not csv_path.is_file():
        pytest.skip("RC2.1 readiness CSV not generated yet")
    with open(csv_path, "r", encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    assert len(rows) == 19, f"Expected 19 rows (header + 18 features), got {len(rows)}"
    for idx, row in enumerate(rows, start=1):
        assert len(row) == 10, f"Line {idx} ({row[0] if row else '?'}) has {len(row)} cols != 10"
    ids = [r[0] for r in rows[1:]]
    assert ids == [f"ID{i:02d}" for i in range(1, 19)]
