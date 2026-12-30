#!/usr/bin/env python3
"""
Phase 22E.4 — Level C Diagnostic Analyzer v2 (Explicit-Group Only, Zero Auto-Pairing, Full-Res).

Resolves Audit Blockers B4 & MINORs:
- Runs `awb-sequence`, `lens-compare`, `noise-crop-24mp` ONLY on explicitly declared IDs
  from the mapping CSV (blank IDs = skipped, zero folder-order or filename auto-pairing).
- Operates on stored full-resolution pixels (`resize=false`, no auto-orient) so diagnostics
  remain strictly consistent with `color_qa_harness_v2_1.py`.
- Emits relative paths only (zero absolute/user-home paths) and carries explicit
  `REAL CAMERA DEPLOYMENT: NO-GO` & `RELATIVE_TO_BASELINE_ONLY` (when C2) badges.
"""

from __future__ import annotations

import csv
import html
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image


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
    c1, c2 = math.hypot(a1, b1), math.hypot(a2, b2)
    c_bar = 0.5 * (c1 + c2)
    c_bar7 = c_bar ** 7
    g = 0.5 * (1.0 - math.sqrt(c_bar7 / (c_bar7 + 25.0 ** 7))) if c_bar > 0 else 0.0
    a1p, a2p = (1.0 + g) * a1, (1.0 + g) * a2
    c1p, c2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h1p = math.degrees(math.atan2(b1, a1p)) % 360.0 if c1p > 1e-12 else 0.0
    h2p = math.degrees(math.atan2(b2, a2p)) % 360.0 if c2p > 1e-12 else 0.0
    dl, dc = l2 - l1, c2p - c1p
    if c1p * c2p == 0.0:
        dhp = 0.0
    else:
        diff = h2p - h1p
        dhp = diff if abs(diff) <= 180.0 else (diff - 360.0 if diff > 180.0 else diff + 360.0)
    dh = 2.0 * math.sqrt(c1p * c2p) * math.sin(math.radians(dhp * 0.5))
    lp_bar, cp_bar = 0.5 * (l1 + l2), 0.5 * (c1p + c2p)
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


def _load_stored_fullres_rgb(path: Path) -> tuple[np.ndarray, bytes | None]:
    """Load stored full-res RGB bytes without resize and without auto-orient."""
    with Image.open(path) as im:
        im.load()
        icc = im.info.get("icc_profile")
        return np.asarray(im.convert("RGB"), dtype=np.uint8), icc


def _fullres_lab_means_chunked(rgb: np.ndarray, neu_thresh: float = 12.0) -> tuple[tuple[float, float, float], tuple[float, float, float], float]:
    """Chunked full-res Lab mean (zero resize, bounded RAM on 24MP)."""
    sum_full = np.zeros(3, dtype=np.float64)
    n_full = 0
    sum_neu = np.zeros(3, dtype=np.float64)
    n_neu = 0
    for yy in range(0, rgb.shape[0], 256):
        lab = rgb_u8_to_lab(rgb[yy : yy + 256])
        sum_full += lab.reshape(-1, 3).sum(axis=0, dtype=np.float64)
        n_full += lab.shape[0] * lab.shape[1]
        chroma = np.hypot(lab[..., 1], lab[..., 2])
        mask = (chroma <= neu_thresh) & (lab[..., 0] >= 20.0) & (lab[..., 0] <= 90.0)
        if mask.any():
            sum_neu += lab[mask].sum(axis=0, dtype=np.float64)
            n_neu += int(mask.sum())
    full_m = tuple(float(sum_full[c] / max(n_full, 1)) for c in range(3))
    neu_m = tuple(float(sum_neu[c] / n_neu) for c in range(3)) if n_neu > 0 else full_m
    neu_pct = 100.0 * n_neu / max(n_full, 1)
    return full_m, neu_m, neu_pct  # type: ignore[return-value]


def _html_banners(comparability_badge: str, demo_mode: bool) -> str:
    parts: list[str] = []
    if demo_mode:
        parts.append(
            "<div style='background:#5c0d0d;border:2px solid #ef4444;color:#fee2e2;border-radius:8px;padding:12px;margin:10px 0;font-weight:700'>"
            "DEMO ONLY / INVALID FOR ACCEPTANCE — Placeholder ROIs used; NOT valid for Level C acceptance! "
            "(<code>DEMO_ONLY_INVALID_FOR_ACCEPTANCE</code>)</div>"
        )
    if comparability_badge == "RELATIVE_TO_BASELINE_ONLY":
        parts.append(
            "<div style='background:#451a03;border:2px solid #f59e0b;color:#fde68a;border-radius:8px;padding:10px;margin:10px 0;font-weight:600'>"
            "RELATIVE_TO_BASELINE_ONLY — NOT ABSOLUTE TARGET MATCH / NOT LEVEL C PASS. "
            "Diagnostic delta versus baseline comparator only.</div>"
        )
    return "".join(parts)


def run_awb_sequences_explicit(
    awb_sequences: dict[str, list[str]],
    input_dir: Path,
    out_dir: Path,
    comparability_badge: str,
    verdict_cap: str = "",
    demo_mode: bool = False,
) -> dict[str, Any] | None:
    if not awb_sequences:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    all_rows: list[dict[str, Any]] = []
    summaries: dict[str, Any] = {}

    for seq_id, rel_files in sorted(awb_sequences.items()):
        prev_full = prev_neu = ref_full = None
        de_steps: list[float] = []
        seq_rows: list[dict[str, Any]] = []
        for idx, rel in enumerate(rel_files, start=1):
            rgb, _ = _load_stored_fullres_rgb(input_dir / rel)
            full_m, neu_m, neu_pct = _fullres_lab_means_chunked(rgb)
            if ref_full is None:
                ref_full = full_m
            if prev_full is None:
                de_s = da_s = db_s = de_neu_s = 0.0
            else:
                de_s = ciede2000_scalar(prev_full, full_m)
                da_s = full_m[1] - prev_full[1]
                db_s = full_m[2] - prev_full[2]
                de_neu_s = ciede2000_scalar(prev_neu, neu_m) if prev_neu else de_s
                de_steps.append(de_s)
            row = {
                "awb_sequence_id": seq_id,
                "frame_idx": idx,
                "relative_file": rel,
                "comparability_badge": comparability_badge,
                "verdict_cap": verdict_cap,
                "demo_mode": str(bool(demo_mode)).lower(),
                "resize": False,
                "L_mean": round(full_m[0], 3),
                "a_mean": round(full_m[1], 3),
                "b_mean": round(full_m[2], 3),
                "neu_pct": round(neu_pct, 2),
                "step_dE00": round(de_s, 4),
                "step_da": round(da_s, 4),
                "step_db": round(db_s, 4),
                "step_neu_dE00": round(de_neu_s, 4),
                "drift_vs_frame1_dE00": round(ciede2000_scalar(ref_full, full_m), 4),
            }
            seq_rows.append(row)
            all_rows.append(row)
            prev_full, prev_neu = full_m, neu_m

        summaries[seq_id] = {
            "frame_count": len(rel_files),
            "step_dE00_mean": round(float(np.mean(de_steps)), 4),
            "step_dE00_sd": round(float(np.std(de_steps)), 4),
            "step_dE00_worst": round(float(np.max(de_steps)), 4),
            "max_drift_vs_frame1_dE00": round(max(r["drift_vs_frame1_dE00"] for r in seq_rows), 4),
        }

    csv_path = out_dir / "awb_stability_report.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(all_rows[0].keys()))
        w.writeheader()
        w.writerows(all_rows)
    return {"sequence_count": len(summaries), "summaries": summaries, "csv_rel": "awb_sequence/awb_stability_report.csv"}


def run_lens_pairs_explicit(
    lens_pairs: dict[str, list[str]],
    input_dir: Path,
    out_dir: Path,
    inspected: dict[str, dict[str, Any]],
    comparability_badge: str,
    verdict_cap: str = "",
    demo_mode: bool = False,
) -> dict[str, Any] | None:
    if not lens_pairs:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    for pair_id, (rel_a, rel_b) in sorted(lens_pairs.items()):
        rgb_a, _ = _load_stored_fullres_rgb(input_dir / rel_a)
        rgb_b, _ = _load_stored_fullres_rgb(input_dir / rel_b)
        ma, _, _ = _fullres_lab_means_chunked(rgb_a)
        mb, _, _ = _fullres_lab_means_chunked(rgb_b)
        ra, ga, ba = [float(rgb_a[..., c].mean()) for c in range(3)]
        rb, gb, bb = [float(rgb_b[..., c].mean()) for c in range(3)]
        rb_a, gb_a = ra / max(ba, 1e-3), ga / max(ba, 1e-3)
        rb_b, gb_b = rb / max(bb, 1e-3), gb / max(bb, 1e-3)
        ia, ib = inspected[rel_a], inspected[rel_b]
        rows.append({
            "lens_pair_id": pair_id,
            "file_a": rel_a,
            "file_b": rel_b,
            "comparability_badge": comparability_badge,
            "verdict_cap": verdict_cap,
            "demo_mode": str(bool(demo_mode)).lower(),
            "resize": False,
            "lens_a": ia["lens_model"] or ia["lens_group"],
            "lens_b": ib["lens_model"] or ib["lens_group"],
            "wb_group": f"{ia['white_balance'] or 'Unknown'} vs {ib['white_balance'] or 'Unknown'}",
            "dL_a_minus_b": round(ma[0] - mb[0], 4),
            "da_a_minus_b": round(ma[1] - mb[1], 4),
            "db_a_minus_b": round(ma[2] - mb[2], 4),
            "dE00_mean_patch": round(ciede2000_scalar(ma, mb), 4),
            "delta_R_over_B": round(rb_a - rb_b, 4),
            "delta_G_over_B": round(gb_a - gb_b, 4),
        })

    csv_path = out_dir / "lens_cast_report.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    th = "".join(f"<th>{html.escape(k)}</th>" for k in rows[0].keys())
    tb = "\n".join("<tr>" + "".join(f"<td>{html.escape(str(r[k]))}</td>" for k in rows[0].keys()) + "</tr>" for r in rows)
    html_path = out_dir / "lens_cast_compare.html"
    banners = _html_banners(comparability_badge, demo_mode)
    html_path.write_text(
        "<!doctype html><html lang='vi'><head><meta charset='utf-8'>"
        "<title>Phase 22E Level C — Lens Cast Comparison (Full-Res, Explicit Pairs)</title>"
        "<style>body{font-family:Segoe UI,sans-serif;background:#111;color:#eee;padding:20px}"
        "table{border-collapse:collapse;width:100%;font-size:13px}th,td{border:1px solid #333;padding:6px 8px}th{background:#222}</style></head><body>"
        f"<h2>Phase 22E Level C — Lens Cast Report ({html.escape(comparability_badge)} · REAL CAMERA DEPLOYMENT: NO-GO)</h2>"
        f"{banners}"
        "<p>Full-resolution stored pixels (<code>resize=false</code>). Explicit <code>lens_pair_id</code> pairs only.</p>"
        f"<table><thead><tr>{th}</tr></thead><tbody>{tb}</tbody></table></body></html>",
        encoding="utf-8",
    )
    return {"pair_count": len(rows), "rows": rows, "csv_rel": "lens_compare/lens_cast_report.csv", "html_rel": "lens_compare/lens_cast_compare.html"}


def _measure_shadow_noise_fullres(rgb: np.ndarray) -> dict[str, Any]:
    hi_clip = float(((rgb[..., 0] >= 254) | (rgb[..., 1] >= 254) | (rgb[..., 2] >= 254)).mean() * 100.0)
    sh_clip = float(((rgb[..., 0] <= 1) & (rgb[..., 1] <= 1) & (rgb[..., 2] <= 1)).mean() * 100.0)
    luma_diffs: list[np.ndarray] = []
    chroma_diffs: list[np.ndarray] = []
    n_sh = 0
    for yy in range(0, rgb.shape[0], 256):
        lab = rgb_u8_to_lab(rgb[yy : yy + 256])
        m = (lab[..., 0] >= 10.0) & (lab[..., 0] <= 30.0)
        n_sh += int(m.sum())
        mh = m[:, 1:] & m[:, :-1]
        if mh.any():
            luma_diffs.append(np.abs(lab[:, 1:, 0] - lab[:, :-1, 0])[mh])
            da = lab[:, 1:, 1] - lab[:, :-1, 1]
            db = lab[:, 1:, 2] - lab[:, :-1, 2]
            chroma_diffs.append(np.hypot(da, db)[mh])
    luma_std = float(np.std(np.concatenate(luma_diffs)) / math.sqrt(2.0)) if luma_diffs else 0.0
    chroma_std = float(np.std(np.concatenate(chroma_diffs)) / math.sqrt(2.0)) if chroma_diffs else 0.0
    return {
        "width": int(rgb.shape[1]),
        "height": int(rgb.shape[0]),
        "hi_clip_pct": round(hi_clip, 4),
        "sh_clip_pct": round(sh_clip, 4),
        "shadow_L10_30_pct": round(100.0 * n_sh / max(rgb.shape[0] * rgb.shape[1], 1), 3),
        "shadow_luma_noise_std": round(luma_std, 4),
        "shadow_chroma_noise_std": round(chroma_std, 4),
    }


def run_noise_pairs_explicit(
    noise_pairs: dict[str, list[str]],
    input_dir: Path,
    out_dir: Path,
    comparability_badge: str,
    crop_size: int = 512,
    crop_xy: tuple[int, int] | None = None,
    verdict_cap: str = "",
    demo_mode: bool = False,
) -> dict[str, Any] | None:
    if not noise_pairs:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    cards: list[str] = []
    summaries: dict[str, Any] = {}

    for pair_id, (rel_a, rel_b) in sorted(noise_pairs.items()):
        rgb_a, icc_a = _load_stored_fullres_rgb(input_dir / rel_a)
        rgb_b, icc_b = _load_stored_fullres_rgb(input_dir / rel_b)
        ma = _measure_shadow_noise_fullres(rgb_a)
        mb = _measure_shadow_noise_fullres(rgb_b)
        h, w = min(rgb_a.shape[0], rgb_b.shape[0]), min(rgb_a.shape[1], rgb_b.shape[1])
        cs = min(crop_size, h, w)
        cx, cy = ((w - cs) // 2, (h - cs) // 2) if crop_xy is None else (max(0, min(crop_xy[0], w - cs)), max(0, min(crop_xy[1], h - cs)))
        ca_name = f"{pair_id}_crop_1to1_a.png"
        cb_name = f"{pair_id}_crop_1to1_b.png"
        Image.fromarray(rgb_a[cy : cy + cs, cx : cx + cs], "RGB").save(out_dir / ca_name, "PNG", **({"icc_profile": icc_a} if icc_a else {}))
        Image.fromarray(rgb_b[cy : cy + cs, cx : cx + cs], "RGB").save(out_dir / cb_name, "PNG", **({"icc_profile": icc_b} if icc_b else {}))
        summaries[pair_id] = {
            "file_a": rel_a, "file_b": rel_b, "crop_box": [cx, cy, cx + cs, cy + cs],
            "metrics_a": ma, "metrics_b": mb,
            "crop_a_rel": f"noise_24mp/{ca_name}", "crop_b_rel": f"noise_24mp/{cb_name}",
        }
        cards.append(
            f"<div class='card'><h3>{html.escape(pair_id)} ({cs}x{cs} @ x={cx},y={cy}, NO RESIZE)</h3>"
            f"<div class='grid'><div><b>{html.escape(rel_a)}</b><br>LumaNoise={ma['shadow_luma_noise_std']} | ChromaNoise={ma['shadow_chroma_noise_std']} | HiClip={ma['hi_clip_pct']}% | ShClip={ma['sh_clip_pct']}%<br><img src='{ca_name}' width='{cs}' height='{cs}'></div>"
            f"<div><b>{html.escape(rel_b)}</b><br>LumaNoise={mb['shadow_luma_noise_std']} | ChromaNoise={mb['shadow_chroma_noise_std']} | HiClip={mb['hi_clip_pct']}% | ShClip={mb['sh_clip_pct']}%<br><img src='{cb_name}' width='{cs}' height='{cs}'></div></div></div>"
        )

    html_path = out_dir / "level_c_24mp_review.html"
    banners = _html_banners(comparability_badge, demo_mode)
    html_path.write_text(
        "<!doctype html><html lang='vi'><head><meta charset='utf-8'>"
        "<title>Phase 22E Level C — 24MP Noise & 1:1 Crop Review</title>"
        "<style>body{font-family:Segoe UI,sans-serif;background:#111;color:#eee;padding:20px}"
        ".card{background:#1b1b1b;padding:12px;border:1px solid #333;margin-bottom:14px}"
        ".grid{display:flex;gap:16px;flex-wrap:wrap}img{display:block;image-rendering:pixelated;border:1px solid #444}</style></head><body>"
        f"<h2>Phase 22E Level C — 24MP Shadow Noise &amp; 1:1 Pixel Crops ({html.escape(comparability_badge)} · REAL CAMERA DEPLOYMENT: NO-GO)</h2>"
        f"{banners}"
        + "\n".join(cards)
        + "</body></html>",
        encoding="utf-8",
    )
    return {"pair_count": len(summaries), "summaries": summaries, "html_rel": "noise_24mp/level_c_24mp_review.html"}
