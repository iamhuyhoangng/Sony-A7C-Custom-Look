#!/usr/bin/env python3
"""S8-B synthetic Phase20 smoke fixture generator (self-contained).

The baseline Phase20 simulator smoke
(04_LCD_SIMULATOR/smoke_test_phase20.py) needs, relative to its
repo root: frozen/FREEZE_SHA256SUMS.txt with exactly 13 verified
entries, the CLEAR/FL 33^3 .cube LUTs at the registry paths, and
>=8 sample JPEGs in ../work/PHASE17B_RAW_ACCEPTANCE/ooc_jpegs
(relative to the sim repo's grandparent). Those were external to
the package, so the smoke was NOT_RUNNABLE_SAMPLE_ABSENT.

This generator builds a SYNTHETIC overlay for a *copy* of the
baseline sim repo (baseline tree itself is never edited):
deterministic gradient/checker sample JPEGs (1200x800, EXIF
SONY/ILCE-7C orientation 1, sRGB ICC), synthetic CLEAR/FL-like
33^3 cubes (warm lift / faded cool -- NOT frozen colour, NOT
Phase 22E, no colour claim), synthetic XMP/ISP-table placeholders
and a 13-entry freeze manifest over exactly those synthetic
files. A green smoke on this fixture proves simulator mechanics
(geometry, parity plumbing, protect/delete, calibration
isolation, error recovery) only: 0/18 body-verified, REAL CAMERA
NO-GO, isp_sync_gate=0, colour freeze untouched.
"""
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms

LABEL = "SYNTHETIC_FIXTURE_NOT_FROZEN_COLOUR"

CLEAR_JPEG_CUBE = ("lut/CLEAR/jpeg_first_05/"
                   "HOANG_CLEAR_v5_Commercial_JPEG_33.cube")
CLEAR_RAW_CUBE = ("lut/CLEAR/jpeg_first_05/"
                  "HOANG_CLEAR_v5_Commercial_RAWMatch_33.cube")
FL_JPEG_CUBE = ("lut/FL_INSPIRED/v5_candidates/"
                "HOANG_FL_v5_SoftFilm_JPEG_33.cube")
CLEAR_XMP = ("HOANG_CREATIVE_LOOKS/Phase12_JPEG_First/"
             "02_RAW_Match_XMP/HOANG_CLEAR_v5_Commercial_RAWMatch.xmp")
CLEAR_TABLES = "frozen/bionz_x_a7c203_sim/CLEAR_v5_Commercial_tables.json"
FL_TABLES = "frozen/bionz_x_a7c203_sim/FL_v5_SoftFilm_a7c_203_tables.json"


def _cube_text(kind):
    lines = [f'TITLE "{LABEL} {kind}"', "LUT_3D_SIZE 33",
             "DOMAIN_MIN 0.0 0.0 0.0", "DOMAIN_MAX 1.0 1.0 1.0"]
    ax = [i / 32.0 for i in range(33)]
    for b in ax:          # .cube rows: R varies fastest
        for g in ax:
            for r in ax:
                if kind == "clear":
                    out = (min(1.0, 0.06 + 0.95 * r + 0.03 * g),
                           min(1.0, 0.04 + 0.95 * g + 0.01 * r),
                           min(1.0, 0.02 + 0.92 * b))
                elif kind == "rawmatch":
                    out = (min(1.0, 0.03 + 0.97 * r),
                           min(1.0, 0.03 + 0.96 * g),
                           min(1.0, 0.03 + 0.95 * b))
                else:  # fl
                    out = (min(1.0, 0.08 + 0.87 * r),
                           min(1.0, 0.09 + 0.86 * g + 0.03 * b),
                           min(1.0, 0.12 + 0.83 * b))
                lines.append(f"{out[0]:.6f} {out[1]:.6f} {out[2]:.6f}")
    return "\n".join(lines) + "\n"


def _sample_rgb(seed, w=1200, h=800):
    rng = np.random.default_rng(seed)
    xs = np.linspace(0, 255, w, dtype=np.float32)
    ys = np.linspace(0, 255, h, dtype=np.float32)
    arr = np.empty((h, w, 3), dtype=np.float32)
    arr[:, :, 0] = xs[None, :]
    arr[:, :, 1] = ys[:, None]
    arr[:, :, 2] = (xs[None, :] + ys[:, None]) / 2.0
    yy, xx = np.mgrid[0:h, 0:w]
    checker = ((xx // 75 + yy // 75) % 2).astype(bool)
    arr[checker] = 255.0 - arr[checker]
    arr += rng.integers(0, 9, size=(h, w, 1), dtype=np.uint8)
    out = np.clip(arr, 0, 255).astype(np.uint8)
    out[h // 4:h // 2, w // 4:w // 2] = (220, 60, 90)
    out[h // 2:3 * h // 4, w // 2:3 * w // 4] = (40, 180, 120)
    return out


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def build_overlay(repo_root, sample_dir, n_samples=8):
    """Write synthetic overlay into a sim-repo copy + sample dir.

    Returns dict with freeze entries, sample hashes, label.
    Guarded (Critic LOW): refuses the package baseline tree
    itself (any 'baselines' path component) and any repo that
    already carries a non-synthetic freeze manifest, so the
    overlay can only land on a temp copy.
    """
    repo = Path(repo_root)
    samples = Path(sample_dir)
    if "baselines" in repo.resolve().parts:
        raise ValueError(
            f"build_overlay refused on baseline tree: {repo} "
            f"(copy the sim repo to temp first)")
    freeze = repo / "frozen" / "FREEZE_SHA256SUMS.txt"
    if freeze.is_file() and "synthetic_fixture" not in \
            freeze.read_text(encoding="utf-8", errors="replace"):
        raise ValueError(
            f"build_overlay refused: {freeze} exists and is not "
            f"the synthetic fixture manifest")
    files = {}

    def put(rel, data):
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            p.write_text(data, encoding="utf-8")
        else:
            p.write_bytes(data)
        files[rel] = _sha(p)
        return p

    put(CLEAR_JPEG_CUBE, _cube_text("clear"))
    put(CLEAR_RAW_CUBE, _cube_text("rawmatch"))
    put(FL_JPEG_CUBE, _cube_text("fl"))
    put(CLEAR_XMP, f"<!-- {LABEL}: placeholder, not a frozen "
                   f"profile -->\n<x:xmpmeta/>\n")
    for rel, look in ((CLEAR_TABLES, "clear_v5"),
                      (FL_TABLES, "fl_v5")):
        put(rel, json.dumps({"label": LABEL, "look_id": look,
                             "synthetic": True}, indent=2) + "\n")
    for i in range(7):  # 6 registry files + 7 = 13 freeze entries
        put(f"frozen/synthetic_fixture_{i:02d}.json",
            json.dumps({"label": LABEL, "index": i,
                        "synthetic": True}, indent=2) + "\n")
    assert len(files) == 13, len(files)
    sums = repo / "frozen" / "FREEZE_SHA256SUMS.txt"
    sums.parent.mkdir(parents=True, exist_ok=True)
    sums.write_text("".join(f"{h}  {rel}\n"
                            for rel, h in sorted(files.items())),
                    encoding="utf-8")

    samples.mkdir(parents=True, exist_ok=True)
    icc = ImageCms.ImageCmsProfile(
        ImageCms.createProfile("sRGB")).tobytes()
    sample_hashes = {}
    for i in range(n_samples):
        ex = Image.Exif()
        ex[274] = 1
        ex[271] = "SONY"
        ex[272] = "ILCE-7C"
        ex[256] = 1200
        ex[257] = 800
        p = samples / f"SYNTH_{i + 1:04d}.jpg"
        Image.fromarray(_sample_rgb(100 + i)).save(
            p, "JPEG", quality=95, subsampling=0,
            exif=ex.tobytes(), icc_profile=icc)
        sample_hashes[p.name] = _sha(p)
    return {"label": LABEL, "freeze_entries": files,
            "freeze_count": len(files),
            "samples": sample_hashes,
            "sample_dir": str(samples)}


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 3:
        print("usage: make_fixture.py <sim_repo_copy> <sample_dir>")
        raise SystemExit(2)
    print(json.dumps(build_overlay(sys.argv[1], sys.argv[2]),
                     indent=2))
