#!/usr/bin/env python3
"""Phase 22B — Native Sony ILCE-7C FW 2.03 Color Matching Optimizer (Level B Offline Simulation).

STRICT GOVERNANCE & SAFETY INVARIANTS:
- OFFLINE R&D: ACTIVE | COMMUNITY RESEARCH: ACTIVE | COLOR DESIGN FREEZE: ACTIVE
- FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0
- Strictly read-only on source OOC JPEGs, frozen/ assets, and tools/.
- ZERO modifications to frozen/, tools/, tests/, 04..07 dirs, client photos, or git state.
- ZERO claim of genuine Sony in-camera BIONZ X DSP output: ALL simulated recipes and renders
  are strictly labeled CANDIDATE / LEVEL_B_OFFLINE_SIMULATION.

Outputs written strictly inside:
  08_PHASE22_NATIVE_MATCHING/antigravity/
"""
from __future__ import annotations

import hashlib
import json
import math
import struct
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

# ---------------------------------------------------------------------------
# Paths & Governance Constants
# ---------------------------------------------------------------------------
OUT_DIR = Path(__file__).resolve().parent
RENDERS_DIR = OUT_DIR / "renders"
REPO_ROOT = OUT_DIR.parents[1]
PROJECT_ROOT = REPO_ROOT.parents[1]
OOC_DIR = PROJECT_ROOT / "work" / "PHASE17B_RAW_ACCEPTANCE" / "ooc_jpegs"
MANIFEST_PATH = PROJECT_ROOT / "work" / "PHASE17B_RAW_ACCEPTANCE" / "part1_dataset_manifest.json"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.hoang_dual_look_engine import HOANGDualLookEngine  # noqa: E402
from tools.phase9_color_science import (  # noqa: E402
    ciede2000_np,
    linear_srgb_to_oklab_np,
    linear_to_srgb_np,
    oklab_to_linear_srgb_gamut_safe,
    raised_cos_hue_window,
    smootherstep,
    srgb_to_cielab_np,
    srgb_to_linear_np,
)

EVIDENCE_TIER = "LEVEL_B_OFFLINE_SIMULATION"
GOVERNANCE_BANNER = (
    "CANDIDATE — LEVEL B OFFLINE SIMULATION (NOT IN-CAMERA JPEG) | "
    "REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0"
)

# Strict Tuning vs Hold-out Split (Hold-out NEVER touched during optimization!)
TUNING_IDS: tuple[str, ...] = ("S01", "S02", "S03", "S05", "S06")
HOLDOUT_IDS: tuple[str, ...] = ("S04", "S07", "S08")
ALL_SCENE_IDS: tuple[str, ...] = ("S01", "S02", "S03", "S04", "S05", "S06", "S07", "S08")

# Official Sony ILCE-7C FW 2.03 Discrete Menu Space (verified via helpguide.sony.net)
VALID_STYLES: tuple[str, ...] = ("Standard", "Portrait", "Neutral", "Clear", "Light", "Vivid", "Deep")
ALL_OFFICIAL_ILCE7C_STYLES: tuple[str, ...] = (
    "Standard", "Vivid", "Neutral", "Clear", "Deep", "Light", "Portrait",
    "Landscape", "Sunset", "Night Scene", "Autumn leaves", "B/W", "Sepia",
)
VALID_CONTRAST: tuple[int, ...] = (-3, -2, -1, 0, 1, 2, 3)
VALID_SATURATION: tuple[int, ...] = (-3, -2, -1, 0, 1, 2, 3)
VALID_SHARPNESS: tuple[int, ...] = (-3, -2, -1, 0, 1, 2, 3)
# ExifTool sign convention: AB > 0 = Amber, AB < 0 = Blue (step 0.5, range -7.0..+7.0, 29 steps)
# GM > 0 = Magenta, GM < 0 = Green (step 0.25, range -7.0..+7.0, 57 steps)
VALID_AB: tuple[float, ...] = tuple(round(-7.0 + 0.5 * i, 2) for i in range(29))
VALID_GM: tuple[float, ...] = tuple(round(-7.0 + 0.25 * i, 2) for i in range(57))
VALID_DRO: tuple[str, ...] = ("Off", "Auto", "Lv1", "Lv2", "Lv3", "Lv4", "Lv5")

# JPEG Engine defaults from app/__init__.py (NO double attenuation)
CLEAR_TARGET_STRENGTH = 0.75
FL_TARGET_STRENGTH = 1.00

# Evaluation resolutions
OPT_LONG_EDGE = 160      # Stage 1-3 fast optimization proxy (tuning scenes only, ~17k px/scene, stride=2 -> ~4.2k px)
EVAL_LONG_EDGE = 900     # Final high-res quantitative evaluation across all 8 scenes (full stride=1)
RENDER_PANEL_WIDTH = 460 # 4-column comparison PNG panel width (1890px total width)


# ---------------------------------------------------------------------------
# Recipe & Scene Data Models
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class CameraRecipe:
    style: str
    contrast: int
    saturation: int
    sharpness: int
    wb_ab: float   # +Amber / -Blue (0.5 menu step)
    wb_gm: float   # +Magenta / -Green (0.25 menu step)
    dro: str       # "Off" | "Auto" | "Lv1".."Lv5"

    def ab_label(self) -> str:
        if abs(self.wb_ab) < 1e-6:
            return "0"
        prefix = "A" if self.wb_ab > 0 else "B"
        val = abs(self.wb_ab)
        return f"{prefix}{int(val)}" if abs(val - round(val)) < 1e-6 else f"{prefix}{val:g}"

    def gm_label(self) -> str:
        if abs(self.wb_gm) < 1e-6:
            return "0"
        prefix = "M" if self.wb_gm > 0 else "G"
        val = abs(self.wb_gm)
        return f"{prefix}{int(val)}" if abs(val - round(val)) < 1e-6 else f"{prefix}{val:g}"

    def is_legal_ilce7c_menu(self) -> bool:
        return (
            self.style in VALID_STYLES
            and self.contrast in VALID_CONTRAST
            and self.saturation in VALID_SATURATION
            and self.sharpness in VALID_SHARPNESS
            and any(abs(self.wb_ab - v) < 1e-6 for v in VALID_AB)
            and any(abs(self.wb_gm - v) < 1e-6 for v in VALID_GM)
            and self.dro in VALID_DRO
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "creative_style": self.style,
            "contrast": int(self.contrast),
            "saturation": int(self.saturation),
            "sharpness": int(self.sharpness),
            "wb_mode": "AWB",
            "wb_shift_ab_signed": float(self.wb_ab),
            "wb_shift_gm_signed": float(self.wb_gm),
            "wb_shift_label": f"{self.ab_label()}, {self.gm_label()}",
            "dro": self.dro,
            "picture_profile": "Off",
            "picture_effect": "Off",
            "is_legal_ilce7c_menu_step": self.is_legal_ilce7c_menu(),
        }

    def short_str(self) -> str:
        return (
            f"{self.style} (C{self.contrast:+d} S{self.saturation:+d} Sh{self.sharpness:+d}) "
            f"WB {self.ab_label()}/{self.gm_label()} DRO:{self.dro}"
        )


# William's locked baseline benchmark (midpoint B2.25 is NOT a legal 0.5 menu step!)
BASELINE_MIDPOINT_REF = CameraRecipe("Portrait", -1, +1, -1, -2.25, +1.25, "Auto")
BASELINE_LEGAL_B20_M125 = CameraRecipe("Portrait", -1, +1, -1, -2.0, +1.25, "Auto")
BASELINE_LEGAL_B25_M125 = CameraRecipe("Portrait", -1, +1, -1, -2.5, +1.25, "Auto")
BASELINE_LEGAL_B20_M125_DRO_OFF = CameraRecipe("Portrait", -1, +1, -1, -2.0, +1.25, "Off")


# ---------------------------------------------------------------------------
# Read-only Utilities: SHA-256 & Sony MakerNote Extraction
# ---------------------------------------------------------------------------
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_shot_metadata(jpg_path: Path, manifest_scene: dict[str, Any]) -> dict[str, Any]:
    """Read actual captured Sony Creative Style, Contrast/Sat/Shp, WBShiftAB_GM_Precise, DRO."""
    meta = {
        "style": manifest_scene["exif_from_manifest"]["creative_style"],
        "contrast": int(manifest_scene["exif_from_manifest"]["creative_style_params"]["contrast"]),
        "saturation": int(manifest_scene["exif_from_manifest"]["creative_style_params"]["saturation"]),
        "sharpness": int(manifest_scene["exif_from_manifest"]["creative_style_params"]["sharpness"]),
        "dro": manifest_scene["exif_from_manifest"]["dro_mode"],
        "wb_ab": 0.0,
        "wb_gm": 0.0,
        "wb_source": "default_zero_fallback",
        "software": manifest_scene["exif_from_manifest"]["software"],
        "lens": manifest_scene["exif_from_manifest"]["lens"],
        "iso": int(manifest_scene["exif_from_manifest"]["iso"]),
        "exif_wb_shift_2014": None,
        "exif_wb_shift_2026_raw": None,
    }
    with Image.open(jpg_path) as im:
        ex = im.getexif()
        ifd = ex.get_ifd(0x8769)
        mn = ifd.get(0x927C)
        raw_exif = im.info.get("exif", b"")
        if mn and mn.startswith(b"SONY DSC \x00\x00\x00") and raw_exif:
            tiff = raw_exif[6:] if raw_exif.startswith(b"Exif\x00\x00") else raw_exif
            n = struct.unpack_from("<H", mn, 12)[0]
            for i in range(n):
                pos = 14 + i * 12
                if pos + 12 > len(mn):
                    break
                tag, typ, cnt, val = struct.unpack_from("<HHII", mn, pos)
                if tag == 0xB020 and cnt <= 32 and val + cnt <= len(tiff):
                    cs_str = tiff[val : val + cnt].rstrip(b"\x00").decode("ascii", errors="replace").strip()
                    if cs_str:
                        meta["style"] = cs_str
                elif tag == 0x2014 and typ == 9 and cnt == 2 and val + 8 <= len(tiff):
                    ab_i, gm_i = struct.unpack_from("<ii", tiff, val)
                    meta["exif_wb_shift_2014"] = [int(ab_i), int(gm_i)]
                elif tag == 0x2026 and typ == 9 and cnt == 2 and val + 8 <= len(tiff):
                    ab_p, gm_p = struct.unpack_from("<ii", tiff, val)
                    meta["exif_wb_shift_2026_raw"] = [int(ab_p), int(gm_p)]
                    meta["wb_ab"] = round(ab_p / 1000.0, 2)
                    meta["wb_gm"] = round(gm_p / 1000.0, 2)
                    meta["wb_source"] = "Sony_MakerNote_0x2026_WBShiftAB_GM_Precise"
        # Cross-check standard EXIF Contrast/Sat/Sharpness tags (0=Normal, 1=Soft/Low, 2=Hard/High)
        c_tag = ifd.get(0xA408)
        s_tag = ifd.get(0xA409)
        sh_tag = ifd.get(0xA40A)
        meta["exif_a408_a409_a40a"] = [
            int(c_tag) if c_tag is not None else None,
            int(s_tag) if s_tag is not None else None,
            int(sh_tag) if sh_tag is not None else None,
        ]
    return meta


# ---------------------------------------------------------------------------
# Physically-Grounded Level B Sony ILCE-7C BIONZ X Parametric Simulator
# ---------------------------------------------------------------------------
# Explicitly documented LEVEL_B_APPROXIMATION constants (NOT proprietary Sony DSP).
# Gain calibration:
# - AB axis: ~1.75 steps ≈ ~1000K shift near daylight (~35 mired swing -> ~20 mired/1.75 = ~11 mired/step),
#   modeled as luminance-normalized linear-light R/B gain ratio exp(2 * K_AB * ab) (~+6.2% R/B per 1.0 AB step).
# - GM axis: orthogonal tint axis, G vs (R,B) ratio exp(-1.45 * K_GM * gm) (~-3.8% G per 1.0 M step).
# - Contrast: ±0.028 * sin(2*pi*u) per integer step (strictly monotonic over -3..+3 and all styles).
# - Saturation: exp(0.068 * sat_step) (~+7.0% perceptual OKLab chroma per integer step).
# - DRO: monotonic shadow/midtone lift curve with highlight protection + 25% smooth local envelope.
# - Sharpness: resolution-normalized unsharp mask, 0.042 per integer step.

STYLE_PARAMS: dict[str, dict[str, Any]] = {
    # All offsets defined RELATIVE to Sony "Standard" (0,0,0) anchor.
    # Descriptions cross-referenced with Sony ILCE-7C Help Guide (helpguide.sony.net).
    "Standard": {
        "mid_lift": 0.000, "ctr": 0.00, "sh_toe": 0.000, "hi_sh": 0.000,
        "sat_log": 0.000,
        "skin_dh": 0.0, "skin_dc": 0.00,
        "foliage_dh": 0.0, "foliage_dc": 0.00,
        "sky_dh": 0.0, "sky_dc": 0.00,
        "flower_dc": 0.00,
        "sharp_bias": 0.00,
    },
    "Portrait": {
        # Soft skin tone, gentler contrast, subtle warm-rosy comfort, slightly calmer greens/blues
        "mid_lift": +0.018, "ctr": -0.35, "sh_toe": +0.012, "hi_sh": +0.015,
        "sat_log": -0.030,
        "skin_dh": -1.8, "skin_dc": +0.025,
        "foliage_dh": -1.5, "foliage_dc": -0.035,
        "sky_dh": +0.5, "sky_dc": -0.025,
        "flower_dc": +0.015,
        "sharp_bias": -0.25,
    },
    "Neutral": {
        # Subdued tones, low contrast & saturation, flat base for grading
        "mid_lift": +0.006, "ctr": -0.95, "sh_toe": +0.030, "hi_sh": +0.025,
        "sat_log": -0.175,
        "skin_dh": 0.0, "skin_dc": -0.020,
        "foliage_dh": 0.0, "foliage_dc": -0.020,
        "sky_dh": 0.0, "sky_dc": -0.020,
        "flower_dc": -0.020,
        "sharp_bias": -0.45,
    },
    "Clear": {
        # "Clear tones with limpid colors in highlights, suitable for radiant light"
        "mid_lift": +0.026, "ctr": +0.40, "sh_toe": -0.006, "hi_sh": +0.018,
        "sat_log": +0.055,
        "skin_dh": +0.8, "skin_dc": -0.010,
        "foliage_dh": +3.2, "foliage_dc": +0.020,
        "sky_dh": -4.0, "sky_dc": +0.065,
        "flower_dc": +0.025,
        "sharp_bias": +0.25,
    },
    "Light": {
        # "Bright and simple colors, refreshingly light ambience"
        "mid_lift": +0.052, "ctr": -0.60, "sh_toe": +0.026, "hi_sh": +0.028,
        "sat_log": -0.095,
        "skin_dh": +0.5, "skin_dc": -0.015,
        "foliage_dh": +2.0, "foliage_dc": -0.055,
        "sky_dh": -2.0, "sky_dc": -0.020,
        "flower_dc": -0.025,
        "sharp_bias": -0.10,
    },
    "Vivid": {
        # "Heightened saturation and contrast for striking images"
        "mid_lift": -0.004, "ctr": +0.85, "sh_toe": -0.018, "hi_sh": -0.010,
        "sat_log": +0.215,
        "skin_dh": -1.2, "skin_dc": +0.030,
        "foliage_dh": +1.0, "foliage_dc": +0.085,
        "sky_dh": -1.5, "sky_dc": +0.105,
        "flower_dc": +0.090,
        "sharp_bias": +0.35,
    },
    "Deep": {
        # "Deep and dense colors, solid presence"
        "mid_lift": -0.026, "ctr": +0.65, "sh_toe": -0.024, "hi_sh": +0.006,
        "sat_log": +0.145,
        "skin_dh": -0.8, "skin_dc": +0.010,
        "foliage_dh": +2.5, "foliage_dc": +0.045,
        "sky_dh": -2.5, "sky_dc": +0.055,
        "flower_dc": +0.040,
        "sharp_bias": +0.10,
    },
}

# Precomputed 1D grid for ultra-fast, exact monotonic tone curve inversion
_TONE_GRID_U = np.linspace(0.0, 1.0, 513, dtype=np.float64)


def _dro_effective_level(dro: str, auto_level: float) -> float:
    if dro == "Off":
        return 0.0
    if dro == "Auto":
        return float(auto_level)
    if dro.startswith("Lv") and dro[2:].isdigit():
        return float(int(dro[2:]))
    raise ValueError(f"Unsupported DRO value: {dro!r}")


def estimate_dro_auto_level(ooc_rgb: np.ndarray) -> float:
    """Deterministic scene-adaptive estimate of Sony DRO=Auto effective strength (1.2..3.5).

    High-contrast / backlit scenes receive stronger shadow-lift (~2.6..3.4);
    low-contrast indoor / overcast scenes receive milder lift (~1.3..2.0).
    """
    y = 0.2126 * ooc_rgb[..., 0] + 0.7152 * ooc_rgb[..., 1] + 0.0722 * ooc_rgb[..., 2]
    p05, p50, p95 = np.percentile(y, [5, 50, 95])
    dr_span = float(p95 - p05)
    dark_frac = float(np.mean(y < 0.22))
    hi_frac = float(np.mean(y > 0.85))
    # Backlit or wide DR triggers stronger DRO in BIONZ X area-analysis
    est = 1.15 + 1.45 * max(0.0, dr_span - 0.45) + 1.60 * dark_frac + 1.25 * hi_frac
    return float(np.clip(est, 1.2, 3.5))


def _eval_tone_curve(
    u: np.ndarray,
    *,
    mid_lift: float,
    ctr: float,
    sh_toe: float,
    hi_sh: float,
    dro_lv: float,
) -> np.ndarray:
    """Strictly monotonic parametric tone curve on perceptual [0, 1] mapping 0->0, 1->1."""
    # Combine midtone lift, S-curve contrast, shadow toe, highlight shoulder, and DRO lift
    delta = (
        mid_lift * np.sin(math.pi * np.power(np.maximum(u, 1e-12), 0.90))
        - (0.028 * ctr) * np.sin(2.0 * math.pi * u)
        + sh_toe * np.power(np.maximum(u, 0.0), 0.78) * np.power(np.maximum(1.0 - u, 0.0), 2.8)
        + hi_sh * np.power(np.maximum(u, 0.0), 2.2) * np.power(np.maximum(1.0 - u, 0.0), 1.35)
        + (0.056 * dro_lv) * np.power(np.maximum(u, 0.0), 0.80) * np.power(np.maximum(1.0 - u, 0.0), 2.35)
    )
    out = u + delta
    out[0] = 0.0
    out[-1] = 1.0
    # Guarantee strict monotonicity for invertible mapping (checked by self-test)
    out = np.maximum.accumulate(np.clip(out, 0.0, 1.0))
    return out


def _compose_tone_lut(shot_recipe: CameraRecipe, cand_recipe: CameraRecipe, auto_dro_lv: float) -> np.ndarray:
    """Exact differential tone LUT: T_tone(cand) ∘ T_tone(shot)^{-1} on [0, 1]."""
    sp0 = STYLE_PARAMS[shot_recipe.style]
    sp1 = STYLE_PARAMS[cand_recipe.style]
    d0 = _dro_effective_level(shot_recipe.dro, auto_dro_lv)
    d1 = _dro_effective_level(cand_recipe.dro, auto_dro_lv)

    # Blend 75% global tone mapping for DRO (remaining 25% applied via local envelope below)
    y0 = _eval_tone_curve(
        _TONE_GRID_U,
        mid_lift=sp0["mid_lift"],
        ctr=sp0["ctr"] + shot_recipe.contrast,
        sh_toe=sp0["sh_toe"],
        hi_sh=sp0["hi_sh"],
        dro_lv=0.75 * d0,
    )
    y1 = _eval_tone_curve(
        _TONE_GRID_U,
        mid_lift=sp1["mid_lift"],
        ctr=sp1["ctr"] + cand_recipe.contrast,
        sh_toe=sp1["sh_toe"],
        hi_sh=sp1["hi_sh"],
        dro_lv=0.75 * d1,
    )
    # Invert y0 -> u, then evaluate y1(u)
    u_inv = np.interp(_TONE_GRID_U, y0, _TONE_GRID_U)
    lut = np.interp(u_inv, _TONE_GRID_U, y1)
    lut[0] = 0.0
    lut[-1] = 1.0
    return lut


def _wb_gains(ab: float, gm: float, *, k_ab: float = 0.030, k_gm: float = 0.026) -> np.ndarray:
    """Luminance-normalized linear-light diagonal WB shift multipliers."""
    r = math.exp(+k_ab * ab + 0.45 * k_gm * gm)
    g = math.exp(-k_gm * gm)
    b = math.exp(-k_ab * ab + 0.45 * k_gm * gm)
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return np.array([r / lum, g / lum, b / lum], dtype=np.float64)


def _hue_windows(H: np.ndarray, C: np.ndarray, Lc: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Smooth C2 OKLab semantic hue masks matching Phase 9/12 color science windows."""
    w_c_soft = smootherstep(0.015, 0.048, C)
    w_gamut = 1.0 - 0.35 * smootherstep(0.18, 0.30, C)
    w_skin = (
        raised_cos_hue_window(H, 42.0, 38.0, power=1.1)
        * w_c_soft
        * (1.0 - 0.50 * smootherstep(0.15, 0.28, C))
        * smootherstep(0.28, 0.50, Lc)
        * (1.0 - smootherstep(0.86, 0.98, Lc))
    )
    w_fol = (
        raised_cos_hue_window(H, 125.0, 44.0, power=1.1)
        * w_c_soft
        * smootherstep(0.12, 0.30, Lc)
        * (1.0 - smootherstep(0.84, 0.97, Lc))
    )
    w_sky = (
        raised_cos_hue_window(H, 260.0, 46.0, power=1.1)
        * smootherstep(0.014, 0.040, C)
        * smootherstep(0.32, 0.52, Lc)
        * (1.0 - smootherstep(0.90, 0.99, Lc))
    )
    w_flw = (
        raised_cos_hue_window(H, 355.0, 38.0, power=1.1)
        * smootherstep(0.028, 0.075, C)
        * w_gamut
        * smootherstep(0.12, 0.28, Lc)
        * (1.0 - smootherstep(0.86, 0.98, Lc))
    )
    return w_skin, w_fol, w_sky, w_flw


def simulate_native_relative(
    ooc_rgb: np.ndarray,
    shot_recipe: CameraRecipe,
    cand_recipe: CameraRecipe,
    *,
    auto_dro_lv: float,
    blur_env: np.ndarray | None = None,
    sharp_hf: np.ndarray | None = None,
    gain_scale: float = 1.0,
) -> np.ndarray:
    """Apply differential native ILCE-7C transform: F_rel(OOC; shot -> cand).

    Guarantees EXACT identity (max abs err < 1e-5) when cand_recipe == shot_recipe.
    All parameters strictly reflect physical ILCE-7C menu controls.
    """
    if (
        shot_recipe.style == cand_recipe.style
        and shot_recipe.contrast == cand_recipe.contrast
        and shot_recipe.saturation == cand_recipe.saturation
        and shot_recipe.sharpness == cand_recipe.sharpness
        and abs(shot_recipe.wb_ab - cand_recipe.wb_ab) < 1e-9
        and abs(shot_recipe.wb_gm - cand_recipe.wb_gm) < 1e-9
        and shot_recipe.dro == cand_recipe.dro
    ):
        return np.array(ooc_rgb, dtype=np.float64, copy=True)

    sp0 = STYLE_PARAMS[shot_recipe.style]
    sp1 = STYLE_PARAMS[cand_recipe.style]

    # 1. Differential White Balance Shift in Linear sRGB
    k_ab = 0.030 * gain_scale
    k_gm = 0.026 * gain_scale
    g0 = _wb_gains(shot_recipe.wb_ab, shot_recipe.wb_gm, k_ab=k_ab, k_gm=k_gm)
    g1 = _wb_gains(cand_recipe.wb_ab, cand_recipe.wb_gm, k_ab=k_ab, k_gm=k_gm)
    # Exact group action g_rel = g1 / g0 so T_wb(cand) o T_wb(shot)^-1 is strictly invertible (<1e-15).
    g_rel = g1 / g0

    lin = srgb_to_linear_np(np.asarray(ooc_rgb, dtype=np.float64))
    lin_wb = np.clip(lin * g_rel[None, None, :], 0.0, 1.0)
    srgb = linear_to_srgb_np(lin_wb)

    # 2. Differential Tone Curve (Style + Contrast + 75% DRO global)
    # Applied per-channel in perceptual sRGB (matches Sony BIONZ X RGB/YCbCr gamma curve character)
    tone_lut = _compose_tone_lut(shot_recipe, cand_recipe, auto_dro_lv)
    srgb_t = np.interp(srgb, _TONE_GRID_U, tone_lut)

    # 2b. Remaining 25% Local DRO Area-Adaptive Envelope (smooth, halo-free)
    d0 = _dro_effective_level(shot_recipe.dro, auto_dro_lv)
    d1 = _dro_effective_level(cand_recipe.dro, auto_dro_lv)
    d_diff = d1 - d0
    if abs(d_diff) > 1e-6 and blur_env is not None:
        # Shadow areas (low blurred envelope) get gentle differential lift/drop
        y_loc = 0.2126 * srgb_t[..., 0] + 0.7152 * srgb_t[..., 1] + 0.0722 * srgb_t[..., 2]
        local_w = np.power(np.clip(1.0 - blur_env, 0.0, 1.0), 1.6) * np.power(np.clip(y_loc, 0.0, 1.0), 0.7)
        srgb_t = np.clip(srgb_t + (0.022 * d_diff) * local_w[..., None] * (1.0 - srgb_t), 0.0, 1.0)

    # 3. Differential OKLab Saturation & Creative Style Color Signature
    d_sat_log = (
        (0.068 * gain_scale) * (cand_recipe.saturation - shot_recipe.saturation)
        + (sp1["sat_log"] - sp0["sat_log"])
    )
    d_skin_dh = sp1["skin_dh"] - sp0["skin_dh"]
    d_fol_dh = sp1["foliage_dh"] - sp0["foliage_dh"]
    d_sky_dh = sp1["sky_dh"] - sp0["sky_dh"]
    d_skin_dc = sp1["skin_dc"] - sp0["skin_dc"]
    d_fol_dc = sp1["foliage_dc"] - sp0["foliage_dc"]
    d_sky_dc = sp1["sky_dc"] - sp0["sky_dc"]
    d_flw_dc = sp1["flower_dc"] - sp0["flower_dc"]

    has_color = (
        abs(d_sat_log) > 1e-7
        or any(abs(v) > 1e-7 for v in (d_skin_dh, d_fol_dh, d_sky_dh, d_skin_dc, d_fol_dc, d_sky_dc, d_flw_dc))
    )
    if has_color:
        lin_c = srgb_to_linear_np(srgb_t)
        L, a, bk = linear_srgb_to_oklab_np(lin_c)
        C = np.hypot(a, bk)
        H = np.degrees(np.arctan2(bk, a)) % 360.0
        Lc = np.clip(L, 0.0, 1.0)
        w_skin, w_fol, w_sky, w_flw = _hue_windows(H, C, Lc)

        dH = d_skin_dh * w_skin + d_fol_dh * w_fol + d_sky_dh * w_sky
        # Multiplicative chroma factor using exp() so shot->cand->shot is cleanly symmetric
        c_log = (
            d_sat_log * (1.0 - 0.35 * smootherstep(0.18, 0.30, C))
            + d_skin_dc * w_skin
            + d_fol_dc * w_fol
            + d_sky_dc * w_sky
            + d_flw_dc * w_flw
        )
        # Mild highlight desaturation guard only when increasing saturation strongly
        if d_sat_log > 0:
            c_log = c_log * (1.0 - 0.35 * smootherstep(0.84, 0.99, Lc))
        C_out = C * np.exp(np.clip(c_log, -0.8, 0.8))
        H_rad = np.radians(H + dH)
        a_out = C_out * np.cos(H_rad)
        b_out = C_out * np.sin(H_rad)
        lin_out = oklab_to_linear_srgb_gamut_safe(L, a_out, b_out)
        srgb_out = linear_to_srgb_np(lin_out)
    else:
        srgb_out = srgb_t

    # 4. Differential Sharpness (Unsharp Mask high-frequency component)
    d_sharp = (cand_recipe.sharpness - shot_recipe.sharpness) + (sp1["sharp_bias"] - sp0["sharp_bias"])
    if abs(d_sharp) > 1e-6 and sharp_hf is not None:
        srgb_out = np.clip(srgb_out + (0.042 * d_sharp) * sharp_hf, 0.0, 1.0)

    return np.clip(srgb_out, 0.0, 1.0)


# ---------------------------------------------------------------------------
# Scene Precomputation & Semantic Masks
# ---------------------------------------------------------------------------
@dataclass
class SceneBundle:
    scene_id: str
    manifest_id: str
    split: str
    label: str
    ooc_path: Path
    ooc_sha256: str
    shot_recipe: CameraRecipe
    shot_meta: dict[str, Any]
    auto_dro_lv: float
    ooc_rgb: np.ndarray
    target_clear: np.ndarray
    target_fl: np.ndarray
    lab_ooc: np.ndarray
    lab_clear: np.ndarray
    lab_fl: np.ndarray
    blur_env: np.ndarray
    sharp_hf: np.ndarray
    masks: dict[str, np.ndarray]


def _compute_blur_and_hf(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Compute smooth local luminance envelope (DRO) and unsharp high-frequency detail (Sharpness)."""
    h, w, _ = rgb.shape
    u8 = np.clip(np.rint(rgb * 255.0), 0, 255).astype(np.uint8)
    im = Image.fromarray(u8, mode="RGB")
    # DRO local envelope: ~4% of long edge Gaussian blur on luma
    dro_rad = max(4.0, 0.04 * max(h, w))
    luma_u8 = im.convert("L")
    env = np.asarray(luma_u8.filter(ImageFilter.GaussianBlur(radius=dro_rad)), dtype=np.float64) / 255.0
    # Sharpness HF: ~0.2% of long edge Gaussian blur (min 1.0 px)
    shp_rad = max(1.0, 0.002 * max(h, w))
    blur_rgb = np.asarray(im.filter(ImageFilter.GaussianBlur(radius=shp_rad)), dtype=np.float64) / 255.0
    hf = rgb - blur_rgb
    return env, hf


def _compute_region_masks(ooc_rgb: np.ndarray, lab_ooc: np.ndarray) -> dict[str, np.ndarray]:
    """OKLab semantic masks matching Phase 12/13 thresholds + highlight & neutral masks."""
    oL, oa, ob = linear_srgb_to_oklab_np(srgb_to_linear_np(ooc_rgb))
    oC = np.hypot(oa, ob)
    oH = np.degrees(np.arctan2(ob, oa)) % 360.0
    L_star = lab_ooc[..., 0]
    C_star = np.hypot(lab_ooc[..., 1], lab_ooc[..., 2])
    return {
        "skin": (oH >= 20.0) & (oH <= 62.0) & (oC >= 0.025) & (oC <= 0.14) & (oL >= 0.38) & (oL <= 0.86),
        "foliage": (oH >= 100.0) & (oH <= 165.0) & (oC >= 0.03) & (oL >= 0.14) & (oL <= 0.82),
        "sky": (oH >= 220.0) & (oH <= 285.0) & (oC >= 0.025) & (oL >= 0.35) & (oL <= 0.95),
        "highlights": L_star >= 75.0,
        "neutrals": (C_star <= 12.0) & (L_star >= 65.0) & (L_star <= 97.0),
        "shadows": L_star <= 28.0,
    }


def load_scene_bundle(
    engine: HOANGDualLookEngine,
    manifest_scene: dict[str, Any],
    long_edge: int,
) -> SceneBundle:
    sid = manifest_scene["scene_id"]
    p = OOC_DIR / f"P17B_{sid}_ooc.jpg"
    shot_meta = extract_shot_metadata(p, manifest_scene)
    shot_recipe = CameraRecipe(
        style=shot_meta["style"],
        contrast=shot_meta["contrast"],
        saturation=shot_meta["saturation"],
        sharpness=shot_meta["sharpness"],
        wb_ab=shot_meta["wb_ab"],
        wb_gm=shot_meta["wb_gm"],
        dro=shot_meta["dro"],
    )
    with Image.open(p) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((long_edge, long_edge), Image.Resampling.LANCZOS)
        ooc_f32 = np.asarray(im, dtype=np.float32) / 255.0

    # Frozen targets via HOANGDualLookEngine (JPEG Engine defaults: CLEAR 75%, FL 100%, NO double attenuation)
    t_clear_f32 = engine.apply_to_array(ooc_f32, "clear_v5", strength=CLEAR_TARGET_STRENGTH, domain="jpeg")
    t_fl_f32 = engine.apply_to_array(ooc_f32, "fl_v5", strength=FL_TARGET_STRENGTH, domain="jpeg")

    ooc = ooc_f32.astype(np.float64)
    tc = t_clear_f32.astype(np.float64)
    tf = t_fl_f32.astype(np.float64)

    auto_dro_lv = estimate_dro_auto_level(ooc)
    lab_ooc = srgb_to_cielab_np(ooc)
    lab_clear = srgb_to_cielab_np(tc)
    lab_fl = srgb_to_cielab_np(tf)
    blur_env, sharp_hf = _compute_blur_and_hf(ooc)
    masks = _compute_region_masks(ooc, lab_ooc)

    return SceneBundle(
        scene_id=sid,
        manifest_id=manifest_scene["manifest_id"],
        split="tuning" if sid in TUNING_IDS else "holdout",
        label=manifest_scene["label"],
        ooc_path=p,
        ooc_sha256=sha256_file(p),
        shot_recipe=shot_recipe,
        shot_meta=shot_meta,
        auto_dro_lv=auto_dro_lv,
        ooc_rgb=ooc,
        target_clear=tc,
        target_fl=tf,
        lab_ooc=lab_ooc,
        lab_clear=lab_clear,
        lab_fl=lab_fl,
        blur_env=blur_env,
        sharp_hf=sharp_hf,
        masks=masks,
    )


# ---------------------------------------------------------------------------
# Metrics & Perceptually-Weighted Objective Function
# ---------------------------------------------------------------------------
def evaluate_scene(
    scene: SceneBundle,
    cand: CameraRecipe,
    target_kind: str,
    *,
    gain_scale: float = 1.0,
) -> dict[str, Any]:
    target_rgb = scene.target_clear if target_kind == "clear" else scene.target_fl
    target_lab = scene.lab_clear if target_kind == "clear" else scene.lab_fl
    sim_rgb = simulate_native_relative(
        scene.ooc_rgb,
        scene.shot_recipe,
        cand,
        auto_dro_lv=scene.auto_dro_lv,
        blur_env=scene.blur_env,
        sharp_hf=scene.sharp_hf,
        gain_scale=gain_scale,
    )
    sim_lab = srgb_to_cielab_np(sim_rgb)
    de = ciede2000_np(sim_lab, target_lab)
    mae_u8 = float(np.mean(np.abs(sim_rgb - target_rgb)) * 255.0)
    de_mean = float(np.mean(de))
    de_p95 = float(np.percentile(de, 95))

    # Region ΔE00
    reg_de: dict[str, float | None] = {}
    reg_n: dict[str, int] = {}
    for rname, mask in scene.masks.items():
        n = int(np.sum(mask))
        reg_n[rname] = n
        reg_de[rname] = float(np.mean(de[mask])) if n >= 30 else None

    # Highlight clipping increase penalty vs target
    clip_sim = float(np.mean(np.max(sim_rgb, axis=-1) >= 0.996) * 100.0)
    clip_tgt = float(np.mean(np.max(target_rgb, axis=-1) >= 0.996) * 100.0)
    clip_excess = max(0.0, clip_sim - clip_tgt)

    # Composite perceptual objective (lower = better)
    obj = de_mean
    w_sum = 1.0
    if reg_de["skin"] is not None:
        obj += 0.40 * reg_de["skin"]
        w_sum += 0.40
    if reg_de["highlights"] is not None:
        obj += 0.30 * reg_de["highlights"]
        w_sum += 0.30
    if reg_de["neutrals"] is not None:
        obj += 0.15 * reg_de["neutrals"]
        w_sum += 0.15
    obj = (obj / w_sum) + 0.12 * clip_excess

    # Summary shifts vs target
    dL_bias = float(np.mean(sim_lab[..., 0] - target_lab[..., 0]))
    da_bias = float(np.mean(sim_lab[..., 1] - target_lab[..., 1]))
    db_bias = float(np.mean(sim_lab[..., 2] - target_lab[..., 2]))

    return {
        "scene_id": scene.scene_id,
        "split": scene.split,
        "de00_mean": round(de_mean, 4),
        "de00_p95": round(de_p95, 4),
        "mae_u8": round(mae_u8, 4),
        "weighted_obj": round(float(obj), 4),
        "clip_sim_pct": round(clip_sim, 3),
        "clip_target_pct": round(clip_tgt, 3),
        "clip_excess_pct": round(clip_excess, 3),
        "dL_sim_minus_tgt": round(dL_bias, 3),
        "da_sim_minus_tgt": round(da_bias, 3),
        "db_sim_minus_tgt": round(db_bias, 3),
        "regions_de00": {k: (round(v, 4) if v is not None else None) for k, v in reg_de.items()},
        "regions_px": reg_n,
    }


def evaluate_set(
    scenes: list[SceneBundle],
    cand: CameraRecipe,
    target_kind: str,
    *,
    gain_scale: float = 1.0,
) -> dict[str, Any]:
    rows = [evaluate_scene(sc, cand, target_kind, gain_scale=gain_scale) for sc in scenes]

    def _m(key: str) -> float:
        return round(float(np.mean([r[key] for r in rows])), 4)

    def _mr(rname: str) -> float | None:
        vals = [r["regions_de00"][rname] for r in rows if r["regions_de00"][rname] is not None]
        return round(float(np.mean(vals)), 4) if vals else None

    return {
        "scene_count": len(rows),
        "weighted_obj_mean": _m("weighted_obj"),
        "de00_mean": _m("de00_mean"),
        "de00_p95_mean": _m("de00_p95"),
        "mae_u8_mean": _m("mae_u8"),
        "clip_excess_pct_mean": _m("clip_excess_pct"),
        "dL_bias_mean": _m("dL_sim_minus_tgt"),
        "da_bias_mean": _m("da_sim_minus_tgt"),
        "db_bias_mean": _m("db_sim_minus_tgt"),
        "regions_de00_mean": {
            rn: _mr(rn) for rn in ("skin", "highlights", "neutrals", "foliage", "sky", "shadows")
        },
        "per_scene": rows,
    }


def fast_tuning_objective(
    tuning_scenes: list[SceneBundle],
    cand: CameraRecipe,
    target_kind: str,
    *,
    use_spatial: bool = True,
) -> float:
    """Fast scalar objective evaluated strictly on the Tuning set (stride-2 pre-sliced)."""
    total = 0.0
    sl = slice(None, None, 2)
    for sc in tuning_scenes:
        target_lab = (sc.lab_clear if target_kind == "clear" else sc.lab_fl)[sl, sl, :]
        target_rgb = (sc.target_clear if target_kind == "clear" else sc.target_fl)[sl, sl, :]
        sim_rgb = simulate_native_relative(
            sc.ooc_rgb[sl, sl, :],
            sc.shot_recipe,
            cand,
            auto_dro_lv=sc.auto_dro_lv,
            blur_env=sc.blur_env[sl, sl] if use_spatial else None,
            sharp_hf=sc.sharp_hf[sl, sl, :] if use_spatial else None,
        )
        sim_lab = srgb_to_cielab_np(sim_rgb)
        de = ciede2000_np(sim_lab, target_lab)
        score = float(np.mean(de))
        w = 1.0
        for rname, rw in (("skin", 0.40), ("highlights", 0.30), ("neutrals", 0.15)):
            m = sc.masks[rname][sl, sl]
            if int(np.sum(m)) >= 12:
                score += rw * float(np.mean(de[m]))
                w += rw
        clip_sim = float(np.mean(np.max(sim_rgb, axis=-1) >= 0.996) * 100.0)
        clip_tgt = float(np.mean(np.max(target_rgb, axis=-1) >= 0.996) * 100.0)
        total += (score / w) + 0.12 * max(0.0, clip_sim - clip_tgt)
    return total / len(tuning_scenes)


# ---------------------------------------------------------------------------
# Multi-Stage Optimizer (Stage 1 Coarse -> Stage 2 Coord Descent -> Stage 3 Fine)
# ---------------------------------------------------------------------------
def optimize_native_recipe(
    tuning_scenes: list[SceneBundle],
    target_kind: str,
) -> dict[str, Any]:
    t0 = time.perf_counter()

    # Stage 1: Coarse Grid across ALL 7 styles x coarse WB / Contrast / Sat / DRO
    coarse_ab = (-4.5, -3.0, -1.5, 0.0, +1.5)
    coarse_gm = (-2.0, -0.5, +1.0, +2.5)
    coarse_ctr = (-2, 0, +2)
    coarse_sat = (-2, 0, +2)
    coarse_dro = ("Off", "Auto", "Lv2", "Lv4")

    best_by_style: dict[str, tuple[float, CameraRecipe]] = {}
    stage1_evals = 0
    for style in VALID_STYLES:
        best_s_obj = 1e9
        best_s_rec = CameraRecipe(style, 0, 0, 0, 0.0, 0.0, "Auto")
        # Quick pre-filter: fix DRO=Auto, Sat=0, Ctr=0 for WB sweep per style, then refine
        wb_candidates: list[tuple[float, float, float]] = []
        for ab in coarse_ab:
            for gm in coarse_gm:
                rec = CameraRecipe(style, 0, 0, 0, ab, gm, "Auto")
                val = fast_tuning_objective(tuning_scenes, rec, target_kind, use_spatial=True)
                stage1_evals += 1
                wb_candidates.append((val, ab, gm))
        wb_candidates.sort(key=lambda x: x[0])
        top_wbs = wb_candidates[:3]
        for _, ab, gm in top_wbs:
            for ctr in coarse_ctr:
                for sat in coarse_sat:
                    for dro in coarse_dro:
                        rec = CameraRecipe(style, ctr, sat, 0, ab, gm, dro)
                        val = fast_tuning_objective(tuning_scenes, rec, target_kind, use_spatial=True)
                        stage1_evals += 1
                        if val < best_s_obj:
                            best_s_obj = val
                            best_s_rec = rec
        best_by_style[style] = (best_s_obj, best_s_rec)

    ranked_styles = sorted(best_by_style.items(), key=lambda kv: kv[1][0])

    # Stage 2: Coordinate Descent over ALL legal discrete ILCE-7C steps from every style seed
    print(f"    Stage 1 done in {time.perf_counter()-t0:.1f}s ({stage1_evals} evals). Best seed: {ranked_styles[0][1][1].short_str()} ({ranked_styles[0][1][0]:.4f})", flush=True)
    stage2_evals = 0
    refined_by_style: dict[str, tuple[float, CameraRecipe]] = {}

    def coord_descent(seed: CameraRecipe, allow_style_switch: bool = False) -> tuple[float, CameraRecipe]:
        nonlocal stage2_evals
        cur = seed
        cur_obj = fast_tuning_objective(tuning_scenes, cur, target_kind, use_spatial=True)
        stage2_evals += 1
        for _ in range(4):
            improved = False
            if allow_style_switch:
                for st in VALID_STYLES:
                    if st == cur.style:
                        continue
                    cand = CameraRecipe(st, cur.contrast, cur.saturation, cur.sharpness, cur.wb_ab, cur.wb_gm, cur.dro)
                    v = fast_tuning_objective(tuning_scenes, cand, target_kind, use_spatial=True)
                    stage2_evals += 1
                    if v < cur_obj - 1e-5:
                        cur, cur_obj, improved = cand, v, True
            # AB axis (all 29 legal 0.5 steps)
            for ab in VALID_AB:
                if abs(ab - cur.wb_ab) < 1e-6:
                    continue
                cand = CameraRecipe(cur.style, cur.contrast, cur.saturation, cur.sharpness, ab, cur.wb_gm, cur.dro)
                v = fast_tuning_objective(tuning_scenes, cand, target_kind, use_spatial=True)
                stage2_evals += 1
                if v < cur_obj - 1e-5:
                    cur, cur_obj, improved = cand, v, True
            # GM axis (all 57 legal 0.25 steps, search ±3.0 around cur first for full sweep)
            for gm in VALID_GM:
                if abs(gm - cur.wb_gm) < 1e-6:
                    continue
                cand = CameraRecipe(cur.style, cur.contrast, cur.saturation, cur.sharpness, cur.wb_ab, gm, cur.dro)
                v = fast_tuning_objective(tuning_scenes, cand, target_kind, use_spatial=True)
                stage2_evals += 1
                if v < cur_obj - 1e-5:
                    cur, cur_obj, improved = cand, v, True
            # Contrast (-3..+3)
            for ctr in VALID_CONTRAST:
                if ctr == cur.contrast:
                    continue
                cand = CameraRecipe(cur.style, ctr, cur.saturation, cur.sharpness, cur.wb_ab, cur.wb_gm, cur.dro)
                v = fast_tuning_objective(tuning_scenes, cand, target_kind, use_spatial=True)
                stage2_evals += 1
                if v < cur_obj - 1e-5:
                    cur, cur_obj, improved = cand, v, True
            # Saturation (-3..+3)
            for sat in VALID_SATURATION:
                if sat == cur.saturation:
                    continue
                cand = CameraRecipe(cur.style, cur.contrast, sat, cur.sharpness, cur.wb_ab, cur.wb_gm, cur.dro)
                v = fast_tuning_objective(tuning_scenes, cand, target_kind, use_spatial=True)
                stage2_evals += 1
                if v < cur_obj - 1e-5:
                    cur, cur_obj, improved = cand, v, True
            # DRO (Off, Auto, Lv1..Lv5)
            for dro in VALID_DRO:
                if dro == cur.dro:
                    continue
                cand = CameraRecipe(cur.style, cur.contrast, cur.saturation, cur.sharpness, cur.wb_ab, cur.wb_gm, dro)
                v = fast_tuning_objective(tuning_scenes, cand, target_kind, use_spatial=True)
                stage2_evals += 1
                if v < cur_obj - 1e-5:
                    cur, cur_obj, improved = cand, v, True
            # Sharpness (-3..+3) — note LUT targets have 0 spatial sharpening
            for shp in VALID_SHARPNESS:
                if shp == cur.sharpness:
                    continue
                cand = CameraRecipe(cur.style, cur.contrast, cur.saturation, shp, cur.wb_ab, cur.wb_gm, cur.dro)
                v = fast_tuning_objective(tuning_scenes, cand, target_kind, use_spatial=True)
                stage2_evals += 1
                if v < cur_obj - 1e-5:
                    cur, cur_obj, improved = cand, v, True
            if not improved:
                break
        return cur_obj, cur

    for st, (_, seed_rec) in ranked_styles:
        obj_s, rec_s = coord_descent(seed_rec, allow_style_switch=False)
        refined_by_style[st] = (obj_s, rec_s)
        print(f"    Stage 2 [{st:8s}]: obj={obj_s:.4f} -> {rec_s.short_str()}", flush=True)

    # Stage 3: Fine 2D Joint Local Refinement around Top-3 style optima (joint AB x GM & Ctr x Sat)
    top3 = sorted(refined_by_style.items(), key=lambda kv: kv[1][0])[:3]
    stage3_evals = 0
    best_obj, best_rec = top3[0][1]
    for _, (st_obj, st_rec) in top3:
        cur_obj, cur_rec = st_obj, st_rec
        ab_nbrs = [v for v in VALID_AB if abs(v - cur_rec.wb_ab) <= 1.0 + 1e-6]
        gm_nbrs = [v for v in VALID_GM if abs(v - cur_rec.wb_gm) <= 0.75 + 1e-6]
        for ab in ab_nbrs:
            for gm in gm_nbrs:
                cand = CameraRecipe(cur_rec.style, cur_rec.contrast, cur_rec.saturation, cur_rec.sharpness, ab, gm, cur_rec.dro)
                v = fast_tuning_objective(tuning_scenes, cand, target_kind, use_spatial=True)
                stage3_evals += 1
                if v < cur_obj - 1e-5:
                    cur_obj, cur_rec = v, cand
        ctr_nbrs = [c for c in VALID_CONTRAST if abs(c - cur_rec.contrast) <= 1]
        sat_nbrs = [s for s in VALID_SATURATION if abs(s - cur_rec.saturation) <= 1]
        for ctr in ctr_nbrs:
            for sat in sat_nbrs:
                cand = CameraRecipe(cur_rec.style, ctr, sat, cur_rec.sharpness, cur_rec.wb_ab, cur_rec.wb_gm, cur_rec.dro)
                v = fast_tuning_objective(tuning_scenes, cand, target_kind, use_spatial=True)
                stage3_evals += 1
                if v < cur_obj - 1e-5:
                    cur_obj, cur_rec = v, cand
        refined_by_style[cur_rec.style] = (cur_obj, cur_rec)
        if cur_obj < best_obj:
            best_obj, best_rec = cur_obj, cur_rec

    elapsed_s = time.perf_counter() - t0
    return {
        "best_recipe": best_rec,
        "best_tuning_proxy_obj": round(float(best_obj), 4),
        "per_style_optima": [
            {"style": st, "tuning_proxy_obj": round(float(val), 4), "recipe": rec.to_dict()}
            for st, (val, rec) in sorted(refined_by_style.items(), key=lambda kv: kv[1][0])
        ],
        "search_stats": {
            "stage1_evals": stage1_evals,
            "stage2_evals": stage2_evals,
            "stage3_evals": stage3_evals,
            "total_evals": stage1_evals + stage2_evals + stage3_evals,
            "elapsed_sec": round(elapsed_s, 2),
        },
    }


# ---------------------------------------------------------------------------
# Visual Comparison Strip Renderer (4-column PNG, watermarked Level B)
# ---------------------------------------------------------------------------
def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        ["arialbd.ttf", "segoeuib.ttf", "calibrib.ttf"]
        if bold
        else ["arial.ttf", "segoeui.ttf", "calibri.ttf"]
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def render_comparison_strip(
    scene: SceneBundle,
    baseline_rec: CameraRecipe,
    cand_rec: CameraRecipe,
    target_kind: str,
    stats_base: dict[str, Any],
    stats_cand: dict[str, Any],
    stats_stock: dict[str, Any],
    out_path: Path,
) -> None:
    target_rgb = scene.target_clear if target_kind == "clear" else scene.target_fl
    target_lbl = "Target CLEAR v5.1 (75%)" if target_kind == "clear" else "Target FL Soft Film (100%)"
    cand_short = "CLEAR Candidate" if target_kind == "clear" else "FL Candidate"

    base_rgb = simulate_native_relative(
        scene.ooc_rgb, scene.shot_recipe, baseline_rec,
        auto_dro_lv=scene.auto_dro_lv, blur_env=scene.blur_env, sharp_hf=scene.sharp_hf,
    )
    cand_rgb = simulate_native_relative(
        scene.ooc_rgb, scene.shot_recipe, cand_rec,
        auto_dro_lv=scene.auto_dro_lv, blur_env=scene.blur_env, sharp_hf=scene.sharp_hf,
    )

    panels = [
        (
            f"1. Stock OOC (As-Shot: {scene.shot_recipe.ab_label()}/{scene.shot_recipe.gm_label()})",
            f"dE00={stats_stock['de00_mean']:.2f} | MAE={stats_stock['mae_u8']:.1f}",
            scene.ooc_rgb,
            (205, 214, 226),
        ),
        (
            f"2. Baseline ({baseline_rec.ab_label()}/{baseline_rec.gm_label()}, Portrait -1/+1/-1)",
            f"dE00={stats_base['de00_mean']:.2f} | MAE={stats_base['mae_u8']:.1f} [Level B]",
            base_rgb,
            (255, 206, 128),
        ),
        (
            f"3. {cand_short} ({cand_rec.style} C{cand_rec.contrast:+d} S{cand_rec.saturation:+d} Sh{cand_rec.sharpness:+d})",
            f"WB {cand_rec.ab_label()}/{cand_rec.gm_label()} DRO:{cand_rec.dro} | dE00={stats_cand['de00_mean']:.2f} MAE={stats_cand['mae_u8']:.1f}",
            cand_rgb,
            (126, 232, 184),
        ),
        (
            f"4. {target_lbl}",
            "Frozen JPEG Engine Reference",
            target_rgb,
            (142, 206, 255),
        ),
    ]

    p_imgs: list[Image.Image] = []
    for _, _, arr, _ in panels:
        u8 = np.clip(np.rint(arr * 255.0), 0, 255).astype(np.uint8)
        im = Image.fromarray(u8, mode="RGB")
        w, h = im.size
        nh = max(1, int(round(h * (RENDER_PANEL_WIDTH / float(w)))))
        im = im.resize((RENDER_PANEL_WIDTH, nh), Image.Resampling.LANCZOS)
        p_imgs.append(im)

    gap = 10
    hdr_h = 62
    lbl_h = 40
    ftr_h = 30
    max_h = max(im.size[1] for im in p_imgs)
    total_w = 4 * RENDER_PANEL_WIDTH + 5 * gap
    total_h = hdr_h + lbl_h + max_h + ftr_h + gap

    canvas = Image.new("RGB", (total_w, total_h), (16, 18, 24))
    draw = ImageDraw.Draw(canvas)
    f_hdr = _load_font(17, bold=True)
    f_sub = _load_font(12, bold=False)
    f_lbl = _load_font(12, bold=True)
    f_lbl2 = _load_font(11, bold=False)
    f_wm = _load_font(13, bold=True)

    split_tag = "TUNING SET" if scene.split == "tuning" else "HOLD-OUT SET (UNSEEN)"
    draw.text(
        (gap, 9),
        f"PHASE 22B | {scene.scene_id} ({scene.manifest_id}) [{split_tag}] — {cand_short} vs Baseline vs {target_lbl}",
        fill=(244, 246, 250),
        font=f_hdr,
    )
    draw.text(
        (gap, 35),
        f"WARNING: {GOVERNANCE_BANNER} | Scene: {scene.label}",
        fill=(255, 178, 82),
        font=f_sub,
    )

    for idx, ((l1, l2, _, col), pim) in enumerate(zip(panels, p_imgs)):
        x = gap + idx * (RENDER_PANEL_WIDTH + gap)
        draw.text((x + 4, hdr_h + 4), l1, fill=col, font=f_lbl)
        draw.text((x + 4, hdr_h + 21), l2, fill=(190, 198, 210), font=f_lbl2)
        canvas.paste(pim, (x, hdr_h + lbl_h))
        # Subtle watermark pill on simulated panels (2 & 3)
        if idx in (1, 2):
            tag = "LEVEL B SIM — CANDIDATE" if idx == 2 else "LEVEL B SIM — BASELINE"
            tw = 190
            th = 22
            bx = x + 8
            by = hdr_h + lbl_h + pim.size[1] - th - 8
            draw.rectangle([bx, by, bx + tw, by + th], fill=(22, 24, 30), outline=col, width=1)
            draw.text((bx + 8, by + 4), tag, fill=col, font=f_lbl2)

    draw.text(
        (gap, hdr_h + lbl_h + max_h + 7),
        "NOTE: Panels 2 & 3 are mathematical Level B approximations of Sony ILCE-7C BIONZ X controls relative to embedded MakerNote shot state — NOT genuine in-camera JPEGs.",
        fill=(185, 190, 200),
        font=f_wm,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG", optimize=True)


# ---------------------------------------------------------------------------
# Self-Test (Invertibility / Exact Identity / Legality)
# ---------------------------------------------------------------------------
def run_simulator_sanity_checks(sample_scene: SceneBundle) -> dict[str, Any]:
    # 1. Exact identity check when cand == shot
    ident = simulate_native_relative(
        sample_scene.ooc_rgb, sample_scene.shot_recipe, sample_scene.shot_recipe,
        auto_dro_lv=sample_scene.auto_dro_lv, blur_env=sample_scene.blur_env, sharp_hf=sample_scene.sharp_hf,
    )
    ident_err = float(np.max(np.abs(ident - sample_scene.ooc_rgb)))
    assert ident_err < 1e-12, f"Identity check failed: {ident_err}"

    # 2. Extreme tone LUT monotonicity check across all style pairs and C=-3..+3
    non_mono = 0
    for st0 in VALID_STYLES:
        for st1 in VALID_STYLES:
            for c0, c1 in ((-3, 3), (3, -3)):
                r0 = CameraRecipe(st0, c0, 0, 0, 0.0, 0.0, "Off")
                r1 = CameraRecipe(st1, c1, 0, 0, 0.0, 0.0, "Lv5")
                lut = _compose_tone_lut(r0, r1, 2.0)
                if np.any(np.diff(lut) < -1e-12):
                    non_mono += 1
    assert non_mono == 0, f"Non-monotonic tone LUT detected: {non_mono}"

    # 3. Round-trip WB invertibility check (without clipping)
    mid_patch = np.full((8, 8, 3), 0.45, dtype=np.float64)
    r_a = CameraRecipe("Standard", 0, 0, 0, -2.0, 1.25, "Off")
    r_b = CameraRecipe("Standard", 0, 0, 0, +1.5, -0.75, "Off")
    fwd = simulate_native_relative(mid_patch, r_a, r_b, auto_dro_lv=0.0)
    bwd = simulate_native_relative(fwd, r_b, r_a, auto_dro_lv=0.0)
    wb_rt_err = float(np.max(np.abs(bwd - mid_patch)))
    assert wb_rt_err < 1e-5, f"WB round-trip failed: {wb_rt_err}"

    # 4. Baseline legality check
    assert not BASELINE_MIDPOINT_REF.is_legal_ilce7c_menu(), "B2.25 must be flagged non-legal 0.5 step"
    assert BASELINE_LEGAL_B20_M125.is_legal_ilce7c_menu()
    assert BASELINE_LEGAL_B25_M125.is_legal_ilce7c_menu()

    return {
        "identity_max_abs_err": ident_err,
        "non_monotonic_tone_luts": non_mono,
        "wb_roundtrip_max_abs_err": round(wb_rt_err, 8),
        "baseline_midpoint_is_legal_step": False,
        "baseline_b20_m125_is_legal_step": True,
        "baseline_b25_m125_is_legal_step": True,
        "all_passed": True,
    }


# ---------------------------------------------------------------------------
# Main Pipeline
# ---------------------------------------------------------------------------
def main() -> int:
    print("=== PHASE 22B: NATIVE SONY ILCE-7C COLOR MATCHING (LEVEL B OFFLINE SIMULATION) ===")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Verify frozen integrity (13/13) read-only
    engine = HOANGDualLookEngine(repo_root=REPO_ROOT, verify_on_init=True)
    assert engine.freeze_status is not None and engine.freeze_status["ok"]
    print(f"Freeze integrity OK: {engine.freeze_status['verified_count']}/{engine.freeze_status['expected_count']}")

    # 2. Pre-run SHA-256 of all 8 authorized OOC JPEGs
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    manifest_map = {s["scene_id"]: s for s in manifest["scenes"]}
    sha_pre: dict[str, str] = {}
    for sid in ALL_SCENE_IDS:
        p = OOC_DIR / f"P17B_{sid}_ooc.jpg"
        sha_pre[sid] = sha256_file(p)
        expected = manifest_map[sid]["ooc_sha256"].lower()
        assert sha_pre[sid] == expected, f"Manifest SHA mismatch for {sid}"
    print("Source OOC JPEG SHA-256 pre-run: 8/8 match manifest")

    # 3. Load optimization proxies (TUNING ONLY during search!)
    tuning_opt = [load_scene_bundle(engine, manifest_map[sid], OPT_LONG_EDGE) for sid in TUNING_IDS]
    sanity = run_simulator_sanity_checks(tuning_opt[0])
    print("Simulator sanity checks PASS:", sanity)

    print("Actual embedded MakerNote shot states across tuning set:")
    for sc in tuning_opt:
        print(f"  {sc.scene_id} ({sc.split}): {sc.shot_recipe.short_str()} | auto_dro_est={sc.auto_dro_lv:.2f}")

    # 4. Run 3-stage optimization on TUNING SET ONLY
    print("\nRunning 3-stage optimizer for TARGET 1: HOANG CLEAR v5.1 (JPEG Engine 75%)...")
    opt_clear = optimize_native_recipe(tuning_opt, "clear")
    clear_cand: CameraRecipe = opt_clear["best_recipe"]
    assert clear_cand.is_legal_ilce7c_menu()
    print(f"  CLEAR Candidate: {clear_cand.short_str()} | proxy_obj={opt_clear['best_tuning_proxy_obj']} | stats={opt_clear['search_stats']}")

    print("\nRunning 3-stage optimizer for TARGET 2: HOANG FL-inspired Soft Film (JPEG Engine 100%)...")
    opt_fl = optimize_native_recipe(tuning_opt, "fl")
    fl_cand: CameraRecipe = opt_fl["best_recipe"]
    assert fl_cand.is_legal_ilce7c_menu()
    print(f"  FL Candidate:    {fl_cand.short_str()} | proxy_obj={opt_fl['best_tuning_proxy_obj']} | stats={opt_fl['search_stats']}")

    # 5. Final High-Resolution Evaluation (900px) on BOTH Tuning (5) and Hold-out (3)
    print(f"\nLoading all 8 scenes at eval resolution (long edge {EVAL_LONG_EDGE}px)...")
    all_eval = [load_scene_bundle(engine, manifest_map[sid], EVAL_LONG_EDGE) for sid in ALL_SCENE_IDS]
    tuning_eval = [sc for sc in all_eval if sc.split == "tuning"]
    holdout_eval = [sc for sc in all_eval if sc.split == "holdout"]

    # Also evaluate best Portrait-kept candidates for practical comparison
    clear_best_portrait_dict = next(x for x in opt_clear["per_style_optima"] if x["style"] == "Portrait")["recipe"]
    clear_best_portrait = CameraRecipe(
        "Portrait", clear_best_portrait_dict["contrast"], clear_best_portrait_dict["saturation"],
        clear_best_portrait_dict["sharpness"], clear_best_portrait_dict["wb_shift_ab_signed"],
        clear_best_portrait_dict["wb_shift_gm_signed"], clear_best_portrait_dict["dro"],
    )
    fl_best_portrait_dict = next(x for x in opt_fl["per_style_optima"] if x["style"] == "Portrait")["recipe"]
    fl_best_portrait = CameraRecipe(
        "Portrait", fl_best_portrait_dict["contrast"], fl_best_portrait_dict["saturation"],
        fl_best_portrait_dict["sharpness"], fl_best_portrait_dict["wb_shift_ab_signed"],
        fl_best_portrait_dict["wb_shift_gm_signed"], fl_best_portrait_dict["dro"],
    )

    def eval_stock_as_shot(scenes: list[SceneBundle], tkind: str) -> dict[str, Any]:
        rows = [evaluate_scene(sc, sc.shot_recipe, tkind) for sc in scenes]
        return {
            "scene_count": len(rows),
            "weighted_obj_mean": round(float(np.mean([r["weighted_obj"] for r in rows])), 4),
            "de00_mean": round(float(np.mean([r["de00_mean"] for r in rows])), 4),
            "de00_p95_mean": round(float(np.mean([r["de00_p95"] for r in rows])), 4),
            "mae_u8_mean": round(float(np.mean([r["mae_u8"] for r in rows])), 4),
            "clip_excess_pct_mean": round(float(np.mean([r["clip_excess_pct"] for r in rows])), 4),
            "dL_bias_mean": round(float(np.mean([r["dL_sim_minus_tgt"] for r in rows])), 4),
            "da_bias_mean": round(float(np.mean([r["da_sim_minus_tgt"] for r in rows])), 4),
            "db_bias_mean": round(float(np.mean([r["db_sim_minus_tgt"] for r in rows])), 4),
            "regions_de00_mean": {
                rn: (
                    round(float(np.mean([r["regions_de00"][rn] for r in rows if r["regions_de00"][rn] is not None])), 4)
                    if any(r["regions_de00"][rn] is not None for r in rows) else None
                )
                for rn in ("skin", "highlights", "neutrals", "foliage", "sky", "shadows")
            },
            "per_scene": rows,
        }

    eval_clear = {
        "stock_as_shot": {"tuning": eval_stock_as_shot(tuning_eval, "clear"), "holdout": eval_stock_as_shot(holdout_eval, "clear"), "all8": eval_stock_as_shot(all_eval, "clear")},
        "baseline_midpoint_ref_nonlegal": {"tuning": evaluate_set(tuning_eval, BASELINE_MIDPOINT_REF, "clear"), "holdout": evaluate_set(holdout_eval, BASELINE_MIDPOINT_REF, "clear"), "all8": evaluate_set(all_eval, BASELINE_MIDPOINT_REF, "clear")},
        "baseline_legal_b20_m125": {"tuning": evaluate_set(tuning_eval, BASELINE_LEGAL_B20_M125, "clear"), "holdout": evaluate_set(holdout_eval, BASELINE_LEGAL_B20_M125, "clear"), "all8": evaluate_set(all_eval, BASELINE_LEGAL_B20_M125, "clear")},
        "baseline_legal_b25_m125": {"tuning": evaluate_set(tuning_eval, BASELINE_LEGAL_B25_M125, "clear"), "holdout": evaluate_set(holdout_eval, BASELINE_LEGAL_B25_M125, "clear"), "all8": evaluate_set(all_eval, BASELINE_LEGAL_B25_M125, "clear")},
        "baseline_legal_b20_m125_dro_off": {"tuning": evaluate_set(tuning_eval, BASELINE_LEGAL_B20_M125_DRO_OFF, "clear"), "holdout": evaluate_set(holdout_eval, BASELINE_LEGAL_B20_M125_DRO_OFF, "clear"), "all8": evaluate_set(all_eval, BASELINE_LEGAL_B20_M125_DRO_OFF, "clear")},
        "candidate_best_portrait": {"tuning": evaluate_set(tuning_eval, clear_best_portrait, "clear"), "holdout": evaluate_set(holdout_eval, clear_best_portrait, "clear"), "all8": evaluate_set(all_eval, clear_best_portrait, "clear")},
        "candidate_winner": {"tuning": evaluate_set(tuning_eval, clear_cand, "clear"), "holdout": evaluate_set(holdout_eval, clear_cand, "clear"), "all8": evaluate_set(all_eval, clear_cand, "clear")},
    }

    eval_fl = {
        "stock_as_shot": {"tuning": eval_stock_as_shot(tuning_eval, "fl"), "holdout": eval_stock_as_shot(holdout_eval, "fl"), "all8": eval_stock_as_shot(all_eval, "fl")},
        "baseline_midpoint_ref_nonlegal": {"tuning": evaluate_set(tuning_eval, BASELINE_MIDPOINT_REF, "fl"), "holdout": evaluate_set(holdout_eval, BASELINE_MIDPOINT_REF, "fl"), "all8": evaluate_set(all_eval, BASELINE_MIDPOINT_REF, "fl")},
        "baseline_legal_b20_m125": {"tuning": evaluate_set(tuning_eval, BASELINE_LEGAL_B20_M125, "fl"), "holdout": evaluate_set(holdout_eval, BASELINE_LEGAL_B20_M125, "fl"), "all8": evaluate_set(all_eval, BASELINE_LEGAL_B20_M125, "fl")},
        "baseline_legal_b25_m125": {"tuning": evaluate_set(tuning_eval, BASELINE_LEGAL_B25_M125, "fl"), "holdout": evaluate_set(holdout_eval, BASELINE_LEGAL_B25_M125, "fl"), "all8": evaluate_set(all_eval, BASELINE_LEGAL_B25_M125, "fl")},
        "baseline_legal_b20_m125_dro_off": {"tuning": evaluate_set(tuning_eval, BASELINE_LEGAL_B20_M125_DRO_OFF, "fl"), "holdout": evaluate_set(holdout_eval, BASELINE_LEGAL_B20_M125_DRO_OFF, "fl"), "all8": evaluate_set(all_eval, BASELINE_LEGAL_B20_M125_DRO_OFF, "fl")},
        "candidate_best_portrait": {"tuning": evaluate_set(tuning_eval, fl_best_portrait, "fl"), "holdout": evaluate_set(holdout_eval, fl_best_portrait, "fl"), "all8": evaluate_set(all_eval, fl_best_portrait, "fl")},
        "candidate_winner": {"tuning": evaluate_set(tuning_eval, fl_cand, "fl"), "holdout": evaluate_set(holdout_eval, fl_cand, "fl"), "all8": evaluate_set(all_eval, fl_cand, "fl")},
    }

    # 6. Robustness / Gain-Scale Sensitivity Check (±20% WB/Sat gain assumption)
    sensitivity = {}
    for label, gscale in (("minus_20pct", 0.8), ("nominal", 1.0), ("plus_20pct", 1.2)):
        sensitivity[label] = {
            "clear_tuning_cand_de00": evaluate_set(tuning_eval, clear_cand, "clear", gain_scale=gscale)["de00_mean"],
            "clear_holdout_cand_de00": evaluate_set(holdout_eval, clear_cand, "clear", gain_scale=gscale)["de00_mean"],
            "clear_holdout_base_de00": evaluate_set(holdout_eval, BASELINE_LEGAL_B20_M125, "clear", gain_scale=gscale)["de00_mean"],
            "fl_tuning_cand_de00": evaluate_set(tuning_eval, fl_cand, "fl", gain_scale=gscale)["de00_mean"],
            "fl_holdout_cand_de00": evaluate_set(holdout_eval, fl_cand, "fl", gain_scale=gscale)["de00_mean"],
            "fl_holdout_base_de00": evaluate_set(holdout_eval, BASELINE_LEGAL_B20_M125, "fl", gain_scale=gscale)["de00_mean"],
        }

    # 7. Render 4-column comparison PNG strips for ALL 8 scenes × 2 looks (16 strips)
    print("\nRendering 16 comparison strips inside renders/...")
    rendered_files: list[str] = []
    stock_c_map = {r["scene_id"]: r for r in eval_clear["stock_as_shot"]["all8"]["per_scene"]}
    base_c_map = {r["scene_id"]: r for r in eval_clear["baseline_legal_b20_m125"]["all8"]["per_scene"]}
    cand_c_map = {r["scene_id"]: r for r in eval_clear["candidate_winner"]["all8"]["per_scene"]}
    stock_f_map = {r["scene_id"]: r for r in eval_fl["stock_as_shot"]["all8"]["per_scene"]}
    base_f_map = {r["scene_id"]: r for r in eval_fl["baseline_legal_b20_m125"]["all8"]["per_scene"]}
    cand_f_map = {r["scene_id"]: r for r in eval_fl["candidate_winner"]["all8"]["per_scene"]}

    for sc in all_eval:
        fc = RENDERS_DIR / f"CLEAR_{sc.scene_id}_{sc.split}_compare.png"
        render_comparison_strip(
            sc, BASELINE_LEGAL_B20_M125, clear_cand, "clear",
            base_c_map[sc.scene_id], cand_c_map[sc.scene_id], stock_c_map[sc.scene_id], fc,
        )
        rendered_files.append(str(fc.relative_to(OUT_DIR)).replace("\\", "/"))

        ff = RENDERS_DIR / f"FL_{sc.scene_id}_{sc.split}_compare.png"
        render_comparison_strip(
            sc, BASELINE_LEGAL_B20_M125, fl_cand, "fl",
            base_f_map[sc.scene_id], cand_f_map[sc.scene_id], stock_f_map[sc.scene_id], ff,
        )
        rendered_files.append(str(ff.relative_to(OUT_DIR)).replace("\\", "/"))

    # 8. Post-run SHA-256 verification of all 8 authorized OOC JPEGs
    sha_post: dict[str, str] = {}
    all_unchanged = True
    for sid in ALL_SCENE_IDS:
        p = OOC_DIR / f"P17B_{sid}_ooc.jpg"
        sha_post[sid] = sha256_file(p)
        if sha_post[sid] != sha_pre[sid]:
            all_unchanged = False
    assert all_unchanged, "FATAL: Source OOC JPEG SHA-256 changed!"
    print("Source OOC JPEG SHA-256 post-run: 8/8 IDENTICAL (100% read-only)")

    # 9. Emit recipes_candidate.json
    payload = {
        "schema_version": "phase22b-native-recipe/1.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "evidence_tier": EVIDENCE_TIER,
        "status": "CANDIDATE",
        "governance": {
            "offline_rd": "ACTIVE",
            "community_research": "ACTIVE",
            "color_design_freeze": "ACTIVE",
            "firmware_engineering": "FROZEN",
            "real_camera_deployment": "NO-GO",
            "isp_sync_gate": 0,
            "freeze_verified_count": engine.freeze_status["verified_count"],
            "freeze_expected_count": engine.freeze_status["expected_count"],
        },
        "camera_target": "Sony ILCE-7C FW 2.03",
        "imaging_edge_desktop_edit_status": {
            "installed_on_pc": False,
            "sony_program_dirs_found": 0,
            "sony_registry_uninstall_entries": 0,
            "active_verification_level": "LEVEL_B_OFFLINE_SIMULATION",
        },
        "official_ilce7c_parameter_space": {
            "creative_styles_all_13": list(ALL_OFFICIAL_ILCE7C_STYLES),
            "creative_styles_searched": list(VALID_STYLES),
            "style_box_slots": "1-6",
            "contrast_range": [-3, 3],
            "saturation_range": [-3, 3],
            "sharpness_range": [-3, 3],
            "wb_shift_ab_range": [-7.0, 7.0],
            "wb_shift_ab_step": 0.5,
            "wb_shift_ab_steps_count": 29,
            "wb_shift_gm_range": [-7.0, 7.0],
            "wb_shift_gm_step": 0.25,
            "wb_shift_gm_steps_count": 57,
            "dro_options": list(VALID_DRO),
            "compatibility_constraints": [
                "Creative Style fixed to Standard (disabled) when Picture Profile != Off",
                "Creative Style fixed to Standard (disabled) when Picture Effect != Off or Intelligent Auto",
                "DRO/Auto HDR fixed to Off when Picture Profile != Off or Picture Effect != Off",
                "Keep Picture Profile = Off and Picture Effect = Off for native Creative Style stills workflow",
            ],
        },
        "targets": {
            "clear": {
                "display_name": "HOANG CLEAR v5.1 / v5 Commercial (JPEG Engine default 75%)",
                "lut_rel_path": "lut/CLEAR/jpeg_first_05/HOANG_CLEAR_v5_Commercial_JPEG_33.cube",
                "lut_sha256": sha256_file(REPO_ROOT / "lut/CLEAR/jpeg_first_05/HOANG_CLEAR_v5_Commercial_JPEG_33.cube"),
                "strength": CLEAR_TARGET_STRENGTH,
                "double_attenuation": False,
            },
            "fl": {
                "display_name": "HOANG FL-inspired v5 Soft Film (JPEG Engine default 100%)",
                "lut_rel_path": "lut/FL_INSPIRED/v5_candidates/HOANG_FL_v5_SoftFilm_JPEG_33.cube",
                "lut_sha256": sha256_file(REPO_ROOT / "lut/FL_INSPIRED/v5_candidates/HOANG_FL_v5_SoftFilm_JPEG_33.cube"),
                "strength": FL_TARGET_STRENGTH,
                "double_attenuation": False,
            },
        },
        "dataset_split": {
            "tuning_ids": list(TUNING_IDS),
            "holdout_ids": list(HOLDOUT_IDS),
            "opt_long_edge_px": OPT_LONG_EDGE,
            "eval_long_edge_px": EVAL_LONG_EDGE,
            "scenes_metadata": [
                {
                    "scene_id": sc.scene_id,
                    "manifest_id": sc.manifest_id,
                    "split": sc.split,
                    "label": sc.label,
                    "shot_state_from_exif_makernote": sc.shot_recipe.to_dict(),
                    "exif_raw_details": sc.shot_meta,
                    "estimated_dro_auto_level": round(sc.auto_dro_lv, 3),
                    "ooc_sha256_pre": sha_pre[sc.scene_id],
                    "ooc_sha256_post": sha_post[sc.scene_id],
                    "sha256_unchanged": sha_pre[sc.scene_id] == sha_post[sc.scene_id],
                }
                for sc in all_eval
            ],
            "all_8_ooc_sha256_unchanged": all_unchanged,
        },
        "simulator_model_constants_level_b": {
            "caveat": "Approximation of Sony BIONZ X Creative Style / WB Shift / DRO controls — NOT proprietary Sony ISP DSP.",
            "k_ab_per_unit": 0.030,
            "k_gm_per_unit": 0.026,
            "contrast_sin_amp_per_step": 0.028,
            "saturation_log_per_step": 0.068,
            "dro_lift_coeff_per_level": 0.056,
            "dro_global_vs_local_split": [0.75, 0.25],
            "sharpness_usm_gain_per_step": 0.042,
            "style_params_relative_to_standard": STYLE_PARAMS,
            "objective_weights": {"overall_de00": 1.0, "skin_de00": 0.40, "highlight_de00": 0.30, "neutral_de00": 0.15, "clip_excess_penalty": 0.12},
            "sanity_checks": sanity,
        },
        "recipes": {
            "william_baseline_midpoint_ref_nonlegal": BASELINE_MIDPOINT_REF.to_dict(),
            "william_baseline_legal_b20_m125": BASELINE_LEGAL_B20_M125.to_dict(),
            "william_baseline_legal_b25_m125": BASELINE_LEGAL_B25_M125.to_dict(),
            "william_baseline_legal_b20_m125_dro_off": BASELINE_LEGAL_B20_M125_DRO_OFF.to_dict(),
            "hoang_clear_native_candidate": {
                "label": "HOANG CLEAR Native Sony Recipe (CANDIDATE)",
                "evidence_tier": EVIDENCE_TIER,
                "recipe": clear_cand.to_dict(),
                "best_portrait_kept_alternative": clear_best_portrait.to_dict(),
                "optimization_stats": opt_clear["search_stats"],
                "per_style_optima_tuning": opt_clear["per_style_optima"],
            },
            "hoang_fl_native_candidate": {
                "label": "HOANG FL Native Sony Recipe (CANDIDATE)",
                "evidence_tier": EVIDENCE_TIER,
                "recipe": fl_cand.to_dict(),
                "best_portrait_kept_alternative": fl_best_portrait.to_dict(),
                "optimization_stats": opt_fl["search_stats"],
                "per_style_optima_tuning": opt_fl["per_style_optima"],
            },
        },
        "evaluation_highres_900px": {
            "clear_target_75pct": eval_clear,
            "fl_target_100pct": eval_fl,
        },
        "sensitivity_gain_scale_pm20pct": sensitivity,
        "rendered_comparison_strips": rendered_files,
    }

    out_json = OUT_DIR / "recipes_candidate.json"
    out_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # 10. Print crisp summary
    def _line(name: str, block: dict[str, Any]) -> str:
        t, h = block["tuning"], block["holdout"]
        return (
            f"  {name:32s} | TUNING dE00={t['de00_mean']:.3f} MAE={t['mae_u8_mean']:.2f} "
            f"(skin={t['regions_de00_mean']['skin']}, hi={t['regions_de00_mean']['highlights']}) | "
            f"HOLDOUT dE00={h['de00_mean']:.3f} MAE={h['mae_u8_mean']:.2f} "
            f"(skin={h['regions_de00_mean']['skin']}, hi={h['regions_de00_mean']['highlights']})"
        )

    print("\n=== SUMMARY: CLEAR v5.1 (75%) ===")
    print("  Winner:", clear_cand.short_str())
    print("  Best Portrait-kept:", clear_best_portrait.short_str())
    for k in ("stock_as_shot", "baseline_midpoint_ref_nonlegal", "baseline_legal_b20_m125", "baseline_legal_b25_m125", "baseline_legal_b20_m125_dro_off", "candidate_best_portrait", "candidate_winner"):
        print(_line(k, eval_clear[k]))

    print("\n=== SUMMARY: FL-inspired Soft Film (100%) ===")
    print("  Winner:", fl_cand.short_str())
    print("  Best Portrait-kept:", fl_best_portrait.short_str())
    for k in ("stock_as_shot", "baseline_midpoint_ref_nonlegal", "baseline_legal_b20_m125", "baseline_legal_b25_m125", "baseline_legal_b20_m125_dro_off", "candidate_best_portrait", "candidate_winner"):
        print(_line(k, eval_fl[k]))

    print("\n=== SENSITIVITY (±20% gain scale) ===")
    for k, v in sensitivity.items():
        print(f"  {k:12s}: {v}")

    print(f"\nWrote {out_json} and {len(rendered_files)} PNG strips in {RENDERS_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
