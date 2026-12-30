"""Pure-Pillow 640x480 (4:3) Sony ILCE-7C LCD renderer (100% English ASCII OSD).

Geometry:
- Canvas: strictly 640x480 (4:3), matching physical 921,600 RGB-dot ILCE-7C LCD 1:1.
- Photo viewport: strictly centered 3:2 photo rect (639x426 for landscape, 284x426 for portrait; zero stretch).
- Top & bottom letterbox bars: 27px each holding compact English ASCII OSD telemetry.
- ALL strings drawn inside the 640x480 LCD canvas are guaranteed pure 7-bit ASCII (ord(ch) < 128).
"""
from __future__ import annotations

from functools import lru_cache
import math
import unicodedata
from typing import Any, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from . import (
    BOT_BAR_H,
    LCD_H,
    LCD_W,
    LOOK_DISPLAY_META,
    LOOK_ORDER,
    LV_H,
    LV_W,
    LV_Y0,
    LV_Y1,
    TOP_BAR_H,
)
from .color_pipeline import (
    DisplayCalibration,
    HistogramStats,
    LookParams,
    apply_monitor_calibration_u8,
    compute_histogram_stats,
)
from .input_dispatch import TouchHitRegion, resolve_aspect_rect
from .session_storage import resolve_playback_display_af, validate_af_coords

# Outdoor-legible Sony Alpha palette
BLACK = (0, 0, 0, 255)
WHITE = (255, 255, 255, 255)
WHITE_SOFT = (232, 234, 237, 255)
GRAY_LIGHT = (196, 200, 206, 255)
GRAY_MID = (145, 150, 158, 255)
AMBER = (255, 159, 10, 255)
AMBER_SOFT = (255, 159, 10, 48)
AMBER_BORDER = (255, 159, 10, 220)
GREEN = (52, 211, 153, 255)
GREEN_SOFT = (52, 211, 153, 46)
RED = (248, 113, 113, 255)
RED_SOFT = (248, 113, 113, 46)
BLUE = (96, 165, 250, 255)
DIVIDER = (255, 255, 255, 62)
DIVIDER_SOFT = (255, 255, 255, 34)

FONT_BOLD = r"C:\Windows\Fonts\segoeuib.ttf"
FONT_SEMI = r"C:\Windows\Fonts\seguisb.ttf"
FONT_REG = r"C:\Windows\Fonts\segoeui.ttf"
FONT_MONO = r"C:\Windows\Fonts\consolab.ttf"

_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}

_DYNAMIC_ASCII_MAP: tuple[tuple[str, str], ...] = (
    ("ĐANG XỬ LÝ ẢNH — Vui lòng chờ...", "PROCESSING IMAGE - Please wait..."),
    ("LỖI GHI FILE", "EXPORT I/O ERROR"),
    ("Chưa xuất JPEG!", "JPEG not written!"),
    ("CHẶN CHỤP: Ảnh nguồn lỗi — KHÔNG xuất JPEG sai!", "CAPTURE BLOCKED: bad source - NO JPEG written!"),
    ("CHẶN XÓA", "DELETE BLOCKED"),
    ("KHÔNG xuất JPEG sai Look", "NO wrong-Look JPEG exported"),
    ("đang bật Protect", "PROTECTED"),
    ("—", "-"),
    ("–", "-"),
    ("·", "|"),
    ("±", "+/-"),
    ("°", " deg"),
    ("→", "->"),
    ("◀", "<"),
    ("▶", ">"),
    ("▲", "^"),
    ("▼", "v"),
    ("…", "..."),
)


def to_ascii_osd(text: str) -> str:
    """Guarantee strict 7-bit English ASCII for any string rendered inside 640x480 LCD.

    Transliterates Vietnamese diacritics (e.g. filenames) cleanly to readable 7-bit ASCII
    after applying known dynamic message translations.
    """
    s = str(text)
    for src, dst in _DYNAMIC_ASCII_MAP:
        if src in s:
            s = s.replace(src, dst)
    s = s.replace("\u0110", "D").replace("\u0111", "d")
    s = unicodedata.normalize("NFKD", s)
    cleaned = "".join(
        ch if 32 <= ord(ch) < 127 else (" " if not unicodedata.combining(ch) else "")
        for ch in s
    )
    return " ".join(cleaned.split())


def _font(path: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    key = (path, max(8, int(size)))
    if key not in _FONT_CACHE:
        try:
            _FONT_CACHE[key] = ImageFont.truetype(path, key[1])
        except OSError:
            _FONT_CACHE[key] = ImageFont.load_default()
    return _FONT_CACHE[key]


def _scrim(alpha_pct: float = 0.78) -> tuple[int, int, int, int]:
    a = max(0, min(255, int(round(alpha_pct * 255))))
    return (10, 10, 12, a)


def _text_size(draw: ImageDraw.ImageDraw, text: str, fnt) -> tuple[int, int]:
    clean = to_ascii_osd(text)
    bbox = draw.textbbox((0, 0), clean, font=fnt)
    return bbox[2] - bbox[0], bbox[3] - bbox[1]


def _draw_text_vc(
    draw: ImageDraw.ImageDraw,
    x: float,
    cy: float,
    text: str,
    fnt,
    fill: tuple,
    anchor_x: str = "l",
    shadow: bool = False,
) -> tuple[int, int]:
    clean = to_ascii_osd(text)
    bbox = draw.textbbox((0, 0), clean, font=fnt)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    if anchor_x == "m":
        tx = x - tw / 2.0 - bbox[0]
    elif anchor_x == "r":
        tx = x - tw - bbox[0]
    else:
        tx = x - bbox[0]
    ty = cy - th / 2.0 - bbox[1]
    if shadow:
        draw.text((tx + 1, ty + 1), clean, font=fnt, fill=(0, 0, 0, 190))
    draw.text((tx, ty), clean, font=fnt, fill=fill)
    return tw, th


def _rrect(
    overlay: Image.Image,
    xy: Tuple[float, float, float, float],
    radius: float,
    fill=None,
    outline=None,
    width: int = 1,
) -> None:
    x0, y0, x1, y1 = xy
    pad = max(2, int(width) + 2)
    px0 = max(0, int(math.floor(x0)) - pad)
    py0 = max(0, int(math.floor(y0)) - pad)
    px1 = min(overlay.width, int(math.ceil(x1)) + pad)
    py1 = min(overlay.height, int(math.ceil(y1)) + pad)
    if px1 <= px0 or py1 <= py0:
        return
    patch = Image.new("RGBA", (px1 - px0, py1 - py0), (0, 0, 0, 0))
    pd = ImageDraw.Draw(patch, "RGBA")
    pd.rounded_rectangle(
        (x0 - px0, y0 - py0, x1 - px0, y1 - py0),
        radius=radius,
        fill=fill,
        outline=outline,
        width=width,
    )
    overlay.alpha_composite(patch, (px0, py0))


def _line(overlay: Image.Image, xy: Tuple[float, float, float, float], fill, width: int = 1) -> None:
    x0, y0, x1, y1 = xy
    pad = max(2, int(width) + 2)
    px0 = max(0, int(math.floor(min(x0, x1))) - pad)
    py0 = max(0, int(math.floor(min(y0, y1))) - pad)
    px1 = min(overlay.width, int(math.ceil(max(x0, x1))) + pad)
    py1 = min(overlay.height, int(math.ceil(max(y0, y1))) + pad)
    if px1 <= px0 or py1 <= py0:
        return
    patch = Image.new("RGBA", (px1 - px0, py1 - py0), (0, 0, 0, 0))
    pd = ImageDraw.Draw(patch, "RGBA")
    pd.line((x0 - px0, y0 - py0, x1 - px0, y1 - py0), fill=fill, width=width)
    overlay.alpha_composite(patch, (px0, py0))


def _ellipse(
    overlay: Image.Image,
    xy: Tuple[float, float, float, float],
    fill=None,
    outline=None,
    width: int = 1,
) -> None:
    x0, y0, x1, y1 = xy
    pad = max(2, int(width) + 2)
    px0 = max(0, int(math.floor(x0)) - pad)
    py0 = max(0, int(math.floor(y0)) - pad)
    px1 = min(overlay.width, int(math.ceil(x1)) + pad)
    py1 = min(overlay.height, int(math.ceil(y1)) + pad)
    if px1 <= px0 or py1 <= py0:
        return
    patch = Image.new("RGBA", (px1 - px0, py1 - py0), (0, 0, 0, 0))
    pd = ImageDraw.Draw(patch, "RGBA")
    pd.ellipse((x0 - px0, y0 - py0, x1 - px0, y1 - py0), fill=fill, outline=outline, width=width)
    overlay.alpha_composite(patch, (px0, py0))


def _ss_icon(size: Tuple[int, int], draw_fn, scale: int = 3) -> Image.Image:
    im = Image.new("RGBA", (size[0] * scale, size[1] * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(im, "RGBA")
    draw_fn(d, size[0] * scale, size[1] * scale, scale)
    return im.resize(size, Image.Resampling.LANCZOS)


@lru_cache(maxsize=32)
def _icon_lock(color=AMBER, w: int = 12, h: int = 14) -> Image.Image:
    def _d(d, sw, sh, s):
        cx = sw / 2
        d.arc((cx - 3.5 * s, 1 * s, cx + 3.5 * s, 8 * s), 180, 360, fill=color, width=int(1.6 * s))
        d.rounded_rectangle((1.5 * s, 5.2 * s, sw - 1.5 * s, sh - 1 * s), radius=1.5 * s, outline=color, width=int(1.6 * s))
        d.ellipse((cx - 1.1 * s, 8 * s, cx + 1.1 * s, 10.2 * s), fill=color)
    return _ss_icon((w, h), _d)


@lru_cache(maxsize=16)
def _icon_shield_lock(color=RED, w: int = 34, h: int = 38) -> Image.Image:
    def _d(d, sw, sh, s):
        cx = sw / 2
        pts = [
            (cx, 2 * s), (sw - 3 * s, 8 * s), (sw - 5 * s, 19 * s),
            (sw - 10 * s, 29 * s), (cx, sh - 2 * s),
            (10 * s, 29 * s), (5 * s, 19 * s), (3 * s, 8 * s),
        ]
        d.polygon(pts, fill=(color[0], color[1], color[2], 45), outline=color, width=2 * s)
        d.arc((cx - 5 * s, 11 * s, cx + 5 * s, 21 * s), 180, 360, fill=color, width=2 * s)
        d.rounded_rectangle((cx - 7 * s, 16 * s, cx + 7 * s, 27 * s), radius=2 * s, fill=color)
        d.ellipse((cx - 1.6 * s, 19 * s, cx + 1.6 * s, 22.2 * s), fill=(24, 16, 18, 255))
    return _ss_icon((w, h), _d)


@lru_cache(maxsize=16)
def _icon_battery(pct: int = 84, w: int = 22, h: int = 12) -> Image.Image:
    def _d(d, sw, sh, s):
        d.rounded_rectangle((1 * s, 1 * s, sw - 3 * s, sh - 1 * s), radius=1.5 * s, outline=WHITE, width=int(1.2 * s))
        d.rectangle((sw - 3 * s, 3.5 * s, sw - 1 * s, sh - 3.5 * s), fill=WHITE)
        col = GREEN if pct >= 50 else (AMBER if pct >= 20 else RED)
        max_w = max(2 * s, (sw - 7 * s))
        fw = max(2 * s, int(max_w * (pct / 100.0)))
        d.rectangle((3 * s, 3 * s, 3 * s + fw, sh - 3 * s), fill=col)
    return _ss_icon((w, h), _d)


def _paste_c(canvas: Image.Image, icon: Image.Image, x: float, cy: float) -> int:
    canvas.alpha_composite(icon, (int(round(x)), int(round(cy - icon.height / 2))))
    return icon.width


def _keycap(
    canvas: Image.Image,
    x: float,
    cy: float,
    label: str,
    *,
    border_col=(255, 255, 255, 140),
    text_col=WHITE,
    bg_col=(26, 26, 30, 238),
    fnt_size: int = 9,
    h: int = 17,
    min_w: int = 22,
) -> int:
    d = ImageDraw.Draw(canvas, "RGBA")
    fnt = _font(FONT_BOLD, fnt_size)
    tw, _ = _text_size(d, label, fnt)
    w = max(min_w, tw + 10)
    _rrect(canvas, (x, cy - h / 2, x + w, cy + h / 2), 4, fill=bg_col, outline=border_col, width=1)
    _draw_text_vc(d, x + w / 2, cy, label, fnt, text_col, anchor_x="m")
    return w


def _embed_photo_in_viewport(photo_rgb_u8: np.ndarray) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """Place photo proportionally inside 3:2 viewport slot (zero stretching)."""
    ph, pw, _ = photo_rgb_u8.shape
    rx0, ry0, rw, rh = resolve_aspect_rect(LV_W, LV_H, pw, ph)
    im = Image.fromarray(photo_rgb_u8, mode="RGB")
    if (pw, ph) != (rw, rh):
        im = im.resize((rw, rh), Image.Resampling.LANCZOS)
    vp = Image.new("RGB", (LV_W, LV_H), (0, 0, 0))
    vp.paste(im, (rx0, ry0))
    return vp, (rx0, ry0, rw, rh)


def _draw_base_chrome(
    vp_rgb: Image.Image,
    *,
    is_playback: bool,
    shutter: str,
    aperture: str,
    ev: str,
    iso: str,
    af_locked: bool,
    mode_tag: str,
    shots_count: int,
    darken_lv: float = 1.0,
) -> Image.Image:
    """Create 640x480 Sony ILCE-7C LCD canvas with top (27px) & bottom (27px) letterbox bars."""
    canvas = Image.new("RGBA", (LCD_W, LCD_H), BLACK)
    lv = vp_rgb
    if darken_lv < 0.999:
        lv = ImageEnhance.Brightness(lv).enhance(darken_lv)
    canvas.paste(lv.convert("RGBA"), (0, LV_Y0))

    _line(canvas, (0, TOP_BAR_H - 1, LCD_W, TOP_BAR_H - 1), (255, 255, 255, 38), 1)
    _line(canvas, (0, LV_Y1, LCD_W, LV_Y1), (255, 255, 255, 38), 1)

    d = ImageDraw.Draw(canvas, "RGBA")
    tcy = TOP_BAR_H / 2.0

    x = 10
    if not is_playback:
        _rrect(canvas, (x, tcy - 8, x + 20, tcy + 8), 3, fill=(255, 255, 255, 28), outline=WHITE, width=1)
        _draw_text_vc(d, x + 10, tcy, "A", _font(FONT_BOLD, 11), WHITE, anchor_x="m")
        x += 26
        _draw_text_vc(d, x, tcy, "RAW+J  3:2", _font(FONT_SEMI, 10), WHITE_SOFT)
        x += 62
        af_col = GREEN if af_locked else WHITE_SOFT
        _rrect(
            canvas, (x, tcy - 7, x + 36, tcy + 7), 3,
            fill=(52, 211, 153, 38 if af_locked else 16),
            outline=af_col, width=1,
        )
        _draw_text_vc(d, x + 18, tcy, "AF-L" if af_locked else "AF-C", _font(FONT_BOLD, 9), af_col, anchor_x="m")
        x += 44
        if af_locked:
            _draw_text_vc(d, x, tcy, "[LOCK]", _font(FONT_BOLD, 9), GREEN)
    else:
        _rrect(canvas, (x, tcy - 8, x + 58, tcy + 8), 3, fill=(255, 255, 255, 24), outline=WHITE, width=1)
        _draw_text_vc(d, x + 29, tcy, "> PLAY", _font(FONT_BOLD, 9), WHITE, anchor_x="m")
        x += 66
        _draw_text_vc(d, x, tcy, "DISK JPEG", _font(FONT_SEMI, 9), GRAY_LIGHT)

    # Center-right honest offline tag
    ft = _font(FONT_BOLD, 8)
    tw, _ = _text_size(d, mode_tag, ft)
    tx0 = LCD_W - 196 - (tw + 12)
    _rrect(canvas, (tx0, tcy - 7, tx0 + tw + 12, tcy + 7), 3, fill=(255, 159, 10, 28), outline=(255, 159, 10, 140), width=1)
    _draw_text_vc(d, tx0 + (tw + 12) / 2, tcy, mode_tag, ft, (255, 200, 96, 255), anchor_x="m")

    # Right cluster: explicitly labeled SIM telemetry (shot count + battery)
    rx = LCD_W - 8
    _draw_text_vc(d, rx, tcy, "SIM 84%", _font(FONT_BOLD, 9), WHITE, anchor_x="r")
    rx -= 46
    batt = _icon_battery(84, 18, 10)
    _paste_c(canvas, batt, rx - batt.width, tcy)
    rx -= batt.width + 8
    _draw_text_vc(d, rx, tcy, f"SIM SD:{shots_count}", _font(FONT_MONO, 9), WHITE_SOFT, anchor_x="r")

    # Bottom exposure strip (27px) - explicitly labeled SIM telemetry
    bcy = LV_Y1 + BOT_BAR_H / 2.0
    _draw_text_vc(d, 10, bcy, "SIM AWB", _font(FONT_BOLD, 9), WHITE_SOFT)
    f_exp = _font(FONT_MONO, 13)
    items = [(shutter, WHITE, 68), (aperture, WHITE, 52), (ev, AMBER if ev != "+/-0.0" else WHITE_SOFT, 58), (iso, WHITE, 76)]
    ex = (LCD_W - sum(s for _, _, s in items)) / 2.0
    for val, col, slot in items:
        _draw_text_vc(d, ex + slot / 2.0, bcy, val, f_exp, col, anchor_x="m")
        ex += slot

    # Mini EV scale right
    sx = LCD_W - 110
    _draw_text_vc(d, sx - 6, bcy, "-2", _font(FONT_REG, 8), GRAY_MID, anchor_x="r")
    for i in range(9):
        tx = sx + i * 10
        th = 7 if i in (0, 4, 8) else 4
        col = AMBER if i == 4 else GRAY_MID
        d.line((tx, bcy - th / 2, tx, bcy + th / 2), fill=col, width=2 if i == 4 else 1)
    _draw_text_vc(d, sx + 86, bcy, "+2", _font(FONT_REG, 8), GRAY_MID)

    return canvas


def _draw_af_box(
    canvas: Image.Image,
    rect_xywh: tuple[int, int, int, int],
    af_x: float,
    af_y: float,
    af_w: float,
    af_h: float,
    *,
    locked: bool,
    label: str = "",
    color_override=None,
) -> tuple[float, float, float, float] | None:
    """Draw corner-bracket AF frame strictly inside rect_xywh; returns canvas (x0, y0, x1, y1) or None if invalid."""
    valid = validate_af_coords(af_x, af_y, af_w, af_h)
    if valid is None:
        return None
    vax, vay, vaw, vah = valid
    rx0, ry0, rw, rh = rect_xywh
    if rw <= 2 or rh <= 2:
        return None
    # Exact pixel center inside [rx0, rx0+rw-1] x [LV_Y0+ry0, LV_Y0+ry0+rh-1]
    cx = rx0 + vax * float(max(1, rw - 1))
    cy = LV_Y0 + ry0 + vay * float(max(1, rh - 1))
    bw = max(18.0, min(rw * 0.45, vaw * rw))
    bh = max(18.0, min(rh * 0.45, vah * rh))

    min_x = float(rx0 + 1)
    max_x = float(rx0 + rw - 2)
    min_y = float(LV_Y0 + ry0 + 1)
    max_y = float(LV_Y0 + ry0 + rh - 2)
    half_w = min(bw / 2.0, cx - min_x, max_x - cx) if (min_x < cx < max_x) else bw / 2.0
    half_h = min(bh / 2.0, cy - min_y, max_y - cy) if (min_y < cy < max_y) else bh / 2.0
    half_w = max(9.0, half_w)
    half_h = max(9.0, half_h)

    x0 = max(min_x, min(max_x - 2.0, cx - half_w))
    y0 = max(min_y, min(max_y - 2.0, cy - half_h))
    x1 = max(x0 + 2.0, min(max_x, cx + half_w))
    y1 = max(y0 + 2.0, min(max_y, cy + half_h))

    col = color_override or (GREEN if locked else (255, 255, 255, 225))
    d = ImageDraw.Draw(canvas, "RGBA")
    arm = max(6.0, min(12.0, min(x1 - x0, y1 - y0) * 0.30))
    w = 2 if locked else 1
    for (px, py, dx, dy) in [(x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)]:
        d.line((px, py, px + dx * arm, py), fill=col, width=w)
        d.line((px, py, px, py + dy * arm), fill=col, width=w)
    # Crisp center target tick so exact mapped focus point is unmistakable on 640x480 LCD
    bcx = (x0 + x1) / 2.0
    bcy = (y0 + y1) / 2.0
    d.line((bcx - 3, bcy, bcx + 3, bcy), fill=col, width=1)
    d.line((bcx, bcy - 3, bcx, bcy + 3), fill=col, width=1)
    if locked:
        d.rectangle((x0 + 2, y0 + 2, x1 - 2, y1 - 2), outline=(52, 211, 153, 120), width=1)
    if label:
        ft = _font(FONT_BOLD, 8)
        tw, _ = _text_size(d, label, ft)
        ly = y0 - 15 if y0 > LV_Y0 + 20 else y1 + 3
        lx = max(4.0, min(LCD_W - tw - 12.0, bcx - (tw + 8) / 2.0))
        _rrect(canvas, (lx, ly, lx + tw + 8, ly + 13), 3, fill=_scrim(0.82), outline=col, width=1)
        _draw_text_vc(d, lx + (tw + 8) / 2.0, ly + 6.5, label, ft, col, anchor_x="m")
    return (x0, y0, x1, y1)


def _draw_histogram_card(
    canvas: Image.Image,
    hist: HistogramStats,
    x0: int,
    y0: int,
    hw: int,
    hh: int,
    *,
    title: str = "RGB / LUMA HIST",
    show_luma: bool = True,
) -> None:
    _rrect(canvas, (x0, y0, x0 + hw, y0 + hh), 8, fill=_scrim(0.86), outline=(255, 255, 255, 92), width=1)
    d = ImageDraw.Draw(canvas, "RGBA")
    _draw_text_vc(d, x0 + 8, y0 + 10, title, _font(FONT_BOLD, 8), WHITE_SOFT)
    lx = x0 + hw - 8
    legend = [("Y", WHITE), ("B", BLUE), ("G", GREEN), ("R", RED)] if show_luma else [("B", BLUE), ("G", GREEN), ("R", RED)]
    for lbl, col in legend:
        lx -= 11
        _draw_text_vc(d, lx + 4, y0 + 10, lbl, _font(FONT_BOLD, 8), col, anchor_x="m")

    gx0, gy0, gx1, gy1 = x0 + 8, y0 + 20, x0 + hw - 8, y0 + hh - 14
    gw, gh = gx1 - gx0, gy1 - gy0
    for frac in (0.25, 0.5, 0.75):
        _line(canvas, (gx0 + gw * frac, gy0, gx0 + gw * frac, gy1), (255, 255, 255, 32), 1)
    _line(canvas, (gx0, gy0 + gh * 0.5, gx1, gy0 + gh * 0.5), (255, 255, 255, 22), 1)

    series = [
        (hist.r_hist, (248, 113, 113, 220), (248, 113, 113, 52)),
        (hist.g_hist, (52, 211, 153, 220), (52, 211, 153, 46)),
        (hist.b_hist, (96, 165, 250, 220), (96, 165, 250, 52)),
    ]
    if show_luma:
        series.append((hist.y_hist, (255, 255, 255, 240), (255, 255, 255, 38)))

    all_vals = np.concatenate([s[0] for s in series])
    peak = float(max(np.percentile(all_vals, 99.0), 1.0))

    layer = Image.new("RGBA", (LCD_W, LCD_H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer, "RGBA")
    bins = max(2, hist.bins)
    for arr, stroke, fill in series:
        pts = [(gx0, gy1)]
        for i, v in enumerate(arr):
            px = gx0 + (i / float(bins - 1)) * gw
            py = gy1 - min(1.0, float(v) / peak) * (gh - 2)
            pts.append((px, py))
        pts.append((gx1, gy1))
        ld.polygon(pts, fill=fill)
        ld.line(pts[1:-1], fill=stroke, width=1)
    canvas.alpha_composite(layer)

    d = ImageDraw.Draw(canvas, "RGBA")
    ay = y0 + hh - 7
    _draw_text_vc(d, gx0, ay, "0", _font(FONT_MONO, 7), GRAY_MID)
    _draw_text_vc(
        d, (gx0 + gx1) / 2, ay,
        f"M:{hist.luma_median:.0f}  H:{hist.clip_hi_pct:.1f}%  S:{hist.clip_lo_pct:.1f}%",
        _font(FONT_SEMI, 7), GRAY_LIGHT, anchor_x="m",
    )
    _draw_text_vc(d, gx1, ay, "255", _font(FONT_MONO, 7), GRAY_MID, anchor_x="r")


def _draw_electronic_level(
    canvas: Image.Image,
    x0: int,
    y0: int,
    lw: int,
    lh: int,
    roll_deg: float,
    pitch_deg: float,
) -> None:
    _rrect(canvas, (x0, y0, x0 + lw, y0 + lh), 8, fill=_scrim(0.86), outline=(255, 255, 255, 92), width=1)
    d = ImageDraw.Draw(canvas, "RGBA")
    is_level = abs(roll_deg) <= 0.5 and abs(pitch_deg) <= 0.5
    col = GREEN if is_level else AMBER

    _draw_text_vc(d, x0 + 8, y0 + 11, "LEVEL GAUGE", _font(FONT_BOLD, 8), GRAY_LIGHT)
    _rrect(canvas, (x0 + lw - 54, y0 + 5, x0 + lw - 7, y0 + 17), 6, fill=(col[0], col[1], col[2], 42), outline=col, width=1)
    _draw_text_vc(d, x0 + lw - 30.5, y0 + 11, "LEVEL" if is_level else "TILT", _font(FONT_BOLD, 7), col, anchor_x="m")

    gx_cx = x0 + lw * 0.43
    gy_cy = y0 + lh * 0.50
    span = 50.0
    _line(canvas, (gx_cx - span - 4, gy_cy, gx_cx + span + 4, gy_cy), (255, 255, 255, 50), 1)
    for frac in (-1.0, -0.5, 0.5, 1.0):
        tx = gx_cx + frac * span
        _line(canvas, (tx, gy_cy - 5, tx, gy_cy + 5), (255, 159, 10, 175), 1)

    rad = math.radians(max(-18.0, min(18.0, roll_deg)))
    wing = 42.0
    gap = 8.0
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    _line(canvas, (gx_cx - wing * cos_a, gy_cy - wing * sin_a, gx_cx - gap * cos_a, gy_cy - gap * sin_a), col, 3)
    _line(canvas, (gx_cx + gap * cos_a, gy_cy + gap * sin_a, gx_cx + wing * cos_a, gy_cy + wing * sin_a), col, 3)
    _ellipse(canvas, (gx_cx - 4, gy_cy - 4, gx_cx + 4, gy_cy + 4), fill=(10, 10, 12, 255), outline=col, width=1)

    px = x0 + lw - 18
    p_span = 16.0
    _line(canvas, (px, gy_cy - p_span, px, gy_cy + p_span), (255, 255, 255, 56), 1)
    _line(canvas, (px - 6, gy_cy, px + 6, gy_cy), GREEN, 1)
    py_mark = gy_cy - max(-10.0, min(10.0, pitch_deg)) / 10.0 * p_span
    _line(canvas, (px - 8, py_mark, px + 8, py_mark), col, 2)

    d = ImageDraw.Draw(canvas, "RGBA")
    _line(canvas, (x0 + 8, y0 + lh - 18, x0 + lw - 8, y0 + lh - 18), DIVIDER_SOFT, 1)
    _draw_text_vc(
        d, x0 + lw / 2, y0 + lh - 9,
        f"ROLL {roll_deg:+.1f} deg  PITCH {pitch_deg:+.1f} deg",
        _font(FONT_MONO, 7), col, anchor_x="m",
    )


def _draw_error_banner(canvas: Image.Image, error_msg: str) -> None:
    if not error_msg:
        return
    clean = to_ascii_osd(error_msg)
    if not clean:
        return
    by0, by1 = LV_Y0 + 6, LV_Y0 + 30
    _rrect(canvas, (10, by0, LCD_W - 10, by1), 6, fill=(105, 18, 18, 240), outline=RED, width=2)
    d = ImageDraw.Draw(canvas, "RGBA")
    txt = clean if len(clean) <= 78 else clean[:75] + "..."
    _draw_text_vc(d, LCD_W / 2, (by0 + by1) / 2, f"[!] {txt}", _font(FONT_BOLD, 10), WHITE, anchor_x="m")


def _draw_toast(canvas: Image.Image, toast_msg: str) -> None:
    if not toast_msg:
        return
    clean = to_ascii_osd(toast_msg)
    if not clean:
        return
    if len(clean) > 68:
        clean = clean[:65] + "..."
    d = ImageDraw.Draw(canvas, "RGBA")
    ft = _font(FONT_BOLD, 10)
    max_tw = LCD_W - 60
    tw, _ = _text_size(d, clean, ft)
    while tw > max_tw and len(clean) > 10:
        clean = clean[:-4].rstrip() + "..."
        tw, _ = _text_size(d, clean, ft)
    pw = min(LCD_W - 36, tw + 24)
    x0 = (LCD_W - pw) / 2
    y0 = LV_Y0 + 36
    _rrect(canvas, (x0, y0, x0 + pw, y0 + 22), 11, fill=_scrim(0.88), outline=AMBER, width=1)
    _draw_text_vc(d, LCD_W / 2, y0 + 11, clean, ft, AMBER, anchor_x="m")


def render_lcd_frame(
    *,
    screen_id: str,
    post_look_rgb_u8: np.ndarray,
    clean_preview_rgb_u8: np.ndarray,
    look_id: str,
    look_badge: str,
    params: LookParams,
    param_index: int,
    selector_index: int,
    selector_thumbs: dict[str, np.ndarray],
    calibration: DisplayCalibration,
    calib_show_before: bool = False,
    touch_enabled: dict[str, bool],
    af_x: float,
    af_y: float,
    af_w: float,
    af_h: float,
    af_locked: bool,
    processing_active: bool,
    processing_detail: str = "",
    roll_deg: float,
    pitch_deg: float,
    shutter: str,
    aperture: str,
    iso: str,
    ev: str,
    shots_count: int,
    hud_opacity_pct: int,
    protect_default_guard: bool,
    startup_look: str,
    settings_row: int,
    playback_record: dict[str, Any] | None,
    playback_index: int,
    playback_zoom_100: bool,
    playback_show_af: bool = True,
    playback_zoom_crop_box: tuple[int, int, int, int],
    playback_full_size: tuple[int, int],
    delete_hold_progress: float,
    error_banner: str,
    toast_msg: str,
    touch_ripple_xy: tuple[float, float] | None,
    device_profile: dict[str, object],
    freeze_summary: str,
) -> tuple[Image.Image, HistogramStats, list[TouchHitRegion], tuple[int, int, int, int]]:
    """Render exact 640x480 RGB LCD image (100% English ASCII OSD), real histogram, hit regions, and image rect."""
    hits: list[TouchHitRegion] = []

    # 1. REAL Histogram computed strictly AFTER Look and BEFORE any OSD overlay (and before monitor-only calib)
    hist_stats = compute_histogram_stats(post_look_rgb_u8, bins=96, source_tag=look_id)

    # 2. Apply MONITOR-ONLY calibration preview ONLY to display pixels (NEVER affects JPEG export!)
    if screen_id == "05":
        if calib_show_before:
            disp_arr = post_look_rgb_u8
        else:
            disp_arr = post_look_rgb_u8.copy()
            cal_arr = apply_monitor_calibration_u8(post_look_rgb_u8, calibration)
            mid = disp_arr.shape[1] // 2
            disp_arr[:, mid:, :] = cal_arr[:, mid:, :]
    elif screen_id in ("01", "01b", "02", "03", "04"):
        disp_arr = apply_monitor_calibration_u8(post_look_rgb_u8, calibration)
    else:
        disp_arr = post_look_rgb_u8

    vp_rgb, img_rect = _embed_photo_in_viewport(disp_arr)
    is_pb = screen_id in ("06", "07")
    darken = 0.28 if screen_id == "07" else (0.24 if screen_id == "08" else 1.0)
    mode_tag = {
        "01": "OFFLINE SIM | DISP 1",
        "01b": "DISP 2 | PRO HUD",
        "02": "OFFLINE SIM | LOOK",
        "03": "OFFLINE SIM | TUNE",
        "04": "OFFLINE SIM | TOUCH",
        "05": "MONITOR-ONLY",
        "06": "PLAYBACK | 100%" if playback_zoom_100 else "PLAYBACK | DISK",
        "07": "TRASH GUARD",
        "08": "FW 2.03: NO-GO",
    }.get(screen_id, "OFFLINE SIM")

    canvas = _draw_base_chrome(
        vp_rgb,
        is_playback=is_pb,
        shutter=str(playback_record.get("shutter", shutter)) if (is_pb and playback_record) else shutter,
        aperture=str(playback_record.get("aperture", aperture)) if (is_pb and playback_record) else aperture,
        ev=str(playback_record.get("ev", ev)) if (is_pb and playback_record) else ev,
        iso=str(playback_record.get("iso", iso)) if (is_pb and playback_record) else iso,
        af_locked=af_locked,
        mode_tag=mode_tag,
        shots_count=shots_count,
        darken_lv=darken,
    )
    d = ImageDraw.Draw(canvas, "RGBA")
    hud_a = max(0.35, min(0.95, hud_opacity_pct / 100.0))

    # ------------------------------------------------------------------
    # Screen 01: Live View DISP 1
    # ------------------------------------------------------------------
    if screen_id == "01":
        pad, blen = 12, 14
        x0, y0, x1, y1 = pad, LV_Y0 + pad, LCD_W - pad, LV_Y1 - pad
        for (cx, cy, dx, dy) in [(x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)]:
            _line(canvas, (cx, cy, cx + dx * blen, cy), (255, 255, 255, 110), 1)
            _line(canvas, (cx, cy, cx, cy + dy * blen), (255, 255, 255, 110), 1)

        fl = _font(FONT_BOLD, 12)
        tw, _ = _text_size(d, look_badge, fl)
        px, py, pw, ph = 14, LV_Y0 + 14, tw + 30, 26
        _rrect(canvas, (px, py, px + pw, py + ph), 13, fill=_scrim(hud_a), outline=(255, 255, 255, 90), width=1)
        _ellipse(canvas, (px + 10, py + 9.5, px + 17, py + 16.5), fill=AMBER if look_id != "stock" else GREEN)
        _draw_text_vc(d, px + 22, py + ph / 2, look_badge, fl, WHITE)
        hits.append(TouchHitRegion("open_selector", px, py, px + pw, py + ph))

        if validate_af_coords(af_x, af_y, af_w, af_h) is not None:
            _draw_af_box(
                canvas, img_rect, af_x, af_y, af_w, af_h,
                locked=af_locked,
                label="AF LOCK" if af_locked else ("Touch AF" if touch_enabled.get("touch_af", True) else ""),
            )
        else:
            _rrect(canvas, (14, LV_Y0 + 46, 122, LV_Y0 + 66), 5, fill=(58, 30, 8, 232), outline=AMBER, width=1)
            _draw_text_vc(d, 68, LV_Y0 + 56, "NO AF DATA", _font(FONT_BOLD, 9), AMBER, anchor_x="m")

        bx1 = LCD_W - 14
        by0 = LV_Y1 - 40
        _rrect(canvas, (bx1 - 92, by0, bx1, by0 + 26), 7, fill=_scrim(hud_a), outline=DIVIDER, width=1)
        kw = _keycap(canvas, bx1 - 86, by0 + 13, "Fn", border_col=AMBER_BORDER, text_col=AMBER, min_w=24, h=17)
        _draw_text_vc(d, bx1 - 86 + kw + 6, by0 + 13, "Look", _font(FONT_SEMI, 10), WHITE_SOFT)
        hits.append(TouchHitRegion("open_selector", bx1 - 92, by0, bx1, by0 + 26))

        _rrect(canvas, (14, by0, 118, by0 + 26), 7, fill=_scrim(hud_a), outline=DIVIDER, width=1)
        kw2 = _keycap(canvas, 20, by0 + 13, "DISP", border_col=AMBER_BORDER, text_col=AMBER, min_w=32, h=17)
        _draw_text_vc(d, 20 + kw2 + 6, by0 + 13, "Pro HUD", _font(FONT_SEMI, 10), WHITE_SOFT)
        hits.append(TouchHitRegion("toggle_disp", 14, by0, 118, by0 + 26))

    # ------------------------------------------------------------------
    # Screen 01b: Live View DISP 2 (Pro HUD)
    # ------------------------------------------------------------------
    elif screen_id == "01b":
        _rrect(canvas, (14, LV_Y0 + 6, LCD_W - 14, LV_Y0 + 24), 5, fill=(24, 18, 6, 224), outline=AMBER_BORDER, width=1)
        _draw_text_vc(
            d, LCD_W / 2, LV_Y0 + 15,
            "OFFLINE SIM ONLY - FW 2.03 Histogram+Level parity NOT verified on body",
            _font(FONT_SEMI, 9), (255, 212, 128, 255), anchor_x="m",
        )

        fl = _font(FONT_BOLD, 14)
        tw, _ = _text_size(d, look_badge, fl)
        px, py, pw, ph = 14, LV_Y0 + 30, tw + 34, 30
        _rrect(canvas, (px, py, px + pw, py + ph), 15, fill=_scrim(0.90), outline=AMBER, width=2)
        _ellipse(canvas, (px + 10, py + 11, px + 18, py + 19), fill=AMBER if look_id != "stock" else GREEN)
        _draw_text_vc(d, px + 24, py + ph / 2, look_badge, fl, WHITE)
        hits.append(TouchHitRegion("open_selector", px, py, px + pw, py + ph))

        _rrect(canvas, (14, py + ph + 6, 130, py + ph + 26), 6, fill=_scrim(0.86), outline=DIVIDER, width=1)
        kw = _keycap(canvas, 18, py + ph + 16, "^ DISP", border_col=AMBER_BORDER, text_col=AMBER, fnt_size=8, min_w=42, h=15)
        _draw_text_vc(d, 18 + kw + 6, py + ph + 16, "DISP 1", _font(FONT_BOLD, 9), WHITE_SOFT)
        hits.append(TouchHitRegion("toggle_disp", 14, py + ph + 6, 130, py + ph + 26))

        if validate_af_coords(af_x, af_y, af_w, af_h) is not None:
            _draw_af_box(
                canvas, img_rect, af_x, af_y, af_w, af_h,
                locked=af_locked,
                label="AF LOCK" if af_locked else "",
            )
        else:
            _rrect(canvas, (14, py + ph + 32, 122, py + ph + 52), 5, fill=(58, 30, 8, 232), outline=AMBER, width=1)
            _draw_text_vc(d, 68, py + ph + 42, "NO AF DATA", _font(FONT_BOLD, 9), AMBER, anchor_x="m")

        _draw_electronic_level(canvas, 14, LV_Y1 - 80, 178, 70, roll_deg, pitch_deg)
        _draw_histogram_card(canvas, hist_stats, LCD_W - 14 - 186, LV_Y1 - 92, 186, 82, title="LIVE HISTOGRAM")

        fn_y0 = LV_Y1 - 92 - 28
        _rrect(canvas, (LCD_W - 14 - 92, fn_y0, LCD_W - 14, fn_y0 + 22), 6, fill=_scrim(0.88), outline=AMBER_BORDER, width=1)
        kw_f = _keycap(canvas, LCD_W - 100, fn_y0 + 11, "Fn", border_col=AMBER, text_col=AMBER, min_w=22, h=15)
        _draw_text_vc(d, LCD_W - 100 + kw_f + 6, fn_y0 + 11, "Look", _font(FONT_BOLD, 10), WHITE)
        hits.append(TouchHitRegion("open_selector", LCD_W - 14 - 92, fn_y0, LCD_W - 14, fn_y0 + 22))

    # ------------------------------------------------------------------
    # Screen 02: Look Selector
    # ------------------------------------------------------------------
    elif screen_id == "02":
        grad = Image.new("RGBA", (LCD_W, 196), (0, 0, 0, 0))
        gd = ImageDraw.Draw(grad, "RGBA")
        for y in range(196):
            t = y / 195.0
            gd.line((0, y, LCD_W, y), fill=(6, 6, 8, int(218 * (t ** 1.15))))
        canvas.alpha_composite(grad, (0, LV_Y1 - 196))

        _rrect(canvas, (14, LV_Y0 + 12, 182, LV_Y0 + 34), 6, fill=_scrim(0.82), outline=DIVIDER, width=1)
        kw = _keycap(canvas, 18, LV_Y0 + 23, "Fn", border_col=AMBER_BORDER, text_col=AMBER, min_w=22, h=15)
        _draw_text_vc(d, 18 + kw + 6, LV_Y0 + 23, "Select Look (3)", _font(FONT_BOLD, 10), WHITE)

        if look_id.startswith("custom:"):
            _rrect(canvas, (192, LV_Y0 + 12, 392, LV_Y0 + 34), 6, fill=_scrim(0.88), outline=GREEN, width=1)
            _draw_text_vc(d, 292, LV_Y0 + 23, f"ACTIVE: {look_badge[:22]}", _font(FONT_BOLD, 9), GREEN, anchor_x="m")

        card_w, card_h, gap = 194, 146, 12
        start_x = (LCD_W - (3 * card_w + 2 * gap)) // 2
        card_y = LV_Y1 - card_h - 30
        for i, lid in enumerate(LOOK_ORDER):
            cx0 = start_x + i * (card_w + gap)
            cx1 = cx0 + card_w
            cy0 = card_y
            cy1 = cy0 + card_h
            selected = i == selector_index
            active = lid == look_id
            outline = AMBER if selected else (GREEN if active else (110, 114, 122, 160))
            _rrect(
                canvas, (cx0, cy0, cx1, cy1), 9,
                fill=(32, 24, 10, 248) if selected else (10, 10, 12, 210),
                outline=outline, width=3 if selected else (2 if active else 1),
            )
            if selected:
                _rrect(canvas, (cx0 + 3, cy0 + 3, cx1 - 3, cy1 - 3), 7, outline=(255, 214, 102, 180), width=1)

            thumb_arr = selector_thumbs.get(lid, clean_preview_rgb_u8)
            tw_i, th_i = card_w - 16, 86
            tim = Image.fromarray(thumb_arr, mode="RGB")
            # Fill card thumbnail cleanly (center-crop to 16:9-ish card box) so Look differences pop
            src_w, src_h = tim.size
            scale = max(tw_i / float(max(1, src_w)), th_i / float(max(1, src_h)))
            nw, nh = max(tw_i, int(round(src_w * scale))), max(th_i, int(round(src_h * scale)))
            resized = tim.resize((nw, nh), Image.Resampling.LANCZOS)
            ox, oy = (nw - tw_i) // 2, (nh - th_i) // 2
            tb = resized.crop((ox, oy, ox + tw_i, oy + th_i))
            canvas.paste(tb.convert("RGBA"), (cx0 + 8, cy0 + 8))
            _rrect(
                canvas, (cx0 + 8, cy0 + 8, cx0 + 8 + tw_i, cy0 + 8 + th_i), 2,
                outline=AMBER if selected else (255, 255, 255, 70), width=2 if selected else 1,
            )

            if active:
                _rrect(canvas, (cx0 + 12, cy0 + 12, cx0 + 74, cy0 + 27), 6, fill=AMBER, outline=BLACK, width=1)
                _draw_text_vc(d, cx0 + 43, cy0 + 19.5, "ACTIVE", _font(FONT_BOLD, 8), BLACK, anchor_x="m")
            if selected:
                _rrect(canvas, (cx1 - 74, cy0 + 12, cx1 - 12, cy0 + 27), 6, fill=(10, 10, 12, 235), outline=AMBER, width=1)
                _draw_text_vc(d, cx1 - 43, cy0 + 19.5, "SELECT", _font(FONT_BOLD, 8), AMBER, anchor_x="m")

            meta = LOOK_DISPLAY_META[lid]
            pct_str = {"stock": "0%", "clear_v5": "75%", "fl_v5": "100%"}[lid]
            _draw_text_vc(d, cx0 + 9, cy0 + 109, f"{meta['short']} ({pct_str})", _font(FONT_BOLD, 12), AMBER if selected else WHITE)
            _draw_text_vc(d, cx0 + 9, cy0 + 129, meta["desc"], _font(FONT_SEMI, 8), WHITE if selected else GRAY_LIGHT)
            hits.append(TouchHitRegion(f"select_look:{lid}", cx0, cy0, cx1, cy1))

        hy = LV_Y1 - 16
        _rrect(canvas, (start_x, hy - 10, LCD_W - start_x, hy + 10), 5, fill=_scrim(0.86), outline=DIVIDER_SOFT, width=1)
        _draw_text_vc(d, start_x + 10, hy, "< / > or Tap: Select  |  OK: Apply  |  C1: Tune", _font(FONT_SEMI, 9), WHITE_SOFT)
        _draw_text_vc(d, LCD_W - start_x - 10, hy, "Half-S1 = Exit", _font(FONT_BOLD, 9), AMBER, anchor_x="r")

    # ------------------------------------------------------------------
    # Screen 03: Look Parameters (Safe Delta Trims + Reset)
    # ------------------------------------------------------------------
    elif screen_id == "03":
        title_txt = (
            f"{look_badge} | Params"
            if look_id.startswith("custom:")
            else f"{LOOK_DISPLAY_META[look_id]['short']} | Params"
        )
        _rrect(canvas, (14, LV_Y0 + 12, 260, LV_Y0 + 34), 11, fill=_scrim(hud_a), outline=DIVIDER, width=1)
        _ellipse(canvas, (23, LV_Y0 + 19.5, 30, LV_Y0 + 26.5), fill=AMBER)
        _draw_text_vc(d, 35, LV_Y0 + 23, title_txt[:28], _font(FONT_BOLD, 10), WHITE)

        px0, px1 = 14, LCD_W - 14
        py1 = LV_Y1 - 10
        py0 = py1 - 134
        _rrect(canvas, (px0, py0, px1, py1), 10, fill=_scrim(0.86), outline=DIVIDER, width=1)

        def_pct = {"stock": 0, "clear_v5": 75, "fl_v5": 100}.get(look_id, 100)
        hy = py0 + 16
        _draw_text_vc(d, px0 + 12, hy, "Strength:", _font(FONT_BOLD, 11), AMBER if param_index == 0 else WHITE_SOFT)
        _draw_text_vc(d, px0 + 76, hy, f"{params.strength_pct}%", _font(FONT_MONO, 14), AMBER if param_index == 0 else WHITE)
        _draw_text_vc(d, px0 + 122, hy, f"Default: {def_pct}%  (CLEAR 75% = LR 100%)", _font(FONT_REG, 8), GRAY_LIGHT)

        bx0, bx1 = px0 + 12, px1 - 12
        by0, by1 = py0 + 29, py0 + 44
        segs, sgap = 20, 3
        sw = (bx1 - bx0 - (segs - 1) * sgap) / segs
        filled = int(round(params.strength_pct / 5.0))
        for i in range(segs):
            sx0 = bx0 + i * (sw + sgap)
            _rrect(canvas, (sx0, by0, sx0 + sw, by1), 2, fill=AMBER if i < filled else (255, 255, 255, 45))
        if def_pct > 0:
            def_i = int(round(def_pct / 5.0))
            dx_mark = bx0 + def_i * (sw + sgap) - sgap / 2
            _line(canvas, (dx_mark, by0 - 3, dx_mark, by1 + 3), WHITE, 2)
        hits.append(TouchHitRegion("param_bar:0", int(bx0), int(by0 - 4), int(bx1), int(by1 + 4)))

        rows = [
            ("Exposure", f"{params.exposure_ev:+.2f} EV", params.exposure_ev, -2.0, 2.0),
            ("Contrast", f"{params.contrast:+d}", float(params.contrast), -50.0, 50.0),
            ("Highlights", f"{params.highlights:+d}", float(params.highlights), -50.0, 50.0),
            ("Shadows", f"{params.shadows:+d}", float(params.shadows), -50.0, 50.0),
            ("Saturation", f"{params.saturation:+d}", float(params.saturation), -50.0, 50.0),
        ]
        col_w = (bx1 - bx0) / 5.0
        for idx, (lbl, val_txt, val, vmin, vmax) in enumerate(rows, start=1):
            rx0 = bx0 + (idx - 1) * col_w + 2
            rx1 = bx0 + idx * col_w - 2
            ry0, ry1 = py0 + 52, py0 + 100
            active = idx == param_index
            _rrect(
                canvas, (rx0, ry0, rx1, ry1), 6,
                fill=(255, 159, 10, 38) if active else (255, 255, 255, 16),
                outline=AMBER if active else DIVIDER_SOFT, width=2 if active else 1,
            )
            _draw_text_vc(d, (rx0 + rx1) / 2, ry0 + 13, lbl, _font(FONT_BOLD, 9), AMBER if active else GRAY_LIGHT, anchor_x="m")
            _draw_text_vc(d, (rx0 + rx1) / 2, ry0 + 29, val_txt, _font(FONT_MONO, 10), WHITE, anchor_x="m")
            tx0, tx1, ty = rx0 + 10, rx1 - 10, ry0 + 41
            _line(canvas, (tx0, ty, tx1, ty), (255, 255, 255, 50), 3)
            mid = (tx0 + tx1) / 2
            frac = (val - vmin) / (vmax - vmin)
            kx = tx0 + frac * (tx1 - tx0)
            _line(canvas, (mid, ty, kx, ty), AMBER if active else WHITE_SOFT, 3)
            hits.append(TouchHitRegion(f"select_param:{idx}", int(rx0), int(ry0), int(rx1), int(ry1)))

        _line(canvas, (px0 + 10, py1 - 24, px1 - 10, py1 - 24), DIVIDER_SOFT, 1)
        _draw_text_vc(d, px0 + 12, py1 - 12, "Up/Down: Item  |  Left/Right: Adjust  |  C1: Reset Default", _font(FONT_SEMI, 9), WHITE_SOFT)
        _draw_text_vc(d, px1 - 12, py1 - 12, "OK = Save | S1 = Exit", _font(FONT_BOLD, 9), AMBER, anchor_x="r")
        hits.append(TouchHitRegion("reset_look_params", px1 - 210, py1 - 24, px1 - 130, py1))

    # ------------------------------------------------------------------
    # Screen 04: Touch Control
    # ------------------------------------------------------------------
    elif screen_id == "04":
        _rrect(canvas, (LCD_W / 2 - 96, LV_Y0 + 10, LCD_W / 2 + 96, LV_Y0 + 32), 11, fill=_scrim(0.80), outline=DIVIDER, width=1)
        _draw_text_vc(d, LCD_W / 2, LV_Y0 + 21, 'LCD Touch 3.0" (4:3)', _font(FONT_BOLD, 10), WHITE, anchor_x="m")

        if validate_af_coords(af_x, af_y, af_w, af_h) is not None:
            if touch_ripple_xy is not None:
                rx0, ry0, rw, rh = img_rect
                tx = rx0 + max(0.0, min(1.0, touch_ripple_xy[0])) * float(max(1, rw - 1))
                ty = LV_Y0 + ry0 + max(0.0, min(1.0, touch_ripple_xy[1])) * float(max(1, rh - 1))
                for rad, alpha in [(26, 110), (17, 190)]:
                    _ellipse(canvas, (tx - rad, ty - rad, tx + rad, ty + rad), outline=(255, 255, 255, alpha), width=1)
            _draw_af_box(
                canvas, img_rect, af_x, af_y, af_w, af_h,
                locked=True,
                label=f"AF ({af_x:.2f},{af_y:.2f})",
                color_override=GREEN,
            )
        else:
            _rrect(canvas, (14, LV_Y0 + 42, 122, LV_Y0 + 62), 5, fill=(58, 30, 8, 232), outline=AMBER, width=1)
            _draw_text_vc(d, 68, LV_Y0 + 52, "NO AF DATA", _font(FONT_BOLD, 9), AMBER, anchor_x="m")

        pills = [
            ("toggle_touch:touch_menu", 12, LV_Y0 + 78, 132, 48, "Touch Menu", touch_enabled.get("touch_menu", True), AMBER),
            ("toggle_touch:touch_fn", 12, LV_Y0 + 136, 132, 48, "Touch Fn", touch_enabled.get("touch_fn", True), AMBER),
            ("toggle_touch:touch_playback", LCD_W - 144, LV_Y0 + 78, 132, 48, "Touch Play", touch_enabled.get("touch_playback", True), AMBER),
            ("toggle_touch:touch_af", LCD_W - 144, LV_Y0 + 136, 132, 48, "Touch AF", touch_enabled.get("touch_af", True), GREEN),
        ]
        for rid, x0, y0, pw, ph, title, on, col in pills:
            pcol = col if on else GRAY_MID
            _rrect(canvas, (x0, y0, x0 + pw, y0 + ph), 9, fill=_scrim(0.84), outline=pcol, width=2 if on else 1)
            _draw_text_vc(d, x0 + 12, y0 + 15, title, _font(FONT_BOLD, 10), WHITE)
            st = "ON" if on else "OFF"
            _rrect(canvas, (x0 + 12, y0 + 26, x0 + 62, y0 + 42), 5, fill=(pcol[0], pcol[1], pcol[2], 48), outline=pcol, width=1)
            _draw_text_vc(d, x0 + 37, y0 + 34, st, _font(FONT_BOLD, 9), pcol, anchor_x="m")
            hits.append(TouchHitRegion(rid, x0, y0, x0 + pw, y0 + ph))

        # Real Touch Fn Quick-Control actions bar (not just ON/OFF toggle)
        fn_on = touch_enabled.get("touch_fn", True)
        fn_y0, fn_y1 = LV_Y1 - 66, LV_Y1 - 36
        fn_actions = [
            ("fn_action:open_look", "Fn: Look Menu"),
            ("fn_action:cycle_look", "Fn: Cycle Look"),
            ("fn_action:open_params", "Fn: Tune Params"),
            ("fn_action:rollback", "Fn: Rollback"),
        ]
        fn_gap = 8
        fn_w = (LCD_W - 28 - 3 * fn_gap) // 4
        for idx, (frid, flbl) in enumerate(fn_actions):
            fx0 = 14 + idx * (fn_w + fn_gap)
            fx1 = fx0 + fn_w
            fcol = AMBER if fn_on else GRAY_MID
            _rrect(canvas, (fx0, fn_y0, fx1, fn_y1), 6, fill=_scrim(0.88), outline=fcol, width=1 if not fn_on else 2)
            _draw_text_vc(d, (fx0 + fx1) / 2, (fn_y0 + fn_y1) / 2, flbl, _font(FONT_BOLD, 9), WHITE if fn_on else GRAY_MID, anchor_x="m")
            hits.append(TouchHitRegion(frid, fx0, fn_y0, fx1, fn_y1))

        _rrect(canvas, (14, LV_Y1 - 30, LCD_W - 14, LV_Y1 - 8), 6, fill=_scrim(0.84), outline=DIVIDER_SOFT, width=1)
        _draw_text_vc(d, 24, LV_Y1 - 19, "Tap 3:2 photo for AF | Fn bar triggers Look/Params/Rollback", _font(FONT_SEMI, 9), WHITE_SOFT)
        _draw_text_vc(d, LCD_W - 24, LV_Y1 - 19, "OK = Done", _font(FONT_BOLD, 9), AMBER, anchor_x="r")

    # ------------------------------------------------------------------
    # Screen 05: Display Calibration (ID14: MONITOR-ONLY + Contrast + B/A + Reset)
    # ------------------------------------------------------------------
    elif screen_id == "05":
        mid = LCD_W // 2
        if not calib_show_before:
            _line(canvas, (mid, LV_Y0, mid, LV_Y1 - 122), WHITE, 2)
            _rrect(canvas, (mid - 16, LV_Y0 + 138, mid + 16, LV_Y0 + 160), 11, fill=_scrim(0.88), outline=WHITE, width=1)
            _draw_text_vc(d, mid, LV_Y0 + 149, "< >", _font(FONT_BOLD, 9), WHITE, anchor_x="m")

        _rrect(canvas, (14, LV_Y0 + 10, 128, LV_Y0 + 30), 5, fill=_scrim(0.84), outline=DIVIDER if not calib_show_before else GREEN, width=1)
        _draw_text_vc(
            d, 71, LV_Y0 + 20,
            "BEFORE (NEUTRAL)" if calib_show_before else "LCD ORIGINAL",
            _font(FONT_BOLD, 8), GREEN if calib_show_before else WHITE, anchor_x="m",
        )

        # Before/After toggle pill
        _rrect(canvas, (136, LV_Y0 + 10, 232, LV_Y0 + 30), 5, fill=_scrim(0.86), outline=GREEN if calib_show_before else WHITE_SOFT, width=1)
        _draw_text_vc(d, 184, LV_Y0 + 20, "SHOW AFTER" if calib_show_before else "BEFORE/AFTER", _font(FONT_BOLD, 8), WHITE, anchor_x="m")
        hits.append(TouchHitRegion("calib_toggle_ba", 136, LV_Y0 + 10, 232, LV_Y0 + 30))

        # Reset button
        _rrect(canvas, (LCD_W - 252, LV_Y0 + 10, LCD_W - 196, LV_Y0 + 30), 5, fill=_scrim(0.86), outline=RED, width=1)
        _draw_text_vc(d, LCD_W - 224, LV_Y0 + 20, "RESET", _font(FONT_BOLD, 8), RED, anchor_x="m")
        hits.append(TouchHitRegion("calib_reset", LCD_W - 252, LV_Y0 + 10, LCD_W - 196, LV_Y0 + 30))

        # Mode preset pill (Standard / Sunny Weather)
        _rrect(canvas, (LCD_W - 188, LV_Y0 + 10, LCD_W - 14, LV_Y0 + 30), 5, fill=_scrim(0.84), outline=AMBER, width=1)
        _draw_text_vc(d, LCD_W - 101, LV_Y0 + 20, f"Preset: {calibration.mode}", _font(FONT_BOLD, 9), AMBER, anchor_x="m")
        hits.append(TouchHitRegion("toggle_calib_mode", LCD_W - 188, LV_Y0 + 10, LCD_W - 14, LV_Y0 + 30))

        # Neutral gray rail
        rail_y0, rail_y1 = LV_Y0 + 36, LV_Y0 + 50
        for gi, gv in enumerate([0, 32, 64, 96, 128, 160, 192, 224, 255]):
            gx0 = 18 + gi * 22
            d.rectangle((gx0, rail_y0, gx0 + 20, rail_y1), fill=(gv, gv, gv, 235), outline=(255, 255, 255, 60))

        # Prominent MONITOR-ONLY badge
        _rrect(canvas, (86, LV_Y1 - 122, LCD_W - 86, LV_Y1 - 98), 6, fill=(38, 22, 4, 238), outline=AMBER, width=1)
        _draw_text_vc(
            d, LCD_W / 2, LV_Y1 - 110,
            "[!] MONITOR-ONLY: Display preview only - JPEG/RAW pixels UNCHANGED",
            _font(FONT_BOLD, 9), AMBER, anchor_x="m",
        )

        px0, px1 = 14, LCD_W - 14
        py0, py1 = LV_Y1 - 92, LV_Y1 - 8
        _rrect(canvas, (px0, py0, px1, py1), 9, fill=_scrim(0.88), outline=DIVIDER, width=1)

        sliders = [
            ("Temp", f"{calibration.temp:+d}", calibration.temp, AMBER),
            ("Tint", f"{calibration.tint:+d}", calibration.tint, (232, 121, 249, 255)),
            ("Contrast", f"{calibration.contrast:+d}", calibration.contrast, BLUE),
            ("Bright", f"{calibration.brightness:+d}", calibration.brightness, WHITE),
        ]
        cw = (px1 - px0 - 16) / 4.0
        for i, (lbl, vtxt, val, col) in enumerate(sliders):
            sx0 = px0 + 8 + i * cw
            tx0, tx1 = sx0 + 10, sx0 + cw - 10
            active = i == param_index % 4
            if active:
                _rrect(canvas, (sx0 + 2, py0 + 5, sx0 + cw - 2, py1 - 24), 6, fill=(255, 159, 10, 28), outline=AMBER, width=1)
            _draw_text_vc(d, tx0, py0 + 18, lbl, _font(FONT_BOLD, 10), AMBER if active else WHITE_SOFT)
            _draw_text_vc(d, tx1, py0 + 18, vtxt, _font(FONT_MONO, 10), col, anchor_x="r")
            ty = py0 + 38
            _line(canvas, (tx0, ty, tx1, ty), (255, 255, 255, 65), 3)
            mid_s = (tx0 + tx1) / 2.0
            kx = tx0 + ((val + 5) / 10.0) * (tx1 - tx0)
            _line(canvas, (mid_s, ty, kx, ty), col, 4)
            _ellipse(canvas, (kx - 5, ty - 5, kx + 5, ty + 5), fill=BLACK, outline=col, width=2)
            hits.append(TouchHitRegion(f"calib_select:{i}", int(sx0), int(py0 + 4), int(sx0 + cw), int(py1 - 24)))

        _line(canvas, (px0 + 10, py1 - 20, px1 - 10, py1 - 20), DIVIDER_SOFT, 1)
        _draw_text_vc(
            d, px0 + 12, py1 - 10,
            "Up/Down: Axis | Left/Right: Adjust | L: Before/After | OK: Sunny | C1: Reset",
            _font(FONT_SEMI, 8), WHITE_SOFT,
        )

    # ------------------------------------------------------------------
    # Screen 06: Playback & AF Frame (ID15: strict real AF / NO AF DATA + EXIF 1/6/8 + pan/zoom)
    # ------------------------------------------------------------------
    elif screen_id == "06":
        if playback_record is None:
            _rrect(canvas, (130, LV_Y0 + 150, LCD_W - 130, LV_Y0 + 250), 12, fill=_scrim(0.86), outline=DIVIDER, width=1)
            _draw_text_vc(d, LCD_W / 2, LV_Y0 + 188, "NO SIMULATED CAPTURE YET", _font(FONT_BOLD, 13), WHITE, anchor_x="m")
            _draw_text_vc(d, LCD_W / 2, LV_Y0 + 216, "Press Half-Press -> Full-Press (key S) to capture", _font(FONT_REG, 10), GRAY_LIGHT, anchor_x="m")
        else:
            rec = playback_record
            disp_af = resolve_playback_display_af(rec)
            has_af = disp_af is not None

            if not has_af:
                # NEVER draw a fake AF box when metadata is missing/null
                _rrect(canvas, (12, LV_Y0 + 38, 122, LV_Y0 + 58), 5, fill=(58, 30, 8, 232), outline=AMBER, width=1)
                _draw_text_vc(d, 67, LV_Y0 + 48, "NO AF DATA", _font(FONT_BOLD, 9), AMBER, anchor_x="m")
            elif playback_show_af:
                afx, afy, afw, afh = disp_af
                if not playback_zoom_100:
                    _draw_af_box(canvas, img_rect, afx, afy, afw, afh, locked=True, label="SIM AF")
                else:
                    fw, fh = playback_full_size
                    zx0, zy0, zx1, zy1 = playback_zoom_crop_box
                    zw, zh = max(1, zx1 - zx0), max(1, zy1 - zy0)
                    afx_px = afx * fw
                    afy_px = afy * fh
                    afw_px = afw * fw
                    afh_px = afh * fh
                    ox = (LV_W - zw) // 2
                    oy = (LV_H - zh) // 2
                    vx = (afx_px - zx0 + ox) / float(LV_W)
                    vy = (afy_px - zy0 + oy) / float(LV_H)
                    if 0.0 <= vx <= 1.0 and 0.0 <= vy <= 1.0:
                        _draw_af_box(
                            canvas, (0, 0, LV_W, LV_H),
                            vx, vy,
                            min(0.45, afw_px / float(LV_W)),
                            min(0.45, afh_px / float(LV_H)),
                            locked=True, label="1:1 SIM AF",
                        )

            if playback_zoom_100:
                fw, fh = playback_full_size
                zx0, zy0, zx1, zy1 = playback_zoom_crop_box
                mw, mh = 66, 44
                mx0, my0 = LCD_W - 14 - mw, LV_Y0 + 36
                _rrect(canvas, (mx0, my0, mx0 + mw, my0 + mh), 4, fill=_scrim(0.84), outline=WHITE_SOFT, width=1)
                bx0 = mx0 + (zx0 / max(1, fw)) * mw
                by0 = my0 + (zy0 / max(1, fh)) * mh
                bx1 = mx0 + (zx1 / max(1, fw)) * mw
                by1 = my0 + (zy1 / max(1, fh)) * mh
                d = ImageDraw.Draw(canvas, "RGBA")
                d.rectangle((bx0, by0, bx1, by1), outline=AMBER, width=2)
                _draw_text_vc(d, mx0 + mw / 2, my0 + mh + 7, "100% 1:1", _font(FONT_BOLD, 7), AMBER, anchor_x="m")

            _rrect(canvas, (12, LV_Y0 + 8, LCD_W - 12, LV_Y0 + 32), 6, fill=_scrim(0.82), outline=DIVIDER, width=1)
            info = f"{rec.get('shot_id', 'SIM_SHOT')}  |  {rec.get('look_label', 'STOCK')}"
            if len(info) > 46:
                info = info[:43] + "..."
            _draw_text_vc(d, 20, LV_Y0 + 20, info, _font(FONT_BOLD, 10), WHITE)
            is_prot_pb = bool(rec.get("protected", False))
            if is_prot_pb:
                _rrect(canvas, (LCD_W - 148, LV_Y0 + 11, LCD_W - 64, LV_Y0 + 29), 4, fill=AMBER_SOFT, outline=AMBER, width=1)
                _paste_c(canvas, _icon_lock(AMBER, 10, 12), LCD_W - 143, LV_Y0 + 20)
                _draw_text_vc(d, LCD_W - 101, LV_Y0 + 20, "PROT ON", _font(FONT_BOLD, 8), AMBER, anchor_x="m")
            else:
                _rrect(canvas, (LCD_W - 148, LV_Y0 + 11, LCD_W - 64, LV_Y0 + 29), 4, fill=(255, 255, 255, 18), outline=GRAY_MID, width=1)
                _draw_text_vc(d, LCD_W - 106, LV_Y0 + 20, "PROT OFF", _font(FONT_BOLD, 8), GRAY_LIGHT, anchor_x="m")
            _draw_text_vc(d, LCD_W - 20, LV_Y0 + 20, f"{playback_index + 1}/{shots_count}", _font(FONT_MONO, 10), WHITE_SOFT, anchor_x="r")

            if not playback_zoom_100:
                _draw_histogram_card(canvas, hist_stats, LCD_W - 12 - 148, LV_Y1 - 104, 148, 66, title="DISK RGB", show_luma=False)

            bar_y0, bar_y1 = LV_Y1 - 32, LV_Y1 - 8
            _rrect(canvas, (12, bar_y0, LCD_W - 12, bar_y1), 6, fill=_scrim(0.86), outline=DIVIDER, width=1)
            bcy = (bar_y0 + bar_y1) / 2
            lbl_z = "Exit Zoom" if playback_zoom_100 else "Zoom 100%"
            kw_z = _keycap(canvas, 20, bcy, "C1", border_col=GREEN, text_col=GREEN, min_w=24, h=16)
            _draw_text_vc(d, 20 + kw_z + 5, bcy, lbl_z, _font(FONT_BOLD, 9), WHITE)
            hits.append(TouchHitRegion("pb_toggle_zoom", 16, bar_y0, 128, bar_y1))

            kw_n = _keycap(canvas, 136, bcy, "< / >", min_w=32, h=16)
            _draw_text_vc(d, 136 + kw_n + 5, bcy, "Pan" if playback_zoom_100 else "Prev/Next", _font(FONT_SEMI, 9), WHITE_SOFT)

            # AF toggle pill
            af_lbl = "AF:ON" if (has_af and playback_show_af) else ("AF:OFF" if has_af else "NO AF")
            af_col = GREEN if (has_af and playback_show_af) else (GRAY_MID if has_af else AMBER)
            _rrect(canvas, (324, bar_y0 + 3, 404, bar_y1 - 3), 5, fill=_scrim(0.84), outline=af_col, width=1)
            _draw_text_vc(d, 364, bcy, af_lbl, _font(FONT_BOLD, 8), af_col, anchor_x="m")
            hits.append(TouchHitRegion("pb_toggle_af", 324, bar_y0, 404, bar_y1))

            p_on = bool(rec.get("protected", False))
            _rrect(canvas, (414, bar_y0 + 3, 526, bar_y1 - 3), 5, fill=AMBER_SOFT if p_on else (255, 255, 255, 18), outline=AMBER if p_on else DIVIDER, width=1)
            _paste_c(canvas, _icon_lock(AMBER if p_on else GRAY_LIGHT, 10, 12), 424, bcy)
            _draw_text_vc(d, 476, bcy, "Unlock" if p_on else "Protect", _font(FONT_BOLD, 9), AMBER if p_on else WHITE_SOFT, anchor_x="m")
            hits.append(TouchHitRegion("pb_toggle_protect", 414, bar_y0, 526, bar_y1))

            _rrect(canvas, (536, bar_y0 + 3, LCD_W - 18, bar_y1 - 3), 5, fill=RED_SOFT, outline=RED, width=1)
            _draw_text_vc(d, 578, bcy, "[T] Del", _font(FONT_BOLD, 9), RED, anchor_x="m")
            hits.append(TouchHitRegion("pb_open_trash", 536, bar_y0, LCD_W - 18, bar_y1))

    # ------------------------------------------------------------------
    # Screen 07: Trash / Protect Guard Modal
    # ------------------------------------------------------------------
    elif screen_id == "07":
        is_prot = bool(playback_record.get("protected", False)) if playback_record else False
        shot_name = str(playback_record.get("shot_id", "N/A"))[:32] if playback_record else "N/A"
        mw, mh = 468, 252
        mx0, my0 = (LCD_W - mw) // 2, LV_Y0 + (LV_H - mh) // 2
        mx1, my1 = mx0 + mw, my0 + mh

        _rrect(canvas, (mx0, my0, mx1, my1), 12, fill=_scrim(0.95), outline=RED, width=2)
        _rrect(canvas, (mx0 + 2, my0 + 2, mx1 - 2, my0 + 7), 3, fill=RED)
        sh = _icon_shield_lock(RED, 34, 38)
        _paste_c(canvas, sh, LCD_W / 2 - sh.width / 2, my0 + 38)

        d = ImageDraw.Draw(canvas, "RGBA")
        _draw_text_vc(d, LCD_W / 2, my0 + 74, "DELETE PROTECTION", _font(FONT_BOLD, 19), WHITE, anchor_x="m")
        prot_badge = "PROT ON (LOCKED)" if is_prot else "PROT OFF (UNLOCKED)"
        p_col = AMBER if is_prot else GRAY_LIGHT
        _rrect(canvas, (mx1 - 134, my0 + 14, mx1 - 12, my0 + 32), 5, fill=AMBER_SOFT if is_prot else (255, 255, 255, 20), outline=p_col, width=1)
        _draw_text_vc(d, mx1 - 73, my0 + 23, prot_badge, _font(FONT_BOLD, 8), p_col, anchor_x="m")
        if is_prot:
            _draw_text_vc(d, LCD_W / 2, my0 + 102, f"{shot_name} IS PROTECTED - DELETE BLOCKED!", _font(FONT_BOLD, 12), RED, anchor_x="m")
            _draw_text_vc(d, LCD_W / 2, my0 + 124, "Unlock Protect [L] before deleting simulated capture.", _font(FONT_REG, 10), GRAY_LIGHT, anchor_x="m")
        else:
            _draw_text_vc(d, LCD_W / 2, my0 + 102, f"Delete simulated capture {shot_name}?", _font(FONT_BOLD, 12), AMBER, anchor_x="m")
            _draw_text_vc(d, LCD_W / 2, my0 + 124, "Deletes inside session_output/ ONLY. Source files untouched!", _font(FONT_REG, 10), GRAY_LIGHT, anchor_x="m")

        bw, bh, gap = 196, 54, 24
        bl = LCD_W // 2 - gap // 2 - bw
        br = LCD_W // 2 + gap // 2
        by0 = my0 + 148

        if is_prot:
            _rrect(canvas, (bl, by0, bl + bw, by0 + bh), 8, fill=(40, 22, 22, 210), outline=(140, 80, 80, 180), width=1)
            _draw_text_vc(d, bl + bw / 2, by0 + 20, "DELETE BLOCKED", _font(FONT_BOLD, 11), (180, 120, 120, 255), anchor_x="m")
            _draw_text_vc(d, bl + bw / 2, by0 + 38, "Press [L] to unlock", _font(FONT_SEMI, 9), GRAY_MID, anchor_x="m")
        else:
            _rrect(canvas, (bl, by0, bl + bw, by0 + bh), 8, fill=(58, 18, 20, 220), outline=RED, width=2)
            _draw_text_vc(d, bl + bw / 2, by0 + 20, "Confirm Delete (T / Hold 1.5s)", _font(FONT_BOLD, 10), RED, anchor_x="m")
            ptx0, ptx1 = bl + 14, bl + bw - 14
            _rrect(canvas, (ptx0, by0 + 35, ptx1, by0 + 44), 4, fill=(255, 255, 255, 38))
            prog = max(0.08, min(1.0, delete_hold_progress))
            _rrect(canvas, (ptx0, by0 + 35, ptx0 + (ptx1 - ptx0) * prog, by0 + 44), 4, fill=RED)
            hits.append(TouchHitRegion("trash_confirm_delete", bl, by0, bl + bw, by0 + bh))

        _rrect(canvas, (br, by0, br + bw, by0 + bh), 8, fill=AMBER, outline=WHITE, width=2)
        _draw_text_vc(d, br + bw / 2, by0 + bh / 2, "Cancel (Default)", _font(FONT_BOLD, 13), BLACK, anchor_x="m")
        hits.append(TouchHitRegion("trash_cancel", br, by0, br + bw, by0 + bh))

        _line(canvas, (mx0 + 16, my1 - 30, mx1 - 16, my1 - 30), DIVIDER_SOFT, 1)
        _draw_text_vc(d, mx0 + 18, my1 - 15, "Half-S1 / ESC = Cancel & keep shot safe", _font(FONT_SEMI, 9), WHITE_SOFT)
        _draw_text_vc(d, mx1 - 18, my1 - 15, "GUARD ACTIVE" if is_prot else "2-STEP GUARD", _font(FONT_BOLD, 8), RED if is_prot else AMBER, anchor_x="r")

    # ------------------------------------------------------------------
    # Screen 08: Settings & Safe-Default Reset + FW Governance Block
    # ------------------------------------------------------------------
    elif screen_id == "08":
        mx0, my0, mx1, my1 = 14, LV_Y0 + 10, LCD_W - 14, LV_Y1 - 10
        _rrect(canvas, (mx0, my0, mx1, my1), 10, fill=_scrim(0.90), outline=DIVIDER, width=1)

        cx0, cx1 = mx0 + 16, mx1 - 16
        _draw_text_vc(d, cx0, my0 + 20, "SETTINGS & SAFE-DEFAULT RESET", _font(FONT_BOLD, 13), WHITE)
        _rrect(canvas, (cx1 - 170, my0 + 10, cx1, my0 + 30), 5, fill=(92, 18, 18, 220), outline=RED, width=1)
        _draw_text_vc(d, cx1 - 85, my0 + 20, "REAL CAMERA: NO-GO", _font(FONT_BOLD, 8), RED, anchor_x="m")
        _line(canvas, (cx0, my0 + 36, cx1, my0 + 36), DIVIDER, 1)

        sl_label = LOOK_DISPLAY_META.get(startup_look, LOOK_DISPLAY_META["stock"])["short"]
        rows = [
            ("1", "Simulation Load Mode", "RAM-only (Safe)", "ram"),
            ("2", "Startup Default Look", f"< {sl_label} >", "look"),
            ("3", "Default Protect New Shots", "ON" if protect_default_guard else "OFF", "toggle"),
            ("4", "HUD Overlay Opacity", f"{hud_opacity_pct}%", "bar"),
            ("5", "Safe-Default Reset", "Reset All -> STOCK", "reset"),
        ]
        ry0 = my0 + 46
        row_h, row_gap = 50, 6
        for i, (num, label, val, kind) in enumerate(rows):
            y0 = ry0 + i * (row_h + row_gap)
            y1 = y0 + row_h
            cy = (y0 + y1) / 2
            active = i == settings_row
            _rrect(
                canvas, (cx0, y0, cx1, y1), 7,
                fill=(255, 159, 10, 38) if active else ((52, 18, 18, 165) if kind == "reset" else (255, 255, 255, 14)),
                outline=AMBER if active else (RED if kind == "reset" else DIVIDER_SOFT),
                width=2 if active else 1,
            )
            _rrect(canvas, (cx0 + 10, cy - 10, cx0 + 30, cy + 10), 5, fill=AMBER if active else (255, 255, 255, 28))
            _draw_text_vc(d, cx0 + 20, cy, num, _font(FONT_MONO, 10), BLACK if active else GRAY_LIGHT, anchor_x="m")
            _draw_text_vc(d, cx0 + 42, cy, label, _font(FONT_BOLD, 12), WHITE)

            vcol = GREEN if kind == "ram" else (RED if kind == "reset" else AMBER)
            _rrect(canvas, (cx1 - 186, cy - 12, cx1 - 12, cy + 12), 6, fill=(vcol[0], vcol[1], vcol[2], 38), outline=vcol, width=1)
            _draw_text_vc(d, cx1 - 99, cy, val, _font(FONT_BOLD, 10), vcol, anchor_x="m")
            hits.append(TouchHitRegion(f"settings_row:{i}", cx0, y0, cx1, y1))

        gov_y0 = ry0 + 5 * (row_h + row_gap) + 6
        _rrect(canvas, (cx0, gov_y0, cx1, my1 - 30), 6, fill=(14, 16, 22, 230), outline=DIVIDER, width=1)
        gov_line1 = f"Device: {device_profile['model']} FW {device_profile['fw_version']} | Freeze: {freeze_summary} | isp_sync_gate={device_profile['isp_sync_gate']}"
        gov_line2 = "OFFLINE SIMULATOR ONLY | COLOR FREEZE: ACTIVE | FW: FROZEN | REAL CAMERA: NO-GO"
        _draw_text_vc(d, cx0 + 10, gov_y0 + 13, gov_line1, _font(FONT_MONO, 8), WHITE_SOFT)
        _draw_text_vc(d, cx0 + 10, gov_y0 + 27, gov_line2, _font(FONT_BOLD, 8), AMBER)

        _draw_text_vc(d, cx0, my1 - 14, "Up/Down: Row  |  Left/Right: Change  |  OK: Apply  |  MENU/ESC: Back", _font(FONT_SEMI, 9), WHITE_SOFT)

    if processing_active:
        _rrect(canvas, (LCD_W / 2 - 148, LV_Y0 + 178, LCD_W / 2 + 148, LV_Y0 + 244), 10, fill=_scrim(0.93), outline=AMBER, width=2)
        d = ImageDraw.Draw(canvas, "RGBA")
        _draw_text_vc(d, LCD_W / 2, LV_Y0 + 196, "PROCESSING & WRITING JPEG...", _font(FONT_BOLD, 12), AMBER, anchor_x="m")
        sub_txt = processing_detail if processing_detail else "Saving into session_output/"
        _draw_text_vc(d, LCD_W / 2, LV_Y0 + 215, sub_txt, _font(FONT_SEMI, 9), WHITE, anchor_x="m")
        _draw_text_vc(d, LCD_W / 2, LV_Y0 + 232, "Switching Look now does NOT alter active capture", _font(FONT_REG, 8), GRAY_LIGHT, anchor_x="m")

    _draw_error_banner(canvas, error_banner)
    _draw_toast(canvas, toast_msg)

    final_rgb = canvas.convert("RGB")
    assert final_rgb.size == (LCD_W, LCD_H)
    return final_rgb, hist_stats, hits, img_rect
