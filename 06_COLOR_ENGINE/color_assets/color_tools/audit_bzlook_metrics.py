"""Phase 15 Closeout — Deterministic Copy-Only `.bzlook` Quantitative Verification Script.

Strictly offline, read-only on frozen assets. Unpacks copy-only `.bzlook` archives in
`work/phase15-bzlook-trial/presets/`, parses `compiled/a7c_203.bin` (`BZLK` v1, 2,555 bytes)
with CRC32 & table parity verification against `clear_tables.json` / `fl_tables.json`,
and evaluates the verified AlphaPrism `bionz_core::oracle` forward pipeline against the
unpacked frozen 33^3 `.cube` LUTs across all 35,937 lattice nodes.

EXPERIMENTAL — A7C FW 2.03 HARDWARE-LIMIT SIMULATION ONLY — NOT COMPATIBLE WITH FW 2.00.
REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0 | 0 .mod files.
"""
from __future__ import annotations

import hashlib
import json
import struct
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path
from typing import Any

import numpy as np

TRIAL_DIR = Path(__file__).resolve().parent
WORK_ROOT = TRIAL_DIR.parent
PROJECT_ROOT = WORK_ROOT.parent
REPO_ROOT = PROJECT_ROOT / "outputs" / "Sony-A7C-Custom-Look"
IVICA_SRC = WORK_ROOT / "phase6-build" / "ivica00-src"
ISP_STUDIO = IVICA_SRC / "apps" / "isp-studio"
OUT_JSON = TRIAL_DIR / "bzlook_closeout_metrics.json"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.phase9_color_science import (  # noqa: E402
    BIONZ_CLI,
    apply_bionz_oracle_np,
    apply_cube_trilinear_np,
    ciede2000_np,
    load_oracle_profile,
    parse_cube,
    srgb_to_cielab_np,
)


PRESET_SPECS: tuple[dict[str, str], ...] = (
    {
        "slug": "HOANG_CLEAR_v5_Commercial",
        "display_name": "HOANG CLEAR v5 Commercial",
        "bzlook": "presets/hoang_clear_v5_commercial.bzlook",
        "tables_json": "clear_tables.json",
        "frozen_cube_rel": "lut/CLEAR/jpeg_first_05/HOANG_CLEAR_v5_Commercial_JPEG_33.cube",
    },
    {
        "slug": "HOANG_FL_v5_SoftFilm",
        "display_name": "HOANG FL-inspired v5 Soft Film",
        "bzlook": "presets/hoang_fl_v5_softfilm.bzlook",
        "tables_json": "fl_tables.json",
        "frozen_cube_rel": "lut/FL_INSPIRED/v5_candidates/HOANG_FL_v5_SoftFilm_JPEG_33.cube",
    },
)

# ColorChecker & portrait skin anchors in sRGB [0..255]
SKIN_ANCHORS_SRGB_U8: tuple[tuple[str, tuple[int, int, int]], ...] = (
    ("CC_01_Dark_Skin", (115, 82, 68)),
    ("CC_02_Light_Skin", (194, 150, 130)),
    ("Portrait_VN_Fair", (226, 190, 168)),
    ("Portrait_VN_Natural", (204, 162, 136)),
    ("Portrait_VN_Warm", (186, 141, 112)),
    ("Portrait_VN_Shadow", (142, 102, 82)),
)

HUE_SECTORS: tuple[tuple[str, float, float], ...] = (
    ("Red (345-15)", 345.0, 15.0),
    ("Red-Orange (15-45)", 15.0, 45.0),
    ("Orange-Yellow (45-75)", 45.0, 75.0),
    ("Yellow (75-105)", 75.0, 105.0),
    ("Yellow-Green (105-135)", 105.0, 135.0),
    ("Green (135-165)", 135.0, 165.0),
    ("Cyan-Green (165-195)", 165.0, 195.0),
    ("Cyan (195-225)", 195.0, 225.0),
    ("Sky-Blue (225-255)", 225.0, 255.0),
    ("Blue-Violet (255-285)", 255.0, 285.0),
    ("Violet-Magenta (285-315)", 285.0, 315.0),
    ("Magenta-Red (315-345)", 315.0, 345.0),
)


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


def _hue_sector_name(h_deg: float, c_star: float) -> str:
    if c_star < 5.0:
        return "Neutral (C*<5)"
    h = h_deg % 360.0
    for name, lo, hi in HUE_SECTORS:
        if lo > hi:
            if h >= lo or h < hi:
                return name
        elif lo <= h < hi:
            return name
    return "Unknown"


def _parse_bzlk_v1(blob: bytes) -> dict[str, Any]:
    """Strictly parse a 2,555-byte BZLK v1 binary payload and verify CRC32."""
    expected_len = 2555
    if len(blob) != expected_len:
        raise ValueError(f"Expected BZLK v1 length {expected_len}, got {len(blob)}")
    magic = blob[0:4]
    if magic != b"BZLK":
        raise ValueError(f"Invalid magic: {magic!r}")
    crc_stored = struct.unpack_from("<I", blob, len(blob) - 4)[0]
    crc_calc = zlib.crc32(blob[:-4]) & 0xFFFFFFFF
    if crc_stored != crc_calc:
        raise ValueError(f"CRC32 mismatch: stored={crc_stored:#010x} calc={crc_calc:#010x}")

    off = 4
    version = struct.unpack_from("<H", blob, off)[0]
    off += 2
    if version != 1:
        raise ValueError(f"Expected BZLK version 1, got {version}")
    target_key = blob[off : off + 32].split(b"\x00", 1)[0].decode("ascii")
    off += 32
    avcam_sha256 = blob[off : off + 32].hex()
    off += 32
    flags, lut_level = struct.unpack_from("<IH", blob, off)
    off += 6

    ec = list(struct.unpack_from("<96I", blob, off))
    off += 96 * 4
    fc = list(struct.unpack_from("<96H", blob, off))
    off += 96 * 2
    a0 = list(struct.unpack_from("<9h", blob, off))
    off += 9 * 2
    a1 = list(struct.unpack_from("<9h", blob, off))
    off += 9 * 2
    b2 = list(struct.unpack_from("<9h", blob, off))
    off += 9 * 2
    refadr_raw = list(blob[off : off + 1215])
    off += 1215

    stock_ec = list(struct.unpack_from("<96I", blob, off))
    off += 96 * 4
    stock_fc = list(struct.unpack_from("<96H", blob, off))
    off += 96 * 2
    stock_a0 = list(struct.unpack_from("<9h", blob, off))
    off += 9 * 2
    stock_a1 = list(struct.unpack_from("<9h", blob, off))
    off += 9 * 2
    stock_b2 = list(struct.unpack_from("<9h", blob, off))
    off += 9 * 2
    assert off == len(blob) - 4, f"Offset mismatch: {off} != {len(blob) - 4}"

    # Unpack planar RefAdr (3 planes x 405 nodes) to interleaved signed i8 (405 x 3)
    nodes = 405
    delta_interleaved: list[int] = []
    for node in range(nodes):
        for plane in range(3):
            bval = refadr_raw[plane * nodes + node]
            sval = bval - 256 if bval >= 128 else bval
            delta_interleaved.append(sval)

    return {
        "bytes": len(blob),
        "magic": "BZLK",
        "version": version,
        "target_key": target_key,
        "avcam_sha256": avcam_sha256,
        "flags": flags,
        "lut_level": lut_level,
        "crc32_hex": f"{crc_stored:#010x}",
        "crc32_valid": True,
        "ec": ec,
        "fc": fc,
        "a0": a0,
        "a1": a1,
        "b2": b2,
        "refadr": refadr_raw,
        "delta_unpacked_i8": delta_interleaved,
        "stock_ec": stock_ec,
        "stock_fc": stock_fc,
        "stock_a0": stock_a0,
        "stock_a1": stock_a1,
        "stock_b2": stock_b2,
    }


def _collect_tool_versions() -> dict[str, Any]:
    git_head = subprocess.run(
        ["git", "-C", str(IVICA_SRC), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        check=True,
    ).stdout.strip()
    git_oneline = subprocess.run(
        ["git", "-C", str(IVICA_SRC), "log", "-n", "1", "--oneline"],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        check=True,
    ).stdout.strip()

    ws_toml = (ISP_STUDIO / "Cargo.toml").read_text(encoding="utf-8")
    ws_ver = "unknown"
    ws_edition = "unknown"
    ws_license = "unknown"
    for line in ws_toml.splitlines():
        s = line.strip()
        if s.startswith("version ="):
            ws_ver = s.split("=", 1)[1].strip().strip('"')
        elif s.startswith("edition ="):
            ws_edition = s.split("=", 1)[1].strip().strip('"')
        elif s.startswith("license ="):
            ws_license = s.split("=", 1)[1].strip().strip('"')

    cli_ver_res = subprocess.run(
        [str(BIONZ_CLI), "--version"],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        check=False,
    )

    crates: dict[str, str] = {}
    for name in (
        "bionz-core",
        "bionz-preset",
        "bionz-fit",
        "bionz-target",
        "bionz-raw",
        "bionz-compare",
        "bionz-gpu",
        "bionz-cli",
        "bionz-app",
    ):
        p = ISP_STUDIO / "crates" / name / "Cargo.toml"
        if p.is_file():
            txt = p.read_text(encoding="utf-8")
            crates[name] = ws_ver if "version.workspace = true" in txt else "custom"

    return {
        "upstream_repo": "AlphaPrism-dev/prism-research (local checkout ivica00-src)",
        "git_commit_full": git_head,
        "git_commit_short": git_head[:7],
        "git_log_oneline": git_oneline,
        "workspace_package_version": ws_ver,
        "rust_edition": ws_edition,
        "license": ws_license,
        "crates": crates,
        "key_deps": {"rawler": "0.8", "eframe": "0.31", "wgpu": "24"},
        "bionz_cli_version_flag_exit_code": int(cli_ver_res.returncode),
        "bionz_cli_version_flag_note": "bionz-cli does not implement --version (clap exit=2); workspace version 0.1.0 @ commit "
        + git_head[:7],
    }


def _oracle_internal_clamping(
    rgb: np.ndarray, oracle_preset: dict[str, Any], profile: dict[str, Any]
) -> dict[str, Any]:
    """Measure exact intermediate clamping in Stage 2 (CCM Q10) and Stage 3 (post-RefAdr RGB)."""
    pts = np.clip(np.asarray(rgb, dtype=np.float64), 0.0, 1.0).reshape(-1, 3)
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

    # Stage 1: Gamma
    quant = 1 << 16
    pos = pts * float(gamma_size - 1)
    i0 = np.minimum(np.floor(pos).astype(np.int64), gamma_size - 2)
    frac = np.rint((pos - i0) * float(quant)).astype(np.int64)
    g_codes = (gamma[i0] * (quant - frac) + gamma[i0 + 1] * frac + (quant // 2)) // quant

    # Stage 2: CCM Q10 pre-clamp vs post-clamp
    acc = g_codes @ matrix.T
    m_raw = (acc + (matrix_q // 2)) // matrix_q
    ccm_under = m_raw < 0
    ccm_over = m_raw > gamma_max_val
    m_codes = np.clip(m_raw, 0, gamma_max_val)
    mid = m_codes.astype(np.float64) / float(gamma_max_val)

    # Stage 3: YCbCr -> RefAdr -> RGB pre-clamp
    yn = kr * mid[:, 0] + kg * mid[:, 1] + kb * mid[:, 2]
    cb = (mid[:, 2] - yn) / (2.0 * (1.0 - kb))
    cr = (mid[:, 0] - yn) / (2.0 * (1.0 - kr))
    y_v, cb_v, cr_v = yn * y_scale, cb * y_scale, cr * y_scale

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
    d00 = table[iy0, icb0, icr0] * (1.0 - fcr) + table[iy0, icb0, icr1] * fcr
    d01 = table[iy0, icb1, icr0] * (1.0 - fcr) + table[iy0, icb1, icr1] * fcr
    d10 = table[iy1, icb0, icr0] * (1.0 - fcr) + table[iy1, icb0, icr1] * fcr
    d11 = table[iy1, icb1, icr0] * (1.0 - fcr) + table[iy1, icb1, icr1] * fcr
    d_out = (d00 * (1.0 - fcb) + d01 * fcb) * (1.0 - fy) + (d10 * (1.0 - fcb) + d11 * fcb) * fy

    y_out = (y_v + d_out[:, 0]) / y_scale
    cb_out = (cb_v + d_out[:, 1]) / y_scale
    cr_out = (cr_v + d_out[:, 2]) / y_scale
    b_out = y_out + 2.0 * (1.0 - kb) * cb_out
    r_out = y_out + 2.0 * (1.0 - kr) * cr_out
    g_out = (y_out - kr * r_out - kb * b_out) / kg
    rgb_raw = np.stack([r_out, g_out, b_out], axis=-1)

    n = float(pts.shape[0])
    return {
        "stage2_ccm_underflow_any_pct": round(float(np.mean(np.any(ccm_under, axis=1)) * 100.0), 4),
        "stage2_ccm_overflow_any_pct": round(float(np.mean(np.any(ccm_over, axis=1)) * 100.0), 4),
        "stage2_ccm_underflow_per_ch_nodes": [int(np.sum(ccm_under[:, c])) for c in range(3)],
        "stage2_ccm_overflow_per_ch_nodes": [int(np.sum(ccm_over[:, c])) for c in range(3)],
        "stage3_post_refadr_underflow_any_pct": round(
            float(np.mean(np.any(rgb_raw < 0.0, axis=1)) * 100.0), 4
        ),
        "stage3_post_refadr_overflow_any_pct": round(
            float(np.mean(np.any(rgb_raw > 1.0, axis=1)) * 100.0), 4
        ),
        "stage3_post_refadr_underflow_per_ch_nodes": [
            int(np.sum(rgb_raw[:, c] < 0.0)) for c in range(3)
        ],
        "stage3_post_refadr_overflow_per_ch_nodes": [
            int(np.sum(rgb_raw[:, c] > 1.0)) for c in range(3)
        ],
        "stage3_min_unclamped_rgb": [round(float(np.min(rgb_raw[:, c])), 5) for c in range(3)],
        "stage3_max_unclamped_rgb": [round(float(np.max(rgb_raw[:, c])), 5) for c in range(3)],
        "total_nodes": int(n),
    }


def _audit_one_preset(spec: dict[str, str], profile: dict[str, Any]) -> dict[str, Any]:
    bz_path = TRIAL_DIR / spec["bzlook"]
    tables_path = TRIAL_DIR / spec["tables_json"]
    frozen_cube_path = REPO_ROOT / spec["frozen_cube_rel"]

    tables_doc = json.loads(tables_path.read_text(encoding="utf-8"))
    frozen_cube_sha = hashlib.sha256(frozen_cube_path.read_bytes()).hexdigest()

    with zipfile.ZipFile(bz_path, "r") as zf:
        members = sorted(zf.namelist())
        look_toml = zf.read("look.toml").decode("utf-8")
        cube_bytes = zf.read("intent/look.cube")
        bzlk_bytes = zf.read("compiled/a7c_203.bin")
        fit_json = json.loads(zf.read("compiled/a7c_203.json").decode("utf-8"))

    unpacked_cube_sha = hashlib.sha256(cube_bytes).hexdigest()
    assert unpacked_cube_sha == frozen_cube_sha, "Unpacked cube SHA-256 != frozen cube SHA-256"
    assert unpacked_cube_sha == tables_doc["cube_sha256"], "Unpacked cube SHA-256 != tables JSON"

    bzlk = _parse_bzlk_v1(bzlk_bytes)

    # Strict byte/table parity check against tables_json
    tbl_ref = tables_doc["tables"]
    parity_checks: dict[str, bool] = {}
    for field in ("avcam_sha256", "ec", "fc", "a0", "a1", "b2", "refadr", "stock_ec", "stock_fc", "stock_a0", "stock_a1", "stock_b2"):
        parity_checks[field] = bzlk[field] == tbl_ref[field]
    parity_checks["refadr_unpacked_eq_oracle_delta"] = (
        bzlk["delta_unpacked_i8"] == tables_doc["oracle_preset"]["delta"]
    )
    if not all(parity_checks.values()):
        raise RuntimeError(f"BZLK parity failure for {spec['slug']}: {parity_checks}")

    # Parse unpacked .cube directly from .bzlook ZIP
    size, dmin, dmax, cube_table = parse_cube(cube_bytes.decode("utf-8"))
    assert size == 33 and dmin == (0.0, 0.0, 0.0) and dmax == (1.0, 1.0, 1.0)
    tbl_bgr = np.asarray(cube_table, dtype=np.float64).reshape(size, size, size, 3)

    oracle_preset = {
        "gamma": tables_doc["oracle_preset"]["gamma"],
        "matrix": tables_doc["oracle_preset"]["matrix"],
        "delta": bzlk["delta_unpacked_i8"],
    }

    # 9^3 verification against bionz-fit report in compiled/a7c_203.json
    vals9 = np.linspace(0.0, 1.0, 9, dtype=np.float64)
    bb9, gg9, rr9 = np.meshgrid(vals9, vals9, vals9, indexing="ij")
    u9 = np.stack([rr9, gg9, bb9], axis=-1).reshape(-1, 3)
    ideal9 = apply_cube_trilinear_np(u9, size, tbl_bgr)
    sim9 = apply_bionz_oracle_np(u9, oracle_preset, profile)
    de9 = ciede2000_np(srgb_to_cielab_np(ideal9), srgb_to_cielab_np(sim9))
    fit9_diff = abs(float(np.mean(de9)) - float(fit_json["mean_de00"]))
    if fit9_diff > 1e-5:
        raise RuntimeError(f"9^3 oracle mismatch: {fit9_diff}")

    # Full 33^3 evaluation (35,937 lattice nodes)
    vals33 = np.linspace(0.0, 1.0, size, dtype=np.float64)
    bb, gg, rr = np.meshgrid(vals33, vals33, vals33, indexing="ij")
    u33 = np.stack([rr, gg, bb], axis=-1).reshape(-1, 3)
    ideal33 = tbl_bgr.reshape(-1, 3)
    sim33 = apply_bionz_oracle_np(u33, oracle_preset, profile)

    lab_u = srgb_to_cielab_np(u33)
    lab_id = srgb_to_cielab_np(ideal33)
    lab_sm = srgb_to_cielab_np(sim33)
    de33 = ciede2000_np(lab_id, lab_sm)

    L_u, a_u, b_u = lab_u[:, 0], lab_u[:, 1], lab_u[:, 2]
    C_u = np.hypot(a_u, b_u)
    h_u = np.degrees(np.arctan2(b_u, a_u)) % 360.0

    # Semantic color regions (documented exact CIELAB LCh filters on input u33)
    m_skin = (h_u >= 15.0) & (h_u <= 48.0) & (L_u >= 35.0) & (L_u <= 85.0) & (C_u >= 8.0) & (C_u <= 45.0)
    m_white_c5 = (L_u >= 80.0) & (C_u <= 5.0)
    m_white_c6 = (L_u >= 80.0) & (C_u <= 6.0)
    m_green = (h_u >= 75.0) & (h_u <= 155.0) & (L_u >= 15.0) & (L_u <= 75.0) & (C_u >= 10.0)
    m_sky = (h_u >= 200.0) & (h_u <= 275.0) & (L_u >= 55.0) & (L_u <= 95.0) & (C_u >= 3.0)

    # Neutral ramp (R=G=B, 256 steps)
    ramp = np.repeat(np.arange(256, dtype=np.float64)[:, None] / 255.0, 3, axis=1)
    id_ramp = apply_cube_trilinear_np(ramp, size, tbl_bgr)
    sm_ramp = apply_bionz_oracle_np(ramp, oracle_preset, profile)
    lab_id_r = srgb_to_cielab_np(id_ramp)
    lab_sm_r = srgb_to_cielab_np(sm_ramp)
    de_ramp = ciede2000_np(lab_id_r, lab_sm_r)
    c_id_r = np.hypot(lab_id_r[:, 1], lab_id_r[:, 2])
    c_sm_r = np.hypot(lab_sm_r[:, 1], lab_sm_r[:, 2])

    # Skin ColorChecker + Vietnamese portrait anchors
    anchor_rows = []
    anchor_des = []
    for name, rgb8 in SKIN_ANCHORS_SRGB_U8:
        pt = np.asarray([[rgb8[0] / 255.0, rgb8[1] / 255.0, rgb8[2] / 255.0]], dtype=np.float64)
        p_id = apply_cube_trilinear_np(pt, size, tbl_bgr)[0]
        p_sm = apply_bionz_oracle_np(pt, oracle_preset, profile)[0]
        l_id = srgb_to_cielab_np(p_id[None, :])[0]
        l_sm = srgb_to_cielab_np(p_sm[None, :])[0]
        de_v = float(ciede2000_np(l_id[None, :], l_sm[None, :])[0])
        anchor_des.append(de_v)
        anchor_rows.append(
            {
                "anchor": name,
                "in_rgb_u8": list(rgb8),
                "ideal_rgb_u8": [int(round(v * 255)) for v in p_id],
                "sim_rgb_u8": [int(round(v * 255)) for v in p_sm],
                "de00": round(de_v, 4),
            }
        )

    # Hue-sector breakdown (for worst-error pockets)
    hue_sector_stats: list[dict[str, Any]] = []
    m_neut_all = C_u < 5.0
    hue_sector_stats.append({"sector": "Neutral (C*<5)", **_stats(de33[m_neut_all])})
    for sname, lo, hi in HUE_SECTORS:
        if lo > hi:
            ms = (C_u >= 5.0) & ((h_u >= lo) | (h_u < hi))
        else:
            ms = (C_u >= 5.0) & (h_u >= lo) & (h_u < hi)
        hue_sector_stats.append({"sector": sname, **_stats(de33[ms])})
    hue_sector_stats_sorted = sorted(
        hue_sector_stats, key=lambda r: (r["p95"] or 0.0, r["mean"] or 0.0), reverse=True
    )

    # Top 10 worst lattice nodes
    worst_idx = np.argsort(de33)[-10:][::-1]
    worst_nodes = []
    for idx in worst_idx:
        worst_nodes.append(
            {
                "in_rgb": [round(float(v), 4) for v in u33[idx]],
                "in_rgb_u8": [int(round(float(v) * 255)) for v in u33[idx]],
                "ideal_rgb": [round(float(v), 4) for v in ideal33[idx]],
                "sim_rgb": [round(float(v), 4) for v in sim33[idx]],
                "in_LCh": [
                    round(float(L_u[idx]), 2),
                    round(float(C_u[idx]), 2),
                    round(float(h_u[idx]), 1),
                ],
                "hue_sector": _hue_sector_name(float(h_u[idx]), float(C_u[idx])),
                "de00": round(float(de33[idx]), 4),
            }
        )

    # Gamut limits & per-channel clipping
    ch_names = ("R", "G", "B")
    id_u8 = np.rint(ideal33 * 255.0).astype(np.int64)
    sm_u8 = np.rint(sim33 * 255.0).astype(np.int64)
    per_channel_clip: dict[str, Any] = {}
    for c, cname in enumerate(ch_names):
        id_lo = ideal33[:, c] <= 0.0
        sm_lo = sim33[:, c] <= 0.0
        id_hi = ideal33[:, c] >= 1.0
        sm_hi = sim33[:, c] >= 1.0
        per_channel_clip[cname] = {
            "ideal_exact_0_pct": round(float(np.mean(id_lo) * 100.0), 4),
            "sim_exact_0_pct": round(float(np.mean(sm_lo) * 100.0), 4),
            "ideal_exact_1_pct": round(float(np.mean(id_hi) * 100.0), 4),
            "sim_exact_1_pct": round(float(np.mean(sm_hi) * 100.0), 4),
            "ideal_u8_0_pct": round(float(np.mean(id_u8[:, c] == 0) * 100.0), 4),
            "sim_u8_0_pct": round(float(np.mean(sm_u8[:, c] == 0) * 100.0), 4),
            "ideal_u8_255_pct": round(float(np.mean(id_u8[:, c] == 255) * 100.0), 4),
            "sim_u8_255_pct": round(float(np.mean(sm_u8[:, c] == 255) * 100.0), 4),
            "newly_clipped_u8_0_nodes": int(np.sum((sm_u8[:, c] == 0) & (id_u8[:, c] > 0))),
            "newly_clipped_u8_255_nodes": int(np.sum((sm_u8[:, c] == 255) & (id_u8[:, c] < 255))),
        }

    # Hardware table bounds: RefAdr, EC, FC, CCM
    delta_arr = np.asarray(bzlk["delta_unpacked_i8"], dtype=np.int64).reshape(5, 9, 9, 3)
    ec_arr = np.asarray(bzlk["ec"], dtype=np.int64)
    fc_arr = np.asarray(bzlk["fc"], dtype=np.int64)
    mat_q10 = np.asarray(oracle_preset["matrix"], dtype=np.int64).reshape(3, 3)
    gamma_arr = np.asarray(oracle_preset["gamma"], dtype=np.int64)

    hw_bounds = {
        "refadr_5x9x9_i8_range": [-64, 63],
        "refadr_dY_minmax": [int(np.min(delta_arr[..., 0])), int(np.max(delta_arr[..., 0]))],
        "refadr_dCb_minmax": [int(np.min(delta_arr[..., 1])), int(np.max(delta_arr[..., 1]))],
        "refadr_dCr_minmax": [int(np.min(delta_arr[..., 2])), int(np.max(delta_arr[..., 2]))],
        "refadr_exact_rail_entries": int(np.sum((delta_arr <= -64) | (delta_arr >= 63))),
        "refadr_near_rail_ge_56_entries": int(np.sum(np.abs(delta_arr) >= 56)),
        "refadr_clamped_nodes_bionz_fit": int(fit_json["clamped_nodes"]),
        "refadr_at_rail_nodes_bionz_fit": int(fit_json["at_rail_nodes"]),
        "ec_96_u32_minmax": [int(np.min(ec_arr)), int(np.max(ec_arr))],
        "ec_monotone": bool(np.all(np.diff(ec_arr) >= 0)),
        "ec_saturated_top_knots": int(np.sum(ec_arr == ec_arr[-1])),
        "fc_96_u16_minmax": [int(np.min(fc_arr)), int(np.max(fc_arr))],
        "fc_monotone": bool(np.all(np.diff(fc_arr) >= 0)),
        "fc_saturated_1023_knots": int(np.sum(fc_arr == 1023)),
        "oracle_gamma_96_12bit_minmax": [int(np.min(gamma_arr)), int(np.max(gamma_arr))],
        "oracle_gamma_monotone": bool(np.all(np.diff(gamma_arr) >= 0)),
        "ccm_q10_row_sums": [int(v) for v in np.sum(mat_q10, axis=1)],
        "ccm_a0_row_sums": [int(sum(bzlk["a0"][r * 3 : r * 3 + 3])) for r in range(3)],
        "ccm_a1_row_sums": [int(sum(bzlk["a1"][r * 3 : r * 3 + 3])) for r in range(3)],
        "ccm_b2_row_sums": [int(sum(bzlk["b2"][r * 3 : r * 3 + 3])) for r in range(3)],
    }

    return {
        "slug": spec["slug"],
        "display_name": spec["display_name"],
        "container": {
            "bzlook_file": spec["bzlook"],
            "zip_bytes": bz_path.stat().st_size,
            "zip_members": members,
            "cube_sha256": unpacked_cube_sha,
            "cube_matches_frozen_sha256": True,
            "bzlk_v1_bytes": bzlk["bytes"],
            "bzlk_target_key": bzlk["target_key"],
            "bzlk_avcam_sha256": bzlk["avcam_sha256"],
            "bzlk_flags": bzlk["flags"],
            "bzlk_lut_level": bzlk["lut_level"],
            "bzlk_crc32": bzlk["crc32_hex"],
            "bzlk_crc32_valid": bzlk["crc32_valid"],
            "table_parity_vs_json": parity_checks,
            "all_table_parity_ok": all(parity_checks.values()),
            "look_toml_lines": look_toml.strip().splitlines(),
        },
        "fit_9x9x9_crosscheck": {
            "bionz_fit_json": fit_json,
            "python_oracle_9x9x9": _stats(de9),
            "mean_abs_diff": round(fit9_diff, 9),
            "verified_match": True,
        },
        "full_33x33x33_de00": _stats(de33),
        "semantic_regions_de00": {
            "filter_rules_cielab_d65": {
                "skin_tones": "CIELAB D65 on input u33: h in [15, 48] deg, L* in [35, 85], C* in [8, 45]",
                "neutral_ramp_256": "Exact achromatic ramp R=G=B in {0/255 .. 255/255} (256 steps)",
                "neutral_white_lattice_c5": "CIELAB D65 on input u33: L* >= 80, C* <= 5",
                "neutral_white_lattice_c6": "CIELAB D65 on input u33: L* >= 80, C* <= 6",
                "greens": "CIELAB D65 on input u33: h in [75, 155] deg, L* in [15, 75], C* >= 10",
                "sky_blues": "CIELAB D65 on input u33: h in [200, 275] deg, L* in [55, 95], C* >= 3",
            },
            "skin_tones_lattice": _stats(de33[m_skin]),
            "skin_tones_anchors_6": {
                "summary": _stats(np.asarray(anchor_des, dtype=np.float64)),
                "anchors": anchor_rows,
            },
            "neutral_ramp_256": {
                **_stats(de_ramp),
                "ideal_max_C_star": round(float(np.max(c_id_r)), 4),
                "sim_max_C_star": round(float(np.max(c_sm_r)), 4),
                "sim_luma_monotone": bool(
                    np.all(
                        np.diff(
                            0.2126 * sm_ramp[:, 0] + 0.7152 * sm_ramp[:, 1] + 0.0722 * sm_ramp[:, 2]
                        )
                        >= -1e-9
                    )
                ),
            },
            "neutral_white_lattice_c5": _stats(de33[m_white_c5]),
            "neutral_white_lattice_c6": _stats(de33[m_white_c6]),
            "greens_lattice": _stats(de33[m_green]),
            "sky_blues_lattice": _stats(de33[m_sky]),
        },
        "worst_error_analysis": {
            "max_error_node": worst_nodes[0],
            "top_10_worst_nodes": worst_nodes,
            "hue_sectors_ranked_by_p95": hue_sector_stats_sorted,
        },
        "gamut_and_clipping": {
            "any_channel_ideal_exact_0_pct": round(float(np.mean(np.any(ideal33 <= 0.0, axis=1)) * 100.0), 4),
            "any_channel_sim_exact_0_pct": round(float(np.mean(np.any(sim33 <= 0.0, axis=1)) * 100.0), 4),
            "any_channel_ideal_exact_1_pct": round(float(np.mean(np.any(ideal33 >= 1.0, axis=1)) * 100.0), 4),
            "any_channel_sim_exact_1_pct": round(float(np.mean(np.any(sim33 >= 1.0, axis=1)) * 100.0), 4),
            "any_channel_ideal_u8_0_pct": round(float(np.mean(np.any(id_u8 == 0, axis=1)) * 100.0), 4),
            "any_channel_sim_u8_0_pct": round(float(np.mean(np.any(sm_u8 == 0, axis=1)) * 100.0), 4),
            "any_channel_ideal_u8_255_pct": round(float(np.mean(np.any(id_u8 == 255, axis=1)) * 100.0), 4),
            "any_channel_sim_u8_255_pct": round(float(np.mean(np.any(sm_u8 == 255, axis=1)) * 100.0), 4),
            "per_channel": per_channel_clip,
            "internal_pipeline_clamping": _oracle_internal_clamping(u33, oracle_preset, profile),
            "hardware_table_bounds": hw_bounds,
        },
    }


def main() -> int:
    profile = load_oracle_profile()
    tool_versions = _collect_tool_versions()

    results = {}
    for spec in PRESET_SPECS:
        results[spec["slug"]] = _audit_one_preset(spec, profile)

    report = {
        "schema_version": "phase15-bzlook-closeout/1.0",
        "warning": "EXPERIMENTAL — A7C FW 2.03 HARDWARE-LIMIT SIMULATION ONLY — NOT COMPATIBLE WITH FW 2.00",
        "deployment_guard": "REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0 | 0 .mod files",
        "alphaprism_toolchain": tool_versions,
        "transforms_lost_or_altered": [
            {
                "category": "3D LUT Grid Downsampling (33^3 -> 5x9x9 RefAdr + 1D Gamma + 3x3 CCM)",
                "detail": "Ideal 33x33x33 (35,937 nodes, float64 trilinear sRGB) is decomposed into a monochrome 96-knot 12-bit 1D curve (EC/FC), a global 3x3 Q10 matrix (A0/A1/B2), and a coarse 5x9x9 (405-node) YCbCr residual table with signed 7-bit integer deltas [-64, +63]. High-frequency local hue/chroma curvature between the 5 Y and 9x9 CbCr knots is smoothed.",
            },
            {
                "category": "Neutral-Axis Coupling & Highlight/Shadow Split-Tone Approximation",
                "detail": "Because 1D gamma is monochrome (shared across R/G/B) and CCM rows sum to 1024 (preserving neutral gray), any subtle luminance-dependent neutral tint or shadow/highlight split-toning must be carried entirely by the 5-level YCbCr center column (Cb=0, Cr=0), introducing small interpolation residuals across 256 gray levels.",
            },
            {
                "category": "Intermediate Clamping (Stage 2 CCM Q10 & Stage 3 YCbCr->RGB)",
                "detail": "Stage 2 clamps matrix output codes strictly to [0, 4095] before YCbCr conversion, and Stage 3 clamps final YCbCr->RGB back to [0, 1], altering saturated gamut-boundary corners where CCM overshoots or RefAdr pushes channels past rails.",
            },
            {
                "category": "Zero Spatial / Local Operators",
                "detail": "BZLK v1 Photo Still-JPEG tables encode purely point-wise color transforms (EC/FC, CCM, RefAdr). No spatial halation, local contrast, clarity, grain, or DCV PSF modification is stored in these presets.",
            },
            {
                "category": "Upstream LCC1 Open Items vs Sony Create3DLUT",
                "detail": "Upstream AlphaPrism commit 69cbf6918 leaves BIONZ_CC_CH_COEF8 and BIONZ_CC_CH_LUT3D as Remaining Open Items due to chroma bugs; practical on-camera paths still rely on stock coef8 + Sony Create3DLUT (write_refadr) and remain blocked on ILCE-7C FW 2.00.",
            },
            {
                "category": "Target Mismatch (Conditional a7c_203 vs Unverified ILCE-7C FW 2.00)",
                "detail": "Compiled tables target a7c_203 (FW 2.03 hardware-limit simulation only); ILCE-7C FW 2.00 (key='a7c') intentionally fails closed (addresses_known=false) and its stock FC/EC/cam_to_srgb parity on real paired ARW+JPEG files remains [UNVERIFIED].",
            },
        ],
        "presets": results,
    }

    OUT_JSON.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"WROTE {OUT_JSON} ({OUT_JSON.stat().st_size} bytes)")
    for slug, pdata in results.items():
        g = pdata["full_33x33x33_de00"]
        sr = pdata["semantic_regions_de00"]
        print(
            f"[{slug}] 33^3 dE00: mean={g['mean']} med={g['median']} p95={g['p95']} p99={g['p99']} max={g['max']} | "
            f"skin={sr['skin_tones_lattice']['mean']}/{sr['skin_tones_lattice']['p95']} "
            f"neut256={sr['neutral_ramp_256']['mean']}/{sr['neutral_ramp_256']['max']} "
            f"whiteC5={sr['neutral_white_lattice_c5']['mean']}/{sr['neutral_white_lattice_c5']['max']} "
            f"green={sr['greens_lattice']['mean']}/{sr['greens_lattice']['p95']} "
            f"sky={sr['sky_blues_lattice']['mean']}/{sr['sky_blues_lattice']['p95']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
