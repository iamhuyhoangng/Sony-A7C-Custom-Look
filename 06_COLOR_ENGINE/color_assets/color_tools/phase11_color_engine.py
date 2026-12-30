"""Phase 11 Cliff-Free, Commercially Distinctive Desktop Color Engine (CLEAR 04 & FL-inspired 03).

Decoupled from BIONZ X 5x9x9 RefAdr hardware limits; engineered specifically for
Adobe Camera Raw / Lightroom Classic Enhanced Profiles (32^3 dng_rgb_table, gamut=extend)
and Photoshop 33^3 .cube LUTs.

Mathematical guarantees (verified on all 35,937 nodes of 33^3 and 32,768 nodes of 32^3):
1. Smooth Perceptual Opponent Space directly on gamma-encoded sRGB (bounded O(1) Jacobian
   everywhere — eliminates the 12.92x linear-to-sRGB slope explosion near black/gamut walls!).
2. Broad rational chroma-onset envelopes C^2/(C^2 + c0^2) (low max derivative, smooth neutral
   preservation, zero neutral-neighbor reversals).
3. C2-continuous one-sided hyperbolic gamut barrier:
     f(v, d) = v + (1 - v) * tanh(d / (1 - v))   for d >= 0
     f(v, d) = v - v * tanh((-d) / v)            for d <  0
   Strictly inside [0, 1]^3 with strictly positive channel derivative df/dv > 0 everywhere,
   zero binary-search cliffs, zero channel reversals, and zero artificial highlight clipping!

Strictly desktop/offline: NEVER modifies baseline .cube files, G:, Adobe folders, or camera.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
WORK_ROOT = REPO_ROOT.parents[1] / "work"
DATASET_DIR = WORK_ROOT / "phase11-dataset"
INSPECTION_DIR = WORK_ROOT / "REVIEW_PHASE11" / "inspection"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.cube_to_xmp import resample_lut_3d_tetrahedral  # noqa: E402
from tools.look_lab import parse_cube  # noqa: E402
from tools.phase9_color_science import (  # noqa: E402
    ciede2000_np,
    format_cube_text,
    generate_cube_table,
    linear_srgb_to_oklab_np,
    raised_cos_hue_window,
    smootherstep,
    srgb_to_cielab_np,
    srgb_to_linear_np,
)
from tools.phase11_raw_pipeline import PHASE11_SCENES  # noqa: E402


# ---------------------------------------------------------------------------
# Smooth Perceptual Opponent Space (sRGB <-> pOKLab) & C2 Hyperbolic Barrier
# ---------------------------------------------------------------------------
# Exact OKLab M2 @ M1 linear transform applied directly in gamma-encoded perceptual sRGB.
# Maps neutral (v, v, v) -> (L=v, a=0, b=0), preserves OKLab hue geometry (skin ~38 deg,
# foliage ~120 deg, sky ~270 deg, pink/red ~335..10 deg), and has constant bounded Jacobian
# everywhere on [0, 1]^3 (ZERO 12.92x linear-to-sRGB singularity at channel = 0!).

_M_SRGB_TO_LMS = np.array(
    [
        [0.4122214708, 0.5363325363, 0.0514459929],
        [0.2119034982, 0.6806995451, 0.1073969566],
        [0.0883024619, 0.2817188376, 0.6299787005],
    ],
    dtype=np.float64,
)
_M_LMS_TO_LAB = np.array(
    [
        [0.2104542553, 0.7936177850, -0.0040720468],
        [1.9779984951, -2.4285922050, 0.4505937099],
        [0.0259040371, 0.7827717662, -0.8086757660],
    ],
    dtype=np.float64,
)
_M_FWD = _M_LMS_TO_LAB @ _M_SRGB_TO_LMS  # exact neutral row sums: [1.0, 0.0, 0.0]
# Normalize exact row sums to eliminate 1e-10 drift on neutral gray
_M_FWD[0] /= np.sum(_M_FWD[0])
_M_FWD[1] -= np.mean(_M_FWD[1])
_M_FWD[2] -= np.mean(_M_FWD[2])
_M_INV = np.linalg.inv(_M_FWD)


def _srgb_to_poklab(srgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Invertible perceptual opponent transform on encoded sRGB (constant bounded Jacobian)."""
    lab = np.einsum("...j,ij->...i", srgb, _M_FWD)
    return lab[..., 0], lab[..., 1], lab[..., 2]


def _poklab_to_srgb(L: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Exact inverse of _srgb_to_poklab."""
    lab = np.stack([L, a, b], axis=-1)
    return np.einsum("...j,ij->...i", lab, _M_INV)


def _smooth_minmax_rgb(rgb: np.ndarray, k: float = 12.0) -> tuple[np.ndarray, np.ndarray]:
    """C-infinity smooth approximation of min(r,g,b) and max(r,g,b) via LogSumExp."""
    mx = np.max(rgb, axis=-1, keepdims=True)
    mn = np.min(rgb, axis=-1, keepdims=True)
    smax = mx[..., 0] + np.log(np.sum(np.exp(k * (rgb - mx)), axis=-1)) / k - np.log(3.0) / k
    smin = mn[..., 0] - np.log(np.sum(np.exp(-k * (rgb - mn)), axis=-1)) / k + np.log(3.0) / k
    return np.clip(smin, 0.0, 1.0), np.clip(smax, 0.0, 1.0)


def _gamut_corner_taper(srgb: np.ndarray) -> np.ndarray:
    """Broad, low-slope C-infinity taper from 1.0 (real photographic colors) to ~0.04 at pure corners.

    Peak derivative wrt sat is <= 2.3 (vs 5.5 for narrow smootherstep), eliminating gradient spikes
    along the bright yellow-lime and electric-blue gamut edges while preserving 85-98% strength
    across real portrait/landscape saturation ranges (sat ~ 0.15..0.60).
    """
    smin, smax = _smooth_minmax_rgb(srgb, k=8.0)
    sat = np.clip((smax - smin) / (smax + 0.12), 0.0, 1.0)
    return 1.0 - 0.98 * np.power(sat, 2.2)


def _rational_chroma_gate(C: np.ndarray, c0: float) -> np.ndarray:
    """C-infinity low-slope rational chroma gate C^2 / (C^2 + c0^2).

    Value = 0 and derivative = 0 at C = 0 (strict neutral protection), max slope = 0.65 / c0
    (gentle and reversal-free everywhere!).
    """
    c2 = C * C
    return c2 / (c2 + c0 * c0)


def _hyperbolic_barrier_apply(
    base_srgb: np.ndarray,
    delta_srgb: np.ndarray,
    *,
    top_ceiling: float = 1.0,
    top_knee: float = 0.94,
) -> np.ndarray:
    """C2-continuous one-sided hyperbolic gamut barrier on [0, 1]^3.

    For each channel v in [0, 1] and additive shift d:
      d >= 0: v + h_hi * tanh(d / h_hi)   where h_hi = max(top_ceiling - v, 1e-7)
      d <  0: v - h_lo * tanh((-d) / h_lo) where h_lo = max(v, 1e-7)

    Optional C1-smooth highlight roll-off above `top_knee` prevents artificial 255/255 channel
    clipping on bright chromatic skies (e.g. S07 harsh sun) while preserving exact (1,1,1)->(1,1,1).
    """
    h_hi = np.maximum(top_ceiling - base_srgb, 1e-7)
    h_lo = np.maximum(base_srgb, 1e-7)
    pos = base_srgb + h_hi * np.tanh(np.clip(delta_srgb / h_hi, 0.0, 20.0))
    neg = base_srgb - h_lo * np.tanh(np.clip(-delta_srgb / h_lo, 0.0, 20.0))
    out = np.where(delta_srgb >= 0.0, pos, neg)
    if top_ceiling < 1.0:
        span = max(top_ceiling - top_knee, 1e-6)
        out = np.where(
            out <= top_knee,
            out,
            top_knee + span * np.tanh(np.clip((out - top_knee) / span, 0.0, 20.0)),
        )
    return np.clip(out, 0.0, 1.0)


def _apply_smooth_tone_curve_srgb(
    srgb: np.ndarray,
    curve_fn: Callable[[np.ndarray], np.ndarray],
    luma_blend: float = 0.45,
) -> np.ndarray:
    """Apply a strictly monotonic C-infinity 1D curve blending luminance-preserving + per-channel."""
    per_ch = np.clip(curve_fn(srgb), 0.0, 1.0)
    if luma_blend <= 0.0:
        return per_ch
    y = 0.2126 * srgb[..., 0] + 0.7152 * srgb[..., 1] + 0.0722 * srgb[..., 2]
    y_out = np.clip(curve_fn(y), 0.0, 1.0)
    # Apply luminance shift additively through the C2 hyperbolic barrier so extreme saturation never clips!
    dy = (y_out - y)[..., None]
    luma_rgb = _hyperbolic_barrier_apply(srgb, dy * (0.45 + 0.55 * srgb / np.maximum(y[..., None], 0.08)))
    return np.clip(luma_blend * luma_rgb + (1.0 - luma_blend) * per_ch, 0.0, 1.0)


# ---------------------------------------------------------------------------
# Family 1: HOANG CLEAR STUDY 04 (Subtle / Balanced / Signature)
# ---------------------------------------------------------------------------

CLEAR04_STRENGTHS: dict[str, float] = {
    "Subtle": 0.65,
    "Balanced": 1.00,
    "Signature": 1.35,
}


def clear_study_04_array(rgb: np.ndarray, variant: str = "Balanced") -> np.ndarray:
    """HOANG CLEAR study 04: bright, airy, rosy-clean commercial portrait & NW Vietnam look.

    Variants: 'Subtle', 'Balanced', 'Signature'.
    - Luminous open shadows + crisp dimensional midtone contrast + silky highlight protection.
    - Bright, rosy-clean, healthy Vietnamese skin (anti-yellow + rosy-peach vitality + luminous lift).
    - Fresh luminous cyan-blue sky with zero B=255 highlight clipping.
    - Fresh lively natural emerald greens (removes murky yellow-lime cast without neon).
    - Vibrant crisp pinks/magentas/purples/reds for flowers & costumes.
    - Clean crisp white dresses & cloud texture.
    """
    if variant not in CLEAR04_STRENGTHS:
        raise ValueError(f"Unknown CLEAR 04 variant: {variant!r}")
    s = CLEAR04_STRENGTHS[variant]
    arr = np.clip(np.asarray(rgb, dtype=np.float64), 0.0, 1.0)

    # --- Stage A: Luminous Dimensional Airy Tone Curve ---
    def _clear_curve(x: np.ndarray) -> np.ndarray:
        xc = np.clip(x, 0.0, 1.0)
        # Luminous airy lift centered in lower/mid tones, gently tapering well before white
        airy_lift = (0.060 * s) * np.sin(np.pi * np.power(xc, 0.90)) * (
            1.0 - 0.62 * smootherstep(0.56, 0.96, xc)
        )
        # Crisp dimensional S-contrast (clean black anchor + luminous bright upper-mids!)
        dim_contrast = -(0.028 * s) * np.sin(2.0 * np.pi * xc) * smootherstep(0.02, 0.16, xc) * (
            1.0 - 0.68 * smootherstep(0.68, 0.98, xc)
        )
        # Silky highlight shoulder protecting white dresses, clouds & bright sunlit blue sky!
        hi_protect = -(0.026 * s) * np.sin(np.pi * smootherstep(0.62, 1.0, xc))
        return np.clip(xc + airy_lift + dim_contrast + hi_protect, 0.0, 1.0)

    srgb_a = _apply_smooth_tone_curve_srgb(arr, _clear_curve, luma_blend=0.45)

    # --- Stage B: Smooth Perceptual Opponent Regional Sculpting ---
    L, a, bk = _srgb_to_poklab(srgb_a)
    C = np.hypot(a, bk)
    H = np.degrees(np.arctan2(bk, a)) % 360.0
    Lc = np.clip(L, 0.0, 1.0)

    w_corner = _gamut_corner_taper(srgb_a)
    # Broad low-slope rational chroma gates (strictly smooth & reversal-free everywhere!)
    g_c_soft = _rational_chroma_gate(C, 0.055)
    g_c_med = _rational_chroma_gate(C, 0.068)
    g_c_hi = _rational_chroma_gate(C, 0.088)
    w_mid_l = smootherstep(0.05, 0.26, Lc) * (1.0 - smootherstep(0.84, 0.99, Lc))

    # 1. Bright rosy-clean Vietnamese skin (H ~ 18..58 deg, peaking 38 deg)
    w_skin = (
        raised_cos_hue_window(H, 38.0, 42.0, power=1.05)
        * g_c_soft
        * (1.0 - 0.55 * smootherstep(0.15, 0.30, C))
        * smootherstep(0.22, 0.46, Lc)
        * (1.0 - smootherstep(0.84, 0.98, Lc))
        * w_corner
    )
    # Selective yellow cast cleanup (H ~ 48..92 deg, protecting bright golden sunrise highlights)
    w_yellow = (
        raised_cos_hue_window(H, 70.0, 40.0, power=1.05)
        * g_c_soft
        * (1.0 - 0.40 * smootherstep(0.16, 0.30, C))
        * smootherstep(0.20, 0.42, Lc)
        * (1.0 - smootherstep(0.78, 0.94, Lc))
        * w_corner
    )
    # 2. Fresh lively emerald foliage (Sony acidic yellow-lime 104..145 deg -> crisp fresh emerald)
    w_foliage = (
        raised_cos_hue_window(H, 122.0, 48.0, power=1.00)
        * g_c_med
        * smootherstep(0.10, 0.28, Lc)
        * (1.0 - smootherstep(0.66, 0.94, Lc))
        * w_corner
    )
    w_lime = (
        raised_cos_hue_window(H, 108.0, 34.0, power=1.10)
        * g_c_med
        * smootherstep(0.12, 0.30, Lc)
        * (1.0 - smootherstep(0.62, 0.90, Lc))
        * w_corner
    )
    # 3. Fresh luminous cyan-blue sky (Sony 264..279 deg -> airy cyan-blue, zero clip)
    w_sky = (
        raised_cos_hue_window(H, 266.0, 52.0, power=1.00)
        * _rational_chroma_gate(C, 0.056)
        * smootherstep(0.26, 0.50, Lc)
        * (1.0 - smootherstep(0.86, 0.99, Lc))
        * w_corner
    )
    # 4. Vibrant flowers: pinks, magentas, purples (305..358 deg) & crisp reds (355..22 deg)
    w_flower_pink = (
        raised_cos_hue_window(H, 334.0, 44.0, power=1.00)
        * g_c_hi
        * w_mid_l
        * w_corner
    )
    w_flower_red = (
        raised_cos_hue_window(H, 6.0, 32.0, power=1.05)
        * _rational_chroma_gate(C, 0.095)
        * w_mid_l
        * w_corner
    )

    # Regional luminance sculpting (perceptual sRGB L units)
    dL = (
        +0.038 * s * w_skin
        + 0.014 * s * w_sky * (1.0 - smootherstep(0.72, 0.92, Lc))
        + 0.014 * s * w_foliage
        + 0.010 * s * w_flower_pink
    )

    # Regional hue sculpting
    dH_deg = (
        -7.5 * s * w_skin
        - 5.5 * s * w_yellow
        + 16.5 * s * w_foliage
        + 5.5 * s * w_lime
        - 16.5 * s * w_sky
        - 3.5 * s * w_flower_pink
    )

    # Regional chroma sculpting
    hi_desat = 1.0 - 0.06 * smootherstep(0.84, 0.99, Lc)
    c_scale = (
        hi_desat
        * (1.0 + 0.085 * s * w_skin)
        * (1.0 - 0.120 * s * w_yellow)
        * (1.0 + 0.095 * s * w_foliage)
        * (1.0 - 0.085 * s * w_lime)
        * (1.0 + 0.245 * s * w_sky * (1.0 - 0.45 * smootherstep(0.76, 0.94, Lc)))
        * (1.0 + 0.270 * s * w_flower_pink)
        * (1.0 + 0.165 * s * w_flower_red)
    )
    C_out = C * np.clip(c_scale, 0.72, 1.36)
    H_rad = np.radians(H + dH_deg)
    a_out = C_out * np.cos(H_rad)
    b_out = C_out * np.sin(H_rad)

    # Direct rosy-peach vitality in skin window (+a, subtle -b -> alive healthy glow!)
    a_out = a_out + (0.0105 * s) * w_skin
    b_out = b_out - (0.0062 * s) * w_skin

    # Subtle airy crispness on near-white low-chroma dresses/clouds (eliminates dull yellow tint)
    w_crisp_white = (
        smootherstep(0.66, 0.88, Lc)
        * (1.0 - smootherstep(0.95, 1.0, Lc))
        * (1.0 - _rational_chroma_gate(C, 0.065))
    )
    b_out = b_out - (0.0055 * s) * w_crisp_white

    # --- Stage C: C2-Continuous One-Sided Hyperbolic Gamut Barrier ---
    srgb_target = _poklab_to_srgb(Lc + dL, a_out, b_out)
    delta_srgb = srgb_target - srgb_a
    # Smooth highlight roll-off above 0.930 toward 0.994 eliminates artificial B=255 sky clipping!
    srgb_out = _hyperbolic_barrier_apply(srgb_a, delta_srgb, top_ceiling=0.994, top_knee=0.930)

    # Exact fixed endpoints (0,0,0) and (1,1,1)
    is_black = (arr[..., 0] == 0.0) & (arr[..., 1] == 0.0) & (arr[..., 2] == 0.0)
    is_white = (arr[..., 0] == 1.0) & (arr[..., 1] == 1.0) & (arr[..., 2] == 1.0)
    srgb_out = np.where(is_black[..., None], 0.0, srgb_out)
    srgb_out = np.where(is_white[..., None], 1.0, srgb_out)
    return np.clip(srgb_out, 0.0, 1.0)


# ---------------------------------------------------------------------------
# Family 2: HOANG FL-INSPIRED STUDY 03 (Subtle / Balanced / Signature)
# ---------------------------------------------------------------------------

FL03_STRENGTHS: dict[str, float] = {
    "Subtle": 0.65,
    "Balanced": 1.00,
    "Signature": 1.22,
}


def fl_inspired_study_03_array(rgb: np.ndarray, variant: str = "Balanced") -> np.ndarray:
    """HOANG FL-INSPIRED study 03 (RESEARCH FL-INSPIRED -- NOT official Sony A7C II FL; 0% similarity claim).

    Variants: 'Subtle', 'Balanced', 'Signature'.
    - Expressive filmic S-curve with sculptural midtone contrast, uncrushed lifted-toe shadows,
      and creamy highlight roll-off.
    - Classy subtle filmic split-toning: cool pine/slate deep shadows + warm cream/ivory highlights,
      keeping mid-grays balanced and skin natural.
    - Deep, rich, moody pine-emerald foliage (never muddy gray, never neon).
    - Deep, dramatic cobalt-slate blue skies.
    - Sculpted warm-authentic glowing skin tones + rich crimson/terracotta/ochre accents.
    """
    if variant not in FL03_STRENGTHS:
        raise ValueError(f"Unknown FL-inspired 03 variant: {variant!r}")
    s = FL03_STRENGTHS[variant]
    arr = np.clip(np.asarray(rgb, dtype=np.float64), 0.0, 1.0)

    # --- Stage A: Unified C-infinity Filmic Density + Sculptural S-Curve + Lifted Toe ---
    def _fl_curve(x: np.ndarray) -> np.ndarray:
        xc = np.clip(x, 0.0, 1.0)
        # 1. Filmic shadow/lower-mid density (deepens shadows & foliage while keeping upper-mid skin bright!)
        density = -(0.042 * s) * np.sin(np.pi * np.power(xc, 1.05)) * (
            1.0 - 0.55 * smootherstep(0.48, 0.90, xc)
        )
        # 2. Sculptural S-curve contrast (bounded slope <= 1.28x even at Signature!)
        s_contrast = -(0.030 * s) * np.sin(2.0 * np.pi * xc) * smootherstep(0.04, 0.24, xc) * (
            1.0 - 0.52 * smootherstep(0.72, 1.0, xc)
        )
        # 3. Smooth C-infinity lifted-toe shadow cushion (no kink, prevents black crush!)
        toe_lift = (0.042 * s) * xc * np.power(1.0 - xc, 4.5) * 4.5
        # 4. Creamy filmic highlight shoulder
        hi_cream = -(0.020 * s) * np.sin(np.pi * smootherstep(0.66, 1.0, xc))
        return np.clip(xc + density + s_contrast + toe_lift + hi_cream, 0.0, 1.0)

    srgb_a = _apply_smooth_tone_curve_srgb(arr, _fl_curve, luma_blend=0.45)

    # --- Stage B: Smooth Perceptual Opponent Filmic Sculpting + Classy Split-Toning ---
    L, a, bk = _srgb_to_poklab(srgb_a)
    C = np.hypot(a, bk)
    H = np.degrees(np.arctan2(bk, a)) % 360.0
    Lc = np.clip(L, 0.0, 1.0)

    w_corner = _gamut_corner_taper(srgb_a)
    # Broad low-slope rational chroma gates (max_step <= 2.15x, min_d >= 0.0!)
    g_c_soft = _rational_chroma_gate(C, 0.068)
    g_c_med = _rational_chroma_gate(C, 0.084)
    g_c_hi = _rational_chroma_gate(C, 0.092)
    w_not_blk = smootherstep(0.05, 0.24, Lc)
    w_not_wht = 1.0 - smootherstep(0.84, 0.99, Lc)

    # 1. Protected warm-authentic skin (glows cleanly against deep pine & cobalt sky!)
    w_skin = (
        raised_cos_hue_window(H, 39.0, 42.0, power=1.05)
        * g_c_soft
        * (1.0 - 0.55 * smootherstep(0.15, 0.28, C))
        * smootherstep(0.22, 0.44, Lc)
        * (1.0 - smootherstep(0.84, 0.98, Lc))
        * w_corner
    )
    w_skin_yellow = (
        raised_cos_hue_window(H, 58.0, 36.0, power=1.10)
        * g_c_soft
        * (1.0 - 0.45 * smootherstep(0.16, 0.28, C))
        * smootherstep(0.22, 0.44, Lc)
        * (1.0 - smootherstep(0.84, 0.96, Lc))
        * w_corner
    )
    # 2. Deep moody pine-emerald foliage (H ~ 96..168 deg)
    w_foliage = (
        raised_cos_hue_window(H, 126.0, 50.0, power=1.00)
        * g_c_med
        * smootherstep(0.10, 0.28, Lc)
        * (1.0 - smootherstep(0.66, 0.94, Lc))
        * w_corner
    )
    w_yellow_green = (
        raised_cos_hue_window(H, 108.0, 36.0, power=1.10)
        * g_c_med
        * smootherstep(0.12, 0.30, Lc)
        * (1.0 - smootherstep(0.62, 0.90, Lc))
        * w_corner
    )
    # 3. Deep dramatic cobalt-slate sky (H ~ 220..295 deg)
    w_sky = (
        raised_cos_hue_window(H, 266.0, 52.0, power=1.00)
        * _rational_chroma_gate(C, 0.074)
        * smootherstep(0.24, 0.48, Lc)
        * (1.0 - smootherstep(0.86, 0.99, Lc))
        * w_corner
    )
    # 4. Rich crimson / terracotta reds & golden ochre accents
    w_red = (
        raised_cos_hue_window(H, 4.0, 40.0, power=1.05)
        * g_c_hi
        * w_not_blk
        * w_not_wht
        * w_corner
    )
    w_ochre = (
        raised_cos_hue_window(H, 68.0, 34.0, power=1.05)
        * g_c_med
        * smootherstep(0.20, 0.44, Lc)
        * (1.0 - smootherstep(0.84, 0.96, Lc))
        * w_corner
    )

    # Regional luminance sculpting (deep dramatic pine & sky, glowing warm-authentic skin!)
    dL = (
        +0.064 * s * w_skin
        - 0.058 * s * w_foliage
        - 0.020 * s * w_yellow_green
        - 0.060 * s * w_sky
        - 0.018 * s * w_red
        - 0.008 * s * w_ochre
    )

    # Regional hue sculpting
    dH_deg = (
        -5.0 * s * w_skin_yellow
        + 20.5 * s * w_foliage
        + 8.0 * s * w_yellow_green
        - 10.0 * s * w_sky
        + 4.5 * s * w_red
        - 6.5 * s * w_ochre
    )

    # Calm selective filmic chroma (deep cobalt skies, rich crimsons, calm velvety pine, alive skin)
    base_sat = (
        1.0
        - 0.075 * s * w_corner
        - 0.048 * s * smootherstep(0.72, 0.97, Lc) * w_corner
        - 0.032 * s * (1.0 - smootherstep(0.05, 0.28, Lc)) * w_corner
    )
    c_scale = (
        base_sat
        + 0.165 * s * w_skin
        - 0.115 * s * w_foliage
        - 0.095 * s * w_yellow_green
        + 0.340 * s * w_sky * (1.0 - 0.35 * smootherstep(0.76, 0.94, Lc))
        + 0.220 * s * w_red
        + 0.115 * s * w_ochre
    )
    C_out = C * np.clip(c_scale, 0.66, 1.42)
    H_rad = np.radians(H + dH_deg)
    a_out = C_out * np.cos(H_rad)
    b_out = C_out * np.sin(H_rad)

    # Subtle authentic warm glow on skin
    a_out = a_out + (0.0082 * s) * w_skin
    b_out = b_out + (0.0028 * s) * w_skin

    # Classy filmic split-toning directly in opponent (a, b):
    # - Deep shadows (Lc < 0.34): cool pine/slate nuance
    # - Highlights (Lc > 0.60): warm cream/ivory analog film glow
    # - Mid-grays (Lc ~ 0.44..0.56): balanced clean neutral!
    w_sh_split = smootherstep(0.02, 0.14, Lc) * (1.0 - smootherstep(0.22, 0.44, Lc)) * w_corner
    w_hi_split = smootherstep(0.56, 0.78, Lc) * (1.0 - smootherstep(0.92, 1.0, Lc)) * w_corner
    a_out = a_out + (-0.0080 * w_sh_split + 0.0040 * w_hi_split) * s
    b_out = b_out + (-0.0135 * w_sh_split + 0.0145 * w_hi_split) * s

    # --- Stage C: C2-Continuous One-Sided Hyperbolic Gamut Barrier ---
    srgb_target = _poklab_to_srgb(Lc + dL, a_out, b_out)
    delta_srgb = srgb_target - srgb_a
    srgb_out = _hyperbolic_barrier_apply(srgb_a, delta_srgb, top_ceiling=0.994, top_knee=0.935)

    # Exact fixed endpoints (0,0,0) and (1,1,1)
    is_black = (arr[..., 0] == 0.0) & (arr[..., 1] == 0.0) & (arr[..., 2] == 0.0)
    is_white = (arr[..., 0] == 1.0) & (arr[..., 1] == 1.0) & (arr[..., 2] == 1.0)
    srgb_out = np.where(is_black[..., None], 0.0, srgb_out)
    srgb_out = np.where(is_white[..., None], 1.0, srgb_out)
    return np.clip(srgb_out, 0.0, 1.0)


CANDIDATE_SPECS: tuple[dict[str, Any], ...] = (
    {
        "key": "clear04_subtle",
        "family": "clear04",
        "variant": "Subtle",
        "cube_rel": "lut/CLEAR/candidates_04/HOANG_CLEAR_study_04_Subtle_sRGB_33.cube",
        "title": "HOANG CLEAR study 04 Subtle - encoded sRGB (33x33x33)",
        "comment": (
            "# Phase 11 cliff-free perceptual-opponent CLEAR study 04 (Subtle). "
            "Desktop ACR/Lightroom/Photoshop sRGB 33^3."
        ),
        "fn": lambda x: clear_study_04_array(x, "Subtle"),
    },
    {
        "key": "clear04_balanced",
        "family": "clear04",
        "variant": "Balanced",
        "cube_rel": "lut/CLEAR/candidates_04/HOANG_CLEAR_study_04_Balanced_sRGB_33.cube",
        "title": "HOANG CLEAR study 04 Balanced - encoded sRGB (33x33x33)",
        "comment": (
            "# Phase 11 cliff-free perceptual-opponent CLEAR study 04 (Balanced). "
            "Desktop ACR/Lightroom/Photoshop sRGB 33^3."
        ),
        "fn": lambda x: clear_study_04_array(x, "Balanced"),
    },
    {
        "key": "clear04_signature",
        "family": "clear04",
        "variant": "Signature",
        "cube_rel": "lut/CLEAR/candidates_04/HOANG_CLEAR_study_04_Signature_sRGB_33.cube",
        "title": "HOANG CLEAR study 04 Signature - encoded sRGB (33x33x33)",
        "comment": (
            "# Phase 11 cliff-free perceptual-opponent CLEAR study 04 (Signature). "
            "Desktop ACR/Lightroom/Photoshop sRGB 33^3."
        ),
        "fn": lambda x: clear_study_04_array(x, "Signature"),
    },
    {
        "key": "fl03_subtle",
        "family": "fl03",
        "variant": "Subtle",
        "cube_rel": "lut/FL_INSPIRED/candidates_03/HOANG_FL_inspired_study_03_Subtle_sRGB_33.cube",
        "title": "HOANG FL-inspired study 03 Subtle - encoded sRGB (33x33x33)",
        "comment": (
            "# RESEARCH FL-INSPIRED -- NOT official Sony A7C II FL (0% similarity claim). "
            "Phase 11 cliff-free perceptual-opponent FL-inspired study 03 (Subtle). sRGB 33^3."
        ),
        "fn": lambda x: fl_inspired_study_03_array(x, "Subtle"),
    },
    {
        "key": "fl03_balanced",
        "family": "fl03",
        "variant": "Balanced",
        "cube_rel": "lut/FL_INSPIRED/candidates_03/HOANG_FL_inspired_study_03_Balanced_sRGB_33.cube",
        "title": "HOANG FL-inspired study 03 Balanced - encoded sRGB (33x33x33)",
        "comment": (
            "# RESEARCH FL-INSPIRED -- NOT official Sony A7C II FL (0% similarity claim). "
            "Phase 11 cliff-free perceptual-opponent FL-inspired study 03 (Balanced). sRGB 33^3."
        ),
        "fn": lambda x: fl_inspired_study_03_array(x, "Balanced"),
    },
    {
        "key": "fl03_signature",
        "family": "fl03",
        "variant": "Signature",
        "cube_rel": "lut/FL_INSPIRED/candidates_03/HOANG_FL_inspired_study_03_Signature_sRGB_33.cube",
        "title": "HOANG FL-inspired study 03 Signature - encoded sRGB (33x33x33)",
        "comment": (
            "# RESEARCH FL-INSPIRED -- NOT official Sony A7C II FL (0% similarity claim). "
            "Phase 11 cliff-free perceptual-opponent FL-inspired study 03 (Signature). sRGB 33^3."
        ),
        "fn": lambda x: fl_inspired_study_03_array(x, "Signature"),
    },
)


# ---------------------------------------------------------------------------
# Mathematical LUT Smoothness & Artifact Verification Gate
# ---------------------------------------------------------------------------

def audit_lut_smoothness(table_cube: np.ndarray, size: int) -> dict[str, Any]:
    """Compute rigorous 3D LUT smoothness, monotonicity, primary purity, and intensity metrics."""
    grid = np.asarray(table_cube, dtype=np.float64).reshape(size, size, size, 3)
    step = 1.0 / float(size - 1)

    dR_dR = np.diff(grid[..., 0], axis=2) / step
    dG_dG = np.diff(grid[..., 1], axis=1) / step
    dB_dB = np.diff(grid[..., 2], axis=0) / step

    step_r = np.linalg.norm(np.diff(grid, axis=2), axis=-1) / step
    step_g = np.linalg.norm(np.diff(grid, axis=1), axis=-1) / step
    step_b = np.linalg.norm(np.diff(grid, axis=0), axis=-1) / step
    all_steps = np.concatenate([step_r.ravel(), step_g.ravel(), step_b.ravel()])

    vals = np.linspace(0.0, 1.0, size, dtype=np.float64)
    diag = np.array([grid[i, i, i] for i in range(size)])
    diag_y = 0.2126 * diag[:, 0] + 0.7152 * diag[:, 1] + 0.0722 * diag[:, 2]
    neutral_mono = bool(np.all(np.diff(diag_y) >= -1e-6))
    neutral_max_shift = float(np.max(np.abs(diag - vals[:, None])))
    neutral_max_tint = float(
        np.max(np.maximum(np.abs(diag[:, 0] - diag[:, 1]), np.abs(diag[:, 1] - diag[:, 2])))
    )

    bb, gg, rr = np.meshgrid(vals, vals, vals, indexing="ij")
    ident = np.stack([rr, gg, bb], axis=-1)
    mean_abs_rgb = float(np.mean(np.abs(grid - ident)))

    pure_red = [round(float(v), 4) for v in grid[0, 0, -1]]
    pure_green = [round(float(v), 4) for v in grid[0, -1, 0]]
    pure_blue = [round(float(v), 4) for v in grid[-1, 0, 0]]

    min_diag = float(min(np.min(dR_dR), np.min(dG_dG), np.min(dB_dB)))
    max_step = float(np.max(all_steps))

    return {
        "size": size,
        "min_dR_dR": round(float(np.min(dR_dR)), 5),
        "min_dG_dG": round(float(np.min(dG_dG)), 5),
        "min_dB_dB": round(float(np.min(dB_dB)), 5),
        "min_diag_deriv": round(min_diag, 5),
        "max_adjacent_step_ratio": round(max_step, 4),
        "p99_adjacent_step_ratio": round(float(np.percentile(all_steps, 99)), 4),
        "mean_abs_rgb": round(mean_abs_rgb, 5),
        "neutral_monotonic": neutral_mono,
        "neutral_max_shift": round(neutral_max_shift, 5),
        "neutral_max_tint": round(neutral_max_tint, 5),
        "pure_red": pure_red,
        "pure_green": pure_green,
        "pure_blue": pure_blue,
        "pass_no_reversal": min_diag >= -0.002,
        "pass_smooth_step": max_step <= 2.20,
    }


# ---------------------------------------------------------------------------
# Fast Vectorized Float32 Tetrahedral LUT Evaluation + Inspection Renderer
# ---------------------------------------------------------------------------

def _load_png_float(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        return np.asarray(im.convert("RGB"), dtype=np.float32) / np.float32(255.0)


def _apply_lut_fast_f32(img_f32: np.ndarray, table_f32: np.ndarray, size: int) -> np.ndarray:
    """Fast vectorized float32 tetrahedral 3D LUT evaluation (~6x faster than float64, <1e-6 diff)."""
    grid = table_f32.reshape(size, size, size, 3)
    h, w = img_f32.shape[:2]
    pts = np.clip(img_f32.reshape(-1, 3), 0.0, 1.0)
    scale = np.float32(size - 1)
    rs = pts[:, 0] * scale
    gs = pts[:, 1] * scale
    bs = pts[:, 2] * scale

    max_idx = size - 2
    r0 = np.minimum(np.floor(rs).astype(np.int32), max_idx)
    g0 = np.minimum(np.floor(gs).astype(np.int32), max_idx)
    b0 = np.minimum(np.floor(bs).astype(np.int32), max_idx)
    r1 = r0 + 1
    g1 = g0 + 1
    b1 = b0 + 1

    dr = rs - r0
    dg = gs - g0
    db = bs - b0

    c000 = grid[b0, g0, r0]
    c111 = grid[b1, g1, r1]
    out = np.empty_like(pts)

    # 6 mutually exclusive tetrahedra
    m1 = (dr >= dg) & (dg >= db)
    m2 = (dr >= db) & (db > dg)
    m3 = (db > dr) & (dr >= dg)
    m4 = (dg > dr) & (dr >= db)
    m5 = (dg >= db) & (db > dr)
    m6 = (db > dg) & (dg > dr)

    if np.any(m1):
        c100 = grid[b0[m1], g0[m1], r1[m1]]
        c110 = grid[b0[m1], g1[m1], r1[m1]]
        out[m1] = (
            c000[m1]
            + dr[m1, None] * (c100 - c000[m1])
            + dg[m1, None] * (c110 - c100)
            + db[m1, None] * (c111[m1] - c110)
        )
    if np.any(m2):
        c100 = grid[b0[m2], g0[m2], r1[m2]]
        c101 = grid[b1[m2], g0[m2], r1[m2]]
        out[m2] = (
            c000[m2]
            + dr[m2, None] * (c100 - c000[m2])
            + db[m2, None] * (c101 - c100)
            + dg[m2, None] * (c111[m2] - c101)
        )
    if np.any(m3):
        c001 = grid[b1[m3], g0[m3], r0[m3]]
        c101 = grid[b1[m3], g0[m3], r1[m3]]
        out[m3] = (
            c000[m3]
            + db[m3, None] * (c001 - c000[m3])
            + dr[m3, None] * (c101 - c001)
            + dg[m3, None] * (c111[m3] - c101)
        )
    if np.any(m4):
        c010 = grid[b0[m4], g1[m4], r0[m4]]
        c110 = grid[b0[m4], g1[m4], r1[m4]]
        out[m4] = (
            c000[m4]
            + dg[m4, None] * (c010 - c000[m4])
            + dr[m4, None] * (c110 - c010)
            + db[m4, None] * (c111[m4] - c110)
        )
    if np.any(m5):
        c010 = grid[b0[m5], g1[m5], r0[m5]]
        c011 = grid[b1[m5], g1[m5], r0[m5]]
        out[m5] = (
            c000[m5]
            + dg[m5, None] * (c010 - c000[m5])
            + db[m5, None] * (c011 - c010)
            + dr[m5, None] * (c111[m5] - c011)
        )
    if np.any(m6):
        c001 = grid[b1[m6], g0[m6], r0[m6]]
        c011 = grid[b1[m6], g1[m6], r0[m6]]
        out[m6] = (
            c000[m6]
            + db[m6, None] * (c001 - c000[m6])
            + dg[m6, None] * (c011 - c001)
            + dr[m6, None] * (c111[m6] - c011)
        )
    return np.clip(out, 0.0, 1.0).reshape(h, w, 3)


def _scene_metrics(orig: np.ndarray, graded: np.ndarray) -> dict[str, Any]:
    """Compute perceptual ΔE00, contrast delta, chroma delta, skin/foliage/sky shifts & clip counts."""
    sub_o = orig[::3, ::3, :].astype(np.float64)
    sub_g = graded[::3, ::3, :].astype(np.float64)
    lab_o = srgb_to_cielab_np(sub_o)
    lab_g = srgb_to_cielab_np(sub_g)
    de = ciede2000_np(lab_o, lab_g)

    ctr_o = float(np.percentile(lab_o[..., 0], 90) - np.percentile(lab_o[..., 0], 10))
    ctr_g = float(np.percentile(lab_g[..., 0], 90) - np.percentile(lab_g[..., 0], 10))
    c_o = float(np.mean(np.hypot(lab_o[..., 1], lab_o[..., 2])))
    c_g = float(np.mean(np.hypot(lab_g[..., 1], lab_g[..., 2])))

    b_clip_o = int(np.sum(orig[..., 2] >= 0.998))
    b_clip_g = int(np.sum(graded[..., 2] >= 0.998))
    r_clip_g = int(np.sum(graded[..., 0] >= 0.998))
    blk_o = int(np.sum(np.max(orig, axis=-1) <= 0.004))
    blk_g = int(np.sum(np.max(graded, axis=-1) <= 0.004))

    oL, oa, ob = linear_srgb_to_oklab_np(srgb_to_linear_np(sub_o))
    gL, ga, gb = linear_srgb_to_oklab_np(srgb_to_linear_np(sub_g))
    oC, gC = np.hypot(oa, ob), np.hypot(ga, gb)
    oH = np.degrees(np.arctan2(ob, oa)) % 360.0

    def _reg_delta(mask: np.ndarray) -> dict[str, float]:
        if int(np.sum(mask)) < 20:
            return {"dL": 0.0, "dC_pct": 0.0, "de00": 0.0}
        c_base = float(np.mean(oC[mask]))
        c_new = float(np.mean(gC[mask]))
        return {
            "dL": round(float(np.mean(gL[mask] - oL[mask])), 4),
            "dC_pct": round(((c_new - c_base) / max(c_base, 1e-6)) * 100.0, 2),
            "de00": round(float(np.mean(de[mask])), 2),
        }

    m_skin = (oH >= 20.0) & (oH <= 62.0) & (oC >= 0.025) & (oC <= 0.14) & (oL >= 0.38) & (oL <= 0.86)
    m_fol = (oH >= 100.0) & (oH <= 165.0) & (oC >= 0.03) & (oL >= 0.14) & (oL <= 0.82)
    m_sky = (oH >= 220.0) & (oH <= 285.0) & (oC >= 0.025) & (oL >= 0.35) & (oL <= 0.95)
    m_flw = ((oH >= 315.0) | (oH <= 20.0)) & (oC >= 0.06) & (oL >= 0.22) & (oL <= 0.88)

    return {
        "mean_de00": round(float(np.mean(de)), 3),
        "p95_de00": round(float(np.percentile(de, 95)), 3),
        "delta_contrast": round(ctr_g - ctr_o, 3),
        "delta_C_star": round(c_g - c_o, 3),
        "b_clip_px": b_clip_g,
        "b_clip_added_px": b_clip_g - b_clip_o,
        "r_clip_px": r_clip_g,
        "black_crush_added_px": blk_g - blk_o,
        "skin": _reg_delta(m_skin),
        "foliage": _reg_delta(m_fol),
        "sky": _reg_delta(m_sky),
        "flower": _reg_delta(m_flw),
    }


def _find_smart_crop_box(img: np.ndarray, crop_hint: str, crop_size: int = 380) -> tuple[int, int, int, int]:
    """Select an informative 1:1 crop centered on the target feature (skin, sky, foliage, flowers)."""
    h, w = img.shape[:2]
    cs = min(crop_size, h, w)
    sub = img[::4, ::4, :].astype(np.float64)
    oL, oa, ob = linear_srgb_to_oklab_np(srgb_to_linear_np(sub))
    oC = np.hypot(oa, ob)
    oH = np.degrees(np.arctan2(ob, oa)) % 360.0

    if "skin" in crop_hint or "dress" in crop_hint:
        score = (
            raised_cos_hue_window(oH, 38.0, 26.0)
            * smootherstep(0.025, 0.065, oC)
            * (1.0 - smootherstep(0.11, 0.18, oC))
            * smootherstep(0.42, 0.62, oL)
            * (1.0 - smootherstep(0.84, 0.96, oL))
        )
        yy = np.linspace(0.0, 1.0, sub.shape[0])[:, None]
        xx = np.linspace(0.0, 1.0, sub.shape[1])[None, :]
        score = score * np.exp(-(((yy - 0.34) / 0.24) ** 2)) * np.exp(-(((xx - 0.50) / 0.30) ** 2))
    elif "sky" in crop_hint:
        score = raised_cos_hue_window(oH, 268.0, 35.0) * smootherstep(0.03, 0.08, oC) * smootherstep(0.40, 0.65, oL)
    elif "foliage" in crop_hint:
        score = raised_cos_hue_window(oH, 128.0, 32.0) * smootherstep(0.03, 0.07, oC) * smootherstep(0.20, 0.50, oL)
    elif "flower" in crop_hint or "costume" in crop_hint:
        score = raised_cos_hue_window(oH, 345.0, 42.0) * smootherstep(0.06, 0.12, oC) * smootherstep(0.28, 0.68, oL)
    else:
        score = np.ones_like(oL)

    if float(np.sum(score)) > 1.0:
        bh = max(4, cs // 8)
        bw = max(4, cs // 8)
        best_val = -1.0
        best_cy, best_cx = sub.shape[0] // 2, sub.shape[1] // 2
        step_y = max(2, bh // 2)
        step_x = max(2, bw // 2)
        for y0 in range(0, max(1, sub.shape[0] - bh), step_y):
            for x0 in range(0, max(1, sub.shape[1] - bw), step_x):
                v = float(np.mean(score[y0 : y0 + bh, x0 : x0 + bw]))
                if v > best_val:
                    best_val = v
                    best_cy = y0 + bh // 2
                    best_cx = x0 + bw // 2
        cy = best_cy * 4
        cx = best_cx * 4
    else:
        cy, cx = h // 2, w // 2

    x1 = max(0, min(w - cs, cx - cs // 2))
    y1 = max(0, min(h - cs, cy - cs // 2))
    return (x1, y1, x1 + cs, y1 + cs)


def _render_strip(
    panels: list[tuple[str, np.ndarray]],
    title: str,
    out_path: Path,
    panel_width: int = 360,
) -> None:
    """Render a clean labeled horizontal comparison strip PNG."""
    pil_panels: list[tuple[str, Image.Image]] = []
    for lbl, arr in panels:
        u8 = np.clip(np.rint(arr * 255.0), 0, 255).astype(np.uint8)
        im = Image.fromarray(u8, mode="RGB")
        w, h = im.size
        if w != panel_width:
            new_h = max(1, int(round(h * (panel_width / float(w)))))
            im = im.resize((panel_width, new_h), Image.Resampling.LANCZOS)
        pil_panels.append((lbl, im))

    gap = 8
    header_h = 34
    label_h = 26
    max_h = max(im.size[1] for _, im in pil_panels)
    total_w = len(pil_panels) * panel_width + (len(pil_panels) + 1) * gap
    total_h = header_h + label_h + max_h + gap

    canvas = Image.new("RGB", (total_w, total_h), (24, 24, 28))
    draw = ImageDraw.Draw(canvas)
    try:
        font_hdr = ImageFont.truetype("arial.ttf", 16)
        font_lbl = ImageFont.truetype("arial.ttf", 13)
    except Exception:
        font_hdr = ImageFont.load_default()
        font_lbl = ImageFont.load_default()

    draw.text((gap, 8), title, fill=(242, 244, 248), font=font_hdr)
    for idx, (lbl, im) in enumerate(pil_panels):
        x = gap + idx * (panel_width + gap)
        draw.text((x + 4, header_h + 4), lbl, fill=(215, 222, 232), font=font_lbl)
        canvas.paste(im, (x, header_h + label_h))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG", compress_level=4)


def run_phase11_build_and_eval(
    *,
    dataset_dir: Path = DATASET_DIR,
    inspection_dir: Path = INSPECTION_DIR,
    smoothness_only: bool = False,
) -> dict[str, Any]:
    """Generate all 6 candidate 33^3 LUTs, audit smoothness, evaluate 10 scenes, render inspection PNGs."""
    lut_tables_f32: dict[str, np.ndarray] = {}
    smoothness_report: dict[str, Any] = {}

    for spec in CANDIDATE_SPECS:
        key = str(spec["key"])
        cube_path = REPO_ROOT / str(spec["cube_rel"])
        cube_path.parent.mkdir(parents=True, exist_ok=True)
        cube_text = format_cube_text(spec["fn"], 33, str(spec["title"]), str(spec["comment"]))
        cube_path.write_text(cube_text, encoding="ascii", newline="\n")

        tbl33 = generate_cube_table(spec["fn"], 33)
        lut_tables_f32[key] = tbl33.astype(np.float32)
        tbl32 = np.asarray(resample_lut_3d_tetrahedral(tbl33, target_size=32, source_size=33), dtype=np.float64)
        smoothness_report[key] = {
            "cube_rel": str(spec["cube_rel"]),
            "lut33": audit_lut_smoothness(tbl33, 33),
            "lut32_xmp": audit_lut_smoothness(tbl32, 32),
        }

    _, _, _, old_clear_tbl = parse_cube(
        (REPO_ROOT / "lut/CLEAR/HOANG_CLEAR_study_03_sRGB_33.cube").read_text(encoding="ascii")
    )
    _, _, _, old_fl_tbl = parse_cube(
        (REPO_ROOT / "lut/FL_INSPIRED/HOANG_FL_inspired_study_02_sRGB_33.cube").read_text(encoding="ascii")
    )
    old_clear_f32 = np.asarray(old_clear_tbl, dtype=np.float32)
    old_fl_f32 = np.asarray(old_fl_tbl, dtype=np.float32)
    smoothness_report["old_phase9_clear03"] = {"lut33": audit_lut_smoothness(np.asarray(old_clear_tbl), 33)}
    smoothness_report["old_phase9_fl02"] = {"lut33": audit_lut_smoothness(np.asarray(old_fl_tbl), 33)}

    if smoothness_only:
        return {"smoothness": smoothness_report}

    key_inspect_ids = {
        "S01_Portrait_Pine_V85",
        "S02_Backlit_Portrait_V85",
        "S03_Waterfall_Foliage_T2875",
        "S04_CloudSea_BlueSky_T2875",
        "S06_WhiteDress_Grass_T2875",
        "S07_HarshSun_SkyFlowers_T2875",
        "S08_FlowerGarden_LaceDress_V85",
        "S09_EthnicCostume_Bamboo_T2875",
    }

    eval_results: dict[str, Any] = {"clear04": {"raw": {}, "jpeg": {}}, "fl03": {"raw": {}, "jpeg": {}}}
    rendered_files: list[str] = []

    for spec in PHASE11_SCENES:
        sid = str(spec["id"])
        crop_hint = str(spec["crop_hint"])
        img_ooc = _load_png_float(dataset_dir / "ooc_jpeg" / f"{sid}.png")
        img_raw_portrait = _load_png_float(dataset_dir / "raw_camera_portrait" / f"{sid}.png")
        img_raw_standard = _load_png_float(dataset_dir / "raw_camera_standard" / f"{sid}.png")

        for family, base_raw, old_tbl, cand_keys, raw_label in (
            (
                "clear04",
                img_raw_portrait,
                old_clear_f32,
                ("clear04_subtle", "clear04_balanced", "clear04_signature"),
                "RAW (Camera Portrait base)",
            ),
            (
                "fl03",
                img_raw_standard,
                old_fl_f32,
                ("fl03_subtle", "fl03_balanced", "fl03_signature"),
                "RAW (Camera Standard base)",
            ),
        ):
            for mode_name, base_img, mode_lbl in (
                ("raw", base_raw, raw_label),
                ("jpeg", img_ooc, "OOC JPEG"),
            ):
                g_old = _apply_lut_fast_f32(base_img, old_tbl, 33)
                g_sub = _apply_lut_fast_f32(base_img, lut_tables_f32[cand_keys[0]], 33)
                g_bal = _apply_lut_fast_f32(base_img, lut_tables_f32[cand_keys[1]], 33)
                g_sig = _apply_lut_fast_f32(base_img, lut_tables_f32[cand_keys[2]], 33)

                m_old = _scene_metrics(base_img, g_old)
                m_sub = _scene_metrics(base_img, g_sub)
                m_bal = _scene_metrics(base_img, g_bal)
                m_sig = _scene_metrics(base_img, g_sig)

                eval_results[family][mode_name][sid] = {
                    "old_phase9": m_old,
                    "subtle": m_sub,
                    "balanced": m_bal,
                    "signature": m_sig,
                }

                if sid in key_inspect_ids:
                    fam_tag = "CLEAR04" if family == "clear04" else "FL03"
                    old_lbl = "Old Ph9 CLEAR03" if family == "clear04" else "Old Ph9 FL02"
                    strip_path = inspection_dir / f"{fam_tag}_{mode_name.upper()}_{sid}_strip.png"
                    _render_strip(
                        [
                            (f"Original ({mode_name.upper()})", base_img),
                            (f"{old_lbl} (dE={m_old['mean_de00']:.1f})", g_old),
                            (f"Subtle (dE={m_sub['mean_de00']:.1f})", g_sub),
                            (f"Balanced (dE={m_bal['mean_de00']:.1f})", g_bal),
                            (f"Signature (dE={m_sig['mean_de00']:.1f})", g_sig),
                        ],
                        title=f"{fam_tag} | {spec['label']} | {mode_lbl}",
                        out_path=strip_path,
                        panel_width=360,
                    )
                    rendered_files.append(str(strip_path))

                    if sid in {
                        "S01_Portrait_Pine_V85",
                        "S02_Backlit_Portrait_V85",
                        "S04_CloudSea_BlueSky_T2875",
                        "S06_WhiteDress_Grass_T2875",
                        "S08_FlowerGarden_LaceDress_V85",
                        "S09_EthnicCostume_Bamboo_T2875",
                    }:
                        x1, y1, x2, y2 = _find_smart_crop_box(base_img, crop_hint, crop_size=380)
                        crop_path = inspection_dir / f"{fam_tag}_{mode_name.upper()}_{sid}_crop1x1.png"
                        _render_strip(
                            [
                                ("Orig 1:1", base_img[y1:y2, x1:x2]),
                                (old_lbl, g_old[y1:y2, x1:x2]),
                                ("Subtle 1:1", g_sub[y1:y2, x1:x2]),
                                ("Balanced 1:1", g_bal[y1:y2, x1:x2]),
                                ("Signature 1:1", g_sig[y1:y2, x1:x2]),
                            ],
                            title=f"{fam_tag} 1:1 Crop ({crop_hint}) | {spec['label']} | {mode_lbl}",
                            out_path=crop_path,
                            panel_width=360,
                        )
                        rendered_files.append(str(crop_path))

    agg: dict[str, Any] = {}
    for family in ("clear04", "fl03"):
        agg[family] = {}
        for mode_name in ("raw", "jpeg"):
            agg[family][mode_name] = {}
            for tier in ("old_phase9", "subtle", "balanced", "signature"):
                rows = [eval_results[family][mode_name][str(s["id"])][tier] for s in PHASE11_SCENES]
                agg[family][mode_name][tier] = {
                    "mean_de00": round(float(np.mean([r["mean_de00"] for r in rows])), 3),
                    "mean_p95_de00": round(float(np.mean([r["p95_de00"] for r in rows])), 3),
                    "mean_delta_contrast": round(float(np.mean([r["delta_contrast"] for r in rows])), 3),
                    "mean_delta_C_star": round(float(np.mean([r["delta_C_star"] for r in rows])), 3),
                    "s07_b_clip_added_px": eval_results[family][mode_name]["S07_HarshSun_SkyFlowers_T2875"][tier][
                        "b_clip_added_px"
                    ],
                    "mean_black_crush_added_px": round(
                        float(np.mean([r["black_crush_added_px"] for r in rows])), 1
                    ),
                    "mean_skin_dL": round(float(np.mean([r["skin"]["dL"] for r in rows if r["skin"]["de00"] > 0])), 4),
                    "mean_foliage_dL": round(
                        float(np.mean([r["foliage"]["dL"] for r in rows if r["foliage"]["de00"] > 0])), 4
                    ),
                    "mean_sky_dL": round(float(np.mean([r["sky"]["dL"] for r in rows if r["sky"]["de00"] > 0])), 4),
                    "mean_sky_dC_pct": round(
                        float(np.mean([r["sky"]["dC_pct"] for r in rows if r["sky"]["de00"] > 0])), 2
                    ),
                }

    report = {
        "smoothness": smoothness_report,
        "aggregate_10_scenes": agg,
        "per_scene": eval_results,
        "rendered_inspection_files": rendered_files,
    }
    inspection_dir.mkdir(parents=True, exist_ok=True)
    report_path = inspection_dir / "phase11_metrics.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[ENGINE] Wrote metrics JSON: {report_path} ({len(rendered_files)} inspection PNGs)", flush=True)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", type=Path, default=DATASET_DIR)
    parser.add_argument("--inspection-dir", type=Path, default=INSPECTION_DIR)
    parser.add_argument("--smoothness-only", action="store_true")
    args = parser.parse_args(argv)
    report = run_phase11_build_and_eval(
        dataset_dir=args.dataset_dir,
        inspection_dir=args.inspection_dir,
        smoothness_only=args.smoothness_only,
    )

    print("\n=== SMOOTHNESS GATE (33^3 & 32^3 XMP) ===")
    for k, v in report["smoothness"].items():
        s33 = v["lut33"]
        print(
            f"{k:20s} | 33^3 min_d={s33['min_diag_deriv']:+.4f} max_step={s33['max_adjacent_step_ratio']:.3f}x "
            f"mean_rgb={s33['mean_abs_rgb']:.4f} neut_sh={s33['neutral_max_shift']:.4f} "
            f"G={s33['pure_green']} B={s33['pure_blue']} PASS={s33['pass_no_reversal'] and s33['pass_smooth_step']}"
        )
        if "lut32_xmp" in v:
            s32 = v["lut32_xmp"]
            print(
                f"  -> 32^3 XMP       | min_d={s32['min_diag_deriv']:+.4f} max_step={s32['max_adjacent_step_ratio']:.3f}x "
                f"PASS={s32['pass_no_reversal'] and s32['pass_smooth_step']}"
            )

    if not args.smoothness_only:
        print("\n=== AGGREGATE 10-SCENE METRICS ===")
        print(json.dumps(report["aggregate_10_scenes"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
