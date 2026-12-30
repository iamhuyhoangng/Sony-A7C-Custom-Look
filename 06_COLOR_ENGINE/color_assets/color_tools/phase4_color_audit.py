"""Offline Phase 4 color evaluation and comparison strip generator."""
import argparse
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
from look_lab import (
    GRID,
    LOOKS,
    compare,
    de00,
    grid_values,
    lab,
    parse_cube,
    read_srgb,
    save_png,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
WORK_ROOT = REPO_ROOT.parents[1] / "work"
MANIFEST_PATH = REPO_ROOT / "references" / "PHASE3_IMAGE_SAMPLE.json"
ZVLOOK_PATH = WORK_ROOT / "snap" / "tinthien7918" / "a7c-lut-studio" / "zvlook.js"
FULLRES_SOURCES = {
    3: (
        Path(r"G:\My Drive\Chỉnh sửa ảnh 2026\KHÁCH\05-12-2026 -2\JPG 05-12-2026 2\DSC08326.jpg"),
        "134c461a98776e37d0b0a913034c82a7fa2325aa6dcca257ef34b158b07306af",
    ),
    11: (
        Path(r"G:\My Drive\Chỉnh sửa ảnh 2026\KHÁCH\29-11-2026 2\JPG\DSC04032.jpg"),
        "ae61631976f8066e739b7275c335e9f305a3e5b991d0d9bf42bff9e49b4b792d",
    ),
}
PATCH_CENTERS = [
    (7, "cheek", 0.532, 0.34),
    (7, "white fabric", 0.57, 0.62),
    (7, "pink flower", 0.347, 0.91),
    (11, "sky", 0.30, 0.10),
    (18, "green grass", 0.12, 0.15),
]


def _stats(values):
    arr = np.asarray(values, dtype=float)
    return {
        "n": int(len(arr)),
        "p50": round(float(np.percentile(arr, 50)), 4),
        "p95": round(float(np.percentile(arr, 95)), 4),
        "max": round(float(np.max(arr)), 4),
    }


def _lut_from_cube(cube_path):
    size, dmin, dmax, table = parse_cube(cube_path.read_text(encoding="utf-8"))
    if size != GRID or dmin != (0.0, 0.0, 0.0) or dmax != (1.0, 1.0, 1.0):
        raise ValueError(f"Unexpected cube format in {cube_path}")
    return ImageFilter.Color3DLUT(size, table)


def _measure_neutral_ramp(fn, lut):
    analytic = [fn(i / 255.0, i / 255.0, i / 255.0) for i in range(256)]
    analytic_q = [round(c[0] * 255.0) for c in analytic]
    ramp_img = Image.fromarray(
        np.arange(256, dtype=np.uint8)[:, None, None].repeat(3, axis=2), "RGB"
    )
    lut_out = np.asarray(ramp_img.filter(lut))[:, 0, 0].astype(int)
    lut_diffs = np.diff(lut_out)
    analytic_diffs = np.diff(analytic_q)
    return {
        "analytic_unique_levels": len(set(analytic_q)),
        "analytic_plateaus": int((np.asarray(analytic_diffs) == 0).sum()),
        "lut_unique_levels": int(len(np.unique(lut_out))),
        "lut_plateaus": int((lut_diffs == 0).sum()),
        "lut_plateau_indices": [int(i) for i in np.where(lut_diffs == 0)[0]],
        "lut_monotone": bool(np.all(lut_diffs >= 0)),
        "min_float_step": round(
            min(analytic[i + 1][0] - analytic[i][0] for i in range(255)), 6
        ),
        "black_out": [round(v, 7) for v in analytic[0]],
        "white_out": [round(v, 7) for v in analytic[-1]],
    }


def _measure_previews(preview_dir, lut):
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    all_errs = []
    tamron_errs = []
    viltrox_errs = []
    per_image = []
    hi = {
        "total_pixels": 0,
        "min_ge_230": 0,
        "min_ge_230_changed": 0,
        "max_ge_230": 0,
        "max_ge_230_changed": 0,
        "max_200_229": 0,
        "max_200_229_changed": 0,
        "new_channel_clips_lt255_to_255": 0,
    }
    regions = {
        "skin_15_48": [],
        "whites_L80_C15": [],
        "flowers_275_345": [],
        "sky_200_275": [],
        "foliage_75_155": [],
        "shadows_L_lt_22": [],
    }
    for row in manifest:
        path = preview_dir / f"{row['id']:02}.jpg"
        if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError(f"Preview hash mismatch for {path}")
        im, _ = read_srgb(path, True)
        a = np.asarray(im)
        b = np.asarray(im.filter(lut))
        hi["total_pixels"] += im.width * im.height
        changed = (a != b).any(axis=2)
        m_min230 = a.min(axis=2) >= 230
        m_max230 = a.max(axis=2) >= 230
        m_200 = (a.max(axis=2) >= 200) & (a.max(axis=2) < 230)
        hi["min_ge_230"] += int(m_min230.sum())
        hi["min_ge_230_changed"] += int((m_min230 & changed).sum())
        hi["max_ge_230"] += int(m_max230.sum())
        hi["max_ge_230_changed"] += int((m_max230 & changed).sum())
        hi["max_200_229"] += int(m_200.sum())
        hi["max_200_229_changed"] += int((m_200 & changed).sum())
        hi["new_channel_clips_lt255_to_255"] += int(
            ((a < 255) & (b == 255)).any(axis=2).sum()
        )

        sa = a[::40, ::40].reshape(-1, 3) / 255.0
        sb = b[::40, ::40].reshape(-1, 3) / 255.0
        errs = [de00(lab(p), lab(q)) for p, q in zip(sa, sb)]
        all_errs.extend(errs)
        if "Tamron" in row["lens"] or "A063" in row["lens"]:
            tamron_errs.extend(errs)
        else:
            viltrox_errs.extend(errs)
        per_image.append({"id": row["id"], "lens": row["lens"], **_stats(errs)})

        ra = a[::30, ::30].reshape(-1, 3) / 255.0
        rb = b[::30, ::30].reshape(-1, 3) / 255.0
        for p, q in zip(ra, rb):
            la, lb = lab(p), lab(q)
            ca, cb = math.hypot(la[1], la[2]), math.hypot(lb[1], lb[2])
            h = math.degrees(math.atan2(la[2], la[1])) % 360.0
            rec = (lb[0] - la[0], lb[1] - la[1], lb[2] - la[2], cb - ca, de00(la, lb))
            if 15.0 <= h <= 48.0 and 35.0 <= la[0] <= 85.0 and 8.0 <= ca <= 45.0:
                regions["skin_15_48"].append(rec)
            elif la[0] >= 80.0 and ca <= 15.0:
                regions["whites_L80_C15"].append(rec)
            elif 275.0 <= h <= 345.0 and 25.0 <= la[0] <= 85.0 and ca >= 15.0:
                regions["flowers_275_345"].append(rec)
            elif 200.0 <= h <= 275.0 and 60.0 <= la[0] <= 95.0 and ca >= 3.0:
                regions["sky_200_275"].append(rec)
            elif 75.0 <= h <= 155.0 and 15.0 <= la[0] <= 75.0 and ca >= 10.0:
                regions["foliage_75_155"].append(rec)
            elif la[0] < 22.0:
                regions["shadows_L_lt_22"].append(rec)

    region_summary = {}
    for k, pts in regions.items():
        arr = np.asarray(pts, dtype=float)
        region_summary[k] = {
            "n": int(len(arr)),
            "med_dL": round(float(np.median(arr[:, 0])), 3),
            "med_da": round(float(np.median(arr[:, 1])), 3),
            "med_db": round(float(np.median(arr[:, 2])), 3),
            "med_dC": round(float(np.median(arr[:, 3])), 3),
            "med_dE00": round(float(np.median(arr[:, 4])), 3),
            "p95_dE00": round(float(np.percentile(arr[:, 4], 95)), 3),
        }

    patch_summary = {}
    for idx, label, x, y in PATCH_CENTERS:
        im, _ = read_srgb(preview_dir / f"{idx:02}.jpg", True)
        px, py = round(im.width * x), round(im.height * y)
        roi = im.crop((px - 5, py - 5, px + 6, py + 6))
        a = np.asarray(roi).reshape(-1, 3) / 255.0
        b = np.asarray(roi.filter(lut)).reshape(-1, 3) / 255.0
        ma, mb = np.median(a, axis=0), np.median(b, axis=0)
        la, lb = lab(ma), lab(mb)
        ca, cb = math.hypot(la[1], la[2]), math.hypot(lb[1], lb[2])
        patch_summary[f"{idx:02}_{label}"] = {
            "in_rgb": [round(float(v * 255), 1) for v in ma],
            "out_rgb": [round(float(v * 255), 1) for v in mb],
            "dL": round(lb[0] - la[0], 3),
            "da": round(lb[1] - la[1], 3),
            "db": round(lb[2] - la[2], 3),
            "dC": round(cb - ca, 3),
            "dE00": round(de00(la, lb), 3),
        }

    return {
        "overall": _stats(all_errs),
        "tamron_a063": _stats(tamron_errs),
        "viltrox_85": _stats(viltrox_errs),
        "highlights_and_clipping": hi,
        "regions": region_summary,
        "patches": patch_summary,
        "per_image": per_image,
    }


def _measure_fullres(lut):
    out = {}
    for idx, (path, expected_sha) in FULLRES_SOURCES.items():
        if not path.exists():
            out[f"sample_{idx:02}"] = {"available": False}
            continue
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        if sha != expected_sha:
            raise ValueError(f"Full-res SHA mismatch for {path}: {sha}")
        im, _ = read_srgb(path, False)
        a = np.asarray(im)[::80, ::80].copy()
        b = np.asarray(Image.fromarray(a).filter(lut))
        errs = [
            de00(lab(p / 255.0), lab(q / 255.0))
            for p, q in zip(a.reshape(-1, 3), b.reshape(-1, 3))
        ]
        out[f"sample_{idx:02}"] = {
            "available": True,
            "sha256": sha,
            "size": list(im.size),
            **_stats(errs),
        }
    return out


def _measure_recipe_conversion(cube_path):
    raw = subprocess.check_output(
        ["node", str(REPO_ROOT / "tools" / "compare_recipe.mjs"), str(ZVLOOK_PATH), str(cube_path)],
        text=True,
    )
    data = json.loads(raw)
    _, full, fitted, no_grid = np.transpose(np.asarray(data["samples"]), (1, 0, 2))
    err_grid = [de00(lab(a), lab(b)) for a, b in zip(full, fitted)]
    err_3x3_1d = [de00(lab(a), lab(b)) for a, b in zip(full, no_grid)]
    return {
        "bundle_bytes": data["bytes"],
        "black": data["black"],
        "white": data["white"],
        "curve_matrix_3x3_1d": _stats(err_3x3_1d),
        "curve_matrix_grid": _stats(err_grid),
    }


def _render_side_by_side(preview_dir, out_path, panels_spec):
    """Render rows for samples #07 and #11 with custom LUT panels."""
    luts = {}
    for _, key, _ in panels_spec:
        if key != "stock":
            fn = LOOKS[key][0]
            luts[key] = ImageFilter.Color3DLUT(GRID, list(grid_values(fn)))
    rows_imgs = []
    profile = None
    for idx, sample_tag in [(7, "#07 Viltrox 85mm"), (11, "#11 Tamron 28-75mm")]:
        im, profile = read_srgb(preview_dir / f"{idx:02}.jpg", True)
        w, h = ImageOps.contain(im, (540, 540)).size
        resized_stock = im.resize((w, h), Image.Resampling.LANCZOS)
        row_items = []
        for title, key, _ in panels_spec:
            if key == "stock":
                panel = resized_stock
            else:
                panel = im.filter(luts[key]).resize((w, h), Image.Resampling.LANCZOS)
            row_items.append((f"{sample_tag} | {title}", panel))
        rows_imgs.append((w, h, row_items))
    cols = len(panels_spec)
    w, h = rows_imgs[0][0], rows_imgs[0][1]
    sheet = Image.new("RGB", (w * cols, (h + 28) * len(rows_imgs)), "#181818")
    draw = ImageDraw.Draw(sheet)
    for r_idx, (_, _, items) in enumerate(rows_imgs):
        for c_idx, (caption, panel) in enumerate(items):
            x, y = c_idx * w, r_idx * (h + 28)
            sheet.paste(panel, (x, y))
            draw.text((x + 4, y + h + 6), caption, fill="white")
    save_png(sheet, out_path, profile)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previews", type=Path, default=WORK_ROOT / "phase3-private")
    parser.add_argument("--out-dir", type=Path, default=WORK_ROOT / "phase4-private")
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    cubes = {
        "clear01": REPO_ROOT / "lut" / "CLEAR" / "HOANG_CLEAR_study_01_sRGB.cube",
        "clear02": REPO_ROOT / "lut" / "CLEAR" / "HOANG_CLEAR_study_02_sRGB.cube",
        "fl01": REPO_ROOT / "lut" / "FL_INSPIRED" / "HOANG_FL_inspired_research_01_sRGB.cube",
    }

    report = {}
    for key, cube_path in cubes.items():
        fn = LOOKS[key][0]
        lut = _lut_from_cube(cube_path)
        report[key] = {
            "cube_path": str(cube_path.relative_to(REPO_ROOT)),
            "sha256": hashlib.sha256(cube_path.read_bytes()).hexdigest(),
            "neutral_ramp": _measure_neutral_ramp(fn, lut),
            "previews_18": _measure_previews(args.previews, lut),
            "fullres": _measure_fullres(lut),
            "recipe_3x3_1d": _measure_recipe_conversion(cube_path),
        }

    metrics_path = args.out_dir / "phase4_color_metrics.json"
    metrics_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    # Generate comparison strips (overwrite safe only for fresh files, unlink if re-running)
    strips = [
        ("CLEAR_study02_Viltrox_strength.png", lambda p: compare(
            args.previews / "07.jpg", p, True, [0, 25, 50, 75, 100],
            fn=LOOKS["clear02"][0], label="HOANG CLEAR 02"
        )),
        ("CLEAR_study02_Tamron_strength.png", lambda p: compare(
            args.previews / "11.jpg", p, True, [0, 25, 50, 75, 100],
            fn=LOOKS["clear02"][0], label="HOANG CLEAR 02"
        )),
        ("CLEAR_study01_vs_study02_compare.png", lambda p: _render_side_by_side(
            args.previews, p,
            [("Stock 0%", "stock", 0), ("CLEAR study01 100%", "clear01", 100), ("CLEAR study02 100%", "clear02", 100)],
        )),
        ("FL_inspired_01_preview.png", lambda p: _render_side_by_side(
            args.previews, p,
            [("Stock 0%", "stock", 0), ("RESEARCH-ONLY FL-INSPIRED 01 (NOT A7C II FL)", "fl01", 100)],
        )),
    ]
    for filename, builder in strips:
        target = args.out_dir / filename
        if target.exists():
            target.unlink()
        builder(target)
        print("Wrote", target)

    print("Metrics saved to", metrics_path)


if __name__ == "__main__":
    main()
