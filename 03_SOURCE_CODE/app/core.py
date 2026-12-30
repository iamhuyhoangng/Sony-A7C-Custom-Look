"""Headless backend for HOANG CREATIVE LOOK (reuses FIX3-verified Phase 16 engine).

Strictly offline, non-destructive, read-only on source photos and frozen/ assets.
NO rawpy dependency; Sony .ARW files are inspected strictly read-only to extract
their embedded camera JPEG preview with an explicit honesty banner.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import struct
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

import numpy as np
from PIL import Image, ImageCms, ImageOps

REPO_ROOT = Path(__file__).resolve().parents[1]
WORK_ROOT = REPO_ROOT.parent.parent / "work"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app import (  # noqa: E402
    APP_NAME,
    APP_VERSION,
    ARW_PREVIEW_BANNER,
    DEFAULT_CLEAR_AMOUNT,
    DEFAULT_FL_AMOUNT,
    PREVIEW_MAX_EDGE,
)
from tools.hoang_dual_look_engine import (  # noqa: E402
    DualLookSession,
    FORBIDDEN_RAW_EXTENSIONS,
    FreezeIntegrityError,
    HOANGDualLookEngine,
    LOOK_REGISTRY,
    NonDestructiveViolationError,
    PolicyViolationError,
    RenderCancelledError,
    SUPPORTED_IMAGE_EXTENSIONS,
    UnsupportedBitDepthError,
    UnsupportedColorSpaceError,
    _apply_exif_orientation_np,
    _atomic_write_file,
    _encode_png_rgb16_bytes,
    _is_inside_dir,
    _paths_refer_to_same_file,
    _validate_icc_profile,
    apply_cube_tetrahedral,
    parse_cube_file,
    sha256_file,
)

# Public aliases matching common expectations while reusing verified engine functions
validate_cube_file = parse_cube_file
apply_lut_tetrahedral = apply_cube_tetrahedral

APP_SUPPORTED_EXTENSIONS = frozenset(set(SUPPORTED_IMAGE_EXTENSIONS) | {".arw"})
VALID_CUSTOM_CUBE_SIZES = frozenset({17, 33, 65})
SETTINGS_SCHEMA_VERSION = 1

_SAFE_TAG_RE = re.compile(r"[^A-Za-z0-9_-]+")
PHASE17D_FL_XMP_REL = "HOANG_CREATIVE_LOOKS/Phase17D_Derived_XMP/HOANG_FL_v5_SoftFilm_RAW.xmp"
PHASE17D_FL_XMP_EXPECTED_SHA256 = "c92c60780536fadc034c44485dacd429fcf80f323225396a64d96d16b750f4b3"
PHASE17D_FL_RAW_POLICY = "DERIVATIVE_RAW_XMP_FROM_FROZEN_JPEG_LUT_PHASE17D"
_TIFF_TYPE_SIZES = {
    1: 1,   # BYTE
    2: 1,   # ASCII
    3: 2,   # SHORT
    4: 4,   # LONG
    5: 8,   # RATIONAL
    6: 1,   # SBYTE
    7: 1,   # UNDEFINED
    8: 2,   # SSHORT
    9: 4,   # SLONG
    10: 8,  # SRATIONAL
    11: 4,  # FLOAT
    12: 8,  # DOUBLE
}

_SRGB_ICC_BYTES: bytes | None = None


def get_srgb_icc_bytes() -> bytes:
    """Return a cached valid sRGB ICC profile byte payload."""
    global _SRGB_ICC_BYTES
    if _SRGB_ICC_BYTES is None:
        _SRGB_ICC_BYTES = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    return _SRGB_ICC_BYTES


def get_default_app_data_dir() -> Path:
    """Return user-local settings & custom LUT directory (%LOCALAPPDATA%\\HOANG_Creative_Look)."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "HOANG_Creative_Look"
    return Path.home() / ".hoang_creative_look"


def _sanitize_tag(text: str, fallback: str = "LOOK") -> str:
    cleaned = _SAFE_TAG_RE.sub("_", text.strip()).strip("_")
    return cleaned[:32] if cleaned else fallback


def _short_look_tag(look_id: str, display_name: str) -> str:
    if look_id == "stock":
        return "STOCK"
    if look_id == "clear_v5":
        return "CLEAR"
    if look_id == "fl_v5":
        return "FL"
    return _sanitize_tag(display_name, "CUSTOM").upper()


@dataclass(frozen=True)
class LookEntry:
    look_id: str
    display_name: str
    short_label: str
    source_type: str  # "built_in_stock" | "built_in_frozen" | "custom_cube"
    default_amount: int
    grid_size: int | None
    sha256_full: str
    sha256_short: str
    domain_str: str
    cube_path: Path | None
    description: str
    supports_raw_xmp: bool = False
    raw_xmp_path: Path | None = None
    raw_xmp_policy: str = "NONE"
    raw_xmp_sha256: str = ""
    engine_legacy_supports_raw_xmp: bool = False


@dataclass
class LoadedImage:
    path: Path
    filename: str
    width: int
    height: int
    bit_depth: int
    color_space: str
    icc_profile: bytes | None
    exif_bytes: bytes | None
    source_mode: str
    is_arw_embedded_preview: bool
    arw_notice: str
    full_pixels: np.ndarray      # (H, W, 3) uint8 or uint16, read-only
    preview_pixels: np.ndarray   # (pH, pW, 3) uint8 <= preview_max_edge, read-only
    preview_scale: float
    image_token: str = field(default_factory=lambda: uuid.uuid4().hex)


def _read_exif_with_reset_orientation(path: Path) -> bytes | None:
    """Read JPEG EXIF payload and reset Orientation tag (274) to 1 after transpose."""
    if path.suffix.lower() not in (".jpg", ".jpeg"):
        return None
    try:
        with Image.open(path) as im:
            raw_exif = im.info.get("exif")
            if not raw_exif:
                return None
            exif_obj = im.getexif()
            if 274 in exif_obj and int(exif_obj[274]) != 1:
                exif_obj[274] = 1
                return exif_obj.tobytes()
            return raw_exif
    except Exception:  # noqa: BLE001
        return None


def _read_tiff_tag_uint_values(
    data: bytes, endian: str, typ: int, count: int, val_field: bytes
) -> list[int]:
    """Decode unsigned integer TIFF tag values (SHORT or LONG), handling inline vs offset."""
    if typ not in (3, 4) or count <= 0 or count > 64:
        return []
    elem_size = _TIFF_TYPE_SIZES[typ]
    total = elem_size * count
    fmt_ch = "H" if typ == 3 else "I"
    if total <= 4:
        buf = val_field[:total]
    else:
        off = struct.unpack(f"{endian}I", val_field)[0]
        if off + total > len(data):
            return []
        buf = data[off : off + total]
    return list(struct.unpack(f"{endian}{count}{fmt_ch}", buf))


def _parse_tiff_ifd_entries(
    data: bytes, endian: str, offset: int
) -> tuple[dict[int, tuple[int, int, bytes]], int]:
    """Parse one TIFF IFD strictly within bounds; returns (tags, next_ifd_offset)."""
    if offset <= 0 or offset + 2 > len(data):
        return {}, 0
    num_entries = struct.unpack_from(f"{endian}H", data, offset)[0]
    if num_entries > 4096:
        return {}, 0
    table_end = offset + 2 + num_entries * 12
    if table_end + 4 > len(data):
        return {}, 0
    tags: dict[int, tuple[int, int, bytes]] = {}
    pos = offset + 2
    for _ in range(num_entries):
        tag_id, typ, count = struct.unpack_from(f"{endian}HHI", data, pos)
        val_field = data[pos + 8 : pos + 12]
        tags[tag_id] = (typ, count, val_field)
        pos += 12
    next_ifd = struct.unpack_from(f"{endian}I", data, pos)[0]
    return tags, next_ifd


def extract_arw_embedded_preview(
    arw_path: Path | str,
) -> tuple[np.ndarray, bytes | None, int, dict[str, Any]]:
    """Extract the largest embedded JPEG preview from a Sony .ARW file (STRICTLY READ-ONLY).

    Pure-Python TIFF/IFD parser requiring no rawpy/ExifTool.
    NEVER modifies, writes, or creates sidecar files next to the .ARW input.
    """
    p = Path(arw_path)
    if p.suffix.lower() != ".arw":
        raise PolicyViolationError(f"extract_arw_embedded_preview chỉ hỗ trợ file .ARW, nhận được: {p.name}")
    if not p.is_file():
        raise FileNotFoundError(f"Không tìm thấy file ARW: {p}")

    # Strictly read-only binary read
    with p.open("rb") as fh:
        data = fh.read()

    if len(data) < 8:
        raise ValueError(f"File ARW quá nhỏ hoặc hỏng header: {p.name}")
    magic = data[:4]
    if magic == b"II*\x00":
        endian = "<"
    elif magic == b"MM\x00*":
        endian = ">"
    else:
        raise ValueError(f"Header TIFF/ARW không hợp lệ: {p.name}")

    first_ifd = struct.unpack_from(f"{endian}I", data, 4)[0]
    queue: list[tuple[int, int | None]] = [(first_ifd, None)]
    visited: set[int] = set()
    candidates: list[tuple[int, int, int, int]] = []  # (jpeg_len, jpeg_off, orientation, ifd_off)
    ifd0_orientation = 1

    while queue and len(visited) < 32:
        ifd_off, inherited_orient = queue.pop(0)
        if ifd_off <= 0 or ifd_off in visited:
            continue
        visited.add(ifd_off)
        tags, next_ifd = _parse_tiff_ifd_entries(data, endian, ifd_off)
        if not tags:
            continue

        orient = inherited_orient if inherited_orient is not None else ifd0_orientation
        if 0x0112 in tags:
            vals = _read_tiff_tag_uint_values(data, endian, *tags[0x0112])
            if vals and vals[0] in (1, 2, 3, 4, 5, 6, 7, 8):
                orient = int(vals[0])
                if ifd_off == first_ifd:
                    ifd0_orientation = orient

        if 0x0201 in tags and 0x0202 in tags:
            offs = _read_tiff_tag_uint_values(data, endian, *tags[0x0201])
            lens = _read_tiff_tag_uint_values(data, endian, *tags[0x0202])
            if offs and lens:
                joff, jlen = offs[0], lens[0]
                if 0 < joff and jlen > 4 and joff + jlen <= len(data):
                    if data[joff : joff + 2] == b"\xff\xd8" and data[joff + jlen - 2 : joff + jlen] == b"\xff\xd9":
                        candidates.append((jlen, joff, orient, ifd_off))

        # Check SubIFDs (0x014A)
        if 0x014A in tags:
            for sub_off in _read_tiff_tag_uint_values(data, endian, *tags[0x014A]):
                if sub_off > 0 and sub_off not in visited:
                    queue.append((sub_off, orient))

        # Follow chained IFDs (IFD1, ...)
        if next_ifd > 0 and next_ifd not in visited:
            queue.append((next_ifd, None))

    if not candidates:
        raise ValueError(
            f"Không tìm thấy ảnh xem trước JPEG nhúng hợp lệ trong file ARW: {p.name}"
        )

    # Pick the largest embedded JPEG preview (IFD0 on Sony A7C is typically 1616x1080)
    candidates.sort(key=lambda item: item[0], reverse=True)
    jlen, joff, orientation, src_ifd_off = candidates[0]
    jpeg_bytes = data[joff : joff + jlen]

    with Image.open(io.BytesIO(jpeg_bytes)) as im:
        if im.mode != "RGB":
            raise UnsupportedColorSpaceError(
                f"Ảnh xem trước nhúng trong ARW có color mode {im.mode!r} chưa hỗ trợ (chỉ RGB)."
            )
        icc = im.info.get("icc_profile")
        cs_label = _validate_icc_profile(icc)
        # Apply internal JPEG EXIF orientation first if present, else ARW IFD orientation
        exif_orient = 1
        try:
            exif_orient = int(im.getexif().get(274, 1))
        except Exception:  # noqa: BLE001
            exif_orient = 1
        if exif_orient in (2, 3, 4, 5, 6, 7, 8):
            im = ImageOps.exif_transpose(im)
            arr_u8 = np.array(im, dtype=np.uint8, copy=True)
            applied_orient = exif_orient
        else:
            arr_u8 = np.array(im, dtype=np.uint8, copy=True)
            if orientation in (2, 3, 4, 5, 6, 7, 8):
                arr_u8 = _apply_exif_orientation_np(arr_u8, orientation)
            applied_orient = orientation

    info = {
        "color_space": cs_label,
        "embedded_jpeg_offset": joff,
        "embedded_jpeg_length": jlen,
        "source_ifd_offset": src_ifd_off,
        "orientation_applied": applied_orient,
        "preview_width": int(arr_u8.shape[1]),
        "preview_height": int(arr_u8.shape[0]),
        "candidate_count": len(candidates),
    }
    return arr_u8, icc, applied_orient, info


def _build_preview_uint8(full_pixels: np.ndarray, max_edge: int) -> tuple[np.ndarray, float]:
    """Build a downscaled uint8 preview array for smooth live interactive editing."""
    h, w, _ = full_pixels.shape
    if full_pixels.dtype == np.uint16:
        disp_u8 = np.clip(np.rint(full_pixels.astype(np.float32) / np.float32(257.0)), 0, 255).astype(np.uint8)
    elif full_pixels.dtype == np.uint8:
        disp_u8 = full_pixels
    else:
        disp_u8 = np.clip(np.rint(full_pixels * 255.0), 0, 255).astype(np.uint8)

    max_dim = max(h, w)
    if max_dim <= max_edge:
        return np.array(disp_u8, dtype=np.uint8, copy=True), 1.0

    scale = max_edge / float(max_dim)
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    pil_im = Image.fromarray(disp_u8, mode="RGB").resize((nw, nh), Image.Resampling.LANCZOS)
    return np.array(pil_im, dtype=np.uint8, copy=True), scale


def load_image_file(
    path: Path | str,
    preview_max_edge: int = PREVIEW_MAX_EDGE,
) -> LoadedImage:
    """Load raster image (via Phase 16 engine) or read-only .ARW embedded JPEG preview."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Không tìm thấy tệp ảnh: {p}")

    ext = p.suffix.lower()
    if ext == ".arw":
        arr_u8, icc, _orient, info = extract_arw_embedded_preview(p)
        preview_u8, scale = _build_preview_uint8(arr_u8, preview_max_edge)
        arr_u8.flags.writeable = False
        preview_u8.flags.writeable = False
        return LoadedImage(
            path=p,
            filename=p.name,
            width=int(arr_u8.shape[1]),
            height=int(arr_u8.shape[0]),
            bit_depth=8,
            color_space=info["color_space"],
            icc_profile=icc,
            exif_bytes=None,
            source_mode="ARW-Embedded-JPEG",
            is_arw_embedded_preview=True,
            arw_notice=ARW_PREVIEW_BANNER,
            full_pixels=arr_u8,
            preview_pixels=preview_u8,
            preview_scale=scale,
        )

    if ext in FORBIDDEN_RAW_EXTENSIONS:
        raise PolicyViolationError(
            f"Định dạng RAW {ext.upper()} chưa được giải mã trong ứng dụng này. "
            "Chỉ hỗ trợ xem trước JPEG nhúng read-only cho Sony .ARW hoặc mở ảnh JPEG/PNG/TIFF/WebP/BMP."
        )

    if ext not in SUPPORTED_IMAGE_EXTENSIONS:
        raise ValueError(
            f"Định dạng tệp chưa hỗ trợ ({ext or 'không có đuôi'}): {p.name}"
        )

    src_arr, icc, meta = HOANGDualLookEngine._inspect_and_load_image(p)
    exif_bytes = _read_exif_with_reset_orientation(p) if int(meta["bit_depth"]) == 8 else None
    preview_u8, scale = _build_preview_uint8(src_arr, preview_max_edge)
    full_ro = np.array(src_arr, copy=True)
    full_ro.flags.writeable = False
    preview_u8.flags.writeable = False

    return LoadedImage(
        path=p,
        filename=p.name,
        width=int(full_ro.shape[1]),
        height=int(full_ro.shape[0]),
        bit_depth=int(meta["bit_depth"]),
        color_space=str(meta["color_space"]),
        icc_profile=icc,
        exif_bytes=exif_bytes,
        source_mode=str(meta["source_mode"]),
        is_arw_embedded_preview=False,
        arw_notice="",
        full_pixels=full_ro,
        preview_pixels=preview_u8,
        preview_scale=scale,
    )


def list_supported_images_in_folder(folder: Path | str) -> list[Path]:
    """Return sorted list of supported image files directly inside folder (non-recursive)."""
    d = Path(folder)
    if not d.is_dir():
        return []
    return sorted(
        (p for p in d.iterdir() if p.is_file() and p.suffix.lower() in APP_SUPPORTED_EXTENSIONS),
        key=lambda p: p.name.lower(),
    )


_MAX_CUSTOM_CUBE_BYTES = 64 * 1024 * 1024  # 65^3 high-precision ASCII .cube is < 20 MB


def _raise_vietnamese_cube_error(cube_path: Path, raw_bytes: bytes | None, exc: Exception) -> None:
    """Translate low-level .cube parse failures into clear, non-crashing Vietnamese ValueError."""
    name = cube_path.name
    if isinstance(exc, UnicodeDecodeError):
        raise ValueError(
            f"Tệp LUT '{name}' không phải văn bản ASCII hợp lệ (có thể là tệp nhị phân bị đổi đuôi .cube)."
        ) from exc

    if raw_bytes is not None:
        try:
            text = raw_bytes.decode("ascii")
        except UnicodeDecodeError:
            raise ValueError(
                f"Tệp LUT '{name}' không phải văn bản ASCII hợp lệ (có thể là tệp nhị phân bị đổi đuôi .cube)."
            ) from exc

        size: int | None = None
        dmin = (0.0, 0.0, 0.0)
        dmax = (1.0, 1.0, 1.0)
        row_count = 0
        for lineno, raw_line in enumerate(text.splitlines(), start=1):
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            upper = line.upper()
            if upper.startswith("TITLE"):
                continue
            if upper.startswith("LUT_3D_SIZE"):
                parts = line.split()
                if len(parts) < 2:
                    raise ValueError(
                        f"Dòng {lineno} trong '{name}' thiếu giá trị sau từ khóa LUT_3D_SIZE."
                    ) from exc
                try:
                    size = int(parts[1])
                except ValueError as ve:
                    raise ValueError(
                        f"Kích thước LUT_3D_SIZE không hợp lệ ở dòng {lineno} trong '{name}': {parts[1]!r}."
                    ) from ve
                continue
            if upper.startswith("DOMAIN_MIN") or upper.startswith("DOMAIN_MAX"):
                tag = "DOMAIN_MIN" if upper.startswith("DOMAIN_MIN") else "DOMAIN_MAX"
                parts = line.split()
                if len(parts) < 4:
                    raise ValueError(
                        f"Dòng {lineno} ({tag}) trong '{name}' phải có đủ 3 giá trị số thực."
                    ) from exc
                try:
                    vals = (float(parts[1]), float(parts[2]), float(parts[3]))
                except ValueError as ve:
                    raise ValueError(
                        f"Giá trị {tag} không phải số hợp lệ ở dòng {lineno} trong '{name}'."
                    ) from ve
                if not all(np.isfinite(vals)):
                    raise ValueError(
                        f"Giá trị {tag} chứa NaN hoặc Inf ở dòng {lineno} trong '{name}'."
                    ) from exc
                if tag == "DOMAIN_MIN":
                    dmin = vals
                else:
                    dmax = vals
                continue
            parts = line.split()
            if len(parts) != 3:
                raise ValueError(
                    f"Dòng {lineno} trong '{name}' sai định dạng dữ liệu LUT (cần 3 số RGB): {line[:60]!r}."
                ) from exc
            try:
                rv, gv, bv = float(parts[0]), float(parts[1]), float(parts[2])
            except ValueError as ve:
                raise ValueError(
                    f"Dòng {lineno} trong '{name}' chứa dữ liệu không phải số hợp lệ: {line[:60]!r}."
                ) from ve
            if not (np.isfinite(rv) and np.isfinite(gv) and np.isfinite(bv)):
                raise ValueError(
                    f"Tệp LUT '{name}' chứa giá trị NaN hoặc Inf không hợp lệ tại dòng {lineno}."
                ) from exc
            row_count += 1

        if size is None or size < 2:
            raise ValueError(
                f"Tệp LUT '{name}' thiếu hoặc có giá trị LUT_3D_SIZE không hợp lệ."
            ) from exc
        if any(lo >= hi for lo, hi in zip(dmin, dmax)):
            raise ValueError(
                f"Miền DOMAIN không hợp lệ trong '{name}': DOMAIN_MIN {dmin} phải nhỏ hơn DOMAIN_MAX {dmax}."
            ) from exc
        if dmin != (0.0, 0.0, 0.0) or dmax != (1.0, 1.0, 1.0):
            raise ValueError(
                f"Miền DOMAIN trong '{name}' không được hỗ trợ (DOMAIN_MIN={dmin}, DOMAIN_MAX={dmax}); "
                "chỉ chấp nhận [0, 1]."
            ) from exc
        if size not in VALID_CUSTOM_CUBE_SIZES:
            raise ValueError(
                f"Kích thước LUT {size}³ trong '{name}' không được hỗ trợ. Chỉ chấp nhận 17³, 33³ hoặc 65³."
            ) from exc
        expected = size ** 3
        if row_count != expected:
            raise ValueError(
                f"Tệp LUT '{name}' bị thiếu hoặc thừa dữ liệu: cần {expected} dòng cho lưới {size}³, "
                f"nhưng nhận được {row_count} dòng."
            ) from exc

    raise ValueError(f"Tệp LUT '{name}' không hợp lệ: {exc}") from exc


def validate_custom_cube(
    cube_path: Path | str,
) -> tuple[int, tuple[float, float, float], tuple[float, float, float], np.ndarray, str]:
    """Strictly validate a custom 3D .cube LUT (17^3/33^3/65^3, domain [0..1], finite, range [0..1])."""
    p = Path(cube_path)
    if not p.is_file():
        raise FileNotFoundError(f"Không tìm thấy tệp LUT: {p}")
    if p.suffix.lower() != ".cube":
        raise ValueError(f"Chỉ hỗ trợ tệp LUT định dạng .cube: {p.name}")

    file_size = p.stat().st_size
    if file_size == 0:
        raise ValueError(f"Tệp LUT '{p.name}' đang trống (0 byte).")
    if file_size > _MAX_CUSTOM_CUBE_BYTES:
        raise ValueError(
            f"Tệp LUT '{p.name}' quá lớn ({file_size / (1024 * 1024):.1f} MB, giới hạn 64 MB)."
        )

    raw_bytes = p.read_bytes()
    if b"\x00" in raw_bytes[:8192]:
        raise ValueError(
            f"Tệp LUT '{p.name}' chứa byte nhị phân (NUL), không phải tệp .cube văn bản hợp lệ."
        )

    try:
        size, dmin, dmax, grid = parse_cube_file(p)
    except (UnicodeDecodeError, IndexError, ValueError) as exc:
        _raise_vietnamese_cube_error(p, raw_bytes, exc)

    if size not in VALID_CUSTOM_CUBE_SIZES:
        raise ValueError(
            f"Kích thước LUT {size}³ không được hỗ trợ. Chỉ chấp nhận 17³, 33³ hoặc 65³."
        )
    min_val = float(np.min(grid))
    max_val = float(np.max(grid))
    if min_val < 0.0 or max_val > 1.0:
        raise ValueError(
            f"Giá trị trong LUT vượt ngoài miền hợp lệ [0.0, 1.0] (min={min_val:.4f}, max={max_val:.4f})."
        )
    ro_grid = np.array(grid, dtype=np.float32, copy=True)
    ro_grid.flags.writeable = False
    return size, dmin, dmax, ro_grid, sha256_file(p)


def _read_cube_title(cube_path: Path) -> str | None:
    try:
        for line in cube_path.read_text(encoding="ascii", errors="ignore").splitlines()[:40]:
            s = line.strip()
            if s.upper().startswith("TITLE"):
                rest = s[5:].strip().strip('"').strip("'")
                if rest:
                    return rest[:64]
    except OSError:
        return None
    return None


class SettingsStore:
    """Persistent JSON settings store under %LOCALAPPDATA%\\HOANG_Creative_Look\\."""

    def __init__(self, app_data_dir: Path | str | None = None) -> None:
        self.app_data_dir = Path(app_data_dir) if app_data_dir is not None else get_default_app_data_dir()
        self.custom_luts_dir = self.app_data_dir / "custom_luts"
        self.settings_path = self.app_data_dir / "settings.json"
        self.corrupt_backup_path: Path | None = None
        self.data: dict[str, Any] = self._default_settings()
        self.load()

    @staticmethod
    def _default_settings() -> dict[str, Any]:
        return {
            "schema_version": SETTINGS_SCHEMA_VERSION,
            "last_look_id": "clear_v5",
            "look_amounts": {
                "stock": 0,
                "clear_v5": DEFAULT_CLEAR_AMOUNT,
                "fl_v5": DEFAULT_FL_AMOUNT,
            },
            "custom_luts": [],
            "last_export_dir": "",
            "last_export_format": "jpeg",
            "preserve_exif": True,
            "compare_mode": "split",
            "compare_a_look": "stock",
        }

    def load(self) -> dict[str, Any]:
        if not self.settings_path.is_file():
            self.data = self._default_settings()
            return self.data
        try:
            raw = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("settings root must be JSON object")
        except Exception:  # noqa: BLE001
            # Back up corrupt settings cleanly and recover to defaults
            ts = int(time.time())
            backup = self.settings_path.with_name(f"settings.json.corrupt.{ts}")
            try:
                self.app_data_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(self.settings_path, backup)
                self.corrupt_backup_path = backup
            except OSError:
                self.corrupt_backup_path = None
            self.data = self._default_settings()
            self.save()
            return self.data

        defaults = self._default_settings()
        merged = dict(defaults)
        merged["last_look_id"] = str(raw.get("last_look_id", defaults["last_look_id"]))
        raw_amounts = raw.get("look_amounts", {})
        amounts = dict(defaults["look_amounts"])
        if isinstance(raw_amounts, dict):
            for k, v in raw_amounts.items():
                if isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool):
                    amounts[k] = max(0, min(100, int(round(v))))
        amounts["stock"] = 0
        merged["look_amounts"] = amounts

        raw_custom = raw.get("custom_luts", [])
        if isinstance(raw_custom, list):
            merged["custom_luts"] = [item for item in raw_custom if isinstance(item, dict) and item.get("look_id")]
        merged["last_export_dir"] = str(raw.get("last_export_dir", ""))
        fmt = str(raw.get("last_export_format", "jpeg")).lower()
        merged["last_export_format"] = fmt if fmt in ("jpeg", "png") else "jpeg"
        merged["preserve_exif"] = bool(raw.get("preserve_exif", True))
        cmode = str(raw.get("compare_mode", "split"))
        merged["compare_mode"] = cmode if cmode in ("single", "before", "split", "side_by_side") else "split"
        merged["compare_a_look"] = str(raw.get("compare_a_look", "stock"))
        self.data = merged
        return self.data

    def save(self) -> None:
        self.app_data_dir.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.data, indent=2, ensure_ascii=False).encode("utf-8")
        _atomic_write_file(self.settings_path, lambda fh: fh.write(payload), allow_overwrite=True)

    def get_amount(self, look_id: str, default_amount: int = 100) -> int:
        if look_id == "stock":
            return 0
        val = self.data.get("look_amounts", {}).get(look_id, default_amount)
        return max(0, min(100, int(round(val))))

    def set_amount(self, look_id: str, amount_pct: int, *, persist: bool = True) -> None:
        if look_id == "stock":
            return
        clamped = max(0, min(100, int(round(amount_pct))))
        self.data.setdefault("look_amounts", {})[look_id] = clamped
        if persist:
            self.save()

    def reset_look_amount(self, look_id: str, default_amount: int) -> int:
        if look_id == "stock":
            return 0
        clamped = max(0, min(100, int(default_amount)))
        self.data.setdefault("look_amounts", {})[look_id] = clamped
        self.save()
        return clamped

    def reset_all_to_defaults(self, *, remove_custom_luts: bool = False) -> None:
        existing_custom = [] if remove_custom_luts else list(self.data.get("custom_luts", []))
        self.data = self._default_settings()
        self.data["custom_luts"] = existing_custom
        for item in existing_custom:
            lid = item.get("look_id")
            if lid:
                self.data["look_amounts"][lid] = int(item.get("default_amount", 100))
        self.save()


class LookManager:
    """Manages built-in frozen Looks (via DualLookSession) and validated custom .cube Looks."""

    def __init__(
        self,
        repo_root: Path | str = REPO_ROOT,
        work_root: Path | str = WORK_ROOT,
        app_data_dir: Path | str | None = None,
    ) -> None:
        self.repo_root = Path(repo_root)
        self.work_root = Path(work_root)
        self.settings = SettingsStore(app_data_dir=app_data_dir)
        # Reuses Phase 16 FIX3 DualLookSession: verifies FREEZE_SHA256SUMS.txt 13/13
        # and preloads ONLY the 2 frozen JPEG LUTs ONCE (lut_disk_read_count == 2).
        self.session = DualLookSession(repo_root=self.repo_root, work_root=self.work_root)
        self._custom_luts: dict[str, np.ndarray] = {}
        self._entries: dict[str, LookEntry] = {}
        self._order: list[str] = []
        self._init_builtin_entries()
        self._load_saved_custom_entries()

    def _init_builtin_entries(self) -> None:
        self._entries["stock"] = LookEntry(
            look_id="stock",
            display_name="STOCK",
            short_label="STOCK",
            source_type="built_in_stock",
            default_amount=0,
            grid_size=None,
            sha256_full="",
            sha256_short="Ảnh gốc",
            domain_str="—",
            cube_path=None,
            description="Ảnh gốc sạch 100% (không áp dụng LUT, 0 sai lệch pixel).",
        )
        clear_spec = LOOK_REGISTRY["clear_v5"]
        clear_cube = self.repo_root / clear_spec.jpeg_lut_rel
        clear_sha = sha256_file(clear_cube)
        clear_xmp = (self.repo_root / clear_spec.raw_xmp_rel) if clear_spec.raw_xmp_rel else None
        clear_xmp_sha = sha256_file(clear_xmp) if (clear_xmp is not None and clear_xmp.is_file()) else ""
        self._entries["clear_v5"] = LookEntry(
            look_id="clear_v5",
            display_name="HOANG CLEAR",
            short_label="CLEAR",
            source_type="built_in_frozen",
            default_amount=DEFAULT_CLEAR_AMOUNT,
            grid_size=33,
            sha256_full=clear_sha,
            sha256_short=clear_sha[:12],
            domain_str="[0..1]",
            cube_path=clear_cube,
            description="HOANG CLEAR v5 Commercial (JPEG LUT 33³, đã khóa SHA-256).",
            supports_raw_xmp=bool(clear_spec.supports_raw_xmp and clear_xmp is not None and clear_xmp.is_file()),
            raw_xmp_path=clear_xmp,
            raw_xmp_policy="FROZEN_RAW_MATCH_XMP_V5_PLUS_PHASE17D_V5_1_IN_02_LIGHTROOM_PROFILES",
            raw_xmp_sha256=clear_xmp_sha,
            engine_legacy_supports_raw_xmp=bool(clear_spec.supports_raw_xmp),
        )
        fl_spec = LOOK_REGISTRY["fl_v5"]
        fl_cube = self.repo_root / fl_spec.jpeg_lut_rel
        fl_sha = sha256_file(fl_cube)
        fl_xmp = self.repo_root / PHASE17D_FL_XMP_REL
        fl_xmp_sha = sha256_file(fl_xmp) if fl_xmp.is_file() else ""
        fl_xmp_ok = bool(fl_xmp.is_file() and fl_xmp_sha == PHASE17D_FL_XMP_EXPECTED_SHA256)
        self._entries["fl_v5"] = LookEntry(
            look_id="fl_v5",
            display_name="HOANG FL Soft Film",
            short_label="FL Film",
            source_type="built_in_frozen",
            default_amount=DEFAULT_FL_AMOUNT,
            grid_size=33,
            sha256_full=fl_sha,
            sha256_short=fl_sha[:12],
            domain_str="[0..1]",
            cube_path=fl_cube,
            description="HOANG FL-inspired v5 Soft Film (LUT JPEG 33³ đóng băng; bản dẫn xuất Lightroom XMP nằm trong 02_LIGHTROOM_PROFILES).",
            supports_raw_xmp=fl_xmp_ok,
            raw_xmp_path=fl_xmp if fl_xmp_ok else None,
            raw_xmp_policy=PHASE17D_FL_RAW_POLICY if fl_xmp_ok else "MISSING_PHASE17D_DERIVATIVE_XMP",
            raw_xmp_sha256=fl_xmp_sha if fl_xmp_ok else "",
            engine_legacy_supports_raw_xmp=bool(fl_spec.supports_raw_xmp),
        )
        self._order = ["stock", "clear_v5", "fl_v5"]

    def _load_saved_custom_entries(self) -> None:
        valid_meta: list[dict[str, Any]] = []
        changed = False
        for item in list(self.settings.data.get("custom_luts", [])):
            filename = str(item.get("filename", ""))
            look_id = str(item.get("look_id", ""))
            if not filename or not look_id or look_id in self._entries:
                changed = True
                continue
            cube_path = self.settings.custom_luts_dir / filename
            if not cube_path.is_file():
                changed = True
                continue
            try:
                size, dmin, dmax, grid, sha = validate_custom_cube(cube_path)
            except Exception:  # noqa: BLE001
                changed = True
                continue
            display_name = str(item.get("display_name") or cube_path.stem)
            entry = LookEntry(
                look_id=look_id,
                display_name=display_name,
                short_label=display_name[:18],
                source_type="custom_cube",
                default_amount=int(item.get("default_amount", 100)),
                grid_size=size,
                sha256_full=sha,
                sha256_short=sha[:12],
                domain_str=f"[{dmin[0]:g}..{dmax[0]:g}]",
                cube_path=cube_path,
                description=f"LUT .cube tùy chỉnh ({size}³, đã sao chép vào bộ nhớ ứng dụng).",
            )
            self._custom_luts[look_id] = grid
            self._entries[look_id] = entry
            self._order.append(look_id)
            valid_meta.append(item)

        if changed:
            self.settings.data["custom_luts"] = valid_meta
            self.settings.save()

    @property
    def freeze_status(self) -> dict[str, Any]:
        return self.session.freeze_status

    def list_looks(self) -> list[LookEntry]:
        return [self._entries[lid] for lid in self._order if lid in self._entries]

    def get_entry(self, look_id: str) -> LookEntry:
        if look_id not in self._entries:
            raise KeyError(f"Look không tồn tại: {look_id}")
        return self._entries[look_id]

    def get_amount(self, look_id: str) -> int:
        entry = self.get_entry(look_id)
        return self.settings.get_amount(look_id, default_amount=entry.default_amount)

    def set_amount(self, look_id: str, amount_pct: int, *, persist: bool = True) -> None:
        self.get_entry(look_id)
        self.settings.set_amount(look_id, amount_pct, persist=persist)

    def reset_look_amount(self, look_id: str) -> int:
        entry = self.get_entry(look_id)
        return self.settings.reset_look_amount(look_id, entry.default_amount)

    def reset_all_to_defaults(self) -> None:
        self.settings.reset_all_to_defaults(remove_custom_luts=False)

    def import_custom_cube(
        self,
        source_path: Path | str,
        display_name: str | None = None,
    ) -> LookEntry:
        """Validate and copy a custom .cube LUT non-destructively into app_data/custom_luts/."""
        src = Path(source_path)
        size, dmin, dmax, grid, sha = validate_custom_cube(src)

        # Deduplicate identical LUT by SHA-256
        for lid in self._order:
            existing = self._entries[lid]
            if existing.source_type == "custom_cube" and existing.sha256_full == sha:
                return existing

        self.settings.custom_luts_dir.mkdir(parents=True, exist_ok=True)
        base_tag = _sanitize_tag(src.stem, "custom_lut")
        dest = self.settings.custom_luts_dir / f"{base_tag}_{sha[:8]}.cube"
        counter = 1
        while dest.exists():
            if sha256_file(dest) == sha:
                break
            dest = self.settings.custom_luts_dir / f"{base_tag}_{sha[:8]}_{counter}.cube"
            counter += 1

        if not dest.exists():
            # Non-destructive atomic copy; NEVER touches source .cube
            raw_bytes = src.read_bytes()
            _atomic_write_file(dest, lambda fh: fh.write(raw_bytes), allow_overwrite=False)

        look_id = f"custom_{sha[:12]}"
        while look_id in self._entries:
            look_id = f"custom_{sha[:12]}_{counter}"
            counter += 1

        title = display_name.strip() if display_name and display_name.strip() else (_read_cube_title(src) or src.stem)
        entry = LookEntry(
            look_id=look_id,
            display_name=title,
            short_label=title[:18],
            source_type="custom_cube",
            default_amount=100,
            grid_size=size,
            sha256_full=sha,
            sha256_short=sha[:12],
            domain_str=f"[{dmin[0]:g}..{dmax[0]:g}]",
            cube_path=dest,
            description=f"LUT .cube tùy chỉnh ({size}³, đã sao chép an toàn từ {src.name}).",
        )
        self._custom_luts[look_id] = grid
        self._entries[look_id] = entry
        self._order.append(look_id)

        meta = {
            "look_id": look_id,
            "display_name": title,
            "filename": dest.name,
            "grid_size": size,
            "sha256": sha,
            "domain": entry.domain_str,
            "default_amount": 100,
        }
        self.settings.data.setdefault("custom_luts", []).append(meta)
        self.settings.data.setdefault("look_amounts", {})[look_id] = 100
        self.settings.save()
        return entry

    def remove_custom_look(self, look_id: str) -> bool:
        entry = self._entries.get(look_id)
        if entry is None or entry.source_type != "custom_cube":
            return False
        self._entries.pop(look_id, None)
        self._custom_luts.pop(look_id, None)
        if look_id in self._order:
            self._order.remove(look_id)
        self.settings.data["custom_luts"] = [
            item for item in self.settings.data.get("custom_luts", []) if item.get("look_id") != look_id
        ]
        self.settings.data.get("look_amounts", {}).pop(look_id, None)
        if self.settings.data.get("last_look_id") == look_id:
            self.settings.data["last_look_id"] = "stock"
        if self.settings.data.get("compare_a_look") == look_id:
            self.settings.data["compare_a_look"] = "stock"
        self.settings.save()
        if entry.cube_path and entry.cube_path.is_file() and _is_inside_dir(entry.cube_path, self.settings.custom_luts_dir):
            try:
                entry.cube_path.unlink()
            except OSError:
                pass
        return True

    def render_array(self, clean_src: np.ndarray, look_id: str, amount_pct: float) -> np.ndarray:
        """Apply Look linearly against immutable clean source (ZERO cumulative stacking)."""
        if amount_pct < 0.0 or amount_pct > 100.0 or not np.isfinite(amount_pct):
            raise ValueError(f"Cường độ phải trong khoảng [0, 100], nhận được: {amount_pct!r}")
        strength = float(amount_pct) / 100.0
        if look_id == "stock" or strength == 0.0:
            return np.array(clean_src, copy=True)

        if look_id in ("clear_v5", "fl_v5"):
            return self.session._compute_from_clean_source(clean_src, look_id, strength)

        grid = self._custom_luts.get(look_id)
        if grid is None:
            raise KeyError(f"LUT tùy chỉnh không tìm thấy: {look_id}")

        if clean_src.dtype == np.uint8:
            src_f = clean_src.astype(np.float32) / np.float32(255.0)
            graded = apply_cube_tetrahedral(src_f, grid, strength=strength)
            return np.clip(np.rint(graded * 255.0), 0, 255).astype(np.uint8)
        if clean_src.dtype == np.uint16:
            src_f = clean_src.astype(np.float32) / np.float32(65535.0)
            graded = apply_cube_tetrahedral(src_f, grid, strength=strength)
            return np.clip(np.rint(graded.astype(np.float64) * 65535.0), 0.0, 65535.0).astype(np.uint16)
        return apply_cube_tetrahedral(clean_src, grid, strength=strength)


@dataclass(frozen=True)
class RenderRequest:
    seq: int
    image_token: str
    preview_pixels: np.ndarray  # read-only reference
    look_id: str
    amount_pct: float
    compare_a_look: str
    compare_a_amount: float
    cancel_event: threading.Event
    callback: Callable[[RenderResult], None]


@dataclass(frozen=True)
class RenderResult:
    seq: int
    image_token: str
    look_id: str
    amount_pct: float
    compare_a_look: str
    compare_a_amount: float
    before_u8: np.ndarray
    after_u8: np.ndarray
    elapsed_ms: float


class RenderCoordinator:
    """Thread-safe latest-request-wins preview renderer wrapping DualLookSession."""

    def __init__(self, look_manager: LookManager) -> None:
        self.look_manager = look_manager
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._latest_seq = 0
        self._active_image_token = ""
        self._active_cancel: threading.Event | None = None
        self._pending: RenderRequest | None = None
        self._stopped = False
        self.cancelled_count = 0
        self.completed_count = 0
        self.stale_discarded_count = 0
        self._worker = threading.Thread(
            target=self._worker_loop, name="HOANGPreviewWorker", daemon=True
        )
        self._worker.start()

    def set_active_image_token(self, image_token: str) -> None:
        with self._cond:
            self._active_image_token = image_token
            self._latest_seq += 1
            if self._active_cancel is not None:
                self._active_cancel.set()
                self.cancelled_count += 1
                self._active_cancel = None
            if self._pending is not None:
                self._pending.cancel_event.set()
                self.cancelled_count += 1
                self._pending = None
            self.look_manager.session.cancel_in_flight()
            self._cond.notify_all()

    def submit(
        self,
        image: LoadedImage,
        look_id: str,
        amount_pct: float,
        compare_a_look: str,
        compare_a_amount: float,
        callback: Callable[[RenderResult], None],
    ) -> int:
        with self._cond:
            if self._stopped:
                return -1
            self._active_image_token = image.image_token
            self._latest_seq += 1
            seq = self._latest_seq
            if self._active_cancel is not None:
                self._active_cancel.set()
                self.cancelled_count += 1
            if self._pending is not None:
                self._pending.cancel_event.set()
                self.cancelled_count += 1
            ev = threading.Event()
            self._active_cancel = ev
            self._pending = RenderRequest(
                seq=seq,
                image_token=image.image_token,
                preview_pixels=image.preview_pixels,
                look_id=look_id,
                amount_pct=float(amount_pct),
                compare_a_look=compare_a_look,
                compare_a_amount=float(compare_a_amount),
                cancel_event=ev,
                callback=callback,
            )
            self.look_manager.session.cancel_in_flight()
            self._cond.notify_all()
            return seq

    def render_sync(
        self,
        image: LoadedImage,
        look_id: str,
        amount_pct: float,
        *,
        compare_a_look: str = "stock",
        compare_a_amount: float = 0.0,
    ) -> RenderResult:
        """Deterministic synchronous render via DualLookSession (built-in) or validated custom LUT."""
        t0 = time.perf_counter()
        if look_id in ("stock", "clear_v5", "fl_v5"):
            strength = 0.0 if look_id == "stock" else float(amount_pct) / 100.0
            after_u8 = self.look_manager.session.render_active(
                source_rgb=image.preview_pixels,
                look_id=look_id,
                strength=strength,
            )
        else:
            after_u8 = self.look_manager.render_array(image.preview_pixels, look_id, amount_pct)

        if compare_a_look == "stock":
            before_u8 = image.preview_pixels
        else:
            before_u8 = self.look_manager.render_array(
                image.preview_pixels, compare_a_look, compare_a_amount
            )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return RenderResult(
            seq=self.look_manager.session.render_seq,
            image_token=image.image_token,
            look_id=look_id,
            amount_pct=float(amount_pct),
            compare_a_look=compare_a_look,
            compare_a_amount=float(compare_a_amount),
            before_u8=before_u8,
            after_u8=after_u8,
            elapsed_ms=elapsed_ms,
        )

    def _worker_loop(self) -> None:
        while True:
            with self._cond:
                while self._pending is None and not self._stopped:
                    self._cond.wait()
                if self._stopped:
                    return
                req = self._pending
                self._pending = None

            if req.cancel_event.is_set():
                continue

            t0 = time.perf_counter()
            try:
                if req.look_id in ("stock", "clear_v5", "fl_v5"):
                    strength = 0.0 if req.look_id == "stock" else req.amount_pct / 100.0
                    ticket = self.look_manager.session.begin_render(
                        look_id=req.look_id,
                        strength=strength,
                        source_rgb=req.preview_pixels,
                    )
                    if req.cancel_event.is_set():
                        self.look_manager.session.cancel_in_flight()
                        continue
                    res_dict = self.look_manager.session.render_ticket(ticket)
                    if not res_dict["accepted"] or res_dict["pixels"] is None:
                        with self._lock:
                            self.stale_discarded_count += 1
                        continue
                    after_u8 = res_dict["pixels"]
                else:
                    if req.cancel_event.is_set():
                        continue
                    after_u8 = self.look_manager.render_array(
                        req.preview_pixels, req.look_id, req.amount_pct
                    )

                if req.cancel_event.is_set():
                    with self._lock:
                        self.stale_discarded_count += 1
                    continue

                if req.compare_a_look == "stock":
                    before_u8 = req.preview_pixels
                else:
                    before_u8 = self.look_manager.render_array(
                        req.preview_pixels, req.compare_a_look, req.compare_a_amount
                    )
            except RenderCancelledError:
                with self._lock:
                    self.stale_discarded_count += 1
                continue
            except Exception:  # noqa: BLE001
                continue

            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            with self._lock:
                is_current = (
                    not req.cancel_event.is_set()
                    and req.seq == self._latest_seq
                    and req.image_token == self._active_image_token
                )
                if not is_current:
                    self.stale_discarded_count += 1
                    continue
                self.completed_count += 1

            result = RenderResult(
                seq=req.seq,
                image_token=req.image_token,
                look_id=req.look_id,
                amount_pct=req.amount_pct,
                compare_a_look=req.compare_a_look,
                compare_a_amount=req.compare_a_amount,
                before_u8=before_u8,
                after_u8=after_u8,
                elapsed_ms=elapsed_ms,
            )
            req.callback(result)

    def shutdown(self) -> None:
        with self._cond:
            self._stopped = True
            if self._active_cancel is not None:
                self._active_cancel.set()
            if self._pending is not None:
                self._pending.cancel_event.set()
                self._pending = None
            self.look_manager.session.cancel_in_flight()
            self._cond.notify_all()
        self._worker.join(timeout=2.0)


def resolve_unique_output_path(
    output_dir: Path | str,
    src_path: Path | str,
    look_tag: str,
    amount_pct: int,
    ext: str,
    *,
    reserved: set[str] | None = None,
) -> Path:
    """Return a non-colliding, non-destructive output path (e.g. photo_CLEAR_75.jpg, _1, ...)."""
    out_d = Path(output_dir)
    src_p = Path(src_path)
    norm_ext = ext if ext.startswith(".") else f".{ext}"
    norm_ext = norm_ext.lower()
    if norm_ext in FORBIDDEN_RAW_EXTENSIONS:
        raise PolicyViolationError(f"Cấm ghi ra phần mở rộng RAW: {norm_ext}")

    tag = _sanitize_tag(look_tag, "LOOK")
    stem = src_p.stem
    suffix = f"_{tag}" if tag.upper() == "STOCK" else f"_{tag}_{int(round(amount_pct))}"

    idx = 0
    while True:
        name = f"{stem}{suffix}{norm_ext}" if idx == 0 else f"{stem}{suffix}_{idx}{norm_ext}"
        candidate = out_d / name
        norm_key = os.path.normcase(str(candidate.resolve(strict=False)))
        is_reserved = reserved is not None and norm_key in reserved
        if (
            not is_reserved
            and not candidate.exists()
            and not candidate.is_symlink()
            and not _paths_refer_to_same_file(src_p, candidate)
        ):
            if reserved is not None:
                reserved.add(norm_key)
            return candidate
        idx += 1


def export_single_image(
    look_manager: LookManager,
    image: LoadedImage,
    output_dir: Path | str,
    look_id: str,
    amount_pct: float,
    *,
    export_format: str = "jpeg",
    preserve_exif: bool = True,
    explicit_output_path: Path | str | None = None,
    reserved: set[str] | None = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Export one image at 100% FULL NATIVE RESOLUTION non-destructively (atomic write)."""
    if cancel_event is not None and cancel_event.is_set():
        raise RenderCancelledError("Đã hủy xuất ảnh theo yêu cầu.")
    entry = look_manager.get_entry(look_id)
    fmt = export_format.lower().strip()
    if fmt in ("jpg", "jpeg"):
        fmt = "jpeg"
        ext = ".jpg"
    elif fmt == "png":
        ext = ".png"
    else:
        raise ValueError(f"Định dạng xuất chưa hỗ trợ: {export_format!r} (chỉ JPEG hoặc PNG).")

    if image.bit_depth == 16 and fmt == "jpeg":
        raise UnsupportedBitDepthError(
            "Ảnh gốc là PNG 16-bit. Không thể xuất JPEG 8-bit tránh mất dữ liệu màu âm thầm — hãy chọn PNG 16-bit."
        )

    out_d = Path(output_dir)
    if explicit_output_path is not None:
        out_p = Path(explicit_output_path)
        if out_p.suffix.lower() in FORBIDDEN_RAW_EXTENSIONS:
            raise PolicyViolationError(f"Cấm ghi đè định dạng RAW: {out_p}")
        if _paths_refer_to_same_file(image.path, out_p):
            raise NonDestructiveViolationError(
                f"Cấm ghi đè trực tiếp lên ảnh gốc: {out_p}"
            )
        if out_p.exists() or out_p.is_symlink():
            raise NonDestructiveViolationError(
                f"Tệp đích đã tồn tại (không ghi đè): {out_p}"
            )
    else:
        out_p = resolve_unique_output_path(
            out_d,
            image.path,
            _short_look_tag(look_id, entry.display_name),
            int(round(amount_pct)),
            ext,
            reserved=reserved,
        )

    if _is_inside_dir(out_p, look_manager.repo_root / "frozen"):
        raise PolicyViolationError(f"Cấm ghi tệp xuất vào thư mục frozen/: {out_p}")

    # Full native resolution render from immutable clean source
    eff_amount = 0.0 if look_id == "stock" else float(amount_pct)
    rendered = look_manager.render_array(image.full_pixels, look_id, eff_amount)
    if cancel_event is not None and cancel_event.is_set():
        raise RenderCancelledError("Đã hủy xuất ảnh theo yêu cầu.")
    srgb_icc = get_srgb_icc_bytes()

    exif_used = False
    if rendered.dtype == np.uint16:
        if ext != ".png":
            raise UnsupportedBitDepthError("Chỉ hỗ trợ xuất PNG cho ảnh 16-bit.")
        png_bytes = _encode_png_rgb16_bytes(rendered, srgb_icc)
        if cancel_event is not None and cancel_event.is_set():
            raise RenderCancelledError("Đã hủy xuất ảnh theo yêu cầu.")
        _atomic_write_file(out_p, lambda fh: fh.write(png_bytes), allow_overwrite=False)
        out_bit_depth = 16
    else:
        u8 = rendered if rendered.dtype == np.uint8 else np.clip(np.rint(rendered * 255.0), 0, 255).astype(np.uint8)
        pil_im = Image.fromarray(u8, mode="RGB")
        save_kwargs: dict[str, Any] = {"icc_profile": srgb_icc}
        if fmt == "jpeg":
            save_kwargs.update({"format": "JPEG", "quality": 95, "subsampling": 0})
            if preserve_exif and image.exif_bytes:
                save_kwargs["exif"] = image.exif_bytes
                exif_used = True
        else:
            save_kwargs["format"] = "PNG"
        if cancel_event is not None and cancel_event.is_set():
            raise RenderCancelledError("Đã hủy xuất ảnh theo yêu cầu.")
        _atomic_write_file(out_p, lambda fh: pil_im.save(fh, **save_kwargs), allow_overwrite=False)
        out_bit_depth = 8

    return {
        "ok": True,
        "input_path": str(image.path),
        "output_path": str(out_p),
        "look_id": look_id,
        "look_name": entry.display_name,
        "amount_pct": int(round(eff_amount)),
        "width": int(rendered.shape[1]),
        "height": int(rendered.shape[0]),
        "bit_depth": out_bit_depth,
        "format": fmt,
        "has_srgb_icc": True,
        "exif_preserved": exif_used,
        "is_arw_embedded_preview": image.is_arw_embedded_preview,
        "output_sha256": sha256_file(out_p),
    }


def export_batch_images(
    look_manager: LookManager,
    input_paths: Sequence[Path | str],
    output_dir: Path | str,
    look_id: str,
    amount_pct: float,
    *,
    export_format: str = "jpeg",
    preserve_exif: bool = True,
    progress_cb: Callable[[int, int, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Batch-export images non-destructively at full native resolution with progress & cancel."""
    out_d = Path(output_dir)
    if _is_inside_dir(out_d, look_manager.repo_root / "frozen"):
        raise PolicyViolationError(f"Cấm xuất hàng loạt vào thư mục frozen/: {out_d}")
    out_d.mkdir(parents=True, exist_ok=True)

    paths = [Path(p) for p in input_paths]
    total = len(paths)
    outputs: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    reserved: set[str] = set()
    arw_embedded_count = 0
    cancelled = False

    for idx, src in enumerate(paths, start=1):
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            break
        if progress_cb is not None:
            progress_cb(idx, total, src.name)
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            break
        try:
            loaded = load_image_file(src)
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                break
            eff_fmt = export_format
            # Auto-preserve 16-bit PNG losslessly during batch instead of silent truncation
            if loaded.bit_depth == 16 and eff_fmt.lower() in ("jpg", "jpeg"):
                eff_fmt = "png"
            res = export_single_image(
                look_manager,
                loaded,
                out_d,
                look_id,
                amount_pct,
                export_format=eff_fmt,
                preserve_exif=preserve_exif,
                reserved=reserved,
                cancel_event=cancel_event,
            )
            if loaded.is_arw_embedded_preview:
                arw_embedded_count += 1
            outputs.append(res)
        except RenderCancelledError:
            cancelled = True
            break
        except Exception as exc:  # noqa: BLE001
            errors.append({"file": src.name, "path": str(src), "error": str(exc)})

    return {
        "ok": not cancelled and len(errors) == 0,
        "cancelled": cancelled,
        "total": total,
        "succeeded": len(outputs),
        "failed": len(errors),
        "arw_embedded_count": arw_embedded_count,
        "output_dir": str(out_d),
        "outputs": outputs,
        "errors": errors,
    }


__all__ = [
    "APP_NAME",
    "APP_VERSION",
    "APP_SUPPORTED_EXTENSIONS",
    "ARW_PREVIEW_BANNER",
    "DEFAULT_CLEAR_AMOUNT",
    "DEFAULT_FL_AMOUNT",
    "PREVIEW_MAX_EDGE",
    "LookEntry",
    "LoadedImage",
    "SettingsStore",
    "LookManager",
    "RenderRequest",
    "RenderResult",
    "RenderCoordinator",
    "extract_arw_embedded_preview",
    "load_image_file",
    "list_supported_images_in_folder",
    "validate_custom_cube",
    "validate_cube_file",
    "apply_lut_tetrahedral",
    "resolve_unique_output_path",
    "export_single_image",
    "export_batch_images",
    "get_srgb_icc_bytes",
    "get_default_app_data_dir",
    # Re-exported Phase 16 engine classes/exceptions
    "HOANGDualLookEngine",
    "DualLookSession",
    "RenderCancelledError",
    "NonDestructiveViolationError",
    "UnsupportedColorSpaceError",
    "UnsupportedBitDepthError",
    "PolicyViolationError",
    "FreezeIntegrityError",
]
