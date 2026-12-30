"""ID03 Custom 3D .cube LUT Importer & Strict Validator (Offline Only).

Reuses verified read-only APIs from app/core.py (NEVER modifies app/core.py,
tools/hoang_dual_look_engine.py, or frozen/):
- app.core.VALID_CUSTOM_CUBE_SIZES ({17, 33, 65}) -> app.core.validate_custom_cube
- app.core.validate_cube_file (alias of parse_cube_file) -> also supports 32^3
- app.core.apply_lut_tetrahedral (alias of apply_cube_tetrahedral)

Security & safety guarantees:
- Pure text parsing only; NEVER executes, evals, or imports .cube file contents.
- Rejects binary/NUL, non-ASCII, empty, >64 MB, 1D LUTs, duplicate headers,
  wrong DOMAIN arity, non-finite DOMAIN or values (NaN/Inf/-Inf), min >= max,
  non-unit domain outside [0..1], out-of-range LUT entries, wrong row count != N^3.
- Records full provenance metadata (filename basename, size, sha256, domain_min,
  domain_max, source_type, point_count) without copying private LUTs into public bundles.
"""
from __future__ import annotations

import hashlib
import math
import sys
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from . import REPO_ROOT

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import app.core as _app_core  # noqa: E402  (STRICTLY READ-ONLY REUSE)

# Re-exported read-only API handles for provenance verification
APP_CORE_VALID_SIZES: frozenset[int] = _app_core.VALID_CUSTOM_CUBE_SIZES
SUPPORTED_CUSTOM_CUBE_SIZES: frozenset[int] = frozenset(set(APP_CORE_VALID_SIZES) | {32})
MAX_CUSTOM_CUBE_BYTES = 64 * 1024 * 1024
apply_lut_tetrahedral = _app_core.apply_lut_tetrahedral
validate_cube_file = _app_core.validate_cube_file
validate_custom_cube = _app_core.validate_custom_cube


class CustomLutValidationError(ValueError):
    """Raised when a custom .cube LUT fails strict offline validation."""


@dataclass(frozen=True)
class CustomLutRecord:
    """Immutable validated custom 3D LUT entry with provenance metadata."""

    look_id: str
    filename: str            # basename only (no private absolute path leakage)
    display_name: str        # ASCII-safe short label for 640x480 LCD OSD
    size: int                # 17, 32, 33, or 65
    point_count: int         # size ** 3
    sha256: str              # 64-hex SHA-256 of raw .cube file bytes
    domain_min: tuple[float, float, float]
    domain_max: tuple[float, float, float]
    source_type: str         # "custom_cube_offline"
    parser_api: str          # exact app.core API used
    grid_bgr_f32: np.ndarray # read-only (N, N, N, 3) float32

    def provenance_dict(self) -> dict[str, Any]:
        return {
            "look_id": self.look_id,
            "filename": self.filename,
            "display_name": self.display_name,
            "size": int(self.size),
            "point_count": int(self.point_count),
            "sha256": self.sha256,
            "domain_min": list(self.domain_min),
            "domain_max": list(self.domain_max),
            "source_type": self.source_type,
            "parser_api": self.parser_api,
            "interpolation_api": "app.core.apply_lut_tetrahedral",
            "private_bytes_copied": False,
        }


def _to_ascii_label(text: str, fallback: str = "CUSTOM LUT", max_len: int = 18) -> str:
    s = text.strip().replace("\u0110", "D").replace("\u0111", "d")
    s = unicodedata.normalize("NFKD", s)
    cleaned = "".join(ch if 32 <= ord(ch) < 127 else "_" for ch in s if not unicodedata.combining(ch))
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        cleaned = fallback
    return cleaned[:max_len]


def _read_bounded_snapshot(path: Path, max_bytes: int = MAX_CUSTOM_CUBE_BYTES) -> bytes:
    """Single immutable byte snapshot with pre-read stat guard & bounded chunked read.

    Prevents memory exhaustion and catches files growing past max_bytes during read.
    """
    try:
        st = path.stat()
    except OSError as exc:
        raise CustomLutValidationError(f"{path.name}: cannot stat file ({exc})") from exc
    if st.st_size == 0:
        raise CustomLutValidationError(f"{path.name}: empty .cube file (0 bytes)")
    if st.st_size > max_bytes:
        raise CustomLutValidationError(
            f"{path.name}: file exceeds {max_bytes // (1024 * 1024)} MB safety limit"
        )

    chunks: list[bytes] = []
    total = 0
    limit_plus_one = max_bytes + 1
    try:
        with path.open("rb") as fh:
            while total < limit_plus_one:
                to_read = min(1024 * 1024, limit_plus_one - total)
                chunk = fh.read(to_read)
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
                if total > max_bytes:
                    raise CustomLutValidationError(
                        f"{path.name}: file exceeded {max_bytes // (1024 * 1024)} MB safety limit during read"
                    )
    except CustomLutValidationError:
        raise
    except OSError as exc:
        raise CustomLutValidationError(f"{path.name}: read error ({exc})") from exc

    raw = b"".join(chunks)
    if len(raw) == 0:
        raise CustomLutValidationError(f"{path.name}: empty .cube file (0 bytes)")
    if len(raw) > max_bytes:
        raise CustomLutValidationError(
            f"{path.name}: file exceeds {max_bytes // (1024 * 1024)} MB safety limit"
        )
    return raw


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _parse_domain_triplet(line: str, tag: str, lineno: int, name: str) -> tuple[float, float, float]:
    parts = line.split()
    if len(parts) != 4:
        raise CustomLutValidationError(
            f"{name} line {lineno}: {tag} requires exact arity 3 values, got {len(parts) - 1}"
        )
    vals: list[float] = []
    for raw in parts[1:4]:
        try:
            v = float(raw)
        except ValueError as exc:
            raise CustomLutValidationError(
                f"{name} line {lineno}: non-numeric {tag} token {raw!r}"
            ) from exc
        if not math.isfinite(v):
            raise CustomLutValidationError(
                f"{name} line {lineno}: non-finite {tag} value {raw!r}"
            )
        vals.append(v)
    return (vals[0], vals[1], vals[2])


def _prevalidate_cube_text(path: Path, raw_bytes: bytes) -> tuple[int, tuple[float, float, float], tuple[float, float, float], str | None]:
    """Strict structural & safety pre-validation prior to calling app.core parsers."""
    name = path.name
    if len(raw_bytes) == 0:
        raise CustomLutValidationError(f"{name}: empty .cube file (0 bytes)")
    if len(raw_bytes) > MAX_CUSTOM_CUBE_BYTES:
        raise CustomLutValidationError(
            f"{name}: file exceeds {MAX_CUSTOM_CUBE_BYTES // (1024 * 1024)} MB safety limit"
        )
    if b"\x00" in raw_bytes:
        raise CustomLutValidationError(f"{name}: binary NUL byte detected (not ASCII .cube)")
    try:
        text = raw_bytes.decode("ascii")
    except UnicodeDecodeError as exc:
        raise CustomLutValidationError(f"{name}: non-ASCII content rejected") from exc

    size: int | None = None
    seen_size = False
    seen_dmin = False
    seen_dmax = False
    dmin = (0.0, 0.0, 0.0)
    dmax = (1.0, 1.0, 1.0)
    title: str | None = None
    data_rows = 0

    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        upper = line.upper()
        parts = line.split()
        kw = parts[0].upper()

        if kw == "TITLE":
            rest = line[5:].strip().strip('"').strip("'")
            if rest and title is None:
                title = rest[:64]
            continue
        if kw in ("LUT_1D_SIZE", "LUT_1D_INPUT_RANGE", "LUT_2D_SIZE"):
            raise CustomLutValidationError(f"{name} line {lineno}: unsupported {kw} (3D .cube only)")
        if kw == "LUT_3D_INPUT_RANGE":
            raise CustomLutValidationError(f"{name} line {lineno}: unsupported header {kw}")
        if kw == "LUT_3D_SIZE":
            if seen_size:
                raise CustomLutValidationError(f"{name} line {lineno}: duplicate LUT_3D_SIZE header")
            if len(parts) != 2:
                raise CustomLutValidationError(f"{name} line {lineno}: LUT_3D_SIZE expects 1 integer")
            try:
                val = int(parts[1])
            except ValueError as exc:
                raise CustomLutValidationError(
                    f"{name} line {lineno}: invalid LUT_3D_SIZE {parts[1]!r}"
                ) from exc
            if val not in SUPPORTED_CUSTOM_CUBE_SIZES:
                raise CustomLutValidationError(
                    f"{name}: unsupported LUT_3D_SIZE {val} (supported: {sorted(SUPPORTED_CUSTOM_CUBE_SIZES)})"
                )
            size = val
            seen_size = True
            continue
        if kw == "DOMAIN_MIN":
            if seen_dmin:
                raise CustomLutValidationError(f"{name} line {lineno}: duplicate DOMAIN_MIN header")
            dmin = _parse_domain_triplet(line, "DOMAIN_MIN", lineno, name)
            seen_dmin = True
            continue
        if kw == "DOMAIN_MAX":
            if seen_dmax:
                raise CustomLutValidationError(f"{name} line {lineno}: duplicate DOMAIN_MAX header")
            dmax = _parse_domain_triplet(line, "DOMAIN_MAX", lineno, name)
            seen_dmax = True
            continue
        if len(parts) != 3:
            raise CustomLutValidationError(
                f"{name} line {lineno}: invalid record (expected 3 floats): {line[:48]!r}"
            )
        if not seen_size:
            raise CustomLutValidationError(
                f"{name} line {lineno}: LUT data appeared before LUT_3D_SIZE header"
            )
        for tok in parts:
            try:
                fv = float(tok)
            except ValueError as exc:
                raise CustomLutValidationError(
                    f"{name} line {lineno}: non-numeric LUT entry {tok!r}"
                ) from exc
            if not math.isfinite(fv):
                raise CustomLutValidationError(
                    f"{name} line {lineno}: non-finite LUT value {tok!r} (NaN/Inf rejected)"
                )
            if fv < 0.0 or fv > 1.0:
                raise CustomLutValidationError(
                    f"{name} line {lineno}: LUT value {fv} outside [0.0, 1.0]"
                )
        data_rows += 1

    if not seen_size or size is None:
        raise CustomLutValidationError(f"{name}: missing LUT_3D_SIZE header")
    for ch, (lo, hi) in enumerate(zip(dmin, dmax)):
        if lo >= hi:
            raise CustomLutValidationError(
                f"{name}: invalid domain on ch {ch}: DOMAIN_MIN={lo} >= DOMAIN_MAX={hi}"
            )
    if dmin != (0.0, 0.0, 0.0) or dmax != (1.0, 1.0, 1.0):
        raise CustomLutValidationError(
            f"{name}: non-unit domain DOMAIN_MIN={dmin} DOMAIN_MAX={dmax} rejected (app.core requires [0,1])"
        )
    expected = size ** 3
    if data_rows != expected:
        raise CustomLutValidationError(
            f"{name}: expected exactly {expected} rows ({size}^3), got {data_rows}"
        )
    return size, dmin, dmax, title


def load_and_validate_custom_cube(
    cube_path: Path | str,
    *,
    display_name: str | None = None,
) -> CustomLutRecord:
    """Strictly validate and load a custom 3D .cube LUT using read-only app.core APIs.

    Enforces a Single Immutable Byte Snapshot:
    - Checks file size via stat() before reading, then reads in bounded chunks
      (<= MAX_CUSTOM_CUBE_BYTES + 1) to catch growing files/pipes.
    - Computes SHA-256, runs strict validation, and delegates authoritative parsing
      to app.core on an isolated temporary copy of THAT EXACT immutable byte snapshot
      (NEVER re-opens cube_path), eliminating TOCTOU and hash/grid mismatch.
    - Does NOT mutate any pipeline state, does NOT copy files into session/public dirs,
      and NEVER executes LUT content.
    """
    p = Path(cube_path)
    if not p.is_file():
        raise CustomLutValidationError(f"LUT file not found: {p.name}")
    if p.suffix.lower() != ".cube":
        raise CustomLutValidationError(f"Only .cube files are supported, got {p.name}")

    raw_bytes = _read_bounded_snapshot(p, MAX_CUSTOM_CUBE_BYTES)
    size, dmin, dmax, parsed_title = _prevalidate_cube_text(p, raw_bytes)
    sha_full = _sha256_bytes(raw_bytes)

    # Delegate authoritative parsing to app.core on an isolated temp copy of the
    # immutable snapshot (NEVER re-open the original cube_path on disk!).
    with tempfile.TemporaryDirectory(prefix="a7csim_lut_snap_") as tmp_dir:
        snap_path = Path(tmp_dir) / "snapshot.cube"
        snap_path.write_bytes(raw_bytes)
        if size in APP_CORE_VALID_SIZES:
            try:
                c_size, c_dmin, c_dmax, grid, c_sha = validate_custom_cube(snap_path)
            except Exception as exc:  # noqa: BLE001
                raise CustomLutValidationError(str(exc)) from exc
            parser_api = "app.core.validate_custom_cube"
        else:
            # Size 32: app.core.validate_custom_cube restricts to {17,33,65}, while
            # app.core.validate_cube_file (parse_cube_file) supports any N >= 2 cleanly.
            try:
                c_size, c_dmin, c_dmax, grid = validate_cube_file(snap_path)
            except Exception as exc:  # noqa: BLE001
                raise CustomLutValidationError(str(exc)) from exc
            c_sha = sha_full
            parser_api = "app.core.validate_cube_file"

    if c_size != size or c_dmin != dmin or c_dmax != dmax or c_sha != sha_full:
        raise CustomLutValidationError(f"{p.name}: parser cross-check mismatch (possible TOCTOU)")
    if not np.all(np.isfinite(grid)):
        raise CustomLutValidationError(f"{p.name}: non-finite value in parsed LUT grid")
    min_v = float(np.min(grid))
    max_v = float(np.max(grid))
    if min_v < 0.0 or max_v > 1.0:
        raise CustomLutValidationError(f"{p.name}: parsed LUT value outside [0, 1] ({min_v}..{max_v})")

    ro_grid = np.array(grid, dtype=np.float32, copy=True)
    ro_grid.flags.writeable = False

    raw_label = display_name if (display_name and display_name.strip()) else (parsed_title or p.stem)
    disp = _to_ascii_label(raw_label, fallback=f"LUT {size}", max_len=18)
    look_id = f"custom:{sha_full[:12]}"

    return CustomLutRecord(
        look_id=look_id,
        filename=p.name,
        display_name=disp,
        size=int(c_size),
        point_count=int(c_size ** 3),
        sha256=sha_full,
        domain_min=c_dmin,
        domain_max=c_dmax,
        source_type="custom_cube_offline",
        parser_api=parser_api,
        grid_bgr_f32=ro_grid,
    )
