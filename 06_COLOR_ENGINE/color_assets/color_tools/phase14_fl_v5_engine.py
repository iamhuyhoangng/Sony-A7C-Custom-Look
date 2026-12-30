"""Phase 14 — Selective Color Reopen (HOANG FL-inspired v5 ONLY).

CLEAR DESIGN FREEZE: ACTIVE — NEVER modifies any CLEAR v5 LUT, XMP, frozen/ file, or BIONZ X table.
FL DESIGN: SELECTIVELY REOPENED (3 Japanese-film candidates) | FIRMWARE ENGINEERING: FROZEN.
REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0 (LOCKED).
RESEARCH FL-INSPIRED v5 -- NOT official Sony A7C II FL (0% similarity claim).

Generates 3 new 33^3 .cube LUTs in `lut/FL_INSPIRED/v5_candidates/`:
  1. HOANG_FL_v5_SonyFLRef_JPEG_33.cube     (Sony FL Reference)
  2. HOANG_FL_v5_SoftFilm_JPEG_33.cube      (Soft Film)
  3. HOANG_FL_v5_NostalgicFilm_JPEG_33.cube (Nostalgic Film)

Evaluates all 3 candidates directly through:
  - Strict 33^3 smoothness gate (min_diag_deriv >= 0.0, max_step <= 2.30x)
  - Exact Phase 13 BIONZ X `a7c_203` pipeline (`bionz-cli.exe cube-smod --target a7c_203`,
    temp `.mod` immediately unlinked -> 0 `.mod` files kept, bit-accurate oracle parity check)
  - Full 10-scene Sony A7C OOC JPEG perceptual metrics (Ideal & BIONZ X Sim) compared against
    frozen `HOANG CLEAR v5 Commercial` and rejected `HOANG FL-inspired v4 Balanced`
  - 6-panel comparison PNG strips & 1:1 skin/detail crops in BOTH Ideal & BIONZ X Sim
    for all 8 priority scenes in `work/REVIEW_PHASE14_FL_V5/inspection/`.

Strictly offline/desktop: NEVER generates `.xmp`, NEVER retains `.mod`, NEVER touches frozen files.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
WORK_ROOT = REPO_ROOT.parents[1] / "work"
DATASET_DIR = WORK_ROOT / "phase11-dataset" / "ooc_jpeg"
REVIEW_DIR = WORK_ROOT / "REVIEW_PHASE14_FL_V5"
INSPECTION_DIR = REVIEW_DIR / "inspection"
TABLES_DIR = REVIEW_DIR / "isp_tables"

SIMULATION_BANNER = (
    "EXPERIMENTAL — A7C FW 2.03 HARDWARE-LIMIT SIMULATION ONLY — NOT COMPATIBLE WITH FW 2.00"
)
DEPLOYMENT_GUARD = "REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0"
FREEZE_GUARD = "CLEAR DESIGN FREEZE: ACTIVE | FL DESIGN: SELECTIVELY REOPENED (v5 CANDIDATES)"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.phase9_color_science import (  # noqa: E402
    A6400_PROFILE_JSON,
    apply_bionz_oracle_np,
    format_cube_text,
    generate_cube_table,
    load_cube_array,
    load_oracle_profile,
    raised_cos_hue_window,
    smootherstep,
)
from tools.phase11_color_engine import (  # noqa: E402
    _apply_lut_fast_f32,
    _apply_smooth_tone_curve_srgb,
    _find_smart_crop_box,
    _gamut_corner_taper,
    _hyperbolic_barrier_apply,
    _load_png_float,
    _poklab_to_srgb,
    _rational_chroma_gate,
    _srgb_to_poklab,
    audit_lut_smoothness,
)
from tools.phase11_raw_pipeline import PHASE11_SCENES  # noqa: E402
from tools.phase13_bionz_x_feasibility import (  # noqa: E402
    KEY_VISUAL_SCENE_IDS,
    _aggregate_10_scenes,
    analyze_lattice_and_hardware,
    measure_scene_3col,
    run_bionz_fit_simulation_no_mod,
)


# ---------------------------------------------------------------------------
# Phase 14 FL-inspired v5 Color Science Architecture (Clean-Room Redesign)
# ---------------------------------------------------------------------------
# Key design principles grounded in official Sony ST vs FL visual evidence & BIONZ X physics:
#   1. Open luminous midtones + grounded clean shadows + silky highlight roll-off in 1D curve
#      -> skin stays naturally bright in BOTH Ideal & BIONZ X Sim (no local-bump collapse!).
#   2. Distinct Sony FL cyan-aqua sky shift (dH -10..-16 deg, balanced/lifted L*, 0 clip).
#   3. Calm muted olive-emerald / sage foliage (modest dH +5..+14 deg, dC% -12..-22%, gentle dL).
#   4. Preserved warm golden sunlight, warm wood browns, tactile reds; clean/subtle-warm whites.
#   5. ZERO heavy slate-blue shadow cast, ZERO dark faces, ZERO milky fade, ZERO black crush.

FL_V5_CANDIDATE_PARAMS: dict[str, dict[str, float]] = {
    "SonyFLRef": {
        # Stage A: Moderate crisp Japanese-film tone curve (P5 L* -1.2..-2.2, dContrast +1.0..+1.8)
        "s_contrast": 0.020,
        "mid_lift": 0.021,
        "global_density": 0.002,
        "hi_roll": 0.027,
        "luma_blend": 0.42,
        # Stage B1: Skin — clean, natural, luminous (dL* +0.5..+2.0 Ideal, >= 0.0 Sim, calmer red flush)
        "skin_dL": 0.015,
        "skin_a": -0.0072,
        "skin_b": 0.0002,
        "skin_dH": 2.2,
        "skin_c_shift": -0.05,
        # Stage B2: Sky/Blues — #1 Sony FL hallmark cyan-aqua (dH -13..-16 deg, balanced dL, +6..+12% C)
        "sky_dL": -0.048,
        "sky_dH": -45.5,
        "sky_c_boost": 0.51,
        # Stage B3: Foliage — calm Japanese-film olive-emerald (dL -1.5..-2.8, dC% -12..-18%, dH +6..+11)
        "fol_dL": -0.040,
        "fol_dH": 18.0,
        "fol_c_shift": -0.32,
        "lime_dL": -0.012,
        "lime_dH": 9.0,
        "lime_c_shift": -0.15,
        # Stage B4: Warm sunlight, ochres & tactile reds
        "gold_dL": 0.005,
        "gold_dH": -2.8,
        "gold_c_boost": 0.19,
        "red_dL": -0.010,
        "red_dH": 3.4,
        "red_c_boost": 0.25,
        "pink_c_shift": -0.03,
        # Stage B5: Subtle global film discipline & ultra-clean whites (< 1.3 dC)
        "base_desat": 0.020,
        "hi_desat": 0.04,
        "mid_warm_a": 0.0000,
        "mid_warm_b": 0.0014,
        "sh_split_a": -0.0006,
        "sh_split_b": -0.0018,
        "hi_split_a": 0.0002,
        "hi_split_b": 0.0020,
    },
    "SoftFilm": {
        # Stage A: Airy, breathable poetic film (P5 L* -0.2..-1.0, dContrast +0.5..+1.2)
        "s_contrast": 0.012,
        "mid_lift": 0.031,
        "global_density": 0.002,
        "hi_roll": 0.029,
        "luma_blend": 0.45,
        # Stage B1: Skin — bright, glowing, delicate soft peach-rose (dL* +2.0..+3.5 Ideal, >= +1.2 Sim)
        "skin_dL": 0.014,
        "skin_a": 0.0024,
        "skin_b": -0.0040,
        "skin_dH": -2.4,
        "skin_c_shift": -0.04,
        # Stage B2: Sky/Blues — airy pastel aqua-cyan (dH -12..-15 deg, lifted dL +1.0..+2.5, +3..+8% C)
        "sky_dL": -0.026,
        "sky_dH": -42.5,
        "sky_c_boost": 0.51,
        # Stage B3: Foliage — light airy soft sage/olive-emerald (dL -0.5..+1.0, dC% -14..-20%, dH +5..+9)
        "fol_dL": -0.018,
        "fol_dH": 13.0,
        "fol_c_shift": -0.34,
        "lime_dL": -0.005,
        "lime_dH": 6.8,
        "lime_c_shift": -0.16,
        # Stage B4: Soft sunlit warmth & delicate flowers
        "gold_dL": 0.006,
        "gold_dH": -1.5,
        "gold_c_boost": 0.13,
        "red_dL": 0.002,
        "red_dH": 1.8,
        "red_c_boost": 0.15,
        "pink_c_shift": 0.04,
        # Stage B5: Delicate pastel discipline & sparkling clean-creamy whites (< 1.2 dC)
        "base_desat": 0.024,
        "hi_desat": 0.05,
        "mid_warm_a": 0.0000,
        "mid_warm_b": 0.0010,
        "sh_split_a": 0.0000,
        "sh_split_b": -0.0008,
        "hi_split_a": 0.0003,
        "hi_split_b": 0.0018,
    },
    "NostalgicFilm": {
        # Stage A: Expressive non-heavy storytelling film (P5 L* -2.0..-3.0, dContrast +1.6..+2.4)
        "s_contrast": 0.026,
        "mid_lift": 0.024,
        "global_density": 0.004,
        "hi_roll": 0.035,
        "luma_blend": 0.40,
        # Stage B1: Skin — natural warm-sunlit healthy skin (dL* +0.4..+1.5 Ideal, >= -0.4 Sim)
        "skin_dL": 0.015,
        "skin_a": 0.0040,
        "skin_b": 0.0062,
        "skin_dH": 1.0,
        "skin_c_shift": 0.06,
        # Stage B2: Sky/Blues — atmospheric poetic aqua-cobalt (dH -10..-13 deg, dL -2.0..-3.2, +8..+13% C)
        "sky_dL": -0.068,
        "sky_dH": -39.5,
        "sky_c_boost": 0.49,
        # Stage B3: Foliage — calm deeper nostalgic moss-emerald (dL -2.8..-4.2, dC% -16..-22%, dH +9..+14)
        "fol_dL": -0.040,
        "fol_dH": 23.0,
        "fol_c_shift": -0.32,
        "lime_dL": -0.010,
        "lime_dH": 9.5,
        "lime_c_shift": -0.08,
        # Stage B4: Enriched warm golden sunlight, warm wood browns, tactile terracotta/crimson
        "gold_dL": 0.004,
        "gold_dH": -3.5,
        "gold_c_boost": 0.14,
        "red_dL": -0.014,
        "red_dH": 5.2,
        "red_c_boost": 0.28,
        "pink_c_shift": -0.02,
        # Stage B5: Strictly warm creamy-ivory whites (1.3-2.0 dC, ZERO cold blue-gray cast!)
        "base_desat": 0.016,
        "hi_desat": 0.04,
        "mid_warm_a": 0.0014,
        "mid_warm_b": 0.0064,
        "sh_split_a": -0.0005,
        "sh_split_b": -0.0016,
        "hi_split_a": 0.0011,
        "hi_split_b": 0.0048,
    },
}


def fl_inspired_v5_array(rgb: np.ndarray, candidate: str = "SonyFLRef") -> np.ndarray:
    """HOANG FL-inspired v5 (RESEARCH FL-INSPIRED -- NOT official Sony A7C II FL; 0% similarity claim)."""
    if candidate not in FL_V5_CANDIDATE_PARAMS:
        raise ValueError(f"Unknown FL-inspired v5 candidate: {candidate!r}")

    p = FL_V5_CANDIDATE_PARAMS[candidate]
    arr = np.clip(np.asarray(rgb, dtype=np.float64), 0.0, 1.0)

    # --- Stage A: Japanese-Film Sensitometric Tone Curve ---
    # Grounded shadow anchor + open luminous midtones (skin stays bright in Ideal & BIONZ X!)
    # + silky smooth highlight roll-off (0 black crush, 0 blue sky clip).
    def _fl_v5_curve(x: np.ndarray) -> np.ndarray:
        xc = np.clip(x, 0.0, 1.0)
        # Single low-slope filmic S-curve (clean grounded shadows + bright upper-mids)
        s_curve = (
            -p["s_contrast"]
            * np.sin(2.0 * np.pi * np.power(xc, 0.94))
            * smootherstep(0.015, 0.16, xc)
            * (1.0 - 0.55 * smootherstep(0.68, 0.98, xc))
        )
        # Broad ultra-smooth midtone lift peaking right on skin (x ~ 0.46..0.55)
        mid_lift = (
            p["mid_lift"]
            * np.sin(np.pi * np.power(xc, 0.92))
            * smootherstep(0.06, 0.30, xc)
            * (1.0 - 0.55 * smootherstep(0.60, 0.96, xc))
        )
        # Optional subtle global filmic density (used mildly on NostalgicFilm only)
        density = -p["global_density"] * np.sin(np.pi * xc) * smootherstep(0.04, 0.24, xc)
        # Silky Japanese-film highlight roll-off (protects white dresses & S07 blue sky)
        hi_roll = -p["hi_roll"] * np.sin(np.pi * smootherstep(0.64, 1.0, xc))
        return np.clip(xc + s_curve + mid_lift + density + hi_roll, 0.0, 1.0)

    srgb_a = _apply_smooth_tone_curve_srgb(arr, _fl_v5_curve, luma_blend=p["luma_blend"])

    # --- Stage B: Smooth Perceptual Opponent Japanese-Film Color Sculpting ---
    L, a, bk = _srgb_to_poklab(srgb_a)
    C = np.hypot(a, bk)
    H = np.degrees(np.arctan2(bk, a)) % 360.0
    Lc = np.clip(L, 0.0, 1.0)

    w_corner = _gamut_corner_taper(srgb_a)
    g_c_skin = _rational_chroma_gate(C, 0.050)
    g_c_sky = _rational_chroma_gate(C, 0.055)
    g_c_fol = _rational_chroma_gate(C, 0.058)
    g_c_warm = _rational_chroma_gate(C, 0.064)
    g_c_hi = _rational_chroma_gate(C, 0.074)

    w_not_blk = smootherstep(0.05, 0.24, Lc)
    w_not_wht = 1.0 - smootherstep(0.76, 0.99, Lc)

    # 1. Clean luminous flattering skin (H ~ 38 deg)
    w_skin = (
        raised_cos_hue_window(H, 38.0, 46.0, power=1.00)
        * g_c_skin
        * (1.0 - 0.50 * smootherstep(0.15, 0.30, C))
        * smootherstep(0.18, 0.40, Lc)
        * (1.0 - smootherstep(0.72, 0.98, Lc))
        * w_corner
    )
    # 2. Luminous Japanese-film cyan-aqua sky & blues (H ~ 266 deg, smooth high-C taper prevents corner cliffs!)
    w_sky = (
        raised_cos_hue_window(H, 266.0, 62.0, power=1.00)
        * g_c_sky
        * (1.0 - 0.82 * smootherstep(0.11, 0.25, C))
        * smootherstep(0.20, 0.50, Lc)
        * (1.0 - smootherstep(0.80, 0.995, Lc))
        * w_corner
    )
    # 3. Calm muted olive-emerald / sage foliage (H ~ 124 deg) & yellow-green cleanup (H ~ 104 deg)
    w_foliage = (
        raised_cos_hue_window(H, 126.0, 62.0, power=1.00)
        * g_c_fol
        * smootherstep(0.08, 0.24, Lc)
        * (1.0 - smootherstep(0.66, 0.94, Lc))
        * w_corner
    )
    w_lime = (
        raised_cos_hue_window(H, 106.0, 40.0, power=1.05)
        * g_c_fol
        * smootherstep(0.10, 0.26, Lc)
        * (1.0 - smootherstep(0.64, 0.92, Lc))
        * w_corner
    )
    # 4. Warm golden sunlight / warm wood ochre (H ~ 72 deg) & tactile reds (H ~ 6 deg) & pinks (H ~ 334 deg)
    w_gold = (
        raised_cos_hue_window(H, 70.0, 44.0, power=1.05)
        * g_c_warm
        * (1.0 - 0.55 * smootherstep(0.13, 0.26, C))
        * smootherstep(0.16, 0.38, Lc)
        * (1.0 - smootherstep(0.72, 0.96, Lc))
        * w_corner
    )
    w_red = (
        raised_cos_hue_window(H, 6.0, 36.0, power=1.05)
        * g_c_hi
        * (1.0 - 0.45 * smootherstep(0.16, 0.30, C))
        * w_not_blk
        * w_not_wht
        * w_corner
    )
    w_pink = (
        raised_cos_hue_window(H, 334.0, 42.0, power=1.00)
        * g_c_hi
        * w_not_blk
        * w_not_wht
        * w_corner
    )

    # Regional luminance sculpting (gentle & BIONZ X friendly!)
    dL = (
        +p["skin_dL"] * w_skin
        + p["sky_dL"] * w_sky * (1.0 - smootherstep(0.66, 0.98, Lc))
        + p["fol_dL"] * w_foliage
        + p["lime_dL"] * w_lime
        + p["gold_dL"] * w_gold
        + p["red_dL"] * w_red
    )

    # Regional hue sculpting
    dH_deg = (
        p["skin_dH"] * w_skin
        + p["sky_dH"] * w_sky
        + p["fol_dH"] * w_foliage
        + p["lime_dH"] * w_lime
        + p["gold_dH"] * w_gold
        + p["red_dH"] * w_red
    )

    # Regional chroma sculpting
    base_sat = (
        1.0
        - p["base_desat"] * w_corner
        - p["hi_desat"] * smootherstep(0.80, 0.98, Lc) * w_corner
    )
    c_scale = (
        base_sat
        + p["skin_c_shift"] * w_skin
        + p["sky_c_boost"] * w_sky * (1.0 - 0.25 * smootherstep(0.78, 0.96, Lc))
        + p["fol_c_shift"] * w_foliage
        + p["lime_c_shift"] * w_lime
        + p["gold_c_boost"] * w_gold
        + p["red_c_boost"] * w_red
        + p["pink_c_shift"] * w_pink
    )
    C_out = C * np.clip(c_scale, 0.68, 1.48)
    H_rad = np.radians(H + dH_deg)
    a_out = C_out * np.cos(H_rad)
    b_out = C_out * np.sin(H_rad)

    # Delicate skin tint calibration
    a_out = a_out + p["skin_a"] * w_skin
    b_out = b_out + p["skin_b"] * w_skin

    # Ultra-clean whisper-subtle film highlight/shadow balance (ZERO heavy slate cast!)
    w_sh_split = (
        smootherstep(0.03, 0.14, Lc)
        * (1.0 - smootherstep(0.18, 0.34, Lc))
        * (1.0 - 0.80 * w_skin)
        * w_corner
    )
    w_mid_warm = (
        smootherstep(0.24, 0.44, Lc)
        * (1.0 - smootherstep(0.64, 0.84, Lc))
        * (1.0 - raised_cos_hue_window(H, 258.0, 78.0, power=1.00) * _rational_chroma_gate(C, 0.038))
        * w_corner
    )
    w_hi_split = smootherstep(0.58, 0.80, Lc) * (1.0 - smootherstep(0.93, 1.0, Lc)) * w_corner
    a_out = (
        a_out
        + p["sh_split_a"] * w_sh_split
        + p["mid_warm_a"] * w_mid_warm
        + p["hi_split_a"] * w_hi_split
    )
    b_out = (
        b_out
        + p["sh_split_b"] * w_sh_split
        + p["mid_warm_b"] * w_mid_warm
        + p["hi_split_b"] * w_hi_split
    )

    # --- Stage C: C2-Continuous One-Sided Hyperbolic Gamut Barrier ---
    srgb_target = _poklab_to_srgb(Lc + dL, a_out, b_out)
    delta_srgb = srgb_target - srgb_a
    srgb_out = _hyperbolic_barrier_apply(srgb_a, delta_srgb, top_ceiling=0.994, top_knee=0.942)

    is_black = (arr[..., 0] == 0.0) & (arr[..., 1] == 0.0) & (arr[..., 2] == 0.0)
    is_white = (arr[..., 0] == 1.0) & (arr[..., 1] == 1.0) & (arr[..., 2] == 1.0)
    srgb_out = np.where(is_black[..., None], 0.0, srgb_out)
    srgb_out = np.where(is_white[..., None], 1.0, srgb_out)
    return np.clip(srgb_out, 0.0, 1.0)


# ---------------------------------------------------------------------------
# Candidate & Baseline Specifications
# ---------------------------------------------------------------------------

FL_V5_SPECS: tuple[dict[str, str], ...] = (
    {
        "slug": "FL_v5_SonyFLRef",
        "candidate": "SonyFLRef",
        "label": "FL v5 Sony FL Ref",
        "mod_name": "HOANG FL5 Ref",
        "cube_rel": "lut/FL_INSPIRED/v5_candidates/HOANG_FL_v5_SonyFLRef_JPEG_33.cube",
        "title": "HOANG FL-inspired v5 SonyFLRef JPEG - encoded sRGB (33x33x33)",
    },
    {
        "slug": "FL_v5_SoftFilm",
        "candidate": "SoftFilm",
        "label": "FL v5 Soft Film",
        "mod_name": "HOANG FL5 Soft",
        "cube_rel": "lut/FL_INSPIRED/v5_candidates/HOANG_FL_v5_SoftFilm_JPEG_33.cube",
        "title": "HOANG FL-inspired v5 SoftFilm JPEG - encoded sRGB (33x33x33)",
    },
    {
        "slug": "FL_v5_NostalgicFilm",
        "candidate": "NostalgicFilm",
        "label": "FL v5 Nostalgic Film",
        "mod_name": "HOANG FL5 Nost",
        "cube_rel": "lut/FL_INSPIRED/v5_candidates/HOANG_FL_v5_NostalgicFilm_JPEG_33.cube",
        "title": "HOANG FL-inspired v5 NostalgicFilm JPEG - encoded sRGB (33x33x33)",
    },
)

BASELINE_SPECS: tuple[dict[str, str], ...] = (
    {
        "slug": "CLEAR_v5_Commercial",
        "label": "CLEAR v5 Commercial (FROZEN)",
        "mod_name": "HOANG CLEAR v5 Comm",
        "cube_rel": "lut/CLEAR/jpeg_first_05/HOANG_CLEAR_v5_Commercial_JPEG_33.cube",
        "existing_tables_json": str(
            WORK_ROOT / "REVIEW_PHASE13_BIONZ_X" / "isp_tables" / "CLEAR_v5_Commercial_tables.json"
        ),
    },
    {
        "slug": "FL_v4_Balanced",
        "label": "FL v4 Balanced (cu)",
        "mod_name": "HOANG FL v4 Bal",
        "cube_rel": "lut/FL_INSPIRED/jpeg_first_04/HOANG_FL_inspired_v4_Balanced_JPEG_33.cube",
        "existing_tables_json": str(
            WORK_ROOT / "REVIEW_PHASE13_BIONZ_X" / "isp_tables" / "FL_v4_Balanced_tables.json"
        ),
    },
)


def audit_phase14_smoothness(table_cube: np.ndarray, size: int) -> dict[str, Any]:
    """Strict Phase 14 gate: min_d >= 0.0, max_step <= 2.30x, pure green & pure blue clean."""
    m = audit_lut_smoothness(table_cube, size)
    pg = m["pure_green"]
    pb = m["pure_blue"]
    pure_green_clean = bool(pg[1] >= 0.90 and pg[0] <= 0.05 and pg[2] <= 0.18)
    pure_blue_clean = bool(pb[2] >= 0.90 and pb[0] <= 0.05 and pb[1] <= 0.08)
    m["pass_no_reversal"] = bool(m["min_diag_deriv"] >= 0.0)
    m["pass_smooth_step"] = bool(m["max_adjacent_step_ratio"] <= 2.30)
    m["pass_pure_green"] = pure_green_clean
    m["pass_pure_blue"] = pure_blue_clean
    m["pass_all"] = bool(
        m["pass_no_reversal"]
        and m["pass_smooth_step"]
        and m["neutral_monotonic"]
        and pure_green_clean
        and pure_blue_clean
    )
    return m


def _render_6panel_grid(
    panels: list[tuple[str, np.ndarray]],
    title: str,
    subtitle: str,
    out_path: Path,
    panel_width: int = 480,
    cols: int = 3,
) -> None:
    """Render a crisp 2x3 (6-panel) comparison PNG for direct visual inspection."""
    pil_panels: list[tuple[str, Image.Image]] = []
    for lbl, arr in panels:
        u8 = np.clip(np.rint(arr * 255.0), 0, 255).astype(np.uint8)
        im = Image.fromarray(u8, mode="RGB")
        w, h = im.size
        if w != panel_width:
            new_h = max(1, int(round(h * (panel_width / float(w)))))
            im = im.resize((panel_width, new_h), Image.Resampling.LANCZOS)
        pil_panels.append((lbl, im))

    gap = 10
    header_h = 54
    label_h = 26
    rows = (len(pil_panels) + cols - 1) // cols
    cell_h = max(im.size[1] for _, im in pil_panels)
    total_w = cols * panel_width + (cols + 1) * gap
    total_h = header_h + rows * (label_h + cell_h + gap) + gap

    canvas = Image.new("RGB", (total_w, total_h), (16, 18, 24))
    draw = ImageDraw.Draw(canvas)
    try:
        font_hdr = ImageFont.truetype("arialbd.ttf", 17)
        font_sub = ImageFont.truetype("arial.ttf", 12)
        font_lbl = ImageFont.truetype("arialbd.ttf", 13)
    except Exception:
        font_hdr = ImageFont.load_default()
        font_sub = ImageFont.load_default()
        font_lbl = ImageFont.load_default()

    draw.text((gap, 8), title, fill=(244, 246, 250), font=font_hdr)
    draw.text((gap, 32), subtitle, fill=(245, 178, 86), font=font_sub)

    colors = [
        (195, 205, 220),  # 1. Original
        (120, 226, 195),  # 2. CLEAR v5 Commercial
        (240, 145, 145),  # 3. FL v4 Balanced (old)
        (135, 206, 250),  # 4. FL v5 Sony FL Ref
        (255, 210, 175),  # 5. FL v5 Soft Film
        (255, 192, 115),  # 6. FL v5 Nostalgic Film
    ]
    for idx, (lbl, im) in enumerate(pil_panels):
        r = idx // cols
        c = idx % cols
        x = gap + c * (panel_width + gap)
        y = header_h + r * (label_h + cell_h + gap)
        draw.text((x + 4, y + 4), lbl, fill=colors[idx % len(colors)], font=font_lbl)
        canvas.paste(im, (x, y + label_h))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG", compress_level=4)


def run_phase14(render_visuals: bool = True) -> dict[str, Any]:
    profile = load_oracle_profile()
    REVIEW_DIR.mkdir(parents=True, exist_ok=True)
    TABLES_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Generate 3 new FL-inspired v5 33^3 .cube LUTs (NEVER touch frozen/ or Phase 1-13 LUTs!)
    generated_luts: dict[str, tuple[int, np.ndarray]] = {}
    smoothness_reports: dict[str, dict[str, Any]] = {}
    sim_docs: dict[str, dict[str, Any]] = {}
    lattice_reports: dict[str, dict[str, Any]] = {}

    for spec in FL_V5_SPECS:
        slug = spec["slug"]
        cand = spec["candidate"]
        cube_path = REPO_ROOT / spec["cube_rel"]
        cube_path.parent.mkdir(parents=True, exist_ok=True)

        fn = lambda x, c=cand: fl_inspired_v5_array(x, candidate=c)
        tbl_flat = generate_cube_table(fn, size=33)
        smooth = audit_phase14_smoothness(tbl_flat, 33)
        smoothness_reports[slug] = smooth

        comment = (
            "# RESEARCH FL-INSPIRED v5 -- NOT official Sony A7C II FL (0% similarity claim). "
            f"Phase 14 Selective FL Reopen candidate ({cand}); desktop sRGB 33^3."
        )
        cube_text = format_cube_text(fn, 33, spec["title"], comment)
        cube_path.write_text(cube_text, encoding="ascii", newline="\n")

        size, tbl_bgr = load_cube_array(cube_path)
        generated_luts[slug] = (size, tbl_bgr)

        tables_out = TABLES_DIR / f"{slug}_a7c_203_tables.json"
        sim_doc = run_bionz_fit_simulation_no_mod(
            cube_path=cube_path,
            mod_name=spec["mod_name"],
            tables_out_path=tables_out,
            profile=profile,
        )
        sim_docs[slug] = sim_doc
        lattice_reports[slug] = analyze_lattice_and_hardware(cube_path, sim_doc, profile)

    # 2. Load read-only baselines (CLEAR v5 Commercial FROZEN & FL v4 Balanced old)
    baseline_luts: dict[str, tuple[int, np.ndarray]] = {}
    baseline_sims: dict[str, dict[str, Any]] = {}
    baseline_lattices: dict[str, dict[str, Any]] = {}
    for bspec in BASELINE_SPECS:
        slug = bspec["slug"]
        cube_path = REPO_ROOT / bspec["cube_rel"]
        baseline_luts[slug] = load_cube_array(cube_path)
        existing_tbl_path = Path(bspec["existing_tables_json"])
        if existing_tbl_path.exists():
            sim_doc = json.loads(existing_tbl_path.read_text(encoding="utf-8"))
        else:
            sim_doc = run_bionz_fit_simulation_no_mod(
                cube_path=cube_path,
                mod_name=bspec["mod_name"],
                tables_out_path=TABLES_DIR / f"{slug}_a7c_203_tables.json",
                profile=profile,
            )
        baseline_sims[slug] = sim_doc
        baseline_lattices[slug] = analyze_lattice_and_hardware(cube_path, sim_doc, profile)

    # 3. Evaluate all 5 looks (2 baselines + 3 FL v5 candidates) across all 10 real OOC JPEG scenes
    all_slugs = [b["slug"] for b in BASELINE_SPECS] + [s["slug"] for s in FL_V5_SPECS]
    all_luts = {**baseline_luts, **generated_luts}
    all_sims = {**baseline_sims, **sim_docs}
    all_lattices = {**baseline_lattices, **lattice_reports}

    per_slug_scenes: dict[str, dict[str, dict[str, Any]]] = {slug: {} for slug in all_slugs}
    rendered_files: list[str] = []

    for sc in PHASE11_SCENES:
        sid = str(sc["id"])
        orig_path = DATASET_DIR / f"{sid}.png"
        orig = _load_png_float(orig_path)

        ideal_imgs: dict[str, np.ndarray] = {}
        sim_imgs: dict[str, np.ndarray] = {}

        for slug in all_slugs:
            size, tbl_bgr = all_luts[slug]
            ideal = _apply_lut_fast_f32(orig, tbl_bgr.reshape(-1, 3).astype(np.float32), size)
            sim = apply_bionz_oracle_np(orig, all_sims[slug]["oracle_preset"], profile).astype(np.float32)
            ideal_imgs[slug] = ideal
            sim_imgs[slug] = sim
            per_slug_scenes[slug][sid] = measure_scene_3col(orig, ideal, sim, stride=2)

        if render_visuals and sid in KEY_VISUAL_SCENE_IDS:
            crop_box = _find_smart_crop_box(orig, str(sc["crop_hint"]), crop_size=440)
            x1, y1, x2, y2 = crop_box

            ideal_panels = [
                ("1. JPEG goc A7C", orig),
                ("2. CLEAR v5 Comm (FROZEN)", ideal_imgs["CLEAR_v5_Commercial"]),
                ("3. FL v4 Balanced (cu)", ideal_imgs["FL_v4_Balanced"]),
                ("4. FL v5 Sony FL Ref", ideal_imgs["FL_v5_SonyFLRef"]),
                ("5. FL v5 Soft Film", ideal_imgs["FL_v5_SoftFilm"]),
                ("6. FL v5 Nostalgic Film", ideal_imgs["FL_v5_NostalgicFilm"]),
            ]
            sim_panels = [
                ("1. JPEG goc A7C", orig),
                ("2. CLEAR v5 Comm [BIONZ Sim]", sim_imgs["CLEAR_v5_Commercial"]),
                ("3. FL v4 Bal (cu) [BIONZ Sim]", sim_imgs["FL_v4_Balanced"]),
                ("4. FL v5 Sony FL Ref [BIONZ Sim]", sim_imgs["FL_v5_SonyFLRef"]),
                ("5. FL v5 Soft Film [BIONZ Sim]", sim_imgs["FL_v5_SoftFilm"]),
                ("6. FL v5 Nostalgic [BIONZ Sim]", sim_imgs["FL_v5_NostalgicFilm"]),
            ]

            p_id_strip = INSPECTION_DIR / f"{sid}_6panel_IDEAL.png"
            _render_6panel_grid(
                ideal_panels,
                title=f"{sid} — 6-Panel Comparison (IDEAL 33^3 LUT)",
                subtitle=f"{FREEZE_GUARD} | {DEPLOYMENT_GUARD}",
                out_path=p_id_strip,
                panel_width=480,
                cols=3,
            )
            rendered_files.append(str(p_id_strip))

            p_sm_strip = INSPECTION_DIR / f"{sid}_6panel_BIONZ_SIM.png"
            _render_6panel_grid(
                sim_panels,
                title=f"{sid} — 6-Panel Comparison (BIONZ X a7c_203 SIM)",
                subtitle=f"{SIMULATION_BANNER} | {DEPLOYMENT_GUARD}",
                out_path=p_sm_strip,
                panel_width=480,
                cols=3,
            )
            rendered_files.append(str(p_sm_strip))

            ideal_crop_panels = [(lbl, img[y1:y2, x1:x2]) for lbl, img in ideal_panels]
            sim_crop_panels = [(lbl, img[y1:y2, x1:x2]) for lbl, img in sim_panels]

            p_id_crop = INSPECTION_DIR / f"{sid}_1to1_crop_IDEAL.png"
            _render_6panel_grid(
                ideal_crop_panels,
                title=f"{sid} — 1:1 Skin/Detail Crop (IDEAL 33^3 LUT, hint={sc['crop_hint']})",
                subtitle=f"{FREEZE_GUARD} | {DEPLOYMENT_GUARD}",
                out_path=p_id_crop,
                panel_width=440,
                cols=3,
            )
            rendered_files.append(str(p_id_crop))

            p_sm_crop = INSPECTION_DIR / f"{sid}_1to1_crop_BIONZ_SIM.png"
            _render_6panel_grid(
                sim_crop_panels,
                title=f"{sid} — 1:1 Skin/Detail Crop (BIONZ X a7c_203 SIM, hint={sc['crop_hint']})",
                subtitle=f"{SIMULATION_BANNER} | {DEPLOYMENT_GUARD}",
                out_path=p_sm_crop,
                panel_width=440,
                cols=3,
            )
            rendered_files.append(str(p_sm_crop))

    # 4. Aggregate 10-scene metrics & verify all hard gates
    aggregates: dict[str, dict[str, Any]] = {}
    gates: dict[str, dict[str, Any]] = {}
    for slug in all_slugs:
        agg = _aggregate_10_scenes(per_slug_scenes[slug])
        aggregates[slug] = agg
        lat = all_lattices[slug]
        sm = smoothness_reports.get(slug) or lat["artifact_and_smoothness_check"]["ideal_33_smoothness"]
        refadr = lat["hardware_blocks"]["refadr_5x9x9_delta_i8"]
        l33_mean = lat["lattice_33x33x33_de00"]["global"]["mean"]
        skin = agg["regions"]["skin"]
        wht = agg["regions"]["whites"]
        clip = agg["clipping_and_crush"]
        gates[slug] = {
            "pass_smooth_min_d": bool(sm["min_diag_deriv"] >= 0.0),
            "pass_smooth_max_step": bool(sm["max_adjacent_step_ratio"] <= 2.30),
            "pass_refadr_zero_rail": bool(refadr["clamped_nodes_rust"] == 0 and refadr["at_rail_nodes_rust"] == 0),
            "pass_l33_le_1": bool(l33_mean <= 1.0),
            "pass_anti_dark_face_ideal": bool(skin["ideal_dL"] >= 0.4),
            "pass_anti_dark_face_sim": bool(skin["sim_dL"] >= -0.5),
            "pass_white_cast_ideal": bool(wht["ideal_white_cast_dC"] <= 2.0),
            "pass_white_cast_sim": bool(wht["sim_white_cast_dC"] <= 2.0),
            "pass_zero_black_crush": bool(
                clip["max_black_crush_added_ideal_px"] == 0 and clip["max_black_crush_added_sim_px"] == 0
            ),
            "pass_zero_s07_clip": bool(
                clip["s07_b_clip_ideal_px"] <= clip["s07_b_clip_orig_px"]
                and clip["s07_b_clip_sim_px"] <= clip["s07_b_clip_orig_px"]
            ),
        }
        gates[slug]["pass_all"] = all(gates[slug].values())

    report = {
        "simulation_banner": SIMULATION_BANNER,
        "deployment_status": DEPLOYMENT_GUARD,
        "freeze_guard": FREEZE_GUARD,
        "isp_sync_gate": 0,
        "mod_files_retained": 0,
        "xmp_files_generated": 0,
        "fl_v5_params": FL_V5_CANDIDATE_PARAMS,
        "candidates": {
            slug: {
                "smoothness": smoothness_reports.get(slug)
                or all_lattices[slug]["artifact_and_smoothness_check"]["ideal_33_smoothness"],
                "lattice": all_lattices[slug],
                "aggregate_10_scenes": aggregates[slug],
                "gates": gates[slug],
                "per_scene": per_slug_scenes[slug],
            }
            for slug in all_slugs
        },
        "rendered_inspection_files": rendered_files,
    }
    out_json = REVIEW_DIR / "phase14_fl_v5_metrics.json"
    out_json.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Print concise summary table to stdout
    print("\n=== PHASE 14 FL-INSPIRED v5 SUMMARY (10 REAL SCENES + BIONZ X a7c_203) ===")
    for slug in all_slugs:
        c = report["candidates"][slug]
        sm = c["smoothness"]
        lat = c["lattice"]
        agg = c["aggregate_10_scenes"]
        r = agg["regions"]
        clip = agg["clipping_and_crush"]
        p5_id = round(clip["mean_p5_L_ideal"] - clip["mean_p5_L_orig"], 2)
        p5_sm = round(clip["mean_p5_L_sim"] - clip["mean_p5_L_orig"], 2)
        print(
            f"\n[{slug}] ALL_GATES={'PASS' if c['gates']['pass_all'] else 'FAIL'} "
            f"| min_d={sm['min_diag_deriv']:.5f} max_step={sm['max_adjacent_step_ratio']:.3f}x "
            f"| 9^3={lat['rust_9x9x9_fit_report']['mean_de00']:.3f} "
            f"33^3={lat['lattice_33x33x33_de00']['global']['mean']:.3f} "
            f"rail={lat['hardware_blocks']['refadr_5x9x9_delta_i8']['clamped_nodes_rust']}/"
            f"{lat['hardware_blocks']['refadr_5x9x9_delta_i8']['at_rail_nodes_rust']}"
        )
        print(
            f"  dE00(Orig->Id/Sim)={agg['de00_orig_vs_ideal_mean']:.2f}/{agg['de00_orig_vs_sim_mean']:.2f} "
            f"dE00(Id->Sim)={agg['de00_ideal_vs_sim_mean']:.2f} "
            f"| dCtr(P95-P5)={agg['contrast_p95_p5']['delta_ideal']:+.2f}/{agg['contrast_p95_p5']['delta_sim']:+.2f} "
            f"| dP5_L={p5_id:+.2f}/{p5_sm:+.2f}"
        )
        print(
            f"  SKIN   Id(dL={r['skin']['ideal_dL']:+.2f}, da={r['skin']['ideal_da']:+.2f}, db={r['skin']['ideal_db']:+.2f}) "
            f"| Sim(dL={r['skin']['sim_dL']:+.2f}, da={r['skin']['sim_da']:+.2f}, db={r['skin']['sim_db']:+.2f})"
        )
        print(
            f"  SKY    Id(dL={r['sky']['ideal_dL']:+.2f}, dC%={r['sky']['ideal_dC_pct']:+.1f}%, dH={r['sky']['ideal_dHue_deg']:+.1f}deg) "
            f"| Sim(dL={r['sky']['sim_dL']:+.2f}, dC%={r['sky']['sim_dC_pct']:+.1f}%, dH={r['sky']['sim_dHue_deg']:+.1f}deg)"
        )
        print(
            f"  FOL    Id(dL={r['foliage']['ideal_dL']:+.2f}, dC%={r['foliage']['ideal_dC_pct']:+.1f}%, dH={r['foliage']['ideal_dHue_deg']:+.1f}deg) "
            f"| Sim(dL={r['foliage']['sim_dL']:+.2f}, dC%={r['foliage']['sim_dC_pct']:+.1f}%, dH={r['foliage']['sim_dHue_deg']:+.1f}deg)"
        )
        print(
            f"  WHITES Id(dC={r['whites']['ideal_white_cast_dC']:.2f}, da={r['whites']['ideal_da']:+.2f}, db={r['whites']['ideal_db']:+.2f}) "
            f"| Sim(dC={r['whites']['sim_white_cast_dC']:.2f}, da={r['whites']['sim_da']:+.2f}, db={r['whites']['sim_db']:+.2f}) "
            f"| S07_clip={clip['s07_b_clip_ideal_px']}/{clip['s07_b_clip_sim_px']} (orig={clip['s07_b_clip_orig_px']})"
        )
        print(
            f"  SHADOW neut_shd Id(da={r['neutral_shadows_split_tone']['ideal_da']:+.2f}, db={r['neutral_shadows_split_tone']['ideal_db']:+.2f}) "
            f"| Sim(da={r['neutral_shadows_split_tone']['sim_da']:+.2f}, db={r['neutral_shadows_split_tone']['sim_db']:+.2f})"
        )
        failed = [k for k, v in c["gates"].items() if k != "pass_all" and not v]
        if failed:
            print(f"  FAILED GATES: {failed}")
    return report


def run_fast_ideal_check() -> None:
    """5-second check of 33^3 smoothness + Ideal 10-scene metrics (no BIONZ X CLI)."""
    imgs = {str(sc["id"]): _load_png_float(DATASET_DIR / f"{sc['id']}.png") for sc in PHASE11_SCENES}
    for spec in FL_V5_SPECS:
        slug = spec["slug"]
        cand = spec["candidate"]
        fn = lambda x, c=cand: fl_inspired_v5_array(x, candidate=c)
        tbl_flat = generate_cube_table(fn, size=33)
        sm = audit_phase14_smoothness(tbl_flat, 33)
        tbl_f32 = tbl_flat.astype(np.float32)
        per_scene = {}
        for sid, orig in imgs.items():
            ideal = _apply_lut_fast_f32(orig, tbl_f32, 33)
            per_scene[sid] = measure_scene_3col(orig, ideal, ideal, stride=3)
        agg = _aggregate_10_scenes(per_scene)
        r = agg["regions"]
        clip = agg["clipping_and_crush"]
        p5 = round(clip["mean_p5_L_ideal"] - clip["mean_p5_L_orig"], 2)
        print(
            f"[{slug}] smooth={'PASS' if sm['pass_all'] else 'FAIL'} "
            f"min_d={sm['min_diag_deriv']:.5f} max_step={sm['max_adjacent_step_ratio']:.3f}x "
            f"| dE00={agg['de00_orig_vs_ideal_mean']:.2f} dCtr={agg['contrast_p95_p5']['delta_ideal']:+.2f} dP5={p5:+.2f}\n"
            f"  SKIN(dL={r['skin']['ideal_dL']:+.2f}, da={r['skin']['ideal_da']:+.2f}, db={r['skin']['ideal_db']:+.2f}) "
            f"SKY(dL={r['sky']['ideal_dL']:+.2f}, dC={r['sky']['ideal_dC_pct']:+.1f}%, dH={r['sky']['ideal_dHue_deg']:+.1f}) "
            f"FOL(dL={r['foliage']['ideal_dL']:+.2f}, dC={r['foliage']['ideal_dC_pct']:+.1f}%, dH={r['foliage']['ideal_dHue_deg']:+.1f}) "
            f"WHT(dC={r['whites']['ideal_white_cast_dC']:.2f}, db={r['whites']['ideal_db']:+.2f}) "
            f"S07={clip['s07_b_clip_ideal_px']}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 14 Selective FL-inspired v5 Reopen Engine")
    parser.add_argument("--no-render", action="store_true", help="Skip rendering 6-panel PNG strips/crops")
    parser.add_argument("--fast-ideal", action="store_true", help="5s Ideal + smoothness check only")
    args = parser.parse_args()
    if args.fast_ideal:
        run_fast_ideal_check()
    else:
        run_phase14(render_visuals=not args.no_render)


if __name__ == "__main__":
    main()
