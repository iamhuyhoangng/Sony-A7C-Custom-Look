"""Unified PC Dual Look Engine for HOANG Creative Look (Phase 16).

Strictly offline desktop engine using pure numpy + Pillow + Python stdlib (zero rawpy,
zero camera USB/MTP code, zero firmware writers, zero .mod payloads).

HARD INVARIANTS:
- REAL_CAMERA_DEPLOYMENT = "NO-GO"
- CAMERA_FIRMWARE_STATUS = "ILCE-7C FW 2.03 (PC Simulation Only — FW 2.00 payloads forbidden)"
- COLOR DESIGN FREEZE separation:
  * clear_v5 (HOANG CLEAR v5 Commercial): RAW Enhanced Profile XMP + RAW-Match & JPEG LUTs
  * fl_v5 (HOANG FL-inspired v5 Soft Film): STRICTLY JPEG-simulation ONLY (RAW XMP raises PolicyViolationError)
- Non-destructive I/O: never overwrites input or existing outputs by default, never writes/mutates
  RAW (.arw/.raw/.dng/.cr2/.cr3/.nef/.raf/.orf/.rw2/.sr2/.srf) or frozen/.
- Bit-depth & color-space safety: natively preserves 16-bit RGB PNG & uint16 in-memory arrays;
  explicitly rejects 16-bit lossy JPEG output, 16-bit TIFF, CMYK/RGBA/Grayscale, and non-sRGB ICC.
"""
from __future__ import annotations

import argparse
import errno
import hashlib
import io
import json
import os
import re
import struct
import sys
import tempfile
import threading
import uuid
import zlib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO, Callable, Sequence

import numpy as np
from PIL import Image, ImageCms, ImageDraw, ImageOps

REPO_ROOT = Path(__file__).resolve().parents[1]
WORK_ROOT = REPO_ROOT.parent.parent / "work"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

REAL_CAMERA_DEPLOYMENT = "NO-GO"
CAMERA_FIRMWARE_STATUS = "ILCE-7C FW 2.03 (PC Simulation Only — FW 2.00 payloads forbidden)"
EXPECTED_FREEZE_COUNT = 13
CLEAR_XMP_EXPECTED_SHA256 = "20e1be443e317543c7787a416e5de357f4cf8ec1b821292395fd0956fef20f15"
FORBIDDEN_RAW_EXTENSIONS = frozenset({
    ".arw", ".raw", ".dng", ".sr2", ".srf", ".cr2", ".cr3", ".nef", ".raf", ".orf", ".rw2",
})
SUPPORTED_IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp"})
SUPPORTED_BATCH_MODES = frozenset({"clear_v5", "fl_v5", "both", "triptych", "dual"})
SESSION_LOOK_CHOICES: tuple[str, ...] = ("stock", "clear_v5", "fl_v5")
SESSION_LOOK_LABELS: dict[str, str] = {
    "stock": "STOCK",
    "clear_v5": "HOANG CLEAR v5 Commercial",
    "fl_v5": "HOANG FL-inspired v5 Soft Film",
}

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_NON_SRGB_ICC_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"display\s*p3"),
    re.compile(r"dci[\s\-_]*p3"),
    re.compile(r"\bp3(?:[\s\-_]*d65)?\b"),
    re.compile(r"adobe\s*rgb"),
    re.compile(r"prophoto"),
    re.compile(r"\bromm\b"),
    re.compile(r"rec\.?\s*2020"),
    re.compile(r"bt\.?\s*2020"),
    re.compile(r"wide\s*gamut"),
    re.compile(r"\baces\b"),
    re.compile(r"apple\s*rgb"),
    re.compile(r"colormatch"),
    re.compile(r"\bcmyk\b"),
    re.compile(r"cielab"),
    re.compile(r"\bsgray\b"),
    re.compile(r"\bgray(?:scale)?\b"),
)
_SRGB_ICC_TOKENS: tuple[str, ...] = (
    "srgb",
    "iec61966-2.1",
    "iec 61966-2.1",
    "iec61966 2.1",
    "srgb2014",
)


class FreezeIntegrityError(RuntimeError):
    """Raised when one or more frozen assets fail SHA-256 or policy verification."""


class PolicyViolationError(PermissionError):
    """Raised when an action violates COLOR DESIGN FREEZE or RAW/camera safety policies."""


class UnsupportedBitDepthError(PolicyViolationError):
    """Raised when an image or array bit depth cannot be preserved safely without silent truncation."""


class UnsupportedColorSpaceError(PolicyViolationError):
    """Raised when an image color mode or ICC profile is outside verified sRGB/untagged RGB."""


class NonDestructiveViolationError(ValueError):
    """Raised when an output path would overwrite an input image, existing output, or frozen artifact."""


class RenderCancelledError(RuntimeError):
    """Raised when a synchronous render is superseded or cancelled by a concurrent state update."""


@dataclass(frozen=True)
class LookSpec:
    look_id: str
    display_name: str
    short_label: str
    raw_policy: str
    supports_raw_xmp: bool
    raw_xmp_rel: str | None
    raw_lut_rel: str | None
    jpeg_lut_rel: str
    isp_tables_rel: str
    bzlook_work_rel: str


LOOK_REGISTRY: dict[str, LookSpec] = {
    "clear_v5": LookSpec(
        look_id="clear_v5",
        display_name="HOANG CLEAR v5 Commercial",
        short_label="HOANG CLEAR v5",
        raw_policy="JPEG + non-destructive external RAW-Match XMP (Lightroom Classic / ACR)",
        supports_raw_xmp=True,
        raw_xmp_rel="HOANG_CREATIVE_LOOKS/Phase12_JPEG_First/02_RAW_Match_XMP/HOANG_CLEAR_v5_Commercial_RAWMatch.xmp",
        raw_lut_rel="lut/CLEAR/jpeg_first_05/HOANG_CLEAR_v5_Commercial_RAWMatch_33.cube",
        jpeg_lut_rel="lut/CLEAR/jpeg_first_05/HOANG_CLEAR_v5_Commercial_JPEG_33.cube",
        isp_tables_rel="frozen/bionz_x_a7c203_sim/CLEAR_v5_Commercial_tables.json",
        bzlook_work_rel="phase15-bzlook-trial/presets/hoang_clear_v5_commercial.bzlook",
    ),
    "fl_v5": LookSpec(
        look_id="fl_v5",
        display_name="HOANG FL-inspired v5 Soft Film",
        short_label="HOANG FL-inspired v5",
        raw_policy="STRICT JPEG-ONLY (independent FL-inspired look; RAW XMP strictly forbidden)",
        supports_raw_xmp=False,
        raw_xmp_rel=None,
        raw_lut_rel=None,
        jpeg_lut_rel="lut/FL_INSPIRED/v5_candidates/HOANG_FL_v5_SoftFilm_JPEG_33.cube",
        isp_tables_rel="frozen/bionz_x_a7c203_sim/FL_v5_SoftFilm_a7c_203_tables.json",
        bzlook_work_rel="phase15-bzlook-trial/presets/hoang_fl_v5_softfilm.bzlook",
    ),
}


def sha256_file(path: Path | str) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_freeze_integrity(
    repo_root: Path | str = REPO_ROOT,
    *,
    strict: bool = False,
) -> dict[str, Any]:
    """Verify all 13/13 SHA-256 entries in frozen/FREEZE_SHA256SUMS.txt and zero .mod files."""
    root = Path(repo_root)
    frozen_dir = root / "frozen"
    sums_path = frozen_dir / "FREEZE_SHA256SUMS.txt"

    if not sums_path.is_file():
        result = {
            "ok": False,
            "verified_count": 0,
            "expected_count": EXPECTED_FREEZE_COUNT,
            "total_entries": 0,
            "sums_path": str(sums_path),
            "missing": [str(sums_path)],
            "mismatches": [],
            "duplicates": [],
            "mod_files_in_frozen": [],
            "entries": {},
        }
        if strict:
            raise FreezeIntegrityError(f"Missing freeze manifest: {sums_path}")
        return result

    mod_files = sorted(p.relative_to(root).as_posix() for p in frozen_dir.rglob("*.mod"))
    entries: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    mismatches: list[dict[str, str]] = []
    duplicates: list[str] = []
    verified_count = 0

    for line in sums_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        parts = stripped.split("  ", 1)
        if len(parts) != 2:
            mismatches.append({"path": stripped, "expected": "SHA256  relpath", "actual": "MALFORMED"})
            continue
        expected_hash, rel_path = parts[0].strip().lower(), parts[1].strip()
        if rel_path in entries:
            duplicates.append(rel_path)
            continue
        target = root / rel_path
        if not target.is_file():
            missing.append(rel_path)
            entries[rel_path] = {"ok": False, "exists": False, "expected": expected_hash, "actual": None}
            continue
        actual_hash = sha256_file(target)
        ok = actual_hash == expected_hash
        if ok:
            verified_count += 1
        else:
            mismatches.append({"path": rel_path, "expected": expected_hash, "actual": actual_hash})
        entries[rel_path] = {"ok": ok, "exists": True, "expected": expected_hash, "actual": actual_hash}

    total_entries = len(entries)
    all_ok = (
        total_entries == EXPECTED_FREEZE_COUNT
        and verified_count == EXPECTED_FREEZE_COUNT
        and not missing
        and not mismatches
        and not duplicates
        and not mod_files
    )

    result = {
        "ok": all_ok,
        "verified_count": verified_count,
        "expected_count": EXPECTED_FREEZE_COUNT,
        "total_entries": total_entries,
        "sums_path": str(sums_path),
        "missing": missing,
        "mismatches": mismatches,
        "duplicates": duplicates,
        "mod_files_in_frozen": mod_files,
        "entries": entries,
    }
    if strict and not all_ok:
        raise FreezeIntegrityError(
            f"Freeze integrity FAILED: verified={verified_count}/{EXPECTED_FREEZE_COUNT}, "
            f"missing={missing}, mismatches={mismatches}, duplicates={duplicates}, mod_files={mod_files}"
        )
    return result


def parse_cube_file(cube_path: Path | str) -> tuple[int, tuple[float, float, float], tuple[float, float, float], np.ndarray]:
    """Parse an ASCII 3D .cube LUT into (size, domain_min, domain_max, grid_bgr_float32).

    Grid axis order is (B, G, R, 3), matching Adobe .cube serialization where R varies fastest.
    """
    text = Path(cube_path).read_text(encoding="ascii")
    size: int | None = None
    domain_min = (0.0, 0.0, 0.0)
    domain_max = (1.0, 1.0, 1.0)
    rows: list[list[float]] = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        upper = line.upper()
        if upper.startswith("TITLE"):
            continue
        if upper.startswith("LUT_3D_SIZE"):
            size = int(line.split()[1])
            continue
        if upper.startswith("DOMAIN_MIN"):
            vals = [float(x) for x in line.split()[1:4]]
            domain_min = (vals[0], vals[1], vals[2])
            continue
        if upper.startswith("DOMAIN_MAX"):
            vals = [float(x) for x in line.split()[1:4]]
            domain_max = (vals[0], vals[1], vals[2])
            continue
        parts = line.split()
        if len(parts) == 3:
            rows.append([float(parts[0]), float(parts[1]), float(parts[2])])
        else:
            raise ValueError(f"Unexpected .cube line in {cube_path}: {line!r}")

    if size is None or size < 2:
        raise ValueError(f"Invalid or missing LUT_3D_SIZE in {cube_path}: {size!r}")
    if domain_min != (0.0, 0.0, 0.0) or domain_max != (1.0, 1.0, 1.0):
        raise ValueError(f"Expected unit domain [0,1] in {cube_path}, got {domain_min}..{domain_max}")
    expected = size ** 3
    if len(rows) != expected:
        raise ValueError(f"Expected {expected} LUT rows for size {size} in {cube_path}, got {len(rows)}")

    arr = np.asarray(rows, dtype=np.float32)
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"Non-finite values found in {cube_path}")
    return size, domain_min, domain_max, arr.reshape((size, size, size, 3))


def _normalize_lut_bgr(lut_33: np.ndarray) -> tuple[int, np.ndarray]:
    arr = np.asarray(lut_33, dtype=np.float32)
    if arr.ndim == 4:
        if arr.shape[3] != 3 or arr.shape[0] != arr.shape[1] or arr.shape[1] != arr.shape[2]:
            raise ValueError(f"Expected cubic 4D LUT shape (S, S, S, 3), got {arr.shape}")
        size = int(arr.shape[0])
        grid = arr
    elif arr.ndim == 2 and arr.shape[1] == 3:
        n = int(arr.shape[0])
        size = round(n ** (1.0 / 3.0))
        if size < 2 or size ** 3 != n:
            raise ValueError(f"Flat LUT length {n} is not a cubic S^3 table (S >= 2)")
        grid = arr.reshape((size, size, size, 3))
    else:
        raise ValueError(f"Unsupported LUT shape {arr.shape}; expected (S,S,S,3) or (S^3,3)")
    if size < 2:
        raise ValueError(f"LUT size must be >= 2, got {size}")
    if not np.all(np.isfinite(grid)):
        raise ValueError("LUT contains non-finite values")
    return size, grid


def apply_cube_tetrahedral(
    rgb_float: np.ndarray,
    lut_33: np.ndarray,
    strength: float = 1.0,
) -> np.ndarray:
    """Exact vectorized 6-simplex tetrahedral 3D LUT interpolation on [0..1] float RGB arrays.

    Grid order is standard Adobe .cube (B, G, R, 3). Returns float32 array bounded in [0, 1].
    """
    if isinstance(strength, bool) or not np.isfinite(strength):
        raise ValueError(f"strength must be finite in [0.0, 1.0], got {strength!r}")
    strength_f = float(strength)
    if not (0.0 <= strength_f <= 1.0):
        raise ValueError(f"strength must be within [0.0, 1.0], got {strength_f!r}")

    size, grid = _normalize_lut_bgr(lut_33)
    pts = np.asarray(rgb_float, dtype=np.float32)
    if pts.ndim < 1 or pts.shape[-1] != 3:
        raise ValueError(f"rgb_float must have last dimension 3, got shape {pts.shape}")
    if not np.all(np.isfinite(pts)):
        raise ValueError("rgb_float contains non-finite values")

    orig_shape = pts.shape
    flat = np.clip(pts.reshape(-1, 3), 0.0, 1.0)
    if strength_f == 0.0:
        return flat.reshape(orig_shape).astype(np.float32, copy=True)

    scale = np.float32(size - 1)
    max_idx = size - 2
    rs = flat[:, 0] * scale
    gs = flat[:, 1] * scale
    bs = flat[:, 2] * scale

    r0 = np.minimum(np.floor(rs).astype(np.intp), max_idx)
    g0 = np.minimum(np.floor(gs).astype(np.intp), max_idx)
    b0 = np.minimum(np.floor(bs).astype(np.intp), max_idx)
    r1 = r0 + 1
    g1 = g0 + 1
    b1 = b0 + 1

    dr = rs - r0
    dg = gs - g0
    db = bs - b0

    c000 = grid[b0, g0, r0]
    c111 = grid[b1, g1, r1]

    out = np.empty_like(flat, dtype=np.float32)

    # Six mutually exclusive, exhaustive tetrahedra along neutral diagonal (0,0,0) -> (1,1,1):
    m1 = (dr >= dg) & (dg >= db)
    if np.any(m1):
        c100 = grid[b0[m1], g0[m1], r1[m1]]
        c110 = grid[b0[m1], g1[m1], r1[m1]]
        c0 = c000[m1]
        out[m1] = (
            c0
            + dr[m1, None] * (c100 - c0)
            + dg[m1, None] * (c110 - c100)
            + db[m1, None] * (c111[m1] - c110)
        )

    m2 = (dr >= db) & (db > dg)
    if np.any(m2):
        c100 = grid[b0[m2], g0[m2], r1[m2]]
        c101 = grid[b1[m2], g0[m2], r1[m2]]
        c0 = c000[m2]
        out[m2] = (
            c0
            + dr[m2, None] * (c100 - c0)
            + db[m2, None] * (c101 - c100)
            + dg[m2, None] * (c111[m2] - c101)
        )

    m3 = (db > dr) & (dr >= dg)
    if np.any(m3):
        c001 = grid[b1[m3], g0[m3], r0[m3]]
        c101 = grid[b1[m3], g0[m3], r1[m3]]
        c0 = c000[m3]
        out[m3] = (
            c0
            + db[m3, None] * (c001 - c0)
            + dr[m3, None] * (c101 - c001)
            + dg[m3, None] * (c111[m3] - c101)
        )

    m4 = (dg > dr) & (dr >= db)
    if np.any(m4):
        c010 = grid[b0[m4], g1[m4], r0[m4]]
        c110 = grid[b0[m4], g1[m4], r1[m4]]
        c0 = c000[m4]
        out[m4] = (
            c0
            + dg[m4, None] * (c010 - c0)
            + dr[m4, None] * (c110 - c010)
            + db[m4, None] * (c111[m4] - c110)
        )

    m5 = (dg >= db) & (db > dr)
    if np.any(m5):
        c010 = grid[b0[m5], g1[m5], r0[m5]]
        c011 = grid[b1[m5], g1[m5], r0[m5]]
        c0 = c000[m5]
        out[m5] = (
            c0
            + dg[m5, None] * (c010 - c0)
            + db[m5, None] * (c011 - c010)
            + dr[m5, None] * (c111[m5] - c011)
        )

    m6 = (db > dg) & (dg > dr)
    if np.any(m6):
        c001 = grid[b1[m6], g0[m6], r0[m6]]
        c011 = grid[b1[m6], g1[m6], r0[m6]]
        c0 = c000[m6]
        out[m6] = (
            c0
            + db[m6, None] * (c001 - c0)
            + dg[m6, None] * (c011 - c001)
            + dr[m6, None] * (c111[m6] - c011)
        )

    if strength_f < 1.0:
        out = flat + np.float32(strength_f) * (out - flat)
    np.clip(out, 0.0, 1.0, out=out)
    return out.reshape(orig_shape)


def verify_clear_v5_xmp(
    repo_root: Path | str = REPO_ROOT,
    xmp_path: Path | str | None = None,
) -> dict[str, Any]:
    """Verify HOANG_CLEAR_v5_Commercial_RAWMatch.xmp against its frozen 33^3 RAWMatch .cube."""
    from tools.cube_to_xmp import parse_xmp_profile, verify_xmp_against_cube

    root = Path(repo_root)
    spec = LOOK_REGISTRY["clear_v5"]
    assert spec.raw_xmp_rel is not None and spec.raw_lut_rel is not None
    xmp_p = Path(xmp_path) if xmp_path is not None else (root / spec.raw_xmp_rel)
    cube_p = root / spec.raw_lut_rel

    v = verify_xmp_against_cube(xmp_p, cube_p)
    meta = parse_xmp_profile(xmp_p)
    xmp_sha = sha256_file(xmp_p)

    checks = {
        "encoded_size_32": v["encoded_size"] == 32,
        "camera_model_ilce_7c": meta["camera_model_restriction"] == "Sony ILCE-7C",
        "camera_profile_portrait": meta["camera_profile"] == "Camera Portrait",
        "supports_amount_true": meta["supports_amount"] == "True",
        "supports_scene_referred_true": meta["supports_scene_referred"] == "True",
        "supports_output_referred_false": meta["supports_output_referred"] == "False",
        "max_abs_err_le_1e5": float(v["max_abs_err"]) <= 1e-5,
        "sha256_matches_frozen": xmp_sha == CLEAR_XMP_EXPECTED_SHA256,
    }
    if not all(checks.values()):
        failed = [k for k, ok in checks.items() if not ok]
        raise FreezeIntegrityError(f"CLEAR v5 XMP verification failed checks: {failed}")

    return {
        "ok": True,
        "xmp_path": str(xmp_p),
        "cube_path": str(cube_p),
        "xmp_sha256": xmp_sha,
        "name": v["name"],
        "group": v["group"],
        "uuid": v["uuid"],
        "md5": v["md5"],
        "source_size": v["source_size"],
        "encoded_size": v["encoded_size"],
        "resampled": v["resampled"],
        "primaries": v["primaries"],
        "gamma": v["gamma"],
        "gamut": v["gamut"],
        "min_amount": v["min_amount"],
        "max_amount": v["max_amount"],
        "camera_profile": meta["camera_profile"],
        "camera_model_restriction": meta["camera_model_restriction"],
        "supports_amount": meta["supports_amount"] == "True",
        "supports_scene_referred": meta["supports_scene_referred"] == "True",
        "supports_output_referred": meta["supports_output_referred"] == "True",
        "max_abs_err": float(v["max_abs_err"]),
        "checks": checks,
    }


def _resolve_path_key(path: Path) -> str:
    return os.path.normcase(str(path.resolve(strict=False)))


def _norm_path_key(path: Path) -> str:
    return _resolve_path_key(path)


def _is_inside_dir(target: Path, parent: Path) -> bool:
    t = Path(os.path.normcase(str(target.resolve(strict=False))))
    p = Path(os.path.normcase(str(parent.resolve(strict=False))))
    try:
        t.relative_to(p)
        return True
    except ValueError:
        return False


def _paths_refer_to_same_file(a: Path, b: Path) -> bool:
    if _resolve_path_key(a) == _resolve_path_key(b):
        return True
    try:
        if a.exists() and b.exists() and os.path.samefile(a, b):
            return True
    except OSError:
        return False
    return False


def _atomic_write_file(
    output_path: Path,
    write_fn: Callable[[BinaryIO], None],
    *,
    allow_overwrite: bool = False,
) -> None:
    """Atomically write bytes via temp file in destination directory.

    When allow_overwrite is False, uses os.link (or O_EXCL fallback) so concurrent
    writers cannot silently overwrite an existing file or symlink.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not allow_overwrite and (output_path.exists() or output_path.is_symlink()):
        raise NonDestructiveViolationError(f"Refusing to overwrite existing file: {output_path}")

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=output_path.parent,
            prefix=".hoang_tmp_",
            suffix=output_path.suffix,
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            write_fn(fh)
            fh.flush()
            os.fsync(fh.fileno())

        if allow_overwrite:
            os.replace(tmp_path, output_path)
            tmp_path = None
            return

        try:
            os.link(tmp_path, output_path)
        except FileExistsError as exc:
            raise NonDestructiveViolationError(
                f"Refusing to overwrite existing file: {output_path}"
            ) from exc
        except OSError as exc:
            if exc.errno not in (errno.EXDEV, errno.EPERM, errno.ENOTSUP, getattr(errno, "EOPNOTSUPP", -1)):
                raise
            if output_path.exists() or output_path.is_symlink():
                raise NonDestructiveViolationError(
                    f"Refusing to overwrite existing file: {output_path}"
                ) from exc
            created_dst = False
            committed_dst = False
            try:
                with output_path.open("xb") as dst_fh:
                    created_dst = True
                    with tmp_path.open("rb") as src_fh:
                        for chunk in iter(lambda: src_fh.read(65536), b""):
                            dst_fh.write(chunk)
                    dst_fh.flush()
                    os.fsync(dst_fh.fileno())
                committed_dst = True
            except FileExistsError as fexc:
                raise NonDestructiveViolationError(
                    f"Refusing to overwrite existing file: {output_path}"
                ) from fexc
            except BaseException:
                if created_dst and not committed_dst:
                    try:
                        output_path.unlink()
                    except FileNotFoundError:
                        pass
                raise
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink()
            except FileNotFoundError:
                pass


def _validate_icc_profile(icc_profile: bytes | None) -> str:
    """Allow only verified sRGB ICC profiles or untagged RGB; reject all other spaces."""
    if not icc_profile:
        return "sRGB (untagged)"

    def _has_reject_token(text: str) -> bool:
        return any(pat.search(text) is not None for pat in _NON_SRGB_ICC_PATTERNS)

    def _has_srgb_token(text: str) -> bool:
        return any(tok in text for tok in _SRGB_ICC_TOKENS)

    if len(icc_profile) < 128:
        raise UnsupportedColorSpaceError(
            f"Malformed ICC profile (length {len(icc_profile)} < 128 bytes); only verified sRGB or untagged RGB is supported."
        )
    declared_size = struct.unpack(">I", icc_profile[:4])[0]
    if declared_size != len(icc_profile):
        raise UnsupportedColorSpaceError(
            f"Malformed ICC profile (declared size {declared_size} != actual length {len(icc_profile)})."
        )
    if icc_profile[36:40] != b"acsp":
        raise UnsupportedColorSpaceError(
            f"Malformed ICC profile signature {icc_profile[36:40]!r}; expected b'acsp'."
        )
    if icc_profile[16:20] != b"RGB ":
        raise UnsupportedColorSpaceError(
            f"Unsupported ICC header color space {icc_profile[16:20]!r}; only sRGB/untagged RGB is supported."
        )

    try:
        prof = ImageCms.ImageCmsProfile(io.BytesIO(icc_profile))
        ImageCms.buildTransformFromOpenProfiles(
            prof, ImageCms.createProfile("sRGB"), "RGB", "RGB"
        )
        inner_prof = getattr(prof, "profile", None)
        xcs = (
            getattr(prof, "xcolor_space", None)
            or getattr(inner_prof, "xcolor_space", None)
            or ""
        ).strip().upper()
        desc = (ImageCms.getProfileDescription(prof) or "").strip()
        name = (ImageCms.getProfileName(prof) or "").strip()
        combined = f"{desc} {name}".lower()
        if xcs != "RGB":
            raise UnsupportedColorSpaceError(
                f"Unsupported ICC color space {xcs!r} ({desc or name!r}); only sRGB/untagged RGB is supported."
            )
        if _has_reject_token(combined):
            raise UnsupportedColorSpaceError(
                f"Unsupported non-sRGB ICC profile: {desc or name!r}."
            )
        if not _has_srgb_token(combined):
            raise UnsupportedColorSpaceError(
                f"Unrecognized non-sRGB ICC profile: {desc or name!r}."
            )
        return desc or name or "sRGB"
    except UnsupportedColorSpaceError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedColorSpaceError(
            "Unrecognized or malformed ICC profile; only verified sRGB or untagged RGB is supported."
        ) from exc


def _parse_png_chunks(data: bytes) -> list[tuple[bytes, bytes]]:
    if not data.startswith(_PNG_SIGNATURE):
        raise ValueError("Invalid PNG signature")
    chunks: list[tuple[bytes, bytes]] = []
    pos = 8
    total = len(data)
    saw_iend = False
    while pos < total:
        if pos + 12 > total:
            raise ValueError("Truncated PNG chunk header")
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        ctype = data[pos + 4 : pos + 8]
        end = pos + 8 + length
        if end + 4 > total:
            raise ValueError(f"Truncated PNG chunk {ctype!r}")
        cdata = data[pos + 8 : end]
        stored_crc = struct.unpack(">I", data[end : end + 4])[0]
        calc_crc = zlib.crc32(ctype + cdata) & 0xFFFFFFFF
        if calc_crc != stored_crc:
            raise ValueError(
                f"PNG chunk CRC mismatch in {ctype!r}: stored=0x{stored_crc:08x}, computed=0x{calc_crc:08x}"
            )
        chunks.append((ctype, cdata))
        pos = end + 4
        if ctype == b"IEND":
            if length != 0:
                raise ValueError(f"Non-empty PNG IEND chunk (length={length})")
            saw_iend = True
            if pos != total:
                raise ValueError(f"Trailing bytes after PNG IEND ({total - pos} bytes)")
            break
    if not saw_iend:
        raise ValueError("Missing PNG IEND chunk")
    return chunks


def _read_png_ihdr(path: Path) -> tuple[int, int, int, int, int, int, int] | None:
    try:
        with path.open("rb") as fh:
            head = fh.read(33)
    except OSError:
        return None
    if len(head) < 33 or head[:8] != _PNG_SIGNATURE:
        return None
    length = struct.unpack(">I", head[8:12])[0]
    ctype = head[12:16]
    if ctype != b"IHDR" or length != 13:
        return None
    stored_crc = struct.unpack(">I", head[29:33])[0]
    calc_crc = zlib.crc32(head[12:29]) & 0xFFFFFFFF
    if calc_crc != stored_crc:
        raise ValueError(
            f"PNG IHDR CRC mismatch in {path}: stored=0x{stored_crc:08x}, computed=0x{calc_crc:08x}"
        )
    return struct.unpack(">IIBBBBB", head[16:29])


def _is_png_16bit_rgb(path: Path) -> bool:
    ihdr = _read_png_ihdr(path)
    return ihdr is not None and ihdr[2] == 16 and ihdr[3] == 2


def _paeth_predictor(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _unfilter_png_scanlines(raw_filtered: bytes, width: int, height: int, bpp: int) -> bytes:
    stride = width * bpp
    expected = height * (1 + stride)
    if len(raw_filtered) != expected:
        raise ValueError(f"Unexpected PNG IDAT byte length: got {len(raw_filtered)}, expected {expected}")

    out = bytearray(height * stride)
    prev = np.zeros(stride, dtype=np.uint8)
    for y in range(height):
        src_off = y * (1 + stride)
        ftype = raw_filtered[src_off]
        row_bytes = raw_filtered[src_off + 1 : src_off + 1 + stride]
        dst_off = y * stride

        if ftype == 0:
            cur = np.frombuffer(row_bytes, dtype=np.uint8).copy()
        elif ftype == 1:
            mat = np.frombuffer(row_bytes, dtype=np.uint8).reshape(width, bpp).astype(np.uint16)
            cur = (np.cumsum(mat, axis=0) & 0xFF).astype(np.uint8).reshape(stride)
        elif ftype == 2:
            cur = ((np.frombuffer(row_bytes, dtype=np.uint8).astype(np.uint16) + prev.astype(np.uint16)) & 0xFF).astype(np.uint8)
        elif ftype == 3:
            buf = bytearray(row_bytes)
            prev_b = prev.tobytes()
            for x in range(stride):
                left = buf[x - bpp] if x >= bpp else 0
                up = prev_b[x]
                buf[x] = (buf[x] + ((left + up) >> 1)) & 0xFF
            cur = np.frombuffer(buf, dtype=np.uint8).copy()
        elif ftype == 4:
            buf = bytearray(row_bytes)
            prev_b = prev.tobytes()
            for x in range(stride):
                left = buf[x - bpp] if x >= bpp else 0
                up = prev_b[x]
                up_left = prev_b[x - bpp] if x >= bpp else 0
                buf[x] = (buf[x] + _paeth_predictor(left, up, up_left)) & 0xFF
            cur = np.frombuffer(buf, dtype=np.uint8).copy()
        else:
            raise ValueError(f"Unsupported PNG filter type: {ftype}")

        out[dst_off : dst_off + stride] = cur.tobytes()
        prev = cur
    return bytes(out)


def _apply_exif_orientation_np(arr: np.ndarray, orientation: int) -> np.ndarray:
    if orientation == 2:
        return np.fliplr(arr).copy()
    if orientation == 3:
        return np.rot90(arr, 2).copy()
    if orientation == 4:
        return np.flipud(arr).copy()
    if orientation == 5:
        return np.transpose(arr, (1, 0, 2)).copy()
    if orientation == 6:
        return np.rot90(arr, -1).copy()
    if orientation == 7:
        return np.rot90(np.fliplr(arr), -1).copy()
    if orientation == 8:
        return np.rot90(arr, 1).copy()
    return arr


def _decode_png_rgb16(path: Path) -> tuple[np.ndarray, bytes | None, str]:
    data = path.read_bytes()
    chunks = _parse_png_chunks(data)
    if not chunks or chunks[0][0] != b"IHDR" or len(chunks[0][1]) != 13:
        raise ValueError(f"Malformed PNG (missing or invalid IHDR): {path}")
    w, h, bit_depth, color_type, compression, filter_method, interlace = struct.unpack(">IIBBBBB", chunks[0][1])
    if w == 0 or h == 0:
        raise ValueError(f"Invalid PNG dimensions {w}x{h} in {path}")
    if bit_depth != 16 or color_type != 2:
        raise UnsupportedBitDepthError(f"Expected 16-bit RGB PNG, got bit_depth={bit_depth}, color_type={color_type}")
    if compression != 0 or filter_method != 0:
        raise UnsupportedBitDepthError(f"Unsupported PNG compression/filter header in {path}")
    if interlace != 0:
        raise UnsupportedBitDepthError(f"Interlaced 16-bit PNG is not supported: {path}")

    idat = bytearray()
    seen_idat = False
    idat_ended = False
    icc_profile: bytes | None = None
    exif_bytes: bytes | None = None
    for ctype, cdata in chunks[1:]:
        if ctype == b"IDAT":
            if idat_ended:
                raise ValueError(f"Non-contiguous PNG IDAT chunks in {path}")
            seen_idat = True
            idat.extend(cdata)
            continue
        if seen_idat:
            idat_ended = True
        if ctype == b"IHDR":
            raise ValueError(f"Duplicate PNG IHDR chunk in {path}")
        if (ctype[0] & 0x20) == 0 and ctype != b"IEND":
            raise ValueError(f"Unsupported critical PNG chunk {ctype!r} in {path}")
        if ctype == b"tRNS":
            raise UnsupportedColorSpaceError(f"16-bit PNG with tRNS transparency is not supported: {path}")
        elif ctype == b"iCCP":
            nul = cdata.find(b"\x00")
            if nul < 0 or nul + 2 > len(cdata) or cdata[nul + 1] != 0:
                raise UnsupportedColorSpaceError(f"Malformed iCCP chunk in {path}")
            dec_icc = zlib.decompressobj()
            try:
                icc_profile = dec_icc.decompress(cdata[nul + 2 :]) + dec_icc.flush()
            except zlib.error as exc:
                raise UnsupportedColorSpaceError(f"Corrupt iCCP zlib stream in {path}") from exc
            if not dec_icc.eof or dec_icc.unused_data:
                raise UnsupportedColorSpaceError(f"Truncated or trailing data in iCCP zlib stream in {path}")
        elif ctype == b"eXIf":
            exif_bytes = cdata

    if not seen_idat or not idat:
        raise ValueError(f"Missing or empty PNG IDAT chunk in {path}")

    cs_label = _validate_icc_profile(icc_profile)
    dec_idat = zlib.decompressobj()
    try:
        raw_filtered = dec_idat.decompress(bytes(idat)) + dec_idat.flush()
    except zlib.error as exc:
        raise ValueError(f"Corrupt PNG IDAT zlib stream in {path}") from exc
    if not dec_idat.eof:
        raise ValueError(f"Truncated PNG IDAT zlib stream in {path}")
    if dec_idat.unused_data:
        raise ValueError(f"Trailing data in PNG IDAT zlib stream in {path} ({len(dec_idat.unused_data)} bytes)")
    raw_pixels = _unfilter_png_scanlines(raw_filtered, w, h, 6)
    arr_u16 = np.frombuffer(raw_pixels, dtype=">u2").reshape(h, w, 3).astype(np.uint16, copy=True)

    if exif_bytes is not None:
        if len(exif_bytes) < 8 or exif_bytes[:4] not in (b"II*\x00", b"MM\x00*"):
            raise ValueError(f"Malformed eXIf chunk in {path}")
        endian = "<" if exif_bytes[:2] == b"II" else ">"
        ifd_off = struct.unpack(f"{endian}I", exif_bytes[4:8])[0]
        if ifd_off < 8 or ifd_off >= len(exif_bytes):
            raise ValueError(f"Malformed eXIf IFD offset in {path}")
        try:
            exif_obj = Image.Exif()
            exif_obj.load(exif_bytes)
            orient = int(exif_obj.get(274, 1))
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"Malformed eXIf chunk in {path}") from exc
        if orient in (2, 3, 4, 5, 6, 7, 8):
            arr_u16 = _apply_exif_orientation_np(arr_u16, orient)

    return arr_u16, icc_profile, cs_label


def _encode_png_rgb16_bytes(arr_u16: np.ndarray, icc_profile: bytes | None = None) -> bytes:
    if arr_u16.dtype != np.uint16 or arr_u16.ndim != 3 or arr_u16.shape[2] != 3:
        raise UnsupportedBitDepthError(
            f"16-bit PNG writer requires (H, W, 3) uint16 array, got {arr_u16.shape} {arr_u16.dtype}"
        )
    h, w, _ = arr_u16.shape
    raw = np.zeros((h, 1 + w * 6), dtype=np.uint8)
    raw[:, 1:] = arr_u16.astype(">u2", copy=False).view(np.uint8).reshape(h, w * 6)

    def _chunk(ctype: bytes, cdata: bytes) -> bytes:
        crc = zlib.crc32(ctype + cdata) & 0xFFFFFFFF
        return struct.pack(">I", len(cdata)) + ctype + cdata + struct.pack(">I", crc)

    parts = [
        _PNG_SIGNATURE,
        _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 16, 2, 0, 0, 0)),
    ]
    if icc_profile:
        parts.append(_chunk(b"iCCP", b"sRGB\x00\x00" + zlib.compress(icc_profile, level=6)))
    parts.append(_chunk(b"IDAT", zlib.compress(raw.tobytes(), level=6)))
    parts.append(_chunk(b"IEND", b""))
    return b"".join(parts)


def _resize_rgb16_panel(arr_u16: np.ndarray, max_edge: int) -> np.ndarray:
    h, w, _ = arr_u16.shape
    if max(h, w) <= max_edge:
        return arr_u16
    scale = max_edge / float(max(h, w))
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    channels = []
    for c in range(3):
        ch_im = Image.fromarray(arr_u16[..., c].astype(np.float32), mode="F")
        resized = ch_im.resize((nw, nh), Image.Resampling.LANCZOS)
        channels.append(np.clip(np.rint(np.asarray(resized, dtype=np.float64)), 0.0, 65535.0).astype(np.uint16))
    return np.stack(channels, axis=-1)


class HOANGDualLookEngine:
    """Unified PC-only Dual Look processor enforcing strict freeze & separation policies."""

    REAL_CAMERA_DEPLOYMENT: str = REAL_CAMERA_DEPLOYMENT
    CAMERA_FIRMWARE_STATUS: str = CAMERA_FIRMWARE_STATUS

    def __init__(
        self,
        repo_root: Path | str = REPO_ROOT,
        work_root: Path | str = WORK_ROOT,
        *,
        verify_on_init: bool = True,
    ) -> None:
        self.repo_root = Path(repo_root)
        self.work_root = Path(work_root)
        self.registry: dict[str, LookSpec] = dict(LOOK_REGISTRY)
        self._lut_cache: dict[tuple[str, str], np.ndarray] = {}
        self.freeze_status: dict[str, Any] | None = None
        if verify_on_init:
            self.freeze_status = verify_freeze_integrity(self.repo_root, strict=True)

    def _require_look(self, look_id: str) -> LookSpec:
        if look_id not in self.registry:
            raise KeyError(
                f"Unknown look_id {look_id!r}. Allowed frozen looks: {sorted(self.registry)}"
            )
        return self.registry[look_id]

    def get_look_paths(self, look_id: str) -> dict[str, Path | None]:
        spec = self._require_look(look_id)
        return {
            "raw_xmp": (self.repo_root / spec.raw_xmp_rel) if spec.raw_xmp_rel else None,
            "raw_lut": (self.repo_root / spec.raw_lut_rel) if spec.raw_lut_rel else None,
            "jpeg_lut": self.repo_root / spec.jpeg_lut_rel,
            "isp_tables": self.repo_root / spec.isp_tables_rel,
            "bzlook": self.work_root / spec.bzlook_work_rel,
        }

    def get_raw_xmp_path(self, look_id: str) -> Path:
        """Return RAW Enhanced Profile XMP path ONLY for clear_v5; fail-closed otherwise."""
        if look_id != "clear_v5":
            raise PolicyViolationError(
                f"COLOR DESIGN FREEZE violation: RAW Enhanced Profile XMP requested for {look_id!r}. "
                "ONLY 'clear_v5' (HOANG CLEAR v5 Commercial) supports RAW XMP. "
                "'fl_v5' (HOANG FL-inspired v5 Soft Film) is STRICTLY JPEG-simulation ONLY."
            )
        spec = self.registry["clear_v5"]
        assert spec.raw_xmp_rel is not None
        xmp_path = self.repo_root / spec.raw_xmp_rel
        if not xmp_path.is_file():
            raise FileNotFoundError(f"Frozen CLEAR v5 XMP missing: {xmp_path}")
        return xmp_path

    def load_lut(self, look_id: str, *, domain: str = "jpeg") -> np.ndarray:
        """Load and cache a frozen 33^3 LUT array in (B, G, R, 3) float32 format."""
        spec = self._require_look(look_id)
        if domain == "raw":
            if look_id != "clear_v5" or spec.raw_lut_rel is None:
                raise PolicyViolationError(
                    f"COLOR DESIGN FREEZE violation: RAW-Match LUT requested for {look_id!r}. "
                    "'fl_v5' (HOANG FL-inspired v5 Soft Film) is STRICTLY JPEG-simulation ONLY."
                )
            rel = spec.raw_lut_rel
        elif domain == "jpeg":
            rel = spec.jpeg_lut_rel
        else:
            raise ValueError(f"domain must be 'jpeg' or 'raw', got {domain!r}")

        cache_key = (look_id, domain)
        if cache_key not in self._lut_cache:
            _, _, _, grid = parse_cube_file(self.repo_root / rel)
            self._lut_cache[cache_key] = grid
        return self._lut_cache[cache_key]

    def apply_to_array(
        self,
        rgb_float: np.ndarray,
        look_id: str,
        strength: float = 1.0,
        *,
        domain: str = "jpeg",
    ) -> np.ndarray:
        lut = self.load_lut(look_id, domain=domain)
        return apply_cube_tetrahedral(rgb_float, lut, strength=strength)

    def _validate_io_paths(
        self,
        input_path: Path,
        output_path: Path,
        *,
        allow_overwrite: bool = False,
    ) -> None:
        in_ext = input_path.suffix.lower()
        out_ext = output_path.suffix.lower()
        if out_ext in FORBIDDEN_RAW_EXTENSIONS:
            raise PolicyViolationError(
                f"RAW write forbidden ({output_path}): RAW files are strictly read-only."
            )
        if in_ext in FORBIDDEN_RAW_EXTENSIONS:
            raise PolicyViolationError(
                f"Direct RAW decoding is disabled in PC Dual Look Engine ({input_path}). "
                "For RAW workflow, use Lightroom Classic / ACR with HOANG_CLEAR_v5_Commercial_RAWMatch.xmp "
                "(CLEAR v5 only; FL-inspired v5 is JPEG-only)."
            )
        if _paths_refer_to_same_file(input_path, output_path):
            raise NonDestructiveViolationError(
                f"Non-destructive violation: output_path refers to the same file as input_path ({output_path})."
            )
        if _is_inside_dir(output_path, self.repo_root / "frozen"):
            raise PolicyViolationError(
                f"Refusing to write inside frozen directory: {output_path}"
            )
        if not allow_overwrite and (output_path.exists() or output_path.is_symlink()):
            raise NonDestructiveViolationError(
                f"Refusing to overwrite existing file: {output_path}"
            )

    @staticmethod
    def _save_image(
        rgb: np.ndarray,
        output_path: Path,
        icc_profile: bytes | None,
        *,
        allow_overwrite: bool = False,
    ) -> None:
        ext = output_path.suffix.lower()
        if rgb.dtype == np.uint16:
            if ext != ".png":
                raise UnsupportedBitDepthError(
                    f"Refusing silent 16-bit to 8-bit truncation for {output_path}; use .png output to preserve 16-bit."
                )
            png_bytes = _encode_png_rgb16_bytes(rgb, icc_profile)
            _atomic_write_file(output_path, lambda fh: fh.write(png_bytes), allow_overwrite=allow_overwrite)
            return

        if rgb.dtype == np.uint8:
            u8 = rgb
        else:
            u8 = np.clip(np.rint(rgb * 255.0), 0, 255).astype(np.uint8)
        img = Image.fromarray(u8, mode="RGB")
        kwargs: dict[str, Any] = {}
        if icc_profile:
            kwargs["icc_profile"] = icc_profile
        if ext in (".jpg", ".jpeg"):
            kwargs["format"] = "JPEG"
            kwargs["quality"] = 95
            kwargs["subsampling"] = 0
        elif ext == ".png":
            kwargs["format"] = "PNG"
        elif ext in (".tif", ".tiff"):
            kwargs["format"] = "TIFF"
        elif ext == ".webp":
            kwargs["format"] = "WEBP"
        elif ext == ".bmp":
            kwargs["format"] = "BMP"
        _atomic_write_file(output_path, lambda fh: img.save(fh, **kwargs), allow_overwrite=allow_overwrite)

    @staticmethod
    def _inspect_and_load_image(input_path: Path) -> tuple[np.ndarray, bytes | None, dict[str, Any]]:
        with input_path.open("rb") as fh:
            header = fh.read(16)

        if header.startswith(_PNG_SIGNATURE):
            ihdr = _read_png_ihdr(input_path)
            if ihdr is not None:
                _, _, bit_depth, color_type, _, _, _ = ihdr
                if bit_depth == 16:
                    if color_type == 2:
                        arr_u16, icc, cs_label = _decode_png_rgb16(input_path)
                        return arr_u16, icc, {"bit_depth": 16, "color_space": cs_label, "source_mode": "PNG-RGB16"}
                    if color_type == 6:
                        raise UnsupportedColorSpaceError(
                            f"Unsupported 16-bit RGBA PNG (alpha channel not supported): {input_path}"
                        )
                    raise UnsupportedBitDepthError(
                        f"Unsupported 16-bit PNG color_type={color_type}: {input_path}"
                    )
                if bit_depth < 8:
                    raise UnsupportedBitDepthError(
                        f"Unsupported sub-8-bit PNG (bit_depth={bit_depth}): {input_path}"
                    )

        with Image.open(input_path) as raw_im:
            is_tiff = raw_im.format == "TIFF" or header[:4] in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")
            if is_tiff and hasattr(raw_im, "tag_v2"):
                bps = raw_im.tag_v2.get(258)
                if bps is not None:
                    bps_vals = tuple(bps) if isinstance(bps, (tuple, list)) else (bps,)
                    if any(int(v) > 8 for v in bps_vals):
                        raise UnsupportedBitDepthError(
                            f"Unsupported TIFF bit depth BitsPerSample={bps_vals}: {input_path}. "
                            "Refusing silent truncation to 8-bit."
                        )
                sample_fmt = raw_im.tag_v2.get(339)
                if sample_fmt is not None:
                    sf_vals = tuple(sample_fmt) if isinstance(sample_fmt, (tuple, list)) else (sample_fmt,)
                    if any(int(v) != 1 for v in sf_vals):
                        raise UnsupportedBitDepthError(
                            f"Unsupported TIFF SampleFormat={sf_vals}: {input_path}"
                        )
                photo = raw_im.tag_v2.get(262)
                if photo is not None and int(photo) != 2:
                    raise UnsupportedColorSpaceError(
                        f"Unsupported TIFF PhotometricInterpretation={photo} (only RGB=2 allowed): {input_path}"
                    )

            mode = raw_im.mode
            if mode in ("I", "I;16", "I;16B", "I;16L", "I;16N", "F"):
                raise UnsupportedBitDepthError(
                    f"Unsupported image bit depth mode={mode!r}: {input_path}. "
                    "Refusing silent truncation to 8-bit."
                )
            if mode != "RGB":
                raise UnsupportedColorSpaceError(
                    f"Unsupported image color mode={mode!r} (only 8-bit RGB or 16-bit RGB PNG allowed): {input_path}"
                )
            if raw_im.format == "PNG" and "transparency" in raw_im.info:
                raise UnsupportedColorSpaceError(
                    f"PNG with tRNS transparency is not supported: {input_path}"
                )

            icc = raw_im.info.get("icc_profile")
            cs_label = _validate_icc_profile(icc)
            im = ImageOps.exif_transpose(raw_im)
            if im.mode != "RGB":
                raise UnsupportedColorSpaceError(
                    f"Unsupported transposed image mode={im.mode!r}: {input_path}"
                )
            arr_u8 = np.array(im, dtype=np.uint8, copy=True)
            return arr_u8, icc, {"bit_depth": 8, "color_space": cs_label, "source_mode": mode}

    @classmethod
    def _load_image_rgb_float(cls, input_path: Path) -> tuple[np.ndarray, bytes | None]:
        arr, icc, _ = cls._inspect_and_load_image(input_path)
        denom = np.float32(65535.0) if arr.dtype == np.uint16 else np.float32(255.0)
        return arr.astype(np.float32) / denom, icc

    def process_image(
        self,
        input_path: Path | str,
        output_path: Path | str,
        look_id: str,
        strength: float = 1.0,
        *,
        allow_overwrite: bool = False,
    ) -> dict[str, Any]:
        """Apply a frozen JPEG-simulation look non-destructively to a raster image."""
        spec = self._require_look(look_id)
        in_p = Path(input_path)
        out_p = Path(output_path)
        self._validate_io_paths(in_p, out_p, allow_overwrite=allow_overwrite)
        if not in_p.is_file():
            raise FileNotFoundError(f"Input image not found: {in_p}")

        src_arr, icc, meta = self._inspect_and_load_image(in_p)
        if src_arr.dtype == np.uint16:
            if out_p.suffix.lower() != ".png":
                raise UnsupportedBitDepthError(
                    f"Refusing silent 16-bit to 8-bit JPEG truncation for {out_p}; use .png output to preserve 16-bit."
                )
            src_f = src_arr.astype(np.float32) / np.float32(65535.0)
            graded_f = self.apply_to_array(src_f, look_id, strength=strength, domain="jpeg")
            out_arr: np.ndarray = np.clip(
                np.rint(graded_f.astype(np.float64) * 65535.0), 0.0, 65535.0
            ).astype(np.uint16)
        else:
            src_f = src_arr.astype(np.float32) / np.float32(255.0)
            out_arr = self.apply_to_array(src_f, look_id, strength=strength, domain="jpeg")

        self._save_image(out_arr, out_p, icc, allow_overwrite=allow_overwrite)
        return {
            "input_path": str(in_p),
            "output_path": str(out_p),
            "look_id": look_id,
            "display_name": spec.display_name,
            "strength": float(strength),
            "width": int(src_arr.shape[1]),
            "height": int(src_arr.shape[0]),
            "bit_depth": int(meta["bit_depth"]),
            "color_space": meta["color_space"],
            "output_sha256": sha256_file(out_p),
        }

    def render_triptych(
        self,
        input_path: Path | str,
        output_path: Path | str,
        strength: float = 1.0,
        *,
        max_panel_edge: int = 1200,
        allow_overwrite: bool = False,
    ) -> dict[str, Any]:
        """Render labeled side-by-side triptych: Original | CLEAR v5 | FL-inspired v5."""
        in_p = Path(input_path)
        out_p = Path(output_path)
        self._validate_io_paths(in_p, out_p, allow_overwrite=allow_overwrite)
        if not in_p.is_file():
            raise FileNotFoundError(f"Input image not found: {in_p}")

        src_arr, icc, meta = self._inspect_and_load_image(in_p)
        bar_h = 38
        gap = 8
        ext = out_p.suffix.lower()

        if src_arr.dtype == np.uint16:
            if ext != ".png":
                raise UnsupportedBitDepthError(
                    f"Refusing silent 16-bit triptych truncation for {out_p}; use .png output to preserve 16-bit."
                )
            src_f = src_arr.astype(np.float32) / np.float32(65535.0)
            clear_u16 = np.clip(
                np.rint(self.apply_to_array(src_f, "clear_v5", strength=strength, domain="jpeg").astype(np.float64) * 65535.0),
                0.0, 65535.0,
            ).astype(np.uint16)
            fl_u16 = np.clip(
                np.rint(self.apply_to_array(src_f, "fl_v5", strength=strength, domain="jpeg").astype(np.float64) * 65535.0),
                0.0, 65535.0,
            ).astype(np.uint16)
            panels_16 = [
                (f"Original ({meta['color_space']})", _resize_rgb16_panel(src_arr, max_panel_edge)),
                (f"HOANG CLEAR v5 Commercial ({int(round(strength * 100))}%)", _resize_rgb16_panel(clear_u16, max_panel_edge)),
                (f"HOANG FL-inspired v5 Soft Film ({int(round(strength * 100))}%)", _resize_rgb16_panel(fl_u16, max_panel_edge)),
            ]
            ph, pw, _ = panels_16[0][1].shape
            canvas_w = pw * 3 + gap * 2
            canvas_h = ph + bar_h
            header_im = Image.new("RGB", (canvas_w, bar_h), (18, 18, 22))
            draw = ImageDraw.Draw(header_im)
            for idx, (label, _) in enumerate(panels_16):
                draw.text((idx * (pw + gap) + 12, 12), label, fill=(238, 238, 242))
            canvas16 = np.empty((canvas_h, canvas_w, 3), dtype=np.uint16)
            canvas16[:bar_h, :, :] = np.asarray(header_im, dtype=np.uint16) * np.uint16(257)
            canvas16[bar_h:, :, :] = np.array([18, 18, 22], dtype=np.uint16) * np.uint16(257)
            for idx, (_, p16) in enumerate(panels_16):
                x0 = idx * (pw + gap)
                canvas16[bar_h : bar_h + ph, x0 : x0 + pw, :] = p16
            png_bytes = _encode_png_rgb16_bytes(canvas16, icc)
            _atomic_write_file(out_p, lambda fh: fh.write(png_bytes), allow_overwrite=allow_overwrite)
            return {
                "input_path": str(in_p),
                "output_path": str(out_p),
                "mode": "triptych",
                "strength": float(strength),
                "width": int(canvas_w),
                "height": int(canvas_h),
                "bit_depth": 16,
                "color_space": meta["color_space"],
                "output_sha256": sha256_file(out_p),
            }

        arr_f = src_arr.astype(np.float32) / np.float32(255.0)
        clear_arr = self.apply_to_array(arr_f, "clear_v5", strength=strength, domain="jpeg")
        fl_arr = self.apply_to_array(arr_f, "fl_v5", strength=strength, domain="jpeg")

        def to_panel(a: np.ndarray) -> Image.Image:
            im = Image.fromarray(np.clip(np.rint(a * 255.0), 0, 255).astype(np.uint8), mode="RGB")
            if max(im.size) > max_panel_edge:
                im.thumbnail((max_panel_edge, max_panel_edge), Image.Resampling.LANCZOS)
            return im

        panels = [
            (f"Original ({meta['color_space']})", to_panel(arr_f)),
            (f"HOANG CLEAR v5 Commercial ({int(round(strength * 100))}%)", to_panel(clear_arr)),
            (f"HOANG FL-inspired v5 Soft Film ({int(round(strength * 100))}%)", to_panel(fl_arr)),
        ]
        pw, ph = panels[0][1].size
        canvas = Image.new("RGB", (pw * 3 + gap * 2, ph + bar_h), (18, 18, 22))
        draw = ImageDraw.Draw(canvas)
        for idx, (label, pim) in enumerate(panels):
            x0 = idx * (pw + gap)
            canvas.paste(pim, (x0, bar_h))
            draw.text((x0 + 12, 12), label, fill=(238, 238, 242))

        save_kw: dict[str, Any] = {}
        if icc:
            save_kw["icc_profile"] = icc
        if ext in (".jpg", ".jpeg"):
            save_kw.update({"format": "JPEG", "quality": 93, "subsampling": 0})
        elif ext == ".png":
            save_kw["format"] = "PNG"
        elif ext in (".tif", ".tiff"):
            save_kw["format"] = "TIFF"
        _atomic_write_file(out_p, lambda fh: canvas.save(fh, **save_kw), allow_overwrite=allow_overwrite)
        return {
            "input_path": str(in_p),
            "output_path": str(out_p),
            "mode": "triptych",
            "strength": float(strength),
            "width": int(canvas.width),
            "height": int(canvas.height),
            "bit_depth": int(meta["bit_depth"]),
            "color_space": meta["color_space"],
            "output_sha256": sha256_file(out_p),
        }

    def process_batch(
        self,
        input_dir: Path | str,
        output_dir: Path | str,
        mode: str = "dual",
        strength: float = 1.0,
        *,
        allow_overwrite: bool = False,
    ) -> dict[str, Any]:
        """Batch-process raster images non-destructively into output_dir."""
        if mode not in SUPPORTED_BATCH_MODES:
            raise ValueError(f"Unsupported mode {mode!r}; expected one of {sorted(SUPPORTED_BATCH_MODES)}")
        eff_mode = "both" if mode == "dual" else mode
        in_d = Path(input_dir)
        out_d = Path(output_dir)
        if not in_d.is_dir():
            raise FileNotFoundError(f"Input directory not found: {in_d}")
        if _paths_refer_to_same_file(in_d, out_d):
            raise NonDestructiveViolationError(
                f"Non-destructive violation: output_dir equals input_dir ({out_d})."
            )
        if _is_inside_dir(out_d, in_d):
            raise NonDestructiveViolationError(
                f"Non-destructive violation: output_dir ({out_d}) must not be inside input_dir ({in_d})."
            )
        if _is_inside_dir(in_d, out_d):
            raise NonDestructiveViolationError(
                f"Non-destructive violation: input_dir ({in_d}) must not be inside output_dir ({out_d})."
            )
        if _is_inside_dir(out_d, self.repo_root / "frozen"):
            raise PolicyViolationError(f"Refusing to write batch output inside frozen/: {out_d}")

        files = sorted(
            p for p in in_d.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS
        )
        skipped_raw = sorted(
            p.name for p in in_d.iterdir() if p.is_file() and p.suffix.lower() in FORBIDDEN_RAW_EXTENSIONS
        )

        # Deterministic case-insensitive stem-collision disambiguation + pre-flight validation.
        stem_counts = Counter(p.stem.lower() for p in files)
        plan: list[tuple[str, Path, Path]] = []
        planned_keys: set[str] = set()
        for src in files:
            if stem_counts[src.stem.lower()] > 1:
                ext_tag = src.suffix.lower().lstrip(".") or "img"
                out_stem = f"{src.stem}__{ext_tag}"
            else:
                out_stem = src.stem
            out_ext = ".png" if _is_png_16bit_rgb(src) else ".jpg"
            if eff_mode in ("clear_v5", "both"):
                plan.append(("clear_v5", src, out_d / "clear_v5" / f"{out_stem}_HOANG_CLEAR_v5{out_ext}"))
            if eff_mode in ("fl_v5", "both"):
                plan.append(("fl_v5", src, out_d / "fl_v5" / f"{out_stem}_HOANG_FL_inspired_v5{out_ext}"))
            if eff_mode == "triptych":
                plan.append(("triptych", src, out_d / "triptych" / f"{out_stem}_TRIPTYCH{out_ext}"))

        for _, src, out_p in plan:
            key = _resolve_path_key(out_p)
            if key in planned_keys:
                raise NonDestructiveViolationError(
                    f"Filename collision detected in batch output plan: {out_p} (from {src})"
                )
            planned_keys.add(key)
            self._validate_io_paths(src, out_p, allow_overwrite=allow_overwrite)

        outputs: list[dict[str, Any]] = []
        for task_kind, src, out_p in plan:
            if task_kind == "triptych":
                outputs.append(
                    self.render_triptych(src, out_p, strength=strength, allow_overwrite=allow_overwrite)
                )
            else:
                outputs.append(
                    self.process_image(src, out_p, task_kind, strength=strength, allow_overwrite=allow_overwrite)
                )

        return {
            "ok": True,
            "input_dir": str(in_d),
            "output_dir": str(out_d),
            "mode": mode,
            "effective_mode": eff_mode,
            "strength": float(strength),
            "processed_source_count": len(files),
            "output_file_count": len(outputs),
            "skipped_raw_readonly": skipped_raw,
            "outputs": outputs,
            "real_camera_deployment": self.REAL_CAMERA_DEPLOYMENT,
        }


@dataclass
class _CancelToken:
    seq: int
    session_id: str = ""
    source_version: int = 0
    look_id: str = ""
    cancelled: bool = False
    event: threading.Event = field(default_factory=threading.Event)

    def cancel(self) -> None:
        self.cancelled = True
        self.event.set()


@dataclass(frozen=True)
class RenderTicket:
    """Immutable ticket issued by DualLookSession.begin_render (latest-request-wins)."""

    seq: int
    look_id: str
    strength: float
    cancel_event: threading.Event
    session_id: str = ""
    source_version: int = 0


class DualLookSession:
    """Stateful PC Dual Look session exposing EXACTLY 3 look choices.

    1. "stock"    (STOCK — returns bit-exact clean source pixels before JPEG encoding; 0 diff)
    2. "clear_v5" (HOANG CLEAR v5 Commercial)
    3. "fl_v5"    (HOANG FL-inspired v5 Soft Film — STRICT JPEG-ONLY; no RAW XMP)

    Guarantees:
    - Verifies FREEZE_SHA256SUMS.txt (13/13) and preloads ONLY the 2 frozen JPEG LUTs ONCE
      (lut_disk_read_count stays == 2 for the entire session lifetime).
    - Always computes from immutable clean source pixels (ZERO cumulative color stacking).
    - Idempotent repeat look selection (state_transition_count unchanged).
    - Monotonic render_seq latest-request-wins + cancellation token + late stale discard.
    """

    LOOK_CHOICES: tuple[str, ...] = SESSION_LOOK_CHOICES
    LOOK_LABELS: dict[str, str] = dict(SESSION_LOOK_LABELS)
    REAL_CAMERA_DEPLOYMENT: str = REAL_CAMERA_DEPLOYMENT
    CAMERA_FIRMWARE_STATUS: str = CAMERA_FIRMWARE_STATUS

    def __init__(
        self,
        repo_root: Path | str = REPO_ROOT,
        work_root: Path | str = WORK_ROOT,
        *,
        source_rgb: np.ndarray | None = None,
        initial_look: str = "stock",
    ) -> None:
        self.repo_root = Path(repo_root)
        self.work_root = Path(work_root)
        self.session_id: str = uuid.uuid4().hex
        self._lock = threading.Lock()

        # Verify all 13/13 frozen files BEFORE preloading the 2 JPEG LUTs once.
        self.freeze_status: dict[str, Any] = verify_freeze_integrity(self.repo_root, strict=True)

        self._jpeg_luts: dict[str, np.ndarray] = {}
        self.lut_disk_read_count: int = 0
        for look_id in ("clear_v5", "fl_v5"):
            spec = LOOK_REGISTRY[look_id]
            cube_path = self.repo_root / spec.jpeg_lut_rel
            size, _, _, grid = parse_cube_file(cube_path)
            if size != 33:
                raise FreezeIntegrityError(f"Expected 33^3 frozen JPEG LUT for {look_id}, got {size}^3")
            ro_grid = np.array(grid, dtype=np.float32, copy=True)
            ro_grid.flags.writeable = False
            self._jpeg_luts[look_id] = ro_grid
            self.lut_disk_read_count += 1

        if self.lut_disk_read_count != 2:
            raise FreezeIntegrityError(
                f"Expected exactly 2 LUT disk reads on init, got {self.lut_disk_read_count}"
            )

        self._active_look: str = self._validate_look_id(initial_look)
        self._clean_source: np.ndarray | None = None
        self._source_version: int = 0

        self._render_seq: int = 0
        self._latest_seq: int = 0
        self._committed_seq: int = 0
        self._committed_look: str | None = None
        self._active_token: _CancelToken | None = None
        self._tokens: dict[int, _CancelToken] = {}
        self._seen_commit_seqs: set[int] = set()

        self.state_transition_count: int = 0
        self.noop_repeat_count: int = 0
        self.committed_count: int = 0
        self.cancelled_count: int = 0
        self.stale_discarded_count: int = 0
        self.duplicate_event_count: int = 0
        self.dropped_event_count: int = 0
        self.out_of_order_count: int = 0
        self.wrong_session_count: int = 0
        self.wrong_source_count: int = 0
        self.invalid_look_rejected_count: int = 0
        self.state_errors: int = 0

        if source_rgb is not None:
            self.set_source(source_rgb)

    @classmethod
    def _validate_look_id(cls, look_id: str) -> str:
        if look_id not in cls.LOOK_CHOICES:
            raise ValueError(
                f"Unsupported look_id {look_id!r}. Allowed choices (exact 3): {cls.LOOK_CHOICES}"
            )
        return look_id

    @staticmethod
    def _freeze_source_array(rgb: np.ndarray) -> np.ndarray:
        arr = np.asarray(rgb)
        if arr.ndim < 1 or arr.shape[-1] != 3:
            raise ValueError(f"source_rgb must have last dimension 3, got shape {arr.shape}")
        if arr.dtype == np.uint8:
            frozen = np.array(arr, dtype=np.uint8, copy=True)
        elif arr.dtype == np.uint16:
            frozen = np.array(arr, dtype=np.uint16, copy=True)
        elif arr.dtype in (np.float32, np.float64):
            if not np.all(np.isfinite(arr)):
                raise ValueError("source_rgb contains non-finite values")
            if bool(np.any(arr < 0.0) or np.any(arr > 1.0)):
                raise ValueError(
                    "Float source_rgb values must be strictly within [0.0, 1.0] "
                    "(pass uint16 for 16-bit integer images)."
                )
            frozen = np.array(arr, dtype=np.float32, copy=True)
        else:
            raise UnsupportedBitDepthError(
                f"Unsupported source_rgb dtype {arr.dtype}; supported dtypes: uint8, uint16, float32, float64."
            )
        frozen.flags.writeable = False
        return frozen

    def set_source(self, source_rgb: np.ndarray) -> None:
        """Install immutable clean STOCK source pixels and invalidate prior in-flight renders."""
        frozen = self._freeze_source_array(source_rgb)
        with self._lock:
            self._source_version += 1
            if self._active_token is not None and not self._active_token.cancelled:
                self._active_token.cancel()
                self.cancelled_count += 1
            self._active_token = None
            self._committed_look = None
            self._clean_source = frozen

    def clear_source(self) -> None:
        """Clear active source pixels and invalidate prior in-flight renders."""
        with self._lock:
            self._source_version += 1
            if self._active_token is not None and not self._active_token.cancelled:
                self._active_token.cancel()
                self.cancelled_count += 1
            self._active_token = None
            self._committed_look = None
            self._clean_source = None

    def get_source_copy(self) -> np.ndarray:
        with self._lock:
            if self._clean_source is None:
                raise ValueError("No clean source image loaded in DualLookSession.")
            return np.array(self._clean_source, copy=True)

    @property
    def source_version(self) -> int:
        with self._lock:
            return self._source_version

    @property
    def active_look(self) -> str:
        with self._lock:
            return self._active_look

    @property
    def render_seq(self) -> int:
        with self._lock:
            return self._render_seq

    def get_raw_xmp_path(self, look_id: str) -> Path:
        """Fail-closed RAW XMP accessor: ONLY clear_v5 has RAW XMP."""
        if look_id != "clear_v5":
            raise PolicyViolationError(
                f"COLOR DESIGN FREEZE violation: RAW XMP requested for {look_id!r}. "
                "ONLY 'clear_v5' supports RAW XMP; 'fl_v5' is STRICT JPEG-ONLY and 'stock' is unmodified."
            )
        spec = LOOK_REGISTRY["clear_v5"]
        assert spec.raw_xmp_rel is not None
        xmp_path = self.repo_root / spec.raw_xmp_rel
        if not xmp_path.is_file():
            raise FileNotFoundError(f"Frozen CLEAR v5 XMP missing: {xmp_path}")
        return xmp_path

    def _select_look_locked(self, look_id: str) -> dict[str, Any]:
        prev = self._active_look
        if look_id == prev:
            self.noop_repeat_count += 1
            return {
                "changed": False,
                "previous_look": prev,
                "active_look": self._active_look,
                "label": self.LOOK_LABELS[self._active_look],
                "state_transition_count": self.state_transition_count,
                "lut_disk_read_count": self.lut_disk_read_count,
            }
        # Cancel any previous in-flight render when look changes.
        if self._active_token is not None and not self._active_token.cancelled:
            self._active_token.cancel()
            self.cancelled_count += 1
            self._active_token = None
        self._active_look = look_id
        self.state_transition_count += 1
        return {
            "changed": True,
            "previous_look": prev,
            "active_look": self._active_look,
            "label": self.LOOK_LABELS[self._active_look],
            "state_transition_count": self.state_transition_count,
            "lut_disk_read_count": self.lut_disk_read_count,
        }

    def select_look(self, look_id: str) -> dict[str, Any]:
        """Switch active look idempotently (no LUT reload, no state mutation on repeat)."""
        if look_id not in self.LOOK_CHOICES:
            with self._lock:
                self.invalid_look_rejected_count += 1
            raise ValueError(
                f"Unsupported look_id {look_id!r}. Allowed choices (exact 3): {self.LOOK_CHOICES}"
            )
        with self._lock:
            return self._select_look_locked(look_id)

    def begin_render(
        self,
        look_id: str | None = None,
        strength: float = 1.0,
        *,
        source_rgb: np.ndarray | None = None,
    ) -> RenderTicket:
        """Atomically install source (if given), switch look (if given), and issue a render ticket."""
        if isinstance(strength, bool) or not np.isfinite(strength) or not (0.0 <= float(strength) <= 1.0):
            raise ValueError(f"strength must be finite in [0.0, 1.0], got {strength!r}")
        strength_f = float(strength)
        frozen_src = self._freeze_source_array(source_rgb) if source_rgb is not None else None
        with self._lock:
            if look_id is not None and look_id not in self.LOOK_CHOICES:
                self.invalid_look_rejected_count += 1
                raise ValueError(
                    f"Unsupported look_id {look_id!r}. Allowed choices (exact 3): {self.LOOK_CHOICES}"
                )
            if frozen_src is not None:
                self._clean_source = frozen_src
                self._source_version += 1
                if self._active_token is not None and not self._active_token.cancelled:
                    self._active_token.cancel()
                    self.cancelled_count += 1
                self._active_token = None
                self._committed_look = None
            if look_id is not None:
                self._select_look_locked(look_id)
            eff_look = self._active_look
            if self._active_token is not None and not self._active_token.cancelled:
                self._active_token.cancel()
                self.cancelled_count += 1
            self._render_seq += 1
            seq = self._render_seq
            self._latest_seq = seq
            src_ver = self._source_version
            sess_id = self.session_id
            token = _CancelToken(
                seq=seq,
                session_id=sess_id,
                source_version=src_ver,
                look_id=eff_look,
            )
            self._active_token = token
            # Bound token retention for long sessions (10k+ switches).
            self._tokens[seq] = token
            if len(self._tokens) > 256:
                oldest = seq - 256
                self._tokens.pop(oldest, None)
            return RenderTicket(
                seq=seq,
                look_id=eff_look,
                strength=strength_f,
                cancel_event=token.event,
                session_id=sess_id,
                source_version=src_ver,
            )

    def set_source_and_begin_render(
        self,
        source_rgb: np.ndarray,
        look_id: str | None = None,
        strength: float = 1.0,
    ) -> RenderTicket:
        """Atomically install clean source pixels and issue a session/source-stamped render ticket."""
        return self.begin_render(look_id=look_id, strength=strength, source_rgb=source_rgb)

    def cancel_in_flight(self) -> bool:
        """Cancel the currently active in-flight render ticket, if any."""
        with self._lock:
            if self._active_token is None or self._active_token.cancelled:
                return False
            self._active_token.cancel()
            self.cancelled_count += 1
            self._active_token = None
            return True

    def _compute_from_clean_source(
        self,
        clean_src: np.ndarray,
        look_id: str,
        strength: float,
    ) -> np.ndarray:
        # STOCK returns an exact bit-for-bit copy of clean source pixels (0 diff).
        if look_id == "stock":
            return np.array(clean_src, copy=True)
        lut = self._jpeg_luts[look_id]
        if clean_src.dtype == np.uint8:
            src_f = clean_src.astype(np.float32) / np.float32(255.0)
            graded = apply_cube_tetrahedral(src_f, lut, strength=strength)
            return np.clip(np.rint(graded * 255.0), 0, 255).astype(np.uint8)
        if clean_src.dtype == np.uint16:
            src_f = clean_src.astype(np.float32) / np.float32(65535.0)
            graded = apply_cube_tetrahedral(src_f, lut, strength=strength)
            return np.clip(np.rint(graded.astype(np.float64) * 65535.0), 0.0, 65535.0).astype(np.uint16)
        return apply_cube_tetrahedral(clean_src, lut, strength=strength)

    def commit_render(
        self,
        seq: int,
        look_id: str,
        pixels: np.ndarray,
        *,
        session_id: str | None = None,
        source_version: int | None = None,
        ticket: RenderTicket | None = None,
    ) -> dict[str, Any]:
        """Commit a finished render strictly under session/source/latest-request-wins semantics."""
        if ticket is not None:
            seq = ticket.seq
            look_id = ticket.look_id
            session_id = ticket.session_id
            source_version = ticket.source_version

        with self._lock:
            if session_id is not None and (not isinstance(session_id, str) or not session_id):
                self.wrong_session_count += 1
                self.stale_discarded_count += 1
                return {
                    "accepted": False,
                    "reason": "missing_session_id",
                    "seq": seq,
                    "latest_seq": self._latest_seq,
                    "session_id": self.session_id,
                }
            if session_id is not None and session_id != self.session_id:
                self.wrong_session_count += 1
                self.stale_discarded_count += 1
                return {
                    "accepted": False,
                    "reason": "wrong_session",
                    "seq": seq,
                    "latest_seq": self._latest_seq,
                    "session_id": self.session_id,
                }
            if seq in self._seen_commit_seqs:
                self.duplicate_event_count += 1
                self.stale_discarded_count += 1
                return {"accepted": False, "reason": "duplicate", "seq": seq, "latest_seq": self._latest_seq}
            if seq > self._latest_seq:
                # Out-of-order / forged future seq not issued by begin_render.
                self.out_of_order_count += 1
                self.stale_discarded_count += 1
                return {"accepted": False, "reason": "unknown_future_seq", "seq": seq, "latest_seq": self._latest_seq}
            token = self._tokens.get(seq)
            if token is None:
                self.stale_discarded_count += 1
                return {"accepted": False, "reason": "unknown_seq", "seq": seq, "latest_seq": self._latest_seq}
            if token.session_id != self.session_id:
                self.wrong_session_count += 1
                self.stale_discarded_count += 1
                return {"accepted": False, "reason": "wrong_session", "seq": seq, "latest_seq": self._latest_seq}
            if source_version is not None and (not isinstance(source_version, int) or isinstance(source_version, bool)):
                self.wrong_source_count += 1
                self.stale_discarded_count += 1
                return {
                    "accepted": False,
                    "reason": "missing_source_version",
                    "seq": seq,
                    "latest_seq": self._latest_seq,
                    "source_version": self._source_version,
                }
            eff_src_ver = token.source_version if source_version is None else source_version
            if eff_src_ver != self._source_version or token.source_version != self._source_version:
                self.wrong_source_count += 1
                self.stale_discarded_count += 1
                return {
                    "accepted": False,
                    "reason": "wrong_source",
                    "seq": seq,
                    "latest_seq": self._latest_seq,
                    "source_version": self._source_version,
                }
            if seq < self._latest_seq:
                if seq < self._committed_seq:
                    self.out_of_order_count += 1
                self.stale_discarded_count += 1
                return {"accepted": False, "reason": "stale_seq", "seq": seq, "latest_seq": self._latest_seq}
            if token.cancelled:
                self.stale_discarded_count += 1
                return {"accepted": False, "reason": "cancelled", "seq": seq, "latest_seq": self._latest_seq}
            if look_id != self._active_look or look_id != token.look_id:
                self.stale_discarded_count += 1
                return {"accepted": False, "reason": "look_mismatch", "seq": seq, "latest_seq": self._latest_seq}
            if self._clean_source is not None and (
                pixels.shape != self._clean_source.shape or pixels.dtype != self._clean_source.dtype
            ):
                self.wrong_source_count += 1
                self.stale_discarded_count += 1
                return {
                    "accepted": False,
                    "reason": "source_shape_or_dtype_mismatch",
                    "seq": seq,
                    "latest_seq": self._latest_seq,
                }
            if not isinstance(session_id, str) or not session_id:
                self.wrong_session_count += 1
                self.stale_discarded_count += 1
                return {
                    "accepted": False,
                    "reason": "missing_session_id",
                    "seq": seq,
                    "latest_seq": self._latest_seq,
                    "session_id": self.session_id,
                }
            if session_id != self.session_id:
                self.wrong_session_count += 1
                self.stale_discarded_count += 1
                return {
                    "accepted": False,
                    "reason": "wrong_session",
                    "seq": seq,
                    "latest_seq": self._latest_seq,
                    "session_id": self.session_id,
                }
            if source_version is None or not isinstance(source_version, int) or isinstance(source_version, bool):
                self.wrong_source_count += 1
                self.stale_discarded_count += 1
                return {
                    "accepted": False,
                    "reason": "missing_source_version",
                    "seq": seq,
                    "latest_seq": self._latest_seq,
                    "source_version": self._source_version,
                }
            if source_version != self._source_version:
                self.wrong_source_count += 1
                self.stale_discarded_count += 1
                return {
                    "accepted": False,
                    "reason": "wrong_source",
                    "seq": seq,
                    "latest_seq": self._latest_seq,
                    "source_version": self._source_version,
                }
            if self._committed_seq > 0 and seq > self._committed_seq + 1:
                self.dropped_event_count += (seq - self._committed_seq - 1)
            self._committed_seq = seq
            self._committed_look = look_id
            self._seen_commit_seqs.add(seq)
            if len(self._seen_commit_seqs) > 512:
                # Trim old sequence IDs far below committed_seq.
                cutoff = seq - 512
                self._seen_commit_seqs = {s for s in self._seen_commit_seqs if s >= cutoff}
            if self._active_token is not None and self._active_token.seq == seq:
                self._active_token = None
            self.committed_count += 1
            return {
                "accepted": True,
                "reason": "committed",
                "seq": seq,
                "look_id": look_id,
                "session_id": self.session_id,
                "source_version": self._source_version,
                "shape": list(pixels.shape),
                "dtype": str(pixels.dtype),
            }

    def render_ticket(
        self,
        ticket: RenderTicket,
        source_rgb: np.ndarray | None = None,
    ) -> dict[str, Any]:
        """Compute pixels from the ticket's bound clean source snapshot and attempt commit."""
        with self._lock:
            if ticket.session_id != self.session_id:
                self.wrong_session_count += 1
                self.stale_discarded_count += 1
                return {
                    "accepted": False,
                    "reason": "wrong_session",
                    "seq": ticket.seq,
                    "pixels": None,
                }
            if ticket.source_version != self._source_version:
                self.wrong_source_count += 1
                self.stale_discarded_count += 1
                return {
                    "accepted": False,
                    "reason": "wrong_source",
                    "seq": ticket.seq,
                    "pixels": None,
                }
            token = self._tokens.get(ticket.seq)
            if token is None:
                self.stale_discarded_count += 1
                return {
                    "accepted": False,
                    "reason": "unknown_seq",
                    "seq": ticket.seq,
                    "pixels": None,
                }
            if token.session_id != self.session_id:
                self.wrong_session_count += 1
                self.stale_discarded_count += 1
                return {
                    "accepted": False,
                    "reason": "wrong_session",
                    "seq": ticket.seq,
                    "pixels": None,
                }
            if token.source_version != self._source_version or token.source_version != ticket.source_version:
                self.wrong_source_count += 1
                self.stale_discarded_count += 1
                return {
                    "accepted": False,
                    "reason": "wrong_source",
                    "seq": ticket.seq,
                    "pixels": None,
                }
            if ticket.cancel_event.is_set():
                self.stale_discarded_count += 1
                return {
                    "accepted": False,
                    "reason": "cancelled_before_start",
                    "seq": ticket.seq,
                    "pixels": None,
                }
            bound_source = self._clean_source

        if source_rgb is not None:
            candidate = self._freeze_source_array(source_rgb)
            if (
                bound_source is None
                or candidate.shape != bound_source.shape
                or candidate.dtype != bound_source.dtype
                or not np.array_equal(candidate, bound_source)
            ):
                bound_source = None
                candidate = None  # type: ignore[assignment]
                with self._lock:
                    self.wrong_source_count += 1
                    self.stale_discarded_count += 1
                return {
                    "accepted": False,
                    "reason": "wrong_source_override",
                    "seq": ticket.seq,
                    "pixels": None,
                }
            candidate = None  # type: ignore[assignment]

        if bound_source is None:
            with self._lock:
                self.stale_discarded_count += 1
            return {
                "accepted": False,
                "reason": "missing_source",
                "seq": ticket.seq,
                "pixels": None,
            }

        try:
            pixels = self._compute_from_clean_source(bound_source, ticket.look_id, ticket.strength)
        finally:
            bound_source = None
        with self._lock:
            if ticket.source_version != self._source_version:
                self.wrong_source_count += 1
                self.stale_discarded_count += 1
                return {
                    "accepted": False,
                    "reason": "wrong_source",
                    "seq": ticket.seq,
                    "pixels": None,
                }
            if ticket.cancel_event.is_set():
                self.stale_discarded_count += 1
                return {
                    "accepted": False,
                    "reason": "cancelled_after_render",
                    "seq": ticket.seq,
                    "pixels": None,
                }

        res = self.commit_render(
            ticket.seq,
            ticket.look_id,
            pixels,
            session_id=ticket.session_id,
            source_version=ticket.source_version,
        )
        res["pixels"] = pixels if res["accepted"] else None
        return res

    def render_active(
        self,
        source_rgb: np.ndarray | None = None,
        *,
        look_id: str | None = None,
        strength: float = 1.0,
    ) -> np.ndarray:
        """Select (optionally) and synchronously render the active look from clean source pixels."""
        ticket = self.begin_render(look_id=look_id, strength=strength, source_rgb=source_rgb)
        res = self.render_ticket(ticket, source_rgb=None)
        if not res["accepted"] or res["pixels"] is None:
            if res["reason"] in (
                "wrong_source",
                "cancelled",
                "cancelled_before_start",
                "cancelled_after_render",
                "stale_seq",
                "look_mismatch",
            ):
                raise RenderCancelledError(
                    f"Render cancelled due to concurrent state update: {res['reason']} (seq={ticket.seq})"
                )
            with self._lock:
                self.state_errors += 1
            raise RuntimeError(f"Synchronous render rejected unexpectedly: {res['reason']} (seq={ticket.seq})")
        return res["pixels"]

    def get_metrics(self) -> dict[str, Any]:
        with self._lock:
            return {
                "session_id": self.session_id,
                "source_version": self._source_version,
                "look_choices": list(self.LOOK_CHOICES),
                "look_labels": dict(self.LOOK_LABELS),
                "active_look": self._active_look,
                "committed_look": self._committed_look,
                "lut_disk_read_count": self.lut_disk_read_count,
                "state_transition_count": self.state_transition_count,
                "noop_repeat_count": self.noop_repeat_count,
                "render_seq": self._render_seq,
                "latest_seq": self._latest_seq,
                "committed_seq": self._committed_seq,
                "committed_count": self.committed_count,
                "cancelled_count": self.cancelled_count,
                "stale_discarded_count": self.stale_discarded_count,
                "duplicate_event_count": self.duplicate_event_count,
                "dropped_event_count": self.dropped_event_count,
                "out_of_order_count": self.out_of_order_count,
                "wrong_session_count": self.wrong_session_count,
                "wrong_source_count": self.wrong_source_count,
                "invalid_look_rejected_count": self.invalid_look_rejected_count,
                "state_errors": self.state_errors,
                "real_camera_deployment": self.REAL_CAMERA_DEPLOYMENT,
                "camera_firmware_status": self.CAMERA_FIRMWARE_STATUS,
            }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "HOANG Dual Look Engine (Phase 16 PC Integration — PC Simulation Only; "
            "REAL CAMERA DEPLOYMENT: NO-GO)."
        )
    )
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT, help="Repository root path")
    parser.add_argument("--verify-freeze", action="store_true", help="Verify 13/13 FREEZE_SHA256SUMS.txt")
    parser.add_argument("--verify-xmp", action="store_true", help="Verify CLEAR v5 Enhanced Profile XMP")
    parser.add_argument("--input", type=Path, help="Input raster image or directory (read-only)")
    parser.add_argument("--output", type=Path, help="Output image file or directory (must differ from input)")
    parser.add_argument("--look", choices=("clear_v5", "fl_v5"), help="Single look ID for file processing")
    parser.add_argument(
        "--mode",
        choices=("clear_v5", "fl_v5", "both", "triptych", "dual"),
        default="dual",
        help="Batch/multi-look mode (default: dual)",
    )
    parser.add_argument("--strength", type=float, default=1.0, help="Look strength in [0.0, 1.0] (default: 1.0)")
    parser.add_argument(
        "--allow-overwrite",
        action="store_true",
        help="Explicitly permit overwriting existing output files (still never overwrites input/RAW/frozen)",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON result to stdout")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    report: dict[str, Any] = {
        "real_camera_deployment": REAL_CAMERA_DEPLOYMENT,
        "camera_firmware_status": CAMERA_FIRMWARE_STATUS,
    }

    if args.verify_freeze:
        freeze = verify_freeze_integrity(args.repo_root, strict=True)
        report["freeze"] = {
            k: v for k, v in freeze.items() if k != "entries"
        }
        if not args.json:
            print(
                f"FREEZE VERIFIED: {freeze['verified_count']}/{freeze['expected_count']} "
                f"mod_files={len(freeze['mod_files_in_frozen'])} ok={freeze['ok']}"
            )

    if args.verify_xmp:
        xmp_res = verify_clear_v5_xmp(args.repo_root)
        report["clear_v5_xmp"] = xmp_res
        if not args.json:
            print(
                f"XMP VERIFIED: name={xmp_res['name']!r} size={xmp_res['encoded_size']}^3 "
                f"camera={xmp_res['camera_model_restriction']!r} profile={xmp_res['camera_profile']!r} "
                f"max_abs_err={xmp_res['max_abs_err']:.9f} sha256={xmp_res['xmp_sha256']}"
            )

    if args.input is not None:
        if args.output is None:
            parser.error("--input requires --output")
        engine = HOANGDualLookEngine(repo_root=args.repo_root, verify_on_init=True)
        if args.input.is_dir():
            res = engine.process_batch(
                args.input,
                args.output,
                mode=args.mode,
                strength=args.strength,
                allow_overwrite=args.allow_overwrite,
            )
        else:
            if args.mode == "triptych" and args.look is None:
                res = engine.render_triptych(
                    args.input,
                    args.output,
                    strength=args.strength,
                    allow_overwrite=args.allow_overwrite,
                )
            else:
                target_look = args.look or ("fl_v5" if args.mode == "fl_v5" else "clear_v5")
                res = engine.process_image(
                    args.input,
                    args.output,
                    target_look,
                    strength=args.strength,
                    allow_overwrite=args.allow_overwrite,
                )
        report["processing"] = res
        if not args.json:
            print(f"PROCESSED OK: {json.dumps(res, ensure_ascii=False)}")

    if not (args.verify_freeze or args.verify_xmp or args.input is not None):
        parser.error("Specify at least one action: --verify-freeze, --verify-xmp, or --input/--output")

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
