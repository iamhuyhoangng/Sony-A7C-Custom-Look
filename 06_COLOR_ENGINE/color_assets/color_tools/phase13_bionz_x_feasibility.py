"""Phase 13 — BIONZ X (a7c_203) Hardware-Limit Feasibility Simulation on Phase 12 JPEG-First LUTs.

EXPERIMENTAL — A7C FW 2.03 HARDWARE-LIMIT SIMULATION ONLY — NOT COMPATIBLE WITH FW 2.00.
REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0.

Reuses the exact compiled Phase 6-7 Rust `bionz-cli.exe cube-smod` (`bionz-fit` + `bionz_core::oracle`)
and verified Python oracle port (`tools/phase9_color_science.py`) without modifying any Phase 1-12 LUTs,
XMPs, firmware patches, or creating/retaining any `.mod` deployment binaries.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
WORK_ROOT = REPO_ROOT.parents[1] / "work"
DATASET_DIR = WORK_ROOT / "phase11-dataset"
REVIEW_DIR = WORK_ROOT / "REVIEW_PHASE13_BIONZ_X"

SIMULATION_BANNER = (
    "EXPERIMENTAL — A7C FW 2.03 HARDWARE-LIMIT SIMULATION ONLY — NOT COMPATIBLE WITH FW 2.00"
)
DEPLOYMENT_GUARD = "REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.phase9_color_science import (  # noqa: E402
    A6400_PROFILE_JSON,
    BIONZ_CLI,
    apply_bionz_oracle_np,
    apply_cube_trilinear_np,
    ciede2000_np,
    linear_srgb_to_oklab_np,
    load_cube_array,
    load_oracle_profile,
    measure_neutral_ramp,
    measure_sky_gradient_banding,
    srgb_to_cielab_np,
    srgb_to_linear_np,
)
from tools.phase11_color_engine import (  # noqa: E402
    _apply_lut_fast_f32,
    _find_smart_crop_box,
    _load_png_float,
    audit_lut_smoothness,
)
from tools.phase11_raw_pipeline import PHASE11_SCENES  # noqa: E402

PRIMARY_CANDIDATES: tuple[dict[str, str], ...] = (
    {
        "slug": "CLEAR_v5_Commercial",
        "label": "HOANG CLEAR v5 Commercial",
        "mod_name": "HOANG CLEAR v5 Comm",
        "cube_rel": "lut/CLEAR/jpeg_first_05/HOANG_CLEAR_v5_Commercial_JPEG_33.cube",
        "family": "CLEAR",
        "phase": "Phase 12 JPEG-First",
    },
    {
        "slug": "FL_v4_Balanced",
        "label": "HOANG FL-inspired v4 Balanced",
        "mod_name": "HOANG FL v4 Bal",
        "cube_rel": "lut/FL_INSPIRED/jpeg_first_04/HOANG_FL_inspired_v4_Balanced_JPEG_33.cube",
        "family": "FL_INSPIRED",
        "phase": "Phase 12 JPEG-First",
    },
    {
        "slug": "FL_v4_Signature",
        "label": "HOANG FL-inspired v4 Signature",
        "mod_name": "HOANG FL v4 Sig",
        "cube_rel": "lut/FL_INSPIRED/jpeg_first_04/HOANG_FL_inspired_v4_Signature_JPEG_33.cube",
        "family": "FL_INSPIRED",
        "phase": "Phase 12 JPEG-First",
    },
)

REFERENCE_PHASE9_CANDIDATES: tuple[dict[str, str], ...] = (
    {
        "slug": "REF_Phase9_CLEAR_03",
        "label": "Phase 9 Ref: HOANG CLEAR study 03",
        "mod_name": "HOANG CLEAR 03 REF",
        "cube_rel": "lut/CLEAR/HOANG_CLEAR_study_03_sRGB_33.cube",
        "family": "CLEAR",
        "phase": "Phase 9 (BIONZ-X Throttled Ref)",
    },
    {
        "slug": "REF_Phase9_FL_02",
        "label": "Phase 9 Ref: HOANG FL-inspired study 02",
        "mod_name": "HOANG FL 02 REF",
        "cube_rel": "lut/FL_INSPIRED/HOANG_FL_inspired_study_02_sRGB_33.cube",
        "family": "FL_INSPIRED",
        "phase": "Phase 9 (BIONZ-X Throttled Ref)",
    },
)

KEY_VISUAL_SCENE_IDS: tuple[str, ...] = (
    "S01_Portrait_Pine_V85",
    "S02_Backlit_Portrait_V85",
    "S03_Waterfall_Foliage_T2875",
    "S04_CloudSea_BlueSky_T2875",
    "S06_WhiteDress_Grass_T2875",
    "S07_HarshSun_SkyFlowers_T2875",
    "S08_FlowerGarden_LaceDress_V85",
    "S09_EthnicCostume_Bamboo_T2875",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _stats(arr: np.ndarray) -> dict[str, Any]:
    a = np.asarray(arr, dtype=np.float64)
    if a.size == 0:
        return {"n": 0, "mean": None, "median": None, "p95": None, "p99": None, "max": None}
    return {
        "n": int(a.size),
        "mean": round(float(np.mean(a)), 4),
        "median": round(float(np.median(a)), 4),
        "p95": round(float(np.percentile(a, 95)), 4),
        "p99": round(float(np.percentile(a, 99)), 4),
        "max": round(float(np.max(a)), 4),
    }


def _signed_hue_diff_deg(h_new: np.ndarray, h_old: np.ndarray) -> np.ndarray:
    """Signed circular hue difference (h_new - h_old) in [-180, 180] degrees."""
    return ((h_new - h_old + 180.0) % 360.0) - 180.0


def run_bionz_fit_simulation_no_mod(
    cube_path: Path,
    mod_name: str,
    tables_out_path: Path,
    profile: dict[str, Any],
) -> dict[str, Any]:
    """Run upstream `bionz-cli.exe cube-smod --target a7c_203` for hardware-limit simulation only.

    Writes the required `--out` path strictly into an OS temp directory and immediately deletes it
    so ZERO `.mod` deployment binaries are created or retained.
    """
    if not BIONZ_CLI.exists():
        raise FileNotFoundError(f"Missing compiled bionz-cli.exe at {BIONZ_CLI}")

    tables_out_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="phase13_bionz_sim_") as tmpdir:
        tmp_mod = Path(tmpdir) / "discarded_sim_only.mod"
        tmp_tables = Path(tmpdir) / "raw_tables.json"
        cmd = [
            str(BIONZ_CLI),
            "cube-smod",
            "--cube",
            str(cube_path),
            "--target",
            "a7c_203",
            "--name",
            mod_name,
            "--out",
            str(tmp_mod),
            "--tables-json",
            str(tmp_tables),
        ]
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            check=True,
        )
        raw_data = json.loads(tmp_tables.read_text(encoding="utf-8"))
        # Explicitly unlink temporary .mod before leaving context
        if tmp_mod.exists():
            tmp_mod.unlink()

    # Strip any SMOD binary metadata; keep only hardware-limit simulation report & oracle tables
    sim_doc: dict[str, Any] = {
        "simulation_banner": SIMULATION_BANNER,
        "deployment_status": DEPLOYMENT_GUARD,
        "isp_sync_gate": 0,
        "mod_binary_discarded": True,
        "target": raw_data["target"],
        "target_label": raw_data["target_label"],
        "cube": str(cube_path),
        "cube_sha256": raw_data["cube_sha256"],
        "cube_size": raw_data["cube_size"],
        "cube_title": raw_data["cube_title"],
        "fit_report_rust_9x9x9": raw_data["fit_report"],
        "oracle_preset": raw_data["oracle_preset"],
        "cli_stdout": res.stdout.strip(),
    }

    # Verify bit-accurate parity between Rust bionz_core::oracle and Python vectorized port on 9^3 lattice
    size, tbl = load_cube_array(cube_path)
    vals9 = np.linspace(0.0, 1.0, 9, dtype=np.float64)
    bb9, gg9, rr9 = np.meshgrid(vals9, vals9, vals9, indexing="ij")
    u9 = np.stack([rr9, gg9, bb9], axis=-1).reshape(-1, 3)
    ref9 = apply_cube_trilinear_np(u9, size, tbl)
    fit9 = apply_bionz_oracle_np(u9, sim_doc["oracle_preset"], profile)
    de9 = ciede2000_np(srgb_to_cielab_np(ref9), srgb_to_cielab_np(fit9))
    py_mean9 = float(np.mean(de9))
    rust_mean9 = float(raw_data["fit_report"]["mean_de00"])
    parity_diff = abs(py_mean9 - rust_mean9)
    if parity_diff > 1e-4:
        raise RuntimeError(
            f"Oracle parity mismatch for {cube_path.name}: py={py_mean9:.7f} vs rust={rust_mean9:.7f}"
        )
    sim_doc["oracle_parity_check"] = {
        "rust_9x9x9_mean_de00": round(rust_mean9, 7),
        "python_9x9x9_mean_de00": round(py_mean9, 7),
        "abs_diff": round(parity_diff, 9),
        "verified_match": True,
    }

    tables_out_path.write_text(json.dumps(sim_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return sim_doc


def _apply_stage1_gamma_only(
    rgb: np.ndarray, oracle_preset: dict[str, Any], profile: dict[str, Any]
) -> np.ndarray:
    pts = np.clip(np.asarray(rgb, dtype=np.float64), 0.0, 1.0).reshape(-1, 3)
    gamma = np.asarray(oracle_preset["gamma"], dtype=np.int64)
    gamma_size = int(profile["gamma_size"])
    gamma_max_val = int(profile["gamma_max_val"])
    quant = 1 << 16
    pos = pts * float(gamma_size - 1)
    i0 = np.minimum(np.floor(pos).astype(np.int64), gamma_size - 2)
    frac = np.rint((pos - i0) * float(quant)).astype(np.int64)
    g_codes = (gamma[i0] * (quant - frac) + gamma[i0 + 1] * frac + (quant // 2)) // quant
    return np.clip(g_codes.astype(np.float64) / float(gamma_max_val), 0.0, 1.0).reshape(rgb.shape)


def _apply_stage12_gamma_ccm(
    rgb: np.ndarray, oracle_preset: dict[str, Any], profile: dict[str, Any]
) -> np.ndarray:
    pts = np.clip(np.asarray(rgb, dtype=np.float64), 0.0, 1.0).reshape(-1, 3)
    gamma = np.asarray(oracle_preset["gamma"], dtype=np.int64)
    matrix = np.asarray(oracle_preset["matrix"], dtype=np.int64).reshape(3, 3)
    gamma_size = int(profile["gamma_size"])
    gamma_max_val = int(profile["gamma_max_val"])
    matrix_q = int(profile["matrix_q"])
    quant = 1 << 16
    pos = pts * float(gamma_size - 1)
    i0 = np.minimum(np.floor(pos).astype(np.int64), gamma_size - 2)
    frac = np.rint((pos - i0) * float(quant)).astype(np.int64)
    g_codes = (gamma[i0] * (quant - frac) + gamma[i0 + 1] * frac + (quant // 2)) // quant
    acc = g_codes @ matrix.T
    m_codes = np.clip((acc + (matrix_q // 2)) // matrix_q, 0, gamma_max_val)
    return (m_codes.astype(np.float64) / float(gamma_max_val)).reshape(rgb.shape)


def analyze_lattice_and_hardware(
    cube_path: Path,
    sim_doc: dict[str, Any],
    profile: dict[str, Any],
) -> dict[str, Any]:
    """Full 33^3 lattice fit analysis, hardware block decomposition residuals, and artifact checks."""
    size, tbl_bgr = load_cube_array(cube_path)
    oracle_preset = sim_doc["oracle_preset"]

    vals = np.linspace(0.0, 1.0, size, dtype=np.float64)
    bb, gg, rr = np.meshgrid(vals, vals, vals, indexing="ij")
    u33 = np.stack([rr, gg, bb], axis=-1).reshape(-1, 3)

    ideal_rgb = tbl_bgr.reshape(-1, 3)
    s1_rgb = _apply_stage1_gamma_only(u33, oracle_preset, profile)
    s12_rgb = _apply_stage12_gamma_ccm(u33, oracle_preset, profile)
    sim_rgb = apply_bionz_oracle_np(u33, oracle_preset, profile)

    lab_u = srgb_to_cielab_np(u33)
    lab_ideal = srgb_to_cielab_np(ideal_rgb)
    lab_s1 = srgb_to_cielab_np(s1_rgb)
    lab_s12 = srgb_to_cielab_np(s12_rgb)
    lab_sim = srgb_to_cielab_np(sim_rgb)

    de_full = ciede2000_np(lab_ideal, lab_sim)
    de_s1 = ciede2000_np(lab_ideal, lab_s1)
    de_s12 = ciede2000_np(lab_ideal, lab_s12)
    de_orig_ideal = ciede2000_np(lab_u, lab_ideal)
    de_orig_sim = ciede2000_np(lab_u, lab_sim)

    c_u = np.hypot(lab_u[:, 1], lab_u[:, 2])
    l_u = lab_u[:, 0]

    # Sub-region masks on 33^3 lattice
    m_low_mid_c = c_u < 35.0
    m_high_c = c_u >= 55.0
    m_shadow = l_u < 25.0
    m_mid = (l_u >= 25.0) & (l_u <= 75.0)
    m_high = l_u > 75.0

    # Worst-error lattice sample coordinates (to pinpoint exact gamut failure zones)
    worst_idx = np.argsort(de_full)[-10:][::-1]
    worst_samples = []
    for idx in worst_idx:
        worst_samples.append(
            {
                "in_rgb": [round(float(v), 3) for v in u33[idx]],
                "ideal_rgb": [round(float(v), 3) for v in ideal_rgb[idx]],
                "sim_rgb": [round(float(v), 3) for v in sim_rgb[idx]],
                "in_L_C": [round(float(l_u[idx]), 1), round(float(c_u[idx]), 1)],
                "de00": round(float(de_full[idx]), 3),
            }
        )

    # Neutral axis 256-step analysis (split-toning + monotonicity + banding)
    ramp = np.repeat(np.arange(256, dtype=np.float64)[:, None] / 255.0, 3, axis=1)
    ideal_ramp = apply_cube_trilinear_np(ramp, size, tbl_bgr)
    sim_ramp = apply_bionz_oracle_np(ramp, oracle_preset, profile)
    lab_id_r = srgb_to_cielab_np(ideal_ramp)
    lab_sm_r = srgb_to_cielab_np(sim_ramp)
    de_ramp = ciede2000_np(lab_id_r, lab_sm_r)
    c_id_r = np.hypot(lab_id_r[:, 1], lab_id_r[:, 2])
    c_sm_r = np.hypot(lab_sm_r[:, 1], lab_sm_r[:, 2])

    m_r_sh = (lab_id_r[:, 0] >= 8.0) & (lab_id_r[:, 0] <= 38.0)
    m_r_hi = (lab_id_r[:, 0] >= 65.0) & (lab_id_r[:, 0] <= 94.0)

    sim_u8_luma = np.rint((0.2126 * sim_ramp[:, 0] + 0.7152 * sim_ramp[:, 1] + 0.0722 * sim_ramp[:, 2]) * 255.0).astype(
        np.int64
    )
    sim_luma_diffs = np.diff(sim_u8_luma)
    sim_float_luma_diffs = np.diff(0.2126 * sim_ramp[:, 0] + 0.7152 * sim_ramp[:, 1] + 0.0722 * sim_ramp[:, 2])

    # Hardware block internals
    gamma = np.asarray(oracle_preset["gamma"], dtype=np.int64)
    gamma_id = np.rint(np.linspace(0.0, float(profile["gamma_max_val"]), len(gamma))).astype(np.int64)
    gamma_diffs = np.diff(gamma)

    mat_q10 = np.asarray(oracle_preset["matrix"], dtype=np.int64).reshape(3, 3)
    mat_f = mat_q10.astype(np.float64) / float(profile["matrix_q"])

    delta = np.asarray(oracle_preset["delta"], dtype=np.int64).reshape(5, 9, 9, 3)
    d_lo, d_hi = int(profile["delta_range"][0]), int(profile["delta_range"][1])
    rail_mask = (delta <= d_lo) | (delta >= d_hi)
    near_rail_mask = np.abs(delta) >= 56
    neutral_delta_5y = delta[:, 4, 4, :].tolist()  # Cb=0 (idx 4), Cr=0 (idx 4) across 5 Y levels

    # Smoothness & artifact check on BIONZ X ISP simulated 33^3 table
    sim_tbl_33 = sim_rgb.reshape(size, size, size, 3)
    ideal_smooth = audit_lut_smoothness(tbl_bgr.reshape(-1, 3), size)
    sim_smooth = audit_lut_smoothness(sim_rgb, size)
    sky_band_ideal = measure_sky_gradient_banding(size, tbl_bgr)
    sky_band_sim = measure_sky_gradient_banding(size, sim_tbl_33)
    neutral_ideal_ramp = measure_neutral_ramp(size, tbl_bgr)
    neutral_sim_ramp = measure_neutral_ramp(size, sim_tbl_33)

    # Gamut-edge clipping on 33^3 lattice
    ideal_clip_hi = float(np.mean(np.any(ideal_rgb >= 0.999, axis=1)) * 100.0)
    sim_clip_hi = float(np.mean(np.any(sim_rgb >= 0.999, axis=1)) * 100.0)
    ideal_clip_lo = float(np.mean(np.any(ideal_rgb <= 0.001, axis=1)) * 100.0)
    sim_clip_lo = float(np.mean(np.any(sim_rgb <= 0.001, axis=1)) * 100.0)

    return {
        "rust_9x9x9_fit_report": sim_doc["fit_report_rust_9x9x9"],
        "oracle_parity_check": sim_doc["oracle_parity_check"],
        "lattice_33x33x33_de00": {
            "global": _stats(de_full),
            "low_mid_chroma_C_lt_35": _stats(de_full[m_low_mid_c]),
            "high_chroma_C_ge_55": _stats(de_full[m_high_c]),
            "shadows_L_lt_25": _stats(de_full[m_shadow]),
            "midtones_L_25_75": _stats(de_full[m_mid]),
            "highlights_L_gt_75": _stats(de_full[m_high]),
            "effect_orig_to_ideal_mean_de00": round(float(np.mean(de_orig_ideal)), 4),
            "effect_orig_to_sim_mean_de00": round(float(np.mean(de_orig_sim)), 4),
        },
        "stage_decomposition_residuals_33x33x33": {
            "stage1_gamma_only_mean_de00": round(float(np.mean(de_s1)), 4),
            "stage1_gamma_only_p95_de00": round(float(np.percentile(de_s1, 95)), 4),
            "stage12_gamma_ccm_mean_de00": round(float(np.mean(de_s12)), 4),
            "stage12_gamma_ccm_p95_de00": round(float(np.percentile(de_s12, 95)), 4),
            "stage123_full_bionz_mean_de00": round(float(np.mean(de_full)), 4),
            "stage123_full_bionz_p95_de00": round(float(np.percentile(de_full, 95)), 4),
            "ccm_error_reduction_pct": round(
                (1.0 - float(np.mean(de_s12)) / max(float(np.mean(de_s1)), 1e-9)) * 100.0, 2
            ),
            "refadr_error_reduction_pct": round(
                (1.0 - float(np.mean(de_full)) / max(float(np.mean(de_s12)), 1e-9)) * 100.0, 2
            ),
        },
        "hardware_blocks": {
            "gamma_96pt_12bit": {
                "monotone": bool(np.all(gamma_diffs >= 0)),
                "black_code": int(gamma[0]),
                "white_code": int(gamma[-1]),
                "max_abs_dev_from_identity_codes": int(np.max(np.abs(gamma - gamma_id))),
                "shared_monochrome_rgb": True,
            },
            "ccm_3x3_q10": {
                "matrix_float": [[round(float(v), 4) for v in row] for row in mat_f],
                "row_sums_q10": [int(v) for v in np.sum(mat_q10, axis=1)],
                "determinant": round(float(np.linalg.det(mat_f)), 4),
                "max_off_diag": round(float(np.max(np.abs(mat_f - np.diag(np.diag(mat_f))))), 4),
            },
            "refadr_5x9x9_delta_i8": {
                "clamped_nodes_rust": int(sim_doc["fit_report_rust_9x9x9"]["clamped_nodes"]),
                "at_rail_nodes_rust": int(sim_doc["fit_report_rust_9x9x9"]["at_rail_nodes"]),
                "entries_at_exact_rail": int(np.sum(rail_mask)),
                "entries_near_rail_ge_56": int(np.sum(near_rail_mask)),
                "dY_minmax": [int(np.min(delta[..., 0])), int(np.max(delta[..., 0]))],
                "dCb_minmax": [int(np.min(delta[..., 1])), int(np.max(delta[..., 1]))],
                "dCr_minmax": [int(np.min(delta[..., 2])), int(np.max(delta[..., 2]))],
                "neutral_axis_5y_dY_dCb_dCr": neutral_delta_5y,
            },
        },
        "neutral_axis_split_toning": {
            "de00_ideal_vs_sim": _stats(de_ramp),
            "ideal_max_neutral_C_star": round(float(np.max(c_id_r)), 3),
            "sim_max_neutral_C_star": round(float(np.max(c_sm_r)), 3),
            "shadow_neutral_ideal_ab": [
                round(float(np.mean(lab_id_r[m_r_sh, 1])), 3),
                round(float(np.mean(lab_id_r[m_r_sh, 2])), 3),
            ],
            "shadow_neutral_sim_ab": [
                round(float(np.mean(lab_sm_r[m_r_sh, 1])), 3),
                round(float(np.mean(lab_sm_r[m_r_sh, 2])), 3),
            ],
            "highlight_neutral_ideal_ab": [
                round(float(np.mean(lab_id_r[m_r_hi, 1])), 3),
                round(float(np.mean(lab_id_r[m_r_hi, 2])), 3),
            ],
            "highlight_neutral_sim_ab": [
                round(float(np.mean(lab_sm_r[m_r_hi, 1])), 3),
                round(float(np.mean(lab_sm_r[m_r_hi, 2])), 3),
            ],
            "sim_luma_monotone_float": bool(np.all(sim_float_luma_diffs >= -1e-9)),
            "sim_luma_monotone_u8": bool(np.all(sim_luma_diffs >= 0)),
            "sim_luma_unique_u8": int(len(np.unique(sim_u8_luma))),
            "sim_luma_max_u8_step": int(np.max(sim_luma_diffs)),
        },
        "artifact_and_smoothness_check": {
            "ideal_33_smoothness": ideal_smooth,
            "bionz_sim_33_smoothness": sim_smooth,
            "ideal_neutral_ramp": neutral_ideal_ramp,
            "bionz_sim_neutral_ramp": neutral_sim_ramp,
            "ideal_sky_banding": sky_band_ideal,
            "bionz_sim_sky_banding": sky_band_sim,
            "lattice_clip_hi_pct_ideal": round(ideal_clip_hi, 3),
            "lattice_clip_hi_pct_sim": round(sim_clip_hi, 3),
            "lattice_clip_lo_pct_ideal": round(ideal_clip_lo, 3),
            "lattice_clip_lo_pct_sim": round(sim_clip_lo, 3),
        },
        "worst_10_lattice_points": worst_samples,
    }


def measure_scene_3col(
    orig: np.ndarray,
    ideal: np.ndarray,
    sim: np.ndarray,
    stride: int = 2,
) -> dict[str, Any]:
    """Comprehensive 3-column real-photo comparison: Original OOC JPEG vs Ideal Phase 12 vs BIONZ X Sim."""
    sub_o = orig[::stride, ::stride, :].astype(np.float64)
    sub_i = ideal[::stride, ::stride, :].astype(np.float64)
    sub_s = sim[::stride, ::stride, :].astype(np.float64)

    lab_o = srgb_to_cielab_np(sub_o)
    lab_i = srgb_to_cielab_np(sub_i)
    lab_s = srgb_to_cielab_np(sub_s)

    de_is = ciede2000_np(lab_i, lab_s)
    de_oi = ciede2000_np(lab_o, lab_i)
    de_os = ciede2000_np(lab_o, lab_s)

    # Vector-aligned effect retention in CIELAB space: how much of (Ideal - Orig) survives along the intended direction
    v_i = (lab_i - lab_o).reshape(-1, 3)
    v_s = (lab_s - lab_o).reshape(-1, 3)
    denom_v = float(np.sum(v_i * v_i))
    aligned_retention_pct = (
        float(np.sum(v_s * v_i) / denom_v * 100.0) if denom_v > 1e-9 else 100.0
    )
    mag_retention_pct = (
        float(np.mean(de_os) / max(float(np.mean(de_oi)), 1e-9) * 100.0)
    )

    # Contrast L*(P95-P5) AND L*(P90-P10)
    ctr95_o = float(np.percentile(lab_o[..., 0], 95) - np.percentile(lab_o[..., 0], 5))
    ctr95_i = float(np.percentile(lab_i[..., 0], 95) - np.percentile(lab_i[..., 0], 5))
    ctr95_s = float(np.percentile(lab_s[..., 0], 95) - np.percentile(lab_s[..., 0], 5))

    ctr90_o = float(np.percentile(lab_o[..., 0], 90) - np.percentile(lab_o[..., 0], 10))
    ctr90_i = float(np.percentile(lab_i[..., 0], 90) - np.percentile(lab_i[..., 0], 10))
    ctr90_s = float(np.percentile(lab_s[..., 0], 90) - np.percentile(lab_s[..., 0], 10))

    # Global chroma C*
    c_o = np.hypot(lab_o[..., 1], lab_o[..., 2])
    c_i = np.hypot(lab_i[..., 1], lab_i[..., 2])
    c_s = np.hypot(lab_s[..., 1], lab_s[..., 2])
    h_o = np.degrees(np.arctan2(lab_o[..., 2], lab_o[..., 1])) % 360.0
    h_i = np.degrees(np.arctan2(lab_i[..., 2], lab_i[..., 1])) % 360.0
    h_s = np.degrees(np.arctan2(lab_s[..., 2], lab_s[..., 1])) % 360.0

    # Full-resolution pixel clipping & black crush
    n_px = int(orig.shape[0] * orig.shape[1])
    b_clip_o = int(np.sum(orig[..., 2] >= 0.998))
    b_clip_i = int(np.sum(ideal[..., 2] >= 0.998))
    b_clip_s = int(np.sum(sim[..., 2] >= 0.998))
    any_clip_o = int(np.sum(np.max(orig, axis=-1) >= 0.998))
    any_clip_i = int(np.sum(np.max(ideal, axis=-1) >= 0.998))
    any_clip_s = int(np.sum(np.max(sim, axis=-1) >= 0.998))
    blk_o = int(np.sum(np.max(orig, axis=-1) <= 0.004))
    blk_i = int(np.sum(np.max(ideal, axis=-1) <= 0.004))
    blk_s = int(np.sum(np.max(sim, axis=-1) <= 0.004))

    # OKLab region masks matching Phase 12 exact thresholds
    oL, oa, ob = linear_srgb_to_oklab_np(srgb_to_linear_np(sub_o))
    oC = np.hypot(oa, ob)
    oH = np.degrees(np.arctan2(ob, oa)) % 360.0

    m_skin = (oH >= 20.0) & (oH <= 62.0) & (oC >= 0.025) & (oC <= 0.14) & (oL >= 0.38) & (oL <= 0.86)
    m_fol = (oH >= 100.0) & (oH <= 165.0) & (oC >= 0.03) & (oL >= 0.14) & (oL <= 0.82)
    m_sky = (oH >= 220.0) & (oH <= 285.0) & (oC >= 0.025) & (oL >= 0.35) & (oL <= 0.95)
    m_flw = ((oH >= 315.0) | (oH <= 20.0)) & (oC >= 0.06) & (oL >= 0.22) & (oL <= 0.88)
    m_wht = (oC <= 0.025) & (oL >= 0.75) & (oL <= 0.97)
    m_shd = oL <= 0.28
    m_neut_shd = (oC <= 0.03) & (oL >= 0.10) & (oL <= 0.35)
    m_neut_hi = (oC <= 0.03) & (oL >= 0.68) & (oL <= 0.92)

    def _region(mask: np.ndarray) -> dict[str, Any]:
        n = int(np.sum(mask))
        if n < 25:
            return {"n": n, "valid": False}
        co_m = float(np.mean(c_o[mask]))
        ci_m = float(np.mean(c_i[mask]))
        cs_m = float(np.mean(c_s[mask]))
        dC_i_pct = ((ci_m - co_m) / max(co_m, 1e-6)) * 100.0
        dC_s_pct = ((cs_m - co_m) / max(co_m, 1e-6)) * 100.0
        dh_i = float(np.mean(_signed_hue_diff_deg(h_i[mask], h_o[mask])))
        dh_s = float(np.mean(_signed_hue_diff_deg(h_s[mask], h_o[mask])))
        dh_is = float(np.mean(_signed_hue_diff_deg(h_s[mask], h_i[mask])))
        return {
            "n": n,
            "valid": True,
            "ideal_dL": round(float(np.mean(lab_i[mask, 0] - lab_o[mask, 0])), 2),
            "ideal_da": round(float(np.mean(lab_i[mask, 1] - lab_o[mask, 1])), 2),
            "ideal_db": round(float(np.mean(lab_i[mask, 2] - lab_o[mask, 2])), 2),
            "ideal_dC_pct": round(dC_i_pct, 2),
            "ideal_dHue_deg": round(dh_i, 2),
            "sim_dL": round(float(np.mean(lab_s[mask, 0] - lab_o[mask, 0])), 2),
            "sim_da": round(float(np.mean(lab_s[mask, 1] - lab_o[mask, 1])), 2),
            "sim_db": round(float(np.mean(lab_s[mask, 2] - lab_o[mask, 2])), 2),
            "sim_dC_pct": round(dC_s_pct, 2),
            "sim_dHue_deg": round(dh_s, 2),
            "sim_minus_ideal_dHue_deg": round(dh_is, 2),
            "de00_ideal_vs_sim_mean": round(float(np.mean(de_is[mask])), 3),
            "de00_ideal_vs_sim_p95": round(float(np.percentile(de_is[mask], 95)), 3),
            "de00_orig_vs_ideal_mean": round(float(np.mean(de_oi[mask])), 3),
            "de00_orig_vs_sim_mean": round(float(np.mean(de_os[mask])), 3),
        }

    # Sky-specific clipping on strided sky pixels
    sky_reg = _region(m_sky)
    if sky_reg["valid"]:
        sky_reg["sky_b_clip_pct_orig"] = round(float(np.mean(sub_o[m_sky, 2] >= 0.996) * 100.0), 3)
        sky_reg["sky_b_clip_pct_ideal"] = round(float(np.mean(sub_i[m_sky, 2] >= 0.996) * 100.0), 3)
        sky_reg["sky_b_clip_pct_sim"] = round(float(np.mean(sub_s[m_sky, 2] >= 0.996) * 100.0), 3)

    wht_reg = _region(m_wht)
    if wht_reg["valid"]:
        wht_reg["ideal_white_cast_dC"] = round(float(np.hypot(wht_reg["ideal_da"], wht_reg["ideal_db"])), 2)
        wht_reg["sim_white_cast_dC"] = round(float(np.hypot(wht_reg["sim_da"], wht_reg["sim_db"])), 2)

    shd_reg = _region(m_shd)
    neut_shd_reg = _region(m_neut_shd)
    neut_hi_reg = _region(m_neut_hi)

    return {
        "n_pixels_full": n_px,
        "de00_ideal_vs_sim": _stats(de_is),
        "de00_orig_vs_ideal_mean": round(float(np.mean(de_oi)), 4),
        "de00_orig_vs_sim_mean": round(float(np.mean(de_os)), 4),
        "effect_retention_mag_pct": round(mag_retention_pct, 2),
        "effect_retention_aligned_pct": round(aligned_retention_pct, 2),
        "contrast_p95_p5": {
            "orig": round(ctr95_o, 2),
            "ideal": round(ctr95_i, 2),
            "sim": round(ctr95_s, 2),
            "delta_ideal": round(ctr95_i - ctr95_o, 2),
            "delta_sim": round(ctr95_s - ctr95_o, 2),
            "ratio_sim_to_ideal_pct": round((ctr95_s / max(ctr95_i, 1e-6)) * 100.0, 2),
        },
        "contrast_p90_p10": {
            "orig": round(ctr90_o, 2),
            "ideal": round(ctr90_i, 2),
            "sim": round(ctr90_s, 2),
            "delta_ideal": round(ctr90_i - ctr90_o, 2),
            "delta_sim": round(ctr90_s - ctr90_o, 2),
        },
        "chroma_C_star": {
            "orig": round(float(np.mean(c_o)), 2),
            "ideal": round(float(np.mean(c_i)), 2),
            "sim": round(float(np.mean(c_s)), 2),
            "ratio_sim_to_ideal_pct": round((float(np.mean(c_s)) / max(float(np.mean(c_i)), 1e-6)) * 100.0, 2),
        },
        "clipping_and_crush": {
            "b_clip_orig_px": b_clip_o,
            "b_clip_ideal_px": b_clip_i,
            "b_clip_sim_px": b_clip_s,
            "any_clip_orig_px": any_clip_o,
            "any_clip_ideal_px": any_clip_i,
            "any_clip_sim_px": any_clip_s,
            "black_crush_orig_px": blk_o,
            "black_crush_ideal_px": blk_i,
            "black_crush_sim_px": blk_s,
            "black_crush_added_ideal_px": blk_i - blk_o,
            "black_crush_added_sim_px": blk_s - blk_o,
            "p5_L_orig": round(float(np.percentile(lab_o[..., 0], 5)), 2),
            "p5_L_ideal": round(float(np.percentile(lab_i[..., 0], 5)), 2),
            "p5_L_sim": round(float(np.percentile(lab_s[..., 0], 5)), 2),
        },
        "regions": {
            "skin": _region(m_skin),
            "sky": sky_reg,
            "foliage": _region(m_fol),
            "flowers": _region(m_flw),
            "whites": wht_reg,
            "shadows": shd_reg,
            "neutral_shadows_split_tone": neut_shd_reg,
            "neutral_highlights_split_tone": neut_hi_reg,
        },
    }


def _aggregate_10_scenes(per_scene: dict[str, dict[str, Any]]) -> dict[str, Any]:
    rows = list(per_scene.values())

    def _mean(vals: list[float]) -> float | None:
        return round(float(np.mean(vals)), 3) if vals else None

    def _agg_region(reg: str) -> dict[str, Any]:
        valid = [r["regions"][reg] for r in rows if r["regions"][reg].get("valid")]
        if not valid:
            return {"valid_scenes": 0}
        out: dict[str, Any] = {
            "valid_scenes": len(valid),
            "ideal_dL": _mean([v["ideal_dL"] for v in valid]),
            "ideal_da": _mean([v["ideal_da"] for v in valid]),
            "ideal_db": _mean([v["ideal_db"] for v in valid]),
            "ideal_dC_pct": _mean([v["ideal_dC_pct"] for v in valid]),
            "ideal_dHue_deg": _mean([v["ideal_dHue_deg"] for v in valid]),
            "sim_dL": _mean([v["sim_dL"] for v in valid]),
            "sim_da": _mean([v["sim_da"] for v in valid]),
            "sim_db": _mean([v["sim_db"] for v in valid]),
            "sim_dC_pct": _mean([v["sim_dC_pct"] for v in valid]),
            "sim_dHue_deg": _mean([v["sim_dHue_deg"] for v in valid]),
            "sim_minus_ideal_dHue_deg": _mean([v["sim_minus_ideal_dHue_deg"] for v in valid]),
            "de00_ideal_vs_sim_mean": _mean([v["de00_ideal_vs_sim_mean"] for v in valid]),
            "de00_ideal_vs_sim_p95": _mean([v["de00_ideal_vs_sim_p95"] for v in valid]),
        }
        if reg == "whites":
            out["ideal_white_cast_dC"] = _mean([v["ideal_white_cast_dC"] for v in valid])
            out["sim_white_cast_dC"] = _mean([v["sim_white_cast_dC"] for v in valid])
        if reg == "sky":
            out["sky_b_clip_pct_orig"] = _mean([v["sky_b_clip_pct_orig"] for v in valid])
            out["sky_b_clip_pct_ideal"] = _mean([v["sky_b_clip_pct_ideal"] for v in valid])
            out["sky_b_clip_pct_sim"] = _mean([v["sky_b_clip_pct_sim"] for v in valid])
        return out

    ctr_d_ideal = float(np.mean([r["contrast_p95_p5"]["delta_ideal"] for r in rows]))
    ctr_d_sim = float(np.mean([r["contrast_p95_p5"]["delta_sim"] for r in rows]))
    ctr_o_mean = float(np.mean([r["contrast_p95_p5"]["orig"] for r in rows]))
    ctr_i_mean = float(np.mean([r["contrast_p95_p5"]["ideal"] for r in rows]))
    ctr_s_mean = float(np.mean([r["contrast_p95_p5"]["sim"] for r in rows]))

    c_o_mean = float(np.mean([r["chroma_C_star"]["orig"] for r in rows]))
    c_i_mean = float(np.mean([r["chroma_C_star"]["ideal"] for r in rows]))
    c_s_mean = float(np.mean([r["chroma_C_star"]["sim"] for r in rows]))

    de_oi_mean = float(np.mean([r["de00_orig_vs_ideal_mean"] for r in rows]))
    de_os_mean = float(np.mean([r["de00_orig_vs_sim_mean"] for r in rows]))

    return {
        "scene_count": len(rows),
        "de00_ideal_vs_sim_mean": _mean([r["de00_ideal_vs_sim"]["mean"] for r in rows]),
        "de00_ideal_vs_sim_median": _mean([r["de00_ideal_vs_sim"]["median"] for r in rows]),
        "de00_ideal_vs_sim_p95": _mean([r["de00_ideal_vs_sim"]["p95"] for r in rows]),
        "de00_ideal_vs_sim_max_across_scenes": round(
            float(max(r["de00_ideal_vs_sim"]["max"] for r in rows)), 3
        ),
        "de00_orig_vs_ideal_mean": round(de_oi_mean, 3),
        "de00_orig_vs_sim_mean": round(de_os_mean, 3),
        "effect_retention_mag_pct": round((de_os_mean / max(de_oi_mean, 1e-6)) * 100.0, 2),
        "effect_retention_aligned_pct": _mean([r["effect_retention_aligned_pct"] for r in rows]),
        "contrast_p95_p5": {
            "orig": round(ctr_o_mean, 2),
            "ideal": round(ctr_i_mean, 2),
            "sim": round(ctr_s_mean, 2),
            "delta_ideal": round(ctr_d_ideal, 2),
            "delta_sim": round(ctr_d_sim, 2),
            "level_retention_pct": round((ctr_s_mean / max(ctr_i_mean, 1e-6)) * 100.0, 2),
            "delta_retention_pct": round((ctr_d_sim / ctr_d_ideal) * 100.0, 2)
            if abs(ctr_d_ideal) > 0.2
            else None,
        },
        "chroma_C_star": {
            "orig": round(c_o_mean, 2),
            "ideal": round(c_i_mean, 2),
            "sim": round(c_s_mean, 2),
            "level_retention_pct": round((c_s_mean / max(c_i_mean, 1e-6)) * 100.0, 2),
            "delta_ideal": round(c_i_mean - c_o_mean, 2),
            "delta_sim": round(c_s_mean - c_o_mean, 2),
        },
        "clipping_and_crush": {
            "total_b_clip_orig_px": int(sum(r["clipping_and_crush"]["b_clip_orig_px"] for r in rows)),
            "total_b_clip_ideal_px": int(sum(r["clipping_and_crush"]["b_clip_ideal_px"] for r in rows)),
            "total_b_clip_sim_px": int(sum(r["clipping_and_crush"]["b_clip_sim_px"] for r in rows)),
            "s07_b_clip_orig_px": int(
                per_scene["S07_HarshSun_SkyFlowers_T2875"]["clipping_and_crush"]["b_clip_orig_px"]
            ),
            "s07_b_clip_ideal_px": int(
                per_scene["S07_HarshSun_SkyFlowers_T2875"]["clipping_and_crush"]["b_clip_ideal_px"]
            ),
            "s07_b_clip_sim_px": int(
                per_scene["S07_HarshSun_SkyFlowers_T2875"]["clipping_and_crush"]["b_clip_sim_px"]
            ),
            "max_black_crush_added_ideal_px": int(
                max(r["clipping_and_crush"]["black_crush_added_ideal_px"] for r in rows)
            ),
            "max_black_crush_added_sim_px": int(
                max(r["clipping_and_crush"]["black_crush_added_sim_px"] for r in rows)
            ),
            "mean_p5_L_orig": _mean([r["clipping_and_crush"]["p5_L_orig"] for r in rows]),
            "mean_p5_L_ideal": _mean([r["clipping_and_crush"]["p5_L_ideal"] for r in rows]),
            "mean_p5_L_sim": _mean([r["clipping_and_crush"]["p5_L_sim"] for r in rows]),
        },
        "regions": {
            reg: _agg_region(reg)
            for reg in (
                "skin",
                "sky",
                "foliage",
                "flowers",
                "whites",
                "shadows",
                "neutral_shadows_split_tone",
                "neutral_highlights_split_tone",
            )
        },
    }


def _render_3col_png(
    panels: list[tuple[str, np.ndarray]],
    title: str,
    subtitle: str,
    out_path: Path,
    panel_width: int = 560,
) -> None:
    """Render a crisp 3-column comparison PNG with title + mandatory experimental warning banner."""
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
    header_h = 56
    label_h = 28
    max_h = max(im.size[1] for _, im in pil_panels)
    total_w = len(pil_panels) * panel_width + (len(pil_panels) + 1) * gap
    total_h = header_h + label_h + max_h + gap

    canvas = Image.new("RGB", (total_w, total_h), (18, 20, 26))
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
    draw.text((gap, 33), subtitle, fill=(245, 178, 86), font=font_sub)

    for idx, (lbl, im) in enumerate(pil_panels):
        x = gap + idx * (panel_width + gap)
        col_fill = (195, 205, 220) if idx == 0 else ((130, 225, 190) if idx == 1 else (255, 204, 128))
        draw.text((x + 4, header_h + 5), lbl, fill=col_fill, font=font_lbl)
        canvas.paste(im, (x, header_h + label_h))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG", compress_level=4)


def _save_jpeg_1200(arr_f32: np.ndarray, path: Path, max_dim: int = 1200) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    u8 = np.clip(np.rint(arr_f32 * 255.0), 0, 255).astype(np.uint8)
    im = Image.fromarray(u8, mode="RGB")
    w, h = im.size
    if max(w, h) > max_dim:
        scale = max_dim / float(max(w, h))
        im = im.resize(
            (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
            Image.Resampling.LANCZOS,
        )
    im.save(path, format="JPEG", quality=93, subsampling=0)


def _save_crop_png(arr_f32: np.ndarray, box: tuple[int, int, int, int], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    x1, y1, x2, y2 = box
    u8 = np.clip(np.rint(arr_f32[y1:y2, x1:x2] * 255.0), 0, 255).astype(np.uint8)
    Image.fromarray(u8, mode="RGB").save(path, format="PNG", compress_level=4)


def _render_index_html(report: dict[str, Any]) -> str:
    payload = {
        "banner": SIMULATION_BANNER,
        "guard": DEPLOYMENT_GUARD,
        "primary_order": [c["slug"] for c in PRIMARY_CANDIDATES],
        "reference_order": [c["slug"] for c in REFERENCE_PHASE9_CANDIDATES],
        "candidates": {
            slug: {
                "meta": cdata["meta"],
                "lattice_summary": {
                    "rust_mean_de00": cdata["lattice"]["rust_9x9x9_fit_report"]["mean_de00"],
                    "rust_p95_de00": cdata["lattice"]["rust_9x9x9_fit_report"]["p95_de00"],
                    "rust_max_de00": cdata["lattice"]["rust_9x9x9_fit_report"]["max_de00"],
                    "clamped_nodes": cdata["lattice"]["rust_9x9x9_fit_report"]["clamped_nodes"],
                    "at_rail_nodes": cdata["lattice"]["rust_9x9x9_fit_report"]["at_rail_nodes"],
                    "l33_global": cdata["lattice"]["lattice_33x33x33_de00"]["global"],
                    "l33_low_mid_c": cdata["lattice"]["lattice_33x33x33_de00"]["low_mid_chroma_C_lt_35"],
                    "l33_high_c": cdata["lattice"]["lattice_33x33x33_de00"]["high_chroma_C_ge_55"],
                    "stages": cdata["lattice"]["stage_decomposition_residuals_33x33x33"],
                    "neutral_split": cdata["lattice"]["neutral_axis_split_toning"],
                    "sim_min_diag": cdata["lattice"]["artifact_and_smoothness_check"]["bionz_sim_33_smoothness"][
                        "min_diag_deriv"
                    ],
                    "sim_max_step": cdata["lattice"]["artifact_and_smoothness_check"]["bionz_sim_33_smoothness"][
                        "max_adjacent_step_ratio"
                    ],
                },
                "aggregate_10_scenes": cdata["aggregate_10_scenes"],
                "per_scene": cdata["per_scene"],
                "visual_assets": cdata.get("visual_assets", {}),
            }
            for slug, cdata in report["candidates"].items()
        },
        "scenes": [
            {
                "id": str(s["id"]),
                "label": str(s["label"]),
                "category": str(s["category"]),
                "crop_hint": str(s["crop_hint"]),
                "is_visual_key": str(s["id"]) in KEY_VISUAL_SCENE_IDS,
            }
            for s in PHASE11_SCENES
        ],
    }
    data_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    template = """<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Phase 13 — So Sánh 4 Màu Trực Tiếp &amp; BIONZ X (a7c_203) Offline Viewer</title>
<style>
  :root {
    --bg: #0c0e12;
    --panel: #14171d;
    --card: #1b1f27;
    --card-hi: #222732;
    --border: #2c3340;
    --text: #eceff4;
    --muted: #9aa3b2;
    --accent: #4ecaa1;
    --accent-bg: #12362c;
    --warn: #f4b252;
    --warn-bg: #3d2a12;
    --danger: #eb6666;
    --danger-bg: #341717;
    --info: #7db4f5;
    --info-bg: #182a40;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: "Segoe UI", system-ui, -apple-system, Arial, sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.45;
  }
  .banner {
    background: var(--danger-bg);
    border-bottom: 2px solid var(--danger);
    padding: 8px 18px;
    font-size: 12.5px;
    font-weight: 700;
    color: #ffd6d6;
    display: flex;
    flex-wrap: wrap;
    gap: 8px 12px;
    align-items: center;
    justify-content: space-between;
  }
  .banner-tags {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    align-items: center;
  }
  .banner span.tag {
    background: #5b1e1e;
    border: 1px solid var(--danger);
    padding: 2px 8px;
    border-radius: 4px;
    font-size: 12px;
  }
  .banner span.tag-freeze {
    background: #143931;
    border: 1px solid var(--accent);
    color: #d6fff1;
  }
  header {
    padding: 12px 18px;
    background: var(--panel);
    border-bottom: 1px solid var(--border);
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px 14px;
    justify-content: space-between;
  }
  h1 { margin: 0; font-size: 17px; letter-spacing: -0.01em; }
  .subtitle { color: var(--muted); font-size: 12px; margin-top: 2px; }
  .controls {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
  }
  .btn-group {
    display: inline-flex;
    flex-wrap: wrap;
    gap: 4px;
    align-items: center;
  }
  .scene-nav {
    display: inline-flex;
    align-items: center;
    gap: 4px;
  }
  button, select {
    background: var(--card);
    color: var(--text);
    border: 1px solid var(--border);
    padding: 6px 11px;
    border-radius: 6px;
    cursor: pointer;
    font-size: 12.5px;
    font-family: inherit;
    transition: background 0.12s ease, border-color 0.12s ease;
  }
  button:hover, select:hover {
    background: var(--card-hi);
    border-color: #465064;
  }
  button:focus-visible, select:focus-visible, summary:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 2px;
  }
  button.active {
    background: var(--accent-bg);
    border-color: var(--accent);
    color: #dcfff3;
    font-weight: 600;
  }
  button.active-warn {
    background: var(--warn-bg);
    border-color: var(--warn);
    color: #ffe5bc;
    font-weight: 600;
  }
  button.nav-step {
    padding: 6px 9px;
    font-weight: 700;
  }
  kbd {
    display: inline-block;
    padding: 1px 5px;
    margin-left: 5px;
    font-size: 10.5px;
    font-family: ui-monospace, Consolas, monospace;
    background: rgba(255, 255, 255, 0.08);
    border: 1px solid rgba(255, 255, 255, 0.18);
    border-radius: 4px;
    color: inherit;
    vertical-align: middle;
  }
  main {
    padding: 14px 18px 42px;
    max-width: 1920px;
    margin: 0 auto;
  }
  .fourup-toolbar {
    display: flex;
    flex-wrap: wrap;
    gap: 10px 16px;
    align-items: center;
    justify-content: space-between;
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px 12px;
    margin-bottom: 12px;
  }
  .tb-cluster {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    align-items: center;
  }
  .tb-label {
    font-size: 11.5px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
    margin-right: 2px;
  }
  .segmented {
    display: inline-flex;
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 7px;
    padding: 2px;
    gap: 2px;
  }
  .segmented button {
    border: 1px solid transparent;
    background: transparent;
    padding: 6px 11px;
    border-radius: 5px;
  }
  .segmented button:hover {
    background: var(--card);
    border-color: transparent;
  }
  .segmented button.active {
    background: var(--accent-bg);
    border-color: var(--accent);
    color: #dcfff3;
  }
  .segmented button.active-warn {
    background: var(--warn-bg);
    border-color: var(--warn);
    color: #ffe5bc;
  }
  .grid-4 {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 10px;
  }
  .grid-2x2 {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 14px;
  }
  .grid-3 {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 12px;
  }
  @media (max-width: 1280px) {
    .grid-4 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  @media (max-width: 720px) {
    .grid-4, .grid-2x2, .grid-3 { grid-template-columns: 1fr; }
  }
  .img-card {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 8px;
    overflow: hidden;
    display: flex;
    flex-direction: column;
  }
  .img-card.card-orig { border-color: #3a4252; }
  .img-card.card-clear { border-color: #295a4c; }
  .img-card.card-fl-bal { border-color: #2d4466; }
  .img-card.card-fl-sig { border-color: #5b4323; }
  .img-card .cap {
    padding: 8px 10px;
    font-size: 13px;
    font-weight: 600;
    background: var(--card);
    border-bottom: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    gap: 5px;
  }
  .cap-top {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 6px;
  }
  .cap-badges {
    display: flex;
    flex-wrap: wrap;
    gap: 5px;
    align-items: center;
  }
  .pill {
    display: inline-block;
    font-size: 11px;
    font-weight: 600;
    padding: 2px 7px;
    border-radius: 999px;
    border: 1px solid var(--border);
    background: var(--panel);
    color: var(--muted);
    line-height: 1.3;
  }
  .pill-freeze { background: var(--accent-bg); border-color: var(--accent); color: #d8fff2; }
  .pill-fl-bal { background: var(--info-bg); border-color: #4f85c9; color: #d6e8ff; }
  .pill-fl-sig { background: var(--warn-bg); border-color: #c88d3a; color: #ffe5bd; }
  .pill-ideal { background: #102e26; border-color: #3da885; color: #b9f5e0; }
  .pill-sim { background: #452910; border-color: var(--warn); color: #ffe0ad; }
  .img-frame {
    background: #07080b;
    display: flex;
    align-items: center;
    justify-content: center;
    overflow: hidden;
  }
  .img-card img {
    width: 100%;
    height: auto;
    display: block;
  }
  .img-card.is-crop .img-frame img {
    image-rendering: auto;
  }
  .card-foot {
    padding: 7px 10px;
    background: var(--card);
    border-top: 1px solid var(--border);
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 6px;
    font-size: 11.5px;
    color: var(--muted);
  }
  .metric-list {
    display: flex;
    flex-wrap: wrap;
    gap: 5px 10px;
    align-items: center;
  }
  .metric-list strong { color: var(--text); font-weight: 600; }
  .mini-actions {
    display: inline-flex;
    gap: 4px;
  }
  .mini-btn {
    padding: 2px 7px;
    font-size: 11px;
    border-radius: 4px;
    background: var(--panel);
  }
  .ab-wrap {
    position: relative;
    max-width: 1120px;
    margin: 0 auto;
    border: 1px solid var(--border);
    border-radius: 8px;
    overflow: hidden;
    user-select: none;
    background: #000;
  }
  .ab-wrap img { width: 100%; display: block; }
  .ab-top {
    position: absolute;
    inset: 0;
    overflow: hidden;
  }
  .ab-line {
    position: absolute;
    top: 0;
    bottom: 0;
    width: 2px;
    background: var(--warn);
    pointer-events: none;
  }
  .ab-labels {
    display: flex;
    justify-content: space-between;
    max-width: 1120px;
    margin: 6px auto 10px;
    font-size: 13px;
    color: var(--muted);
  }
  .ab-slider { width: 100%; max-width: 1120px; display: block; margin: 10px auto; }
  .kpi-row {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-bottom: 12px;
  }
  .kpi {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 7px;
    padding: 7px 11px;
    min-width: 165px;
  }
  .kpi .k { font-size: 10.5px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.03em; }
  .kpi .v { font-size: 15px; font-weight: 700; margin-top: 2px; }
  .ref-box {
    margin-top: 18px;
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 8px;
    overflow: hidden;
  }
  .ref-box summary {
    list-style: none;
    cursor: pointer;
    padding: 11px 14px;
    background: var(--card);
    font-size: 13.5px;
    font-weight: 600;
    color: var(--text);
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .ref-box summary::-webkit-details-marker { display: none; }
  .ref-box summary::before {
    content: "▸";
    display: inline-block;
    color: var(--accent);
    font-size: 13px;
    rotate: 0deg;
  }
  .ref-box[open] > summary::before {
    rotate: 90deg;
  }
  @media (prefers-reduced-motion: no-preference) {
    .ref-box summary::before { transition: rotate 0.18s ease; }
    .ref-box::details-content {
      interpolate-size: allow-keywords;
      overflow: clip;
      contain: layout;
      transition: block-size 0.25s ease, content-visibility 0.25s ease allow-discrete;
    }
    .ref-box:not([open])::details-content { block-size: 0; }
  }
  .ref-body {
    padding: 12px 16px 14px;
    border-top: 1px solid var(--border);
    font-size: 13px;
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 12px;
  }
  @media (max-width: 980px) {
    .ref-body { grid-template-columns: 1fr; }
  }
  .ref-col {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 10px 12px;
  }
  .ref-col-title {
    font-weight: 700;
    font-size: 13px;
    margin-bottom: 6px;
    color: var(--accent);
  }
  .ref-col ul {
    margin: 0;
    padding-left: 18px;
    color: #d3dae6;
  }
  .ref-col li { margin-bottom: 4px; }
  .ref-note {
    grid-column: 1 / -1;
    background: #281e12;
    border: 1px solid #6e4e22;
    border-radius: 6px;
    padding: 9px 12px;
    font-size: 12.5px;
    color: #ffe3b8;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    margin-top: 12px;
    font-size: 12.5px;
    background: var(--panel);
    border: 1px solid var(--border);
  }
  th, td { padding: 7px 9px; border: 1px solid var(--border); text-align: right; }
  th:first-child, td:first-child { text-align: left; }
  th { background: var(--card); color: #cbd6ea; }
  .section-title { margin: 22px 0 8px; font-size: 15px; color: var(--accent); }
  .muted { color: var(--muted); font-size: 12px; }
  .hidden { display: none !important; }
</style>
</head>
<body>
<div class="banner">
  <div>__SIMULATION_BANNER__</div>
  <div class="banner-tags">
    <span class="tag tag-freeze">COLOR DESIGN FREEZE: ACTIVE</span>
    <span class="tag">__DEPLOYMENT_GUARD__</span>
  </div>
</div>
<header>
  <div>
    <h1>Phase 13 — So Sánh 4 Màu Trực Tiếp &amp; Mô Phỏng Giới Hạn BIONZ X (a7c_203)</h1>
    <div class="subtitle">100% Offline · 0 URL ngoài · Phase 12 LUTs đóng băng nguyên bản (COLOR DESIGN FREEZE)</div>
  </div>
  <div class="controls">
    <div id="modeBtns" class="btn-group" role="group" aria-label="Chế độ hiển thị">
      <button type="button" data-mode="4up" class="active">4 Màu Trực Tiếp</button>
      <button type="button" data-mode="3col">3 Cột (Gốc / Lý Tưởng / BIONZ X)</button>
      <button type="button" data-mode="ab">Thanh Trượt A/B</button>
      <button type="button" data-mode="crop">Crop 1:1</button>
      <button type="button" data-mode="table">Bảng Số Liệu</button>
    </div>
    <div class="scene-nav">
      <button type="button" id="prevSceneBtn" class="nav-step" title="Cảnh trước" aria-label="Cảnh trước">◀</button>
      <select id="sceneSel" aria-label="Chọn cảnh chụp"></select>
      <button type="button" id="nextSceneBtn" class="nav-step" title="Cảnh tiếp theo" aria-label="Cảnh tiếp theo">▶</button>
    </div>
    <div id="candBtns" class="btn-group hidden" role="group" aria-label="Chọn bộ màu (chế độ 1 màu)"></div>
  </div>
</header>
<main>
  <div id="fourUpBar" class="fourup-toolbar">
    <div class="tb-cluster">
      <span class="tb-label">Nguồn màu:</span>
      <div class="segmented" role="group" aria-label="Chuyển nguồn màu Lý Tưởng và Mô Phỏng BIONZ X">
        <button type="button" id="srcIdealBtn" data-source="ideal" aria-pressed="true">Màu JPEG Lý Tưởng (Phase 12)<kbd>M</kbd></button>
        <button type="button" id="srcSimBtn" data-source="sim" aria-pressed="false">Mô Phỏng BIONZ X (a7c_203 — Có Điều Kiện)</button>
      </div>
    </div>
    <div class="tb-cluster">
      <span class="tb-label">Khung hình:</span>
      <div class="segmented" role="group" aria-label="Chuyển Toàn cảnh và Crop 1:1">
        <button type="button" id="frmFullBtn" data-frame="full" aria-pressed="true">Toàn cảnh<kbd>C</kbd></button>
        <button type="button" id="frmCropBtn" data-frame="crop" aria-pressed="false">Crop 1:1 (Da / Chi tiết)</button>
      </div>
      <span class="tb-label" style="margin-left:6px;">Bố cục:</span>
      <div class="segmented" role="group" aria-label="Chuyển bố cục 4 cột và lưới 2x2">
        <button type="button" id="lay4Btn" data-layout="cols4" aria-pressed="true">4 cột ngang<kbd>L</kbd></button>
        <button type="button" id="lay2Btn" data-layout="grid2x2" aria-pressed="false">Lưới 2×2 lớn</button>
      </div>
    </div>
  </div>

  <div id="kpiRow" class="kpi-row"></div>
  <div id="stage"></div>

  <details class="ref-box">
    <summary>Tham Chiếu FL Chính Hãng Sony A6700 / A7C II (Đối Chiếu Phong Cách · Offline)</summary>
    <div class="ref-body">
      <div class="ref-col">
        <div class="ref-col-title">Đặc trưng đã xác minh của Creative Look FL (Sony A6700 / A7C II)</div>
        <ul>
          <li><strong>Độ bão hòa tổng thể tiết chế:</strong> giữ bảng màu trầm tĩnh, trong và có chiều sâu film hiện đại thay vì đẩy rực gắt.</li>
          <li><strong>Tương phản sâu &amp; vùng đen chắc (<code>Fade = 0</code>):</strong> tách lớp ánh sáng–bóng tối rõ, không nâng điểm đen mờ đục kiểu matte nặng.</li>
          <li><strong>Bầu trời xanh sâu &amp; mảng xanh lá dịu trầm:</strong> bầu trời đằm, tán cây/cỏ bớt gắt vàng-chói giúp chủ thể nổi khối tự nhiên.</li>
          <li><strong>Tông da tự nhiên:</strong> sạch, thật da — <strong>KHÔNG</strong> kéo phong cách teal-orange cực đoan làm lệch màu da.</li>
        </ul>
      </div>
      <div class="ref-col">
        <div class="ref-col-title">HOANG FL-inspired v4 Balanced (Giữ chọn cuối — Cân bằng)</div>
        <ul>
          <li>Bám sát tinh thần tiết chế, giữ tương phản chắc (<code>Fade = 0</code>), xanh lá dịu và bầu trời đằm hơn JPEG gốc A7C.</li>
          <li>Ưu tiên độ an toàn da &amp; áo trắng cho ngoại cảnh lẫn chụp sự kiện/dịch vụ khi muốn sắc film nhẹ nhàng.</li>
          <li>BIONZ X Sim <code>a7c_203</code>: <code>ΔE00 = 1.63</code> trên 10 cảnh · giữ hiệu ứng <code>95.5%</code> · <code>0</code> nút chạm trần.</li>
        </ul>
      </div>
      <div class="ref-col">
        <div class="ref-col-title">HOANG FL-inspired v4 Signature (Giữ chọn cuối — Đậm cảm xúc)</div>
        <ul>
          <li>Đẩy chiều sâu tương phản, sắc xanh bầu trời và tách lớp màu đậm hơn một bậc so với bản <code>Balanced</code>.</li>
          <li>Vẫn kiểm soát tông da tự nhiên, tránh ám teal-orange gắt hay vỡ chi tiết vùng tối/bầu trời.</li>
          <li>BIONZ X Sim <code>a7c_203</code>: <code>ΔE00 = 1.64</code> trên 10 cảnh · giữ hiệu ứng <code>95.3%</code> · <code>0</code> nút chạm trần.</li>
        </ul>
      </div>
      <div class="ref-note">
        <strong>Ghi chú trung thực dữ liệu đối chiếu:</strong> Dự án hiện <strong>chưa có cặp ảnh thực địa (<code>ARW + OOC FL JPEG</code>)</strong> chụp song song trực tiếp trên Sony A6700 / A7C II để làm chuẩn đo màu (ground truth). Vì vậy cả hai bộ màu đều bắt buộc giữ nguyên nhãn <strong><code>FL-inspired</code></strong> (nghiên cứu phong cách độc lập trên hệ ảnh thực tế Sony A7C), không tuyên bố đồng nhất hay thay thế Creative Look <code>FL</code> chính hãng của Sony.
      </div>
    </div>
  </details>

  <h2 class="section-title">Bảng Đối Chiếu BIONZ X Fit &amp; Suy Hao 10 Cảnh Thực Tế (Phase 12 AS-IS vs Phase 9 Throttled Ref)</h2>
  <div id="summaryTable"></div>
</main>
<script>
const DATA = __DATA_JSON__;
const keyScenes = DATA.scenes.filter(s => s.is_visual_key);
let curCand = DATA.primary_order[0];
let curScene = keyScenes[0].id;
let curMode = "4up";
let fourSource = "ideal";
let fourFrame = "full";
let fourLayout = "cols4";
let abPct = 50;

const PANEL_META = {
  CLEAR_v5_Commercial: {
    num: "2",
    title: "HOANG CLEAR v5 Commercial",
    badge: "Chính thức chụp dịch vụ — COLOR DESIGN FREEZE",
    pillClass: "pill-freeze",
    cardClass: "card-clear"
  },
  FL_v4_Balanced: {
    num: "3",
    title: "HOANG FL-inspired v4 Balanced",
    badge: "Giữ chọn cuối — Cân bằng",
    pillClass: "pill-fl-bal",
    cardClass: "card-fl-bal"
  },
  FL_v4_Signature: {
    num: "4",
    title: "HOANG FL-inspired v4 Signature",
    badge: "Giữ chọn cuối — Đậm cảm xúc",
    pillClass: "pill-fl-sig",
    cardClass: "card-fl-sig"
  }
};

const candBtns = document.getElementById("candBtns");
const sceneSel = document.getElementById("sceneSel");
const prevSceneBtn = document.getElementById("prevSceneBtn");
const nextSceneBtn = document.getElementById("nextSceneBtn");
const modeBtns = document.getElementById("modeBtns");
const fourUpBar = document.getElementById("fourUpBar");
const srcIdealBtn = document.getElementById("srcIdealBtn");
const srcSimBtn = document.getElementById("srcSimBtn");
const frmFullBtn = document.getElementById("frmFullBtn");
const frmCropBtn = document.getElementById("frmCropBtn");
const lay4Btn = document.getElementById("lay4Btn");
const lay2Btn = document.getElementById("lay2Btn");
const kpiRow = document.getElementById("kpiRow");
const stage = document.getElementById("stage");
const summaryTable = document.getElementById("summaryTable");

function stepScene(delta) {
  const idx = keyScenes.findIndex(s => s.id === curScene);
  if (idx < 0) return;
  const next = (idx + delta + keyScenes.length) % keyScenes.length;
  curScene = keyScenes[next].id;
  render();
}

function initControls() {
  candBtns.innerHTML = "";
  DATA.primary_order.forEach(slug => {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = DATA.candidates[slug].meta.label;
    b.dataset.slug = slug;
    b.onclick = () => { curCand = slug; render(); };
    candBtns.appendChild(b);
  });

  sceneSel.innerHTML = "";
  keyScenes.forEach((s, idx) => {
    const opt = document.createElement("option");
    opt.value = s.id;
    opt.textContent = (idx + 1) + "/" + keyScenes.length + " · " + s.label + " [" + s.crop_hint + "]";
    sceneSel.appendChild(opt);
  });
  sceneSel.onchange = () => { curScene = sceneSel.value; render(); };
  prevSceneBtn.onclick = () => stepScene(-1);
  nextSceneBtn.onclick = () => stepScene(1);

  modeBtns.querySelectorAll("button").forEach(b => {
    b.onclick = () => { curMode = b.dataset.mode; render(); };
  });

  srcIdealBtn.onclick = () => { fourSource = "ideal"; render(); };
  srcSimBtn.onclick = () => { fourSource = "sim"; render(); };
  frmFullBtn.onclick = () => { fourFrame = "full"; render(); };
  frmCropBtn.onclick = () => { fourFrame = "crop"; render(); };
  lay4Btn.onclick = () => { fourLayout = "cols4"; render(); };
  lay2Btn.onclick = () => { fourLayout = "grid2x2"; render(); };

  document.addEventListener("keydown", e => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const t = e.target;
    if (t && (t.tagName === "INPUT" || t.tagName === "SELECT" || t.tagName === "TEXTAREA" || t.isContentEditable)) {
      return;
    }
    const key = e.key.toLowerCase();
    if (key === "m" && curMode === "4up") {
      e.preventDefault();
      fourSource = fourSource === "ideal" ? "sim" : "ideal";
      render();
    } else if (key === "c" && curMode === "4up") {
      e.preventDefault();
      fourFrame = fourFrame === "full" ? "crop" : "full";
      render();
    } else if (key === "l" && curMode === "4up") {
      e.preventDefault();
      fourLayout = fourLayout === "cols4" ? "grid2x2" : "cols4";
      render();
    }
  });
}

function renderSummaryTable() {
  const order = [...DATA.primary_order, ...DATA.reference_order];
  let html = `<table><thead><tr>
    <th>Candidate</th>
    <th>33³ Lattice ΔE00 (mean / P95 / max)</th>
    <th>RefAdr Rail Nodes</th>
    <th>10-Scene ΔE00 (Ideal vs Sim)</th>
    <th>Effect Retention % (Aligned)</th>
    <th>Contrast P95-P5 (Orig → Ideal → Sim)</th>
    <th>Skin ΔE00 (Ideal vs Sim)</th>
    <th>Sky ΔE00 / dC% (Ideal→Sim)</th>
    <th>Foliage ΔE00 / dC% (Ideal→Sim)</th>
    <th>Flowers ΔE00 / dC% (Ideal→Sim)</th>
    <th>White Cast ΔC (Ideal→Sim)</th>
  </tr></thead><tbody>`;
  order.forEach(slug => {
    const c = DATA.candidates[slug];
    const ls = c.lattice_summary;
    const ag = c.aggregate_10_scenes;
    const rg = ag.regions;
    html += `<tr>
      <td><strong>${c.meta.label}</strong><br><span class="muted">${c.meta.phase}</span></td>
      <td>${ls.l33_global.mean.toFixed(2)} / ${ls.l33_global.p95.toFixed(2)} / ${ls.l33_global.max.toFixed(2)}</td>
      <td>clamp=${ls.clamped_nodes}, rail=${ls.at_rail_nodes}</td>
      <td>${ag.de00_ideal_vs_sim_mean.toFixed(2)} (P95 ${ag.de00_ideal_vs_sim_p95.toFixed(2)})</td>
      <td>${ag.effect_retention_mag_pct.toFixed(1)}% (${ag.effect_retention_aligned_pct.toFixed(1)}%)</td>
      <td>${ag.contrast_p95_p5.orig} → ${ag.contrast_p95_p5.ideal} → ${ag.contrast_p95_p5.sim}</td>
      <td>${rg.skin.de00_ideal_vs_sim_mean.toFixed(2)} (P95 ${rg.skin.de00_ideal_vs_sim_p95.toFixed(2)})</td>
      <td>${rg.sky.de00_ideal_vs_sim_mean.toFixed(2)} (${rg.sky.ideal_dC_pct}%→${rg.sky.sim_dC_pct}%)</td>
      <td>${rg.foliage.de00_ideal_vs_sim_mean.toFixed(2)} (${rg.foliage.ideal_dC_pct}%→${rg.foliage.sim_dC_pct}%)</td>
      <td>${rg.flowers.de00_ideal_vs_sim_mean.toFixed(2)} (${rg.flowers.ideal_dC_pct}%→${rg.flowers.sim_dC_pct}%)</td>
      <td>${rg.whites.ideal_white_cast_dC} → ${rg.whites.sim_white_cast_dC}</td>
    </tr>`;
  });
  html += `</tbody></table>`;
  summaryTable.innerHTML = html;
}

function jumpCandidateMode(slug, mode) {
  curCand = slug;
  curMode = mode;
  render();
}

function render4Up(sceneInfo) {
  const isIdeal = fourSource === "ideal";
  const isCrop = fourFrame === "crop";
  const gridClass = fourLayout === "cols4" ? "grid-4" : "grid-2x2";

  const refCand = DATA.candidates[DATA.primary_order[0]];
  const refSm = refCand.per_scene[curScene];
  const refVa = refCand.visual_assets[curScene];
  const origSrc = isCrop ? refVa.orig_crop : refVa.orig_full;

  const livePillHtml = isIdeal
    ? `<span class="pill pill-ideal">Lý Tưởng Phase 12</span>`
    : `<span class="pill pill-sim">Mô Phỏng BIONZ X a7c_203 — NOT FW 2.00</span>`;

  let cards = `
    <article class="img-card card-orig ${isCrop ? "is-crop" : ""}">
      <div class="cap">
        <div class="cap-top"><span>1. JPEG gốc Sony A7C</span><span class="muted">Original OOC</span></div>
        <div class="cap-badges">
          <span class="pill">Ảnh tham chiếu cố định</span>
          <span class="pill">${isCrop ? "Crop 1:1 (" + sceneInfo.crop_hint + ")" : "Toàn cảnh"}</span>
        </div>
      </div>
      <div class="img-frame"><img src="${origSrc}" alt="1. JPEG gốc Sony A7C - ${sceneInfo.label}"></div>
      <div class="card-foot">
        <div class="metric-list">
          <span>L*(P95-P5): <strong>${refSm.contrast_p95_p5.orig}</strong></span>
          <span>C*: <strong>${refSm.chroma_C_star.orig}</strong></span>
          <span>B-Clip: <strong>${refSm.clipping_and_crush.b_clip_orig_px} px</strong></span>
        </div>
      </div>
    </article>`;

  DATA.primary_order.forEach(slug => {
    const pm = PANEL_META[slug];
    const c = DATA.candidates[slug];
    const sm = c.per_scene[curScene];
    const va = c.visual_assets[curScene];
    const imgSrc = isCrop
      ? (isIdeal ? va.ideal_crop : va.sim_crop)
      : (isIdeal ? va.ideal_full : va.sim_full);
    const deVsOrig = isIdeal ? sm.de00_orig_vs_ideal_mean : sm.de00_orig_vs_sim_mean;
    const deVsOrigLbl = isIdeal ? "ΔE vs Gốc (Ideal)" : "ΔE vs Gốc (Sim)";
    const skinDe = sm.regions.skin.valid ? sm.regions.skin.de00_ideal_vs_sim_mean.toFixed(2) : "N/A";

    cards += `
      <article class="img-card ${pm.cardClass} ${isCrop ? "is-crop" : ""}">
        <div class="cap">
          <div class="cap-top"><span>${pm.num}. ${pm.title}</span></div>
          <div class="cap-badges">
            <span class="pill ${pm.pillClass}">${pm.badge}</span>
            ${livePillHtml}
          </div>
        </div>
        <div class="img-frame"><img src="${imgSrc}" alt="${pm.num}. ${pm.title} - ${sceneInfo.label}"></div>
        <div class="card-foot">
          <div class="metric-list">
            <span>${deVsOrigLbl}: <strong>${deVsOrig.toFixed(2)}</strong></span>
            <span>ΔE Ideal↔Sim: <strong>${sm.de00_ideal_vs_sim.mean.toFixed(2)}</strong></span>
            <span>Giữ hiệu ứng: <strong>${sm.effect_retention_aligned_pct.toFixed(1)}%</strong></span>
            <span>Da ΔE I↔S: <strong>${skinDe}</strong></span>
          </div>
          <div class="mini-actions">
            <button type="button" class="mini-btn" data-jump-slug="${slug}" data-jump-mode="3col">3 Cột</button>
            <button type="button" class="mini-btn" data-jump-slug="${slug}" data-jump-mode="ab">Trượt A/B</button>
          </div>
        </div>
      </article>`;
  });

  stage.innerHTML = `<div class="${gridClass}">${cards}</div>`;
  stage.querySelectorAll("button[data-jump-slug]").forEach(btn => {
    btn.onclick = () => jumpCandidateMode(btn.dataset.jumpSlug, btn.dataset.jumpMode);
  });
}

function render() {
  const is4Up = curMode === "4up";
  candBtns.classList.toggle("hidden", is4Up);
  fourUpBar.classList.toggle("hidden", !is4Up);

  candBtns.querySelectorAll("button").forEach(b => b.classList.toggle("active", b.dataset.slug === curCand));
  modeBtns.querySelectorAll("button").forEach(b => b.classList.toggle("active", b.dataset.mode === curMode));
  sceneSel.value = curScene;

  srcIdealBtn.classList.toggle("active", fourSource === "ideal");
  srcIdealBtn.setAttribute("aria-pressed", String(fourSource === "ideal"));
  srcSimBtn.classList.toggle("active-warn", fourSource === "sim");
  srcSimBtn.setAttribute("aria-pressed", String(fourSource === "sim"));

  frmFullBtn.classList.toggle("active", fourFrame === "full");
  frmFullBtn.setAttribute("aria-pressed", String(fourFrame === "full"));
  frmCropBtn.classList.toggle("active", fourFrame === "crop");
  frmCropBtn.setAttribute("aria-pressed", String(fourFrame === "crop"));

  lay4Btn.classList.toggle("active", fourLayout === "cols4");
  lay4Btn.setAttribute("aria-pressed", String(fourLayout === "cols4"));
  lay2Btn.classList.toggle("active", fourLayout === "grid2x2");
  lay2Btn.setAttribute("aria-pressed", String(fourLayout === "grid2x2"));

  const sceneInfo = keyScenes.find(s => s.id === curScene) || keyScenes[0];

  if (is4Up) {
    const sourceText = fourSource === "ideal"
      ? "Màu JPEG Lý Tưởng (Phase 12 · 33³ LUT)"
      : "Mô Phỏng BIONZ X (a7c_203 — NOT FW 2.00)";
    const sourceColor = fourSource === "ideal" ? "var(--accent)" : "var(--warn)";
    kpiRow.innerHTML = `
      <div class="kpi"><div class="k">Cảnh đang soi (cùng 1 khung hình)</div><div class="v">${sceneInfo.label}</div></div>
      <div class="kpi"><div class="k">Nguồn màu ô 2 · 3 · 4 (Phím M)</div><div class="v" style="color:${sourceColor}">${sourceText}</div></div>
      <div class="kpi"><div class="k">Khung hình &amp; Bố cục (Phím C / L)</div><div class="v">${fourFrame === "full" ? "Toàn cảnh" : "Crop 1:1 (" + sceneInfo.crop_hint + ")"} · ${fourLayout === "cols4" ? "4 cột ngang" : "Lưới 2×2 lớn"}</div></div>
      <div class="kpi"><div class="k">Vùng kiểm chi tiết</div><div class="v">${sceneInfo.crop_hint} <span class="muted">(${sceneInfo.category})</span></div></div>
    `;
    render4Up(sceneInfo);
    return;
  }

  const c = DATA.candidates[curCand];
  const sm = c.per_scene[curScene];
  const va = c.visual_assets[curScene];

  kpiRow.innerHTML = `
    <div class="kpi"><div class="k">Scene ΔE00 (Ideal vs BIONZ X)</div><div class="v">${sm.de00_ideal_vs_sim.mean.toFixed(2)} <span class="muted">P95 ${sm.de00_ideal_vs_sim.p95.toFixed(2)}</span></div></div>
    <div class="kpi"><div class="k">Effect Retention (Aligned)</div><div class="v">${sm.effect_retention_aligned_pct.toFixed(1)}% <span class="muted">Mag ${sm.effect_retention_mag_pct.toFixed(1)}%</span></div></div>
    <div class="kpi"><div class="k">Contrast L*(P95-P5)</div><div class="v">${sm.contrast_p95_p5.orig} → ${sm.contrast_p95_p5.ideal} → ${sm.contrast_p95_p5.sim}</div></div>
    <div class="kpi"><div class="k">Skin ΔE00 (Ideal vs Sim)</div><div class="v">${sm.regions.skin.valid ? sm.regions.skin.de00_ideal_vs_sim_mean.toFixed(2) : "N/A"}</div></div>
    <div class="kpi"><div class="k">White Cast ΔC (Ideal→Sim)</div><div class="v">${sm.regions.whites.valid ? (sm.regions.whites.ideal_white_cast_dC + " → " + sm.regions.whites.sim_white_cast_dC) : "N/A"}</div></div>
    <div class="kpi"><div class="k">B-Clip px (Orig→Ideal→Sim)</div><div class="v">${sm.clipping_and_crush.b_clip_orig_px} → ${sm.clipping_and_crush.b_clip_ideal_px} → ${sm.clipping_and_crush.b_clip_sim_px}</div></div>
  `;

  if (curMode === "3col") {
    stage.innerHTML = `
      <div class="grid-3">
        <div class="img-card card-orig"><div class="cap"><div class="cap-top"><span>1. JPEG gốc Sony A7C</span><span class="muted">OOC JPEG</span></div></div><div class="img-frame"><img src="${va.orig_full}" alt="Original OOC"></div></div>
        <div class="img-card card-clear"><div class="cap"><div class="cap-top"><span>2. Màu JPEG lý tưởng Phase 12</span><span class="muted">ΔE vs Orig = ${sm.de00_orig_vs_ideal_mean.toFixed(2)}</span></div></div><div class="img-frame"><img src="${va.ideal_full}" alt="Ideal Phase 12"></div></div>
        <div class="img-card card-fl-sig"><div class="cap"><div class="cap-top"><span>3. Mô phỏng BIONZ X (a7c_203)</span><span class="muted">ΔE vs Ideal = ${sm.de00_ideal_vs_sim.mean.toFixed(2)}</span></div></div><div class="img-frame"><img src="${va.sim_full}" alt="BIONZ X Sim"></div></div>
      </div>`;
  } else if (curMode === "crop") {
    stage.innerHTML = `
      <div class="grid-3">
        <div class="img-card card-orig is-crop"><div class="cap"><div class="cap-top"><span>1. JPEG gốc Sony A7C (1:1 Crop)</span><span class="muted">${sceneInfo.crop_hint}</span></div></div><div class="img-frame"><img src="${va.orig_crop}" alt="Original 1:1 Crop"></div></div>
        <div class="img-card card-clear is-crop"><div class="cap"><div class="cap-top"><span>2. Lý Tưởng Phase 12 (1:1 Crop)</span><span class="muted">33³ LUT</span></div></div><div class="img-frame"><img src="${va.ideal_crop}" alt="Ideal 1:1 Crop"></div></div>
        <div class="img-card card-fl-sig is-crop"><div class="cap"><div class="cap-top"><span>3. BIONZ X Sim a7c_203 (1:1 Crop)</span><span class="muted">ΔE = ${sm.de00_ideal_vs_sim.mean.toFixed(2)}</span></div></div><div class="img-frame"><img src="${va.sim_crop}" alt="BIONZ X Sim 1:1 Crop"></div></div>
      </div>`;
  } else if (curMode === "ab") {
    stage.innerHTML = `
      <div class="ab-labels"><span>◀ Trái: Lý Tưởng Phase 12 (33³ LUT)</span><span>Phải: Mô Phỏng BIONZ X (a7c_203 — NOT FW 2.00) ▶</span></div>
      <div class="ab-wrap" id="abBox">
        <img src="${va.sim_full}" alt="BIONZ X Sim">
        <div class="ab-top" id="abTop" style="clip-path: inset(0 ${100 - abPct}% 0 0);">
          <img src="${va.ideal_full}" alt="Ideal Phase 12">
        </div>
        <div class="ab-line" id="abLine" style="left: ${abPct}%;"></div>
      </div>
      <input class="ab-slider" id="abRange" type="range" min="0" max="100" value="${abPct}" aria-label="Thanh trượt so sánh A/B">
    `;
    const rng = document.getElementById("abRange");
    const top = document.getElementById("abTop");
    const line = document.getElementById("abLine");
    rng.oninput = () => {
      abPct = Number(rng.value);
      top.style.clipPath = `inset(0 ${100 - abPct}% 0 0)`;
      line.style.left = `${abPct}%`;
    };
  } else {
    let rows = `<table><thead><tr>
      <th>Scene</th><th>ΔE00 (Ideal vs Sim)</th><th>P95 ΔE00</th><th>Effect Ret % (Aligned)</th>
      <th>Contrast P95-P5 (O→I→S)</th><th>Skin ΔE00</th><th>Sky ΔE00</th><th>Foliage ΔE00</th><th>Flowers ΔE00</th><th>White ΔC (I→S)</th>
    </tr></thead><tbody>`;
    DATA.scenes.forEach(s => {
      const m = c.per_scene[s.id];
      const r = m.regions;
      rows += `<tr>
        <td>${s.label}</td>
        <td>${m.de00_ideal_vs_sim.mean.toFixed(2)}</td>
        <td>${m.de00_ideal_vs_sim.p95.toFixed(2)}</td>
        <td>${m.effect_retention_aligned_pct.toFixed(1)}%</td>
        <td>${m.contrast_p95_p5.orig} → ${m.contrast_p95_p5.ideal} → ${m.contrast_p95_p5.sim}</td>
        <td>${r.skin.valid ? r.skin.de00_ideal_vs_sim_mean.toFixed(2) : "-"}</td>
        <td>${r.sky.valid ? r.sky.de00_ideal_vs_sim_mean.toFixed(2) : "-"}</td>
        <td>${r.foliage.valid ? r.foliage.de00_ideal_vs_sim_mean.toFixed(2) : "-"}</td>
        <td>${r.flowers.valid ? r.flowers.de00_ideal_vs_sim_mean.toFixed(2) : "-"}</td>
        <td>${r.whites.valid ? (r.whites.ideal_white_cast_dC + "→" + r.whites.sim_white_cast_dC) : "-"}</td>
      </tr>`;
    });
    rows += `</tbody></table>`;
    stage.innerHTML = rows;
  }
}

initControls();
renderSummaryTable();
render();
</script>
</body>
</html>
"""
    return (
        template.replace("__SIMULATION_BANNER__", SIMULATION_BANNER)
        .replace("__DEPLOYMENT_GUARD__", DEPLOYMENT_GUARD)
        .replace("__DATA_JSON__", data_json)
    )


def run_phase13_feasibility(
    *,
    dataset_dir: Path = DATASET_DIR,
    review_dir: Path = REVIEW_DIR,
    stride: int = 2,
) -> dict[str, Any]:
    review_dir.mkdir(parents=True, exist_ok=True)
    tables_dir = review_dir / "isp_tables"
    strips_dir = review_dir / "strips"
    crops_dir = review_dir / "crops"
    assets_dir = review_dir / "assets"

    profile = load_oracle_profile()
    all_specs = list(PRIMARY_CANDIDATES) + list(REFERENCE_PHASE9_CANDIDATES)
    primary_slugs = {c["slug"] for c in PRIMARY_CANDIDATES}

    # Pre-load all 10 OOC JPEG scenes once
    scenes_img: dict[str, np.ndarray] = {}
    scenes_crop_box: dict[str, tuple[int, int, int, int]] = {}
    for spec in PHASE11_SCENES:
        sid = str(spec["id"])
        img = _load_png_float(dataset_dir / "ooc_jpeg" / f"{sid}.png")
        scenes_img[sid] = img
        if sid in KEY_VISUAL_SCENE_IDS:
            scenes_crop_box[sid] = _find_smart_crop_box(img, str(spec["crop_hint"]), crop_size=380)
            _save_jpeg_1200(img, assets_dir / f"orig_{sid}.jpg")
            _save_crop_png(img, scenes_crop_box[sid], assets_dir / f"orig_{sid}_crop.png")

    report: dict[str, Any] = {
        "simulation_banner": SIMULATION_BANNER,
        "deployment_status": DEPLOYMENT_GUARD,
        "isp_sync_gate": 0,
        "reused_tools": {
            "bionz_cli_exe": str(BIONZ_CLI),
            "bionz_profile_json": str(A6400_PROFILE_JSON),
            "python_oracle_module": "tools/phase9_color_science.py (apply_bionz_oracle_np)",
        },
        "candidates": {},
        "rendered_strips": [],
        "rendered_crops": [],
    }

    for cspec in all_specs:
        slug = cspec["slug"]
        cube_path = REPO_ROOT / cspec["cube_rel"]
        print(f"[PHASE13] Fitting BIONZ X (a7c_203) on {slug} ({cube_path.name}) ...", flush=True)
        sim_doc = run_bionz_fit_simulation_no_mod(
            cube_path=cube_path,
            mod_name=cspec["mod_name"],
            tables_out_path=tables_dir / f"{slug}_tables.json",
            profile=profile,
        )
        lattice_report = analyze_lattice_and_hardware(cube_path, sim_doc, profile)

        # Load LUT for fast f32 image rendering and apply BIONZ X oracle
        size, tbl_bgr = load_cube_array(cube_path)
        tbl_f32 = tbl_bgr.reshape(-1, 3).astype(np.float32)
        oracle_preset = sim_doc["oracle_preset"]

        per_scene: dict[str, Any] = {}
        visual_assets: dict[str, dict[str, str]] = {}

        for spec in PHASE11_SCENES:
            sid = str(spec["id"])
            img_ooc = scenes_img[sid]
            img_ideal = _apply_lut_fast_f32(img_ooc, tbl_f32, size)
            img_sim = apply_bionz_oracle_np(img_ooc.astype(np.float64), oracle_preset, profile).astype(
                np.float32
            )

            sm = measure_scene_3col(img_ooc, img_ideal, img_sim, stride=stride)
            per_scene[sid] = sm

            if slug in primary_slugs and sid in KEY_VISUAL_SCENE_IDS:
                de_is = sm["de00_ideal_vs_sim"]["mean"]
                de_oi = sm["de00_orig_vs_ideal_mean"]
                ret = sm["effect_retention_aligned_pct"]

                strip_path = strips_dir / f"{slug}_{sid}_3col.png"
                _render_3col_png(
                    [
                        ("1. JPEG goc A7C (Original OOC)", img_ooc),
                        (f"2. Mau JPEG ly tuong Phase 12 (dE vs Orig={de_oi:.2f})", img_ideal),
                        (f"3. Mo phong BIONZ X a7c_203 (dE vs Ideal={de_is:.2f} | Ret={ret:.0f}%)", img_sim),
                    ],
                    title=f"{cspec['label']} | {spec['label']}",
                    subtitle=f"{SIMULATION_BANNER} | {DEPLOYMENT_GUARD}",
                    out_path=strip_path,
                    panel_width=560,
                )
                report["rendered_strips"].append(str(strip_path))

                x1, y1, x2, y2 = scenes_crop_box[sid]
                crop_path = crops_dir / f"{slug}_{sid}_crop1x1.png"
                _render_3col_png(
                    [
                        (f"1. JPEG goc A7C 1:1 ({spec['crop_hint']})", img_ooc[y1:y2, x1:x2]),
                        ("2. Ideal Phase 12 1:1", img_ideal[y1:y2, x1:x2]),
                        (f"3. BIONZ X Sim a7c_203 1:1 (dE={de_is:.2f})", img_sim[y1:y2, x1:x2]),
                    ],
                    title=f"1:1 Crop ({spec['crop_hint']}) | {cspec['label']} | {spec['label']}",
                    subtitle=f"{SIMULATION_BANNER} | {DEPLOYMENT_GUARD}",
                    out_path=crop_path,
                    panel_width=380,
                )
                report["rendered_crops"].append(str(crop_path))

                ideal_full_rel = f"assets/{slug}_{sid}_ideal.jpg"
                sim_full_rel = f"assets/{slug}_{sid}_sim.jpg"
                ideal_crop_rel = f"assets/{slug}_{sid}_ideal_crop.png"
                sim_crop_rel = f"assets/{slug}_{sid}_sim_crop.png"
                _save_jpeg_1200(img_ideal, review_dir / ideal_full_rel)
                _save_jpeg_1200(img_sim, review_dir / sim_full_rel)
                _save_crop_png(img_ideal, scenes_crop_box[sid], review_dir / ideal_crop_rel)
                _save_crop_png(img_sim, scenes_crop_box[sid], review_dir / sim_crop_rel)

                visual_assets[sid] = {
                    "orig_full": f"assets/orig_{sid}.jpg",
                    "ideal_full": ideal_full_rel,
                    "sim_full": sim_full_rel,
                    "orig_crop": f"assets/orig_{sid}_crop.png",
                    "ideal_crop": ideal_crop_rel,
                    "sim_crop": sim_crop_rel,
                    "strip_3col": f"strips/{slug}_{sid}_3col.png",
                    "crop_3col": f"crops/{slug}_{sid}_crop1x1.png",
                }

        agg10 = _aggregate_10_scenes(per_scene)
        report["candidates"][slug] = {
            "meta": {
                **cspec,
                "cube_sha256": _sha256_file(cube_path),
            },
            "lattice": lattice_report,
            "aggregate_10_scenes": agg10,
            "per_scene": per_scene,
            "visual_assets": visual_assets,
        }
        print(
            f"  -> {slug}: Lattice33 mean dE00={lattice_report['lattice_33x33x33_de00']['global']['mean']:.2f} "
            f"(P95={lattice_report['lattice_33x33x33_de00']['global']['p95']:.2f}, "
            f"max={lattice_report['lattice_33x33x33_de00']['global']['max']:.2f}) | "
            f"10-Scene mean dE00(Ideal vs Sim)={agg10['de00_ideal_vs_sim_mean']:.2f} "
            f"(Aligned Ret={agg10['effect_retention_aligned_pct']:.1f}%)",
            flush=True,
        )

    metrics_path = review_dir / "phase13_bionz_metrics.json"
    metrics_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    html_path = review_dir / "index.html"
    html_path.write_text(_render_index_html(report), encoding="utf-8", newline="\n")

    print(
        f"[PHASE13] Done! Wrote {metrics_path} + {html_path} "
        f"({len(report['rendered_strips'])} 3-col strips, {len(report['rendered_crops'])} 1:1 crops)",
        flush=True,
    )
    return report


def rebuild_index_html_only(*, review_dir: Path = REVIEW_DIR) -> Path:
    """Regenerate only index.html from existing phase13_bionz_metrics.json without touching LUTs/JSONs/images."""
    metrics_path = review_dir / "phase13_bionz_metrics.json"
    if not metrics_path.is_file():
        raise FileNotFoundError(f"Missing existing metrics JSON for HTML-only rebuild: {metrics_path}")
    report = json.loads(metrics_path.read_text(encoding="utf-8"))

    missing_assets: list[str] = []
    for cspec in PRIMARY_CANDIDATES:
        slug = cspec["slug"]
        va_map = report["candidates"][slug].get("visual_assets", {})
        for sid in KEY_VISUAL_SCENE_IDS:
            va = va_map.get(sid, {})
            for key in ("orig_full", "ideal_full", "sim_full", "orig_crop", "ideal_crop", "sim_crop"):
                rel = va.get(key)
                if not rel or not (review_dir / rel).is_file():
                    missing_assets.append(f"{slug}/{sid}/{key}: {rel}")
    if missing_assets:
        raise FileNotFoundError(
            "Cannot rebuild HTML-only; missing visual assets:\n" + "\n".join(missing_assets[:10])
        )

    html_path = review_dir / "index.html"
    html_path.write_text(_render_index_html(report), encoding="utf-8", newline="\n")
    print(f"[PHASE13] HTML-only rebuild complete -> {html_path} (0 images/JSONs/LUTs modified)", flush=True)
    return html_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stride", type=int, default=2, help="Pixel stride for 10-scene Lab metrics (default: 2)")
    parser.add_argument(
        "--rebuild-html-only",
        action="store_true",
        help="Regenerate only index.html from existing phase13_bionz_metrics.json without re-running BIONZ X fitting or modifying images/JSONs",
    )
    args = parser.parse_args(argv)
    if args.rebuild_html_only:
        rebuild_index_html_only()
        return 0
    run_phase13_feasibility(stride=args.stride)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
