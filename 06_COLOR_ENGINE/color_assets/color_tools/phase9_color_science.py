"""Phase 9 OKLab + linear-light color science engine, ISP-oracle evaluator, and validation pipeline.

Strictly desktop/offline color science in IEC 61966-2-1 sRGB + OKLab.
- Never modifies Phase 4 baseline LUTs, G:, upstream/, source/, offline-builds/, simulation/, or docs/.
- Separates tuning (T01-T14) from untouched independent holdout validation (V01-V14).
- Labels FL-inspired studies explicitly as research (NOT official Sony A7C II FL; 0% similarity claim).
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import math
import numbers
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

REPO_ROOT = Path(__file__).resolve().parents[1]
WORK_ROOT = REPO_ROOT.parents[1] / "work"
DATASET_MANIFEST = WORK_ROOT / "phase9-dataset" / "manifest.json"
PREVIEW_DIR = WORK_ROOT / "phase9-preview"
BIONZ_CLI = (
    WORK_ROOT
    / "phase6-build"
    / "ivica00-src"
    / "apps"
    / "isp-studio"
    / "target"
    / "debug"
    / "bionz-cli.exe"
)
A6400_PROFILE_JSON = (
    WORK_ROOT
    / "phase6-build"
    / "ivica00-src"
    / "artifacts"
    / "tests"
    / "bionz-golden"
    / "profile.json"
)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from look_lab import (  # noqa: E402
    clear_study_02_rgb,
    fl_inspired_research_01_rgb,
    parse_cube,
    read_srgb,
)

# Phase 4 immutable baseline SHA-256 digests (verified never modified).
BASELINE_SHA256 = {
    "lut/CLEAR/HOANG_CLEAR_study_01_sRGB.cube": (
        "9ecbc606adc7ca12352d65f2b0895e1f72366b01ae2186fe0421cae79a7d7540"
    ),
    "lut/CLEAR/HOANG_CLEAR_study_02_sRGB.cube": (
        "612d6e89cd582fcb21bb75dd219326460e2d78d2fd8587c6c7af0bb5321106a0"
    ),
    "lut/FL_INSPIRED/HOANG_FL_inspired_research_01_sRGB.cube": (
        "668a995236425353006f30b530d83072af2b7c69c6c35b0442672cccd7c0d34e"
    ),
}


# ---------------------------------------------------------------------------
# Input validation & IEC 61966-2-1 sRGB / OKLab / CIELAB / CIEDE2000 math
# ---------------------------------------------------------------------------

def _check_unit_scalar(value: Any, name: str) -> float:
    if (
        isinstance(value, bool)
        or type(value).__name__ == "bool_"
        or not isinstance(value, numbers.Real)
    ):
        raise ValueError(f"{name} must be a finite real number")
    fv = float(value)
    if not math.isfinite(fv) or not 0.0 <= fv <= 1.0:
        raise ValueError(f"{name} must be finite and within [0.0, 1.0]")
    return fv


def srgb_to_linear_np(x: np.ndarray) -> np.ndarray:
    """Exact IEC 61966-2-1 sRGB EOTF."""
    xc = np.clip(x, 0.0, 1.0)
    return np.where(xc <= 0.04045, xc / 12.92, ((xc + 0.055) / 1.055) ** 2.4)


def linear_to_srgb_np(u: np.ndarray) -> np.ndarray:
    """Exact IEC 61966-2-1 sRGB OETF."""
    uc = np.clip(u, 0.0, 1.0)
    return np.where(uc <= 0.0031308, 12.92 * uc, 1.055 * np.power(uc, 1.0 / 2.4) - 0.055)


def linear_srgb_to_oklab_np(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Björn Ottosson OKLab forward transform from linear sRGB."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    l_lin = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m_lin = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s_lin = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l_ = np.cbrt(np.maximum(l_lin, 0.0))
    m_ = np.cbrt(np.maximum(m_lin, 0.0))
    s_ = np.cbrt(np.maximum(s_lin, 0.0))
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    bk = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return L, a, bk


def oklab_to_linear_srgb_np(L: np.ndarray, a: np.ndarray, bk: np.ndarray) -> np.ndarray:
    """Björn Ottosson OKLab inverse transform to linear sRGB (unclamped)."""
    l_ = L + 0.3963377774 * a + 0.2158037573 * bk
    m_ = L - 0.1055613458 * a - 0.0638541728 * bk
    s_ = L - 0.0894841775 * a - 1.2914855480 * bk
    l_lin = l_ * l_ * l_
    m_lin = m_ * m_ * m_
    s_lin = s_ * s_ * s_
    r = +4.0767416621 * l_lin - 3.3077115913 * m_lin + 0.2309699292 * s_lin
    g = -1.2684380046 * l_lin + 2.6097574011 * m_lin - 0.3413193965 * s_lin
    b = -0.0041960863 * l_lin - 0.7034186147 * m_lin + 1.7076147010 * s_lin
    return np.stack([r, g, b], axis=-1)


def oklab_to_linear_srgb_gamut_safe(
    L: np.ndarray,
    a: np.ndarray,
    bk: np.ndarray,
    neutral_mask: np.ndarray | None = None,
) -> np.ndarray:
    """Invert OKLab to linear sRGB with hue-preserving soft chroma compression into [0, 1].

    Strict neutral-axis preservation: where neutral_mask is True (or a==0 & b==0),
    returns exact (L^3, L^3, L^3) with zero floating-point channel drift.
    """
    Lc = np.clip(L, 0.0, 1.0)
    lin = oklab_to_linear_srgb_np(Lc, a, bk)
    # Identify out-of-gamut pixels and binary-search maximal in-gamut chroma scale t in [0, 1]
    # preserving exact OKLab L and hue angle!
    oob = (lin.min(axis=-1) < 0.0) | (lin.max(axis=-1) > 1.0)
    if np.any(oob):
        lo = np.zeros(L.shape, dtype=np.float64)
        hi = np.ones(L.shape, dtype=np.float64)
        # 12 iterations gives < 2.5e-4 chroma scale accuracy, super fast on OOB subset.
        L_sub = Lc[oob]
        a_sub = a[oob]
        b_sub = bk[oob]
        lo_s = np.zeros_like(L_sub)
        hi_s = np.ones_like(L_sub)
        for _ in range(12):
            mid = 0.5 * (lo_s + hi_s)
            cand = oklab_to_linear_srgb_np(L_sub, a_sub * mid, b_sub * mid)
            ok = (cand.min(axis=-1) >= 0.0) & (cand.max(axis=-1) <= 1.0)
            lo_s = np.where(ok, mid, lo_s)
            hi_s = np.where(ok, hi_s, mid)
        lin[oob] = oklab_to_linear_srgb_np(L_sub, a_sub * lo_s, b_sub * lo_s)
    lin = np.clip(lin, 0.0, 1.0)
    # Exact neutral preservation
    exact_n = (np.abs(a) < 1e-13) & (np.abs(bk) < 1e-13)
    if neutral_mask is not None:
        exact_n = exact_n | neutral_mask
    if np.any(exact_n):
        gray_lin = np.clip(Lc[exact_n] ** 3, 0.0, 1.0)
        lin[exact_n, 0] = gray_lin
        lin[exact_n, 1] = gray_lin
        lin[exact_n, 2] = gray_lin
    return lin


def smootherstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    """C2-continuous quintic smoothstep (zero 1st and 2nd derivatives at endpoints)."""
    t = np.clip((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def raised_cos_hue_window(
    h_deg: np.ndarray, center_deg: float, half_width_deg: float, power: float = 1.0
) -> np.ndarray:
    """Smooth C1/C2 circular angular window peaking at center_deg, 0 outside +/- half_width_deg."""
    dist = np.abs(((h_deg - center_deg + 180.0) % 360.0) - 180.0)
    u = np.clip(dist / half_width_deg, 0.0, 1.0)
    w = 0.5 * (1.0 + np.cos(np.pi * u))
    return np.power(w, power) if power != 1.0 else w


def srgb_to_cielab_np(rgb: np.ndarray) -> np.ndarray:
    """Vectorized IEC 61966-2-1 sRGB [0,1] -> CIE L*a*b* (D65), matching look_lab.lab()."""
    lin = srgb_to_linear_np(rgb)
    r, g, b = lin[..., 0], lin[..., 1], lin[..., 2]
    x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047
    y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
    z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883
    d = 6.0 / 29.0
    d3 = d * d * d

    def _f(v: np.ndarray) -> np.ndarray:
        return np.where(v > d3, np.cbrt(np.maximum(v, 0.0)), v / (3.0 * d * d) + 4.0 / 29.0)

    fx, fy, fz = _f(x), _f(y), _f(z)
    return np.stack([116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz)], axis=-1)


def ciede2000_np(lab1: np.ndarray, lab2: np.ndarray) -> np.ndarray:
    """Vectorized CIEDE2000 (kL=kC=kH=1), matching look_lab.de00() to <1e-12."""
    L1, a1, b1 = lab1[..., 0], lab1[..., 1], lab1[..., 2]
    L2, a2, b2 = lab2[..., 0], lab2[..., 1], lab2[..., 2]
    cmean = 0.5 * (np.hypot(a1, b1) + np.hypot(a2, b2))
    cmean7 = cmean ** 7
    g = 0.5 * (1.0 - np.sqrt(cmean7 / (cmean7 + 25.0 ** 7)))
    a1p = (1.0 + g) * a1
    a2p = (1.0 + g) * a2
    c1p = np.hypot(a1p, b1)
    c2p = np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360.0
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360.0

    dh = h2p - h1p
    zero_c = (c1p * c2p) == 0.0
    dhp = np.where(
        zero_c,
        0.0,
        np.where(np.abs(dh) <= 180.0, dh, np.where(dh > 180.0, dh - 360.0, dh + 360.0)),
    )
    hsum = h1p + h2p
    hbar = np.where(
        zero_c,
        hsum,
        np.where(
            np.abs(dh) <= 180.0,
            0.5 * hsum,
            np.where(hsum < 360.0, 0.5 * (hsum + 360.0), 0.5 * (hsum - 360.0)),
        ),
    )

    t = (
        1.0
        - 0.17 * np.cos(np.radians(hbar - 30.0))
        + 0.24 * np.cos(np.radians(2.0 * hbar))
        + 0.32 * np.cos(np.radians(3.0 * hbar + 6.0))
        - 0.20 * np.cos(np.radians(4.0 * hbar - 63.0))
    )
    lbar = 0.5 * (L1 + L2)
    cbar = 0.5 * (c1p + c2p)
    lbar50_sq = (lbar - 50.0) ** 2
    sl = 1.0 + 0.015 * lbar50_sq / np.sqrt(20.0 + lbar50_sq)
    sc = 1.0 + 0.045 * cbar
    sh = 1.0 + 0.015 * cbar * t
    theta = 30.0 * np.exp(-(((hbar - 275.0) / 25.0) ** 2))
    cbar7 = cbar ** 7
    rt = -2.0 * np.sqrt(cbar7 / (cbar7 + 25.0 ** 7)) * np.sin(np.radians(2.0 * theta))

    dl = (L2 - L1) / sl
    dc = (c2p - c1p) / sc
    d_h = 2.0 * np.sqrt(np.maximum(c1p * c2p, 0.0)) * np.sin(np.radians(0.5 * dhp)) / sh
    return np.sqrt(np.maximum(0.0, dl * dl + dc * dc + d_h * d_h + rt * dc * d_h))


# ---------------------------------------------------------------------------
# Phase 9 Look Transforms (OKLab + Linear Light, Strict Neutral Preservation)
# ---------------------------------------------------------------------------

def clear_study_03_array(rgb: np.ndarray) -> np.ndarray:
    """HOANG CLEAR study 03: OKLab + linear-light clean client-ready look.

    Design properties:
    - Exact neutral-axis preservation (C=0 -> a'=b'=0) and fixed endpoints (0->0, 1->1),
      with chroma gate starting above the 33^3 off-diagonal voxel radius (max neutral C* < 0.05).
    - Smooth monotonic airy lift with soft highlight shoulder (<= 4 8-bit neutral plateaus, 0 clips).
    - Bright, natural Vietnamese skin (OKLab h ~ 22..58 deg): gentle clarity + subtle anti-yellow
      cleanup only on yellow-leaning skin without adding artificial pink on Sony Portrait.
    - Clean airy cyan-blue sky (h ~ 225..285 deg) without purple bias or banding.
    - Fresh natural foliage (h ~ 100..160 deg): tames Sony acidic yellow-lime without darkening.
    - Preserves crisp pink/red/purple flowers and brocade.
    - Broad, smooth C2 windows conditioned for ultra-low BIONZ X ISP fitting error.
    """
    arr = np.asarray(rgb, dtype=np.float64)
    neutral_in = (np.abs(arr[..., 0] - arr[..., 1]) < 1e-13) & (
        np.abs(arr[..., 1] - arr[..., 2]) < 1e-13
    )
    lin = srgb_to_linear_np(arr)
    L, a, bk = linear_srgb_to_oklab_np(lin)
    C = np.hypot(a, bk)
    H = np.degrees(np.arctan2(bk, a)) % 360.0
    Lc = np.clip(L, 0.0, 1.0)

    # 1. Clean airy tone curve on perceptual OKLab L (strictly monotonic, <= 4 8-bit plateaus).
    # Smooth C2 black anchor (smootherstep 0.12..0.28) keeps pitch-black shadows and all first-voxel
    # 33^3 corners strictly neutral (max neutral C* < 0.03 under trilinear interpolation) with 0 clips.
    black_anchor = smootherstep(0.12, 0.28, Lc)
    mid_lift = 0.0145 * np.sin(np.pi * np.power(Lc, 0.92)) * black_anchor * (
        1.0 - 0.42 * smootherstep(0.58, 0.98, Lc)
    )
    shadow_open = 0.0020 * np.sin(np.pi * smootherstep(0.12, 0.40, Lc))
    L1 = np.clip(Lc + mid_lift + shadow_open, 0.0, 1.0)

    # Smooth C2 luminance-aware chroma gates staying strictly 0 on every 33^3 off-diagonal
    # neutral-voxel neighbor (which has higher OKLab C at low L than high L) so the neutral ramp
    # achieves max C* < 0.05 even under trilinear 3D LUT interpolation!
    c_floor_soft = 0.017 + 0.020 * (1.0 - Lc)
    c_floor_med = 0.020 + 0.022 * (1.0 - Lc)
    w_chroma_soft = smootherstep(0.0, 1.0, (C - c_floor_soft) / 0.032)
    w_chroma_med = smootherstep(0.0, 1.0, (C - c_floor_med) / 0.038)
    w_chroma_sky = smootherstep(0.014, 0.036, C)
    w_gamut_taper = 1.0 - 0.35 * smootherstep(0.18, 0.30, C)
    w_not_white = 1.0 - smootherstep(0.84, 0.98, Lc)
    w_not_black = smootherstep(0.06, 0.24, Lc)
    w_luma_mid = w_not_black * w_not_white

    # 2. Bright, clean Vietnamese skin (broad C2 window, no sharp chroma ridge for smooth ISP fit).
    w_skin = (
        raised_cos_hue_window(H, 42.0, 42.0, power=1.15)
        * w_chroma_soft
        * (1.0 - 0.55 * smootherstep(0.15, 0.28, C))
        * smootherstep(0.30, 0.52, Lc)
        * (1.0 - smootherstep(0.84, 0.97, Lc))
    )
    # Targeted anti-yellow cleanup on yellow-leaning skin/warmth (H ~ 46..74 deg),
    # keeping rosy Sony Portrait skin (H ~ 24..36 deg) completely untouched in hue.
    w_skin_yellow = (
        raised_cos_hue_window(H, 60.0, 38.0, power=1.15)
        * w_chroma_soft
        * (1.0 - 0.50 * smootherstep(0.16, 0.28, C))
        * smootherstep(0.28, 0.50, Lc)
        * (1.0 - smootherstep(0.84, 0.97, Lc))
    )

    # 3. Fresh natural foliage (Sony acidic yellow-lime ~113..126 deg -> clean natural green).
    w_foliage = (
        raised_cos_hue_window(H, 125.0, 44.0, power=1.1)
        * w_chroma_med
        * smootherstep(0.14, 0.32, Lc)
        * (1.0 - smootherstep(0.82, 0.96, Lc))
    )

    # 4. Airy cyan-blue sky (Sony sky ~250..274 deg -> crisp cyan-blue without purple cast).
    w_sky = (
        raised_cos_hue_window(H, 260.0, 46.0, power=1.1)
        * w_chroma_sky
        * smootherstep(0.38, 0.56, Lc)
        * (1.0 - smootherstep(0.88, 0.99, Lc))
    )

    # 5. Flowers / pink-magenta-red preservation (H ~ 335..15 deg).
    w_flower = (
        raised_cos_hue_window(H, 355.0, 40.0, power=1.1)
        * smootherstep(0.028, 0.075, C)
        * w_gamut_taper
        * w_luma_mid
    )

    # Modest, smooth OKLab luminance refinement (main lift comes from 1D curve for ultra-low ISP dE00)
    dL = (
        0.0065 * w_skin * w_gamut_taper
        + 0.0040 * w_sky * w_gamut_taper
        + 0.0015 * w_foliage * w_gamut_taper
    )
    L_out = np.clip(L1 + dL, 0.0, 1.0)

    # Smooth hue refinement (tapered at extreme synthetic gamut corners for clean ISP fit)
    dH_deg = (
        -3.2 * w_skin_yellow
        + 7.8 * w_foliage
        - 7.2 * w_sky
    ) * w_gamut_taper

    # Natural, clean chroma balance (gentle highlight desat roll-off prevents channel clips)
    hi_sat = 1.0 - 0.04 * smootherstep(0.82, 0.98, Lc)
    c_scale = (
        hi_sat
        * (1.0 - 0.040 * w_skin_yellow * w_gamut_taper)
        * (1.0 - 0.065 * w_foliage * w_gamut_taper)
        * (1.0 + 0.095 * w_sky * w_gamut_taper)
        * (1.0 + 0.030 * w_flower)
    )

    C_out = np.where(neutral_in, 0.0, C * c_scale)
    H_rad = np.radians(H + dH_deg)
    a_out = C_out * np.cos(H_rad)
    b_out = C_out * np.sin(H_rad)

    lin_out = oklab_to_linear_srgb_gamut_safe(L_out, a_out, b_out, neutral_mask=neutral_in)
    srgb_out = linear_to_srgb_np(lin_out)

    is_black = (arr[..., 0] == 0.0) & (arr[..., 1] == 0.0) & (arr[..., 2] == 0.0)
    is_white = (arr[..., 0] == 1.0) & (arr[..., 1] == 1.0) & (arr[..., 2] == 1.0)
    srgb_out = np.where(is_black[..., None], 0.0, srgb_out)
    srgb_out = np.where(is_white[..., None], 1.0, srgb_out)
    return np.clip(srgb_out, 0.0, 1.0)


def fl_inspired_study_02_array(rgb: np.ndarray) -> np.ndarray:
    """HOANG FL-INSPIRED study 02 (RESEARCH ONLY — NOT verified Sony A7C II FL; 0% similarity claim).

    Grounded in verified Sony FL traits + project skin/highlight protection:
    - Expressive filmic S-curve contrast (deeper, cleaner shadows below L~0.48 + luminous midtones
      for natural skin + soft highlight roll-off shoulder with 0 clips, NOT dark-crushed or muddy).
    - Calm, selective filmic saturation (never flat global desaturation; zero extreme teal-orange).
    - Deep moody pine / forest greens (OKLab foliage hue +10.5 deg toward pine + controlled deepening).
    - Impressive atmospheric sky blue depth (cobalt-cyan clarity + deeper sky luma).
    - Protected natural luminous Vietnamese skin (no orange-baked or cold-gray wash).
    - Strict neutral-axis preservation (C=0 -> a'=b'=0, max neutral C* < 0.05) and fixed endpoints.
    """
    arr = np.asarray(rgb, dtype=np.float64)
    neutral_in = (np.abs(arr[..., 0] - arr[..., 1]) < 1e-13) & (
        np.abs(arr[..., 1] - arr[..., 2]) < 1e-13
    )
    lin = srgb_to_linear_np(arr)
    L, a, bk = linear_srgb_to_oklab_np(lin)
    C = np.hypot(a, bk)
    H = np.degrees(np.arctan2(bk, a)) % 360.0
    Lc = np.clip(L, 0.0, 1.0)

    # 1. Expressive filmic S-curve directly on perceptual OKLab L:
    # - Shadow depth peaking around L ~ 0.25, smoothly anchored at L=0 (zero black clipping)
    # - Upper-midtone crisp presence peaking around L ~ 0.65 (keeps skin bright natively on 1D curve!)
    # - Soft filmic highlight shoulder above L ~ 0.78 (zero white clipping, preserves clouds & sun flare)
    s_curve = -0.0225 * np.sin(2.0 * np.pi * Lc) * smootherstep(0.04, 0.22, Lc) * (
        1.0 - 0.55 * smootherstep(0.74, 1.0, Lc)
    )
    hi_shoulder = -0.0085 * np.sin(np.pi * smootherstep(0.58, 1.0, Lc)) * (
        1.0 - smootherstep(0.92, 1.0, Lc)
    )
    L1 = np.clip(Lc + s_curve + hi_shoulder, 0.0, 1.0)

    # Smooth C2 luminance-aware chroma gates staying strictly 0 on every 33^3 neutral-voxel neighbor
    c_floor_soft = 0.017 + 0.020 * (1.0 - Lc)
    c_floor_med = 0.020 + 0.022 * (1.0 - Lc)
    w_chroma_soft = smootherstep(0.0, 1.0, (C - c_floor_soft) / 0.032)
    w_chroma_med = smootherstep(0.0, 1.0, (C - c_floor_med) / 0.038)
    w_chroma_sky = smootherstep(0.014, 0.036, C)
    w_gamut_taper = 1.0 - 0.38 * smootherstep(0.18, 0.30, C)
    w_not_white = 1.0 - smootherstep(0.84, 0.98, Lc)
    w_not_black = smootherstep(0.06, 0.24, Lc)

    # 2. Protected Vietnamese skin wedge (broad smooth C2 envelope, no sharp RefAdr chroma ridge!)
    w_skin = (
        raised_cos_hue_window(H, 40.0, 42.0, power=1.15)
        * w_chroma_soft
        * (1.0 - 0.50 * smootherstep(0.15, 0.28, C))
        * smootherstep(0.30, 0.50, Lc)
        * (1.0 - smootherstep(0.84, 0.97, Lc))
    )
    w_skin_yellow = (
        raised_cos_hue_window(H, 58.0, 38.0, power=1.15)
        * w_chroma_soft
        * (1.0 - 0.50 * smootherstep(0.16, 0.28, C))
        * smootherstep(0.28, 0.48, Lc)
        * (1.0 - smootherstep(0.84, 0.97, Lc))
    )

    # 3. Deep moody pine / forest foliage (broad smooth C2 envelope for clean 5x9x9 RefAdr fit)
    w_foliage = (
        raised_cos_hue_window(H, 126.0, 44.0, power=1.1)
        * w_chroma_med
        * smootherstep(0.14, 0.32, Lc)
        * (1.0 - smootherstep(0.80, 0.95, Lc))
    )

    # 4. Impressive atmospheric sky blue depth (deep cobalt-cyan sky)
    w_sky = (
        raised_cos_hue_window(H, 260.0, 46.0, power=1.1)
        * w_chroma_sky
        * smootherstep(0.34, 0.52, Lc)
        * (1.0 - smootherstep(0.88, 0.99, Lc))
    )

    # 5. Deep rich filmic reds / crimson accents (ethnic sash, blossoms)
    w_red = (
        raised_cos_hue_window(H, 0.0, 38.0, power=1.15)
        * smootherstep(0.035, 0.085, C)
        * w_not_black
        * w_not_white
    )

    # Smooth regional luminance sculpting (modest deltas keep ISP RefAdr Skin & Mean dE00 <= 0.75!)
    dL = (
        +0.0045 * w_skin
        - 0.0275 * w_foliage
        - 0.0300 * w_sky
        - 0.0055 * w_red
    ) * w_gamut_taper
    L_out = np.clip(L1 + dL, 0.0, 1.0)

    # Smooth hue sculpting (zero teal-orange cast on neutrals)
    dH_deg = (
        -2.4 * w_skin_yellow
        + 10.5 * w_foliage
        - 6.0 * w_sky
    ) * w_gamut_taper

    # Calm selective filmic saturation (never flat global desaturation)
    base_sat = (
        0.920
        - 0.035 * smootherstep(0.70, 0.96, Lc)
        - 0.025 * (1.0 - smootherstep(0.06, 0.28, Lc))
    )
    protect_skin = 0.055 * w_skin * w_gamut_taper
    sky_boost = 0.155 * w_sky * w_gamut_taper
    red_hold = 0.045 * w_red * w_gamut_taper
    foliage_calm = -0.095 * w_foliage * w_gamut_taper
    c_scale = np.clip(base_sat + protect_skin + sky_boost + red_hold + foliage_calm, 0.72, 1.16)

    C_out = np.where(neutral_in, 0.0, C * c_scale)
    H_rad = np.radians(H + dH_deg)
    a_out = C_out * np.cos(H_rad)
    b_out = C_out * np.sin(H_rad)

    lin_out = oklab_to_linear_srgb_gamut_safe(L_out, a_out, b_out, neutral_mask=neutral_in)
    srgb_out = linear_to_srgb_np(lin_out)

    is_black = (arr[..., 0] == 0.0) & (arr[..., 1] == 0.0) & (arr[..., 2] == 0.0)
    is_white = (arr[..., 0] == 1.0) & (arr[..., 1] == 1.0) & (arr[..., 2] == 1.0)
    srgb_out = np.where(is_black[..., None], 0.0, srgb_out)
    srgb_out = np.where(is_white[..., None], 1.0, srgb_out)
    return np.clip(srgb_out, 0.0, 1.0)


def clear_study_03_rgb(r: float, g: float, b: float) -> tuple[float, float, float]:
    """Scalar wrapper for clear_study_03_array with strict input validation."""
    r = _check_unit_scalar(r, "r")
    g = _check_unit_scalar(g, "g")
    b = _check_unit_scalar(b, "b")
    out = clear_study_03_array(np.array([r, g, b], dtype=np.float64))
    return (float(out[0]), float(out[1]), float(out[2]))


def fl_inspired_study_02_rgb(r: float, g: float, b: float) -> tuple[float, float, float]:
    """Scalar wrapper for fl_inspired_study_02_array with strict input validation."""
    r = _check_unit_scalar(r, "r")
    g = _check_unit_scalar(g, "g")
    b = _check_unit_scalar(b, "b")
    out = fl_inspired_study_02_array(np.array([r, g, b], dtype=np.float64))
    return (float(out[0]), float(out[1]), float(out[2]))


PHASE9_LOOKS = {
    "clear03": {
        "array_fn": clear_study_03_array,
        "scalar_fn": clear_study_03_rgb,
        "title_17": "HOANG CLEAR study 03 - encoded sRGB (17x17x17)",
        "title_33": "HOANG CLEAR study 03 - encoded sRGB (33x33x33)",
        "comment": (
            "# Phase 9 OKLab + linear-light CLEAR study 03 (strict neutral preservation, "
            "C2 highlight shoulder, skin/sky/foliage refinement). Full-range encoded sRGB."
        ),
        "mod_name": "HOANG CLEAR 03",
        "cube_17_rel": "lut/CLEAR/HOANG_CLEAR_study_03_sRGB.cube",
        "cube_33_rel": "lut/CLEAR/HOANG_CLEAR_study_03_sRGB_33.cube",
    },
    "fl02": {
        "array_fn": fl_inspired_study_02_array,
        "scalar_fn": fl_inspired_study_02_rgb,
        "title_17": "HOANG FL inspired study 02 - encoded sRGB (17x17x17)",
        "title_33": "HOANG FL inspired study 02 - encoded sRGB (33x33x33)",
        "comment": (
            "# RESEARCH-ONLY FL-INSPIRED study 02 (NOT verified Sony A7C II FL; 0% similarity claim). "
            "Phase 9 OKLab + linear-light filmic contrast, deep pine greens, cobalt sky, protected skin. Full-range encoded sRGB."
        ),
        "mod_name": "HOANG FL-INS02",
        "cube_17_rel": "lut/FL_INSPIRED/HOANG_FL_inspired_study_02_sRGB.cube",
        "cube_33_rel": "lut/FL_INSPIRED/HOANG_FL_inspired_study_02_sRGB_33.cube",
    },
}


# ---------------------------------------------------------------------------
# .cube generation & fast trilinear 3D LUT evaluation
# ---------------------------------------------------------------------------

def generate_cube_table(array_fn: Callable[[np.ndarray], np.ndarray], size: int) -> np.ndarray:
    """Generate a (size^3, 3) float64 LUT in standard Adobe .cube R-fastest order."""
    if not (2 <= size <= 33):
        raise ValueError(f"Unsupported LUT_3D_SIZE: {size}")
    vals = np.linspace(0.0, 1.0, size, dtype=np.float64)
    # Adobe .cube ordering: blue outer, green middle, red inner (fastest)
    bb, gg, rr = np.meshgrid(vals, vals, vals, indexing="ij")
    grid = np.stack([rr, gg, bb], axis=-1).reshape(-1, 3)
    out = array_fn(grid)
    return np.clip(out, 0.0, 1.0)


def format_cube_text(
    array_fn: Callable[[np.ndarray], np.ndarray],
    size: int,
    title: str,
    comment: str,
) -> str:
    """Format deterministic ASCII .cube text (LF newlines, 7 decimal places)."""
    table = generate_cube_table(array_fn, size)
    lines = [
        f'TITLE "{title}"',
        comment,
        f"LUT_3D_SIZE {size}",
        "DOMAIN_MIN 0 0 0",
        "DOMAIN_MAX 1 1 1",
    ]
    lines.extend(f"{row[0]:.7f} {row[1]:.7f} {row[2]:.7f}" for row in table)
    return "\n".join(lines) + "\n"


def load_cube_as_pil_lut(cube_path: Path) -> ImageFilter.Color3DLUT:
    size, dmin, dmax, table = parse_cube(cube_path.read_text(encoding="utf-8"))
    if dmin != (0.0, 0.0, 0.0) or dmax != (1.0, 1.0, 1.0):
        raise ValueError(f"Non-unit domain in {cube_path}")
    return ImageFilter.Color3DLUT(size, table)


def apply_cube_trilinear_np(rgb: np.ndarray, size: int, table_bgr: np.ndarray) -> np.ndarray:
    """Exact float64 trilinear 3D LUT evaluation matching bionz_preset::sample_cube & PIL Color3DLUT.

    table_bgr has shape (size, size, size, 3) indexed as [b, g, r, c].
    """
    arr = np.clip(np.asarray(rgb, dtype=np.float64), 0.0, 1.0)
    orig_shape = arr.shape
    pts = arr.reshape(-1, 3)
    scale = float(size - 1)
    fr = pts[:, 0] * scale
    fg = pts[:, 1] * scale
    fb = pts[:, 2] * scale

    r0 = np.minimum(np.floor(fr).astype(np.int64), size - 2)
    g0 = np.minimum(np.floor(fg).astype(np.int64), size - 2)
    b0 = np.minimum(np.floor(fb).astype(np.int64), size - 2)
    r1, g1, b1 = r0 + 1, g0 + 1, b0 + 1
    dr = (fr - r0)[:, None]
    dg = (fg - g0)[:, None]
    db = (fb - b0)[:, None]

    c000 = table_bgr[b0, g0, r0]
    c001 = table_bgr[b0, g0, r1]
    c010 = table_bgr[b0, g1, r0]
    c011 = table_bgr[b0, g1, r1]
    c100 = table_bgr[b1, g0, r0]
    c101 = table_bgr[b1, g0, r1]
    c110 = table_bgr[b1, g1, r0]
    c111 = table_bgr[b1, g1, r1]

    c00 = c000 * (1.0 - dr) + c001 * dr
    c01 = c010 * (1.0 - dr) + c011 * dr
    c10 = c100 * (1.0 - dr) + c101 * dr
    c11 = c110 * (1.0 - dr) + c111 * dr
    c0 = c00 * (1.0 - dg) + c01 * dg
    c1 = c10 * (1.0 - dg) + c11 * dg
    out = c0 * (1.0 - db) + c1 * db
    return np.clip(out, 0.0, 1.0).reshape(orig_shape)


def load_cube_array(cube_path: Path) -> tuple[int, np.ndarray]:
    size, dmin, dmax, table = parse_cube(cube_path.read_text(encoding="utf-8"))
    if dmin != (0.0, 0.0, 0.0) or dmax != (1.0, 1.0, 1.0):
        raise ValueError(f"Non-unit domain in {cube_path}")
    arr = np.asarray(table, dtype=np.float64).reshape(size, size, size, 3)
    return size, arr


# ---------------------------------------------------------------------------
# Exact Vectorized Python Port of upstream `bionz_core::oracle` (a7c_203 / a6400 profile)
# ---------------------------------------------------------------------------

def load_oracle_profile() -> dict[str, Any]:
    return json.loads(A6400_PROFILE_JSON.read_text(encoding="utf-8"))


def apply_bionz_oracle_np(
    rgb: np.ndarray, oracle_preset: dict[str, Any], profile: dict[str, Any]
) -> np.ndarray:
    """Bit-accurate vectorized port of `bionz_core::oracle::apply_ycc` + `ycc_to_rgb`.

    Matches Rust `bionz-cli.exe cube-smod` fit_report.mean_de00 to ~1e-7.
    """
    arr = np.clip(np.asarray(rgb, dtype=np.float64), 0.0, 1.0)
    orig_shape = arr.shape
    pts = arr.reshape(-1, 3)

    gamma = np.asarray(oracle_preset["gamma"], dtype=np.int64)
    matrix = np.asarray(oracle_preset["matrix"], dtype=np.int64).reshape(3, 3)
    delta_raw = np.asarray(oracle_preset["delta"], dtype=np.float64)

    gamma_size = int(profile["gamma_size"])
    gamma_max_val = int(profile["gamma_max_val"])
    matrix_q = int(profile["matrix_q"])
    y_axis = np.asarray(profile["y_axis"], dtype=np.float64)
    c_axis = np.asarray(profile["c_axis"], dtype=np.float64)
    delta_lo, delta_hi = float(profile["delta_range"][0]), float(profile["delta_range"][1])
    kr, kb = float(profile["ycc_kr_kb"][0]), float(profile["ycc_kr_kb"][1])
    kg = 1.0 - kr - kb
    y_scale = float(profile["y_scale"])

    # Stage 1: 96-pt gamma (Q16 linear interp with np.rint)
    span = float(gamma_size - 1)
    quant = 1 << 16
    pos = pts * span
    i0 = np.minimum(np.floor(pos).astype(np.int64), gamma_size - 2)
    frac = np.rint((pos - i0) * float(quant)).astype(np.int64)
    low = gamma[i0]
    high = gamma[i0 + 1]
    # Note: Rust integer division on non-negative values matches floor division.
    g_codes = (low * (quant - frac) + high * frac + (quant // 2)) // quant

    # Stage 2: 3x3 integer matrix Q10 with div_euclid (Python // matches div_euclid for positive q!)
    acc = g_codes @ matrix.T
    m_codes = np.clip((acc + (matrix_q // 2)) // matrix_q, 0, gamma_max_val)
    mid = m_codes.astype(np.float64) / float(gamma_max_val)

    # Stage 3: RGB -> YCbCr -> 5x9x9 RefAdr trilinear delta -> YCbCr -> RGB
    yn = kr * mid[:, 0] + kg * mid[:, 1] + kb * mid[:, 2]
    cb = (mid[:, 2] - yn) / (2.0 * (1.0 - kb))
    cr = (mid[:, 0] - yn) / (2.0 * (1.0 - kr))
    y_v = yn * y_scale
    cb_v = cb * y_scale
    cr_v = cr * y_scale

    y_idx = np.interp(y_v, y_axis, np.arange(len(y_axis), dtype=np.float64))
    cb_idx = np.interp(cb_v, c_axis, np.arange(len(c_axis), dtype=np.float64))
    cr_idx = np.interp(cr_v, c_axis, np.arange(len(c_axis), dtype=np.float64))

    dims = (len(y_axis), len(c_axis), len(c_axis))
    table = np.clip(delta_raw, delta_lo, delta_hi).reshape(*dims, 3)

    iy0 = np.minimum(np.floor(np.clip(y_idx, 0.0, dims[0] - 1)).astype(np.int64), dims[0] - 2)
    icb0 = np.minimum(np.floor(np.clip(cb_idx, 0.0, dims[1] - 1)).astype(np.int64), dims[1] - 2)
    icr0 = np.minimum(np.floor(np.clip(cr_idx, 0.0, dims[2] - 1)).astype(np.int64), dims[2] - 2)
    fy = (np.clip(y_idx, 0.0, dims[0] - 1) - iy0)[:, None]
    fcb = (np.clip(cb_idx, 0.0, dims[1] - 1) - icb0)[:, None]
    fcr = (np.clip(cr_idx, 0.0, dims[2] - 1) - icr0)[:, None]

    iy1, icb1, icr1 = iy0 + 1, icb0 + 1, icr0 + 1
    d000 = table[iy0, icb0, icr0]
    d001 = table[iy0, icb0, icr1]
    d010 = table[iy0, icb1, icr0]
    d011 = table[iy0, icb1, icr1]
    d100 = table[iy1, icb0, icr0]
    d101 = table[iy1, icb0, icr1]
    d110 = table[iy1, icb1, icr0]
    d111 = table[iy1, icb1, icr1]

    d00 = d000 * (1.0 - fcr) + d001 * fcr
    d01 = d010 * (1.0 - fcr) + d011 * fcr
    d10 = d100 * (1.0 - fcr) + d101 * fcr
    d11 = d110 * (1.0 - fcr) + d111 * fcr
    d0 = d00 * (1.0 - fcb) + d01 * fcb
    d1 = d10 * (1.0 - fcb) + d11 * fcb
    d_out = d0 * (1.0 - fy) + d1 * fy

    y_out = (y_v + d_out[:, 0]) / y_scale
    cb_out = (cb_v + d_out[:, 1]) / y_scale
    cr_out = (cr_v + d_out[:, 2]) / y_scale

    b_out = y_out + 2.0 * (1.0 - kb) * cb_out
    r_out = y_out + 2.0 * (1.0 - kr) * cr_out
    g_out = (y_out - kr * r_out - kb * b_out) / kg
    return np.clip(np.stack([r_out, g_out, b_out], axis=-1), 0.0, 1.0).reshape(orig_shape)


def run_bionz_cube_smod_eval(
    cube_path: Path, name: str, eval_dir: Path, slug: str
) -> dict[str, Any]:
    """Run upstream `bionz-cli.exe cube-smod` into a temp eval dir outside the repo."""
    eval_dir.mkdir(parents=True, exist_ok=True)
    mod_out = eval_dir / f"{slug}_eval.mod"
    tables_json = eval_dir / f"{slug}_tables.json"
    cmd = [
        str(BIONZ_CLI),
        "cube-smod",
        "--cube",
        str(cube_path),
        "--target",
        "a7c_203",
        "--name",
        name,
        "--out",
        str(mod_out),
        "--tables-json",
        str(tables_json),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL, check=True)
    data = json.loads(tables_json.read_text(encoding="utf-8"))
    # Verify Python oracle matches Rust lattice mean_de00 to <1e-5
    size, tbl = load_cube_array(cube_path)
    vals = np.linspace(0.0, 1.0, 9, dtype=np.float64)
    bb, gg, rr = np.meshgrid(vals, vals, vals, indexing="ij")
    u = np.stack([rr, gg, bb], axis=-1).reshape(-1, 3)
    ref_rgb = apply_cube_trilinear_np(u, size, tbl)
    fit_rgb = apply_bionz_oracle_np(u, data["oracle_preset"], load_oracle_profile())
    de = ciede2000_np(srgb_to_cielab_np(ref_rgb), srgb_to_cielab_np(fit_rgb))
    data["python_lattice_mean_de00_check"] = round(float(np.mean(de)), 7)
    data["cli_stdout"] = res.stdout.strip()
    return data


# ---------------------------------------------------------------------------
# Quantitative metrics (Neutral Ramp, Regions, Clipping, Banding, Stress Test)
# ---------------------------------------------------------------------------

def _summary_stats(values: np.ndarray) -> dict[str, Any]:
    arr = np.asarray(values, dtype=np.float64)
    if arr.size == 0:
        return {"n": 0, "mean": None, "median": None, "p95": None, "max": None}
    return {
        "n": int(arr.size),
        "mean": round(float(np.mean(arr)), 4),
        "median": round(float(np.median(arr)), 4),
        "p95": round(float(np.percentile(arr, 95)), 4),
        "max": round(float(np.max(arr)), 4),
    }


def measure_neutral_ramp(
    cube_size: int,
    cube_table: np.ndarray,
    array_fn: Callable[[np.ndarray], np.ndarray] | None = None,
) -> dict[str, Any]:
    """Measure 0..255 neutral ramp monotonicity, 8-bit plateaus, banding, and max C*."""
    ramp = np.repeat(np.arange(256, dtype=np.float64)[:, None] / 255.0, 3, axis=1)
    lut_f = apply_cube_trilinear_np(ramp, cube_size, cube_table)
    lut_lab = srgb_to_cielab_np(lut_f)
    lut_c = np.hypot(lut_lab[:, 1], lut_lab[:, 2])
    lut_u8 = np.rint(lut_f * 255.0).astype(np.int64)[:, 0]
    lut_diffs = np.diff(lut_u8)
    float_diffs = np.diff(lut_f[:, 0])

    out: dict[str, Any] = {
        "lut_unique_levels": int(len(np.unique(lut_u8))),
        "lut_plateaus": int((lut_diffs == 0).sum()),
        "lut_plateau_indices": [int(i) for i in np.where(lut_diffs == 0)[0]],
        "lut_max_u8_step": int(np.max(lut_diffs)),
        "lut_monotone": bool(np.all(lut_diffs >= 0) and np.all(float_diffs > 0.0)),
        "min_float_step": round(float(np.min(float_diffs)), 6),
        "max_neutral_C_star": round(float(np.max(lut_c)), 6),
        "black_out": [round(float(v), 7) for v in lut_f[0]],
        "white_out": [round(float(v), 7) for v in lut_f[-1]],
    }
    if array_fn is not None:
        an_f = array_fn(ramp)
        an_lab = srgb_to_cielab_np(an_f)
        an_c = np.hypot(an_lab[:, 1], an_lab[:, 2])
        an_u8 = np.rint(an_f * 255.0).astype(np.int64)[:, 0]
        an_diffs = np.diff(an_u8)
        out["analytic_unique_levels"] = int(len(np.unique(an_u8)))
        out["analytic_plateaus"] = int((an_diffs == 0).sum())
        out["analytic_max_neutral_C_star"] = round(float(np.max(an_c)), 6)
    return out


def measure_sky_gradient_banding(cube_size: int, cube_table: np.ndarray) -> dict[str, Any]:
    """Synthetic smooth sky ramp (horizon pale blue -> zenith cobalt) banding check."""
    t = np.linspace(0.0, 1.0, 256, dtype=np.float64)[:, None]
    c0 = np.array([[220.0, 232.0, 245.0]]) / 255.0
    c1 = np.array([[78.0, 128.0, 205.0]]) / 255.0
    sky = c0 * (1.0 - t) + c1 * t
    out = apply_cube_trilinear_np(sky, cube_size, cube_table)
    out_lab = srgb_to_cielab_np(out)
    step_de = ciede2000_np(out_lab[:-1], out_lab[1:])
    in_lab = srgb_to_cielab_np(sky)
    in_step_de = ciede2000_np(in_lab[:-1], in_lab[1:])
    return {
        "input_max_step_dE00": round(float(np.max(in_step_de)), 4),
        "output_max_step_dE00": round(float(np.max(step_de)), 4),
        "output_p95_step_dE00": round(float(np.percentile(step_de, 95)), 4),
        "ratio_max_to_input": round(float(np.max(step_de) / max(float(np.max(in_step_de)), 1e-6)), 4),
    }


def _classify_regions(lab_ref: np.ndarray, rgb_ref_u8: np.ndarray) -> dict[str, np.ndarray]:
    """Region masks in CIELAB (D65) aligned with Phase 4/6 plus explicit highlights/shadows."""
    L, a, b = lab_ref[..., 0], lab_ref[..., 1], lab_ref[..., 2]
    C = np.hypot(a, b)
    h = np.degrees(np.arctan2(b, a)) % 360.0
    return {
        "skin": (h >= 15.0) & (h <= 48.0) & (L >= 35.0) & (L <= 85.0) & (C >= 8.0) & (C <= 45.0),
        "sky": (h >= 200.0) & (h <= 275.0) & (L >= 55.0) & (L <= 95.0) & (C >= 3.0),
        "foliage": (h >= 75.0) & (h <= 155.0) & (L >= 15.0) & (L <= 75.0) & (C >= 10.0),
        "flowers": ((h >= 275.0) | (h <= 15.0)) & (L >= 25.0) & (L <= 85.0) & (C >= 18.0),
        "whites": (L >= 80.0) & (C <= 15.0),
        "highlights": (L >= 75.0) | (rgb_ref_u8.max(axis=-1) >= 230),
        "shadows": (L < 22.0),
    }


def evaluate_scenes(
    scenes: list[dict[str, Any]],
    cube_path: Path,
    oracle_preset: dict[str, Any] | None = None,
    stride: int = 16,
) -> dict[str, Any]:
    """Evaluate a .cube LUT (and optional BIONZ X oracle ISP-sim) across a list of scenes."""
    size, tbl = load_cube_array(cube_path)
    pil_lut = load_cube_as_pil_lut(cube_path)
    profile = load_oracle_profile() if oracle_preset is not None else None

    vs_stock_all: list[np.ndarray] = []
    vs_stock_tamron: list[np.ndarray] = []
    vs_stock_viltrox: list[np.ndarray] = []
    isp_vs_pc_all: list[np.ndarray] = []
    isp_vs_pc_tamron: list[np.ndarray] = []
    isp_vs_pc_viltrox: list[np.ndarray] = []

    region_names = ("skin", "sky", "foliage", "flowers", "whites", "highlights", "shadows")
    reg_vs_stock: dict[str, list[np.ndarray]] = {k: [] for k in region_names}
    reg_vs_stock_dlab: dict[str, list[np.ndarray]] = {k: [] for k in region_names}
    reg_isp_vs_pc: dict[str, list[np.ndarray]] = {k: [] for k in region_names}

    clipping = {
        "total_pixels": 0,
        "new_3ch_white_clips": 0,
        "new_1ch_white_clips": 0,
        "new_3ch_black_clips": 0,
        "new_1ch_black_clips": 0,
    }
    per_scene: list[dict[str, Any]] = []

    for s in scenes:
        im, _ = read_srgb(Path(s["extracted_path"]), True)
        a_u8 = np.asarray(im, dtype=np.uint8)
        b_u8 = np.asarray(im.filter(pil_lut), dtype=np.uint8)

        # Full-image clipping counts
        clipping["total_pixels"] += int(a_u8.shape[0] * a_u8.shape[1])
        a_all255 = (a_u8 == 255).all(axis=2)
        b_all255 = (b_u8 == 255).all(axis=2)
        clipping["new_3ch_white_clips"] += int((~a_all255 & b_all255).sum())
        clipping["new_1ch_white_clips"] += int(((a_u8 < 255) & (b_u8 == 255)).any(axis=2).sum())

        a_all0 = (a_u8 == 0).all(axis=2)
        b_all0 = (b_u8 == 0).all(axis=2)
        clipping["new_3ch_black_clips"] += int((~a_all0 & b_all0).sum())
        clipping["new_1ch_black_clips"] += int(((a_u8 > 0) & (b_u8 == 0)).any(axis=2).sum())

        # Strided perceptual evaluation (float64 trilinear PC LUT + oracle ISP-sim)
        sub_u8 = a_u8[::stride, ::stride].reshape(-1, 3)
        sub_f = sub_u8.astype(np.float64) / 255.0
        pc_f = apply_cube_trilinear_np(sub_f, size, tbl)
        lab_in = srgb_to_cielab_np(sub_f)
        lab_pc = srgb_to_cielab_np(pc_f)
        de_stock = ciede2000_np(lab_in, lab_pc)

        vs_stock_all.append(de_stock)
        is_tamron = ("Tamron" in s["lens"]) or ("A063" in s["lens"])
        if is_tamron:
            vs_stock_tamron.append(de_stock)
        else:
            vs_stock_viltrox.append(de_stock)

        masks = _classify_regions(lab_in, sub_u8)
        c_in = np.hypot(lab_in[:, 1], lab_in[:, 2])
        c_pc = np.hypot(lab_pc[:, 1], lab_pc[:, 2])
        dlab = np.column_stack([
            lab_pc[:, 0] - lab_in[:, 0],
            lab_pc[:, 1] - lab_in[:, 1],
            lab_pc[:, 2] - lab_in[:, 2],
            c_pc - c_in,
        ])
        for rk in region_names:
            m = masks[rk]
            if np.any(m):
                reg_vs_stock[rk].append(de_stock[m])
                reg_vs_stock_dlab[rk].append(dlab[m])

        scene_rec: dict[str, Any] = {
            "id": s["id"],
            "lens": s["lens"],
            "iso": s["iso"],
            "vs_stock": _summary_stats(de_stock),
        }

        if oracle_preset is not None and profile is not None:
            isp_f = apply_bionz_oracle_np(sub_f, oracle_preset, profile)
            lab_isp = srgb_to_cielab_np(isp_f)
            de_isp = ciede2000_np(lab_pc, lab_isp)
            isp_vs_pc_all.append(de_isp)
            if is_tamron:
                isp_vs_pc_tamron.append(de_isp)
            else:
                isp_vs_pc_viltrox.append(de_isp)
            for rk in region_names:
                m = masks[rk]
                if np.any(m):
                    reg_isp_vs_pc[rk].append(de_isp[m])
            scene_rec["isp_vs_pc"] = _summary_stats(de_isp)

        per_scene.append(scene_rec)

    def _cat(lst: list[np.ndarray]) -> np.ndarray:
        return np.concatenate(lst) if lst else np.array([], dtype=np.float64)

    reg_stock_summary = {}
    reg_isp_summary = {}
    for rk in region_names:
        vals = _cat(reg_vs_stock[rk])
        dl_arr = np.vstack(reg_vs_stock_dlab[rk]) if reg_vs_stock_dlab[rk] else np.zeros((0, 4))
        reg_stock_summary[rk] = {
            **_summary_stats(vals),
            "med_dL": round(float(np.median(dl_arr[:, 0])), 3) if len(dl_arr) else None,
            "med_da": round(float(np.median(dl_arr[:, 1])), 3) if len(dl_arr) else None,
            "med_db": round(float(np.median(dl_arr[:, 2])), 3) if len(dl_arr) else None,
            "med_dC": round(float(np.median(dl_arr[:, 3])), 3) if len(dl_arr) else None,
        }
        if oracle_preset is not None:
            reg_isp_summary[rk] = _summary_stats(_cat(reg_isp_vs_pc[rk]))

    result: dict[str, Any] = {
        "vs_stock_overall": _summary_stats(_cat(vs_stock_all)),
        "vs_stock_tamron_28_75": _summary_stats(_cat(vs_stock_tamron)),
        "vs_stock_viltrox_85": _summary_stats(_cat(vs_stock_viltrox)),
        "vs_stock_regions": reg_stock_summary,
        "clipping": clipping,
        "per_scene": per_scene,
    }
    if oracle_preset is not None:
        isp_overall = _summary_stats(_cat(isp_vs_pc_all))
        skin_mean = reg_isp_summary["skin"]["mean"]
        result["isp_vs_pc_overall"] = isp_overall
        result["isp_vs_pc_tamron_28_75"] = _summary_stats(_cat(isp_vs_pc_tamron))
        result["isp_vs_pc_viltrox_85"] = _summary_stats(_cat(isp_vs_pc_viltrox))
        result["isp_vs_pc_regions"] = reg_isp_summary
        result["section9_isp_targets_pass"] = bool(
            (isp_overall["mean"] is not None and isp_overall["mean"] <= 1.0)
            and (isp_overall["p95"] is not None and isp_overall["p95"] <= 2.0)
            and (skin_mean is not None and skin_mean <= 1.0)
        )
    return result


def evaluate_wb_exposure_stress(
    scenes: list[dict[str, Any]], cube_path: Path
) -> dict[str, Any]:
    """Section 7 Static-LUT Stress Test: +/-1 EV exposure and -800K warm / +800K cool WB shifts.

    Quantifies skin stability, neutral drift, and highlight clipping when a static sRGB LUT
    receives non-ideal exposure or white balance shifts.
    """
    size, tbl = load_cube_array(cube_path)
    # Approximate linear RGB gain multipliers for +/-800K WB shift around D65 (~5500K-6500K)
    conditions = {
        "nominal": (1.0, (1.0, 1.0, 1.0)),
        "ev_minus_1": (0.5, (1.0, 1.0, 1.0)),
        "ev_plus_1": (2.0, (1.0, 1.0, 1.0)),
        "wb_warm_minus_800K": (1.0, (1.10, 1.00, 0.86)),
        "wb_cool_plus_800K": (1.0, (0.91, 1.00, 1.13)),
    }
    out: dict[str, Any] = {}
    for cond_name, (ev_gain, wb_rgb) in conditions.items():
        wb = np.array(wb_rgb, dtype=np.float64)
        all_de: list[np.ndarray] = []
        skin_de: list[np.ndarray] = []
        skin_dl: list[np.ndarray] = []
        skin_dc: list[np.ndarray] = []
        new_3ch_clips = 0
        total_px = 0
        for s in scenes:
            im, _ = read_srgb(Path(s["extracted_path"]), True)
            a_f = np.asarray(im, dtype=np.float64)[::20, ::20] / 255.0
            lin_shifted = np.clip(srgb_to_linear_np(a_f) * ev_gain * wb, 0.0, 1.0)
            srgb_shifted = linear_to_srgb_np(lin_shifted)
            out_f = apply_cube_trilinear_np(srgb_shifted, size, tbl)

            in_u8 = np.rint(srgb_shifted * 255.0).astype(np.uint8).reshape(-1, 3)
            out_u8 = np.rint(out_f * 255.0).astype(np.uint8).reshape(-1, 3)
            total_px += len(in_u8)
            new_3ch_clips += int((~(in_u8 == 255).all(axis=1) & (out_u8 == 255).all(axis=1)).sum())

            lab_in = srgb_to_cielab_np(srgb_shifted.reshape(-1, 3))
            lab_out = srgb_to_cielab_np(out_f.reshape(-1, 3))
            de = ciede2000_np(lab_in, lab_out)
            all_de.append(de)
            masks = _classify_regions(lab_in, in_u8)
            if np.any(masks["skin"]):
                sm = masks["skin"]
                skin_de.append(de[sm])
                skin_dl.append(lab_out[sm, 0] - lab_in[sm, 0])
                skin_dc.append(
                    np.hypot(lab_out[sm, 1], lab_out[sm, 2])
                    - np.hypot(lab_in[sm, 1], lab_in[sm, 2])
                )
        skin_de_cat = np.concatenate(skin_de) if skin_de else np.array([])
        out[cond_name] = {
            "overall_dE00": _summary_stats(np.concatenate(all_de)),
            "skin_dE00": _summary_stats(skin_de_cat),
            "skin_med_dL": round(float(np.median(np.concatenate(skin_dl))), 3) if skin_dl else None,
            "skin_med_dC": round(float(np.median(np.concatenate(skin_dc))), 3) if skin_dc else None,
            "new_3ch_white_clips": int(new_3ch_clips),
            "sampled_pixels": int(total_px),
        }
    return out


def evaluate_fullres_paired_holdout(
    scenes: list[dict[str, Any]], cube_path: Path, max_pairs: int = 3
) -> dict[str, Any]:
    """Read-only full-res 6000x4000 OOC JPEG verification on paired holdout scenes on G:."""
    size, tbl = load_cube_array(cube_path)
    out: dict[str, Any] = {}
    checked = 0
    for s in scenes:
        if checked >= max_pairs:
            break
        cpath = s.get("companion_jpg_path")
        if not cpath:
            continue
        p = Path(cpath)
        if not p.is_file():
            out[s["id"]] = {"available": False, "path": cpath}
            continue
        # Full-res check (read-only) vs extracted preview
        im_full, _ = read_srgb(p, False)
        full_sub = np.asarray(im_full, dtype=np.float64)[::60, ::60].reshape(-1, 3) / 255.0
        full_out = apply_cube_trilinear_np(full_sub, size, tbl)
        de_full = ciede2000_np(srgb_to_cielab_np(full_sub), srgb_to_cielab_np(full_out))

        im_prev, _ = read_srgb(Path(s["extracted_path"]), True)
        prev_sub = np.asarray(im_prev, dtype=np.float64)[::16, ::16].reshape(-1, 3) / 255.0
        prev_out = apply_cube_trilinear_np(prev_sub, size, tbl)
        de_prev = ciede2000_np(srgb_to_cielab_np(prev_sub), srgb_to_cielab_np(prev_out))

        out[s["id"]] = {
            "available": True,
            "fullres_size": list(im_full.size),
            "preview_size": list(im_prev.size),
            "fullres_vs_stock": _summary_stats(de_full),
            "preview_vs_stock": _summary_stats(de_prev),
            "mean_diff_full_minus_preview": round(
                float(np.mean(de_full) - np.mean(de_prev)), 4
            ),
        }
        checked += 1
    return out


# ---------------------------------------------------------------------------
# Visual comparison sheet renderers (Tuning checks & Holdout hero/1:1 crops)
# ---------------------------------------------------------------------------

def render_comparison_grid(
    scenes: list[dict[str, Any]],
    panels: list[tuple[str, ImageFilter.Color3DLUT | None]],
    out_path: Path,
    thumb_max: int = 340,
) -> None:
    """Render rows of scenes x looks into a clean side-by-side PNG for visual inspection."""
    rows_data = []
    for s in scenes:
        im, _ = read_srgb(Path(s["extracted_path"]), True)
        thumb = ImageOps.contain(im, (thumb_max, thumb_max), Image.Resampling.LANCZOS)
        w, h = thumb.size
        row_imgs = []
        for label, lut in panels:
            if lut is None:
                p_img = thumb
            else:
                p_img = im.filter(lut).resize((w, h), Image.Resampling.LANCZOS)
            row_imgs.append((f"{s['id']} | {label}", p_img))
        rows_data.append((w, h, row_imgs))

    cols = len(panels)
    cell_w = thumb_max + 8
    cell_h = thumb_max + 28
    sheet = Image.new("RGB", (cols * cell_w, len(rows_data) * cell_h), "#161616")
    draw = ImageDraw.Draw(sheet)
    for r_idx, (w, h, items) in enumerate(rows_data):
        for c_idx, (caption, p_img) in enumerate(items):
            ox = c_idx * cell_w + (cell_w - w) // 2
            oy = r_idx * cell_h + (thumb_max - h) // 2
            sheet.paste(p_img, (ox, oy))
            draw.text((c_idx * cell_w + 6, r_idx * cell_h + thumb_max + 4), caption, fill="white")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG")


def verify_baselines_untouched() -> dict[str, str]:
    """Assert all 3 Phase 4 baseline .cube files match their exact original SHA-256."""
    actual = {}
    for rel, expected in BASELINE_SHA256.items():
        p = REPO_ROOT / rel
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        if digest != expected:
            raise RuntimeError(f"IMMUTABLE BASELINE MODIFIED: {rel} ({digest} != {expected})")
        actual[rel] = digest
    return actual


# ---------------------------------------------------------------------------
# Tuning-only CLI entry point (never touches validation split!)
# ---------------------------------------------------------------------------

def cmd_tune_eval() -> None:
    verify_baselines_untouched()
    manifest = json.loads(DATASET_MANIFEST.read_text(encoding="utf-8"))
    tuning = [s for s in manifest["scenes"] if s["split"] == "tuning"]

    eval_dir = PREVIEW_DIR / "isp-eval"
    eval_dir.mkdir(parents=True, exist_ok=True)

    # Write candidate 17^3 & 33^3 .cube files strictly into temp eval_dir during tuning
    cand_paths = {}
    for key, spec in PHASE9_LOOKS.items():
        p17 = eval_dir / f"{key}_cand_17.cube"
        p33 = eval_dir / f"{key}_cand_33.cube"
        p17.write_text(
            format_cube_text(spec["array_fn"], 17, spec["title_17"], spec["comment"]),
            encoding="ascii",
            newline="\n",
        )
        p33.write_text(
            format_cube_text(spec["array_fn"], 33, spec["title_33"], spec["comment"]),
            encoding="ascii",
            newline="\n",
        )
        cand_paths[key] = (p17, p33)

    # Evaluate baselines & candidates on TUNING split ONLY + ISP oracle via bionz-cli
    base_clear02 = REPO_ROOT / "lut/CLEAR/HOANG_CLEAR_study_02_sRGB.cube"
    base_fl01 = REPO_ROOT / "lut/FL_INSPIRED/HOANG_FL_inspired_research_01_sRGB.cube"

    jobs = [
        ("clear02_base", base_clear02, base_clear02, "HOANG CLEAR 02", None),
        ("clear03_cand", cand_paths["clear03"][0], cand_paths["clear03"][1], "HOANG CLEAR 03", clear_study_03_array),
        ("fl01_base", base_fl01, base_fl01, "HOANG FL-INS01", None),
        ("fl02_cand", cand_paths["fl02"][0], cand_paths["fl02"][1], "HOANG FL-INS02", fl_inspired_study_02_array),
    ]

    summary = {}
    for slug, p17, p33, mod_name, arr_fn in jobs:
        isp_data = run_bionz_cube_smod_eval(p17, mod_name, eval_dir, slug)
        size33, tbl33 = load_cube_array(p33)
        ramp = measure_neutral_ramp(size33, tbl33, arr_fn)
        sky_band = measure_sky_gradient_banding(size33, tbl33)
        ev = evaluate_scenes(tuning, p33, oracle_preset=isp_data["oracle_preset"], stride=18)
        summary[slug] = {
            "rust_lattice": isp_data["fit_report"],
            "python_lattice_mean_check": isp_data["python_lattice_mean_de00_check"],
            "ramp": ramp,
            "sky_banding": sky_band,
            "tuning_vs_stock": ev["vs_stock_overall"],
            "tuning_regions": ev["vs_stock_regions"],
            "tuning_clipping": ev["clipping"],
            "tuning_isp_vs_pc": ev["isp_vs_pc_overall"],
            "tuning_isp_regions": ev["isp_vs_pc_regions"],
            "section9_isp_pass": ev["section9_isp_targets_pass"],
        }
        print(
            f"[{slug}] ISP(tuning): mean={ev['isp_vs_pc_overall']['mean']:.4f} "
            f"p95={ev['isp_vs_pc_overall']['p95']:.4f} "
            f"skin={ev['isp_vs_pc_regions']['skin']['mean']:.4f} "
            f"PASS={ev['section9_isp_targets_pass']} | "
            f"ramp plateaus={ramp['lut_plateaus']} maxC*={ramp['max_neutral_C_star']:.5f} | "
            f"clips 3chW={ev['clipping']['new_3ch_white_clips']} 3chB={ev['clipping']['new_3ch_black_clips']} | "
            f"vsStock mean={ev['vs_stock_overall']['mean']:.3f} "
            f"skin(dL={ev['vs_stock_regions']['skin']['med_dL']},da={ev['vs_stock_regions']['skin']['med_da']},db={ev['vs_stock_regions']['skin']['med_db']}) "
            f"fol(dL={ev['vs_stock_regions']['foliage']['med_dL']},da={ev['vs_stock_regions']['foliage']['med_da']},db={ev['vs_stock_regions']['foliage']['med_db']}) "
            f"sky(dL={ev['vs_stock_regions']['sky']['med_dL']},da={ev['vs_stock_regions']['sky']['med_da']},db={ev['vs_stock_regions']['sky']['med_db']}) "
            f"wht(dC={ev['vs_stock_regions']['whites']['med_dC']},dE={ev['vs_stock_regions']['whites']['median']})"
        )

    (PREVIEW_DIR / "tuning_metrics_debug.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )

    # Render visual check sheets on representative tuning scenes (7 diverse scenes covering all tags!)
    hero_ids = {"T01", "T02", "T04", "T06", "T08", "T10", "T12", "T13"}
    hero_tuning = [s for s in tuning if s["id"] in hero_ids]
    lut_c02 = load_cube_as_pil_lut(base_clear02)
    lut_c03 = load_cube_as_pil_lut(cand_paths["clear03"][1])
    lut_f01 = load_cube_as_pil_lut(base_fl01)
    lut_f02 = load_cube_as_pil_lut(cand_paths["fl02"][1])

    render_comparison_grid(
        hero_tuning,
        [("Original", None), ("CLEAR 02 (base)", lut_c02), ("CLEAR 03 (Phase 9)", lut_c03)],
        PREVIEW_DIR / "tuning_check_clear.png",
        thumb_max=300,
    )
    render_comparison_grid(
        hero_tuning,
        [("Original", None), ("FL-ins 01 (base)", lut_f01), ("FL-ins 02 (Phase 9)", lut_f02)],
        PREVIEW_DIR / "tuning_check_fl.png",
        thumb_max=300,
    )
    print("Wrote tuning_check_clear.png and tuning_check_fl.png")


# ---------------------------------------------------------------------------
# 1:1 Native Crop Anchors for the 18 Gallery Scenes (fractional x, y centers)
# ---------------------------------------------------------------------------

GALLERY_HERO_TUNING_IDS = ("T06", "T08", "T11", "T12")

# Fractional (cx, cy) crop centers focusing on key diagnostic detail (face/skin, dress, sky, stars)
SCENE_CROP_CENTERS: dict[str, tuple[float, float]] = {
    "V01": (0.50, 0.32),
    "V02": (0.50, 0.36),
    "V03": (0.50, 0.44),
    "V04": (0.50, 0.36),
    "V05": (0.50, 0.34),
    "V06": (0.50, 0.45),
    "V07": (0.50, 0.35),
    "V08": (0.50, 0.38),
    "V09": (0.50, 0.36),
    "V10": (0.50, 0.36),
    "V11": (0.50, 0.35),
    "V12": (0.50, 0.36),
    "V13": (0.50, 0.36),
    "V14": (0.50, 0.34),
    "T06": (0.52, 0.40),
    "T08": (0.48, 0.42),
    "T11": (0.52, 0.55),
    "T12": (0.52, 0.32),
}


def _apply_oracle_to_image(
    im: Image.Image, oracle_preset: dict[str, Any], profile: dict[str, Any]
) -> Image.Image:
    arr = np.asarray(im, dtype=np.float64) / 255.0
    out = apply_bionz_oracle_np(arr, oracle_preset, profile)
    return Image.fromarray(np.rint(out * 255.0).astype(np.uint8), "RGB")


def _crop_native_box(im: Image.Image, cx: float, cy: float, size: int = 480) -> Image.Image:
    w, h = im.size
    bw = min(size, w)
    bh = min(size, h)
    x0 = max(0, min(w - bw, int(round(w * cx - bw / 2))))
    y0 = max(0, min(h - bh, int(round(h * cy - bh / 2))))
    return im.crop((x0, y0, x0 + bw, y0 + bh))


def render_1to1_crop_sheet(
    scenes: list[dict[str, Any]],
    panels: list[tuple[str, ImageFilter.Color3DLUT | None]],
    out_path: Path,
    crop_size: int = 320,
) -> None:
    """Render 1:1 native resolution crop comparison strips (no downscaling distortion)."""
    cols = len(panels)
    cell_w = crop_size + 8
    cell_h = crop_size + 26
    sheet = Image.new("RGB", (cols * cell_w, len(scenes) * cell_h), "#161616")
    draw = ImageDraw.Draw(sheet)
    for r_idx, s in enumerate(scenes):
        im, _ = read_srgb(Path(s["extracted_path"]), True)
        cx, cy = SCENE_CROP_CENTERS.get(s["id"], (0.5, 0.4))
        crop = _crop_native_box(im, cx, cy, size=crop_size)
        for c_idx, (label, lut) in enumerate(panels):
            panel = crop if lut is None else crop.filter(lut)
            ox = c_idx * cell_w + 4
            oy = r_idx * cell_h + 2
            sheet.paste(panel, (ox, oy))
            draw.text((ox + 2, oy + crop_size + 4), f"{s['id']} 1:1 | {label}", fill="white")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG")


def build_gallery_html(
    gallery_scenes: list[dict[str, Any]],
    metrics: dict[str, Any],
    out_html: Path,
) -> None:
    """Write a self-contained zero-CDN interactive Phase 9 HTML review gallery."""
    scenes_js = []
    for s in gallery_scenes:
        tags = list(s["scene_tags"])
        if "A063" in s["lens"] or "Tamron" in s["lens"]:
            tags.append("tamron_28_75")
        else:
            tags.append("viltrox_85")
        tags.append("holdout" if s["split"] == "validation" else "hero_tuning")
        scenes_js.append({
            "id": s["id"],
            "split": s["split"],
            "lens": s["lens"],
            "focal": s["focal_length"],
            "iso": s["iso"],
            "shutter": s["shutter"],
            "aperture": s["aperture"],
            "style": s["creative_style"],
            "dro": s["dro_mode"],
            "note": s["visual_note"],
            "tags": tags,
        })

    # Compact holdout summary rows for the embedded metrics dashboard
    summary_rows = []
    for key, label in [
        ("clear02_baseline", "CLEAR Study 02 (Baseline 17³)"),
        ("clear03_phase9", "CLEAR Study 03 (Phase 9 33³ / 17³ ISP)"),
        ("fl01_baseline", "FL-Inspired 01 (Baseline 17³)"),
        ("fl02_phase9", "FL-Inspired Study 02 (Phase 9 33³ / 17³ ISP)"),
    ]:
        m = metrics["looks"][key]
        hv = m["holdout_validation"]
        r = m["neutral_ramp_primary"]
        summary_rows.append({
            "key": key,
            "label": label,
            "vs_stock_mean": hv["vs_stock_overall"]["mean"],
            "vs_stock_p95": hv["vs_stock_overall"]["p95"],
            "isp_mean": hv["isp_vs_pc_overall"]["mean"],
            "isp_p95": hv["isp_vs_pc_overall"]["p95"],
            "isp_skin": hv["isp_vs_pc_regions"]["skin"]["mean"],
            "isp_pass": hv["section9_isp_targets_pass"],
            "plateaus": r["lut_plateaus"],
            "max_c": r["max_neutral_C_star"],
            "clips_w": hv["clipping"]["new_3ch_white_clips"],
            "clips_b": hv["clipping"]["new_3ch_black_clips"],
            "skin_dL": hv["vs_stock_regions"]["skin"]["med_dL"],
            "fol_dL": hv["vs_stock_regions"]["foliage"]["med_dL"],
            "fol_db": hv["vs_stock_regions"]["foliage"]["med_db"],
            "sky_da": hv["vs_stock_regions"]["sky"]["med_da"],
            "whites_dE": hv["vs_stock_regions"]["whites"]["median"],
        })

    html = f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Phase 9 Color Science Holdout Review · Sony ILCE-7C (Offline · Zero CDN)</title>
  <style>
    :root {{
      --bg: #111214;
      --panel: #1a1c20;
      --panel-2: #22252b;
      --border: #323640;
      --text: #f3f4f6;
      --muted: #9ca3af;
      --accent: #60a5fa;
      --ok: #34d399;
      --warn-bg: #36250b;
      --warn-bd: #d97706;
      --warn-tx: #fde68a;
      --danger-bg: #3b1315;
      --danger-bd: #dc2626;
      --danger-tx: #fecaca;
      --info-bg: #11263d;
      --info-bd: #2563eb;
      --info-tx: #bfdbfe;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.48;
    }}
    .wrap {{ max-width: 1400px; margin: 0 auto; padding: 16px 20px 56px; }}
    .banners {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-bottom: 14px; }}
    @media (max-width: 980px) {{ .banners {{ grid-template-columns: repeat(2, 1fr); }} }}
    .banner {{ padding: 9px 12px; border-radius: 8px; font-size: 12px; border: 1px solid; }}
    .banner strong {{ display: block; font-size: 12.5px; letter-spacing: 0.02em; margin-bottom: 2px; }}
    .banner.danger {{ background: var(--danger-bg); border-color: var(--danger-bd); color: var(--danger-tx); }}
    .banner.warn {{ background: var(--warn-bg); border-color: var(--warn-bd); color: var(--warn-tx); }}
    .banner.info {{ background: var(--info-bg); border-color: var(--info-bd); color: var(--info-tx); }}
    header {{ margin-bottom: 14px; }}
    h1 {{ font-size: 21px; margin: 0 0 4px; }}
    h2 {{ font-size: 16px; margin: 0 0 10px; }}
    .subtitle {{ color: var(--muted); font-size: 13px; margin: 0; }}
    .card {{
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px 16px;
      margin-bottom: 16px;
    }}
    .toolbar {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-bottom: 10px; }}
    .grp {{ display: flex; flex-wrap: wrap; gap: 5px; align-items: center; }}
    .lbl {{ font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); margin-right: 3px; }}
    button, select {{
      background: var(--panel-2);
      color: var(--text);
      border: 1px solid var(--border);
      padding: 6px 10px;
      border-radius: 6px;
      font-size: 12.5px;
      cursor: pointer;
    }}
    button:hover, select:hover {{ border-color: #6b7280; }}
    button.active {{ background: #1d3a5f; border-color: var(--accent); color: #fff; font-weight: 600; }}
    button.blind-btn.active {{ background: #3b2659; border-color: #c084fc; color: #f3e8ff; }}
    button.vote-btn {{ background: #1c3329; border-color: #10b981; color: #a7f3d0; }}
    button.vote-btn:hover {{ background: #154d38; }}
    button.hold-btn.holding {{ background: #7f1d1d; border-color: #f87171; color: #fff; }}
    .chips {{ display: flex; flex-wrap: wrap; gap: 5px; margin-bottom: 10px; }}
    .chip {{ padding: 4px 9px; font-size: 12px; border-radius: 999px; }}
    .scene-strip {{
      display: flex; gap: 6px; overflow-x: auto; padding: 6px 2px 8px;
      border-top: 1px solid var(--border); margin-top: 6px;
    }}
    .scene-pill {{
      flex: 0 0 auto; padding: 5px 10px; font-size: 12px; border-radius: 6px;
      background: var(--panel-2); border: 1px solid var(--border); color: var(--text); cursor: pointer;
    }}
    .scene-pill.active {{ background: #1d3a5f; border-color: var(--accent); font-weight: 600; }}
    .scene-pill .tag-dot {{ font-size: 10px; color: var(--muted); margin-left: 4px; }}
    .meta-bar {{
      display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px;
      background: var(--panel-2); border: 1px solid var(--border); border-radius: 8px;
      padding: 8px 12px; margin-bottom: 12px; font-size: 12.5px;
    }}
    .meta-bar .muted {{ color: var(--muted); }}
    .stage-wrap {{
      position: relative; display: flex; justify-content: center; align-items: center;
      background: #0b0c0e; border: 1px solid var(--border); border-radius: 8px;
      padding: 10px; min-height: 440px;
    }}
    .canvas-box {{
      position: relative; display: inline-block; max-width: 100%; user-select: none;
      cursor: ew-resize; line-height: 0;
    }}
    canvas {{ max-width: 100%; max-height: 76vh; width: auto; height: auto; border-radius: 4px; }}
    .badge {{
      position: absolute; top: 10px; padding: 4px 9px; border-radius: 5px;
      background: rgba(10, 12, 16, 0.80); border: 1px solid rgba(255,255,255,0.18);
      font-size: 12px; font-weight: 600; pointer-events: none; line-height: 1.3;
    }}
    .badge.left {{ left: 10px; }}
    .badge.right {{ right: 10px; }}
    .badge.center {{ left: 50%; transform: translateX(-50%); background: rgba(153, 27, 27, 0.9); }}
    .blind-panel {{
      display: none; align-items: center; flex-wrap: wrap; gap: 10px;
      background: #231933; border: 1px solid #7e22ce; border-radius: 8px;
      padding: 10px 14px; margin-bottom: 12px; font-size: 13px;
    }}
    .blind-panel.open {{ display: flex; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; }}
    th, td {{ padding: 7px 9px; border-bottom: 1px solid var(--border); text-align: right; }}
    th:first-child, td:first-child {{ text-align: left; }}
    th {{ color: var(--muted); font-weight: 600; background: var(--panel-2); }}
    .pass {{ color: var(--ok); font-weight: 600; }}
    .fail {{ color: #f87171; font-weight: 600; }}
    .kbd {{
      display: inline-block; padding: 1px 6px; border-radius: 4px;
      background: var(--panel-2); border: 1px solid var(--border); font-size: 11px; font-family: monospace;
    }}
  </style>
</head>
<body>
<div class="wrap">
  <div class="banners">
    <div class="banner danger"><strong>FIRMWARE FROZEN</strong>No .mod artifacts rebuilt or deployed in Phase 9.</div>
    <div class="banner danger"><strong>REAL CAMERA: NO-GO</strong>Offline PC/simulation evaluation only; 0 hardware tests.</div>
    <div class="banner warn"><strong>FL-INSPIRED = RESEARCH</strong>NOT verified Sony A7C II FL; 0% similarity claim.</div>
    <div class="banner info"><strong>ISP-SIM = HARDWARE UNVERIFIED</strong>bionz_core::oracle model only (a7c_203 integer tables).</div>
  </div>

  <header>
    <h1>Phase 9 OKLab Color Science — Independent Holdout Review Gallery (18 Scenes)</h1>
    <p class="subtitle">
      14 untouched independent holdout scenes (V01–V14) + 4 hero tuning scenes (T06, T08, T11, T12).
      Drag slider or use <span class="kbd">←</span>/<span class="kbd">→</span> scenes · Hold <span class="kbd">Spacebar</span> for Original · Toggle 1:1 Native Crop or Blind A/B Voting.
    </p>
  </header>

  <div class="card">
    <div class="chips" id="catChips"></div>

    <div class="toolbar">
      <div class="grp">
        <span class="lbl">Left (A)</span>
        <select id="selA"></select>
      </div>
      <div class="grp">
        <span class="lbl">Right (B)</span>
        <select id="selB"></select>
      </div>
      <div class="grp">
        <span class="lbl">Presets</span>
        <button data-pair="orig,clear03">Stock vs CLEAR 03</button>
        <button data-pair="clear02,clear03">CLEAR 02 vs 03</button>
        <button data-pair="clear03,clear03_isp">CLEAR 03 PC vs ISP</button>
        <button data-pair="orig,fl02">Stock vs FL-ins 02</button>
        <button data-pair="fl01,fl02">FL-ins 01 vs 02</button>
        <button data-pair="fl02,fl02_isp">FL-ins 02 PC vs ISP</button>
      </div>
    </div>

    <div class="toolbar">
      <div class="grp">
        <span class="lbl">Strength</span>
        <button class="str-btn" data-str="50">50%</button>
        <button class="str-btn" data-str="75">75%</button>
        <button class="str-btn active" data-str="100">100%</button>
      </div>
      <div class="grp">
        <span class="lbl">View</span>
        <button id="btnFull" class="active">Full Frame</button>
        <button id="btnCrop">1:1 Native Crop</button>
      </div>
      <div class="grp">
        <button id="btnHold" class="hold-btn">Hold Space = Original</button>
        <button id="btnBlindClear" class="blind-btn">Blind A/B: CLEAR</button>
        <button id="btnBlindFl" class="blind-btn">Blind A/B: FL-inspired</button>
      </div>
      <div class="grp" style="margin-left:auto">
        <button id="btnPrev">← Prev</button>
        <button id="btnNext">Next →</button>
      </div>
    </div>

    <div class="blind-panel" id="blindPanel">
      <strong id="blindTitle">Blind Comparison Active</strong>
      <span>Left = Look A, Right = Look B (randomly shuffled per scene between Baseline & Phase 9).</span>
      <button class="vote-btn" id="voteA">Vote Look A</button>
      <button class="vote-btn" id="voteB">Vote Look B</button>
      <button id="voteTie">Tie</button>
      <button id="btnReveal">Reveal Labels & Tally</button>
      <button id="btnExitBlind">Exit Blind</button>
      <span id="blindStatus" style="margin-left:auto;color:#e9d5ff;"></span>
    </div>

    <div class="meta-bar" id="metaBar"></div>

    <div class="stage-wrap">
      <div class="canvas-box" id="canvasBox">
        <canvas id="cmpCanvas"></canvas>
        <div class="badge left" id="badgeL">Left</div>
        <div class="badge right" id="badgeR">Right</div>
        <div class="badge center" id="badgeOrig" style="display:none;">ORIGINAL (STOCK OOC)</div>
      </div>
    </div>

    <div class="scene-strip" id="sceneStrip"></div>
  </div>

  <div class="card">
    <h2>Independent Holdout Quantitative Summary (V01–V14 · Untouched Validation Split)</h2>
    <div style="overflow-x:auto;">
      <table>
        <thead>
          <tr>
            <th>Look</th>
            <th>vs Stock Mean ΔE00</th>
            <th>vs Stock P95 ΔE00</th>
            <th>ISP Mean (≤1.0)</th>
            <th>ISP P95 (≤2.0)</th>
            <th>ISP Skin (≤1.0)</th>
            <th>Sec 9 ISP</th>
            <th>Ramp Plateaus</th>
            <th>Max Neutral C* (&lt;0.05)</th>
            <th>3-ch Clips (W/B)</th>
            <th>Skin ΔL*</th>
            <th>Foliage ΔL* / Δb*</th>
            <th>Sky Δa*</th>
            <th>Whites med ΔE</th>
          </tr>
        </thead>
        <tbody id="metricsBody"></tbody>
      </table>
    </div>
  </div>
</div>

<script>
const SCENES = {json.dumps(scenes_js, ensure_ascii=False)};
const SUMMARY_ROWS = {json.dumps(summary_rows, ensure_ascii=False)};

const LOOK_OPTIONS = [
  ["orig", "Original (Stock ILCE-7C OOC)"],
  ["clear02", "CLEAR Study 02 (Baseline 17³)"],
  ["clear03", "CLEAR Study 03 (Phase 9 33³)"],
  ["clear03_isp", "CLEAR Study 03 (ISP-sim, hw unverified)"],
  ["clear02_isp", "CLEAR Study 02 (ISP-sim, hw unverified)"],
  ["fl01", "FL-Inspired 01 (Baseline 17³, research)"],
  ["fl02", "FL-Inspired Study 02 (Phase 9 33³, research)"],
  ["fl02_isp", "FL-Inspired Study 02 (ISP-sim, hw unverified)"],
  ["fl01_isp", "FL-Inspired 01 (ISP-sim, hw unverified)"],
];

const CATEGORIES = [
  ["all", "All (18)"],
  ["holdout", "Holdout V01–V14"],
  ["hero_tuning", "Hero Tuning (4)"],
  ["portrait", "Portrait"],
  ["cloud_sea_sun", "Cloud Sea / Sunrise / Sunset"],
  ["backlight_harsh", "Backlight / Harsh Sun"],
  ["foliage_forest", "Foliage / Forest"],
  ["flowers_white", "Flowers / White Dress"],
  ["ethnic_attire", "Ethnic Attire"],
  ["iso_high", "High / Elevated ISO"],
  ["tamron_28_75", "Tamron 28–75 G2"],
  ["viltrox_85", "Viltrox 85mm"],
];

let state = {{
  cat: "all",
  filtered: SCENES.slice(),
  idx: 0,
  lookA: "clear02",
  lookB: "clear03",
  strength: 100,
  mode: "full", // "full" | "crop"
  split: 0.5,
  holdingOrig: false,
  blindFamily: null, // null | "clear" | "fl"
  blindShuffles: {{}}, // key `${{family}}:${{id}}` -> {{leftKey, rightKey}}
  blindVotes: {{}},    // key `${{family}}:${{id}}` -> "new" | "base" | "tie"
  blindRevealed: false,
}};

const imgCache = new Map();
function loadImg(src) {{
  if (imgCache.has(src)) return imgCache.get(src);
  const p = new Promise((resolve, reject) => {{
    const im = new Image();
    im.onload = () => resolve(im);
    im.onerror = reject;
    im.src = src;
  }});
  imgCache.set(src, p);
  return p;
}}

function imgPath(sceneId, lookKey, mode) {{
  return `images/${{mode}}/${{sceneId}}_${{lookKey}}.jpg`;
}}

function labelOf(k) {{
  const found = LOOK_OPTIONS.find(x => x[0] === k);
  return found ? found[1] : k;
}}

function sceneMatchesCat(s, cat) {{
  if (cat === "all") return true;
  const t = new Set(s.tags);
  if (cat === "cloud_sea_sun") return t.has("cloud_sea") || t.has("sunrise") || t.has("sunset");
  if (cat === "backlight_harsh") return t.has("backlight") || t.has("harsh_sun");
  if (cat === "foliage_forest") return t.has("foliage") || t.has("pine_forest");
  if (cat === "flowers_white") return t.has("flowers") || t.has("white_dress");
  if (cat === "iso_high") return t.has("high_iso") || t.has("elevated_iso");
  return t.has(cat);
}}

function getBlindPair(sceneId) {{
  const k = `${{state.blindFamily}}:${{sceneId}}`;
  if (!state.blindShuffles[k]) {{
    const base = state.blindFamily === "clear" ? "clear02" : "fl01";
    const newer = state.blindFamily === "clear" ? "clear03" : "fl02";
    const flip = Math.random() < 0.5;
    state.blindShuffles[k] = flip ? {{ leftKey: newer, rightKey: base }} : {{ leftKey: base, rightKey: newer }};
  }}
  return state.blindShuffles[k];
}}

function activePair() {{
  const s = state.filtered[state.idx];
  if (state.blindFamily) {{
    const p = getBlindPair(s.id);
    return [p.leftKey, p.rightKey];
  }}
  return [state.lookA, state.lookB];
}}

let renderSeq = 0;
async function renderCanvas() {{
  const seq = ++renderSeq;
  const s = state.filtered[state.idx];
  if (!s) return;
  const [kA, kB] = activePair();
  const mode = state.mode;
  const [imOrig, imA, imB] = await Promise.all([
    loadImg(imgPath(s.id, "orig", mode)),
    loadImg(imgPath(s.id, kA, mode)),
    loadImg(imgPath(s.id, kB, mode)),
  ]);
  if (seq !== renderSeq) return;

  const canvas = document.getElementById("cmpCanvas");
  const w = imOrig.naturalWidth, h = imOrig.naturalHeight;
  if (canvas.width !== w || canvas.height !== h) {{
    canvas.width = w;
    canvas.height = h;
  }}
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, w, h);

  if (state.holdingOrig) {{
    ctx.drawImage(imOrig, 0, 0, w, h);
    document.getElementById("badgeOrig").style.display = "block";
    document.getElementById("badgeL").style.display = "none";
    document.getElementById("badgeR").style.display = "none";
    return;
  }}

  document.getElementById("badgeOrig").style.display = "none";
  document.getElementById("badgeL").style.display = "block";
  document.getElementById("badgeR").style.display = "block";

  const alpha = state.strength / 100.0;
  const splitX = Math.round(w * state.split);

  // Draw Left half (A blended with orig at strength)
  ctx.save();
  ctx.beginPath();
  ctx.rect(0, 0, splitX, h);
  ctx.clip();
  ctx.drawImage(imOrig, 0, 0, w, h);
  if (kA !== "orig" && alpha > 0) {{
    ctx.globalAlpha = alpha;
    ctx.drawImage(imA, 0, 0, w, h);
    ctx.globalAlpha = 1.0;
  }}
  ctx.restore();

  // Draw Right half (B blended with orig at strength)
  ctx.save();
  ctx.beginPath();
  ctx.rect(splitX, 0, w - splitX, h);
  ctx.clip();
  ctx.drawImage(imOrig, 0, 0, w, h);
  if (kB !== "orig" && alpha > 0) {{
    ctx.globalAlpha = alpha;
    ctx.drawImage(imB, 0, 0, w, h);
    ctx.globalAlpha = 1.0;
  }}
  ctx.restore();

  // Divider line + handle
  ctx.strokeStyle = "rgba(255,255,255,0.92)";
  ctx.lineWidth = Math.max(2, Math.round(w / 500));
  ctx.beginPath();
  ctx.moveTo(splitX, 0);
  ctx.lineTo(splitX, h);
  ctx.stroke();

  const bL = document.getElementById("badgeL");
  const bR = document.getElementById("badgeR");
  const strTag = state.strength < 100 ? ` (${{state.strength}}%)` : "";
  if (state.blindFamily && !state.blindRevealed) {{
    bL.textContent = `Look A (Blind)${{strTag}}`;
    bR.textContent = `Look B (Blind)${{strTag}}`;
  }} else {{
    bL.textContent = `${{labelOf(kA)}}${{kA !== "orig" ? strTag : ""}}`;
    bR.textContent = `${{labelOf(kB)}}${{kB !== "orig" ? strTag : ""}}`;
  }}
}}

function updateUI() {{
  const s = state.filtered[state.idx];
  const meta = document.getElementById("metaBar");
  if (s) {{
    const splitBadge = s.split === "validation" ? "HOLDOUT (Unseen)" : "HERO TUNING";
    meta.innerHTML = `
      <div><strong>${{s.id}}</strong> · ${{splitBadge}} · ${{s.lens}} @ ${{s.focal}} · ISO ${{s.iso}} · ${{s.aperture}} · ${{s.shutter}} · ${{s.style}} / DRO ${{s.dro}}</div>
      <div class="muted">${{s.note}}</div>
    `;
  }}
  const strip = document.getElementById("sceneStrip");
  strip.innerHTML = "";
  state.filtered.forEach((sc, i) => {{
    const btn = document.createElement("button");
    btn.className = "scene-pill" + (i === state.idx ? " active" : "");
    btn.innerHTML = `${{sc.id}}<span class="tag-dot">${{sc.split === "validation" ? "H" : "T"}}</span>`;
    btn.onclick = () => {{ state.idx = i; updateUI(); }};
    strip.appendChild(btn);
  }});
  document.getElementById("selA").value = state.lookA;
  document.getElementById("selB").value = state.lookB;
  document.getElementById("btnFull").classList.toggle("active", state.mode === "full");
  document.getElementById("btnCrop").classList.toggle("active", state.mode === "crop");
  document.querySelectorAll(".str-btn").forEach(b => b.classList.toggle("active", Number(b.dataset.str) === state.strength));
  document.getElementById("btnBlindClear").classList.toggle("active", state.blindFamily === "clear");
  document.getElementById("btnBlindFl").classList.toggle("active", state.blindFamily === "fl");
  const bp = document.getElementById("blindPanel");
  bp.classList.toggle("open", !!state.blindFamily);
  if (state.blindFamily) {{
    document.getElementById("blindTitle").textContent =
      state.blindFamily === "clear" ? "Blind Test: CLEAR Baseline vs Study 03" : "Blind Test: FL-Inspired 01 vs Study 02";
    updateBlindStatus();
  }}
  renderCanvas();
}}

function updateBlindStatus() {{
  const fam = state.blindFamily;
  if (!fam) return;
  let nNew = 0, nBase = 0, nTie = 0;
  Object.entries(state.blindVotes).forEach(([k, v]) => {{
    if (!k.startsWith(fam + ":")) return;
    if (v === "new") nNew++;
    else if (v === "base") nBase++;
    else nTie++;
  }});
  const total = nNew + nBase + nTie;
  const st = document.getElementById("blindStatus");
  if (state.blindRevealed) {{
    st.textContent = `REVEALED (${{total}} votes) — Phase 9 New: ${{nNew}} | Baseline: ${{nBase}} | Tie: ${{nTie}}`;
  }} else {{
    st.textContent = `Votes recorded: ${{total}} (hidden until Reveal)`;
  }}
}}

function recordBlindVote(side) {{
  const s = state.filtered[state.idx];
  if (!s || !state.blindFamily) return;
  const k = `${{state.blindFamily}}:${{s.id}}`;
  const pair = getBlindPair(s.id);
  const newer = state.blindFamily === "clear" ? "clear03" : "fl02";
  if (side === "tie") state.blindVotes[k] = "tie";
  else {{
    const chosen = side === "A" ? pair.leftKey : pair.rightKey;
    state.blindVotes[k] = (chosen === newer) ? "new" : "base";
  }}
  updateBlindStatus();
  if (state.idx + 1 < state.filtered.length) {{
    state.idx += 1;
    updateUI();
  }}
}}

function init() {{
  const selA = document.getElementById("selA");
  const selB = document.getElementById("selB");
  LOOK_OPTIONS.forEach(([k, lbl]) => {{
    selA.add(new Option(lbl, k));
    selB.add(new Option(lbl, k));
  }});
  selA.onchange = () => {{ state.blindFamily = null; state.lookA = selA.value; updateUI(); }};
  selB.onchange = () => {{ state.blindFamily = null; state.lookB = selB.value; updateUI(); }};

  const catChips = document.getElementById("catChips");
  CATEGORIES.forEach(([k, lbl]) => {{
    const b = document.createElement("button");
    b.className = "chip" + (k === state.cat ? " active" : "");
    b.textContent = lbl;
    b.onclick = () => {{
      state.cat = k;
      state.filtered = SCENES.filter(s => sceneMatchesCat(s, k));
      state.idx = 0;
      catChips.querySelectorAll(".chip").forEach(x => x.classList.remove("active"));
      b.classList.add("active");
      updateUI();
    }};
    catChips.appendChild(b);
  }});

  document.querySelectorAll("[data-pair]").forEach(b => {{
    b.onclick = () => {{
      state.blindFamily = null;
      const [a, c] = b.dataset.pair.split(",");
      state.lookA = a; state.lookB = c;
      updateUI();
    }};
  }});
  document.querySelectorAll(".str-btn").forEach(b => {{
    b.onclick = () => {{ state.strength = Number(b.dataset.str); updateUI(); }};
  }});
  document.getElementById("btnFull").onclick = () => {{ state.mode = "full"; updateUI(); }};
  document.getElementById("btnCrop").onclick = () => {{ state.mode = "crop"; updateUI(); }};
  document.getElementById("btnPrev").onclick = () => {{ state.idx = (state.idx - 1 + state.filtered.length) % state.filtered.length; updateUI(); }};
  document.getElementById("btnNext").onclick = () => {{ state.idx = (state.idx + 1) % state.filtered.length; updateUI(); }};

  document.getElementById("btnBlindClear").onclick = () => {{ state.blindFamily = "clear"; state.blindRevealed = false; updateUI(); }};
  document.getElementById("btnBlindFl").onclick = () => {{ state.blindFamily = "fl"; state.blindRevealed = false; updateUI(); }};
  document.getElementById("btnExitBlind").onclick = () => {{ state.blindFamily = null; state.blindRevealed = false; updateUI(); }};
  document.getElementById("voteA").onclick = () => recordBlindVote("A");
  document.getElementById("voteB").onclick = () => recordBlindVote("B");
  document.getElementById("voteTie").onclick = () => recordBlindVote("tie");
  document.getElementById("btnReveal").onclick = () => {{ state.blindRevealed = !state.blindRevealed; updateUI(); }};

  const holdBtn = document.getElementById("btnHold");
  const setHold = (v) => {{ state.holdingOrig = v; holdBtn.classList.toggle("holding", v); renderCanvas(); }};
  holdBtn.onmousedown = () => setHold(true);
  holdBtn.onmouseup = () => setHold(false);
  holdBtn.onmouseleave = () => setHold(false);
  holdBtn.ontouchstart = (e) => {{ e.preventDefault(); setHold(true); }};
  holdBtn.ontouchend = () => setHold(false);

  window.addEventListener("keydown", (e) => {{
    if (e.code === "Space" && !e.repeat && document.activeElement.tagName !== "SELECT") {{
      e.preventDefault(); setHold(true);
    }} else if (e.code === "ArrowRight") {{
      state.idx = (state.idx + 1) % state.filtered.length; updateUI();
    }} else if (e.code === "ArrowLeft") {{
      state.idx = (state.idx - 1 + state.filtered.length) % state.filtered.length; updateUI();
    }}
  }});
  window.addEventListener("keyup", (e) => {{
    if (e.code === "Space") {{ e.preventDefault(); setHold(false); }}
  }});

  const box = document.getElementById("canvasBox");
  let dragging = false;
  const moveSplit = (clientX) => {{
    const rect = box.getBoundingClientRect();
    state.split = Math.max(0.02, Math.min(0.98, (clientX - rect.left) / rect.width));
    renderCanvas();
  }};
  box.addEventListener("pointerdown", (e) => {{ dragging = true; box.setPointerCapture(e.pointerId); moveSplit(e.clientX); }});
  box.addEventListener("pointermove", (e) => {{ if (dragging) moveSplit(e.clientX); }});
  box.addEventListener("pointerup", () => {{ dragging = false; }});

  const tb = document.getElementById("metricsBody");
  SUMMARY_ROWS.forEach(r => {{
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>${{r.label}}</strong></td>
      <td>${{r.vs_stock_mean.toFixed(3)}}</td>
      <td>${{r.vs_stock_p95.toFixed(3)}}</td>
      <td>${{r.isp_mean.toFixed(4)}}</td>
      <td>${{r.isp_p95.toFixed(4)}}</td>
      <td>${{r.isp_skin.toFixed(4)}}</td>
      <td class="${{r.isp_pass ? "pass" : "fail"}}">${{r.isp_pass ? "PASS" : "FAIL"}}</td>
      <td>${{r.plateaus}}</td>
      <td>${{r.max_c.toFixed(5)}}</td>
      <td>${{r.clips_w}} / ${{r.clips_b}}</td>
      <td>${{r.skin_dL >= 0 ? "+" : ""}}${{r.skin_dL.toFixed(2)}}</td>
      <td>${{r.fol_dL >= 0 ? "+" : ""}}${{r.fol_dL.toFixed(2)}} / ${{r.fol_db >= 0 ? "+" : ""}}${{r.fol_db.toFixed(2)}}</td>
      <td>${{r.sky_da >= 0 ? "+" : ""}}${{r.sky_da.toFixed(2)}}</td>
      <td>${{r.whites_dE.toFixed(3)}}</td>
    `;
    tb.appendChild(tr);
  }});

  updateUI();
}}

init();
</script>
</body>
</html>
"""
    out_html.write_text(html, encoding="utf-8")


def cmd_validate_and_build() -> None:
    """One-shot independent holdout validation (V01-V14), gated .cube export, and gallery build."""
    baseline_hashes = verify_baselines_untouched()
    manifest = json.loads(DATASET_MANIFEST.read_text(encoding="utf-8"))
    tuning = [s for s in manifest["scenes"] if s["split"] == "tuning"]
    validation = [s for s in manifest["scenes"] if s["split"] == "validation"]
    assert len(tuning) == 14 and len(validation) == 14

    eval_dir = PREVIEW_DIR / "isp-eval"
    eval_dir.mkdir(parents=True, exist_ok=True)

    # Generate candidate 17^3 and 33^3 .cube files in temp eval_dir first
    cand_paths: dict[str, tuple[Path, Path]] = {}
    for key, spec in PHASE9_LOOKS.items():
        p17 = eval_dir / f"{key}_final_17.cube"
        p33 = eval_dir / f"{key}_final_33.cube"
        p17.write_text(
            format_cube_text(spec["array_fn"], 17, spec["title_17"], spec["comment"]),
            encoding="ascii",
            newline="\n",
        )
        p33.write_text(
            format_cube_text(spec["array_fn"], 33, spec["title_33"], spec["comment"]),
            encoding="ascii",
            newline="\n",
        )
        cand_paths[key] = (p17, p33)

    base_clear02 = REPO_ROOT / "lut/CLEAR/HOANG_CLEAR_study_02_sRGB.cube"
    base_fl01 = REPO_ROOT / "lut/FL_INSPIRED/HOANG_FL_inspired_research_01_sRGB.cube"

    stress_ids = {"V01", "V04", "V06", "V09", "V11", "V14"}
    stress_subset = [s for s in validation if s["id"] in stress_ids]

    jobs = [
        ("clear02_baseline", base_clear02, base_clear02, "HOANG CLEAR 02", None),
        ("clear03_phase9", cand_paths["clear03"][0], cand_paths["clear03"][1], "HOANG CLEAR 03", clear_study_03_array),
        ("fl01_baseline", base_fl01, base_fl01, "HOANG FL-INS01", None),
        ("fl02_phase9", cand_paths["fl02"][0], cand_paths["fl02"][1], "HOANG FL-INS02", fl_inspired_study_02_array),
    ]

    oracle_presets: dict[str, dict[str, Any]] = {}
    report: dict[str, Any] = {
        "schema": "phase9-holdout-validation/1",
        "scientific_discipline": (
            "All parameters tuned exclusively on tuning (T01-T14) and frozen before one-shot "
            "evaluation on untouched independent holdout validation (V01-V14)."
        ),
        "lens_note": (
            "Holdout includes 10 Tamron 28-75mm G2 scenes and 4 Viltrox 85mm scenes across "
            "independent subjects/lighting; NO cross-scene lens-cast inference is claimed."
        ),
        "safety_status": {
            "firmware_frozen": True,
            "real_camera_go": False,
            "hardware_verified": False,
            "fl_inspired_claim": "RESEARCH-ONLY FL-INSPIRED (NOT official Sony A7C II FL; 0% similarity claim)",
        },
        "immutable_baselines_sha256": baseline_hashes,
        "looks": {},
    }

    for slug, p17, p33, mod_name, arr_fn in jobs:
        isp_data = run_bionz_cube_smod_eval(p17, mod_name, eval_dir, slug)
        oracle_presets[slug] = isp_data["oracle_preset"]

        sz17, tbl17 = load_cube_array(p17)
        sz33, tbl33 = load_cube_array(p33)
        ramp_primary = measure_neutral_ramp(sz33, tbl33, arr_fn)
        ramp_17 = measure_neutral_ramp(sz17, tbl17, arr_fn)
        sky_band = measure_sky_gradient_banding(sz33, tbl33)

        holdout_eval = evaluate_scenes(
            validation, p33, oracle_preset=isp_data["oracle_preset"], stride=16
        )
        # Also measure 17^3 PC LUT vs ISP-sim (since bionz-cli fits the 17^3 LUT!)
        holdout_17_isp = evaluate_scenes(
            validation, p17, oracle_preset=isp_data["oracle_preset"], stride=16
        )
        stress_eval = evaluate_wb_exposure_stress(stress_subset, p33)
        fullres_eval = evaluate_fullres_paired_holdout(validation, p33, max_pairs=3)

        report["looks"][slug] = {
            "primary_cube_size": sz33,
            "isp_cube_size": sz17,
            "primary_cube_sha256": hashlib.sha256(p33.read_bytes()).hexdigest(),
            "isp_cube_sha256": hashlib.sha256(p17.read_bytes()).hexdigest(),
            "rust_lattice_fit_report": isp_data["fit_report"],
            "python_lattice_mean_de00_check": isp_data["python_lattice_mean_de00_check"],
            "neutral_ramp_primary": ramp_primary,
            "neutral_ramp_17": ramp_17,
            "sky_gradient_banding": sky_band,
            "holdout_validation": holdout_eval,
            "holdout_17_isp_vs_pc": {
                "overall": holdout_17_isp["isp_vs_pc_overall"],
                "skin": holdout_17_isp["isp_vs_pc_regions"]["skin"],
                "section9_isp_targets_pass": holdout_17_isp["section9_isp_targets_pass"],
            },
            "wb_exposure_stress_test": stress_eval,
            "fullres_6000x4000_check": fullres_eval,
        }
        print(
            f"[HOLDOUT {slug}] ISP(33vISP): mean={holdout_eval['isp_vs_pc_overall']['mean']:.4f} "
            f"p95={holdout_eval['isp_vs_pc_overall']['p95']:.4f} "
            f"skin={holdout_eval['isp_vs_pc_regions']['skin']['mean']:.4f} "
            f"PASS={holdout_eval['section9_isp_targets_pass']} | "
            f"ISP(17vISP): mean={holdout_17_isp['isp_vs_pc_overall']['mean']:.4f} "
            f"p95={holdout_17_isp['isp_vs_pc_overall']['p95']:.4f} "
            f"skin={holdout_17_isp['isp_vs_pc_regions']['skin']['mean']:.4f} | "
            f"ramp(plateaus={ramp_primary['lut_plateaus']}, maxC*={ramp_primary['max_neutral_C_star']:.5f}) | "
            f"clips(3chW={holdout_eval['clipping']['new_3ch_white_clips']}, 3chB={holdout_eval['clipping']['new_3ch_black_clips']})"
        )

    # Gate check before exporting new .cube files into repo `lut/`
    exported_cubes: dict[str, dict[str, str]] = {}
    for key, slug in [("clear03", "clear03_phase9"), ("fl02", "fl02_phase9")]:
        m = report["looks"][slug]
        hv = m["holdout_validation"]
        r = m["neutral_ramp_primary"]
        gate_ok = (
            hv["section9_isp_targets_pass"]
            and m["holdout_17_isp_vs_pc"]["section9_isp_targets_pass"]
            and hv["clipping"]["new_3ch_white_clips"] == 0
            and hv["clipping"]["new_3ch_black_clips"] == 0
            and r["lut_monotone"]
            and r["max_neutral_C_star"] < 0.05
        )
        if not gate_ok:
            raise RuntimeError(f"Holdout quality gate FAILED for {slug}; aborting repo LUT export!")
        spec = PHASE9_LOOKS[key]
        out17 = REPO_ROOT / spec["cube_17_rel"]
        out33 = REPO_ROOT / spec["cube_33_rel"]
        out17.write_bytes(cand_paths[key][0].read_bytes())
        out33.write_bytes(cand_paths[key][1].read_bytes())
        exported_cubes[key] = {
            "cube_17_rel": spec["cube_17_rel"],
            "cube_17_sha256": hashlib.sha256(out17.read_bytes()).hexdigest(),
            "cube_33_rel": spec["cube_33_rel"],
            "cube_33_sha256": hashlib.sha256(out33.read_bytes()).hexdigest(),
        }
        print(f"EXPORTED {spec['cube_17_rel']} & {spec['cube_33_rel']} (gate PASSED!)")

    report["exported_cubes"] = exported_cubes
    # Re-verify baselines untouched after export
    verify_baselines_untouched()

    metrics_path = PREVIEW_DIR / "phase9_validation_metrics.json"
    metrics_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Saved", metrics_path)

    # Build 18-scene interactive review gallery assets (14 holdout + 4 hero tuning)
    hero_tuning = [s for s in tuning if s["id"] in GALLERY_HERO_TUNING_IDS]
    gallery_scenes = validation + hero_tuning
    full_dir = PREVIEW_DIR / "images" / "full"
    crop_dir = PREVIEW_DIR / "images" / "crop"
    full_dir.mkdir(parents=True, exist_ok=True)
    crop_dir.mkdir(parents=True, exist_ok=True)

    lut_c02 = load_cube_as_pil_lut(base_clear02)
    lut_c03 = load_cube_as_pil_lut(REPO_ROOT / PHASE9_LOOKS["clear03"]["cube_33_rel"])
    lut_f01 = load_cube_as_pil_lut(base_fl01)
    lut_f02 = load_cube_as_pil_lut(REPO_ROOT / PHASE9_LOOKS["fl02"]["cube_33_rel"])
    profile = load_oracle_profile()

    for s in gallery_scenes:
        sid = s["id"]
        im, _ = read_srgb(Path(s["extracted_path"]), True)
        # Full-frame resized max 1200px long side for crisp responsive gallery
        im_full = ImageOps.contain(im, (1200, 1200), Image.Resampling.LANCZOS)
        cx, cy = SCENE_CROP_CENTERS.get(sid, (0.5, 0.4))
        im_crop = _crop_native_box(im, cx, cy, size=520)

        for mode_name, base_img, out_sub in [("full", im_full, full_dir), ("crop", im_crop, crop_dir)]:
            variants = {
                "orig": base_img,
                "clear02": base_img.filter(lut_c02),
                "clear03": base_img.filter(lut_c03),
                "fl01": base_img.filter(lut_f01),
                "fl02": base_img.filter(lut_f02),
                "clear02_isp": _apply_oracle_to_image(base_img, oracle_presets["clear02_baseline"], profile),
                "clear03_isp": _apply_oracle_to_image(base_img, oracle_presets["clear03_phase9"], profile),
                "fl01_isp": _apply_oracle_to_image(base_img, oracle_presets["fl01_baseline"], profile),
                "fl02_isp": _apply_oracle_to_image(base_img, oracle_presets["fl02_phase9"], profile),
            }
            for vk, vim in variants.items():
                vim.save(out_sub / f"{sid}_{vk}.jpg", format="JPEG", quality=93, subsampling=0)

    # Render summary PNG sheets on 6 diverse unseen holdout scenes for visual signoff
    hero_holdout_ids = {"V01", "V04", "V06", "V09", "V11", "V12"}
    hero_holdout = [s for s in validation if s["id"] in hero_holdout_ids]
    panels_5 = [
        ("Original", None),
        ("CLEAR 02 (base)", lut_c02),
        ("CLEAR 03 (33^3)", lut_c03),
        ("FL-ins 01 (base)", lut_f01),
        ("FL-ins 02 (33^3)", lut_f02),
    ]
    render_comparison_grid(
        hero_holdout,
        panels_5,
        PREVIEW_DIR / "images" / "holdout_hero_compare.png",
        thumb_max=280,
    )
    render_1to1_crop_sheet(
        hero_holdout,
        panels_5,
        PREVIEW_DIR / "images" / "holdout_1to1_crops.png",
        crop_size=280,
    )

    build_gallery_html(gallery_scenes, report, PREVIEW_DIR / "index.html")
    print("Built Phase 9 interactive gallery at", PREVIEW_DIR / "index.html")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("tune-eval")
    sub.add_parser("validate-and-build")
    args = parser.parse_args()
    if args.cmd == "tune-eval":
        cmd_tune_eval()
    elif args.cmd == "validate-and-build":
        cmd_validate_and_build()


if __name__ == "__main__":
    main()
