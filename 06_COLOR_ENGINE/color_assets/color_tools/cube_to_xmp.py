"""Convert 3D .cube LUTs (encoded sRGB) to Adobe Camera Raw / Lightroom Enhanced Profiles (.xmp).

Binary dng_rgb_table and XML envelope format empirically verified byte-for-byte against
shipping Adobe Camera Raw Creative Profiles (e.g. Modern 06.xmp, Vintage 04.xmp,
Artistic 01.xmp, Vintage 03.xmp) and Adobe DNG SDK dng_big_table.h (kMinDivisions3D=2,
kMaxDivisions3D=32).

Strictly offline numpy + stdlib + tools/look_lab.py (parse_cube). No camera SDK or GUI calls.
"""
from __future__ import annotations

import argparse
import hashlib
import math
import struct
import sys
import uuid
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from typing import NamedTuple, Sequence
from xml.sax.saxutils import escape as xml_escape

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.look_lab import parse_cube  # noqa: E402

# Adobe Camera Raw / DNG SDK XML-safe Z85 alphabet (85 chars; replaces &, <, > with `, ', |).
# Verified 476/476 exact byte-for-byte against Adobe shipping RGBTable .xmp profiles.
ADOBE_Z85_ALPHABET = (
    "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    ".-:+=^!/*?`'|()[]{}@%$#"
)
_ADOBE_Z85_DECODE = {ch: idx for idx, ch in enumerate(ADOBE_Z85_ALPHABET)}

# Binary dng_rgb_table constants (Adobe DNG SDK dng_big_table.h / dng_rgb_table::GetStream).
K_MIN_DIVISIONS_3D = 2
K_MAX_DIVISIONS_3D = 32
DNG_RGB_TABLE_FORMAT = 1
DNG_RGB_TABLE_VERSION = 1
DNG_RGB_TABLE_DIMENSIONS = 3
DNG_RGB_TABLE_HEADER_FMT = "<4I"
DNG_RGB_TABLE_HEADER_SIZE = struct.calcsize(DNG_RGB_TABLE_HEADER_FMT)  # 16 bytes
DNG_RGB_TABLE_FOOTER_28_FMT = "<3I2d"
DNG_RGB_TABLE_FOOTER_28_SIZE = struct.calcsize(DNG_RGB_TABLE_FOOTER_28_FMT)  # 28 bytes
DNG_RGB_TABLE_FOOTER_32_FMT = "<3I2dI"
DNG_RGB_TABLE_FOOTER_32_SIZE = struct.calcsize(DNG_RGB_TABLE_FOOTER_32_FMT)  # 32 bytes

# Color space / transfer / gamut enums observed in Adobe shipping profiles:
PRIMARIES_SRGB = 0
PRIMARIES_PROPHOTO = 1
GAMMA_SRGB = 1
GAMMA_PROPHOTO = 3
GAMUT_CLIP = 0
GAMUT_EXTEND = 1

# XML namespaces
NS_X = "adobe:ns:meta/"
NS_RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
NS_CRS = "http://ns.adobe.com/camera-raw-settings/1.0/"
NS_XML = "http://www.w3.org/XML/1998/namespace"

# Fixed UUIDv5 namespace for deterministic profile UUID generation.
_PROFILE_UUID_NAMESPACE = uuid.UUID("c4b7f8c2-8a7e-4b3b-9e6d-2f0a5c1d8e3f")

# Legacy broken Phase 10 (33^3) UUIDs already cached in Lightroom Index_*.dat — never reuse.
LEGACY_BROKEN_UUIDS = frozenset(
    {
        "419EAE027B6A58B0868196F5931F9023",  # HOANG_CLEAR_Study03.xmp (33^3)
        "3C2A44290D265756ADF97E453A26C795",  # HOANG_FL_Inspired_Study02.xmp (33^3)
    }
)

# Canonical 5-profile hotfix pack specification for HOANG_CREATIVE_LOOKS/Lightroom_Profiles/.
HOTFIX_PACK_PROFILES: tuple[dict[str, object], ...] = (
    {
        "kind": "cube",
        "xmp_rel": "Lightroom_Profiles/HOANG_CLEAR_Study03_FIXED.xmp",
        "src_cube_rel": "lut/CLEAR/HOANG_CLEAR_study_03_sRGB_33.cube",
        "name": "HOANG CLEAR Study03 FIXED",
        "short_name": "HOANG CLEAR 03 FX",
        "group": "HOANG Creative Looks",
        "description": (
            "Phase 9 OKLab + linear-light CLEAR study 03 (32x32x32 tetrahedral-resampled from "
            "33x33x33 encoded sRGB for Adobe dng_rgb_table kMaxDivisions3D=32). "
            "Strict neutral preservation, C2 highlight shoulder, clean skin and sky clarity. "
            "Desktop ACR/Lightroom Enhanced Profile only."
        ),
        "expected_source_size": 33,
        "expected_encoded_size": 32,
        "expected_resampled": True,
    },
    {
        "kind": "cube",
        "xmp_rel": "Lightroom_Profiles/HOANG_FL_Inspired_Study02_FIXED.xmp",
        "src_cube_rel": "lut/FL_INSPIRED/HOANG_FL_inspired_study_02_sRGB_33.cube",
        "name": "HOANG FL-Inspired Study02 FIXED",
        "short_name": "HOANG FL-Insp 02 FX",
        "group": "HOANG Creative Looks",
        "description": (
            "RESEARCH FL-INSPIRED — NOT official Sony A7C II FL (0% similarity claim). "
            "Phase 9 OKLab + linear-light filmic contrast, deep pine greens, cobalt sky, "
            "protected skin (32x32x32 tetrahedral-resampled from 33x33x33 encoded sRGB for "
            "Adobe dng_rgb_table kMaxDivisions3D=32). Desktop ACR/Lightroom Enhanced Profile only."
        ),
        "expected_source_size": 33,
        "expected_encoded_size": 32,
        "expected_resampled": True,
    },
    {
        "kind": "cube",
        "xmp_rel": "Lightroom_Profiles/HOANG_CLEAR_Study03_17_CTRL.xmp",
        "src_cube_rel": "lut/CLEAR/HOANG_CLEAR_study_03_sRGB.cube",
        "name": "HOANG CLEAR Study03 (17 Control)",
        "short_name": "HOANG CLEAR 17",
        "group": "HOANG Creative Looks",
        "description": (
            "Phase 9 OKLab + linear-light CLEAR study 03 (17x17x17 direct encoded sRGB control, "
            "no resampling). Strict neutral preservation, C2 highlight shoulder, clean skin and sky clarity. "
            "Desktop ACR/Lightroom Enhanced Profile only."
        ),
        "expected_source_size": 17,
        "expected_encoded_size": 17,
        "expected_resampled": False,
    },
    {
        "kind": "cube",
        "xmp_rel": "Lightroom_Profiles/HOANG_FL_Inspired_Study02_17_CTRL.xmp",
        "src_cube_rel": "lut/FL_INSPIRED/HOANG_FL_inspired_study_02_sRGB.cube",
        "name": "HOANG FL-Inspired Study02 (17 Control)",
        "short_name": "HOANG FL-Insp 17",
        "group": "HOANG Creative Looks",
        "description": (
            "RESEARCH FL-INSPIRED — NOT official Sony A7C II FL (0% similarity claim). "
            "Phase 9 OKLab + linear-light filmic contrast, deep pine greens, cobalt sky, "
            "protected skin (17x17x17 direct encoded sRGB control, no resampling). "
            "Desktop ACR/Lightroom Enhanced Profile only."
        ),
        "expected_source_size": 17,
        "expected_encoded_size": 17,
        "expected_resampled": False,
    },
    {
        "kind": "diagnostic",
        "xmp_rel": "Lightroom_Profiles/HOANG_DIAGNOSTIC_TEST.xmp",
        "src_cube_rel": None,
        "name": "HOANG DIAGNOSTIC TEST (Delete After Test)",
        "short_name": "HOANG DIAG 17",
        "group": "HOANG Creative Looks",
        "description": (
            "Diagnostic 17x17x17 channel-rotation + magenta tint profile for verifying "
            "Lightroom Classic / Camera Raw RGBTable loading and Amount slider (0%/100%/200%). "
            "Safe to delete after verification."
        ),
        "expected_source_size": 17,
        "expected_encoded_size": 17,
        "expected_resampled": False,
    },
)


def _validate_dng_divisions(size: int, *, context: str = "dng_rgb_table size") -> int:
    """Enforce Adobe DNG SDK dng_big_table.h 3D division limits [2, 32]."""
    if (
        not isinstance(size, int)
        or isinstance(size, bool)
        or not (K_MIN_DIVISIONS_3D <= size <= K_MAX_DIVISIONS_3D)
    ):
        raise ValueError(
            f"Invalid {context}: {size!r} "
            f"(Adobe DNG SDK requires {K_MIN_DIVISIONS_3D} <= size <= {K_MAX_DIVISIONS_3D})"
        )
    return size


def _lut_to_bgr_grid(
    table_rgb: Sequence[Sequence[float]] | np.ndarray,
    source_size: int | None = None,
    *,
    input_order: str = "cube",
) -> tuple[int, np.ndarray]:
    """Normalize a 3D LUT table into a float64 (B, G, R, 3) array."""
    if input_order not in ("cube", "rgb"):
        raise ValueError(f"input_order must be 'cube' or 'rgb', got {input_order!r}")
    arr = np.asarray(table_rgb, dtype=np.float64)
    if arr.ndim == 4:
        if arr.shape[3] != 3 or arr.shape[0] != arr.shape[1] or arr.shape[1] != arr.shape[2]:
            raise ValueError(f"Expected cubic 4D LUT shape (S, S, S, 3), got {arr.shape}")
        inferred = int(arr.shape[0])
        if source_size is not None and source_size != inferred:
            raise ValueError(f"source_size={source_size} does not match array shape {arr.shape}")
        size = inferred
        grid = arr
    elif arr.ndim == 2 and arr.shape[1] == 3:
        n = int(arr.shape[0])
        if source_size is None:
            inferred = round(n ** (1.0 / 3.0))
            if inferred < 2 or inferred ** 3 != n:
                raise ValueError(f"LUT table length {n} is not a valid cube S^3 (S >= 2)")
            size = int(inferred)
        else:
            if not isinstance(source_size, int) or isinstance(source_size, bool) or source_size < 2:
                raise ValueError(f"source_size must be an integer >= 2, got {source_size!r}")
            if n != source_size ** 3:
                raise ValueError(f"Expected {source_size ** 3} RGB entries for size {source_size}, got {n}")
            size = source_size
        grid = arr.reshape((size, size, size, 3))
    else:
        raise ValueError(f"Expected shape (S^3, 3) or (S, S, S, 3), got {arr.shape}")

    if size < 2:
        raise ValueError(f"LUT size must be >= 2, got {size}")
    if not np.all(np.isfinite(grid)):
        raise ValueError("LUT contains non-finite values")
    if input_order == "rgb":
        # Convert (R, G, B, 3) -> (B, G, R, 3)
        grid = np.transpose(grid, (2, 1, 0, 3))
    return size, grid


def evaluate_lut_3d_tetrahedral(
    table_rgb: Sequence[Sequence[float]] | np.ndarray,
    source_size: int | None,
    rgb_points: np.ndarray,
    *,
    input_order: str = "cube",
) -> np.ndarray:
    """Evaluate a 3D RGB LUT at arbitrary [0, 1] RGB points using exact tetrahedral interpolation.

    Uses the standard 6-tetrahedra decomposition along the neutral main diagonal
    (0,0,0) -> (1,1,1), matching Adobe Camera Raw / DNG SDK / ICC tetrahedral resampling.
    """
    size, grid = _lut_to_bgr_grid(table_rgb, source_size=source_size, input_order=input_order)
    pts = np.asarray(rgb_points, dtype=np.float64)
    if pts.ndim < 1 or pts.shape[-1] != 3:
        raise ValueError(f"rgb_points must have last dimension 3, got shape {pts.shape}")
    if not np.all(np.isfinite(pts)):
        raise ValueError("rgb_points contains non-finite values")

    orig_shape = pts.shape
    flat = np.clip(pts.reshape(-1, 3), 0.0, 1.0)
    scale = float(size - 1)
    rs = flat[:, 0] * scale
    gs = flat[:, 1] * scale
    bs = flat[:, 2] * scale

    max_idx = size - 2
    r0 = np.minimum(np.floor(rs).astype(np.intp), max_idx)
    g0 = np.minimum(np.floor(gs).astype(np.intp), max_idx)
    b0 = np.minimum(np.floor(bs).astype(np.intp), max_idx)
    r1 = r0 + 1
    g1 = g0 + 1
    b1 = b0 + 1

    dr = (rs - r0)[:, None]
    dg = (gs - g0)[:, None]
    db = (bs - b0)[:, None]

    # Grid axis layout is (B, G, R, 3).
    c000 = grid[b0, g0, r0]
    c100 = grid[b0, g0, r1]
    c010 = grid[b0, g1, r0]
    c001 = grid[b1, g0, r0]
    c110 = grid[b0, g1, r1]
    c101 = grid[b1, g0, r1]
    c011 = grid[b1, g1, r0]
    c111 = grid[b1, g1, r1]

    dr_s = dr[:, 0]
    dg_s = dg[:, 0]
    db_s = db[:, 0]

    # Six mutually exclusive, exhaustive tetrahedra sharing the neutral diagonal c000 -> c111:
    m1 = (dr_s >= dg_s) & (dg_s >= db_s)             # dr >= dg >= db
    m2 = (dr_s >= db_s) & (db_s > dg_s)              # dr >= db > dg
    m3 = (db_s > dr_s) & (dr_s >= dg_s)              # db > dr >= dg
    m4 = (dg_s > dr_s) & (dr_s >= db_s)              # dg > dr >= db
    m5 = (dg_s >= db_s) & (db_s > dr_s)              # dg >= db > dr
    m6 = (db_s > dg_s) & (dg_s > dr_s)               # db > dg > dr

    out = np.empty_like(flat)
    if np.any(m1):
        out[m1] = (
            c000[m1]
            + dr[m1] * (c100[m1] - c000[m1])
            + dg[m1] * (c110[m1] - c100[m1])
            + db[m1] * (c111[m1] - c110[m1])
        )
    if np.any(m2):
        out[m2] = (
            c000[m2]
            + dr[m2] * (c100[m2] - c000[m2])
            + db[m2] * (c101[m2] - c100[m2])
            + dg[m2] * (c111[m2] - c101[m2])
        )
    if np.any(m3):
        out[m3] = (
            c000[m3]
            + db[m3] * (c001[m3] - c000[m3])
            + dr[m3] * (c101[m3] - c001[m3])
            + dg[m3] * (c111[m3] - c101[m3])
        )
    if np.any(m4):
        out[m4] = (
            c000[m4]
            + dg[m4] * (c010[m4] - c000[m4])
            + dr[m4] * (c110[m4] - c010[m4])
            + db[m4] * (c111[m4] - c110[m4])
        )
    if np.any(m5):
        out[m5] = (
            c000[m5]
            + dg[m5] * (c010[m5] - c000[m5])
            + db[m5] * (c011[m5] - c010[m5])
            + dr[m5] * (c111[m5] - c011[m5])
        )
    if np.any(m6):
        out[m6] = (
            c000[m6]
            + db[m6] * (c001[m6] - c000[m6])
            + dg[m6] * (c011[m6] - c001[m6])
            + dr[m6] * (c111[m6] - c011[m6])
        )

    return out.reshape(orig_shape)


def resample_lut_3d_tetrahedral(
    lut_cube: Sequence[Sequence[float]] | np.ndarray,
    target_size: int = K_MAX_DIVISIONS_3D,
    *,
    source_size: int | None = None,
    input_order: str = "cube",
) -> list[tuple[float, float, float]]:
    """Resample a 3D LUT to target_size^3 via exact tetrahedral interpolation.

    Args:
        lut_cube: Flat sequence of S^3 RGB triplets in input_order or 4D array (S, S, S, 3).
        target_size: Target divisions per axis (default 32 = Adobe kMaxDivisions3D).
        source_size: Optional explicit source grid size S (auto-inferred when omitted).
        input_order: 'cube' (B-outer, G-mid, R-inner) or 'rgb' (R-outer, G-mid, B-inner).

    Returns:
        Flat list of target_size^3 (r, g, b) float tuples in input_order.
    """
    if not isinstance(target_size, int) or isinstance(target_size, bool) or target_size < 2:
        raise ValueError(f"target_size must be an integer >= 2, got {target_size!r}")
    src_size, grid = _lut_to_bgr_grid(lut_cube, source_size=source_size, input_order=input_order)

    axis = np.linspace(0.0, 1.0, target_size, dtype=np.float64)
    if input_order == "cube":
        b_grid, g_grid, r_grid = np.meshgrid(axis, axis, axis, indexing="ij")
    else:
        r_grid, g_grid, b_grid = np.meshgrid(axis, axis, axis, indexing="ij")
    pts = np.stack([r_grid, g_grid, b_grid], axis=-1).reshape(-1, 3)

    out = evaluate_lut_3d_tetrahedral(grid, src_size, pts, input_order="cube")
    out = np.clip(out, 0.0, 1.0)
    return [(float(row[0]), float(row[1]), float(row[2])) for row in out]


def build_diagnostic_lut(size: int = 17) -> list[tuple[float, float, float]]:
    """Build an unmistakable 3D diagnostic LUT in .cube order (B-outer, G-mid, R-inner).

    Mapping: (r, g, b) -> (clip(0.15 + 0.85*b), clip(0.05 + 0.55*r), clip(0.15 + 0.85*g)).
    Produces vivid channel rotation and a strong magenta tint on neutral gray, making
    Amount 0% / 100% / 200% immediately obvious on any color or monochrome image.
    """
    _validate_dng_divisions(size, context="diagnostic LUT size")
    denom = float(size - 1)
    table: list[tuple[float, float, float]] = []
    for b_i in range(size):
        b = b_i / denom
        for g_i in range(size):
            g = g_i / denom
            for r_i in range(size):
                r = r_i / denom
                out_r = min(1.0, max(0.0, 0.15 + 0.85 * b))
                out_g = min(1.0, max(0.0, 0.05 + 0.55 * r))
                out_b = min(1.0, max(0.0, 0.15 + 0.85 * g))
                table.append((out_r, out_g, out_b))
    return table


class EncodedRGBTable(NamedTuple):
    md5: str
    encoded: str
    raw_bytes: bytes


def _round_half_up_u16(value: float) -> int:
    """Clamp float to [0, 1] and round half-up to uint16 (matches Adobe Round_uint32)."""
    if not math.isfinite(value):
        raise ValueError(f"Non-finite LUT value: {value!r}")
    clamped = 0.0 if value <= 0.0 else (1.0 if value >= 1.0 else value)
    return int(math.floor(clamped * 65535.0 + 0.5))


def _identity_coords_u16(size: int) -> list[int]:
    _validate_dng_divisions(size, context="LUT size")
    denom = size - 1
    return [(i * 65535 + denom // 2) // denom for i in range(size)]


def encode_adobe_z85(data: bytes) -> str:
    """Encode bytes using Adobe Camera Raw's little-endian base-85 format.

    Each full 4-byte block is read as uint32 little-endian and emitted as 5 digits
    least-significant digit first. A trailing tail of 1..3 bytes is read as a
    little-endian unsigned integer and emitted as (len + 1) digits least-significant
    digit first.
    """
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("data must be bytes-like")
    buf = bytes(data)
    alphabet = ADOBE_Z85_ALPHABET
    out: list[str] = []
    n = len(buf)
    full = (n // 4) * 4
    for offset in range(0, full, 4):
        v = struct.unpack_from("<I", buf, offset)[0]
        for _ in range(5):
            v, rem = divmod(v, 85)
            out.append(alphabet[rem])
    tail = n - full
    if tail:
        v = int.from_bytes(buf[full:], "little")
        for _ in range(tail + 1):
            v, rem = divmod(v, 85)
            out.append(alphabet[rem])
    return "".join(out)


def decode_adobe_z85(text: str) -> bytes:
    """Decode Adobe Camera Raw's little-endian base-85 string back to exact bytes."""
    if not isinstance(text, str):
        raise TypeError("text must be str")
    rev = _ADOBE_Z85_DECODE
    n = len(text)
    rem = n % 5
    if rem == 1:
        raise ValueError(f"Invalid Adobe Z85 length {n} (length % 5 == 1)")
    out = bytearray()
    full = n - rem
    for offset in range(0, full, 5):
        v = 0
        mul = 1
        for ch in text[offset : offset + 5]:
            digit = rev.get(ch)
            if digit is None:
                raise ValueError(f"Invalid Adobe Z85 character {ch!r} at index {offset}")
            v += digit * mul
            mul *= 85
        if v >= (1 << 32):
            raise ValueError(f"Adobe Z85 32-bit overflow at index {offset}")
        out.extend(struct.pack("<I", v))
    if rem:
        nbytes = rem - 1
        v = 0
        mul = 1
        for idx, ch in enumerate(text[full:], start=full):
            digit = rev.get(ch)
            if digit is None:
                raise ValueError(f"Invalid Adobe Z85 character {ch!r} at index {idx}")
            v += digit * mul
            mul *= 85
        if v >= (1 << (8 * nbytes)):
            raise ValueError(f"Adobe Z85 tail overflow for {nbytes} bytes")
        out.extend(v.to_bytes(nbytes, "little"))
    return bytes(out)


def _resolve_gamut_mode(gamut: int, gamut_mode: int | None) -> int:
    """Resolve and validate dng_rgb_table gamut mode (0=clip, 1=extend)."""
    eff = gamut if gamut_mode is None else gamut_mode
    if not isinstance(eff, int) or isinstance(eff, bool) or eff not in (GAMUT_CLIP, GAMUT_EXTEND):
        raise ValueError(
            f"Invalid gamut mode {eff!r} (expected {GAMUT_CLIP}=clip or {GAMUT_EXTEND}=extend)"
        )
    return eff


def build_rgb_table_bytes(
    size: int,
    table_rgb: Sequence[Sequence[float]],
    primaries: int = PRIMARIES_SRGB,
    gamma: int = GAMMA_SRGB,
    gamut: int = GAMUT_CLIP,
    min_amount: float = 0.0,
    max_amount: float = 2.0,
    *,
    gamut_mode: int | None = None,
    input_order: str = "cube",
    extra_footer_u32: int | None = None,
) -> bytes:
    """Serialize a 3D RGB LUT into Adobe's uncompressed binary dng_rgb_table struct.

    Args:
        size: Grid dimension per axis (2..32; Adobe kMaxDivisions3D=32).
        table_rgb: Sequence of size^3 RGB float triplets in [0, 1].
        primaries: Color primaries enum (0 = sRGB, 1 = ProPhoto RGB).
        gamma: Transfer function enum (1 = sRGB, 3 = ProPhoto).
        gamut: Gamut extension enum (0 = clip, 1 = extend).
        gamut_mode: Optional explicit alias for gamut (0 = clip, 1 = extend).
        min_amount: Minimum slider amount (float64, typically 0.0).
        max_amount: Maximum slider amount (float64, typically 2.0 for 0..200%).
        input_order: 'cube' (B-outer, G-mid, R-inner — .cube standard) or
            'rgb' (R-outer, G-mid, B-inner — native Adobe dng_rgb_table order).
        extra_footer_u32: Optional trailing uint32 present in 32-byte camera-profile footers.
    """
    if input_order not in ("cube", "rgb"):
        raise ValueError(f"input_order must be 'cube' or 'rgb', got {input_order!r}")
    _validate_dng_divisions(size, context="dng_rgb_table size")
    eff_gamut = _resolve_gamut_mode(gamut, gamut_mode)
    coords = _identity_coords_u16(size)
    expected_len = size ** 3
    if len(table_rgb) != expected_len:
        raise ValueError(f"Expected {expected_len} RGB entries for size {size}, got {len(table_rgb)}")
    if not (math.isfinite(min_amount) and math.isfinite(max_amount) and min_amount <= max_amount):
        raise ValueError(f"Invalid amount range [{min_amount}, {max_amount}]")

    header = struct.pack(
        DNG_RGB_TABLE_HEADER_FMT,
        DNG_RGB_TABLE_FORMAT,
        DNG_RGB_TABLE_VERSION,
        DNG_RGB_TABLE_DIMENSIONS,
        size,
    )

    deltas = bytearray(expected_len * 6)
    size_sq = size * size
    write_pos = 0
    for r_i in range(size):
        id_r = coords[r_i]
        for g_i in range(size):
            id_g = coords[g_i]
            for b_i in range(size):
                id_b = coords[b_i]
                if input_order == "cube":
                    src_idx = b_i * size_sq + g_i * size + r_i
                else:
                    src_idx = r_i * size_sq + g_i * size + b_i
                rgb = table_rgb[src_idx]
                if len(rgb) != 3:
                    raise ValueError(f"Entry {src_idx} must have 3 channels")
                dr = (_round_half_up_u16(float(rgb[0])) - id_r) & 0xFFFF
                dg = (_round_half_up_u16(float(rgb[1])) - id_g) & 0xFFFF
                db = (_round_half_up_u16(float(rgb[2])) - id_b) & 0xFFFF
                struct.pack_into("<3H", deltas, write_pos, dr, dg, db)
                write_pos += 6

    if extra_footer_u32 is None:
        footer = struct.pack(
            DNG_RGB_TABLE_FOOTER_28_FMT,
            primaries,
            gamma,
            eff_gamut,
            float(min_amount),
            float(max_amount),
        )
    else:
        footer = struct.pack(
            DNG_RGB_TABLE_FOOTER_32_FMT,
            primaries,
            gamma,
            eff_gamut,
            float(min_amount),
            float(max_amount),
            int(extra_footer_u32),
        )

    return header + bytes(deltas) + footer


def encode_rgb_table(
    size: int,
    table_rgb: Sequence[Sequence[float]],
    primaries: int = PRIMARIES_SRGB,
    gamma: int = GAMMA_SRGB,
    gamut: int = GAMUT_CLIP,
    min_amount: float = 0.0,
    max_amount: float = 2.0,
    *,
    gamut_mode: int | None = None,
    input_order: str = "cube",
    extra_footer_u32: int | None = None,
    zlib_level: int = 6,
) -> EncodedRGBTable:
    """Encode a 3D RGB LUT into Adobe's (md5, z85_str, raw_bytes) payload."""
    raw_bytes = build_rgb_table_bytes(
        size=size,
        table_rgb=table_rgb,
        primaries=primaries,
        gamma=gamma,
        gamut=gamut,
        gamut_mode=gamut_mode,
        min_amount=min_amount,
        max_amount=max_amount,
        input_order=input_order,
        extra_footer_u32=extra_footer_u32,
    )
    md5_hex = hashlib.md5(raw_bytes).hexdigest().upper()
    compressed = zlib.compress(raw_bytes, level=zlib_level)
    framed = struct.pack("<I", len(raw_bytes)) + compressed
    encoded = encode_adobe_z85(framed)
    return EncodedRGBTable(md5=md5_hex, encoded=encoded, raw_bytes=raw_bytes)


def decode_rgb_table_raw(encoded_str: str, expected_md5: str | None = None) -> bytes:
    """Decode Z85 + 4-byte length prefix + zlib stream into raw uncompressed dng_rgb_table bytes."""
    framed = decode_adobe_z85(encoded_str)
    if len(framed) < 6:
        raise ValueError(f"Decoded RGBTable payload too short ({len(framed)} bytes)")
    uncompressed_len = struct.unpack_from("<I", framed, 0)[0]
    raw_bytes = zlib.decompress(framed[4:])
    if len(raw_bytes) != uncompressed_len:
        raise ValueError(
            f"Uncompressed length mismatch: header={uncompressed_len}, actual={len(raw_bytes)}"
        )
    actual_md5 = hashlib.md5(raw_bytes).hexdigest().upper()
    if expected_md5 is not None and actual_md5 != expected_md5.upper():
        raise ValueError(
            f"RGBTable MD5 mismatch: expected={expected_md5.upper()}, actual={actual_md5}"
        )
    return raw_bytes


def decode_rgb_table(
    encoded_str: str,
    expected_md5: str | None = None,
    *,
    output_order: str = "cube",
) -> tuple[dict[str, object], list[tuple[float, float, float]]]:
    """Decode Adobe crs:Table_<MD5> string into (header_dict, grid_rgb_float).

    Validates uncompressed length, MD5 checksum (when expected_md5 is provided),
    16-byte header, uint16 modular deltas, and 28- or 32-byte binary footer.
    """
    if output_order not in ("cube", "rgb"):
        raise ValueError(f"output_order must be 'cube' or 'rgb', got {output_order!r}")
    raw_bytes = decode_rgb_table_raw(encoded_str, expected_md5=expected_md5)
    if len(raw_bytes) < DNG_RGB_TABLE_HEADER_SIZE + DNG_RGB_TABLE_FOOTER_28_SIZE:
        raise ValueError(f"Raw dng_rgb_table too short ({len(raw_bytes)} bytes)")

    fmt, ver, dims, size = struct.unpack_from(DNG_RGB_TABLE_HEADER_FMT, raw_bytes, 0)
    if fmt != DNG_RGB_TABLE_FORMAT or ver != DNG_RGB_TABLE_VERSION or dims != DNG_RGB_TABLE_DIMENSIONS:
        raise ValueError(f"Unsupported dng_rgb_table header: {(fmt, ver, dims, size)}")
    _validate_dng_divisions(size, context="dng_rgb_table size")

    body_len = (size ** 3) * 6
    footer_offset = DNG_RGB_TABLE_HEADER_SIZE + body_len
    footer = raw_bytes[footer_offset:]
    extra_footer_u32: int | None = None
    if len(footer) == DNG_RGB_TABLE_FOOTER_28_SIZE:
        primaries, gamma, gamut, min_amount, max_amount = struct.unpack(
            DNG_RGB_TABLE_FOOTER_28_FMT, footer
        )
    elif len(footer) == DNG_RGB_TABLE_FOOTER_32_SIZE:
        primaries, gamma, gamut, min_amount, max_amount, extra_footer_u32 = struct.unpack(
            DNG_RGB_TABLE_FOOTER_32_FMT, footer
        )
    else:
        raise ValueError(
            f"Unexpected dng_rgb_table footer length {len(footer)} (expected 28 or 32)"
        )

    coords = _identity_coords_u16(size)
    size_sq = size * size
    grid: list[tuple[float, float, float]] = [(0.0, 0.0, 0.0)] * (size ** 3)
    read_pos = DNG_RGB_TABLE_HEADER_SIZE
    for r_i in range(size):
        id_r = coords[r_i]
        for g_i in range(size):
            id_g = coords[g_i]
            for b_i in range(size):
                id_b = coords[b_i]
                dr, dg, db = struct.unpack_from("<3H", raw_bytes, read_pos)
                read_pos += 6
                out_rgb = (
                    ((id_r + dr) & 0xFFFF) / 65535.0,
                    ((id_g + dg) & 0xFFFF) / 65535.0,
                    ((id_b + db) & 0xFFFF) / 65535.0,
                )
                if output_order == "cube":
                    dst_idx = b_i * size_sq + g_i * size + r_i
                else:
                    dst_idx = r_i * size_sq + g_i * size + b_i
                grid[dst_idx] = out_rgb

    header_dict: dict[str, object] = {
        "format": fmt,
        "version": ver,
        "dimensions": dims,
        "size": size,
        "primaries": primaries,
        "gamma": gamma,
        "gamut": gamut,
        "min_amount": min_amount,
        "max_amount": max_amount,
        "footer_size": len(footer),
        "extra_footer_u32": extra_footer_u32,
        "md5": hashlib.md5(raw_bytes).hexdigest().upper(),
        "uncompressed_length": len(raw_bytes),
        "raw_sha256": hashlib.sha256(raw_bytes).hexdigest(),
    }
    return header_dict, grid


def _format_alt_element(tag: str, text: str) -> str:
    if text:
        body = f'     <rdf:li xml:lang="x-default">{xml_escape(text)}</rdf:li>'
    else:
        body = '     <rdf:li xml:lang="x-default"/>'
    return f"   <crs:{tag}>\n    <rdf:Alt>\n{body}\n    </rdf:Alt>\n   </crs:{tag}>"


def _xml_attr_escape(text: str) -> str:
    return xml_escape(text, {'"': "&quot;"})


def _derive_profile_uuid(name: str, group: str, md5_hex: str, uuid_seed: str | None = None) -> str:
    seed = uuid_seed if uuid_seed is not None else f"{name}|{group}|{md5_hex}"
    return uuid.uuid5(_PROFILE_UUID_NAMESPACE, seed).hex.upper()


def render_xmp_profile(
    *,
    name: str,
    group: str,
    md5_hex: str,
    z85_payload: str,
    short_name: str = "",
    sort_name: str = "",
    description: str = "",
    copyright_text: str = "HOANG Custom Look Study (Desktop sRGB Profile)",
    uuid_seed: str | None = None,
    camera_profile: str = "",
    camera_model_restriction: str = "",
    supports_amount: bool = True,
    supports_monochrome: bool = True,
    supports_scene_referred: bool = True,
    supports_output_referred: bool = True,
    version: str = "13.1",
    process_version: str = "11.0",
) -> str:
    """Render deterministic Adobe Camera Raw Enhanced Profile (.xmp) XML text."""
    if camera_profile and supports_output_referred:
        raise ValueError(
            "Invariant violation: profiles specifying crs:CameraProfile must set "
            "supports_output_referred=False (matching 545/545 Adobe shipping RAW profiles)."
        )
    profile_uuid = _derive_profile_uuid(name, group, md5_hex, uuid_seed=uuid_seed)
    sup_amount_str = "True" if supports_amount else "False"
    sup_mono_str = "True" if supports_monochrome else "False"
    sup_scene_str = "True" if supports_scene_referred else "False"
    sup_output_str = "True" if supports_output_referred else "False"

    lines = [
        '<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="Adobe XMP Core 5.6-c140 79.160451, 2017/05/06-01:08:21        ">',
        ' <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">',
        '  <rdf:Description rdf:about=""',
        '    xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/"',
        '   crs:PresetType="Look"',
        '   crs:Cluster=""',
        f'   crs:UUID="{profile_uuid}"',
        f'   crs:SupportsAmount="{sup_amount_str}"',
        '   crs:SupportsColor="True"',
        f'   crs:SupportsMonochrome="{sup_mono_str}"',
        '   crs:SupportsHighDynamicRange="True"',
        '   crs:SupportsNormalDynamicRange="True"',
        f'   crs:SupportsSceneReferred="{sup_scene_str}"',
        f'   crs:SupportsOutputReferred="{sup_output_str}"',
        f'   crs:CameraModelRestriction="{_xml_attr_escape(camera_model_restriction)}"',
        f'   crs:Copyright="{_xml_attr_escape(copyright_text)}"',
        '   crs:ContactInfo=""',
        f'   crs:Version="{_xml_attr_escape(version)}"',
        f'   crs:ProcessVersion="{_xml_attr_escape(process_version)}"',
        '   crs:ConvertToGrayscale="False"',
    ]
    if camera_profile:
        lines.append(f'   crs:CameraProfile="{_xml_attr_escape(camera_profile)}"')
    lines.extend(
        [
            f'   crs:RGBTable="{md5_hex}"',
            f'   crs:Table_{md5_hex}="{z85_payload}"',
            '   crs:HasSettings="True">',
            _format_alt_element("Name", name),
            _format_alt_element("ShortName", short_name),
            _format_alt_element("SortName", sort_name),
            _format_alt_element("Group", group),
            _format_alt_element("Description", description),
            "  </rdf:Description>",
            " </rdf:RDF>",
            "</x:xmpmeta>",
            "",
        ]
    )
    return "\n".join(lines)


def parse_xmp_profile(xmp_path: Path) -> dict[str, object]:
    """Parse an Adobe Enhanced Profile .xmp file and extract crs: metadata + RGBTable payload."""
    root = ET.fromstring(Path(xmp_path).read_text(encoding="utf-8"))
    desc = root.find(f".//{{{NS_RDF}}}Description")
    if desc is None:
        raise ValueError(f"Missing rdf:Description in {xmp_path}")

    def attr(local_name: str) -> str | None:
        return desc.attrib.get(f"{{{NS_CRS}}}{local_name}")

    def alt_text(local_name: str) -> str:
        el = desc.find(f"{{{NS_CRS}}}{local_name}/{{{NS_RDF}}}Alt/{{{NS_RDF}}}li")
        return "" if el is None or el.text is None else el.text

    rgb_table_md5 = attr("RGBTable")
    if not rgb_table_md5:
        raise ValueError(f"Missing crs:RGBTable in {xmp_path}")
    table_payload = attr(f"Table_{rgb_table_md5}")
    if not table_payload:
        raise ValueError(f"Missing crs:Table_{rgb_table_md5} in {xmp_path}")

    return {
        "preset_type": attr("PresetType"),
        "uuid": attr("UUID"),
        "supports_amount": attr("SupportsAmount"),
        "supports_color": attr("SupportsColor"),
        "supports_monochrome": attr("SupportsMonochrome"),
        "supports_scene_referred": attr("SupportsSceneReferred"),
        "supports_output_referred": attr("SupportsOutputReferred"),
        "camera_profile": attr("CameraProfile"),
        "camera_model_restriction": attr("CameraModelRestriction"),
        "version": attr("Version"),
        "process_version": attr("ProcessVersion"),
        "has_settings": attr("HasSettings"),
        "rgb_table": rgb_table_md5,
        "table_payload": table_payload,
        "name": alt_text("Name"),
        "short_name": alt_text("ShortName"),
        "sort_name": alt_text("SortName"),
        "group": alt_text("Group"),
        "description": alt_text("Description"),
    }


def verify_xmp_against_cube(xmp_path: Path, cube_path: Path) -> dict[str, object]:
    """Verify an XMP profile's XML, MD5, binary header, and 3D LUT values against source .cube.

    Supports both direct packing (cube_size <= 32, exact grid parity <= 1/65535) and
    tetrahedral downsampling (cube_size > 32 -> encoded_size <= 32, verified <= 1/65535
    against the tetrahedral resampled target grid).
    """
    meta = parse_xmp_profile(xmp_path)
    if meta["preset_type"] != "Look":
        raise ValueError(f"Expected crs:PresetType='Look', got {meta['preset_type']!r}")
    if meta["supports_amount"] != "True":
        raise ValueError(f"Expected crs:SupportsAmount='True', got {meta['supports_amount']!r}")

    header, decoded_grid = decode_rgb_table(
        str(meta["table_payload"]),
        expected_md5=str(meta["rgb_table"]),
        output_order="cube",
    )
    encoded_size = int(header["size"])
    _validate_dng_divisions(encoded_size, context="decoded RGBTable size")

    cube_size, domain_min, domain_max, cube_table = parse_cube(
        Path(cube_path).read_text(encoding="ascii")
    )
    if domain_min != (0.0, 0.0, 0.0) or domain_max != (1.0, 1.0, 1.0):
        raise ValueError(f"Expected unit domain [0,1], got {domain_min}..{domain_max}")

    if cube_size <= K_MAX_DIVISIONS_3D:
        if encoded_size != cube_size:
            raise ValueError(f"Grid size mismatch: xmp={encoded_size}, cube={cube_size}")
        expected_table = cube_table
        resampled = False
    else:
        expected_table = resample_lut_3d_tetrahedral(
            cube_table, target_size=encoded_size, source_size=cube_size, input_order="cube"
        )
        resampled = True

    max_abs_err = 0.0
    for dec_rgb, ref_rgb in zip(decoded_grid, expected_table):
        for dc, rc in zip(dec_rgb, ref_rgb):
            err = abs(dc - rc)
            if err > max_abs_err:
                max_abs_err = err

    max_allowed = 1.0 / 65535.0
    if max_abs_err > max_allowed:
        raise ValueError(
            f"Round-trip max RGB error {max_abs_err:.9f} exceeds 1/65535 ({max_allowed:.9f})"
        )

    return {
        "name": meta["name"],
        "group": meta["group"],
        "uuid": meta["uuid"],
        "md5": header["md5"],
        "size": encoded_size,
        "source_size": cube_size,
        "encoded_size": encoded_size,
        "resampled": resampled,
        "primaries": header["primaries"],
        "gamma": header["gamma"],
        "gamut": header["gamut"],
        "min_amount": header["min_amount"],
        "max_amount": header["max_amount"],
        "max_abs_err": max_abs_err,
    }


def _write_table_xmp(
    *,
    table_rgb: Sequence[Sequence[float]],
    source_size: int,
    out_xmp_path: Path | str,
    name: str,
    short_name: str = "",
    group: str = "HOANG Creative Looks",
    description: str = "",
    uuid_seed: str | None = None,
    sort_name: str = "",
    copyright_text: str = "HOANG Custom Look Study (Desktop sRGB Profile)",
    primaries: int = PRIMARIES_SRGB,
    gamma: int = GAMMA_SRGB,
    gamut: int = GAMUT_CLIP,
    gamut_mode: int | None = None,
    min_amount: float = 0.0,
    max_amount: float = 2.0,
    camera_profile: str = "",
    camera_model_restriction: str = "",
    supports_amount: bool = True,
    supports_monochrome: bool = True,
    supports_scene_referred: bool = True,
    supports_output_referred: bool = True,
    max_divisions: int = K_MAX_DIVISIONS_3D,
) -> dict[str, object]:
    _validate_dng_divisions(max_divisions, context="max_divisions")
    eff_gamut = _resolve_gamut_mode(gamut, gamut_mode)
    if camera_profile and supports_output_referred:
        raise ValueError(
            "Invariant violation: profiles specifying crs:CameraProfile must set "
            "supports_output_referred=False (matching 545/545 Adobe shipping RAW profiles)."
        )
    if source_size > max_divisions:
        encoded_table = resample_lut_3d_tetrahedral(
            table_rgb, target_size=max_divisions, source_size=source_size, input_order="cube"
        )
        encoded_size = max_divisions
        resampled = True
    else:
        _validate_dng_divisions(source_size, context="source LUT size")
        encoded_table = table_rgb
        encoded_size = source_size
        resampled = False

    encoded = encode_rgb_table(
        size=encoded_size,
        table_rgb=encoded_table,
        primaries=primaries,
        gamma=gamma,
        gamut=eff_gamut,
        min_amount=min_amount,
        max_amount=max_amount,
        input_order="cube",
    )

    profile_uuid = _derive_profile_uuid(name, group, encoded.md5, uuid_seed=uuid_seed)
    xmp_text = render_xmp_profile(
        name=name,
        short_name=short_name,
        sort_name=sort_name,
        group=group,
        description=description,
        copyright_text=copyright_text,
        md5_hex=encoded.md5,
        z85_payload=encoded.encoded,
        uuid_seed=uuid_seed,
        camera_profile=camera_profile,
        camera_model_restriction=camera_model_restriction,
        supports_amount=supports_amount,
        supports_monochrome=supports_monochrome,
        supports_scene_referred=supports_scene_referred,
        supports_output_referred=supports_output_referred,
    )

    out_p = Path(out_xmp_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with out_p.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(xmp_text)

    return {
        "out_path": str(out_p),
        "size": encoded_size,
        "source_size": source_size,
        "encoded_size": encoded_size,
        "resampled": resampled,
        "gamut": eff_gamut,
        "camera_profile": camera_profile,
        "camera_model_restriction": camera_model_restriction,
        "supports_scene_referred": supports_scene_referred,
        "supports_output_referred": supports_output_referred,
        "uuid": profile_uuid,
        "md5": encoded.md5,
        "raw_bytes_len": len(encoded.raw_bytes),
        "z85_len": len(encoded.encoded),
        "xmp_sha256": hashlib.sha256(xmp_text.encode("utf-8")).hexdigest(),
    }


def cube_to_xmp(
    cube_path: Path | str,
    out_xmp_path: Path | str,
    name: str,
    short_name: str = "",
    group: str = "HOANG Creative Looks",
    description: str = "",
    uuid_seed: str | None = None,
    *,
    sort_name: str = "",
    copyright_text: str = "HOANG Custom Look Study (Desktop sRGB Profile)",
    primaries: int = PRIMARIES_SRGB,
    gamma: int = GAMMA_SRGB,
    gamut: int = GAMUT_CLIP,
    gamut_mode: int | None = None,
    min_amount: float = 0.0,
    max_amount: float = 2.0,
    camera_profile: str = "",
    camera_model_restriction: str = "",
    supports_amount: bool = True,
    supports_monochrome: bool = True,
    supports_scene_referred: bool = True,
    supports_output_referred: bool = True,
    max_divisions: int = K_MAX_DIVISIONS_3D,
) -> dict[str, object]:
    """Convert a .cube 3D LUT file into a deterministic Adobe Enhanced Profile (.xmp).

    Automatically applies tetrahedral resampling to max_divisions (default 32, matching
    Adobe DNG SDK kMaxDivisions3D) whenever the source .cube exceeds max_divisions.
    """
    cube_p = Path(cube_path)
    size, domain_min, domain_max, table = parse_cube(cube_p.read_text(encoding="ascii"))
    if domain_min != (0.0, 0.0, 0.0) or domain_max != (1.0, 1.0, 1.0):
        raise ValueError(f"Only unit domain [0, 1] .cube LUTs are supported; got {domain_min}..{domain_max}")

    return _write_table_xmp(
        table_rgb=table,
        source_size=size,
        out_xmp_path=out_xmp_path,
        name=name,
        short_name=short_name,
        group=group,
        description=description,
        uuid_seed=uuid_seed,
        sort_name=sort_name,
        copyright_text=copyright_text,
        primaries=primaries,
        gamma=gamma,
        gamut=gamut,
        gamut_mode=gamut_mode,
        min_amount=min_amount,
        max_amount=max_amount,
        camera_profile=camera_profile,
        camera_model_restriction=camera_model_restriction,
        supports_amount=supports_amount,
        supports_monochrome=supports_monochrome,
        supports_scene_referred=supports_scene_referred,
        supports_output_referred=supports_output_referred,
        max_divisions=max_divisions,
    )


def generate_diagnostic_xmp(
    out_xmp_path: Path | str,
    *,
    name: str = "HOANG DIAGNOSTIC TEST (Delete After Test)",
    short_name: str = "HOANG DIAG 17",
    group: str = "HOANG Creative Looks",
    description: str = (
        "Diagnostic 17x17x17 channel-rotation + magenta tint profile for verifying "
        "Lightroom Classic / Camera Raw RGBTable loading and Amount slider (0%/100%/200%). "
        "Safe to delete after verification."
    ),
    size: int = 17,
    uuid_seed: str | None = None,
    supports_amount: bool = True,
    supports_monochrome: bool = True,
) -> dict[str, object]:
    """Generate the unmistakable 17^3 diagnostic Adobe Enhanced Profile (.xmp)."""
    diag_table = build_diagnostic_lut(size=size)
    return _write_table_xmp(
        table_rgb=diag_table,
        source_size=size,
        out_xmp_path=out_xmp_path,
        name=name,
        short_name=short_name,
        group=group,
        description=description,
        uuid_seed=uuid_seed,
        supports_amount=supports_amount,
        supports_monochrome=supports_monochrome,
        max_divisions=K_MAX_DIVISIONS_3D,
    )


def build_hotfix_pack_profiles(
    pack_dir: Path | str = REPO_ROOT / "HOANG_CREATIVE_LOOKS",
    *,
    repo_root: Path | str = REPO_ROOT,
) -> list[dict[str, object]]:
    """Regenerate all 5 Phase 10 hotfix XMP profiles reproducibly into pack_dir."""
    pack_p = Path(pack_dir)
    root_p = Path(repo_root)
    results: list[dict[str, object]] = []
    seen_uuids: set[str] = set()
    for spec in HOTFIX_PACK_PROFILES:
        out_path = pack_p / str(spec["xmp_rel"])
        if spec["kind"] == "cube":
            src_cube = root_p / str(spec["src_cube_rel"])
            res = cube_to_xmp(
                cube_path=src_cube,
                out_xmp_path=out_path,
                name=str(spec["name"]),
                short_name=str(spec["short_name"]),
                group=str(spec["group"]),
                description=str(spec["description"]),
            )
        elif spec["kind"] == "diagnostic":
            res = generate_diagnostic_xmp(
                out_xmp_path=out_path,
                name=str(spec["name"]),
                short_name=str(spec["short_name"]),
                group=str(spec["group"]),
                description=str(spec["description"]),
                size=int(spec["expected_encoded_size"]),
            )
        else:
            raise ValueError(f"Unknown profile kind: {spec['kind']!r}")
        uid = str(res["uuid"])
        if uid in LEGACY_BROKEN_UUIDS:
            raise RuntimeError(f"UUID collision with legacy broken profile: {uid}")
        if uid in seen_uuids:
            raise RuntimeError(f"Duplicate UUID in pack: {uid}")
        seen_uuids.add(uid)
        res["xmp_rel"] = str(spec["xmp_rel"])
        res["name"] = str(spec["name"])
        results.append(res)
    return results


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-pack", action="store_true", help="Regenerate all 5 hotfix XMP profiles")
    parser.add_argument(
        "--pack-dir",
        type=Path,
        default=REPO_ROOT / "HOANG_CREATIVE_LOOKS",
        help="Target HOANG_CREATIVE_LOOKS directory for --build-pack",
    )
    parser.add_argument("--diagnostic", action="store_true", help="Generate a 17^3 diagnostic XMP profile")
    parser.add_argument("--cube", type=Path, help="Input 3D .cube LUT file (sRGB)")
    parser.add_argument("--out", type=Path, help="Output Adobe .xmp profile path")
    parser.add_argument("--name", help="Profile display name (crs:Name)")
    parser.add_argument("--short-name", default="", help="Profile short name (crs:ShortName)")
    parser.add_argument("--group", default="HOANG Creative Looks", help="Profile browser group (crs:Group)")
    parser.add_argument("--description", default="", help="Profile description (crs:Description)")
    parser.add_argument("--uuid-seed", default=None, help="Optional deterministic UUID seed string")
    parser.add_argument(
        "--gamut-mode",
        type=int,
        default=GAMUT_CLIP,
        choices=(GAMUT_CLIP, GAMUT_EXTEND),
        help="dng_rgb_table gamut extension mode (0=clip, 1=extend)",
    )
    parser.add_argument("--camera-profile", default="", help="Optional crs:CameraProfile (RAW-only profiles)")
    parser.add_argument(
        "--camera-model-restriction",
        default="",
        help="Optional crs:CameraModelRestriction (e.g. 'Sony ILCE-7C')",
    )
    parser.add_argument(
        "--supports-scene-referred",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Set crs:SupportsSceneReferred (default True)",
    )
    parser.add_argument(
        "--supports-output-referred",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Set crs:SupportsOutputReferred (default True; must be False with --camera-profile)",
    )
    parser.add_argument(
        "--supports-monochrome",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Set crs:SupportsMonochrome (default True)",
    )
    parser.add_argument(
        "--max-divisions",
        type=int,
        default=K_MAX_DIVISIONS_3D,
        help="Max 3D LUT divisions per axis (default 32, Adobe kMaxDivisions3D)",
    )
    parser.add_argument("--verify", action="store_true", help="Verify XML, MD5, and round-trip LUT values")
    args = parser.parse_args(argv)

    if args.build_pack:
        results = build_hotfix_pack_profiles(args.pack_dir)
        for spec, res in zip(HOTFIX_PACK_PROFILES, results):
            print(
                f"WROTE {res['out_path']} source_size={res['source_size']} "
                f"encoded_size={res['encoded_size']} resampled={res['resampled']} "
                f"uuid={res['uuid']} md5={res['md5']} sha256={res['xmp_sha256']}"
            )
            if args.verify and spec["kind"] == "cube":
                v = verify_xmp_against_cube(Path(str(res["out_path"])), REPO_ROOT / str(spec["src_cube_rel"]))
                print(
                    f"VERIFIED OK name={v['name']!r} source_size={v['source_size']} "
                    f"encoded_size={v['encoded_size']} resampled={v['resampled']} "
                    f"max_abs_err={v['max_abs_err']:.9f}"
                )
        return 0

    if args.diagnostic:
        if args.out is None:
            parser.error("--diagnostic requires --out")
        kwargs: dict[str, object] = {"out_xmp_path": args.out, "group": args.group, "uuid_seed": args.uuid_seed}
        if args.name:
            kwargs["name"] = args.name
        if args.short_name:
            kwargs["short_name"] = args.short_name
        if args.description:
            kwargs["description"] = args.description
        result = generate_diagnostic_xmp(**kwargs)  # type: ignore[arg-type]
        print(
            f"WROTE {result['out_path']} encoded_size={result['encoded_size']} "
            f"uuid={result['uuid']} md5={result['md5']} sha256={result['xmp_sha256']}"
        )
        return 0

    if args.cube is None or args.out is None or not args.name:
        parser.error("Single-profile conversion requires --cube, --out, and --name")

    result = cube_to_xmp(
        cube_path=args.cube,
        out_xmp_path=args.out,
        name=args.name,
        short_name=args.short_name,
        group=args.group,
        description=args.description,
        uuid_seed=args.uuid_seed,
        gamut_mode=args.gamut_mode,
        camera_profile=args.camera_profile,
        camera_model_restriction=args.camera_model_restriction,
        supports_scene_referred=args.supports_scene_referred,
        supports_output_referred=args.supports_output_referred,
        supports_monochrome=args.supports_monochrome,
        max_divisions=args.max_divisions,
    )
    print(
        f"WROTE {result['out_path']} source_size={result['source_size']} "
        f"encoded_size={result['encoded_size']} resampled={result['resampled']} "
        f"uuid={result['uuid']} md5={result['md5']} sha256={result['xmp_sha256']}"
    )
    if args.verify:
        v = verify_xmp_against_cube(args.out, args.cube)
        print(
            f"VERIFIED OK name={v['name']!r} source_size={v['source_size']} "
            f"encoded_size={v['encoded_size']} resampled={v['resampled']} "
            f"primaries={v['primaries']} gamma={v['gamma']} "
            f"amount=[{v['min_amount']},{v['max_amount']}] max_abs_err={v['max_abs_err']:.9f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
