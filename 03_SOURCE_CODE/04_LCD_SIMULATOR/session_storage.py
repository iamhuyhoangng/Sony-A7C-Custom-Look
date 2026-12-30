"""Read-only sample image loader & isolated simulator session storage.

HARD SAFETY GUARANTEES:
- NEVER writes, modifies, renames, deletes, or creates sidecar files next to source sample images.
- ALL exported JPEGs, per-shot AF-Frame JSON metadata, and session_index.json live strictly
  inside 04_LCD_SIMULATOR/session_output/ (or a test-supplied isolated session dir).
- Playback decodes pixels from the exported JPEG file on disk (with a bounded 4-entry LRU
  preview cache keyed by path, mtime_ns, size, and target box; Zoom 100% ALWAYS crops 1:1
  native pixels directly from the full-resolution exported JPEG on disk).
- Delete ONLY operates on simulated captures strictly inside session_output/ and is HARD-BLOCKED
  when protected == True.
- ID15: NEVER fabricates or coerces invalid/non-finite/out-of-range AF coordinates; stores None + af_source="MISSING".
- ID03: Stores custom LUT provenance metadata only (NEVER copies private .cube bytes into session/public dirs).
"""
from __future__ import annotations

from collections import OrderedDict
import hashlib
import json
import math
import os
import re
import shutil
import tempfile
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageCms, ImageOps

from . import DEFAULT_SAMPLE_DIR, DEFAULT_SESSION_OUTPUT_DIR, LV_H, LV_W
from .input_dispatch import resolve_aspect_rect

SUPPORTED_SAMPLE_EXTS = frozenset({".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"})

# Explicit app-owned temp file contract (NEVER blanket-deletes arbitrary *.tmp files)
SIM_TEMP_PREFIXES: tuple[str, ...] = (
    ".a7csim_tmp_",
    ".a7csim_jpg_",
    ".a7csim_meta_",
    ".a7csim_state_",
)
_SIM_OWNER_RE = re.compile(r"_own([0-9a-fA-F]{8,16})_")
_SIM_PID_RE = re.compile(r"_pid(\d+)_")

_SRGB_ICC_BYTES: bytes | None = None


def _is_pid_alive(pid: int) -> bool:
    """Return True if process with pid is currently alive (best-effort cross-platform)."""
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def get_srgb_icc_bytes() -> bytes:
    global _SRGB_ICC_BYTES
    if _SRGB_ICC_BYTES is None:
        _SRGB_ICC_BYTES = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    return _SRGB_ICC_BYTES


def sha256_file_readonly(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class CaptureCancelledError(RuntimeError):
    """Raised when an in-flight capture export is cancelled before atomic commit."""


def _is_inside_dir(target: Path, parent: Path) -> bool:
    t = Path(os.path.normcase(str(target.resolve(strict=False))))
    p = Path(os.path.normcase(str(parent.resolve(strict=False))))
    try:
        t.relative_to(p)
        return True
    except ValueError:
        return False


def _atomic_write_bytes(
    target: Path,
    data: bytes,
    *,
    owner_tag: str = "",
    active_temps: set[Path] | None = None,
    lock: threading.RLock | None = None,
) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    prefix = f".a7csim_tmp_{owner_tag}" if owner_tag else ".a7csim_tmp_"
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=target.parent,
            prefix=prefix,
            suffix=f"{target.suffix}.tmp",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            if active_temps is not None:
                if lock is not None:
                    with lock:
                        active_temps.add(tmp_path.resolve(strict=False))
                else:
                    active_temps.add(tmp_path.resolve(strict=False))
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target)
        if active_temps is not None and tmp_path is not None:
            resolved = tmp_path.resolve(strict=False)
            if lock is not None:
                with lock:
                    active_temps.discard(resolved)
            else:
                active_temps.discard(resolved)
        tmp_path = None
    finally:
        if tmp_path is not None:
            if active_temps is not None:
                resolved = tmp_path.resolve(strict=False)
                if lock is not None:
                    with lock:
                        active_temps.discard(resolved)
                else:
                    active_temps.discard(resolved)
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _atomic_write_json(
    target: Path,
    payload: dict[str, Any],
    *,
    owner_tag: str = "",
    active_temps: set[Path] | None = None,
    lock: threading.RLock | None = None,
) -> None:
    text = json.dumps(payload, indent=2, ensure_ascii=False)
    _atomic_write_bytes(
        target,
        text.encode("utf-8"),
        owner_tag=owner_tag,
        active_temps=active_temps,
        lock=lock,
    )


def _verify_jpeg_file(
    path: Path,
    *,
    expected_size: tuple[int, int] | None = None,
) -> tuple[bool, str]:
    """Verify a JPEG file on disk is non-empty and fully decodable."""
    try:
        if not path.is_file():
            return False, "missing file"
        if path.stat().st_size <= 0:
            return False, "empty 0-byte JPEG"
        with Image.open(path) as im:
            im.load()
            w, h = im.size
            if w <= 0 or h <= 0:
                return False, f"invalid dimensions {w}x{h}"
            if expected_size is not None and (w, h) != expected_size:
                return False, f"size mismatch {w}x{h} != {expected_size[0]}x{expected_size[1]}"
        return True, ""
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def _format_shutter(val: Any) -> str:
    if val is None:
        return "1/125"
    try:
        f = float(val)
    except (TypeError, ValueError):
        return "1/125"
    if f <= 0:
        return "1/125"
    if f >= 0.5:
        if abs(f - round(f)) < 0.05:
            return f'{int(round(f))}"'
        return f'{f:.1f}"'
    denom = int(round(1.0 / f))
    return f"1/{max(1, denom)}"


def _format_aperture(val: Any) -> str:
    if val is None:
        return "F2.8"
    try:
        f = float(val)
    except (TypeError, ValueError):
        return "F2.8"
    if f <= 0:
        return "F2.8"
    if abs(f - round(f)) < 0.05:
        return f"F{int(round(f))}"
    return f"F{f:.1f}"


def _format_ev(val: Any) -> str:
    if val is None:
        return "+/-0.0"
    try:
        f = float(val)
    except (TypeError, ValueError):
        return "+/-0.0"
    if abs(f) < 0.05:
        return "+/-0.0"
    return f"{f:+.1f}"


def _parse_opt_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def validate_af_coords(
    af_x: Any,
    af_y: Any,
    af_w: Any,
    af_h: Any,
) -> tuple[float, float, float, float] | None:
    """Strictly validate AF box coordinates without coercing invalid values.

    Rejects None, bool, non-numeric, NaN, +/-Inf, and out-of-range coordinates:
      af_x in [0.0, 1.0], af_y in [0.0, 1.0], af_w in (0.0, 1.0], af_h in (0.0, 1.0].
    Returns (af_x, af_y, af_w, af_h) as finite floats if valid, else None.
    """
    ax = _parse_opt_float(af_x)
    ay = _parse_opt_float(af_y)
    aw = _parse_opt_float(af_w)
    ah = _parse_opt_float(af_h)
    if ax is None or ay is None or aw is None or ah is None:
        return None
    if not (0.0 <= ax <= 1.0 and 0.0 <= ay <= 1.0 and 0.0 < aw <= 1.0 and 0.0 < ah <= 1.0):
        return None
    return (ax, ay, aw, ah)


def has_valid_af_frame(rec: dict[str, Any] | "ShotRecord") -> bool:
    """Return True iff all 4 AF frame coordinates exist, are finite, and lie in valid bounds."""
    if isinstance(rec, ShotRecord):
        return validate_af_coords(rec.af_x, rec.af_y, rec.af_w, rec.af_h) is not None
    return validate_af_coords(
        rec.get("af_x"),
        rec.get("af_y"),
        rec.get("af_w"),
        rec.get("af_h"),
    ) is not None


def transform_af_box_for_exif(
    af_x: float,
    af_y: float,
    af_w: float,
    af_h: float,
    orientation: int,
) -> tuple[float, float, float, float]:
    """Map normalized sensor-space AF box (cx, cy, w, h) into EXIF-transposed display space.

    Follows exact PIL ImageOps.exif_transpose geometry across orientations 1..8:
      1: identity          -> (x,     y,     w, h)
      2: flip horizontal   -> (1 - x, y,     w, h)
      3: rotate 180        -> (1 - x, 1 - y, w, h)
      4: flip vertical     -> (x,     1 - y, w, h)
      5: transpose         -> (y,     x,     h, w)
      6: rotate 90 CW      -> (1 - y, x,     h, w)
      7: transverse        -> (1 - y, 1 - x, h, w)
      8: rotate 90 CCW     -> (y,     1 - x, h, w)
    """
    o = int(orientation) if orientation in (1, 2, 3, 4, 5, 6, 7, 8) else 1
    if o == 1:
        return af_x, af_y, af_w, af_h
    if o == 2:
        return 1.0 - af_x, af_y, af_w, af_h
    if o == 3:
        return 1.0 - af_x, 1.0 - af_y, af_w, af_h
    if o == 4:
        return af_x, 1.0 - af_y, af_w, af_h
    if o == 5:
        return af_y, af_x, af_h, af_w
    if o == 6:
        return 1.0 - af_y, af_x, af_h, af_w
    if o == 7:
        return 1.0 - af_y, 1.0 - af_x, af_h, af_w
    # o == 8
    return af_y, 1.0 - af_x, af_h, af_w


def resolve_playback_display_af(rec: dict[str, Any] | "ShotRecord") -> tuple[float, float, float, float] | None:
    """Return display-space (af_x, af_y, af_w, af_h) or None if AF data is missing/invalid.

    NEVER fabricates a default AF point.
    """
    if not has_valid_af_frame(rec):
        return None
    if isinstance(rec, ShotRecord):
        ax, ay, aw, ah = rec.af_x, rec.af_y, rec.af_w, rec.af_h
        space = rec.af_coord_space
        orient = rec.exif_orientation
    else:
        ax = _parse_opt_float(rec.get("af_x"))
        ay = _parse_opt_float(rec.get("af_y"))
        aw = _parse_opt_float(rec.get("af_w"))
        ah = _parse_opt_float(rec.get("af_h"))
        space = str(rec.get("af_coord_space", "display"))
        orient = int(rec.get("exif_orientation", 1) or 1)
    assert ax is not None and ay is not None and aw is not None and ah is not None
    if space == "sensor":
        return transform_af_box_for_exif(ax, ay, aw, ah, orient)
    return ax, ay, aw, ah


@dataclass(frozen=True)
class LoadedSample:
    path: Path
    name: str
    width: int
    height: int
    source_sha256: str
    exif_bytes_reset: bytes | None
    exif_orientation: int
    shutter: str
    aperture: str
    iso: str
    ev: str
    model: str
    preview_rgb_u8: np.ndarray  # inscribed in (LV_W, LV_H), read-only
    full_rgb_u8: np.ndarray     # full-res oriented uint8 RGB, read-only


@dataclass
class ShotRecord:
    shot_id: str
    jpeg_rel: str
    meta_rel: str
    source_name: str
    source_sha256: str
    look_id: str
    look_label: str
    strength_pct: int
    params: dict[str, Any]
    af_x: float | None
    af_y: float | None
    af_w: float | None
    af_h: float | None
    width: int
    height: int
    shutter: str
    aperture: str
    iso: str
    ev: str
    timestamp_utc: str
    protected: bool
    hist_luma_median: float
    calibration_excluded: bool = True
    af_source: str = "MISSING"
    af_coord_space: str = "display"
    exif_orientation: int = 1
    lut_provenance: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        valid_af = has_valid_af_frame(self)
        return {
            "shot_id": self.shot_id,
            "jpeg_rel": self.jpeg_rel,
            "meta_rel": self.meta_rel,
            "source_name": self.source_name,
            "source_sha256": self.source_sha256,
            "look_id": self.look_id,
            "look_label": self.look_label,
            "strength_pct": self.strength_pct,
            "params": dict(self.params),
            "af_x": round(float(self.af_x), 6) if (valid_af and self.af_x is not None) else None,
            "af_y": round(float(self.af_y), 6) if (valid_af and self.af_y is not None) else None,
            "af_w": round(float(self.af_w), 6) if (valid_af and self.af_w is not None) else None,
            "af_h": round(float(self.af_h), 6) if (valid_af and self.af_h is not None) else None,
            "af_source": self.af_source if valid_af else "MISSING",
            "af_coord_space": self.af_coord_space,
            "exif_orientation": int(self.exif_orientation),
            "width": int(self.width),
            "height": int(self.height),
            "shutter": self.shutter,
            "aperture": self.aperture,
            "iso": self.iso,
            "ev": self.ev,
            "timestamp_utc": self.timestamp_utc,
            "protected": bool(self.protected),
            "hist_luma_median": float(self.hist_luma_median),
            "calibration_excluded": bool(self.calibration_excluded),
            "lut_provenance": dict(self.lut_provenance) if self.lut_provenance is not None else None,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ShotRecord":
        ax = _parse_opt_float(d.get("af_x"))
        ay = _parse_opt_float(d.get("af_y"))
        aw = _parse_opt_float(d.get("af_w"))
        ah = _parse_opt_float(d.get("af_h"))
        valid_af = (
            ax is not None
            and ay is not None
            and aw is not None
            and ah is not None
            and 0.0 <= ax <= 1.0
            and 0.0 <= ay <= 1.0
            and 0.0 < aw <= 1.0
            and 0.0 < ah <= 1.0
        )
        if not valid_af:
            ax = ay = aw = ah = None
        af_src = str(d.get("af_source", "EXIF_METADATA" if valid_af else "MISSING"))
        if not valid_af:
            af_src = "MISSING"
        raw_orient = d.get("exif_orientation", 1)
        orient = int(raw_orient) if raw_orient in (1, 2, 3, 4, 5, 6, 7, 8) else 1
        raw_prov = d.get("lut_provenance")
        prov = dict(raw_prov) if isinstance(raw_prov, dict) else None
        return cls(
            shot_id=str(d["shot_id"]),
            jpeg_rel=str(d["jpeg_rel"]),
            meta_rel=str(d["meta_rel"]),
            source_name=str(d.get("source_name", "unknown")),
            source_sha256=str(d.get("source_sha256", "")),
            look_id=str(d.get("look_id", "stock")),
            look_label=str(d.get("look_label", "STOCK")),
            strength_pct=int(d.get("strength_pct", 0)),
            params=dict(d.get("params", {})),
            af_x=ax,
            af_y=ay,
            af_w=aw,
            af_h=ah,
            width=int(d.get("width", 0)),
            height=int(d.get("height", 0)),
            shutter=str(d.get("shutter", "1/125")),
            aperture=str(d.get("aperture", "F2.8")),
            iso=str(d.get("iso", "ISO 100")),
            ev=str(d.get("ev", "+/-0.0")),
            timestamp_utc=str(d.get("timestamp_utc", "")),
            protected=bool(d.get("protected", False)),
            hist_luma_median=float(d.get("hist_luma_median", 0.0)),
            calibration_excluded=bool(d.get("calibration_excluded", True)),
            af_source=af_src,
            af_coord_space=str(d.get("af_coord_space", "display")),
            exif_orientation=orient,
            lut_provenance=prov,
        )


def list_sample_images(sample_dir: Path | str = DEFAULT_SAMPLE_DIR) -> list[Path]:
    d = Path(sample_dir)
    if not d.is_dir():
        return []
    return sorted(
        p for p in d.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_SAMPLE_EXTS
    )


def load_sample_readonly(
    path: Path | str,
    *,
    preview_box: tuple[int, int] = (LV_W, LV_H),
) -> LoadedSample:
    """Strictly read-only image load with EXIF orientation & SHA-256 fingerprint."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Sample image not found: {p}")

    src_sha = sha256_file_readonly(p)

    with Image.open(p) as raw:
        raw_exif = raw.info.get("exif")
        exif_obj = raw.getexif() if raw_exif else None
        ifd = {}
        orig_orientation = 1
        if exif_obj is not None:
            try:
                raw_o = int(exif_obj.get(274, 1))
                if raw_o in (1, 2, 3, 4, 5, 6, 7, 8):
                    orig_orientation = raw_o
            except Exception:  # noqa: BLE001
                orig_orientation = 1
            try:
                ifd = exif_obj.get_ifd(0x8769)
            except Exception:  # noqa: BLE001
                ifd = {}
        shutter = _format_shutter(ifd.get(33434))
        aperture = _format_aperture(ifd.get(33437))
        iso_raw = ifd.get(34855)
        iso = f"ISO {int(iso_raw)}" if iso_raw is not None else "ISO 100"
        ev = _format_ev(ifd.get(37380))
        model = str(exif_obj.get(272, "ILCE-7C")) if exif_obj is not None else "ILCE-7C"

        exif_bytes_reset: bytes | None = None
        if raw_exif and exif_obj is not None:
            try:
                if 274 in exif_obj and int(exif_obj[274]) != 1:
                    exif_obj[274] = 1
                    exif_bytes_reset = exif_obj.tobytes()
                else:
                    exif_bytes_reset = raw_exif
            except Exception:  # noqa: BLE001
                exif_bytes_reset = None

        oriented = ImageOps.exif_transpose(raw).convert("RGB")
        full_arr = np.array(oriented, dtype=np.uint8, copy=True)
        fw, fh = oriented.size
        _, _, pw, ph = resolve_aspect_rect(preview_box[0], preview_box[1], fw, fh)
        prev_im = oriented.resize((pw, ph), Image.Resampling.LANCZOS)
        prev_arr = np.array(prev_im, dtype=np.uint8, copy=True)
        del prev_im, oriented

    full_arr.flags.writeable = False
    prev_arr.flags.writeable = False

    return LoadedSample(
        path=p,
        name=p.name,
        width=fw,
        height=fh,
        source_sha256=src_sha,
        exif_bytes_reset=exif_bytes_reset,
        exif_orientation=orig_orientation,
        shutter=shutter,
        aperture=aperture,
        iso=iso,
        ev=ev,
        model=model,
        preview_rgb_u8=prev_arr,
        full_rgb_u8=full_arr,
    )


class SessionStorage:
    """Manages captured JPEGs & AF Frame metadata strictly inside session_output/."""

    def __init__(self, output_dir: Path | str = DEFAULT_SESSION_OUTPUT_DIR) -> None:
        self._lock = threading.RLock()
        self.output_dir = Path(output_dir).resolve(strict=False)
        self.captures_dir = self.output_dir / "captures"
        self.quarantine_dir = self.output_dir / "quarantine"
        self.index_path = self.output_dir / "session_index.json"
        self.session_owner_id: str = uuid.uuid4().hex[:12]
        self._owner_tag: str = f"own{self.session_owner_id}_pid{os.getpid()}_"
        self._active_temp_files: set[Path] = set()
        self.shots: list[ShotRecord] = []
        self._next_seq: int = 1
        self.last_playback_disk_read_path: str = ""
        self.last_playback_disk_read_count: int = 0
        self.playback_cache_hits: int = 0
        self._playback_cache_max_entries: int = 4
        self._playback_preview_cache: OrderedDict[
            tuple[str, int, int, tuple[int, int]],
            tuple[np.ndarray, tuple[int, int]],
        ] = OrderedDict()
        self.last_zoom_source_size: tuple[int, int] = (0, 0)
        self.last_zoom_crop_box: tuple[int, int, int, int] = (0, 0, 0, 0)
        self._simulate_export_error: str | None = None
        self._simulate_corrupt_jpeg: bool = False
        self.recovery_warnings: list[str] = []
        self.quarantined_files: list[str] = []
        self.storage_error: str = ""
        try:
            self.output_dir.mkdir(parents=True, exist_ok=True)
            self.captures_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.storage_error = f"Session output dir unwritable: {exc}"
            self.recovery_warnings.append(self.storage_error)
            return
        self.cleanup_temp_files()
        self._load_index()

    def _is_owned_cleanable_temp(self, p: Path) -> bool:
        """Return True ONLY for simulator-owned orphaned temp files safe to remove.

        Preserves:
        - Any user or unknown *.tmp file (lacking explicit .a7csim_* prefix)
        - Any symlink (never unlinks symlinks)
        - Any temp file currently open/in-use by this SessionStorage instance
        - Any temp file tagged with a different live session's active PID
        """
        if p.is_symlink() or not p.is_file():
            return False
        if not _is_inside_dir(p, self.output_dir):
            return False
        name = p.name
        if not (name.endswith(".tmp") and any(name.startswith(pfx) for pfx in SIM_TEMP_PREFIXES)):
            return False
        resolved = p.resolve(strict=False)
        with self._lock:
            if resolved in self._active_temp_files:
                return False
        m_own = _SIM_OWNER_RE.search(name)
        m_pid = _SIM_PID_RE.search(name)
        if m_own is not None and m_own.group(1) != self.session_owner_id:
            # Temp file belongs to another session instance: preserve if its process is still alive
            if m_pid is not None and _is_pid_alive(int(m_pid.group(1))):
                return False
            # If no PID tag accompanies a different owner id, conservatively preserve it
            if m_pid is None:
                return False
        return True

    def cleanup_temp_files(self) -> int:
        """Remove ONLY orphaned simulator-owned temp files strictly inside output_dir.

        NEVER deletes arbitrary user *.tmp files, unknown files, other active sessions'
        temp files, or currently open/in-use temp files.
        """
        removed = 0
        for folder in (self.output_dir, self.captures_dir):
            if not folder.is_dir():
                continue
            for p in list(folder.iterdir()):
                if not self._is_owned_cleanable_temp(p):
                    continue
                try:
                    p.unlink()
                    removed += 1
                except OSError:
                    # File may be open/locked by OS; skip safely
                    pass
        return removed

    def _quarantine_file(self, path: Path, reason: str) -> Path | None:
        """Move a corrupt simulator metadata/index file into quarantine/ without deleting unknown files."""
        if not path.is_file() or not _is_inside_dir(path, self.output_dir):
            return None
        try:
            self.quarantine_dir.mkdir(parents=True, exist_ok=True)
            dest = self.quarantine_dir / path.name
            idx = 1
            while dest.exists():
                dest = self.quarantine_dir / f"{path.stem}_{idx}{path.suffix}"
                idx += 1
            shutil.move(str(path), str(dest))
            self.quarantined_files.append(dest.name)
            self.recovery_warnings.append(f"Quarantined {path.name}: {reason}")
            return dest
        except OSError as exc:
            self.recovery_warnings.append(f"Failed to quarantine {path.name}: {exc}")
            return None

    def inject_export_error(self, message: str | None) -> None:
        """Fault hook to test export I/O error recovery cleanly."""
        with self._lock:
            self._simulate_export_error = message

    def inject_corrupt_jpeg(self, enabled: bool) -> None:
        """Fault hook to test pre-commit JPEG decode verification."""
        with self._lock:
            self._simulate_corrupt_jpeg = bool(enabled)

    @staticmethod
    def _extract_seq_num(shot_id: str) -> int:
        if shot_id.startswith("SIM_"):
            parts = shot_id.split("_")
            if len(parts) >= 2 and parts[1].isdigit():
                return int(parts[1])
        return 0

    def _scan_valid_capture_pairs(self) -> tuple[list[ShotRecord], int]:
        """Scan captures/ for valid per-shot JSON+JPEG pairs; quarantine corrupt shot JSONs."""
        rebuilt: list[ShotRecord] = []
        max_num = 0
        if not self.captures_dir.is_dir():
            return rebuilt, max_num

        for meta_path in sorted(self.captures_dir.glob("*.json")):
            if not _is_inside_dir(meta_path, self.output_dir):
                continue
            try:
                raw_obj = json.loads(meta_path.read_text(encoding="utf-8"))
                if not isinstance(raw_obj, dict) or "shot_id" not in raw_obj or "jpeg_rel" not in raw_obj:
                    raise ValueError("invalid shot metadata schema")
                rec = ShotRecord.from_dict(raw_obj)
            except Exception as exc:  # noqa: BLE001
                self._quarantine_file(meta_path, f"corrupt shot metadata ({exc})")
                continue

            jpg_path = (self.output_dir / rec.jpeg_rel).resolve(strict=False)
            if not _is_inside_dir(jpg_path, self.output_dir):
                self._quarantine_file(meta_path, "jpeg_rel outside session_output")
                continue
            ok_jpg, jpg_err = _verify_jpeg_file(jpg_path)
            if not ok_jpg:
                self._quarantine_file(meta_path, f"missing/corrupt JPEG ({jpg_err})")
                if jpg_path.is_file() and _is_inside_dir(jpg_path, self.output_dir):
                    self._quarantine_file(jpg_path, f"corrupt JPEG ({jpg_err})")
                continue
            rebuilt.append(rec)
            max_num = max(max_num, self._extract_seq_num(rec.shot_id))

        # Quarantine any orphaned corrupt simulator JPEG (SIM_*.jpg) without touching unknown-source files
        valid_jpg_names = {Path(r.jpeg_rel).name for r in rebuilt}
        for jpg_path in sorted(self.captures_dir.glob("SIM_*.jpg")):
            if jpg_path.name in valid_jpg_names:
                continue
            if not _is_inside_dir(jpg_path, self.output_dir) or jpg_path.is_symlink():
                continue
            ok_jpg, jpg_err = _verify_jpeg_file(jpg_path)
            if not ok_jpg:
                self._quarantine_file(jpg_path, f"corrupt orphan simulator JPEG ({jpg_err})")
        return rebuilt, max_num

    def _load_index(self) -> None:
        rebuilt_needed = False
        loaded: list[ShotRecord] = []
        max_num = 0
        index_next_seq = 1

        if not self.index_path.is_file():
            rebuilt_needed = True
        else:
            try:
                data = json.loads(self.index_path.read_text(encoding="utf-8"))
                if not isinstance(data, dict) or not isinstance(data.get("shots", []), list):
                    raise ValueError("session_index.json root or shots is invalid")
                raw_shots = data.get("shots", [])
                seen_ids: set[str] = set()
                for item in raw_shots:
                    if not isinstance(item, dict):
                        rebuilt_needed = True
                        continue
                    try:
                        rec = ShotRecord.from_dict(item)
                    except Exception:  # noqa: BLE001
                        rebuilt_needed = True
                        continue
                    if rec.shot_id in seen_ids:
                        rebuilt_needed = True
                        continue
                    jpg_path = (self.output_dir / rec.jpeg_rel).resolve(strict=False)
                    if not _is_inside_dir(jpg_path, self.output_dir):
                        rebuilt_needed = True
                        continue
                    ok_jpg, _ = _verify_jpeg_file(jpg_path)
                    if not ok_jpg:
                        rebuilt_needed = True
                        continue
                    loaded.append(rec)
                    seen_ids.add(rec.shot_id)
                    max_num = max(max_num, self._extract_seq_num(rec.shot_id))
                index_next_seq = int(data.get("next_seq", max_num + 1))
            except Exception as exc:  # noqa: BLE001
                self._quarantine_file(self.index_path, f"corrupt session_index.json ({exc})")
                loaded = []
                max_num = 0
                index_next_seq = 1
                rebuilt_needed = True

        # Always scan captures/ to quarantine corrupt per-shot JSONs and recover any unindexed valid pairs
        scanned, scan_max = self._scan_valid_capture_pairs()
        max_num = max(max_num, scan_max)
        if rebuilt_needed:
            self.shots = scanned
            self._next_seq = max(index_next_seq, max_num + 1)
            if scanned or self.quarantined_files:
                try:
                    self._save_index()
                except OSError as exc:
                    self.recovery_warnings.append(f"Index rebuild save skipped: {exc}")
        else:
            existing_ids = {s.shot_id for s in loaded}
            added = False
            for rec in scanned:
                if rec.shot_id not in existing_ids:
                    loaded.append(rec)
                    existing_ids.add(rec.shot_id)
                    added = True
            self.shots = loaded
            self._next_seq = max(index_next_seq, max_num + 1)
            if added:
                try:
                    self._save_index()
                except OSError as exc:
                    self.recovery_warnings.append(f"Index sync save skipped: {exc}")

    def _save_index(self) -> None:
        payload = {
            "schema_version": 2,
            "simulator": "Sony ILCE-7C Offline LCD Simulator (Phase 20 / Dec 29)",
            "real_camera_deployment": "NO-GO",
            "isp_sync_gate": 0,
            "next_seq": self._next_seq,
            "shots": [s.to_dict() for s in self.shots],
        }
        _atomic_write_json(
            self.index_path,
            payload,
            owner_tag=self._owner_tag,
            active_temps=self._active_temp_files,
            lock=self._lock,
        )

    def get_jpeg_path(self, record: ShotRecord) -> Path:
        p = (self.output_dir / record.jpeg_rel).resolve(strict=False)
        if not _is_inside_dir(p, self.output_dir):
            raise PermissionError(f"Refusing path outside session_output: {p}")
        return p

    def get_meta_path(self, record: ShotRecord) -> Path:
        p = (self.output_dir / record.meta_rel).resolve(strict=False)
        if not _is_inside_dir(p, self.output_dir):
            raise PermissionError(f"Refusing path outside session_output: {p}")
        return p

    def export_capture(
        self,
        *,
        pixels_u8: np.ndarray,
        sample: LoadedSample,
        look_id: str,
        look_label: str,
        strength_pct: int,
        params: dict[str, Any],
        af_x: float | None,
        af_y: float | None,
        af_w: float | None,
        af_h: float | None,
        hist_luma_median: float,
        protected: bool = False,
        cancel_event: threading.Event | None = None,
        af_source: str = "SIMULATOR_USER_AF",
        af_coord_space: str = "display",
        lut_provenance: dict[str, Any] | None = None,
    ) -> ShotRecord:
        """Atomically export a real full-res JPEG + metadata JSON inside session_output/."""
        if cancel_event is not None and cancel_event.is_set():
            raise CaptureCancelledError("cancelled_before_export")

        with self._lock:
            if self._simulate_export_error is not None:
                raise OSError(self._simulate_export_error)
            seq = self._next_seq
            self._next_seq = seq + 1

        if look_id.startswith("custom:"):
            tag = f"CUST{strength_pct}"
        else:
            tag = {
                "stock": "STOCK",
                "clear_v5": "CLEAR75" if strength_pct == 75 else f"CLEAR{strength_pct}",
                "fl_v5": f"FL{strength_pct}",
            }.get(look_id, look_id.upper()[:12])
        shot_id = f"SIM_{seq:04d}_{tag}"
        jpeg_rel = f"captures/{shot_id}.jpg"
        meta_rel = f"captures/{shot_id}.json"
        jpeg_path = self.output_dir / jpeg_rel
        meta_path = self.output_dir / meta_rel

        if not _is_inside_dir(jpeg_path, self.output_dir) or not _is_inside_dir(meta_path, self.output_dir):
            raise PermissionError("Export path escaped session_output")

        h, w, _ = pixels_u8.shape
        img = Image.fromarray(pixels_u8, mode="RGB")
        icc = get_srgb_icc_bytes()

        self.captures_dir.mkdir(parents=True, exist_ok=True)
        tmp_jpg: Path | None = None
        tmp_meta: Path | None = None
        jpeg_committed = False
        meta_committed = False
        shot_appended = False
        committed_all = False
        try:
            if cancel_event is not None and cancel_event.is_set():
                raise CaptureCancelledError("cancelled_before_jpeg_tmp")

            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=self.captures_dir,
                prefix=f".a7csim_jpg_{self._owner_tag}",
                suffix=".jpg.tmp",
                delete=False,
            ) as fh:
                tmp_jpg = Path(fh.name)
                with self._lock:
                    self._active_temp_files.add(tmp_jpg.resolve(strict=False))
                save_kw: dict[str, Any] = {
                    "format": "JPEG",
                    "quality": 95,
                    "subsampling": 0,
                    "icc_profile": icc,
                }
                if sample.exif_bytes_reset:
                    save_kw["exif"] = sample.exif_bytes_reset
                img.save(fh, **save_kw)
                fh.flush()
                os.fsync(fh.fileno())
            del img

            if self._simulate_corrupt_jpeg and tmp_jpg is not None:
                tmp_jpg.write_bytes(b"\xff\xd8\xff\xe0CORRUPT_TRUNCATED")

            # Verify written temp JPEG is non-empty and fully decodable BEFORE committing
            ok_verify, verify_err = _verify_jpeg_file(tmp_jpg, expected_size=(int(w), int(h)))
            if not ok_verify:
                raise OSError(f"Written JPEG failed decode verification: {verify_err}")

            if cancel_event is not None and cancel_event.is_set():
                raise CaptureCancelledError("cancelled_after_jpeg_encode")

            # Strictly validate AF coordinates: NEVER coerce NaN/Inf/out-of-range into fake AF
            valid_af = validate_af_coords(af_x, af_y, af_w, af_h)
            record = ShotRecord(
                shot_id=shot_id,
                jpeg_rel=jpeg_rel,
                meta_rel=meta_rel,
                source_name=sample.name,
                source_sha256=sample.source_sha256,
                look_id=look_id,
                look_label=look_label,
                strength_pct=int(strength_pct),
                params=dict(params),
                af_x=valid_af[0] if valid_af is not None else None,
                af_y=valid_af[1] if valid_af is not None else None,
                af_w=valid_af[2] if valid_af is not None else None,
                af_h=valid_af[3] if valid_af is not None else None,
                width=int(w),
                height=int(h),
                shutter=sample.shutter,
                aperture=sample.aperture,
                iso=sample.iso,
                ev=sample.ev,
                timestamp_utc=datetime.now(timezone.utc).isoformat(),
                protected=bool(protected),
                hist_luma_median=float(hist_luma_median),
                calibration_excluded=True,
                af_source=af_source if valid_af is not None else "MISSING",
                af_coord_space=af_coord_space,
                exif_orientation=sample.exif_orientation,
                lut_provenance=dict(lut_provenance) if lut_provenance is not None else None,
            )
            meta_bytes = json.dumps(record.to_dict(), indent=2, ensure_ascii=False).encode("utf-8")
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=self.captures_dir,
                prefix=f".a7csim_meta_{self._owner_tag}",
                suffix=".json.tmp",
                delete=False,
            ) as mfh:
                tmp_meta = Path(mfh.name)
                with self._lock:
                    self._active_temp_files.add(tmp_meta.resolve(strict=False))
                mfh.write(meta_bytes)
                mfh.flush()
                os.fsync(mfh.fileno())

            with self._lock:
                if cancel_event is not None and cancel_event.is_set():
                    raise CaptureCancelledError("cancelled_before_atomic_replace")
                if self._simulate_export_error is not None:
                    raise OSError(self._simulate_export_error)
                os.replace(tmp_jpg, jpeg_path)
                self._active_temp_files.discard(tmp_jpg.resolve(strict=False))
                tmp_jpg = None
                jpeg_committed = True
                os.replace(tmp_meta, meta_path)
                self._active_temp_files.discard(tmp_meta.resolve(strict=False))
                tmp_meta = None
                meta_committed = True
                self.shots.append(record)
                shot_appended = True
                self._save_index()
                committed_all = True
            return record
        except BaseException:
            if tmp_jpg is not None:
                with self._lock:
                    self._active_temp_files.discard(tmp_jpg.resolve(strict=False))
                try:
                    tmp_jpg.unlink()
                except OSError:
                    pass
            if tmp_meta is not None:
                with self._lock:
                    self._active_temp_files.discard(tmp_meta.resolve(strict=False))
                try:
                    tmp_meta.unlink()
                except OSError:
                    pass
            if not committed_all:
                if shot_appended:
                    with self._lock:
                        if self.shots and self.shots[-1].shot_id == shot_id:
                            self.shots.pop()
                if jpeg_committed:
                    self._invalidate_playback_cache_path(jpeg_path)
                    try:
                        jpeg_path.unlink()
                    except OSError:
                        pass
                if meta_committed:
                    try:
                        meta_path.unlink()
                    except OSError:
                        pass
                with self._lock:
                    if self._next_seq == seq + 1:
                        self._next_seq = seq
            raise

    def clear_playback_cache(self) -> None:
        """Clear bounded LRU warm-playback preview cache (forces next load from disk)."""
        with self._lock:
            self._playback_preview_cache.clear()

    def _invalidate_playback_cache_path(self, jpg_path: Path) -> None:
        key_path = str(jpg_path)
        with self._lock:
            stale = [k for k in self._playback_preview_cache if k[0] == key_path]
            for k in stale:
                self._playback_preview_cache.pop(k, None)

    def load_playback_image_from_disk(
        self,
        record: ShotRecord,
        *,
        box: tuple[int, int] = (LV_W, LV_H),
        use_cache: bool = True,
    ) -> tuple[np.ndarray, tuple[int, int]]:
        """Read playback JPEG FROM DISK with bounded LRU cache (max 4 preview frames).

        Cache key includes (path, mtime_ns, size, box) so any on-disk change or first read
        strictly decodes from disk and increments last_playback_disk_read_count.
        """
        jpg_path = self.get_jpeg_path(record)
        if not jpg_path.is_file():
            raise FileNotFoundError(f"Playback JPEG missing on disk: {jpg_path.name}")

        st = jpg_path.stat()
        cache_key = (str(jpg_path), int(st.st_mtime_ns), int(st.st_size), (int(box[0]), int(box[1])))
        if use_cache:
            with self._lock:
                cached = self._playback_preview_cache.get(cache_key)
                if cached is not None:
                    self._playback_preview_cache.move_to_end(cache_key)
                    self.playback_cache_hits += 1
                    self.last_playback_disk_read_path = str(jpg_path)
                    arr_cached, fsize_cached = cached
                    return np.array(arr_cached, dtype=np.uint8, copy=True), fsize_cached

        with Image.open(jpg_path) as im:
            oriented = ImageOps.exif_transpose(im).convert("RGB")
            fw, fh = oriented.size
            _, _, rw, rh = resolve_aspect_rect(box[0], box[1], fw, fh)
            scaled = oriented.resize((rw, rh), Image.Resampling.LANCZOS)
            arr = np.array(scaled, dtype=np.uint8, copy=True)
            del scaled, oriented

        if use_cache:
            cached_ro = np.array(arr, dtype=np.uint8, copy=True)
            cached_ro.flags.writeable = False
            with self._lock:
                self._playback_preview_cache[cache_key] = (cached_ro, (fw, fh))
                self._playback_preview_cache.move_to_end(cache_key)
                while len(self._playback_preview_cache) > self._playback_cache_max_entries:
                    self._playback_preview_cache.popitem(last=False)

        self.last_playback_disk_read_path = str(jpg_path)
        self.last_playback_disk_read_count += 1
        return arr, (fw, fh)

    def load_zoom_100_crop_from_disk(
        self,
        record: ShotRecord,
        *,
        center_norm_x: float,
        center_norm_y: float,
        viewport_w: int = LV_W,
        viewport_h: int = LV_H,
    ) -> tuple[np.ndarray, tuple[int, int], tuple[int, int, int, int]]:
        """True 1:1 native pixel crop directly from FULL-RESOLUTION exported JPEG on disk."""
        jpg_path = self.get_jpeg_path(record)
        if not jpg_path.is_file():
            raise FileNotFoundError(f"Full-res JPEG missing on disk: {jpg_path.name}")

        with Image.open(jpg_path) as im:
            oriented = ImageOps.exif_transpose(im).convert("RGB")
            fw, fh = oriented.size
            cw = min(viewport_w, fw)
            ch = min(viewport_h, fh)
            cx = int(round(max(0.0, min(1.0, center_norm_x)) * fw))
            cy = int(round(max(0.0, min(1.0, center_norm_y)) * fh))
            x0 = max(0, min(fw - cw, cx - cw // 2))
            y0 = max(0, min(fh - ch, cy - ch // 2))
            x1 = x0 + cw
            y1 = y0 + ch
            crop_im = oriented.crop((x0, y0, x1, y1))
            if cw != viewport_w or ch != viewport_h:
                canvas = Image.new("RGB", (viewport_w, viewport_h), (0, 0, 0))
                canvas.paste(crop_im, ((viewport_w - cw) // 2, (viewport_h - ch) // 2))
                arr = np.array(canvas, dtype=np.uint8, copy=True)
                del canvas
            else:
                arr = np.array(crop_im, dtype=np.uint8, copy=True)
            del crop_im, oriented

        self.last_playback_disk_read_path = str(jpg_path)
        self.last_playback_disk_read_count += 1
        self.last_zoom_source_size = (fw, fh)
        self.last_zoom_crop_box = (x0, y0, x1, y1)
        return arr, (fw, fh), (x0, y0, x1, y1)

    def read_shot_meta_from_disk(self, record: ShotRecord) -> dict[str, Any]:
        meta_path = self.get_meta_path(record)
        return json.loads(meta_path.read_text(encoding="utf-8"))

    def toggle_protect(self, index: int) -> bool:
        with self._lock:
            if not (0 <= index < len(self.shots)):
                raise IndexError("No shot selected")
            rec = self.shots[index]
            rec.protected = not rec.protected
            _atomic_write_json(self.get_meta_path(rec), rec.to_dict())
            self._save_index()
            return rec.protected

    def set_protect(self, index: int, value: bool) -> bool:
        with self._lock:
            if not (0 <= index < len(self.shots)):
                raise IndexError("No shot selected")
            rec = self.shots[index]
            rec.protected = bool(value)
            _atomic_write_json(self.get_meta_path(rec), rec.to_dict())
            self._save_index()
            return rec.protected

    def delete_shot(self, index: int) -> tuple[bool, str]:
        """Delete a simulated capture strictly inside session_output/."""
        with self._lock:
            if not (0 <= index < len(self.shots)):
                return False, "No shot to delete."
            rec = self.shots[index]
            if rec.protected:
                return False, f"PROTECTED: {rec.shot_id} delete blocked!"

            jpg_path = self.get_jpeg_path(rec)
            meta_path = self.get_meta_path(rec)
            if not _is_inside_dir(jpg_path, self.output_dir) or not _is_inside_dir(meta_path, self.output_dir):
                return False, "Security error: path outside session_output."

            if jpg_path.exists():
                jpg_path.unlink()
            if meta_path.exists():
                meta_path.unlink()
            self._invalidate_playback_cache_path(jpg_path)
            self.shots.pop(index)
            self._save_index()
            return True, f"Deleted sim shot {rec.shot_id}"
