#!/usr/bin/env python3
"""
Phase 22E — Level C Full-Res 24MP & Dynamic AWB Analyzer (for Dec 29 intake).

100% READ-ONLY against source photos. Uses only Python stdlib + Pillow + NumPy.

Subcommands:
  awb-sequence    Analyze frame-to-frame AWB/color drift across a burst/recompose sequence.
  lens-compare    Compare paired Tamron 28-75 G2 (A063) vs Viltrox 85mm EVO shots.
  noise-crop-24mp Measure real 24MP shadow noise (L* 10-30), 8-bit clipping, and 1:1 pixel crops.
  --self-test     Run built-in verification across all 3 subcommands using synthetic images.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import math
import struct
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

SUPPORTED_EXTS = {".jpg", ".jpeg", ".png"}


# ---------------------------------------------------------------------------
# Color Math (sRGB -> CIE L*a*b* D65 & Exact CIEDE2000, pure NumPy)
# ---------------------------------------------------------------------------
def rgb_u8_to_lab(rgb_u8: np.ndarray) -> np.ndarray:
    rgb = rgb_u8.astype(np.float32) / 255.0
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    x = lin[..., 0] * 0.4124564 + lin[..., 1] * 0.3575761 + lin[..., 2] * 0.1804375
    y = lin[..., 0] * 0.2126729 + lin[..., 1] * 0.7151522 + lin[..., 2] * 0.0721750
    z = lin[..., 0] * 0.0193339 + lin[..., 1] * 0.1191920 + lin[..., 2] * 0.9503041
    xr, yr, zr = x / 0.95047, y / 1.00000, z / 1.08883
    eps, kappa = 0.008856, 903.3
    fx = np.where(xr > eps, np.cbrt(xr), (kappa * xr + 16.0) / 116.0)
    fy = np.where(yr > eps, np.cbrt(yr), (kappa * yr + 16.0) / 116.0)
    fz = np.where(zr > eps, np.cbrt(zr), (kappa * zr + 16.0) / 116.0)
    return np.stack([116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz)], axis=-1)


def ciede2000_scalar(lab1: tuple[float, float, float], lab2: tuple[float, float, float]) -> float:
    l1, a1, b1 = lab1
    l2, a2, b2 = lab2
    c1 = math.hypot(a1, b1)
    c2 = math.hypot(a2, b2)
    c_bar = 0.5 * (c1 + c2)
    c_bar7 = c_bar ** 7
    g = 0.5 * (1.0 - math.sqrt(c_bar7 / (c_bar7 + 25.0 ** 7))) if c_bar > 0 else 0.0
    a1p, a2p = (1.0 + g) * a1, (1.0 + g) * a2
    c1p, c2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h1p = math.degrees(math.atan2(b1, a1p)) % 360.0 if c1p > 1e-12 else 0.0
    h2p = math.degrees(math.atan2(b2, a2p)) % 360.0 if c2p > 1e-12 else 0.0

    dl = l2 - l1
    dc = c2p - c1p
    if c1p * c2p == 0.0:
        dhp = 0.0
    else:
        diff = h2p - h1p
        if abs(diff) <= 180.0:
            dhp = diff
        elif diff > 180.0:
            dhp = diff - 360.0
        else:
            dhp = diff + 360.0
    dh = 2.0 * math.sqrt(c1p * c2p) * math.sin(math.radians(dhp * 0.5))

    lp_bar = 0.5 * (l1 + l2)
    cp_bar = 0.5 * (c1p + c2p)
    if c1p * c2p == 0.0:
        hp_bar = h1p + h2p
    elif abs(h1p - h2p) <= 180.0:
        hp_bar = 0.5 * (h1p + h2p)
    elif (h1p + h2p) < 360.0:
        hp_bar = 0.5 * (h1p + h2p + 360.0)
    else:
        hp_bar = 0.5 * (h1p + h2p - 360.0)

    t = (
        1.0
        - 0.17 * math.cos(math.radians(hp_bar - 30.0))
        + 0.24 * math.cos(math.radians(2.0 * hp_bar))
        + 0.32 * math.cos(math.radians(3.0 * hp_bar + 6.0))
        - 0.20 * math.cos(math.radians(4.0 * hp_bar - 63.0))
    )
    d_theta = 30.0 * math.exp(-(((hp_bar - 275.0) / 25.0) ** 2))
    cp_bar7 = cp_bar ** 7
    rc = 2.0 * math.sqrt(cp_bar7 / (cp_bar7 + 25.0 ** 7)) if cp_bar > 0 else 0.0
    l_m50 = (lp_bar - 50.0) ** 2
    sl = 1.0 + (0.015 * l_m50) / math.sqrt(20.0 + l_m50)
    sc = 1.0 + 0.045 * cp_bar
    sh = 1.0 + 0.015 * cp_bar * t
    rt = -math.sin(math.radians(2.0 * d_theta)) * rc
    return math.sqrt((dl / sl) ** 2 + (dc / sc) ** 2 + (dh / sh) ** 2 + rt * (dc / sc) * (dh / sh))


def read_basic_exif(path: Path) -> dict[str, Any]:
    out: dict[str, Any] = {"lens_model": "", "wb_mode": "Unknown", "wb_shift": ""}
    try:
        with Image.open(path) as im:
            ex = im.getexif()
            ifd = ex.get_ifd(0x8769)
            out["lens_model"] = str(ifd.get(0xA434, "")).strip()
            wb = ifd.get(0xA403)
            out["wb_mode"] = {0: "AWB", 1: "Manual"}.get(int(wb), str(wb)) if wb is not None else "Unknown"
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
                    if tag == 0x2026 and typ == 9 and cnt == 2 and val + 8 <= len(tiff):
                        ab, gm = struct.unpack_from("<ii", tiff, val)
                        out["wb_shift"] = f"AB={ab/1000.0:+.2f},GM={gm/1000.0:+.2f}"
    except Exception:
        pass
    return out


def _load_rgb_downscaled(path: Path, max_side: int = 800) -> np.ndarray:
    with Image.open(path) as im:
        im_rgb = im.convert("RGB")
        if max(im_rgb.size) > max_side:
            im_rgb.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        return np.asarray(im_rgb, dtype=np.uint8)


# ---------------------------------------------------------------------------
# Subcommand 1: awb-sequence
# ---------------------------------------------------------------------------
def run_awb_sequence(input_dir: Path, out_dir: Path, neutral_chroma_thresh: float = 12.0) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in input_dir.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS)
    if len(files) < 2:
        raise ValueError(f"Need at least 2 images in {input_dir}, found {len(files)}")

    rows: list[dict[str, Any]] = []
    prev_full: tuple[float, float, float] | None = None
    prev_neu: tuple[float, float, float] | None = None
    ref_full: tuple[float, float, float] | None = None
    de_steps: list[float] = []
    da_steps: list[float] = []
    db_steps: list[float] = []

    for idx, p in enumerate(files):
        rgb = _load_rgb_downscaled(p, 800)
        lab = rgb_u8_to_lab(rgb)
        full_mean = (float(lab[..., 0].mean()), float(lab[..., 1].mean()), float(lab[..., 2].mean()))
        chroma = np.hypot(lab[..., 1], lab[..., 2])
        neu_mask = (chroma <= neutral_chroma_thresh) & (lab[..., 0] >= 20.0) & (lab[..., 0] <= 90.0)
        neu_pct = float(neu_mask.mean() * 100.0)
        if neu_mask.any():
            neu_mean = (
                float(lab[..., 0][neu_mask].mean()),
                float(lab[..., 1][neu_mask].mean()),
                float(lab[..., 2][neu_mask].mean()),
            )
        else:
            neu_mean = full_mean

        if ref_full is None:
            ref_full = full_mean
        if prev_full is None:
            de_step = da_step = db_step = de_neu_step = 0.0
        else:
            de_step = ciede2000_scalar(prev_full, full_mean)
            da_step = full_mean[1] - prev_full[1]
            db_step = full_mean[2] - prev_full[2]
            de_neu_step = ciede2000_scalar(prev_neu, neu_mean) if prev_neu else de_step
            de_steps.append(de_step)
            da_steps.append(da_step)
            db_steps.append(db_step)

        de_from_first = ciede2000_scalar(ref_full, full_mean)
        ex = read_basic_exif(p)
        rows.append({
            "frame_idx": idx + 1,
            "file_name": p.name,
            "wb_mode": ex["wb_mode"],
            "wb_shift": ex["wb_shift"],
            "L_mean": round(full_mean[0], 3),
            "a_mean": round(full_mean[1], 3),
            "b_mean": round(full_mean[2], 3),
            "neu_pct": round(neu_pct, 2),
            "neu_a_mean": round(neu_mean[1], 3),
            "neu_b_mean": round(neu_mean[2], 3),
            "step_dE00": round(de_step, 4),
            "step_da": round(da_step, 4),
            "step_db": round(db_step, 4),
            "step_neu_dE00": round(de_neu_step, 4),
            "drift_from_frame1_dE00": round(de_from_first, 4),
        })
        prev_full, prev_neu = full_mean, neu_mean

    csv_path = out_dir / "awb_stability_report.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    summary = {
        "frame_count": len(files),
        "step_dE00_mean": round(float(np.mean(de_steps)), 4),
        "step_dE00_sd": round(float(np.std(de_steps)), 4),
        "step_dE00_worst": round(float(np.max(de_steps)), 4),
        "step_da_sd": round(float(np.std(da_steps)), 4),
        "step_db_sd": round(float(np.std(db_steps)), 4),
        "max_drift_from_frame1_dE00": round(max(r["drift_from_frame1_dE00"] for r in rows), 4),
        "csv_path": str(csv_path),
    }
    return summary


# ---------------------------------------------------------------------------
# Subcommand 2: lens-compare
# ---------------------------------------------------------------------------
def run_lens_compare(pairs_json: Path, out_dir: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    pairs = json.loads(pairs_json.read_text(encoding="utf-8"))
    base = pairs_json.parent
    rows: list[dict[str, Any]] = []

    for idx, item in enumerate(pairs, start=1):
        pa = Path(item["tamron"])
        pb = Path(item["evo85"])
        if not pa.is_absolute():
            pa = base / pa
        if not pb.is_absolute():
            pb = base / pb
        rgb_a = _load_rgb_downscaled(pa, 900)
        rgb_b = _load_rgb_downscaled(pb, 900)
        lab_a = rgb_u8_to_lab(rgb_a)
        lab_b = rgb_u8_to_lab(rgb_b)
        ma = (float(lab_a[..., 0].mean()), float(lab_a[..., 1].mean()), float(lab_a[..., 2].mean()))
        mb = (float(lab_b[..., 0].mean()), float(lab_b[..., 1].mean()), float(lab_b[..., 2].mean()))
        ra, ga, ba = [float(rgb_a[..., c].mean()) for c in range(3)]
        rb, gb, bb = [float(rgb_b[..., c].mean()) for c in range(3)]
        rb_ratio_a = ra / max(ba, 1e-3)
        gb_ratio_a = ga / max(ba, 1e-3)
        rb_ratio_b = rb / max(bb, 1e-3)
        gb_ratio_b = gb / max(bb, 1e-3)
        ex_a, ex_b = read_basic_exif(pa), read_basic_exif(pb)
        wb_group = f"{ex_a['wb_mode']} vs {ex_b['wb_mode']}"
        rows.append({
            "pair_id": item.get("pair_id", f"P{idx:02d}"),
            "tamron_file": pa.name,
            "evo85_file": pb.name,
            "wb_group": wb_group,
            "tamron_lens_exif": ex_a["lens_model"],
            "evo85_lens_exif": ex_b["lens_model"],
            "dL_tamron_minus_evo": round(ma[0] - mb[0], 4),
            "da_tamron_minus_evo": round(ma[1] - mb[1], 4),
            "db_tamron_minus_evo": round(ma[2] - mb[2], 4),
            "dE00_mean_patch": round(ciede2000_scalar(ma, mb), 4),
            "tamron_R_over_B": round(rb_ratio_a, 4),
            "evo85_R_over_B": round(rb_ratio_b, 4),
            "delta_R_over_B": round(rb_ratio_a - rb_ratio_b, 4),
            "tamron_G_over_B": round(gb_ratio_a, 4),
            "evo85_G_over_B": round(gb_ratio_b, 4),
            "delta_G_over_B": round(gb_ratio_a - gb_ratio_b, 4),
        })

    csv_path = out_dir / "lens_cast_report.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    tr_html = "\n".join(
        "<tr>"
        + "".join(f"<td>{html.escape(str(r[k]))}</td>" for k in rows[0].keys())
        + "</tr>"
        for r in rows
    )
    th_html = "".join(f"<th>{html.escape(k)}</th>" for k in rows[0].keys())
    html_path = out_dir / "lens_cast_compare.html"
    html_path.write_text(
        "<!doctype html><html lang='vi'><head><meta charset='utf-8'>"
        "<title>Phase 22E Level C — Lens Color Cast Report</title>"
        "<style>body{font-family:Segoe UI,sans-serif;background:#111;color:#eee;padding:20px}"
        "table{border-collapse:collapse;width:100%;font-size:13px}"
        "th,td{border:1px solid #333;padding:6px 8px;text-align:left}th{background:#222}</style></head><body>"
        "<h2>Phase 22E Level C — Tamron 28-75 G2 (A063) vs Viltrox 85mm EVO</h2>"
        "<p>Positive <code>db_tamron_minus_evo</code> / <code>delta_R_over_B</code> indicates Tamron is warmer.</p>"
        f"<table><thead><tr>{th_html}</tr></thead><tbody>{tr_html}</tbody></table></body></html>",
        encoding="utf-8",
    )
    return {"pair_count": len(rows), "csv_path": str(csv_path), "html_path": str(html_path), "rows": rows}


# ---------------------------------------------------------------------------
# Subcommand 3: noise-crop-24mp
# ---------------------------------------------------------------------------
def _measure_shadow_noise_and_clip(rgb_u8: np.ndarray) -> dict[str, Any]:
    # 8-bit clipping
    hi_clip = float(((rgb_u8[..., 0] >= 254) | (rgb_u8[..., 1] >= 254) | (rgb_u8[..., 2] >= 254)).mean() * 100.0)
    sh_clip = float(((rgb_u8[..., 0] <= 1) & (rgb_u8[..., 1] <= 1) & (rgb_u8[..., 2] <= 1)).mean() * 100.0)

    # Measure luminance & chroma noise std inside L* 10-30 shadow patches (stride for speed on 24MP)
    stride = 2 if max(rgb_u8.shape[:2]) >= 3000 else 1
    sub = rgb_u8[::stride, ::stride]
    lab = rgb_u8_to_lab(sub)
    mask = (lab[..., 0] >= 10.0) & (lab[..., 0] <= 30.0)
    shadow_pct = float(mask.mean() * 100.0)
    if mask.sum() >= 64:
        # High-frequency local residual via 2D neighbor diff inside shadow mask
        dl_h = np.abs(lab[:, 1:, 0] - lab[:, :-1, 0])
        da_h = np.abs(lab[:, 1:, 1] - lab[:, :-1, 1])
        db_h = np.abs(lab[:, 1:, 2] - lab[:, :-1, 2])
        m_h = mask[:, 1:] & mask[:, :-1]
        if m_h.any():
            luma_noise = float(np.std(dl_h[m_h]) / math.sqrt(2.0))
            chroma_noise = float(np.std(np.hypot(da_h[m_h], db_h[m_h])) / math.sqrt(2.0))
        else:
            luma_noise = float(np.std(lab[..., 0][mask]))
            chroma_noise = float(np.std(np.hypot(lab[..., 1][mask], lab[..., 2][mask])))
    else:
        luma_noise = chroma_noise = 0.0
    return {
        "width": int(rgb_u8.shape[1]),
        "height": int(rgb_u8.shape[0]),
        "hi_clip_pct": round(hi_clip, 4),
        "sh_clip_pct": round(sh_clip, 4),
        "shadow_L10_30_pct": round(shadow_pct, 3),
        "shadow_luma_noise_std": round(luma_noise, 4),
        "shadow_chroma_noise_std": round(chroma_noise, 4),
    }


def run_noise_crop_24mp(
    baseline_path: Path,
    candidate_path: Path,
    out_dir: Path,
    crop_size: int = 512,
    crop_xy: tuple[int, int] | None = None,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    with Image.open(baseline_path) as im_b:
        rgb_b = np.asarray(im_b.convert("RGB"), dtype=np.uint8)
        icc_b = im_b.info.get("icc_profile")
    with Image.open(candidate_path) as im_c:
        rgb_c = np.asarray(im_c.convert("RGB"), dtype=np.uint8)
        icc_c = im_c.info.get("icc_profile")

    mb = _measure_shadow_noise_and_clip(rgb_b)
    mc = _measure_shadow_noise_and_clip(rgb_c)

    h, w = min(rgb_b.shape[0], rgb_c.shape[0]), min(rgb_b.shape[1], rgb_c.shape[1])
    cs = min(crop_size, h, w)
    if crop_xy is None:
        cx, cy = (w - cs) // 2, (h - cs) // 2
    else:
        cx = max(0, min(crop_xy[0], w - cs))
        cy = max(0, min(crop_xy[1], h - cs))

    crop_b = rgb_b[cy : cy + cs, cx : cx + cs]
    crop_c = rgb_c[cy : cy + cs, cx : cx + cs]
    cb_path = out_dir / "crop_1to1_baseline.png"
    cc_path = out_dir / "crop_1to1_candidate.png"
    kw_b = {"icc_profile": icc_b} if icc_b else {}
    kw_c = {"icc_profile": icc_c} if icc_c else {}
    Image.fromarray(crop_b, "RGB").save(cb_path, "PNG", **kw_b)
    Image.fromarray(crop_c, "RGB").save(cc_path, "PNG", **kw_c)

    html_path = out_dir / "level_c_24mp_review.html"
    html_path.write_text(
        "<!doctype html><html lang='vi'><head><meta charset='utf-8'>"
        "<title>Phase 22E Level C — 24MP Noise & 1:1 Crop Review</title>"
        "<style>body{font-family:Segoe UI,sans-serif;background:#111;color:#eee;padding:20px}"
        ".grid{display:flex;gap:16px;flex-wrap:wrap}.card{background:#1b1b1b;padding:12px;border:1px solid #333}"
        "img{display:block;image-rendering:pixelated;border:1px solid #444}</style></head><body>"
        f"<h2>Phase 22E Level C — 1:1 Pixel Crop ({cs}x{cs} @ x={cx}, y={cy}, NO RESIZE)</h2>"
        "<div class='grid'>"
        f"<div class='card'><h3>Baseline: {html.escape(baseline_path.name)}</h3>"
        f"<p>Shadow L*10-30 LumaNoise={mb['shadow_luma_noise_std']} | ChromaNoise={mb['shadow_chroma_noise_std']} | "
        f"HiClip={mb['hi_clip_pct']}% | ShClip={mb['sh_clip_pct']}%</p>"
        f"<img src='{cb_path.name}' width='{cs}' height='{cs}'></div>"
        f"<div class='card'><h3>Candidate: {html.escape(candidate_path.name)}</h3>"
        f"<p>Shadow L*10-30 LumaNoise={mc['shadow_luma_noise_std']} | ChromaNoise={mc['shadow_chroma_noise_std']} | "
        f"HiClip={mc['hi_clip_pct']}% | ShClip={mc['sh_clip_pct']}%</p>"
        f"<img src='{cc_path.name}' width='{cs}' height='{cs}'></div>"
        "</div></body></html>",
        encoding="utf-8",
    )
    return {
        "crop_box": [cx, cy, cx + cs, cy + cs],
        "crop_size": cs,
        "baseline_metrics": mb,
        "candidate_metrics": mc,
        "crop_baseline_path": str(cb_path),
        "crop_candidate_path": str(cc_path),
        "html_path": str(html_path),
    }


# ---------------------------------------------------------------------------
# Built-in Self-Test (all 3 subcommands on synthetic images in tempfile)
# ---------------------------------------------------------------------------
def run_self_test() -> int:
    print("=== phase22e_level_c_analyzer.py --self-test ===")
    # 0) CIEDE2000 Sharma 2005 pair #1 reference check: (50, 2.6772, -79.7751) vs (50, 0, -82.7485) -> 2.0425
    de_ref = ciede2000_scalar((50.0, 2.6772, -79.7751), (50.0, 0.0, -82.7485))
    assert abs(de_ref - 2.0425) < 0.001, f"CIEDE2000 ref mismatch: {de_ref}"
    print(f"[PASS] CIEDE2000 Sharma #1 = {de_ref:.4f} (expected 2.0425)")

    with tempfile.TemporaryDirectory(prefix="p22e_analyzer_st_") as td:
        tmp = Path(td)
        # 1) awb-sequence synthetic drift test
        seq_dir = tmp / "seq"
        seq_dir.mkdir()
        colors = [[140, 140, 140], [142, 140, 138], [156, 140, 122], [141, 140, 139]]
        for i, c in enumerate(colors):
            arr = np.full((120, 160, 3), c, dtype=np.uint8)
            Image.fromarray(arr, "RGB").save(seq_dir / f"f{i:02d}.png", "PNG")
        res_awb = run_awb_sequence(seq_dir, tmp / "awb_out")
        assert res_awb["frame_count"] == 4
        assert res_awb["step_dE00_worst"] > 4.0, f"Expected drift > 4.0, got {res_awb}"
        assert Path(res_awb["csv_path"]).exists()
        print(f"[PASS] awb-sequence: worst_step_dE00={res_awb['step_dE00_worst']}, max_drift={res_awb['max_drift_from_frame1_dE00']}")

        # 2) lens-compare synthetic warm cast test
        lc_dir = tmp / "lens"
        lc_dir.mkdir()
        pa, pb = lc_dir / "tamron.png", lc_dir / "evo85.png"
        Image.fromarray(np.full((120, 160, 3), [182, 174, 152], dtype=np.uint8)).save(pa)
        Image.fromarray(np.full((120, 160, 3), [172, 174, 170], dtype=np.uint8)).save(pb)
        pj = lc_dir / "pairs.json"
        pj.write_text(json.dumps([{"pair_id": "T1", "tamron": pa.name, "evo85": pb.name}]), encoding="utf-8")
        res_lc = run_lens_compare(pj, tmp / "lc_out")
        row0 = res_lc["rows"][0]
        assert row0["db_tamron_minus_evo"] > 5.0 and row0["delta_R_over_B"] > 0.1
        assert Path(res_lc["html_path"]).exists()
        print(f"[PASS] lens-compare: db*={row0['db_tamron_minus_evo']:+.3f}, dE00={row0['dE00_mean_patch']}, d(R/B)={row0['delta_R_over_B']:+.4f}")

        # 3) noise-crop-24mp synthetic shadow noise + exact 1:1 pixel crop test
        rng = np.random.default_rng(42)
        base_img = np.full((300, 400, 3), 50, dtype=np.uint8)  # L* ~20.8 (inside 10-30)
        noisy_img = np.clip(base_img.astype(np.int16) + rng.integers(-14, 15, size=base_img.shape), 0, 255).astype(np.uint8)
        # Put unique marker pixel inside crop box for bit-exact 1:1 crop verification
        base_img[150, 200] = [12, 34, 56]
        noisy_img[150, 200] = [78, 90, 123]
        bp, cp = tmp / "base.png", tmp / "cand.png"
        Image.fromarray(base_img).save(bp)
        Image.fromarray(noisy_img).save(cp)
        res_nc = run_noise_crop_24mp(bp, cp, tmp / "nc_out", crop_size=128, crop_xy=(136, 86))
        assert res_nc["candidate_metrics"]["shadow_luma_noise_std"] > res_nc["baseline_metrics"]["shadow_luma_noise_std"] + 1.5
        cb_arr = np.asarray(Image.open(res_nc["crop_baseline_path"]))
        cc_arr = np.asarray(Image.open(res_nc["crop_candidate_path"]))
        assert cb_arr.shape == (128, 128, 3) and tuple(cb_arr[150 - 86, 200 - 136]) == (12, 34, 56)
        assert cc_arr.shape == (128, 128, 3) and tuple(cc_arr[150 - 86, 200 - 136]) == (78, 90, 123)
        assert Path(res_nc["html_path"]).exists()
        print(
            f"[PASS] noise-crop-24mp: base_luma_noise={res_nc['baseline_metrics']['shadow_luma_noise_std']} "
            f"vs cand_luma_noise={res_nc['candidate_metrics']['shadow_luma_noise_std']}, 1:1_pixel_exact=True"
        )
    print("SELF_TEST_VERDICT: PASS")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Phase 22E Level C 24MP & Dynamic AWB Analyzer")
    ap.add_argument("--self-test", action="store_true", help="Run built-in self-test for all 3 subcommands")
    sub = ap.add_subparsers(dest="cmd")

    p_awb = sub.add_parser("awb-sequence", help="Measure frame-to-frame AWB drift across a sequence")
    p_awb.add_argument("--input-dir", type=Path, required=True)
    p_awb.add_argument("--out-dir", type=Path, required=True)

    p_lc = sub.add_parser("lens-compare", help="Compare paired Tamron 28-75 G2 vs Viltrox 85mm EVO shots")
    p_lc.add_argument("--pairs-json", type=Path, required=True)
    p_lc.add_argument("--out-dir", type=Path, required=True)

    p_nc = sub.add_parser("noise-crop-24mp", help="Measure 24MP shadow noise, clipping & 1:1 pixel crops")
    p_nc.add_argument("--baseline", type=Path, required=True)
    p_nc.add_argument("--candidate", type=Path, required=True)
    p_nc.add_argument("--out-dir", type=Path, required=True)
    p_nc.add_argument("--crop-size", type=int, default=512)
    p_nc.add_argument("--crop-x", type=int, default=None)
    p_nc.add_argument("--crop-y", type=int, default=None)

    args = ap.parse_args()
    if args.self_test:
        return run_self_test()
    if args.cmd == "awb-sequence":
        print(json.dumps(run_awb_sequence(args.input_dir, args.out_dir), indent=2))
        return 0
    if args.cmd == "lens-compare":
        res = run_lens_compare(args.pairs_json, args.out_dir)
        print(json.dumps({k: v for k, v in res.items() if k != "rows"}, indent=2))
        return 0
    if args.cmd == "noise-crop-24mp":
        xy = (args.crop_x, args.crop_y) if (args.crop_x is not None and args.crop_y is not None) else None
        print(json.dumps(run_noise_crop_24mp(args.baseline, args.candidate, args.out_dir, args.crop_size, xy), indent=2))
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
