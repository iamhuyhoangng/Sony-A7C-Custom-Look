#!/usr/bin/env python3
"""Read-only neutral/skin ROI colour auditor (numpy + Pillow only).

Inputs are already-rendered RGB images (for example JPEG/TIFF exports).
The tool never writes to an input image.  It can compare a WB-anchored
reference against labelled variants such as CLEAR 75%, CLEAR 100% and FL.
ROI coordinates are x0 y0 x1 y1, with x1/y1 exclusive.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Dict, Iterable, Mapping, Sequence, Tuple

import numpy as np
from PIL import Image

ROI = Tuple[int, int, int, int]
# sRGB D65 matrix and reference white.
_RGB_TO_XYZ = np.array(
    [[0.4124564, 0.3575761, 0.1804375],
     [0.2126729, 0.7151522, 0.0721750],
     [0.0193339, 0.1191920, 0.9503041]], dtype=np.float64)
_D65 = np.array([0.95047, 1.0, 1.08883], dtype=np.float64)


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_rgb(path: str | Path) -> np.ndarray:
    """Load an image as an owned uint8 HxWx3 array without modifying it."""
    with Image.open(path) as image:
        return np.array(image.convert("RGB"), dtype=np.uint8, copy=True)


def validate_roi(roi: Sequence[int], shape: Sequence[int], name: str = "roi") -> ROI:
    if len(roi) != 4:
        raise ValueError(f"{name} must contain x0 y0 x1 y1")
    x0, y0, x1, y1 = (int(v) for v in roi)
    height, width = int(shape[0]), int(shape[1])
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        raise ValueError(
            f"{name}={x0,y0,x1,y1} outside image {width}x{height} or empty")
    return x0, y0, x1, y1


def srgb_to_linear(rgb: np.ndarray) -> np.ndarray:
    x = np.asarray(rgb, dtype=np.float64) / 255.0
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(linear: np.ndarray) -> np.ndarray:
    x = np.clip(np.asarray(linear, dtype=np.float64), 0.0, 1.0)
    y = np.where(x <= 0.0031308, 12.92 * x, 1.055 * x ** (1.0 / 2.4) - 0.055)
    return np.rint(np.clip(y, 0.0, 1.0) * 255.0).astype(np.uint8)


def linear_rgb_to_lab(linear: np.ndarray) -> np.ndarray:
    xyz = np.asarray(linear, dtype=np.float64) @ _RGB_TO_XYZ.T
    ratio = xyz / _D65
    eps = 216.0 / 24389.0
    kappa = 24389.0 / 27.0
    f = np.where(ratio > eps, np.cbrt(ratio), (kappa * ratio + 16.0) / 116.0)
    lab = np.empty_like(f)
    lab[..., 0] = 116.0 * f[..., 1] - 16.0
    lab[..., 1] = 500.0 * (f[..., 0] - f[..., 1])
    lab[..., 2] = 200.0 * (f[..., 1] - f[..., 2])
    return lab


def srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    return linear_rgb_to_lab(srgb_to_linear(rgb))


def delta_e_76(lab1: Sequence[float], lab2: Sequence[float]) -> float:
    return float(np.linalg.norm(np.asarray(lab2, float) - np.asarray(lab1, float)))


def delta_e_00(lab1: Sequence[float], lab2: Sequence[float]) -> float:
    """CIEDE2000, kL=kC=kH=1."""
    l1, a1, b1 = map(float, lab1)
    l2, a2, b2 = map(float, lab2)
    c1, c2 = math.hypot(a1, b1), math.hypot(a2, b2)
    c_bar = (c1 + c2) / 2.0
    g = 0.5 * (1.0 - math.sqrt(c_bar ** 7 / (c_bar ** 7 + 25.0 ** 7))) if c_bar else 0.5
    a1p, a2p = (1.0 + g) * a1, (1.0 + g) * a2
    c1p, c2p = math.hypot(a1p, b1), math.hypot(a2p, b2)

    def hue(ap: float, b: float) -> float:
        if ap == 0.0 and b == 0.0:
            return 0.0
        h = math.degrees(math.atan2(b, ap))
        return h + 360.0 if h < 0 else h

    h1p, h2p = hue(a1p, b1), hue(a2p, b2)
    dlp, dcp = l2 - l1, c2p - c1p
    if c1p * c2p == 0:
        dhp = 0.0
    elif abs(h2p - h1p) <= 180.0:
        dhp = h2p - h1p
    elif h2p - h1p > 180.0:
        dhp = h2p - h1p - 360.0
    else:
        dhp = h2p - h1p + 360.0
    d_hp = 2.0 * math.sqrt(c1p * c2p) * math.sin(math.radians(dhp) / 2.0)
    l_bar, c_bar_p = (l1 + l2) / 2.0, (c1p + c2p) / 2.0
    if c1p * c2p == 0:
        h_bar = h1p + h2p
    elif abs(h1p - h2p) <= 180.0:
        h_bar = (h1p + h2p) / 2.0
    elif h1p + h2p < 360.0:
        h_bar = (h1p + h2p + 360.0) / 2.0
    else:
        h_bar = (h1p + h2p - 360.0) / 2.0
    t = (1.0 - 0.17 * math.cos(math.radians(h_bar - 30.0))
         + 0.24 * math.cos(math.radians(2.0 * h_bar))
         + 0.32 * math.cos(math.radians(3.0 * h_bar + 6.0))
         - 0.20 * math.cos(math.radians(4.0 * h_bar - 63.0)))
    d_theta = 30.0 * math.exp(-(((h_bar - 275.0) / 25.0) ** 2))
    r_c = 2.0 * math.sqrt(c_bar_p ** 7 / (c_bar_p ** 7 + 25.0 ** 7)) if c_bar_p else 0.0
    s_l = 1.0 + (0.015 * (l_bar - 50.0) ** 2) / math.sqrt(20.0 + (l_bar - 50.0) ** 2)
    s_c, s_h = 1.0 + 0.045 * c_bar_p, 1.0 + 0.015 * c_bar_p * t
    r_t = -math.sin(math.radians(2.0 * d_theta)) * r_c
    return float(math.sqrt((dlp / s_l) ** 2 + (dcp / s_c) ** 2 + (d_hp / s_h) ** 2
                           + r_t * (dcp / s_c) * (d_hp / s_h)))


def roi_pixels(image: np.ndarray, roi: Sequence[int], name: str = "roi") -> np.ndarray:
    x0, y0, x1, y1 = validate_roi(roi, image.shape, name)
    return image[y0:y1, x0:x1].reshape(-1, 3)


def neutral_wb_gains(image: np.ndarray, neutral_roi: Sequence[int]) -> np.ndarray:
    """Linear-RGB gains making the neutral ROI median channel-balanced.

    The target is the median linear channel mean, so overall exposure is
    approximately preserved.  A black/degenerate neutral patch is rejected.
    """
    pixels = roi_pixels(image, neutral_roi, "neutral_roi")
    median_linear = np.median(srgb_to_linear(pixels), axis=0)
    if np.any(median_linear <= 1e-9) or not np.all(np.isfinite(median_linear)):
        raise ValueError("neutral_roi is black or degenerate; choose a lit white/grey patch")
    return float(np.mean(median_linear)) / median_linear


def apply_wb_gains(image: np.ndarray, gains: Sequence[float]) -> np.ndarray:
    """Return a new uint8 image; the source array is not modified."""
    return linear_to_srgb(srgb_to_linear(image) * np.asarray(gains, dtype=np.float64))


def anchor_white_balance(image: np.ndarray, neutral_roi: Sequence[int]) -> Tuple[np.ndarray, np.ndarray]:
    gains = neutral_wb_gains(image, neutral_roi)
    return apply_wb_gains(image, gains), gains


def roi_lab_median(image: np.ndarray, roi: Sequence[int], name: str = "roi") -> np.ndarray:
    return np.median(srgb_to_lab(roi_pixels(image, roi, name)), axis=0)


def global_lightness_stats(image: np.ndarray) -> Dict[str, float]:
    lightness = srgb_to_lab(image)[..., 0]
    p01, p05, p95 = np.percentile(lightness, [1, 5, 95])
    return {
        "shadow_p01_L": float(p01),
        "shadow_p05_L": float(p05),
        "highlight_p95_L": float(p95),
        "contrast_p95_minus_p05_L": float(p95 - p05),
    }


def compare_images(reference: np.ndarray,
                   variants: Mapping[str, np.ndarray],
                   neutral_roi: Sequence[int],
                   skin_roi: Sequence[int],
                   anchor_mode: str = "reference") -> Dict[str, object]:
    """Compare variants with reference.

    anchor_mode:
      reference: derive WB gains from reference neutral ROI, apply same gains
                 to reference and every variant (default; preserves look shift)
      each:      derive gains separately from each image's neutral ROI
      none:      no WB anchoring
    """
    if anchor_mode not in {"reference", "each", "none"}:
        raise ValueError("anchor_mode must be reference, each or none")
    ref = np.array(reference, copy=True)
    validate_roi(neutral_roi, ref.shape, "neutral_roi")
    validate_roi(skin_roi, ref.shape, "skin_roi")
    ref_gains = neutral_wb_gains(ref, neutral_roi) if anchor_mode != "none" else np.ones(3)
    ref_anchored = apply_wb_gains(ref, ref_gains)
    result: Dict[str, object] = {
        "anchor_mode": anchor_mode,
        "reference_wb_gains_linear_rgb": [float(x) for x in ref_gains],
        "reference": {
            "neutral_lab_median": [float(x) for x in roi_lab_median(ref_anchored, neutral_roi, "neutral_roi")],
            "skin_lab_median": [float(x) for x in roi_lab_median(ref_anchored, skin_roi, "skin_roi")],
            **global_lightness_stats(ref_anchored),
        },
        "variants": {},
    }
    ref_labs = {
        "neutral": roi_lab_median(ref_anchored, neutral_roi, "neutral_roi"),
        "skin": roi_lab_median(ref_anchored, skin_roi, "skin_roi"),
    }
    for label, variant in variants.items():
        image = np.array(variant, copy=True)
        if image.shape != ref.shape:
            raise ValueError(f"variant {label!r} shape {image.shape} != reference {ref.shape}")
        if anchor_mode == "reference":
            gains = ref_gains
        elif anchor_mode == "each":
            gains = neutral_wb_gains(image, neutral_roi)
        else:
            gains = np.ones(3)
        anchored = apply_wb_gains(image, gains)
        entry: Dict[str, object] = {
            "wb_gains_linear_rgb": [float(x) for x in gains],
            **global_lightness_stats(anchored),
            "rois": {},
        }
        for roi_name, roi in (("neutral", neutral_roi), ("skin", skin_roi)):
            lab = roi_lab_median(anchored, roi, f"{roi_name}_roi")
            delta = lab - ref_labs[roi_name]
            entry["rois"][roi_name] = {  # type: ignore[index]
                "lab_median": [float(x) for x in lab],
                "reference_lab_median": [float(x) for x in ref_labs[roi_name]],
                "delta_L": float(delta[0]),
                "delta_a_pink_green": float(delta[1]),
                "delta_b_blue_yellow": float(delta[2]),
                "delta_e_76": delta_e_76(ref_labs[roi_name], lab),
                "delta_e_00": delta_e_00(ref_labs[roi_name], lab),
            }
        result["variants"][label] = entry  # type: ignore[index]
    return result


def format_markdown(report: Mapping[str, object]) -> str:
    ref = report["reference"]  # type: ignore[assignment]
    lines = [
        f"WB anchor mode: `{report['anchor_mode']}`; reference gains (linear RGB): "
        + ", ".join(f"{x:.6f}" for x in report["reference_wb_gains_linear_rgb"]),  # type: ignore[union-attr]
        "",
        "| Image | ROI | L* | a* | b* | ΔL* | Δa* hồng–xanh lá | Δb* xanh dương–vàng | ΔE76 | ΔE00 | p01 L* | p05 L* | p95−p05 L* |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for roi_name in ("neutral", "skin"):
        lab = ref[f"{roi_name}_lab_median"]  # type: ignore[index]
        lines.append(
            f"| reference | {roi_name} | {lab[0]:.3f} | {lab[1]:.3f} | {lab[2]:.3f} | "
            f"0.000 | 0.000 | 0.000 | 0.000 | 0.000 | {ref['shadow_p01_L']:.3f} | "
            f"{ref['shadow_p05_L']:.3f} | {ref['contrast_p95_minus_p05_L']:.3f} |")  # type: ignore[index]
    for label, entry in report["variants"].items():  # type: ignore[union-attr]
        for roi_name in ("neutral", "skin"):
            roi = entry["rois"][roi_name]
            lab = roi["lab_median"]
            lines.append(
                f"| {label} | {roi_name} | {lab[0]:.3f} | {lab[1]:.3f} | {lab[2]:.3f} | "
                f"{roi['delta_L']:+.3f} | {roi['delta_a_pink_green']:+.3f} | "
                f"{roi['delta_b_blue_yellow']:+.3f} | {roi['delta_e_76']:.3f} | "
                f"{roi['delta_e_00']:.3f} | {entry['shadow_p01_L']:.3f} | "
                f"{entry['shadow_p05_L']:.3f} | {entry['contrast_p95_minus_p05_L']:.3f} |")
    return "\n".join(lines) + "\n"


def _parse_variant(text: str) -> Tuple[str, Path]:
    if "=" not in text:
        raise argparse.ArgumentTypeError("variant must be LABEL=PATH, e.g. 'CLEAR 75%=clear75.jpg'")
    label, path = text.split("=", 1)
    if not label.strip() or not path.strip():
        raise argparse.ArgumentTypeError("variant label and path must be non-empty")
    return label.strip(), Path(path)


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", required=True, type=Path)
    parser.add_argument("--variant", action="append", default=[], type=_parse_variant,
                        help="repeatable LABEL=PATH, e.g. 'CLEAR 75%=a.jpg' 'CLEAR 100%=b.jpg' 'FL=c.jpg'")
    parser.add_argument("--neutral-roi", required=True, nargs=4, type=int, metavar=("X0", "Y0", "X1", "Y1"))
    parser.add_argument("--skin-roi", required=True, nargs=4, type=int, metavar=("X0", "Y0", "X1", "Y1"))
    parser.add_argument("--anchor-mode", choices=("reference", "each", "none"), default="reference")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    parser.add_argument("--output", type=Path, help="optional report path; never an input image")
    args = parser.parse_args(list(argv) if argv is not None else None)

    inputs = [args.reference] + [path for _, path in args.variant]
    hashes_before = {str(path): sha256_file(path) for path in inputs}
    if args.output and args.output.resolve() in {path.resolve() for path in inputs}:
        parser.error("--output must not overwrite an input image")
    reference = load_rgb(args.reference)
    variants = {label: load_rgb(path) for label, path in args.variant}
    if len(variants) != len(args.variant):
        parser.error("variant labels must be unique")
    report = compare_images(reference, variants, args.neutral_roi, args.skin_roi, args.anchor_mode)
    hashes_after = {str(path): sha256_file(path) for path in inputs}
    if hashes_before != hashes_after:
        raise RuntimeError("input image changed during audit")
    report["input_sha256_unchanged"] = hashes_after
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n" if args.format == "json" else format_markdown(report)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
