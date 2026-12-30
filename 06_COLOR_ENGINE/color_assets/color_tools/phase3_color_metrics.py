"""Measure a captured host-converter comparison or manually located image patches."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import ImageFilter

from look_lab import GRID, de00, grid_values, lab, read_srgb


def distances(a, b):
    return np.array([de00(lab(x), lab(y)) for x, y in zip(a, b)])


def stats(values):
    return "p50 %.3f  p95 %.3f  max %.3f" % tuple(np.percentile(values, [50, 95, 100]))


def recipe(path):
    data = json.loads(path.read_bytes())
    rgb, full, fitted, no_grid = np.transpose(np.asarray(data["samples"]), (1, 0, 2))
    for name, values in [("curve+matrix+grid", fitted), ("curve+matrix", no_grid)]:
        errors = distances(full, values)
        print(name, len(values), stats(errors), "worst RGB", rgb[errors.argmax()])


def patches(folder):
    # Centers in normalized coordinates of the unrotated embedded JPEG.
    centers = [(7, "cheek", .532, .34), (7, "white fabric", .57, .62),
               (7, "pink flower", .347, .91), (11, "sky", .30, .10),
               (18, "green grass", .12, .15)]
    lut = ImageFilter.Color3DLUT(GRID, list(grid_values()))
    for index, label, x, y in centers:
        path = folder / f"{index:02}.jpg"
        im, _ = read_srgb(path, True)
        px, py = round(im.width*x), round(im.height*y)
        roi = im.crop((px-5, py-5, px+6, py+6))
        before = np.asarray(roi).reshape(-1, 3) / 255
        after = np.asarray(roi.filter(lut)).reshape(-1, 3) / 255
        print(label, hashlib.sha256(path.read_bytes()).hexdigest()[:12],
              np.round(np.median(before, axis=0)*255), stats(distances(before, after)))


def preview_sample(folder):
    manifest = Path(__file__).resolve().parents[1] / "references" / "PHASE3_IMAGE_SAMPLE.json"
    lut = ImageFilter.Color3DLUT(GRID, list(grid_values()))
    bright_count = bright_changed = new_white = total = sampled = 0
    for row in json.loads(manifest.read_text(encoding="utf-8")):
        path = folder / f"{row['id']:02}.jpg"
        if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError(f"Unexpected preview for sample {row['id']}")
        im, _ = read_srgb(path, True)
        a, b = np.asarray(im), np.asarray(im.filter(lut))
        light = a.min(axis=2) >= 230
        bright_count += int(light.sum())
        bright_changed += int((light & (a != b).any(axis=2)).sum())
        new_white += int(((a.min(axis=2) < 255) & (b.min(axis=2) == 255)).sum())
        total += im.width * im.height
        errors = distances(a[::40, ::40].reshape(-1, 3)/255, b[::40, ::40].reshape(-1, 3)/255)
        sampled += len(errors)
        print(row["id"], row["lens"], stats(errors))
    print("pixels", total, "sampled", sampled, "bright", bright_count,
          "bright changed", bright_changed, "new white", new_white)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--recipe", type=Path)
    group.add_argument("--patches", type=Path)
    group.add_argument("--previews", type=Path)
    args = parser.parse_args()
    if args.recipe:
        recipe(args.recipe)
    elif args.patches:
        patches(args.patches)
    else:
        preview_sample(args.previews)
