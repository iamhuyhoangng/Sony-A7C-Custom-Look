#!/usr/bin/env python3
"""Phase 22E — Branch 3: 10-Point WB Shift Matrix & Conservative Creative Style Search.

STRICT GOVERNANCE & SAFETY INVARIANTS:
- OFFLINE R&D: ACTIVE | COMMUNITY RESEARCH: ACTIVE | COLOR DESIGN FREEZE: ACTIVE
- FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0
- ZERO HOLD-OUT LEAKAGE: Strictly uses ONLY the 5 Tuning scenes (S01, S02, S03, S05, S06)
  during sweep, scoring, ranking, sharpness selection, and candidate locking.
  Hold-out scenes (S04, S07, S08) are NEVER opened, scored, or inspected until AFTER
  the final candidate list is locked — and even then, ONLY clean 1200px evaluation images
  are rendered into renders_22e/ (ZERO hold-out metrics computed or printed!).
- ZERO edits to Phase 22A-22D directories, tools/, frozen/, source OOC JPEGs, or git state.
- All outputs written strictly inside:
  08_PHASE22_NATIVE_MATCHING/phase22e/antigravity/
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Prevent writing __pycache__ into read-only Phase 22B directory on import
sys.dont_write_bytecode = True

import numpy as np
from PIL import Image, ImageCms, ImageOps

# ---------------------------------------------------------------------------
# Paths & Read-Only Imports from Phase 22B
# ---------------------------------------------------------------------------
OUT_DIR = Path(__file__).resolve().parent
RENDERS_DIR = OUT_DIR / "renders_22e"
PHASE22_ROOT = OUT_DIR.parents[1]
REPO_ROOT = PHASE22_ROOT.parent
P22B_DIR = PHASE22_ROOT / "antigravity"
SRGB_ICC_PATH = Path(r"C:\Windows\System32\spool\drivers\color\sRGB Color Space Profile.icm")

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(P22B_DIR) not in sys.path:
    sys.path.insert(0, str(P22B_DIR))

import native_recipe_optimizer as nro  # noqa: E402
from tools.hoang_dual_look_engine import (  # noqa: E402
    HOANGDualLookEngine,
    _validate_icc_profile,
)
from tools.phase9_color_science import ciede2000_np, srgb_to_cielab_np  # noqa: E402

CameraRecipe = nro.CameraRecipe
SceneBundle = nro.SceneBundle
ALL_SCENE_IDS: tuple[str, ...] = nro.ALL_SCENE_IDS
TUNING_IDS: tuple[str, ...] = nro.TUNING_IDS
HOLDOUT_IDS: tuple[str, ...] = nro.HOLDOUT_IDS
OOC_DIR: Path = nro.OOC_DIR
MANIFEST_PATH: Path = nro.MANIFEST_PATH
CLEAR_STRENGTH: float = nro.CLEAR_TARGET_STRENGTH  # 0.75
FL_STRENGTH: float = nro.FL_TARGET_STRENGTH        # 1.00

EVIDENCE_TIER = "CANDIDATE — LEVEL B OFFLINE SIMULATION"
GOVERNANCE_STATE = {
    "offline_rd": "ACTIVE",
    "community_research": "ACTIVE",
    "color_design_freeze": "ACTIVE",
    "firmware_engineering": "FROZEN",
    "real_camera_deployment": "NO-GO",
    "isp_sync_gate": 0,
}

# ---------------------------------------------------------------------------
# Phase 22E Search Space (10-Point Legal ILCE-7C WB Matrix + Conservative Grid)
# ---------------------------------------------------------------------------
# Sign convention: wb_ab < 0 => Blue, wb_ab > 0 => Amber (0.5 menu step)
#                  wb_gm > 0 => Magenta, wb_gm < 0 => Green (0.25 menu step)
WB_MATRIX_10: tuple[tuple[str, float, float], ...] = (
    ("B0 M0", 0.0, 0.0),
    ("B1.0 M0.75", -1.0, +0.75),
    ("B1.5 M1.0", -1.5, +1.0),
    ("B2.0 M1.0", -2.0, +1.0),
    ("B2.0 M1.25", -2.0, +1.25),
    ("B2.0 M1.5", -2.0, +1.5),
    ("B2.5 M1.0", -2.5, +1.0),
    ("B2.5 M1.25", -2.5, +1.25),
    ("B2.5 M1.5", -2.5, +1.5),
    ("B3.0 M1.5", -3.0, +1.5),
)

SEARCH_STYLES: tuple[str, ...] = ("Portrait", "Light", "Standard", "Clear", "Neutral")
CONSERVATIVE_SAT: tuple[int, ...] = (-1, 0, +1, +2)
CONSERVATIVE_DRO: tuple[str, ...] = ("Off", "Auto", "Lv1", "Lv2", "Lv3")
AGGRESSIVE_DRO_ABLATION: tuple[str, ...] = ("Lv4", "Lv5")
ALL_DRO_SWEEP: tuple[str, ...] = CONSERVATIVE_DRO + AGGRESSIVE_DRO_ABLATION
SEARCH_CONTRAST: tuple[int, ...] = (-2, -1, 0, +1)
SEARCH_SHARPNESS: tuple[int, ...] = (-2, -1, 0)
SWEEP_DEFAULT_SHARPNESS = -1

# 4 Inherited Baselines / Phase 22B Configs for direct comparison
INHERITED_CONFIGS: dict[str, CameraRecipe] = {
    "baseline_william": CameraRecipe("Portrait", -1, +1, -1, -2.0, +1.25, "Auto"),
    "clear_22b": CameraRecipe("Light", 0, +3, -1, -2.5, +1.5, "Lv4"),
    "fl_22b": CameraRecipe("Clear", -1, -1, -2, -2.5, +1.5, "Lv5"),
    "fl_aux_22b": CameraRecipe("Light", 0, +1, -2, -2.5, +1.5, "Auto"),
}

# Resolution tiers
SWEEP_LONG_EDGE = 160     # Stage 1 exhaustive matrix (stride=2, matches Phase 22B proxy)
CONFIRM_LONG_EDGE = 900   # Stage 2 high-res confirmation & sharpness sweep (stride=1)
RENDER_LONG_EDGE = 1200   # Stage 3 clean evaluation renders for Muse Beat 22E.2 (1200x800 / 800x1200)

# Thresholds matching Phase 22B / Muse spec
HI_CLIP_THRESH = 0.996    # >= 254/255
SH_CLIP_THRESH = 0.004    # <= 1/255

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_canonical_srgb_icc() -> tuple[bytes, str]:
    """Load canonical sRGB IEC61966-2.1 ICC profile bytes and validate."""
    assert SRGB_ICC_PATH.is_file(), f"Missing canonical sRGB ICC profile: {SRGB_ICC_PATH}"
    icc_bytes = SRGB_ICC_PATH.read_bytes()
    desc = _validate_icc_profile(icc_bytes)
    assert "srgb" in desc.lower() and "61966" in desc.lower(), f"Unexpected ICC desc: {desc!r}"
    return icc_bytes, desc


def wb_label_for(ab: float, gm: float) -> str:
    for lbl, wab, wgm in WB_MATRIX_10:
        if abs(ab - wab) < 1e-6 and abs(gm - wgm) < 1e-6:
            return lbl
    a = "0" if abs(ab) < 1e-6 else (f"A{abs(ab):g}" if ab > 0 else f"B{abs(ab):g}")
    g = "0" if abs(gm) < 1e-6 else (f"M{abs(gm):g}" if gm > 0 else f"G{abs(gm):g}")
    return f"{a} {g}"


def is_conservative_recipe(rec: CameraRecipe) -> bool:
    return (
        rec.style in SEARCH_STYLES
        and rec.contrast in SEARCH_CONTRAST
        and rec.saturation in CONSERVATIVE_SAT
        and rec.sharpness in SEARCH_SHARPNESS
        and rec.dro in CONSERVATIVE_DRO
    )


def recipe_key(rec: CameraRecipe) -> tuple[str, int, int, int, float, float, str]:
    return (rec.style, rec.contrast, rec.saturation, rec.sharpness, rec.wb_ab, rec.wb_gm, rec.dro)


def _luma_grad_mag(rgb: np.ndarray) -> np.ndarray:
    y = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    dx = np.zeros_like(y)
    dy = np.zeros_like(y)
    dx[:, :-1] = y[:, 1:] - y[:, :-1]
    dy[:-1, :] = y[1:, :] - y[:-1, :]
    return np.hypot(dx, dy)


def _prepare_sliced_cache(scenes: list[SceneBundle], stride: int) -> list[dict[str, Any]]:
    """Precompute stride-sliced arrays and reference gradients for Tuning scenes."""
    sl = slice(None, None, stride)
    cache: list[dict[str, Any]] = []
    for sc in scenes:
        assert sc.scene_id in TUNING_IDS and sc.scene_id not in HOLDOUT_IDS, (
            f"HOLD-OUT LEAKAGE GUARD TRIGGERED for {sc.scene_id}!"
        )
        ooc = sc.ooc_rgb[sl, sl, :]
        tc = sc.target_clear[sl, sl, :]
        tf = sc.target_fl[sl, sl, :]
        lc = sc.lab_clear[sl, sl, :]
        lf = sc.lab_fl[sl, sl, :]
        lo = sc.lab_ooc[sl, sl, :]
        env = sc.blur_env[sl, sl]
        hf = sc.sharp_hf[sl, sl, :]
        min_px = 12 if stride > 1 else 30

        masks = {k: v[sl, sl] for k, v in sc.masks.items()}
        mask_counts = {k: int(np.sum(m)) for k, m in masks.items()}
        valid_mask = {k: (mask_counts[k] >= min_px) for k in masks}

        # Precompute Lab chroma & hue for targets on skin and foliage masks
        def _target_stats(trgb: np.ndarray, tlab: np.ndarray) -> dict[str, Any]:
            c_t = np.hypot(tlab[..., 1], tlab[..., 2])
            h_t = np.degrees(np.arctan2(tlab[..., 2], tlab[..., 1])) % 360.0
            grad_t = _luma_grad_mag(trgb)
            sh_grad_ref = float(np.mean(grad_t[masks["shadows"]])) if valid_mask["shadows"] else None
            return {
                "rgb": trgb,
                "lab": tlab,
                "C": c_t,
                "H": h_t,
                "hi_clip_pct": float(np.mean(np.max(trgb, axis=-1) >= HI_CLIP_THRESH) * 100.0),
                "sh_clip_pct": float(np.mean(np.max(trgb, axis=-1) <= SH_CLIP_THRESH) * 100.0),
                "sh_grad_mean": sh_grad_ref,
            }

        cache.append({
            "scene_id": sc.scene_id,
            "shot_recipe": sc.shot_recipe,
            "auto_dro_lv": sc.auto_dro_lv,
            "ooc": ooc,
            "lab_ooc": lo,
            "env": env,
            "hf": hf,
            "masks": masks,
            "mask_counts": mask_counts,
            "valid_mask": valid_mask,
            "clear": _target_stats(tc, lc),
            "fl": _target_stats(tf, lf),
        })
    return cache


def score_sim_against_target(
    sim_bundles: list[tuple[dict[str, Any], np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
    target_key: str,  # "clear" or "fl"
    *,
    include_per_scene: bool = False,
) -> dict[str, Any]:
    """Compute cross-scene stability metrics & Phase 22B reference objective on Tuning scenes ONLY."""
    de_means: list[float] = []
    de_p95s: list[float] = []
    mae_u8s: list[float] = []
    core_errs: list[float] = []
    p22b_objs: list[float] = []

    hi_sims: list[float] = []
    hi_excs: list[float] = []
    sh_sims: list[float] = []
    sh_excs: list[float] = []
    sh_grad_ratios: list[float] = []

    reg_de_lists: dict[str, list[float]] = {k: [] for k in ("skin", "highlights", "neutrals", "foliage", "sky", "shadows")}
    skin_dh_signed: list[float] = []
    skin_dh_abs: list[float] = []
    skin_dc_signed: list[float] = []
    skin_dc_abs: list[float] = []
    fol_dc_signed: list[float] = []

    s05_sky_de: float | None = None
    s06_de: float | None = None
    s06_sh_dL_tgt: float | None = None
    s06_sh_dL_stock: float | None = None
    s06_sh_clip: float | None = None
    s06_grad_ratio: float | None = None

    per_scene_rows: list[dict[str, Any]] = []

    for c, sim_rgb, sim_lab, sim_C, sim_H, sim_grad in sim_bundles:
        sid = c["scene_id"]
        t = c[target_key]
        de = ciede2000_np(sim_lab, t["lab"])
        de_mean = float(np.mean(de))
        de_p95 = float(np.percentile(de, 95))
        mae_u8 = float(np.mean(np.abs(sim_rgb - t["rgb"])) * 255.0)
        de_means.append(de_mean)
        de_p95s.append(de_p95)
        mae_u8s.append(mae_u8)

        # Region ΔE00
        reg_de: dict[str, float | None] = {}
        for rname in ("skin", "highlights", "neutrals", "foliage", "sky", "shadows"):
            if c["valid_mask"][rname]:
                val = float(np.mean(de[c["masks"][rname]]))
                reg_de[rname] = val
                reg_de_lists[rname].append(val)
            else:
                reg_de[rname] = None

        # Skin hue & chroma drift (signed and abs)
        if c["valid_mask"]["skin"]:
            ms = c["masks"]["skin"]
            dh = ((sim_H[ms] - t["H"][ms] + 180.0) % 360.0) - 180.0
            dc = sim_C[ms] - t["C"][ms]
            skin_dh_signed.append(float(np.mean(dh)))
            skin_dh_abs.append(float(np.mean(np.abs(dh))))
            skin_dc_signed.append(float(np.mean(dc)))
            skin_dc_abs.append(float(np.mean(np.abs(dc))))

        # Foliage chroma drift (neon guard)
        if c["valid_mask"]["foliage"]:
            mf = c["masks"]["foliage"]
            fol_dc_signed.append(float(np.mean(sim_C[mf] - t["C"][mf])))

        # Clipping metrics
        hi_sim = float(np.mean(np.max(sim_rgb, axis=-1) >= HI_CLIP_THRESH) * 100.0)
        sh_sim = float(np.mean(np.max(sim_rgb, axis=-1) <= SH_CLIP_THRESH) * 100.0)
        hi_exc = max(0.0, hi_sim - t["hi_clip_pct"])
        sh_exc = max(0.0, sh_sim - t["sh_clip_pct"])
        hi_sims.append(hi_sim)
        hi_excs.append(hi_exc)
        sh_sims.append(sh_sim)
        sh_excs.append(sh_exc)

        # Shadow detail gradient ratio
        sh_ratio = None
        if c["valid_mask"]["shadows"] and t["sh_grad_mean"] and t["sh_grad_mean"] > 1e-8:
            sh_ratio = float(np.mean(sim_grad[c["masks"]["shadows"]]) / t["sh_grad_mean"])
            sh_grad_ratios.append(sh_ratio)

        # Phase 22B objective for apples-to-apples traceability
        p_num = de_mean
        p_den = 1.0
        for rname, rw in (("skin", 0.40), ("highlights", 0.30), ("neutrals", 0.15)):
            if reg_de[rname] is not None:
                p_num += rw * reg_de[rname]
                p_den += rw
        p22b_obj = (p_num / p_den) + 0.12 * hi_exc
        p22b_objs.append(p22b_obj)

        # Portrait-core error (weighted ROI blend mirroring 22E priorities)
        c_num = 0.25 * de_mean
        c_den = 0.25
        for rname, rw in (("skin", 0.35), ("highlights", 0.15), ("shadows", 0.10), ("foliage", 0.10), ("sky", 0.05)):
            if reg_de[rname] is not None:
                c_num += rw * reg_de[rname]
                c_den += rw
        core_err = c_num / c_den
        core_errs.append(core_err)

        # Tuning diagnostic spotlights (S05 sky, S06 backlight/shadow lift)
        if sid == "S05" and reg_de["sky"] is not None:
            s05_sky_de = reg_de["sky"]
        if sid == "S06":
            s06_de = de_mean
            s06_sh_clip = sh_sim
            s06_grad_ratio = sh_ratio
            if c["valid_mask"]["shadows"]:
                msh = c["masks"]["shadows"]
                s06_sh_dL_tgt = float(np.mean(sim_lab[msh, 0] - t["lab"][msh, 0]))
                s06_sh_dL_stock = float(np.mean(sim_lab[msh, 0] - c["lab_ooc"][msh, 0]))

        if include_per_scene:
            per_scene_rows.append({
                "scene_id": sid,
                "de00_mean": round(de_mean, 4),
                "de00_p95": round(de_p95, 4),
                "mae_u8": round(mae_u8, 4),
                "core_err": round(core_err, 4),
                "p22b_weighted_obj": round(p22b_obj, 4),
                "hi_clip_sim_pct": round(hi_sim, 3),
                "hi_clip_tgt_pct": round(t["hi_clip_pct"], 3),
                "hi_clip_excess_pct": round(hi_exc, 3),
                "sh_clip_sim_pct": round(sh_sim, 3),
                "sh_clip_tgt_pct": round(t["sh_clip_pct"], 3),
                "sh_clip_excess_pct": round(sh_exc, 3),
                "sh_detail_grad_ratio": round(sh_ratio, 4) if sh_ratio is not None else None,
                "regions_de00": {k: (round(v, 4) if v is not None else None) for k, v in reg_de.items()},
            })

    de_arr = np.asarray(de_means, dtype=np.float64)
    core_arr = np.asarray(core_errs, dtype=np.float64)
    worst_idx = int(np.argmax(de_arr))
    worst_scene_id = sim_bundles[worst_idx][0]["scene_id"]

    mean_de = float(np.mean(de_arr))
    median_de = float(np.median(de_arr))
    sd_de = float(np.std(de_arr, ddof=0))
    worst_de = float(de_arr[worst_idx])

    mean_core = float(np.mean(core_arr))
    sd_core = float(np.std(core_arr, ddof=0))
    worst_core = float(np.max(core_arr))

    mean_hi_exc = float(np.mean(hi_excs))
    max_hi_exc = float(np.max(hi_excs))
    mean_sh_exc = float(np.mean(sh_excs))
    max_sh_exc = float(np.max(sh_excs))

    fol_dc_mean = float(np.mean(fol_dc_signed)) if fol_dc_signed else 0.0
    skin_dh_abs_mean = float(np.mean(skin_dh_abs)) if skin_dh_abs else 0.0
    skin_dh_sgn_mean = float(np.mean(skin_dh_signed)) if skin_dh_signed else 0.0
    skin_dc_abs_mean = float(np.mean(skin_dc_abs)) if skin_dc_abs else 0.0
    skin_dc_sgn_mean = float(np.mean(skin_dc_signed)) if skin_dc_signed else 0.0

    # Stability-first composite objective (lower = better, ΔE00-equivalent units)
    stability_obj = (
        0.50 * mean_core
        + 0.25 * worst_core
        + 0.15 * mean_de
        + 0.10 * worst_de
        + 0.35 * sd_core
        + 0.25 * mean_hi_exc + 0.15 * max_hi_exc
        + 0.25 * mean_sh_exc + 0.15 * max_sh_exc
        + 0.25 * max(0.0, fol_dc_mean - 2.0)
        + 0.15 * max(0.0, skin_dh_abs_mean - 6.0)
    )

    def _opt_mean(vals: list[float]) -> float | None:
        return round(float(np.mean(vals)), 4) if vals else None

    out: dict[str, Any] = {
        "stability_obj": round(float(stability_obj), 4),
        "p22b_weighted_obj": round(float(np.mean(p22b_objs)), 4),
        "de00_mean": round(mean_de, 4),
        "de00_median": round(median_de, 4),
        "de00_sd": round(sd_de, 4),
        "de00_worst_scene": round(worst_de, 4),
        "worst_scene_id": worst_scene_id,
        "de00_p95_mean": round(float(np.mean(de_p95s)), 4),
        "core_err_mean": round(mean_core, 4),
        "core_err_sd": round(sd_core, 4),
        "core_err_worst": round(worst_core, 4),
        "mae_u8_mean": round(float(np.mean(mae_u8s)), 4),
        "skin_de00_mean": _opt_mean(reg_de_lists["skin"]),
        "skin_de00_worst": round(float(np.max(reg_de_lists["skin"])), 4) if reg_de_lists["skin"] else None,
        "skin_signed_dh_deg_mean": round(skin_dh_sgn_mean, 3),
        "skin_abs_dh_deg_mean": round(skin_dh_abs_mean, 3),
        "skin_signed_dc_mean": round(skin_dc_sgn_mean, 3),
        "skin_abs_dc_mean": round(skin_dc_abs_mean, 3),
        "highlights_de00_mean": _opt_mean(reg_de_lists["highlights"]),
        "neutrals_de00_mean": _opt_mean(reg_de_lists["neutrals"]),
        "foliage_de00_mean": _opt_mean(reg_de_lists["foliage"]),
        "foliage_signed_dc_mean": round(fol_dc_mean, 3),
        "sky_de00_mean": _opt_mean(reg_de_lists["sky"]),
        "shadows_de00_mean": _opt_mean(reg_de_lists["shadows"]),
        "hi_clip_sim_pct_mean": round(float(np.mean(hi_sims)), 3),
        "hi_clip_excess_pct_mean": round(mean_hi_exc, 3),
        "hi_clip_excess_max_pct": round(max_hi_exc, 3),
        "sh_clip_sim_pct_mean": round(float(np.mean(sh_sims)), 3),
        "sh_clip_sim_pct_max": round(float(np.max(sh_sims)), 3),
        "sh_clip_excess_pct_mean": round(mean_sh_exc, 3),
        "sh_clip_excess_max_pct": round(max_sh_exc, 3),
        "sh_detail_grad_ratio_mean": _opt_mean(sh_grad_ratios),
        "s05_sky_de00": round(s05_sky_de, 4) if s05_sky_de is not None else None,
        "s06_de00": round(s06_de, 4) if s06_de is not None else None,
        "s06_shadow_dL_sim_minus_tgt": round(s06_sh_dL_tgt, 3) if s06_sh_dL_tgt is not None else None,
        "s06_shadow_dL_sim_minus_stock": round(s06_sh_dL_stock, 3) if s06_sh_dL_stock is not None else None,
        "s06_shadow_clip_pct": round(s06_sh_clip, 3) if s06_sh_clip is not None else None,
        "s06_detail_grad_ratio": round(s06_grad_ratio, 4) if s06_grad_ratio is not None else None,
    }
    if include_per_scene:
        out["per_scene"] = per_scene_rows
    return out


def simulate_recipe_across_cache(
    cache: list[dict[str, Any]],
    recipe: CameraRecipe | None,  # None => Stock As-Shot identity
) -> list[tuple[dict[str, Any], np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
    bundles = []
    for c in cache:
        if recipe is None:
            sim_rgb = c["ooc"]
            sim_lab = c["lab_ooc"]
        else:
            sim_rgb = nro.simulate_native_relative(
                c["ooc"],
                c["shot_recipe"],
                recipe,
                auto_dro_lv=c["auto_dro_lv"],
                blur_env=c["env"],
                sharp_hf=c["hf"],
            )
            sim_lab = srgb_to_cielab_np(sim_rgb)
        sim_C = np.hypot(sim_lab[..., 1], sim_lab[..., 2])
        sim_H = np.degrees(np.arctan2(sim_lab[..., 2], sim_lab[..., 1])) % 360.0
        sim_grad = _luma_grad_mag(sim_rgb)
        bundles.append((c, sim_rgb, sim_lab, sim_C, sim_H, sim_grad))
    return bundles


def make_csv_row(
    stage: str,
    target_look: str,
    group: str,
    recipe: CameraRecipe | None,
    metrics: dict[str, Any],
    selected_role: str = "",
) -> dict[str, Any]:
    if recipe is None:
        base = {
            "stage": stage,
            "target_look": target_look,
            "group": group,
            "is_conservative_space": False,
            "wb_point_label": "AS_SHOT",
            "wb_ab_signed": "",
            "wb_gm_signed": "",
            "style": "AS_SHOT",
            "contrast": "",
            "saturation": "",
            "sharpness": "",
            "dro": "AS_SHOT",
            "selected_role": selected_role,
        }
    else:
        base = {
            "stage": stage,
            "target_look": target_look,
            "group": group,
            "is_conservative_space": is_conservative_recipe(recipe),
            "wb_point_label": wb_label_for(recipe.wb_ab, recipe.wb_gm),
            "wb_ab_signed": recipe.wb_ab,
            "wb_gm_signed": recipe.wb_gm,
            "style": recipe.style,
            "contrast": recipe.contrast,
            "saturation": recipe.saturation,
            "sharpness": recipe.sharpness,
            "dro": recipe.dro,
            "selected_role": selected_role,
        }
    for k, v in metrics.items():
        if k == "per_scene":
            continue
        base[k] = "" if v is None else v
    return base


CSV_FIELDS = [
    "stage", "target_look", "group", "is_conservative_space",
    "wb_point_label", "wb_ab_signed", "wb_gm_signed",
    "style", "contrast", "saturation", "sharpness", "dro",
    "stability_obj", "p22b_weighted_obj",
    "de00_mean", "de00_median", "de00_sd", "de00_worst_scene", "worst_scene_id", "de00_p95_mean",
    "core_err_mean", "core_err_sd", "core_err_worst", "mae_u8_mean",
    "skin_de00_mean", "skin_de00_worst", "skin_signed_dh_deg_mean", "skin_abs_dh_deg_mean",
    "skin_signed_dc_mean", "skin_abs_dc_mean",
    "highlights_de00_mean", "neutrals_de00_mean",
    "foliage_de00_mean", "foliage_signed_dc_mean", "sky_de00_mean", "shadows_de00_mean",
    "hi_clip_sim_pct_mean", "hi_clip_excess_pct_mean", "hi_clip_excess_max_pct",
    "sh_clip_sim_pct_mean", "sh_clip_sim_pct_max", "sh_clip_excess_pct_mean", "sh_clip_excess_max_pct",
    "sh_detail_grad_ratio_mean",
    "s05_sky_de00", "s06_de00", "s06_shadow_dL_sim_minus_tgt", "s06_shadow_dL_sim_minus_stock",
    "s06_shadow_clip_pct", "s06_detail_grad_ratio",
    "selected_role",
]


def save_clean_png(rgb_float: np.ndarray, out_path: Path, icc_bytes: bytes) -> tuple[int, int]:
    """Save clean lossless RGB PNG with ZERO overlays/watermarks and embedded sRGB IEC61966-2.1 ICC."""
    u8 = np.clip(np.rint(rgb_float * 255.0), 0, 255).astype(np.uint8)
    im = Image.fromarray(u8, mode="RGB")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path, format="PNG", icc_profile=icc_bytes, compress_level=6)
    return im.size  # (w, h)


def select_diverse_top3(
    ranked_rows: list[tuple[CameraRecipe, dict[str, Any]]],
) -> list[tuple[str, str, CameraRecipe, dict[str, Any]]]:
    """Deterministically pick 3 diverse conservative candidates strictly from Tuning rankings.

    1) C1: Overall lowest Tuning stability_obj in conservative space.
    2) C2: Lowest Tuning stability_obj from a DIFFERENT Creative Style than C1.
    3) C3: If neither C1 nor C2 uses Portrait, pick best Portrait;
           else if neither C1 nor C2 uses DRO in {Off, Auto, Lv1}, pick best low-DRO;
           else pick best 3rd distinct Creative Style.
    """
    picked: list[tuple[str, str, CameraRecipe, dict[str, Any]]] = []
    used_keys: set[tuple[str, int, int, int, float, float, str]] = set()

    # C1
    r1, m1 = ranked_rows[0]
    picked.append(("c1", "Overall best conservative stability_obj", r1, m1))
    used_keys.add(recipe_key(r1))

    # C2: distinct style
    for r, m in ranked_rows:
        if recipe_key(r) in used_keys:
            continue
        if r.style != r1.style:
            picked.append(("c2", f"Best alternate-style ({r.style}) conservative", r, m))
            used_keys.add(recipe_key(r))
            break

    # C3: Portrait priority / Low-DRO safety / 3rd style
    used_styles = {p[2].style for p in picked}
    used_low_dro = any(p[2].dro in ("Off", "Auto", "Lv1") for p in picked)

    chosen_c3 = None
    c3_reason = ""
    if "Portrait" not in used_styles:
        for r, m in ranked_rows:
            if recipe_key(r) not in used_keys and r.style == "Portrait":
                chosen_c3 = (r, m)
                c3_reason = "Best Portrait-retained conservative (Sony baseline lineage)"
                break
    if chosen_c3 is None and not used_low_dro:
        for r, m in ranked_rows:
            if recipe_key(r) not in used_keys and r.dro in ("Off", "Auto", "Lv1"):
                chosen_c3 = (r, m)
                c3_reason = f"Best low-DRO ({r.dro}) conservative (shadow-lift / high-ISO safety)"
                break
    if chosen_c3 is None:
        for r, m in ranked_rows:
            if recipe_key(r) not in used_keys and r.style not in used_styles:
                chosen_c3 = (r, m)
                c3_reason = f"Best 3rd-style ({r.style}) conservative"
                break
    if chosen_c3 is None:
        for r, m in ranked_rows:
            if recipe_key(r) not in used_keys:
                chosen_c3 = (r, m)
                c3_reason = "Next-best conservative"
                break

    if chosen_c3 is not None:
        picked.append(("c3", c3_reason, chosen_c3[0], chosen_c3[1]))

    return picked


def main() -> int:
    t_start = time.perf_counter()
    print("=== PHASE 22E BRANCH 3: 10-POINT WB MATRIX & CONSERVATIVE STYLE SEARCH ===")
    print("Governance:", GOVERNANCE_STATE)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Verify canonical sRGB IEC61966-2.1 ICC profile
    srgb_icc_bytes, srgb_icc_desc = load_canonical_srgb_icc()
    print(f"ICC Profile OK: {srgb_icc_desc} ({len(srgb_icc_bytes)} bytes)")

    # 2. Verify frozen Dual Look engine (13/13 integrity)
    engine = HOANGDualLookEngine(repo_root=REPO_ROOT, verify_on_init=True)
    assert engine.freeze_status is not None and engine.freeze_status["ok"]
    print(f"Freeze integrity OK: {engine.freeze_status['verified_count']}/{engine.freeze_status['expected_count']}")

    # 3. Pre-run SHA-256 of all 8 OOC JPEGs (byte-level hash ONLY; ZERO Hold-out pixel reads!)
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    manifest_map = {s["scene_id"]: s for s in manifest["scenes"]}
    sha_pre: dict[str, str] = {}
    for sid in ALL_SCENE_IDS:
        p = OOC_DIR / f"P17B_{sid}_ooc.jpg"
        sha_pre[sid] = sha256_file(p)
        expected = manifest_map[sid]["ooc_sha256"].lower()
        assert sha_pre[sid] == expected, f"Manifest SHA mismatch for {sid}"
    ooc_dir_entries_pre = sorted(p.name for p in OOC_DIR.iterdir())
    print("OOC JPEG SHA-256 pre-run: 8/8 match manifest")

    # 4. Load TUNING SCENES ONLY (S01, S02, S03, S05, S06)
    print(f"Loading ONLY Tuning scenes {TUNING_IDS} at {SWEEP_LONG_EDGE}px (stride=2) for Stage 1 sweep...")
    tuning_160 = [nro.load_scene_bundle(engine, manifest_map[sid], SWEEP_LONG_EDGE) for sid in TUNING_IDS]
    assert all(sc.scene_id in TUNING_IDS and sc.scene_id not in HOLDOUT_IDS for sc in tuning_160)
    sanity = nro.run_simulator_sanity_checks(tuning_160[0])
    print("Simulator sanity checks PASS:", sanity)
    cache_160 = _prepare_sliced_cache(tuning_160, stride=2)

    print("Embedded MakerNote 0x2026 shot states (Tuning ONLY):")
    for sc in tuning_160:
        print(f"  {sc.scene_id} ({sc.manifest_id}): {sc.shot_recipe.short_str()} | auto_dro_est={sc.auto_dro_lv:.2f}")

    # -----------------------------------------------------------------------
    # STAGE 1: Exhaustive 10-WB x 5-Style x 4-Sat x 7-DRO x 4-Ctr Sweep (5,600 recipes)
    # -----------------------------------------------------------------------
    t_s1 = time.perf_counter()
    csv_rows: list[dict[str, Any]] = []
    s1_clear_cons: list[tuple[CameraRecipe, dict[str, Any]]] = []
    s1_fl_cons: list[tuple[CameraRecipe, dict[str, Any]]] = []
    s1_clear_ablat: list[tuple[CameraRecipe, dict[str, Any]]] = []
    s1_fl_ablat: list[tuple[CameraRecipe, dict[str, Any]]] = []

    # Stock as-shot reference (Stage 1)
    stock_bundles_160 = simulate_recipe_across_cache(cache_160, None)
    stock_c_160 = score_sim_against_target(stock_bundles_160, "clear")
    stock_f_160 = score_sim_against_target(stock_bundles_160, "fl")
    csv_rows.append(make_csv_row("sweep_160px_s2", "clear_v51_75pct", "stock_as_shot", None, stock_c_160))
    csv_rows.append(make_csv_row("sweep_160px_s2", "fl_100pct", "stock_as_shot", None, stock_f_160))

    # Inherited 4 baselines / 22B configs (Stage 1)
    inherited_160: dict[str, dict[str, dict[str, Any]]] = {"clear": {}, "fl": {}}
    for name, rec in INHERITED_CONFIGS.items():
        assert rec.is_legal_ilce7c_menu(), f"Illegal inherited recipe {name}: {rec}"
        sb = simulate_recipe_across_cache(cache_160, rec)
        mc = score_sim_against_target(sb, "clear")
        mf = score_sim_against_target(sb, "fl")
        inherited_160["clear"][name] = mc
        inherited_160["fl"][name] = mf
        csv_rows.append(make_csv_row("sweep_160px_s2", "clear_v51_75pct", "inherited_baseline_22b", rec, mc, name))
        csv_rows.append(make_csv_row("sweep_160px_s2", "fl_100pct", "inherited_baseline_22b", rec, mf, name))

    # Full 5,600-recipe sweep (4,000 conservative + 1,600 Lv4/Lv5 DRO ablation)
    total_grid = len(WB_MATRIX_10) * len(SEARCH_STYLES) * len(CONSERVATIVE_SAT) * len(ALL_DRO_SWEEP) * len(SEARCH_CONTRAST)
    print(f"\nStage 1: Running {total_grid} unique recipes (4000 conservative + 1600 Lv4/Lv5 ablation) across CLEAR & FL...")
    count = 0
    for wb_lbl, wab, wgm in WB_MATRIX_10:
        for st in SEARCH_STYLES:
            for sat in CONSERVATIVE_SAT:
                for dro in ALL_DRO_SWEEP:
                    is_cons_dro = dro in CONSERVATIVE_DRO
                    grp = "conservative_grid" if is_cons_dro else "dro_ablation_lv4_lv5"
                    for ctr in SEARCH_CONTRAST:
                        rec = CameraRecipe(st, ctr, sat, SWEEP_DEFAULT_SHARPNESS, wab, wgm, dro)
                        assert rec.is_legal_ilce7c_menu()
                        sb = simulate_recipe_across_cache(cache_160, rec)
                        mc = score_sim_against_target(sb, "clear")
                        mf = score_sim_against_target(sb, "fl")
                        csv_rows.append(make_csv_row("sweep_160px_s2", "clear_v51_75pct", grp, rec, mc))
                        csv_rows.append(make_csv_row("sweep_160px_s2", "fl_100pct", grp, rec, mf))
                        if is_cons_dro:
                            s1_clear_cons.append((rec, mc))
                            s1_fl_cons.append((rec, mf))
                        else:
                            s1_clear_ablat.append((rec, mc))
                            s1_fl_ablat.append((rec, mf))
                        count += 1
        print(f"  WB {wb_lbl:10s} done ({count}/{total_grid}, elapsed {time.perf_counter()-t_s1:.1f}s)", flush=True)

    s1_clear_cons.sort(key=lambda x: x[1]["stability_obj"])
    s1_fl_cons.sort(key=lambda x: x[1]["stability_obj"])
    s1_clear_ablat.sort(key=lambda x: x[1]["stability_obj"])
    s1_fl_ablat.sort(key=lambda x: x[1]["stability_obj"])

    print(f"\nStage 1 complete in {time.perf_counter()-t_s1:.1f}s ({count} recipes x 2 targets = {count*2} evals).")
    print("Stage 1 Top-5 Conservative CLEAR:")
    for r, m in s1_clear_cons[:5]:
        print(f"  stab={m['stability_obj']:.3f} dE={m['de00_mean']:.3f} worst={m['de00_worst_scene']:.3f}({m['worst_scene_id']}) skin={m['skin_de00_mean']} | {r.short_str()}")
    print("Stage 1 Top-5 Conservative FL:")
    for r, m in s1_fl_cons[:5]:
        print(f"  stab={m['stability_obj']:.3f} dE={m['de00_mean']:.3f} worst={m['de00_worst_scene']:.3f}({m['worst_scene_id']}) skin={m['skin_de00_mean']} | {r.short_str()}")

    # Stage 1 per-WB summary & per-Style summary & Conservative DRO vs Lv4/Lv5 ablation summary
    def summarize_by_wb(rows: list[tuple[CameraRecipe, dict[str, Any]]]) -> list[dict[str, Any]]:
        out = []
        for lbl, wab, wgm in WB_MATRIX_10:
            sub = [(r, m) for r, m in rows if abs(r.wb_ab - wab) < 1e-6 and abs(r.wb_gm - wgm) < 1e-6]
            best_r, best_m = min(sub, key=lambda x: x[1]["stability_obj"])
            out.append({
                "wb_point": lbl,
                "wb_ab": wab,
                "wb_gm": wgm,
                "best_stability_obj": best_m["stability_obj"],
                "best_de00_mean": best_m["de00_mean"],
                "best_de00_worst": best_m["de00_worst_scene"],
                "best_worst_scene": best_m["worst_scene_id"],
                "best_skin_de00": best_m["skin_de00_mean"],
                "best_recipe": best_r.short_str(),
            })
        return out

    def summarize_by_style(rows: list[tuple[CameraRecipe, dict[str, Any]]]) -> list[dict[str, Any]]:
        out = []
        for st in SEARCH_STYLES:
            sub = [(r, m) for r, m in rows if r.style == st]
            best_r, best_m = min(sub, key=lambda x: x[1]["stability_obj"])
            out.append({
                "style": st,
                "best_stability_obj": best_m["stability_obj"],
                "best_de00_mean": best_m["de00_mean"],
                "best_de00_worst": best_m["de00_worst_scene"],
                "best_worst_scene": best_m["worst_scene_id"],
                "best_skin_de00": best_m["skin_de00_mean"],
                "best_s06_sh_dL_tgt": best_m["s06_shadow_dL_sim_minus_tgt"],
                "best_recipe": best_r.short_str(),
            })
        return sorted(out, key=lambda x: x["best_stability_obj"])

    def summarize_by_dro(rows_all: list[tuple[CameraRecipe, dict[str, Any]]]) -> list[dict[str, Any]]:
        out = []
        for dro in ALL_DRO_SWEEP:
            sub = [(r, m) for r, m in rows_all if r.dro == dro]
            best_r, best_m = min(sub, key=lambda x: x[1]["stability_obj"])
            out.append({
                "dro": dro,
                "is_conservative": dro in CONSERVATIVE_DRO,
                "best_stability_obj": best_m["stability_obj"],
                "best_de00_mean": best_m["de00_mean"],
                "best_de00_worst": best_m["de00_worst_scene"],
                "best_sh_clip_max_pct": best_m["sh_clip_sim_pct_max"],
                "best_s06_de00": best_m["s06_de00"],
                "best_s06_sh_dL_stock": best_m["s06_shadow_dL_sim_minus_stock"],
                "best_s06_grad_ratio": best_m["s06_detail_grad_ratio"],
                "best_recipe": best_r.short_str(),
            })
        return out

    s1_summary = {
        "clear": {
            "by_wb_conservative": summarize_by_wb(s1_clear_cons),
            "by_style_conservative": summarize_by_style(s1_clear_cons),
            "by_dro_all": summarize_by_dro(s1_clear_cons + s1_clear_ablat),
        },
        "fl": {
            "by_wb_conservative": summarize_by_wb(s1_fl_cons),
            "by_style_conservative": summarize_by_style(s1_fl_cons),
            "by_dro_all": summarize_by_dro(s1_fl_cons + s1_fl_ablat),
        },
    }

    # -----------------------------------------------------------------------
    # STAGE 2: High-Resolution (900px, stride=1) Confirmation on TUNING ONLY
    # -----------------------------------------------------------------------
    print(f"\nStage 2: Loading ONLY Tuning scenes {TUNING_IDS} at {CONFIRM_LONG_EDGE}px (stride=1)...")
    t_s2 = time.perf_counter()
    tuning_900 = [nro.load_scene_bundle(engine, manifest_map[sid], CONFIRM_LONG_EDGE) for sid in TUNING_IDS]
    assert all(sc.scene_id in TUNING_IDS and sc.scene_id not in HOLDOUT_IDS for sc in tuning_900)
    cache_900 = _prepare_sliced_cache(tuning_900, stride=1)

    # Assemble deduplicated Stage 2 candidate pool
    pool_map: dict[tuple[str, int, int, int, float, float, str], CameraRecipe] = {}
    def _add_pool(rec: CameraRecipe) -> None:
        pool_map[recipe_key(rec)] = rec

    # Inherited 4 baselines / 22B configs
    for rec in INHERITED_CONFIGS.values():
        _add_pool(rec)

    # Top 4 overall conservative + best per style + best low-DRO + best Lv4/Lv5 ablation for CLEAR & FL
    for rows_cons, rows_ablat in ((s1_clear_cons, s1_clear_ablat), (s1_fl_cons, s1_fl_ablat)):
        for r, _ in rows_cons[:4]:
            _add_pool(r)
        for st in SEARCH_STYLES:
            best_st = min((x for x in rows_cons if x[0].style == st), key=lambda x: x[1]["stability_obj"])
            _add_pool(best_st[0])
        best_low = min((x for x in rows_cons if x[0].dro in ("Off", "Auto", "Lv1")), key=lambda x: x[1]["stability_obj"])
        _add_pool(best_low[0])
        _add_pool(rows_ablat[0][0])

    print(f"Stage 2 pool size: {len(pool_map)} unique recipes (evaluating both CLEAR & FL at 900px stride-1)...")
    s2_cache_metrics: dict[tuple[str, int, int, int, float, float, str], dict[str, dict[str, Any]]] = {}

    # Stock As-Shot at 900px
    stock_bundles_900 = simulate_recipe_across_cache(cache_900, None)
    stock_c_900 = score_sim_against_target(stock_bundles_900, "clear", include_per_scene=True)
    stock_f_900 = score_sim_against_target(stock_bundles_900, "fl", include_per_scene=True)
    csv_rows.append(make_csv_row("confirm_900px_s1", "clear_v51_75pct", "stock_as_shot", None, stock_c_900))
    csv_rows.append(make_csv_row("confirm_900px_s1", "fl_100pct", "stock_as_shot", None, stock_f_900))

    for idx, (rk, rec) in enumerate(pool_map.items(), start=1):
        sb = simulate_recipe_across_cache(cache_900, rec)
        mc = score_sim_against_target(sb, "clear", include_per_scene=True)
        mf = score_sim_against_target(sb, "fl", include_per_scene=True)
        s2_cache_metrics[rk] = {"clear": mc, "fl": mf}
        grp = (
            "inherited_baseline_22b"
            if rk in {recipe_key(v) for v in INHERITED_CONFIGS.values()}
            else ("conservative_grid" if is_conservative_recipe(rec) else "dro_ablation_lv4_lv5")
        )
        csv_rows.append(make_csv_row("confirm_900px_s1", "clear_v51_75pct", grp, rec, mc))
        csv_rows.append(make_csv_row("confirm_900px_s1", "fl_100pct", grp, rec, mf))
        if idx % 5 == 0 or idx == len(pool_map):
            print(f"  900px confirm {idx}/{len(pool_map)} done ({time.perf_counter()-t_s2:.1f}s)", flush=True)

    # Rank conservative pool strictly at 900px Tuning
    cons_pool_recs = [r for r in pool_map.values() if is_conservative_recipe(r)]
    s2_clear_cons_ranked = sorted(
        [(r, s2_cache_metrics[recipe_key(r)]["clear"]) for r in cons_pool_recs],
        key=lambda x: x[1]["stability_obj"],
    )
    s2_fl_cons_ranked = sorted(
        [(r, s2_cache_metrics[recipe_key(r)]["fl"]) for r in cons_pool_recs],
        key=lambda x: x[1]["stability_obj"],
    )

    # Select diverse Top 3 conservative base candidates per look
    clear_base_picks = select_diverse_top3(s2_clear_cons_ranked)
    fl_base_picks = select_diverse_top3(s2_fl_cons_ranked)

    # Stage 2b: Sharpness {-2, -1, 0} sweep on each of the 3 picked conservative recipes per look (900px)
    print("\nStage 2b: Running Sharpness {-2, -1, 0} sweep at 900px on selected Top-3 CLEAR & Top-3 FL...")
    sharp_results: dict[str, dict[str, list[dict[str, Any]]]] = {"clear": {}, "fl": {}}

    def refine_sharpness(
        picks: list[tuple[str, str, CameraRecipe, dict[str, Any]]],
        tkey: str,
        tlbl: str,
    ) -> list[dict[str, Any]]:
        locked: list[dict[str, Any]] = []
        for slot, reason, base_rec, _ in picks:
            best_rec = base_rec
            best_m = s2_cache_metrics[recipe_key(base_rec)][tkey]
            trials: list[dict[str, Any]] = []
            for shp in SEARCH_SHARPNESS:
                r_try = CameraRecipe(
                    base_rec.style, base_rec.contrast, base_rec.saturation, shp,
                    base_rec.wb_ab, base_rec.wb_gm, base_rec.dro,
                )
                assert r_try.is_legal_ilce7c_menu() and is_conservative_recipe(r_try)
                rk = recipe_key(r_try)
                if rk not in s2_cache_metrics:
                    sb = simulate_recipe_across_cache(cache_900, r_try)
                    s2_cache_metrics[rk] = {
                        "clear": score_sim_against_target(sb, "clear", include_per_scene=True),
                        "fl": score_sim_against_target(sb, "fl", include_per_scene=True),
                    }
                m_try = s2_cache_metrics[rk][tkey]
                trials.append({
                    "sharpness": shp,
                    "stability_obj": m_try["stability_obj"],
                    "de00_mean": m_try["de00_mean"],
                    "de00_worst_scene": m_try["de00_worst_scene"],
                    "skin_de00_mean": m_try["skin_de00_mean"],
                    "sh_detail_grad_ratio_mean": m_try["sh_detail_grad_ratio_mean"],
                })
                csv_rows.append(make_csv_row(
                    "sharpness_900px_s1", tlbl, "conservative_grid", r_try, m_try,
                    f"{tkey.upper()}_22E_{slot.upper()}_SH{shp:+d}",
                ))
                if m_try["stability_obj"] < best_m["stability_obj"]:
                    best_rec = r_try
                    best_m = m_try
            sharp_results[tkey][slot] = trials
            locked.append({
                "slot": slot,
                "role_name": f"{tkey}_22e_{slot}",
                "label": f"HOANG {'CLEAR EVERYDAY' if tkey == 'clear' else 'FL STORYTELLING'} 22E-{slot.upper()} ({EVIDENCE_TIER})",
                "evidence_tier": EVIDENCE_TIER,
                "selection_reason": reason,
                "recipe": best_rec,
                "recipe_dict": best_rec.to_dict(),
                "tuning_900px": best_m,
                "sharpness_trials_900px": trials,
            })
        return locked

    clear_locked = refine_sharpness(clear_base_picks, "clear", "clear_v51_75pct")
    fl_locked = refine_sharpness(fl_base_picks, "fl", "fl_100pct")

    # Lock timestamp — ZERO Hold-out pixels have been opened prior to this line!
    lock_timestamp_utc = datetime.now(timezone.utc).isoformat()
    print(f"\n=== CANDIDATES LOCKED (STRICTLY TUNING-ONLY) AT {lock_timestamp_utc} ===")
    for item in clear_locked:
        m = item["tuning_900px"]
        print(f"  [{item['role_name']:12s}] {item['recipe'].short_str()} | stab={m['stability_obj']:.3f} dE={m['de00_mean']:.3f} worst={m['de00_worst_scene']:.3f}({m['worst_scene_id']}) skin={m['skin_de00_mean']}")
    for item in fl_locked:
        m = item["tuning_900px"]
        print(f"  [{item['role_name']:12s}] {item['recipe'].short_str()} | stab={m['stability_obj']:.3f} dE={m['de00_mean']:.3f} worst={m['de00_worst_scene']:.3f}({m['worst_scene_id']}) skin={m['skin_de00_mean']}")

    # Tag locked roles in CSV rows for traceability
    locked_role_lookup: dict[tuple[str, tuple[str, int, int, int, float, float, str]], str] = {}
    for item in clear_locked:
        locked_role_lookup[("clear_v51_75pct", recipe_key(item["recipe"]))] = item["role_name"].upper()
    for item in fl_locked:
        locked_role_lookup[("fl_100pct", recipe_key(item["recipe"]))] = item["role_name"].upper()
    for row in csv_rows:
        if row["stage"] in ("confirm_900px_s1", "sharpness_900px_s1") and row["style"] != "AS_SHOT":
            rk = (
                row["style"], int(row["contrast"]), int(row["saturation"]), int(row["sharpness"]),
                float(row["wb_ab_signed"]), float(row["wb_gm_signed"]), row["dro"],
            )
            tag = locked_role_lookup.get((row["target_look"], rk))
            if tag and not row["selected_role"]:
                row["selected_role"] = tag

    # Write wb_style_matrix_tuning.csv
    csv_path = OUT_DIR / "wb_style_matrix_tuning.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        w.writeheader()
        w.writerows(csv_rows)
    print(f"\nWrote {csv_path} ({len(csv_rows)} rows)")

    # Collect high-res inherited & ablation summaries for JSON/Report
    inherited_900 = {
        "stock_as_shot": {"clear": stock_c_900, "fl": stock_f_900},
    }
    for name, rec in INHERITED_CONFIGS.items():
        rk = recipe_key(rec)
        inherited_900[name] = {
            "recipe": rec.to_dict(),
            "clear": s2_cache_metrics[rk]["clear"],
            "fl": s2_cache_metrics[rk]["fl"],
        }

    # Best conservative vs best aggressive Lv4/Lv5 at 900px (Tuning ONLY)
    ablat_900 = {"clear": {}, "fl": {}}
    for tkey, s1_ablat in (("clear", s1_clear_ablat), ("fl", s1_fl_ablat)):
        ar = s1_ablat[0][0]
        ablat_900[tkey] = {
            "recipe": ar.to_dict(),
            "metrics": s2_cache_metrics[recipe_key(ar)][tkey],
        }

    # -----------------------------------------------------------------------
    # STAGE 3: Clean 1200px Evaluation Renders (ALL 8 SCENES, ZERO OVERLAYS,
    #          sRGB IEC61966-2.1 ICC EMBEDDED, ZERO HOLD-OUT SCORING!)
    # -----------------------------------------------------------------------
    print(f"\nStage 3: Rendering clean {RENDER_LONG_EDGE}px PNGs (ZERO watermarks, sRGB IEC61966-2.1) for S01-S08...")
    t_s3 = time.perf_counter()

    # Exact render role list
    render_roles: list[tuple[str, str, CameraRecipe | None]] = [
        ("stock_ooc", "stock", None),
        ("baseline_william", "native", INHERITED_CONFIGS["baseline_william"]),
        ("target_clear_v51", "target_clear", None),
        ("target_fl_100", "target_fl", None),
        ("clear_22b", "native", INHERITED_CONFIGS["clear_22b"]),
        ("fl_22b", "native", INHERITED_CONFIGS["fl_22b"]),
    ]
    for item in clear_locked:
        render_roles.append((item["role_name"], "native", item["recipe"]))
    for item in fl_locked:
        render_roles.append((item["role_name"], "native", item["recipe"]))

    render_manifest: list[dict[str, Any]] = []
    # Process one scene at a time to keep RAM lean — ZERO ΔE00 / scoring computed!
    for sid in ALL_SCENE_IDS:
        p = OOC_DIR / f"P17B_{sid}_ooc.jpg"
        ms = manifest_map[sid]
        shot_meta = nro.extract_shot_metadata(p, ms)
        shot_rec = CameraRecipe(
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
            im.thumbnail((RENDER_LONG_EDGE, RENDER_LONG_EDGE), Image.Resampling.LANCZOS)
            ooc_f32 = np.asarray(im, dtype=np.float32) / 255.0
        ooc = ooc_f32.astype(np.float64)
        auto_dro_lv = nro.estimate_dro_auto_level(ooc)
        blur_env, sharp_hf = nro._compute_blur_and_hf(ooc)

        for role_name, kind, rec in render_roles:
            if kind == "stock":
                out_rgb = ooc
            elif kind == "target_clear":
                out_rgb = engine.apply_to_array(ooc_f32, "clear_v5", strength=CLEAR_STRENGTH, domain="jpeg").astype(np.float64)
            elif kind == "target_fl":
                out_rgb = engine.apply_to_array(ooc_f32, "fl_v5", strength=FL_STRENGTH, domain="jpeg").astype(np.float64)
            else:
                assert rec is not None
                out_rgb = nro.simulate_native_relative(
                    ooc, shot_rec, rec,
                    auto_dro_lv=auto_dro_lv, blur_env=blur_env, sharp_hf=sharp_hf,
                )

            out_path = RENDERS_DIR / f"{sid}_{role_name}.png"
            w, h = save_clean_png(out_rgb, out_path, srgb_icc_bytes)
            render_manifest.append({
                "scene_id": sid,
                "split": "tuning" if sid in TUNING_IDS else "holdout",
                "role": role_name,
                "rel_path": f"renders_22e/{out_path.name}",
                "abs_path": str(out_path),
                "width": w,
                "height": h,
                "long_edge": max(w, h),
            })
        print(f"  Rendered {sid} ({len(render_roles)} clean PNGs, {ooc.shape[1]}x{ooc.shape[0]})", flush=True)

    # Automated verification of every saved PNG (dimensions, mode, ICC, byte size, SHA-256)
    print(f"Verifying {len(render_manifest)} rendered PNGs (dims >= 900px, RGB, sRGB IEC61966-2.1 ICC)...")
    for entry in render_manifest:
        fp = Path(entry["abs_path"])
        assert fp.is_file() and fp.stat().st_size > 0, f"Missing/empty render: {fp}"
        with Image.open(fp) as chk:
            assert chk.mode == "RGB", f"Expected RGB mode in {fp}, got {chk.mode}"
            cw, ch = chk.size
            assert (cw, ch) == (entry["width"], entry["height"]), f"Dim mismatch in {fp}"
            assert max(cw, ch) >= 900 and max(cw, ch) == RENDER_LONG_EDGE, f"Long edge fail in {fp}: {(cw, ch)}"
            icc_raw = chk.info.get("icc_profile")
            assert icc_raw is not None and len(icc_raw) == len(srgb_icc_bytes), f"Missing ICC in {fp}"
            desc = _validate_icc_profile(icc_raw)
            assert "61966" in desc, f"Wrong ICC in {fp}: {desc}"
        entry["icc_description"] = desc
        entry["icc_bytes_len"] = len(icc_raw)
        entry["file_bytes"] = fp.stat().st_size
        entry["sha256"] = sha256_file(fp)
    print(f"Stage 3 complete in {time.perf_counter()-t_s3:.1f}s: {len(render_manifest)}/{len(render_manifest)} clean PNGs verified.")

    # 4. Post-run SHA-256 verification of all 8 source OOC JPEGs & zero sidecars
    sha_post: dict[str, str] = {}
    for sid in ALL_SCENE_IDS:
        p = OOC_DIR / f"P17B_{sid}_ooc.jpg"
        sha_post[sid] = sha256_file(p)
        assert sha_post[sid] == sha_pre[sid], f"FATAL: OOC JPEG modified: {sid}"
    ooc_dir_entries_post = sorted(p.name for p in OOC_DIR.iterdir())
    assert ooc_dir_entries_post == ooc_dir_entries_pre, "FATAL: Sidecar/file changed inside OOC_DIR!"
    print("Source OOC JPEG SHA-256 post-run: 8/8 IDENTICAL, 0 sidecars created.")

    # 5. Write phase22e_candidates.json
    clear_locked_json = [
        {k: v for k, v in item.items() if k != "recipe"}
        for item in clear_locked
    ]
    fl_locked_json = [
        {k: v for k, v in item.items() if k != "recipe"}
        for item in fl_locked
    ]

    tuning_shot_states = [
        {
            "scene_id": sc.scene_id,
            "manifest_id": sc.manifest_id,
            "label": sc.label,
            "shot_recipe": sc.shot_recipe.to_dict(),
            "wb_source": sc.shot_meta["wb_source"],
            "exif_wb_shift_2026_raw": sc.shot_meta["exif_wb_shift_2026_raw"],
            "estimated_dro_auto_level": round(sc.auto_dro_lv, 3),
        }
        for sc in tuning_160
    ]

    payload = {
        "schema_version": "phase22e-conservative-candidates/1.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "candidates_locked_at_utc": lock_timestamp_utc,
        "evidence_tier": EVIDENCE_TIER,
        "status": "CANDIDATE — LEVEL B",
        "governance": {
            **GOVERNANCE_STATE,
            "freeze_verified_count": engine.freeze_status["verified_count"],
            "freeze_expected_count": engine.freeze_status["expected_count"],
            "holdout_leakage_during_search": False,
            "holdout_metrics_computed_or_printed": False,
            "git_writes": 0,
            "ooc_sidecars_created": 0,
            "all_8_ooc_sha256_unchanged": True,
        },
        "source_ooc_integrity": {
            sid: {"sha256_pre": sha_pre[sid], "sha256_post": sha_post[sid], "unchanged": True}
            for sid in ALL_SCENE_IDS
        },
        "dataset_split": {
            "tuning_ids": list(TUNING_IDS),
            "holdout_ids_unseen_during_search": list(HOLDOUT_IDS),
            "tuning_shot_states_makernote_0x2026": tuning_shot_states,
        },
        "search_space": {
            "wb_matrix_10_legal": [
                {"label": lbl, "wb_ab_signed": wab, "wb_gm_signed": wgm}
                for lbl, wab, wgm in WB_MATRIX_10
            ],
            "styles": list(SEARCH_STYLES),
            "conservative_saturation": list(CONSERVATIVE_SAT),
            "conservative_dro": list(CONSERVATIVE_DRO),
            "ablation_aggressive_dro": list(AGGRESSIVE_DRO_ABLATION),
            "contrast": list(SEARCH_CONTRAST),
            "sharpness": list(SEARCH_SHARPNESS),
            "stage1_sweep_long_edge_px": SWEEP_LONG_EDGE,
            "stage1_unique_recipes": count,
            "stage1_conservative_recipes": len(s1_clear_cons),
            "stage1_dro_ablation_recipes": len(s1_clear_ablat),
            "stage2_confirm_long_edge_px": CONFIRM_LONG_EDGE,
            "stage2_unique_recipes_confirmed": len(s2_cache_metrics),
        },
        "objective_definition": {
            "direction": "lower_is_better",
            "units": "dE00_equivalent",
            "per_scene_core_err_weights": {
                "overall_de00": 0.25,
                "skin": 0.35,
                "highlights": 0.15,
                "shadows": 0.10,
                "foliage": 0.10,
                "sky": 0.05,
            },
            "stability_obj_formula": (
                "0.50*mean_core + 0.25*worst_core + 0.15*mean_de + 0.10*worst_de "
                "+ 0.35*sd_core + 0.25*mean_hi_exc + 0.15*max_hi_exc "
                "+ 0.25*mean_sh_exc + 0.15*max_sh_exc "
                "+ 0.25*max(0, foliage_dC_mean - 2.0) + 0.15*max(0, skin_abs_dh_mean - 6.0)"
            ),
            "caveat": "Model is Level B offline simulation of Sony ILCE-7C BIONZ X controls; dynamic AWB is UNVERIFIED (REAL CAMERA REQUIRED).",
        },
        "simulator_sanity_checks": sanity,
        "targets": {
            "clear": {
                "name": "HOANG CLEAR v5.1 / v5 Commercial (JPEG Engine 75%)",
                "strength": CLEAR_STRENGTH,
                "lut_rel_path": "lut/CLEAR/jpeg_first_05/HOANG_CLEAR_v5_Commercial_JPEG_33.cube",
            },
            "fl": {
                "name": "HOANG FL-inspired v5 Soft Film (JPEG Engine 100%)",
                "strength": FL_STRENGTH,
                "lut_rel_path": "lut/FL_INSPIRED/v5_candidates/HOANG_FL_v5_SoftFilm_JPEG_33.cube",
            },
        },
        "stage1_sweep_summaries_tuning_160px": s1_summary,
        "tuning_900px_inherited_and_baselines": inherited_900,
        "tuning_900px_best_dro_lv4_lv5_ablation": ablat_900,
        "locked_candidates": {
            "hoang_clear_everyday_22e": clear_locked_json,
            "hoang_fl_storytelling_22e": fl_locked_json,
        },
        "render_manifest": {
            "directory": "renders_22e",
            "total_files": len(render_manifest),
            "scenes": list(ALL_SCENE_IDS),
            "roles": [r[0] for r in render_roles],
            "long_edge_px": RENDER_LONG_EDGE,
            "format": "PNG (lossless RGB, zero text/watermarks)",
            "icc_profile": srgb_icc_desc,
            "icc_source": str(SRGB_ICC_PATH),
            "icc_bytes_len": len(srgb_icc_bytes),
            "files": render_manifest,
        },
        "elapsed_sec": round(time.perf_counter() - t_start, 2),
    }

    json_path = OUT_DIR / "phase22e_candidates.json"
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {json_path}")

    # 6. Print crisp Tuning-ONLY final comparison
    print("\n=== FINAL TUNING-ONLY COMPARISON (900px stride-1, S01/S02/S03/S05/S06) ===")
    for tkey, locked_list in (("clear", clear_locked), ("fl", fl_locked)):
        print(f"\n--- Target: {tkey.upper()} ---")
        for bname in ("stock_as_shot", "baseline_william", "clear_22b", "fl_22b", "fl_aux_22b"):
            m = inherited_900[bname][tkey]
            print(
                f"  {bname:18s} | stab={m['stability_obj']:.3f} dE={m['de00_mean']:.3f} "
                f"worst={m['de00_worst_scene']:.3f}({m['worst_scene_id']}) skin={m['skin_de00_mean']} "
                f"hi_exc_max={m['hi_clip_excess_max_pct']:.2f}% sh_max={m['sh_clip_sim_pct_max']:.2f}%"
            )
        ab = ablat_900[tkey]
        m = ab["metrics"]
        print(
            f"  {'ablat_best_lv45':18s} | stab={m['stability_obj']:.3f} dE={m['de00_mean']:.3f} "
            f"worst={m['de00_worst_scene']:.3f}({m['worst_scene_id']}) skin={m['skin_de00_mean']} "
            f"hi_exc_max={m['hi_clip_excess_max_pct']:.2f}% sh_max={m['sh_clip_sim_pct_max']:.2f}% | "
            f"{ab['recipe']['creative_style']} C{ab['recipe']['contrast']:+d} S{ab['recipe']['saturation']:+d} "
            f"Sh{ab['recipe']['sharpness']:+d} {ab['recipe']['wb_shift_label']} DRO:{ab['recipe']['dro']}"
        )
        for item in locked_list:
            m = item["tuning_900px"]
            print(
                f"  {item['role_name']:18s} | stab={m['stability_obj']:.3f} dE={m['de00_mean']:.3f} "
                f"worst={m['de00_worst_scene']:.3f}({m['worst_scene_id']}) skin={m['skin_de00_mean']} "
                f"hi_exc_max={m['hi_clip_excess_max_pct']:.2f}% sh_max={m['sh_clip_sim_pct_max']:.2f}% | "
                f"{item['recipe'].short_str()}"
            )

    print(f"\nDONE in {time.perf_counter()-t_start:.1f}s.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
