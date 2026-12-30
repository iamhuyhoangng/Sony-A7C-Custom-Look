#!/usr/bin/env python3
"""Deterministic synthetic fixture generator for offline simulator & LUT testing.

DISCLAIMER (MANDATORY):
- All outputs produced by this script are 100% SYNTHETIC test fixtures.
- They are strictly for functional/smoke testing of the Python pipeline, LUT
  importer, and LCD simulator on clean machines without private assets.
- They NEVER represent, approximate, or verify William's proprietary frozen
  CLEAR / FL Creative Look color science (.cube / .xmp).
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image


def generate_synthetic_jpeg(out_path: Path, width: int = 1200, height: int = 800) -> str:
    """Create a deterministic synthetic color-gradient + Macbeth-like patch JPEG."""
    y = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]

    r = np.clip(0.15 + 0.70 * x + 0.10 * np.sin(y * np.pi), 0.0, 1.0)
    g = np.clip(0.18 + 0.55 * (1.0 - y) + 0.15 * x, 0.0, 1.0)
    b = np.clip(0.20 + 0.60 * y + 0.10 * (1.0 - x), 0.0, 1.0)
    img = np.stack([r, g, b], axis=-1)

    # Overlay deterministic 6x2 neutral & primary synthetic patches in center
    patches = [
        (0.10, 0.10, 0.10), (0.35, 0.35, 0.35), (0.65, 0.65, 0.65),
        (0.90, 0.90, 0.90), (0.78, 0.56, 0.45), (0.68, 0.46, 0.36),
        (0.80, 0.22, 0.22), (0.22, 0.68, 0.30), (0.20, 0.38, 0.78),
        (0.85, 0.75, 0.25), (0.70, 0.30, 0.65), (0.25, 0.70, 0.75),
    ]
    pw, ph = width // 10, height // 8
    x0 = (width - 6 * pw) // 2
    y0 = (height - 2 * ph) // 2
    for idx, color in enumerate(patches):
        row, col = divmod(idx, 6)
        yy0, yy1 = y0 + row * ph, y0 + (row + 1) * ph - 4
        xx0, xx1 = x0 + col * pw, x0 + (col + 1) * pw - 4
        img[yy0:yy1, xx0:xx1, :] = color

    arr = np.round(np.clip(img, 0.0, 1.0) * 255.0).astype(np.uint8)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr, mode="RGB").save(out_path, format="JPEG", quality=92, subsampling=0)
    return hashlib.sha256(out_path.read_bytes()).hexdigest()


def generate_synthetic_cube(out_path: Path, size: int = 17, warm: bool = False) -> str:
    """Create a deterministic 17^3 synthetic .cube LUT (identity or mild warm shift)."""
    lines = [
        "# SYNTHETIC TEST LUT ONLY — NOT PROPRIETARY COLOR SCIENCE",
        f'TITLE "SYNTHETIC_{"WARM" if warm else "IDENTITY"}_{size}"',
        f"LUT_3D_SIZE {size}",
        "DOMAIN_MIN 0.0 0.0 0.0",
        "DOMAIN_MAX 1.0 1.0 1.0",
    ]
    denom = float(size - 1)
    for b_i in range(size):
        b = b_i / denom
        for g_i in range(size):
            g = g_i / denom
            for r_i in range(size):
                r = r_i / denom
                if warm:
                    rr = min(1.0, r * 1.04 + 0.01 * (1.0 - r))
                    gg = min(1.0, g * 1.01)
                    bb = max(0.0, b * 0.94)
                else:
                    rr, gg, bb = r, g, b
                lines.append(f"{rr:.6f} {gg:.6f} {bb:.6f}")

    payload = ("\n".join(lines) + "\n").encode("utf-8")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(payload)
    return hashlib.sha256(payload).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate deterministic synthetic JPEG and 17^3 .cube fixtures.")
    parser.add_argument("--out-dir", type=Path, default=Path(__file__).resolve().parent / "generated", help="Output directory")
    args = parser.parse_args()

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    jpeg_path = out_dir / "synthetic_test_chart_1200x800.jpg"
    id_cube = out_dir / "synthetic_identity_17.cube"
    warm_cube = out_dir / "synthetic_warm_17.cube"

    manifest = {
        "disclaimer": "SYNTHETIC_FIXTURES_ONLY_NOT_PROPRIETARY_COLOR_VERIFICATION",
        "files": {
            jpeg_path.name: generate_synthetic_jpeg(jpeg_path),
            id_cube.name: generate_synthetic_cube(id_cube, size=17, warm=False),
            warm_cube.name: generate_synthetic_cube(warm_cube, size=17, warm=True),
        },
    }
    manifest_path = out_dir / "synthetic_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
