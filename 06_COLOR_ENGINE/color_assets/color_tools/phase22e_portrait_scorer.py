#!/usr/bin/env python3
"""Phase 22E portrait scorer and stability audit (offline, NumPy).

Reads color_qa_metrics.csv, scores each (look, variant, split, evidence_level)
with fixed portrait weights, and writes CSV + Markdown diagnostics.
Skin is relative to each scene reference; no fixed Lab target is used.
"""
from __future__ import annotations

import argparse
import csv
import math
import tempfile
from pathlib import Path

import numpy as np

WEIGHTS = {
    "skin": 35.0,
    "consistency": 20.0,
    "white_highlight": 15.0,
    "eyes_hair_shadow": 10.0,
    "foliage": 10.0,
    "sky": 5.0,
    "atmosphere": 5.0,
}
COMPONENT_ROIS = {
    "skin": ("face_skin",),
    "white_highlight": ("white_dress", "highlight"),
    "eyes_hair_shadow": ("eyes_hair", "shadow"),
    "foliage": ("greenery_pine_forest",),
    "sky": ("sky",),
    "atmosphere": ("backlight",),
}
REQUIRED = {
    "scene_id", "split", "look", "variant", "evidence_level", "region", "status",
    "delta_e00_median", "delta_e00_p95", "delta_l_median", "delta_c_median",
    "delta_h_deg_median", "highlight_clip_ref_pct", "highlight_clip_tested_pct",
    "shadow_clip_ref_pct", "shadow_clip_tested_pct",
    "detail_gradient_ratio_tested_over_ref",
}
LABELS = {
    ("CLEAR", "baseline"): "Baseline William (CLEAR context)",
    ("CLEAR", "candidate"): "CLEAR Candidate 22B",
    ("FL", "baseline"): "Baseline William (FL context)",
    ("FL", "candidate"): "FL Candidate 22B",
}


def f(row, key):
    try:
        x = float(row.get(key, ""))
    except (TypeError, ValueError):
        return math.nan
    return x if math.isfinite(x) else math.nan


def measured(row):
    return row.get("status") == "MEASURED" and math.isfinite(f(row, "delta_e00_median"))


def row_score(row, component):
    de = f(row, "delta_e00_median")
    p95 = f(row, "delta_e00_p95")
    dl, dc, dh = f(row, "delta_l_median"), f(row, "delta_c_median"), f(row, "delta_h_deg_median")
    if not all(math.isfinite(x) for x in (de, p95, dl, dc, dh)):
        return math.nan
    component_error = math.sqrt((dl / 2.0) ** 2 + (dc / 3.0) ** 2 + (dh / 6.0) ** 2)
    error = 0.55 * de + 0.25 * p95 + 0.20 * component_error
    score = 100.0 * math.exp(-error / 4.0)
    if component == "white_highlight":
        excess = max(0.0, f(row, "highlight_clip_tested_pct") - f(row, "highlight_clip_ref_pct"))
        if math.isfinite(excess):
            score -= min(30.0, 2.0 * excess)
    if component == "eyes_hair_shadow":
        excess = max(0.0, f(row, "shadow_clip_tested_pct") - f(row, "shadow_clip_ref_pct"))
        if math.isfinite(excess):
            score -= min(30.0, 2.0 * excess)
        ratio = f(row, "detail_gradient_ratio_tested_over_ref")
        if math.isfinite(ratio) and ratio > 0:
            score -= min(20.0, 20.0 * abs(math.log(ratio)))
    if component == "foliage" and dc > 2.0:
        score -= min(15.0, 2.0 * (dc - 2.0))
    if component == "atmosphere":
        score -= min(15.0, 1.5 * abs(dl))
    return float(np.clip(score, 0.0, 100.0))


def aggregate(scores):
    """Mean/median/worst-case aggregation; worst scene carries 20%."""
    a = np.asarray(scores, dtype=float)
    a = a[np.isfinite(a)]
    if a.size == 0:
        return math.nan
    return float(0.55 * np.mean(a) + 0.25 * np.median(a) + 0.20 * np.min(a))


def stats(values):
    a = np.asarray(values, dtype=float)
    a = a[np.isfinite(a)]
    if a.size == 0:
        return (math.nan, math.nan, math.nan, math.nan)
    return float(np.mean(a)), float(np.median(a)), float(np.std(a)), float(np.max(a))


def score_rows(rows):
    groups = {}
    for r in rows:
        key = (r["look"], r["variant"], r["split"], r["evidence_level"])
        groups.setdefault(key, []).append(r)
    results = []
    for (look, variant, split, evidence), grows in sorted(groups.items()):
        scenes = sorted({r["scene_id"] for r in grows})
        component_scores, coverage, statuses = {}, {}, {}
        # Portrait-core error per scene: measured non-full-frame ROIs only.
        core_by_scene = {}
        for scene in scenes:
            vals = [f(r, "delta_e00_median") for r in grows
                    if r["scene_id"] == scene and r["region"] != "full_frame" and measured(r)]
            if vals:
                core_by_scene[scene] = float(np.mean(vals))
        core_vals = [core_by_scene[s] for s in scenes if s in core_by_scene]
        mean, median, sd, worst = stats(core_vals)
        worst_scene = max(core_by_scene, key=core_by_scene.get) if core_by_scene else "MISSING_ROI"
        if core_vals:
            consistency_error = mean + 0.75 * sd + 0.50 * max(0.0, worst - mean)
            component_scores["consistency"] = float(100.0 * math.exp(-consistency_error / 4.0))
            coverage["consistency"] = 100.0 * len(core_vals) / len(scenes)
            statuses["consistency"] = "MEASURED"
        else:
            component_scores["consistency"] = math.nan
            coverage["consistency"] = 0.0
            statuses["consistency"] = "MISSING_ROI"

        for component, rois in COMPONENT_ROIS.items():
            scene_scores = []
            measured_slots = 0
            expected_slots = len(scenes) * len(rois)
            for scene in scenes:
                vals = []
                for roi in rois:
                    match = [r for r in grows if r["scene_id"] == scene and r["region"] == roi and measured(r)]
                    if match:
                        measured_slots += 1
                        vals.append(row_score(match[0], component))
                vals = [v for v in vals if math.isfinite(v)]
                if vals:
                    scene_scores.append(float(np.mean(vals)))
            coverage[component] = 100.0 * measured_slots / expected_slots if expected_slots else 0.0
            if scene_scores:
                component_scores[component] = aggregate(scene_scores)
                statuses[component] = "MEASURED"
            else:
                component_scores[component] = math.nan
                statuses[component] = "MISSING_ROI"

        available = {k: v for k, v in component_scores.items() if math.isfinite(v)}
        weight_sum = sum(WEIGHTS[k] for k in available)
        total = sum(component_scores[k] * WEIGHTS[k] for k in available) / weight_sum if weight_sum else math.nan
        effective_weights = {k: (100.0 * WEIGHTS[k] / weight_sum if k in available and weight_sum else 0.0)
                             for k in WEIGHTS}

        full = [r for r in grows if r["region"] == "full_frame" and measured(r)]
        shadow_clip = [f(r, "shadow_clip_tested_pct") for r in full]
        highlight_clip = [f(r, "highlight_clip_tested_pct") for r in full]
        highlight_excess = [f(r, "highlight_clip_tested_pct") - f(r, "highlight_clip_ref_pct") for r in full]
        skin = [r for r in grows if r["region"] == "face_skin" and measured(r)]
        skin_dh = [f(r, "delta_h_deg_median") for r in skin]
        skin_dc = [f(r, "delta_c_median") for r in skin]
        skin_dl = [f(r, "delta_l_median") for r in skin]

        warnings = []
        critical_scores = [component_scores[k] for k in ("skin", "consistency", "white_highlight")
                           if math.isfinite(component_scores[k])]
        if math.isfinite(worst) and (worst > 6.0 or (critical_scores and min(critical_scores) < 35.0)):
            warnings.append("WORST_CASE_COLLAPSE")
        if math.isfinite(sd) and sd > 1.5:
            warnings.append("HIGH_DISPERSION")
        if shadow_clip and (np.nanmean(shadow_clip) > 2.0 or np.nanmax(shadow_clip) > 5.0):
            warnings.append("SHADOW_CLIPPING")
        if highlight_excess and np.nanmax(highlight_excess) > 2.0:
            warnings.append("HIGHLIGHT_CLIPPING_EXCESS")
        if skin_dh and np.nanmean(np.abs(skin_dh)) > 8.0:
            warnings.append("SKIN_HUE_DRIFT")
        if skin_dc and np.nanmean(np.abs(skin_dc)) > 5.0:
            warnings.append("SKIN_CHROMA_DRIFT")
        if any(statuses[k] == "MISSING_ROI" or coverage[k] < 60.0 for k in WEIGHTS):
            warnings.append("LOW_COVERAGE")

        result = {
            "config": LABELS.get((look, variant), f"{look} {variant}"),
            "look": look, "variant": variant, "split": split, "evidence_level": evidence,
            "evidence_label": "LEVEL B OFFLINE SIMULATION CANDIDATE" if evidence == "B" else evidence,
            "total_score": total, "available_weight_pct": weight_sum,
            "core_mean": mean, "core_median": median, "core_sd": sd,
            "core_worst": worst, "worst_scene": worst_scene,
            "shadow_clipping_pct_mean": float(np.nanmean(shadow_clip)) if shadow_clip else math.nan,
            "shadow_clipping_pct_worst": float(np.nanmax(shadow_clip)) if shadow_clip else math.nan,
            "highlight_clipping_pct_mean": float(np.nanmean(highlight_clip)) if highlight_clip else math.nan,
            "highlight_clipping_pct_worst": float(np.nanmax(highlight_clip)) if highlight_clip else math.nan,
            "skin_delta_l_mean": float(np.nanmean(skin_dl)) if skin_dl else math.nan,
            "skin_delta_c_mean_signed": float(np.nanmean(skin_dc)) if skin_dc else math.nan,
            "skin_delta_c_mean_abs": float(np.nanmean(np.abs(skin_dc))) if skin_dc else math.nan,
            "skin_delta_h_mean_signed": float(np.nanmean(skin_dh)) if skin_dh else math.nan,
            "skin_delta_h_mean_abs": float(np.nanmean(np.abs(skin_dh))) if skin_dh else math.nan,
            "warnings": ";".join(warnings) if warnings else "NONE",
        }
        for k in WEIGHTS:
            result[f"{k}_score"] = component_scores[k]
            result[f"{k}_coverage_pct"] = coverage[k]
            result[f"{k}_status"] = statuses[k]
            result[f"{k}_effective_weight_pct"] = effective_weights[k]
        results.append(result)
    return results


def fmt(x, digits=2):
    return "MISSING_ROI" if x is None or not math.isfinite(float(x)) else f"{float(x):.{digits}f}"


def write_csv(results, path):
    fields = list(results[0].keys()) if results else []
    with Path(path).open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(results)


def diagnostic_rows(rows, scenes=("S05", "S06", "S08")):
    keep_regions = {"full_frame", "face_skin", "sky", "backlight", "shadow", "highlight", "white_dress"}
    out = []
    for r in rows:
        if r["scene_id"] in scenes and r["region"] in keep_regions:
            out.append(r)
    return sorted(out, key=lambda r: (r["scene_id"], r["look"], r["variant"], r["region"]))


def write_report(results, rows, path, source_name):
    lines = [
        "# Phase 22E Baseline Stability Diagnostic",
        "",
        "**Evidence:** LEVEL B OFFLINE SIMULATION CANDIDATE. **Real camera: NO-GO.**",
        "",
        f"Source: `{source_name}`. Tuning and old hold-out are separate; the old hold-out is diagnostic only and must not be used for further tuning.",
        "",
        "Configuration note: the CSV contains four real `(look, variant)` configurations. Baseline William appears in CLEAR and FL reference contexts; it is not pooled.",
        "",
        "## Seven-weight scores",
        "",
        "| Config | Split | Total | Skin 35 | Consistency 20 | White/HL 15 | Eyes/Hair/Shadow 10 | Foliage 10 | Sky 5 | Atmosphere 5 | Coverage note |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in results:
        low = [k for k in WEIGHTS if r[f"{k}_status"] == "MISSING_ROI" or r[f"{k}_coverage_pct"] < 60]
        note = "OK" if not low else ", ".join(f"{k} {r[f'{k}_coverage_pct']:.0f}%" for k in low)
        lines.append(
            f"| {r['config']} | {r['split']} | {fmt(r['total_score'])} | {fmt(r['skin_score'])} | "
            f"{fmt(r['consistency_score'])} | {fmt(r['white_highlight_score'])} | {fmt(r['eyes_hair_shadow_score'])} | "
            f"{fmt(r['foliage_score'])} | {fmt(r['sky_score'])} | {fmt(r['atmosphere_score'])} | {note} |")
    lines += [
        "",
        "## Stability audit",
        "",
        "| Config | Split | Mean | Median | SD | Worst (scene) | Shadow clip mean/worst % | Highlight clip mean/worst % | Skin Δh signed/abs° | Skin ΔC signed/abs | Skin ΔL | Warnings |",
        "|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---|",
    ]
    for r in results:
        lines.append(
            f"| {r['config']} | {r['split']} | {fmt(r['core_mean'],3)} | {fmt(r['core_median'],3)} | {fmt(r['core_sd'],3)} | "
            f"{fmt(r['core_worst'],3)} ({r['worst_scene']}) | {fmt(r['shadow_clipping_pct_mean'],3)}/{fmt(r['shadow_clipping_pct_worst'],3)} | "
            f"{fmt(r['highlight_clipping_pct_mean'],3)}/{fmt(r['highlight_clipping_pct_worst'],3)} | "
            f"{fmt(r['skin_delta_h_mean_signed'])}/{fmt(r['skin_delta_h_mean_abs'])} | "
            f"{fmt(r['skin_delta_c_mean_signed'])}/{fmt(r['skin_delta_c_mean_abs'])} | {fmt(r['skin_delta_l_mean'])} | {r['warnings']} |")
    lines += [
        "",
        "## S05 / S06 / S08 diagnostic detail",
        "",
        "ΔL*, ΔC*, and Δh° are signed medians relative to each scene reference. Missing rows remain missing.",
        "",
        "| Scene | Split | Config | ROI | Status | ΔE00 med | ΔL* | ΔC* | Δh° | Shadow clip % | Highlight clip % |",
        "|---|---|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in diagnostic_rows(rows):
        cfg = LABELS.get((r["look"], r["variant"]), f"{r['look']} {r['variant']}")
        if measured(r):
            lines.append(
                f"| {r['scene_id']} | {r['split']} | {cfg} | {r['region']} | MEASURED | {f(r,'delta_e00_median'):.3f} | "
                f"{f(r,'delta_l_median'):.3f} | {f(r,'delta_c_median'):.3f} | {f(r,'delta_h_deg_median'):.3f} | "
                f"{f(r,'shadow_clip_tested_pct'):.3f} | {f(r,'highlight_clip_tested_pct'):.3f} |")
        else:
            lines.append(f"| {r['scene_id']} | {r['split']} | {cfg} | {r['region']} | MISSING_ROI |  |  |  |  |  |  |")
    lines += [
        "",
        "## Interpretation guardrails",
        "",
        "- Scores compare offline simulation candidates against scene references; they are not real-camera measurements.",
        "- Skin scoring is scene-relative. No fixed Lab skin target is used.",
        "- A higher total does not override worst-case, clipping, coverage, or hold-out warnings.",
        "- Scorer is locked for 22E.2 conservative-candidate intake; changing weights/formulas requires a new spec version and re-baselining.",
    ]
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_rows(path):
    with Path(path).open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        missing = REQUIRED - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Missing required columns: {sorted(missing)}")
        return list(reader)


def synthetic_rows():
    rows = []
    regions = ["full_frame", "face_skin", "eyes_hair", "white_dress", "greenery_pine_forest",
               "sky", "backlight", "highlight", "shadow"]
    for split, scenes in (("tuning", ["S01", "S02"]), ("holdout", ["S03"])):
        for scene in scenes:
            for region in regions:
                bad = scene == "S02" and region == "face_skin"
                rows.append({
                    "scene_id": scene, "split": split, "look": "CLEAR", "variant": "candidate",
                    "evidence_level": "B", "region": region,
                    "status": "ROI_NOT_APPLICABLE_OR_UNLOCKED" if scene == "S03" and region == "sky" else "MEASURED",
                    "delta_e00_median": "8" if bad else "1", "delta_e00_p95": "10" if bad else "1.5",
                    "delta_l_median": "-2" if bad else "0.5", "delta_c_median": "6" if bad else "1",
                    "delta_h_deg_median": "12" if bad else "2",
                    "highlight_clip_ref_pct": "0", "highlight_clip_tested_pct": "0",
                    "shadow_clip_ref_pct": "0", "shadow_clip_tested_pct": "7.18" if scene == "S02" and region == "full_frame" else "0",
                    "detail_gradient_ratio_tested_over_ref": "1",
                })
    return rows


def self_test():
    assert sum(WEIGHTS.values()) == 100.0
    assert aggregate([100, 100, 0]) < aggregate([70, 70, 70])  # worst-case penalty
    results = score_rows(synthetic_rows())
    assert len(results) == 2
    tuning = next(r for r in results if r["split"] == "tuning")
    holdout = next(r for r in results if r["split"] == "holdout")
    assert "SHADOW_CLIPPING" in tuning["warnings"]
    assert tuning["skin_delta_h_mean_abs"] > 0 and tuning["skin_delta_c_mean_abs"] > 0
    assert holdout["sky_status"] == "MISSING_ROI" and holdout["sky_coverage_pct"] == 0
    assert abs(holdout["available_weight_pct"] - 95.0) < 1e-9
    assert abs(sum(holdout[f"{k}_effective_weight_pct"] for k in WEIGHTS) - 100.0) < 1e-9
    # Normalization: larger error -> lower score; ΔL/C/h affect score independently.
    base = synthetic_rows()[1].copy()
    worse = dict(base, delta_l_median="8", delta_c_median="12", delta_h_deg_median="24")
    assert row_score(worse, "skin") < row_score(base, "skin")
    with tempfile.TemporaryDirectory() as td:
        csv_path, md_path = Path(td) / "scores.csv", Path(td) / "report.md"
        write_csv(results, csv_path)
        write_report(results, synthetic_rows(), md_path, "synthetic.csv")
        assert csv_path.stat().st_size > 0 and "MISSING_ROI" in md_path.read_text()
    print("SELF-TEST PASS: weights, normalization, ΔL/C/h, worst-case, missing ROI/coverage, stability warnings, CSV/MD output")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", type=Path)
    ap.add_argument("--output-csv", type=Path)
    ap.add_argument("--report", type=Path)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        self_test()
        return
    if not (args.input and args.output_csv and args.report):
        ap.error("--input, --output-csv and --report are required unless --self-test")
    rows = load_rows(args.input)
    results = score_rows(rows)
    write_csv(results, args.output_csv)
    write_report(results, rows, args.report, args.input.name)
    for r in results:
        print(r["config"], r["split"], f"total={r['total_score']:.2f}", r["warnings"])


if __name__ == "__main__":
    main()
