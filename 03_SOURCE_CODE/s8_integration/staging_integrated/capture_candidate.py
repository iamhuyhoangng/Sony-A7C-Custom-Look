"""VM_STAGING_UNMERGED (S7 rearchitecture + S8-A stat fail-safe):
capture candidate.

SIMULATOR_CONTRACT_PENDING_BODY_VERIFY; 0/18 body-verified; REAL CAMERA
NO-GO; isp_sync_gate=0. VM only. No laptop/camera/client/Yichen/
validator/Phase23/movie; colour/LUT/tone math frozen bit-exact.

S7 (one rearchitecture, replaces S4/S5 salvage+freeze+pool patches):
- Render ownership: source and .cube LUT are ALWAYS copied into owned
  contiguous private NumPy arrays (writeable=False) at the capture
  boundary; no mmap/shared aliasing, no truly-immutable sharing proof.
  Tetrahedral apply and tone deltas are INTERNAL (tetra_fast /
  tone_internal); no caller callback/buffer/override injection
  (no apply_cube_fn/tone_fn/out_buffer/progress_cb/zero_copy_stock,
  params are plain data frozen to ToneParams). Scratch is local to
  the render/call lifecycle; no shared BufferPool/scratch pool.
  Chunk rows only {16,32,48,64}, default 32, typed InvalidChunkRows.
- JSON ownership: ONE strict parser (strict_json) for index/meta;
  no salvage parse of protected-rel/epoch/tombstone evidence.
  Duplicate keys at all depths, NaN/Infinity, bool-as-int, string
  epoch, int/float overflow and file-size bounds are rejected.
  Strict-invalid index, or strict-invalid/non-regular meta-or-jpeg
  with no valid index authority for that shot and no readable
  unprotected complete pair, => FAIL-SAFE PROTECT (refuse delete,
  protected tombstone, explicit unprotect exit) + structured
  quarantine event, zero unlink. (Under a valid index record that
  is itself unprotected, the index is the authority: a strict-
  invalid meta is quarantined/healed from the index instead.)
  Invalid
  epoch alone sanitises to 0 without crash, protect preserved.
- S8-A stat fail-safe: only ENOENT/ENOTDIR mean absent. Any other
  lstat/iterdir OSError (EACCES/EPERM/EIO/ELOOP/...) is a typed
  stat_error/scan_error => FAIL-SAFE PROTECT tombstone (record-only
  when a directory scan fails): no orphan quarantine, no shot_id
  release, no delete=True, nothing moved over an unknown entry.
  The shot stays live/protected until the error clears AND an
  explicit unprotect exits the tombstone. Record-only shot_ids in a
  strict-invalid index are likewise tombstoned (fail-safe-only id
  enumeration; never used to unprotect or delete).
- SafeExporter (unchanged contracts): flock commit serialisation,
  strict index schema, quarantine-by-rename recovery, protected/
  delete semantics, modal identity binding in playback/integrated.
"""
from __future__ import annotations

import errno
import hashlib
import math
import secrets
import stat
import sys
import time
import contextlib
import io
import json
import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

_PORTABLE_LOCK_PARENT = str(Path(__file__).resolve().parents[1])
if _PORTABLE_LOCK_PARENT not in sys.path:
    sys.path.append(_PORTABLE_LOCK_PARENT)
try:
    from portable_lock import (
        ConcurrentWriteError as ConcurrentWriteError,
        LOCK_BACKEND as _LOCK_BACKEND,
        LockLostError as LockLostError,
        assert_lock_held as _assert_lock_held,
        file_sha256_or_none as _file_sha256_or_none,
        release_lock_fd as _release_lock_fd,
        try_lock_exclusive as _try_lock_exclusive,
        verify_lock_held as _verify_lock_held,
    )
except ImportError:
    class LockLostError(RuntimeError):
        pass

    class ConcurrentWriteError(RuntimeError):
        pass

    try:
        import fcntl as _fcntl
    except ImportError:
        _fcntl = None  # type: ignore[assignment]
    try:
        import msvcrt as _msvcrt
    except ImportError:
        _msvcrt = None  # type: ignore[assignment]
    _LOCK_BACKEND = "fcntl" if _fcntl is not None else ("msvcrt" if _msvcrt is not None else None)

    def _verify_lock_held(lock_path, fd: int) -> bool:
        try:
            st_path = os.lstat(lock_path)
            st_fd = os.fstat(fd)
        except OSError:
            return False
        return stat.S_ISREG(st_path.st_mode) and (st_path.st_ino, st_path.st_dev) == (st_fd.st_ino, st_fd.st_dev)

    def _assert_lock_held(lock_path, fd: int) -> None:
        if not _verify_lock_held(lock_path, fd):
            raise LockLostError(f"lock ownership lost: {lock_path}")

    def _file_sha256_or_none(path):
        try:
            st = os.lstat(path)
        except FileNotFoundError:
            return None
        if not stat.S_ISREG(st.st_mode):
            raise OSError(errno.EINVAL, f"not a regular file: {path}")
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    def _try_lock_exclusive(fd: int) -> None:
        if _fcntl is not None:
            _fcntl.flock(fd, _fcntl.LOCK_EX | _fcntl.LOCK_NB)
            return
        if _msvcrt is not None:
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                _msvcrt.locking(fd, _msvcrt.LK_NBLCK, 1)
                return
            except OSError as exc:
                if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise BlockingIOError(errno.EAGAIN, "lock busy") from exc
                raise
        raise OSError("no file lock backend available")

    def _release_lock_fd(fd: int) -> None:
        try:
            if _fcntl is not None:
                _fcntl.flock(fd, _fcntl.LOCK_UN)
            elif _msvcrt is not None:
                os.lseek(fd, 0, os.SEEK_SET)
                _msvcrt.locking(fd, _msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        finally:
            try:
                os.close(fd)
            except OSError:
                pass

_UNSET = object()

import numpy as np
from PIL import Image

from strict_json import (StrictJsonError, epoch_valid,
                         parse_strict_json_bytes,
                         read_strict_json_file, sanitize_epoch)
from tetra_fast import apply_cube_tetrahedral_fast
from tone_internal import (ToneParams, apply_tone_deltas_u8,
                           freeze_tone_params)

RAW_EXTENSIONS = frozenset({
    ".arw", ".raw", ".dng", ".sr2", ".srf", ".cr2", ".cr3",
    ".nef", ".raf", ".orf", ".rw2",
})
_SHOT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,63}$")
DEFAULT_CHUNK_ROWS = 32
# S7 chunk contract: only these heights, default 32. Anything else
# (incl. bool/str/float/128/256) is a typed InvalidChunkRows.
ALLOWED_CHUNK_ROWS = (16, 32, 48, 64)


class InvalidChunkRows(TypeError, ValueError):
    """Typed chunk_rows refusal (both TypeError and ValueError)."""
    code = "INVALID_CHUNK_ROWS"

    def to_dict(self):
        return {"error": "InvalidChunkRows", "code": self.code,
                "message": str(self),
                "allowed": list(ALLOWED_CHUNK_ROWS)}


def validate_chunk_rows(chunk_rows) -> int:
    if type(chunk_rows) is not int or chunk_rows not in ALLOWED_CHUNK_ROWS:
        raise InvalidChunkRows(
            f"chunk_rows must be one of {ALLOWED_CHUNK_ROWS}, "
            f"got {chunk_rows!r}")
    return chunk_rows


class CaptureCancelled(RuntimeError):
    pass


class CaptureBusy(RuntimeError):
    """max_in_flight=1 already occupied; shutter press rejected, not queued."""


class DuplicateShot(RuntimeError):
    code = "DUPLICATE_SHOT"
    def to_dict(self):
        return {"error": "DuplicateShot", "code": self.code, "message": str(self)}


class CorruptIndex(RuntimeError):
    code = "CORRUPT_INDEX"
    def to_dict(self):
        return {"error": "CorruptIndex", "code": self.code, "message": str(self)}


class ExporterNotFound(RuntimeError):
    """Shot is not in the exporter index/captures (typed, fail-closed)."""
    code = "EXPORTER_NOT_FOUND"
    def to_dict(self):
        return {"error": "ExporterNotFound", "code": self.code,
                "message": str(self)}


class ExportLockTimeout(RuntimeError):
    """Index flock not acquired within timeout; fail-closed, no commit."""
    code = "EXPORT_LOCK_TIMEOUT"
    def to_dict(self):
        return {"error": "ExportLockTimeout", "code": self.code,
                "message": str(self)}


class StatUnreadable(CorruptIndex):
    """S8-A typed stat/scan failure (EACCES/EPERM/EIO/ELOOP/...).

    Only ENOENT/ENOTDIR mean absent; every other OSError from lstat
    or iterdir is unreadable evidence, never absence. Fail-safe:
    protect state is unknown, so delete/unprotect/export must refuse
    and the shot_id must not be released until the error clears and
    an explicit unprotect exits the fail-safe tombstone."""
    code = "STAT_UNREADABLE"

    def __init__(self, message, *, errno_value=None, path=None):
        super().__init__(message)
        self.errno = errno_value
        self.path = str(path) if path is not None else None

    def to_dict(self):
        return {"error": "StatUnreadable", "code": self.code,
                "message": str(self), "errno": self.errno,
                "path": self.path, "fail_safe_protect": True,
                "delete_refused": True, "zero_unlink": True}


def _is_absent_oserror(exc: OSError) -> bool:
    """True iff exc proves absence: errno ENOENT or ENOTDIR only
    (S8-A; patch round: errno-only, exception type alone -- e.g. a
    synthetic FileNotFoundError(errno=EACCES) -- never proves it)."""
    return exc.errno in (errno.ENOENT, errno.ENOTDIR)


def _stat_error_dict(exc: OSError, path) -> dict[str, Any]:
    return {"path": str(path), "errno": exc.errno,
            "error": type(exc).__name__, "message": str(exc),
            "state": "stat_error", "fail_safe_protect": True,
            "delete_refused": True, "zero_unlink": True}


# ---------------------------------------------------------------- buffers
_MAX_BUFFER_BYTES = 512 * 1024 * 1024  # pool/out cap; 24MP RGB = 72 MB


def _validate_rgb_array(arr, name: str) -> None:
    if type(arr) is not np.ndarray:
        raise TypeError(f"{name} must be a numpy.ndarray, got "
                        f"{type(arr).__name__}")
    if arr.dtype != np.uint8 or arr.ndim != 3 or arr.shape[2] != 3:
        raise ValueError(f"{name} must be (H,W,3) uint8, got "
                         f"{arr.shape} {arr.dtype}")
    if arr.shape[0] < 1 or arr.shape[1] < 1:
        raise ValueError(f"{name} dimensions must be >= 1, got {arr.shape}")


def _validate_strength(strength) -> float:
    if type(strength) not in (int, float) or not math.isfinite(strength) \
            or not (0.0 <= float(strength) <= 1.0):
        raise ValueError(f"strength must be finite in [0, 1], got "
                         f"{strength!r}")
    return float(strength)


def _validate_cancel_event(cancel_event) -> None:
    # S7 small patch (Critic HIGH-2): exact threading.Event only.
    # Any duck-typed/subclass is_set() is caller code that would run
    # between snapshot/render chunks and could mutate the source
    # mid-copy, tearing the frozen snapshot inside the capture
    # boundary. An exact Event runs no caller code; cancel semantics
    # (set from another thread, checked between chunks) preserved.
    if cancel_event is not None and type(cancel_event) is not threading.Event:
        raise TypeError(
            "cancel_event must be None or an exact threading.Event")


def _freeze_tone(params) -> ToneParams:
    return freeze_tone_params(params)


def _validate_lut(lut) -> None:
    if type(lut) is not np.ndarray:
        raise TypeError(f"lut must be a numpy.ndarray, got "
                        f"{type(lut).__name__}")
    if lut.dtype != np.float32 or lut.ndim != 4 or lut.shape[3] != 3 \
            or min(lut.shape[:3]) < 2:
        raise ValueError(f"lut must be (N,N,N,3) float32 with N>=2, got "
                         f"{lut.shape} {lut.dtype}")
    if lut.nbytes > 64 * 1024 * 1024:
        raise ValueError(f"lut too large: {lut.nbytes} bytes")
    if not bool(np.isfinite(lut).all()):
        raise ValueError("lut contains NaN/Inf")


def freeze_source(source_rgb, *, chunk_rows: int = DEFAULT_CHUNK_ROWS,
                  cancel_event=None):
    """S7: ALWAYS copy into an owned contiguous private array,
    writeable=False. No mmap/bytes/view sharing, however immutable
    it looks -- a shared alias can tear mid-render. Chunked copy so
    cancel is honoured between chunks."""
    _validate_rgb_array(source_rgb, "source_rgb")
    validate_chunk_rows(chunk_rows)
    _validate_cancel_event(cancel_event)
    frozen = np.empty(source_rgb.shape, dtype=np.uint8, order="C")
    for y0 in range(0, source_rgb.shape[0], chunk_rows):
        _check_cancel(cancel_event, "cancelled_during_snapshot_copy")
        frozen[y0:y0 + chunk_rows] = source_rgb[y0:y0 + chunk_rows]
    frozen.flags.writeable = False
    return frozen


def freeze_lut(lut):
    """S7: frozen .cube into owned contiguous private copy,
    writeable=False. Always copies (33^3 = 431 KB); never shares
    caller/mmap/view memory."""
    if lut is None:
        return None
    _validate_lut(lut)
    frozen = np.array(lut, dtype=np.float32, copy=True, order="C")
    frozen.flags.writeable = False
    return frozen


def freeze_params(params) -> ToneParams:
    """Plain-data tone params frozen to an immutable ToneParams.
    Caller objects/callbacks are refused (tone_internal)."""
    return freeze_tone_params(params)


def freeze_blob(blob, name: str):
    if blob is None:
        return None
    if not isinstance(blob, (bytes, bytearray, memoryview)):
        raise ValueError(f"{name} must be bytes or None")
    return bytes(blob)


def _check_cancel(cancel_event: threading.Event | None, where: str) -> None:
    if cancel_event is None:
        return
    if cancel_event.is_set():
        raise CaptureCancelled(where)


def render_chunked(
    clean_rgb_u8: np.ndarray,
    *,
    lut: np.ndarray | None,
    strength: float,
    params=None,
    chunk_rows: int = DEFAULT_CHUNK_ROWS,
    cancel_event: threading.Event | None = None,
) -> np.ndarray:
    """Bit-exact chunked render, S7 internal path only.

    Tetrahedral LUT apply (tetra_fast) and tone deltas
    (tone_internal) are internal; there is no caller callback,
    buffer or override parameter. ``params`` is plain tone data
    (dict/None/ToneParams) frozen here. Source/LUT are private-
    copied by the capture boundary (freeze_source/freeze_lut);
    tetra_fast additionally private-copies the LUT per call.
    Scratch (float32 input + uint8 tone chunk) is local to this
    call and released on return. Chunk rows {16,32,48,64} only.
    Returns a fresh array; on cancel raises CaptureCancelled and
    nothing is exported by callers."""
    _validate_rgb_array(clean_rgb_u8, "clean_rgb_u8")
    validate_chunk_rows(chunk_rows)
    strength = _validate_strength(strength)
    _validate_cancel_event(cancel_event)
    tone = freeze_tone_params(params)
    has_tone = tone.has_tone_deltas()
    if lut is not None:
        _validate_lut(lut)
    h = int(clean_rgb_u8.shape[0])
    w = int(clean_rgb_u8.shape[1])
    out = np.empty((h, w, 3), dtype=np.uint8, order="C")
    rows_max = min(chunk_rows, h)
    scratch_f = (np.empty((rows_max, w, 3), dtype=np.float32)
                 if lut is not None else None)
    scratch_u8 = (np.empty((rows_max, w, 3), dtype=np.uint8)
                  if has_tone else None)
    f255 = np.float32(255.0)
    try:
        for y0 in range(0, h, chunk_rows):
            _check_cancel(cancel_event, f"cancelled_at_row_{y0}")
            y1 = min(h, y0 + chunk_rows)
            rows = y1 - y0
            if lut is None:
                if has_tone:
                    chunk_u8 = scratch_u8[:rows]
                    np.copyto(chunk_u8, clean_rgb_u8[y0:y1])
                    out[y0:y1] = apply_tone_deltas_u8(chunk_u8, tone)
                else:
                    out[y0:y1] = clean_rgb_u8[y0:y1]
            else:
                src_f = scratch_f[:rows]
                np.divide(clean_rgb_u8[y0:y1], f255, out=src_f,
                          casting="unsafe")
                graded_f = apply_cube_tetrahedral_fast(
                    src_f, lut, strength=strength)
                # Internal return is fresh/writeable/contiguous and
                # shares nothing: in-place *255 -> rint -> clip -> u8,
                # same op order as baseline expression.
                graded_f *= f255
                np.rint(graded_f, out=graded_f)
                np.clip(graded_f, 0.0, 255.0, out=graded_f)
                if has_tone:
                    chunk_u8 = scratch_u8[:rows]
                    np.copyto(chunk_u8, graded_f, casting="unsafe")
                    out[y0:y1] = apply_tone_deltas_u8(chunk_u8, tone)
                else:
                    np.copyto(out[y0:y1], graded_f, casting="unsafe")
                del graded_f
        _check_cancel(cancel_event, "cancelled_after_render")
    finally:
        del scratch_f, scratch_u8
    return out


_MAX_HIST_BINS = 4096
_MAX_HIST_SCRATCH_ELEMS = 4_000_000  # plane scratch bound, any step/width


def chunked_histogram_stats(
    rgb_u8: np.ndarray,
    *,
    step: int = 4,
    bins: int = 96,
    chunk_rows: int = 64,
) -> dict[str, Any]:
    """Lazy histogram over rgb_u8[::step, ::step] without a full float copy.

    Reproduces baseline compute_histogram_stats(full_out[::4, ::4]) values:
    same subsample, same float32 luma coefficients, same binning/smoothing,
    exact median from the (small) subsampled luma plane only.

    S1: no float32 RGB block copy. Luma is accumulated plane-by-plane in
    the original left-to-right order into reused scratch; channel counts
    for bins<=256 use exact integer binning (value*bins)//256 -- identical
    to np.histogram over uint8 values in range (0, 256), verified for all
    256 values at bins=96 -- via bincount. Other bin counts keep the
    original np.histogram path.
    S1 patch1: every input is validated *before* any allocation --
    exact (H,W,3) uint8 array, step/chunk_rows positive ints, bins in
    [3, 4096] (bins<3 broke the smoothing kernel's output length;
    unbounded bins was an allocation DoS). Scratch planes are bounded
    by element count regardless of step/width/chunk_rows. Invalid
    input raises TypeError/ValueError; no garbage stats are returned.
    """
    _validate_rgb_array(rgb_u8, "rgb_u8")
    validate_chunk_rows(chunk_rows)
    for name, value in (("step", step), ("bins", bins)):
        if type(value) is not int:
            raise TypeError(f"{name} must be int, got "
                            f"{type(value).__name__}")
    if step < 1:
        raise ValueError("step must be >= 1")
    if not (3 <= bins <= _MAX_HIST_BINS):
        raise ValueError(f"bins must be in [3, {_MAX_HIST_BINS}], got {bins}")
    sub_h = (rgb_u8.shape[0] + step - 1) // step
    sub_w = (rgb_u8.shape[1] + step - 1) // step
    luma_plane = np.empty((sub_h, sub_w), dtype=np.float32)
    ch_counts = [np.zeros(bins, dtype=np.int64) for _ in range(3)]
    clip_hi = 0
    clip_lo = 0
    total = sub_h * sub_w
    rows_cap = max(1, min(chunk_rows, sub_h,
                          _MAX_HIST_SCRATCH_ELEMS // max(1, sub_w)))
    plane_f = np.empty((rows_cap, sub_w), dtype=np.float32)
    plane_idx = np.empty((rows_cap, sub_w), dtype=np.uint16)
    for sy0 in range(0, sub_h, rows_cap):
        sy1 = min(sub_h, sy0 + rows_cap)
        rows = sy1 - sy0
        block = rgb_u8[sy0 * step:sy1 * step:step, ::step, :]
        luma = luma_plane[sy0:sy1]
        tmp = plane_f[:rows]
        np.copyto(luma, block[:, :, 0], casting="unsafe")
        luma *= np.float32(0.2126)
        np.copyto(tmp, block[:, :, 1], casting="unsafe")
        tmp *= np.float32(0.7152)
        luma += tmp
        np.copyto(tmp, block[:, :, 2], casting="unsafe")
        tmp *= np.float32(0.0722)
        luma += tmp
        np.clip(luma, 0.0, 255.0, out=luma)
        for ch in range(3):
            if bins <= 256:
                idx = plane_idx[:rows]
                # Widen first: multiply with out=uint16 would still
                # overflow in uint8 arithmetic before the cast.
                np.copyto(idx, block[:, :, ch], casting="unsafe")
                idx *= np.uint16(bins)
                idx //= np.uint16(256)
                ch_counts[ch] += np.bincount(idx.ravel(), minlength=bins)
            else:
                hist, _ = np.histogram(
                    np.asarray(block[:, :, ch], dtype=np.float32),
                    bins=bins, range=(0, 256))
                ch_counts[ch] += hist
        clip_hi += int((block >= 252).any(axis=2).sum())
        clip_lo += int((block <= 3).all(axis=2).sum())
    kernel = np.array([0.15, 0.70, 0.15], dtype=np.float32)
    y_hist, _ = np.histogram(luma_plane, bins=bins, range=(0, 256))
    return {
        "bins": bins,
        "r_hist": np.convolve(ch_counts[0].astype(np.float32), kernel, mode="same"),
        "g_hist": np.convolve(ch_counts[1].astype(np.float32), kernel, mode="same"),
        "b_hist": np.convolve(ch_counts[2].astype(np.float32), kernel, mode="same"),
        "y_hist": np.convolve(y_hist.astype(np.float32), kernel, mode="same"),
        "clip_hi_pct": round(clip_hi / total * 100.0, 4) if total else 0.0,
        "clip_lo_pct": round(clip_lo / total * 100.0, 4) if total else 0.0,
        "luma_median": round(float(np.median(luma_plane)), 2) if total else 0.0,
        "subsampled_pixels": int(total),
    }


# ---------------------------------------------------------------- EXIF
def sanitize_exif(exif_bytes: bytes | None, width: int, height: int) -> bytes | None:
    """Orientation already applied to pixels -> tag must read 1, and stale
    stored dimensions (256/257, EXIF 40962/40963) must match the exported
    full-res size, not the pre-transpose size. Other tags preserved.
    Returns None if there was no EXIF or it is unparseable (fail-soft:
    a JPEG without EXIF is valid; a JPEG with wrong orientation is not).
    """
    if not exif_bytes:
        return None
    try:
        exif = Image.Exif()
        exif.load(exif_bytes)
        exif[274] = 1  # Orientation
        if 256 in exif:
            exif[256] = int(width)
        if 257 in exif:
            exif[257] = int(height)
        try:
            ifd = exif.get_ifd(0x8769)
            if ifd:
                changed = False
                if 40962 in ifd:
                    ifd[40962] = int(width)
                    changed = True
                if 40963 in ifd:
                    ifd[40963] = int(height)
                    changed = True
                if changed:
                    exif[0x8769] = ifd
        except Exception:
            pass
        return exif.tobytes()
    except Exception:
        return None


# ---------------------------------------------------------------- export
def _fsync_dir(path: Path) -> None:
    try:
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass  # directory fsync unsupported on some platforms; file fsync done


def _quarantine_path(quarantine_dir: Path, path: Path, tag: str) -> Path:
    """Zero-unlink disposal: rename path into quarantine under a unique name.
    Bytes/inode are preserved for owner inspection; nothing is ever unlinked
    by this module. Returns destination (or original path if rename failed,
    in which case the caller must treat the export as failed-closed)."""
    quarantine_dir.mkdir(parents=True, exist_ok=True)
    dest = quarantine_dir / f"{tag}-{os.getpid()}-{secrets.token_hex(6)}-{path.name}"
    os.rename(path, dest)
    _fsync_dir(quarantine_dir)
    _fsync_dir(path.parent)
    return dest


def _write_tmp_excl(directory: Path, prefix: str, suffix: str,
                    writer: Callable[[io.BufferedWriter], None],
                    quarantine_dir: Path | None = None) -> Path:
    """Write a uniquely-named tmp file in `directory`, fsync, return path.
    On any error the partial tmp is quarantined (rename, never unlink)."""
    for attempt in range(100):
        tmp = directory / f"{prefix}{os.getpid()}_{threading.get_ident()}_{attempt}_{secrets.token_hex(4)}{suffix}"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                         | getattr(os, "O_NOFOLLOW", 0), 0o644)
        except FileExistsError:
            continue
        try:
            with os.fdopen(fd, "wb") as fh:
                writer(fh)  # type: ignore[arg-type]
                fh.flush()
                os.fsync(fh.fileno())
            return tmp
        except BaseException:
            if quarantine_dir is not None:
                try:
                    _quarantine_path(quarantine_dir, tmp, "partial-tmp")
                except OSError:
                    pass
            raise
    raise FileExistsError("could not allocate a unique tmp name")


class InvalidRecord(TypeError):
    """Record is not strict JSON (non-str key / tuple / NaN / Inf / type)."""
    code = "INVALID_RECORD"
    def to_dict(self):
        return {"error": "InvalidRecord", "code": self.code, "message": str(self)}


_MAX_RECORD_BYTES = 2 * 1024 * 1024  # committed meta cap (aligns G1 manifest)
_MAX_RECORD_NODES = 10000            # user record expanded nodes
# Committed record gains shot_id/width/height/jpeg_rel/meta_rel/protect/
# protect_epoch (7 scalar fields) over the user record; the index nests
# it 2 levels deeper. Read-side caps account for exactly that, so a
# record at the user cap (depth 64 / breadth 10000) still reads back
# from meta and index -- no exact-cap self-corruption (critic S0 HIGH).
_MAX_COMMITTED_NODES = _MAX_RECORD_NODES + 7
_MAX_PROTECT_EPOCH = 10 ** 18
_MAX_RECORD_DEPTH = 64
_MAX_INDEX_DEPTH = _MAX_RECORD_DEPTH + 2
_MAX_NEXT_SEQ = 999_999_999  # schema cap; seq space exhausted at the cap


def _has_surrogate(text: str) -> bool:
    return any(0xD800 <= ord(c) <= 0xDFFF for c in text)


def _clamp_next_seq(value: int) -> int:
    """next_seq is a floor hint, never a reuse licence (duplicate checks
    guard reuse). Clamp at the schema cap instead of persisting a value
    the strict reader would quarantine: SIM_999999999_x is a valid shot,
    the sequence is then exhausted, and recovery must not loop."""
    return max(1, min(_MAX_NEXT_SEQ, int(value)))


def _epoch_valid(value: Any) -> bool:
    return epoch_valid(value, _MAX_PROTECT_EPOCH)


def _rel_protected(rec: dict[str, Any] | None) -> bool:
    """S4: a protected/ jpeg_rel OR meta_rel is protected evidence,
    exactly like protect=True or a file already in protected/. An
    inconsistent record (protect=False + protected rel) must never
    reconcile into a deletable captures/ shot."""
    if not rec:
        return False
    return any(type(rec.get(k)) is str
               and rec[k].startswith("protected/")
               for k in ("jpeg_rel", "meta_rel"))


def _validate_record(record: Any, *, committed: bool = False) -> None:
    """JSON-only record check BEFORE encode/staging: exact types only
    (a list/dict/str subclass can lie about len()/items() to the
    validator while json encodes the real underlying value), str keys
    only (no int/bool collapse), no tuples, finite floats only,
    depth<=64, breadth<=10000 user nodes (10006 committed), encoded
    size lower bound <=2 MiB early-stop (no byte-cap-free records)."""
    if type(record) is not dict:
        raise InvalidRecord("record must be a dict")
    max_nodes = _MAX_COMMITTED_NODES if committed else _MAX_RECORD_NODES
    stack = [(record, 1, False)]; pending = 1; nodes = 0; path_ids = set()
    size_lb = 2
    while stack:
        obj, depth, is_exit = stack.pop()
        if is_exit:
            path_ids.discard(id(obj)); continue
        pending -= 1; nodes += 1
        if nodes > max_nodes:
            raise InvalidRecord(f"record breadth exceeds {max_nodes}")
        if depth > _MAX_RECORD_DEPTH:
            raise InvalidRecord("record nesting deeper than 64")
        if type(obj) is dict:
            if id(obj) in path_ids:
                raise InvalidRecord("record contains a cycle")
            if len(obj) > max_nodes or nodes + pending + len(obj) > max_nodes:
                raise InvalidRecord(f"record breadth exceeds {max_nodes}")
            path_ids.add(id(obj)); stack.append((obj, depth, True))
            size_lb += 2
            items = list(obj.items())
            for k, v in items:
                if type(k) is not str:
                    raise InvalidRecord(
                        f"record dict key must be str, got {type(k).__name__}")
                if _has_surrogate(k):
                    raise InvalidRecord(
                        "record dict key contains a lone surrogate; "
                        "not UTF-8 encodable")
                size_lb += len(k) + 3
            for k, v in reversed(items):
                stack.append((v, depth + 1, False)); pending += 1
        elif type(obj) is list:
            if id(obj) in path_ids:
                raise InvalidRecord("record contains a cycle")
            if len(obj) > max_nodes or nodes + pending + len(obj) > max_nodes:
                raise InvalidRecord(f"record breadth exceeds {max_nodes}")
            path_ids.add(id(obj)); stack.append((obj, depth, True))
            size_lb += 2
            for v in reversed(obj):
                stack.append((v, depth + 1, False)); pending += 1
        elif type(obj) is str:
            if _has_surrogate(obj):
                raise InvalidRecord(
                    "record string contains a lone surrogate; "
                    "not UTF-8 encodable")
            size_lb += len(obj) + 2
        elif type(obj) is bool or obj is None:
            size_lb += 5
        elif type(obj) is int:
            if abs(obj) > 10 ** 19 - 1:
                raise InvalidRecord(
                    "record int overflow (strict parser cap)")
            size_lb += int(obj.bit_length() * 0.30103) + 2
        elif type(obj) is float:
            if not math.isfinite(obj):
                raise InvalidRecord("record float must be finite (NaN/Inf rejected)")
            size_lb += 24
        else:
            raise InvalidRecord(
                f"record value of type {type(obj).__name__} is not JSON")
        if size_lb > _MAX_RECORD_BYTES:
            raise InvalidRecord(
                f"record encoded size exceeds {_MAX_RECORD_BYTES}B cap")


def _strict_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, indent=2, ensure_ascii=False,
                      allow_nan=False, sort_keys=True).encode("utf-8")


def _compact_json_bytes(obj: Any) -> bytes:
    """Same strict JSON, no indent whitespace. Cap fallback only: an
    exact-cap meta must still be protectable when protected/ rel paths
    are longer than captures/ ones (critic_rerun LOW)."""
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False, sort_keys=True).encode("utf-8")


_JSON_TOKEN = re.compile(
    rb'"(?>[^"\\]+|\\.)*"|[{}\[\]]|[^ \t\r\n,\]}:{}\[\]"]+')

def _prescan_depth(raw: bytes, max_depth: int = 64,
                   max_nodes: int = 1000000) -> bool:
    """Regex-tokenised structural scan before json.loads: depth/node caps,
    early-stop, no object graph built. Cap check only."""
    depth = 0; nodes = 0
    for m in _JSON_TOKEN.finditer(raw):
        tok = m.group()
        if tok == b"{" or tok == b"[":
            depth += 1; nodes += 1
            if depth > max_depth or nodes > max_nodes:
                return False
        elif tok == b"}" or tok == b"]":
            depth -= 1
            if depth < 0:
                return False
        else:
            nodes += 1
            if nodes > max_nodes:
                return False
    return depth == 0


_MAX_INDEX_BYTES = 32 * 1024 * 1024
# S2.3 prescan separation: metadata caps (depth<=64, breadth<=10000,
# bytes<=2 MiB) are PER METADATA. The session index embeds one record
# per shot, so its prescan counts tokens per shot (reset at each shot
# object) instead of one aggregate node cap that rejected a long
# session of individually-valid records (~99 breadth-10000 shots).
# Session bound is then the index byte cap (typed refusal, never
# self-corrupt) + a shot-count cap far above the >=1000-shot design
# point; overhead tokens outside shot objects stay tightly capped.
_MAX_INDEX_SHOTS = 100000
_MAX_SHOT_TOKENS = 2 * _MAX_COMMITTED_NODES + 64
_MAX_INDEX_OVERHEAD_TOKENS = 1024


def _prescan_index(raw: bytes) -> bool:
    """Per-shot structural prescan of session_index.json before parse.

    Depth <= 66 (root + shots list + record depth 64). Tokens inside
    each shot object (depth >= 3) are capped per shot and reset when
    the shot closes, so N valid records never aggregate against the
    per-metadata breadth cap. Tokens outside shot objects (root keys,
    next_seq, ...) are capped as overhead, and the shot count is
    capped -- a scalar flood outside shots or inside one shot still
    early-stops. Cap check only; json.loads + schema remain the
    syntax/shape validators, and the 32 MiB index byte cap bounds
    total parse size."""
    depth = 0; shot_tokens = 0; overhead = 0; shots = 0
    in_shot = False
    for m in _JSON_TOKEN.finditer(raw):
        tok = m.group()
        if tok == b"{" or tok == b"[":
            depth += 1
            if depth > _MAX_INDEX_DEPTH:
                return False
            if depth == 3 and tok == b"{" and not in_shot:
                in_shot = True; shot_tokens = 1; shots += 1
                if shots > _MAX_INDEX_SHOTS:
                    return False
            elif in_shot:
                shot_tokens += 1
                if shot_tokens > _MAX_SHOT_TOKENS:
                    return False
            else:
                overhead += 1
                if overhead > _MAX_INDEX_OVERHEAD_TOKENS:
                    return False
        elif tok == b"}" or tok == b"]":
            if in_shot and depth == 3 and tok == b"}":
                in_shot = False; shot_tokens = 0
            elif in_shot:
                shot_tokens += 1
                if shot_tokens > _MAX_SHOT_TOKENS:
                    return False
            depth -= 1
            if depth < 0:
                return False
        else:
            if in_shot:
                shot_tokens += 1
                if shot_tokens > _MAX_SHOT_TOKENS:
                    return False
            else:
                overhead += 1
                if overhead > _MAX_INDEX_OVERHEAD_TOKENS:
                    return False
    return depth == 0 and not in_shot
# Exporter dirs whose commit section this thread already holds
# (nested-op detection: typed busy instead of threading.Lock deadlock).
_EXPORTER_LOCAL = threading.local()


@dataclass
class ExportResult:
    shot_id: str
    jpeg_path: Path
    meta_path: Path
    jpeg_sha256: str
    jpeg_bytes: int
    width: int
    height: int
    recovery: dict[str, Any] | None = None


class SafeExporter:
    """Atomic, no-overwrite JPEG+metadata+index commit (S0 staging).

    Concurrency: JPEG encode happens outside the lock; the index
    read/recover -> duplicate check -> link jpeg+meta -> replace index
    commit section is serialised across threads AND processes by an
    flock(2) on .session_index.lock with a timeout. Lock timeout is
    fail-closed typed ExportLockTimeout: nothing is committed.
    Index: strict schema (exact keys, int schema_version/next_seq,
    list of dict records with unique valid shot_ids, finite numbers,
    no duplicate JSON keys, stat+prescan caps before parse). A corrupt,
    truncated or missing-with-captures index is quarantined by rename
    (zero unlink) and rebuilt from the captures directory scan with a
    structured recovery report (last_recovery / ExportResult.recovery);
    seq is floored from disk so no existing shot is overwritten or lost.
    Rollback/tmp disposal is rename-to-quarantine, never unlink, so a
    file replaced by someone else can never be deleted by rollback.
    """

    def __init__(self, output_dir: Path | str,
                 lock_timeout_s: float = 10.0) -> None:
        self.output_dir = Path(output_dir)
        self.captures_dir = self.output_dir / "captures"
        self.protected_dir = self.output_dir / "protected"
        self.quarantine_dir = self.output_dir / "quarantine"
        self.index_path = self.output_dir / "session_index.json"
        self.lock_path = self.output_dir / ".session_index.lock"
        # NaN/Inf/negative timeout would make deadline comparisons
        # false and hang forever on a held flock: refuse up front.
        if type(lock_timeout_s) not in (int, float) \
                or not math.isfinite(lock_timeout_s) or lock_timeout_s < 0:
            raise ValueError("lock_timeout_s must be a finite number >= 0")
        self.lock_timeout_s = float(lock_timeout_s)
        for d in (self.output_dir, self.captures_dir, self.protected_dir,
                  self.quarantine_dir):
            if d.is_symlink():
                raise CorruptIndex(f"{d} is a symlink; refusing export dir")
            d.mkdir(parents=True, exist_ok=True)
            if d.is_symlink() or not d.is_dir():
                raise CorruptIndex(f"{d} is not a real directory")
        self._lock = threading.Lock()
        self.last_recovery: dict[str, Any] | None = None
        # S7 strict-parse bookkeeping (consumed by reconcile):
        # epoch sanitisation, strict-invalid metas (fail-safe
        # protect), structured quarantine events.
        self._pending_epoch_sanitized: list[str] = []
        self._meta_epoch_sanitized: set[str] = set()
        self._meta_invalid: dict[str, str] = {}
        self._meta_unreadable: dict[str, int | None] = {}
        self._quarantine_events: list[dict[str, Any]] = []
        # S8-A: last disk scan's typed stat/scan errors (consumed by
        # _reconcile_disk; empty means the scan proved every entry).
        self._scan_errors: list[dict[str, Any]] = []
        self._stat_errors: list[dict[str, Any]] = []

    # -- locking ------------------------------------------------------
    def _check_dirs(self) -> None:
        """Export dirs must be real dirs (never symlinks), rechecked
        before every mutating op in case one was planted after init."""
        for d in (self.output_dir, self.captures_dir, self.protected_dir,
                  self.quarantine_dir):
            if d.is_symlink() or not d.is_dir():
                raise CorruptIndex(f"{d} is not a real directory; refusing")

    def _lock_still_ours(self, fd: int) -> bool:
        """True iff lock_path still names the inode/file-ID we locked. A lock
        file replaced mid-commit splits the lock domain; callers abort or retry
        the commit under the current lock instead of overwriting an
        index another process committed meanwhile."""
        return _verify_lock_held(self.lock_path, fd)

    def _index_snapshot(self):
        try:
            st = os.lstat(self.index_path)
            return (st.st_ino, st.st_dev, st.st_size, st.st_mtime_ns)
        except OSError:
            return None

    def _acquire_flock(self) -> int:
        """Portable exclusive lock with timeout; fail-closed typed on expiry.
        Returns fd. Revalidates the timeout (attribute may have been mutated)
        and verifies the lock inode after acquisition."""
        if _LOCK_BACKEND is None:
            raise ExportLockTimeout("file locking unavailable; refusing unlocked commit")
        if type(self.lock_timeout_s) not in (int, float) \
                or not math.isfinite(self.lock_timeout_s) \
                or self.lock_timeout_s < 0:
            raise ExportLockTimeout("invalid lock_timeout_s; fail-closed")
        deadline = time.monotonic() + self.lock_timeout_s
        while True:
            try:
                fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT
                             | getattr(os, "O_NOFOLLOW", 0), 0o644)
            except OSError as e:
                raise CorruptIndex(
                    f"session index lock unavailable: {e}") from e
            try:
                while True:
                    try:
                        _try_lock_exclusive(fd)
                        break
                    except BlockingIOError:
                        if time.monotonic() >= deadline:
                            raise ExportLockTimeout(
                                f"index lock not acquired within "
                                f"{self.lock_timeout_s}s; fail-closed, "
                                "nothing committed")
                        time.sleep(0.01)
                if self._lock_still_ours(fd):
                    return fd
                if time.monotonic() >= deadline:
                    raise ExportLockTimeout(
                        "index lock file replaced repeatedly; fail-closed")
            except BaseException:
                _release_lock_fd(fd)
                raise
            _release_lock_fd(fd)  # replaced inode: retry on current lock file

    @contextlib.contextmanager
    def _op_guard(self):
        """Serialise commit sections for this exporter instance and
        refuse same-thread re-entry on the SAME instance with a typed
        busy error instead of deadlocking on its thread lock. A
        different instance on the same dir (the other-process case)
        is serialised by the flock, with split-brain reconcile."""
        key = (os.path.realpath(self.output_dir), id(self))
        held = getattr(_EXPORTER_LOCAL, "held", None)
        if held is None:
            held = _EXPORTER_LOCAL.held = set()
        if key in held:
            raise ExportLockTimeout(
                "exporter operation already in progress on this thread; "
                "refusing nested mutation (busy, fail-closed)")
        held.add(key)
        try:
            with self._lock:
                yield
        finally:
            held.discard(key)

    def _persist_index(self, index: dict[str, Any],
                       lock_fd: int | None = None,
                       expected_index_sha: Any = _UNSET) -> None:
        index_bytes = self._index_bytes_checked(index)
        tmp = _write_tmp_excl(self.output_dir, ".cand_index_", ".json.tmp",
                              lambda fh: fh.write(index_bytes),
                              self.quarantine_dir)
        try:
            if lock_fd is not None:
                _assert_lock_held(self.lock_path, lock_fd)
            if expected_index_sha is not _UNSET:
                actual_sha = _file_sha256_or_none(self.index_path)
                if actual_sha != expected_index_sha:
                    raise ConcurrentWriteError(
                        f"concurrent index modification: expected={expected_index_sha}, actual={actual_sha}"
                    )
            os.replace(tmp, self.index_path)
        except (LockLostError, ConcurrentWriteError):
            try:
                if os.path.lexists(tmp):
                    _quarantine_path(self.quarantine_dir, tmp, "locklost-index")
            except Exception:
                pass
            raise
        _fsync_dir(self.output_dir)

    def _reconcile_index_after_replace(self, fd: int) -> int:
        """Post-commit lock-inode verification. If the lock file was
        replaced mid-commit (hostile local writer), a concurrent commit
        under the new lock may have been overwritten by our stale index
        replace: reacquire the current lock, merge any on-disk shots
        missing from the index, and persist the merged index instead
        of silently losing the concurrent shot from the index (files
        were always preserved; now the index is too). Returns the fd
        the caller must close."""
        for _ in range(3):
            if self._lock_still_ours(fd):
                return fd
            new_fd = self._acquire_flock()
            try:
                index, report = self._read_or_recover_index()
                if report is not None:
                    # S2 patch1: reconcile may have healed files/meta
                    # or dropped a legacy orphan record even under
                    # report_corrupt_meta; persist the reconciled
                    # index so disk and files agree.
                    self._persist_index(index)
            except BaseException:
                _release_lock_fd(new_fd)
                raise
            _release_lock_fd(fd)
            fd = new_fd
        return fd

    # -- index strict read / recovery ---------------------------------
    def _read_index_strict(self) -> dict[str, Any]:
        """Strict index or raise CorruptIndex. Missing -> fresh empty
        (caller decides rebuild). ONE strict parser (strict_json):
        duplicate keys all depths, NaN/Infinity, bool/string/overflow
        ints and file-size bound rejected; per-shot prescan caps.
        Invalid protect_epoch alone sanitises to 0 (protect flag and
        rel evidence still validated; heal reported explicitly)."""
        # S8-A: only ENOENT/ENOTDIR prove the index absent. Any other
        # lstat error is unreadable evidence (the index may record
        # protection): typed StatUnreadable, never a fresh empty index
        # that would free record-only protected ids.
        try:
            os.lstat(self.index_path)
        except OSError as exc:
            if _is_absent_oserror(exc):
                return {"schema_version": 1, "next_seq": 1, "shots": []}
            raise StatUnreadable(
                f"session_index.json stat unreadable: {exc}",
                errno_value=exc.errno, path=self.index_path) from exc
        try:
            # Size/type bound + bounded read first; prescan per-shot
            # token caps need raw bytes, so read via strict file API
            # with index caps, then schema-validate.
            st = os.lstat(self.index_path)
            if not stat.S_ISREG(st.st_mode) or not (
                    0 < st.st_size <= _MAX_INDEX_BYTES):
                raise CorruptIndex(
                    f"session_index.json size/type outside cap "
                    f"({st.st_size}B)")
            fd = os.open(self.index_path,
                         os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            try:
                chunks = []
                remaining = _MAX_INDEX_BYTES + 1
                while remaining > 0:
                    chunk = os.read(fd, min(1 << 20, remaining))
                    if not chunk:
                        break
                    chunks.append(chunk)
                    remaining -= len(chunk)
                raw = b"".join(chunks)
            finally:
                os.close(fd)
            if len(raw) != st.st_size or not _prescan_index(raw):
                raise CorruptIndex(
                    "session_index.json torn/structural caps")
            data = parse_strict_json_bytes(
                raw, max_bytes=_MAX_INDEX_BYTES,
                max_depth=_MAX_INDEX_DEPTH,
                max_tokens=_MAX_INDEX_SHOTS * _MAX_SHOT_TOKENS
                + _MAX_INDEX_OVERHEAD_TOKENS)
        except CorruptIndex:
            raise
        except StrictJsonError as exc:
            raise CorruptIndex(
                f"session_index.json strict-invalid "
                f"[{exc.reason}]: {exc}") from exc
        except OSError as exc:
            # S8-A: a non-absent OSError (EACCES/ELOOP/EIO race) is
            # unreadable, not strict-invalid: never quarantine/replace
            # an index whose recorded protection we cannot read.
            if not _is_absent_oserror(exc):
                raise StatUnreadable(
                    f"session_index.json unreadable: {exc}",
                    errno_value=exc.errno,
                    path=self.index_path) from exc
            raise CorruptIndex(
                f"session_index.json unreadable: {exc}") from exc
        self._validate_index_schema(data, allow_epoch_sanitize=True)
        sanitized = []
        for rec in data["shots"]:
            if "protect_epoch" in rec and not _epoch_valid(
                    rec["protect_epoch"]):
                rec["protect_epoch"] = sanitize_epoch(
                    rec["protect_epoch"], _MAX_PROTECT_EPOCH)
                sanitized.append(rec["shot_id"])
        self._pending_epoch_sanitized = sanitized
        return data

    @staticmethod
    def _validate_index_schema(data: Any,
                               allow_epoch_sanitize: bool = False) -> None:
        """Full index schema (exact keys, next_seq cap, unique valid
        shot_ids, rel/protect/width consistency, committed record caps).
        Used by the strict reader AND before every index commit, so the
        exporter can never write an index its own reader would
        quarantine -- bytes/prescan alone missed the next_seq cap
        (critic_rerun HIGH)."""
        if type(data) is not dict or set(data) != {
                "schema_version", "next_seq", "shots"}:
            raise CorruptIndex("session_index.json has unexpected shape/keys")
        if type(data["schema_version"]) is not int or data["schema_version"] != 1:
            raise CorruptIndex("session_index.json schema_version != 1")
        if type(data["next_seq"]) is not int \
                or not (1 <= data["next_seq"] <= _MAX_NEXT_SEQ):
            raise CorruptIndex("session_index.json next_seq out of range")
        if type(data["shots"]) is not list:
            raise CorruptIndex("session_index.json shots is not a list")
        seen = set()
        for s in data["shots"]:
            if type(s) is not dict:
                raise CorruptIndex("session_index.json shot entry is not a dict")
            sid = s.get("shot_id")
            if type(sid) is not str or not _SHOT_ID_RE.match(sid):
                raise CorruptIndex("session_index.json shot_id invalid")
            if sid.casefold() in seen:
                raise CorruptIndex(f"session_index.json duplicate shot_id {sid}")
            seen.add(sid.casefold())
            if "protect" in s and type(s["protect"]) is not bool:
                raise CorruptIndex("session_index.json protect is not bool")
            if "protect_epoch" in s and not _epoch_valid(
                    s["protect_epoch"]) and not allow_epoch_sanitize:
                raise CorruptIndex(
                    "session_index.json protect_epoch out of range")
            for key, suffix in (("jpeg_rel", ".jpg"), ("meta_rel", ".json")):
                if key in s and s[key] not in (
                        f"captures/{sid}{suffix}",
                        f"protected/{sid}{suffix}"):
                    raise CorruptIndex(
                        f"session_index.json {key} inconsistent with shot_id")
            for key in ("width", "height"):
                if key in s and (type(s[key]) is not int
                                 or not (1 <= s[key] <= 100000)):
                    raise CorruptIndex(
                        f"session_index.json {key} out of range")
            try:
                _validate_record(s, committed=True)
            except InvalidRecord as exc:
                raise CorruptIndex(f"session_index.json record invalid: {exc}") from exc

    # -- S2 patch1 reconcile (critic_s2 HIGH-1..3) ---------------------
    # File-location authority is *protected*: any protected evidence
    # (index protect, meta protect, or a regular file already in
    # protected/) reconciles the shot into protected/ -- completing an
    # interrupted protect and rolling back an interrupted unprotect --
    # so recovery can never make a shot deletable that a protect
    # attempt had already started to protect. With no protected
    # evidence the shot reconciles into captures/. The index record
    # and meta are rewritten to the reconciled location with a
    # monotonic protect_epoch (max of index/meta, +1 when recovery
    # itself completes a protect the meta had not recorded). An
    # orphan JPEG or meta without its pair is NEVER indexed (that
    # manufactured a dangling record and burned the id forever):
    # incomplete orphans are quarantined under unique names, bytes
    # preserved, so capture retry / adopt can still converge. A
    # complete jpeg+meta pair missing from the index still merges
    # (adoptable). Symlink/non-regular entries and duplicate regular
    # copies in both locations are left untouched and reported
    # corrupt -- recovery never writes through a link and never
    # guesses which duplicate is authentic. All moves are renames
    # (zero unlink); a replaced corrupt/mismatched meta is quarantined
    # first, preserving its bytes. Caller must hold the flock.
    @staticmethod
    def _file_state(path: Path) -> str:
        """absent | regular | other (symlink/non-regular) | stat_error.

        S8-A HIGH fix: ONLY FileNotFoundError/ENOENT and
        NotADirectoryError/ENOTDIR prove absence. Any other OSError
        (EACCES/EPERM/EIO/ELOOP/...) is "stat_error": the entry may
        exist and may carry protect=true evidence, so every caller
        must fail-safe protect -- never orphan-quarantine it, never
        release its shot_id, never delete through it."""
        try:
            st = os.lstat(path)
        except OSError as exc:
            return "absent" if _is_absent_oserror(exc) else "stat_error"
        return "regular" if stat.S_ISREG(st.st_mode) else "other"

    @classmethod
    def _file_state_detail(cls, path: Path):
        """(state, error_dict|None); error_dict only for stat_error."""
        try:
            st = os.lstat(path)
        except OSError as exc:
            if _is_absent_oserror(exc):
                return "absent", None
            return "stat_error", _stat_error_dict(exc, path)
        return ("regular" if stat.S_ISREG(st.st_mode) else "other"), None

    def _raise_if_stat_error(self, paths, shot_id=None) -> None:
        """Typed refusal if any path's state is unreadable (S8-A)."""
        for path in paths:
            state, err = self._file_state_detail(path)
            if state == "stat_error":
                raise StatUnreadable(
                    f"{shot_id or path} stat unreadable "
                    f"(errno={err['errno']}); fail-safe protect, "
                    "refusing until the error clears",
                    errno_value=err["errno"], path=path)

    def _raise_if_scan_error(self, shot_id=None) -> None:
        """S8-A patch (Critic HIGH-1/MED-2): typed refusal while the
        reconcile this op just ran hit a directory scan_error. An
        unscannable captures//protected/ may hide an unindexed
        protected orphan that reconcile could neither see nor
        tombstone, so NO mutating transition (delete / protect /
        unprotect / export-new / adopt) may proceed on that
        evidence -- not only transitions for indexed/visible shots.
        Retry after the error clears; reconcile then tombstones any
        protected orphan and explicit unprotect is the exit."""
        if self._scan_errors:
            first = self._scan_errors[0]
            raise StatUnreadable(
                f"{shot_id or 'exporter'} directory scan unreadable "
                f"({first['loc']}: errno={first['errno']}); "
                "fail-safe protect, refusing until the error clears",
                errno_value=first["errno"], path=first["path"])

    def _parse_meta(self, path: Path, sid: str) -> dict[str, Any] | None:
        """Strict meta parse via the ONE strict parser (size bound,
        duplicate keys all depths, NaN/Infinity/overflow rejected,
        committed caps, shot_id identity). Invalid epoch alone
        sanitises to 0 + flag; any other strict/schema failure
        records _meta_invalid[sid]=reason (fail-safe protect when
        no valid index authority covers the shot) and returns None.
        Location fields are not checked here: split protect state
        legitimately lags files; reconcile uses protect/rel/epoch
        evidence only from a strict-parsed meta."""
        try:
            parsed = read_strict_json_file(
                path, max_bytes=_MAX_RECORD_BYTES,
                max_depth=_MAX_RECORD_DEPTH,
                max_tokens=2 * _MAX_COMMITTED_NODES + 64)
        except StrictJsonError as exc:
            if exc.reason != "missing":
                self._meta_invalid[sid] = exc.reason
            if exc.reason == "unreadable":
                # S8-A: meta exists but cannot be read (EACCES/ELOOP/
                # EIO race): protect evidence unknown even under a
                # valid index record => fail-safe protect, never
                # quarantine/heal it away from the index alone.
                self._meta_unreadable[sid] = exc.errno
            return None
        try:
            if type(parsed) is not dict or parsed.get("shot_id") != sid:
                self._meta_invalid[sid] = "identity"
                return None
            _validate_record(parsed, committed=True)
            if "protect" in parsed and type(parsed["protect"]) is not bool:
                self._meta_invalid[sid] = "protect_not_bool"
                return None
            if "protect_epoch" in parsed and not _epoch_valid(
                    parsed["protect_epoch"]):
                parsed["protect_epoch"] = sanitize_epoch(
                    parsed["protect_epoch"], _MAX_PROTECT_EPOCH)
                self._meta_epoch_sanitized.add(sid)
            for key, suffix in (("jpeg_rel", ".jpg"),
                                ("meta_rel", ".json")):
                if key in parsed and parsed[key] not in (
                        f"captures/{sid}{suffix}",
                        f"protected/{sid}{suffix}"):
                    self._meta_invalid[sid] = "rel_inconsistent"
                    return None
            return parsed
        except Exception:
            self._meta_invalid[sid] = "schema"
            return None

    def _disk_stems(self) -> dict[str, dict[str, dict[str, str]]]:
        """sid -> {jpeg|meta: {loc: state}} for every shot-shaped
        entry in captures/+protected/ (regular, symlink or other).

        S8-A: iterdir() OSError is wrapped typed, never raw and never
        treated as an empty directory. A failed scan records
        self._scan_errors (loc/errno) and _reconcile_disk fail-safe
        protects every known/visible shot record-only (no moves, no
        orphan quarantine, no id release) instead of crashing the
        session or swallowing protected shots in the unreadable dir.
        Per-entry lstat failures are "stat_error" states with
        self._stat_errors detail."""
        stems: dict[str, dict[str, dict[str, str]]] = {}
        self._scan_errors = []
        self._stat_errors = []
        for loc, directory in (("captures", self.captures_dir),
                               ("protected", self.protected_dir)):
            try:
                entries = sorted(directory.iterdir(),
                                 key=lambda x: x.name)
            except OSError as exc:
                self._scan_errors.append({
                    "loc": loc, "path": str(directory),
                    "errno": exc.errno,
                    "error": type(exc).__name__,
                    "message": str(exc), "state": "scan_error",
                    "fail_safe_protect": True,
                    "delete_refused": True, "zero_unlink": True})
                continue
            for p in entries:
                if p.suffix == ".jpg" and _SHOT_ID_RE.match(p.stem):
                    kind = "jpeg"
                elif p.suffix == ".json" and _SHOT_ID_RE.match(p.stem):
                    kind = "meta"
                else:
                    continue
                entry = stems.setdefault(
                    p.stem, {"jpeg": {}, "meta": {}})
                state, err = self._file_state_detail(p)
                entry[kind][loc] = state
                if err is not None:
                    self._stat_errors.append(
                        {"shot_id": p.stem, "kind": kind, "loc": loc,
                         **err})
        return stems

    @staticmethod
    def _seq_floor(stems) -> int:
        floor = 1
        for sid in stems:
            m = re.match(r"SIM_(\d+)_", sid)
            if m:
                # Clamp: a planted SIM_999999999_x must not make every
                # rebuild persist next_seq above the schema cap and
                # quarantine-loop forever.
                seq = int(m.group(1)) if len(m.group(1)) <= 9 \
                    else _MAX_NEXT_SEQ
                floor = max(floor, _clamp_next_seq(seq + 1))
        return floor

    def _write_meta(self, loc: str, sid: str, rec: dict[str, Any]) -> None:
        meta_bytes = _strict_json_bytes(rec)
        if len(meta_bytes) > _MAX_RECORD_BYTES:
            meta_bytes = _compact_json_bytes(rec)
        if len(meta_bytes) > _MAX_RECORD_BYTES:
            raise InvalidRecord("committed meta exceeds cap")
        tmp = _write_tmp_excl(self._loc_dir(loc), ".cand_meta_",
                              ".json.tmp",
                              lambda fh: fh.write(meta_bytes),
                              self.quarantine_dir)
        os.replace(tmp, self._loc_dir(loc) / f"{sid}.json")
        _fsync_dir(self._loc_dir(loc))

    def _move_file(self, src: Path, dst: Path) -> None:
        os.replace(src, dst)
        _fsync_dir(src.parent)
        _fsync_dir(dst.parent)

    @staticmethod
    def _normalised_record(rec: dict[str, Any]) -> dict[str, Any]:
        """Fill location/epoch defaults so index vs meta comparison
        does not flag legacy records that predate protect/epoch."""
        out = dict(rec)
        sid = out.get("shot_id")
        loc = "protected" if out.get("protect") is True else "captures"
        if _rel_protected(out):
            # S4 MED: protected rel evidence overrides an explicit
            # protect=False -- the record IS protected until an
            # explicit unprotect exit rewrites both rels.
            loc = "protected"
            out["protect"] = True
        out.setdefault("jpeg_rel", f"{loc}/{sid}.jpg")
        out.setdefault("meta_rel", f"{loc}/{sid}.json")
        out.setdefault("protect", loc == "protected")
        out.setdefault("protect_epoch", 0)
        out["protect_epoch"] = sanitize_epoch(
            out["protect_epoch"], _MAX_PROTECT_EPOCH)
        return out

    @staticmethod
    def _sane_epoch(epoch: int) -> int:
        """S2 patch2 epoch anti-poisoning: an epoch at/near exhaustion
        (planted/corrupt meta, index or manifest) wrap-resets to 0
        instead of bricking every future protect change. The jump
        still mismatches any modal snapshot taken before it, so ABA
        detection is preserved; reaching the old value again needs
        ~10^18 real toggles or a fresh plant (direct file write)."""
        epoch = sanitize_epoch(epoch, _MAX_PROTECT_EPOCH)
        return 0 if epoch >= _MAX_PROTECT_EPOCH - 1 else epoch

    @classmethod
    def _next_epoch(cls, epoch: int) -> int:
        epoch = sanitize_epoch(epoch, _MAX_PROTECT_EPOCH)
        return cls._sane_epoch(epoch) + 1 \
            if epoch < _MAX_PROTECT_EPOCH - 1 else 0

    def _tombstone_record(self, sid: str,
                          source: dict[str, Any] | None,
                          epoch: int = 0) -> dict[str, Any]:
        """Protected tombstone for a protected-evidence incomplete
        orphan / legacy recovered_orphan record (S2 patch2 HIGH):
        protection evidence must survive recovery -- the record stays
        in the index protect=True in protected/, so delete refuses,
        export refuses DuplicateShot and adopt refuses, instead of
        recovery quarantining the files and freeing the id for an
        unprotected re-export + delete. Only an explicit
        set_protected(False) exits a tombstone."""
        rec = dict(source) if source else {"shot_id": sid}
        rec.pop("recovered_orphan", None)
        rec.update({"shot_id": sid, "protect": True,
                    "jpeg_rel": f"protected/{sid}.jpg",
                    "meta_rel": f"protected/{sid}.json",
                    "protect_epoch": self._sane_epoch(epoch),
                    "protected_tombstone": True})
        try:
            _validate_record(rec, committed=True)
            if len(_compact_json_bytes(rec)) > _MAX_RECORD_BYTES:
                raise InvalidRecord("tombstone meta exceeds cap")
        except Exception:
            # Exact-cap source + marker would self-corrupt: keep a
            # minimal tombstone (original meta file, if any, is left
            # untouched by the tombstone reconcile path).
            rec = {"shot_id": sid, "protect": True,
                   "jpeg_rel": f"protected/{sid}.jpg",
                   "meta_rel": f"protected/{sid}.json",
                   "protect_epoch": self._sane_epoch(epoch),
                   "protected_tombstone": True}
        return rec

    def _stat_error_tombstone(self, sid, base_rec, parsed, jpeg, meta,
                              parts, reason, *, move_regular=True):
        """S8-A fail-safe protect for unreadable evidence.

        Creates/keeps a protected tombstone record; delete refuses and
        the id stays burned until the error clears AND explicit
        set_protected(False) exits. Zero quarantine, zero unlink, no
        meta write/heal over unreadable evidence. A regular partner
        file in captures/ moves to protected/ ONLY when that exact
        destination is proven absent (never os.replace over an
        unknown/stat_error/other entry). With move_regular=False
        (directory scan error) nothing moves at all: the destination
        directory itself is unproven."""
        source = parsed if parsed is not None else base_rec
        epochs = [r.get("protect_epoch", 0)
                  for r in (base_rec, parsed)
                  if r is not None
                  and type(r.get("protect_epoch", 0)) is int]
        rec = self._tombstone_record(
            sid, source, max(epochs) if epochs else 0)
        if move_regular:
            for states, suffix in ((jpeg, ".jpg"), (meta, ".json")):
                if states.get("captures") == "regular" \
                        and "protected" not in states:
                    dst = self.protected_dir / f"{sid}{suffix}"
                    if self._file_state(dst) == "absent":
                        try:
                            self._move_file(
                                self.captures_dir / f"{sid}{suffix}",
                                dst)
                            states["protected"] = "regular"
                            del states["captures"]
                        except OSError:
                            pass  # record tombstone still protects
        parts["fail_safe_protected"].append(sid)
        if sid not in parts["tombstones"]:
            parts["tombstones"].append(sid)
        parts["quarantine_events"].append({
            "event": "fail_safe_protect", "shot_id": sid,
            "reason": reason, "action": "protected_tombstone",
            "delete_refused": True, "zero_unlink": True})
        if base_rec is None or rec != base_rec:
            parts["reconciled"].append(sid)
            return rec
        return base_rec

    def _quarantine_redundant(self, sid, jpeg, meta, parts) -> bool:
        """S4 explicit-recover quarantine of redundant entries only:
        a captures/ duplicate when the protected/ regular copy
        survives, and a symlink/other entry when a regular copy of
        the same kind survives. Sole protected evidence (symlink/
        directory only, no regular copy) is NEVER quarantined by
        recover -- it stays a tombstone until explicit unprotect.
        Zero-unlink renames; victim targets are never touched.
        S8-A: any stat_error entry disables redundant quarantine for
        the whole shot -- unreadable evidence is never quarantined."""
        if any(st == "stat_error" for states in (jpeg, meta)
               for st in states.values()):
            return False
        moved = False
        for states, suffix in ((jpeg, ".jpg"), (meta, ".json")):
            regular = [loc for loc, st in states.items()
                       if st == "regular"]
            if len(regular) > 1 and "captures" in regular:
                _quarantine_path(
                    self.quarantine_dir,
                    self.captures_dir / f"{sid}{suffix}",
                    f"duplicate-{sid}")
                del states["captures"]
                regular = [loc for loc in regular if loc != "captures"]
                moved = True
            if regular:
                # Only captures/ other entries: a protected/ other
                # entry may be the sole protected evidence beside an
                # unprotected captures pair -- recover must not
                # quarantine protection away; explicit unprotect is
                # that exit.
                for loc in [loc for loc, st in states.items()
                            if st == "other" and loc == "captures"]:
                    _quarantine_path(
                        self.quarantine_dir,
                        self._loc_dir(loc) / f"{sid}{suffix}",
                        f"other-{sid}")
                    del states[loc]
                    moved = True
        if moved:
            parts["quarantined_extras"].append(sid)
            parts["corrupt_metas"].append(sid)
        return moved

    def _reconcile_tombstone(self, sid, base_rec, parsed, jpeg, meta,
                             jpeg_locs, meta_locs, other, parts):
        """Keep/create a protected tombstone: regular files move into
        protected/ (never quarantined out of it), a missing meta is
        healed from the tombstone record when a JPEG survives, a
        corrupt/mismatched meta is left byte-identical and reported
        (never quarantined away from protected evidence). Stable on
        re-recovery: a complete tombstone reports nothing."""
        source = parsed if parsed is not None else base_rec
        epochs = [r.get("protect_epoch", 0) for r in (base_rec, parsed)
                  if r is not None
                  and type(r.get("protect_epoch", 0)) is int]
        # A meta epoch far ahead of an index record is poison, not
        # evidence (same rule as the normal reconcile path).
        if base_rec is not None and parsed is not None and \
                parsed.get("protect_epoch", 0) > \
                base_rec.get("protect_epoch", 0) + 1:
            epochs = [base_rec.get("protect_epoch", 0)]
        rec = self._tombstone_record(sid, source,
                                     max(epochs) if epochs else 0)
        changed = base_rec is None or rec != base_rec
        corrupt = other or len(jpeg_locs) > 1 or len(meta_locs) > 1 \
            or not jpeg_locs
        hard_corrupt = False
        for kind, locs, suffix in (("jpeg", jpeg_locs, ".jpg"),
                                   ("meta", meta_locs, ".json")):
            if locs == ["captures"] and \
                    "protected" not in (jpeg if kind == "jpeg"
                                        else meta):
                self._move_file(
                    self._loc_dir("captures") / f"{sid}{suffix}",
                    self._loc_dir("protected") / f"{sid}{suffix}")
                if kind == "jpeg":
                    jpeg_locs = ["protected"]
                else:
                    meta_locs = ["protected"]
                changed = True
        if meta_locs == ["protected"] and parsed is not None:
            if self._normalised_record(parsed) != rec \
                    or sid in self._meta_epoch_sanitized:
                # Heal in place only when the meta differs in
                # location/epoch/marker fields; a substantively
                # different meta is preserved and reported, never
                # quarantined out of protected/.
                loc_fields = {"protect", "jpeg_rel", "meta_rel",
                              "protect_epoch", "protected_tombstone",
                              "recovered_orphan"}
                if {k: v for k, v in
                        self._normalised_record(parsed).items()
                        if k not in loc_fields} == {
                        k: v for k, v in rec.items()
                        if k not in loc_fields}:
                    self._write_meta("protected", sid, rec)
                    changed = True
                else:
                    corrupt = True
                    hard_corrupt = True
        elif not meta_locs and "protected" not in meta and jpeg_locs:
            self._write_meta("protected", sid, rec)
            meta_locs = ["protected"]
            changed = True
        elif meta_locs and parsed is None:
            corrupt = True  # corrupt meta preserved in place
            hard_corrupt = True
        # S7 idempotence: a stable fail-safe tombstone already in
        # the index (unchanged) does not re-report corruption on
        # every recovery; first creation/change and hard meta
        # corruption still report.
        if hard_corrupt or (corrupt and changed):
            parts["corrupt_metas"].append(sid)
        if changed:
            parts["tombstones"].append(sid)
            parts["reconciled"].append(sid)
            return rec
        return base_rec

    def _reconcile_shot(self, sid: str, base_rec: dict[str, Any] | None,
                        entry: dict[str, dict[str, str]],
                        parts: dict[str, list],
                        quarantine_orphans: bool = False,
                        fail_safe: bool = False,
                        ) -> dict[str, Any] | None:
        """Reconcile one shot's files/meta/index record toward
        protected. base_rec is the index record, or the parsed meta
        for an unindexed complete pair, or None for an unindexed
        incomplete orphan (never indexed unless it carries protected
        evidence, S2 patch2: then it becomes a protected tombstone;
        an unprotected orphan is quarantined only on the explicit
        recover_index path, so a preexisting foreign file still
        refuses a direct export with DuplicateShot and is never moved
        by an unrelated op). Returns the reconciled
        record to keep in the index, or None to drop / not index
        it. Mutates `parts` report lists."""
        jpeg, meta = entry["jpeg"], entry["meta"]
        regular = lambda states: [loc for loc, s in states.items()
                                  if s == "regular"]
        jpeg_locs, meta_locs = regular(jpeg), regular(meta)
        other = any(s == "other" for states in (jpeg, meta)
                    for s in states.values())
        parsed = None
        if len(meta_locs) == 1:
            parsed = self._parse_meta(
                self._loc_dir(meta_locs[0]) / f"{sid}.json", sid)
        # S8-A HIGH: unreadable evidence (stat_error entry, or a
        # regular meta whose open/read failed EACCES/ELOOP/EIO) =>
        # FAIL-SAFE PROTECT regardless of index authority. No orphan
        # quarantine, no id release, no delete; the tombstone stays
        # until the error clears + explicit unprotect. This precedes
        # every orphan/duplicate/heal path below.
        if any(s == "stat_error" for states in (jpeg, meta)
               for s in states.values()) \
                or sid in self._meta_unreadable:
            reason = "stat_error_unreadable_evidence" \
                if sid not in self._meta_unreadable else \
                f"meta_unreadable:errno={self._meta_unreadable[sid]}"
            return self._stat_error_tombstone(
                sid, base_rec, parsed, jpeg, meta, parts, reason)
        if quarantine_orphans and self._quarantine_redundant(
                sid, jpeg, meta, parts):
            jpeg_locs, meta_locs = regular(jpeg), regular(meta)
            other = any(st == "other" for states in (jpeg, meta)
                        for st in states.values())
            parsed = None
            if len(meta_locs) == 1:
                parsed = self._parse_meta(
                    self._loc_dir(meta_locs[0]) / f"{sid}.json", sid)
        complete_pair = len(jpeg_locs) == 1 and len(meta_locs) == 1 \
            and parsed is not None \
            and not parsed.get("recovered_orphan") \
            and not parsed.get("protected_tombstone")
        protected_orphan = "protected" in jpeg or "protected" in meta \
            or (parsed is not None and (
                parsed.get("protect") is True
                or parsed.get("protected_tombstone") is True
                or _rel_protected(parsed)))
        # S7 small patch (Critic HIGH-3): a non-regular (symlink/
        # FIFO/dir/other) jpeg or meta entry is never parsed, so it
        # never set _meta_invalid and bypassed fail-safe: with no
        # index authority for this shot and no readable unprotected
        # complete pair, protect state is unreadable (a symlink meta
        # may point at protect=true evidence) => same fail-safe
        # tombstone as a strict-invalid regular meta. Delete refuses
        # until explicit unprotect; zero-unlink (entries preserved,
        # regular partner moves to protected/ via tombstone path).
        nonregular_unreadable = other and not (
            complete_pair and parsed is not None
            and parsed.get("protect") is not True
            and not _rel_protected(parsed)
            and "protected" not in jpeg and "protected" not in meta)
        if base_rec is None and (fail_safe or sid in self._meta_invalid
                                 or nonregular_unreadable):
            # S7 FAIL-SAFE PROTECT: strict-invalid index (fail_safe)
            # or strict-invalid meta with no valid index authority.
            # No salvage guess: shot becomes a protected tombstone,
            # delete refuses, explicit unprotect is the only exit.
            # Structured quarantine event, zero unlink.
            parts["fail_safe_protected"].append(sid)
            parts["quarantine_events"].append({
                "event": "fail_safe_protect", "shot_id": sid,
                "reason": ("strict_invalid_index" if fail_safe else
                           f"strict_invalid_meta:"
                           f"{self._meta_invalid.get(sid)}"
                           if sid in self._meta_invalid else
                           "nonregular_entry_no_index_authority"),
                "action": "protected_tombstone",
                "delete_refused": True, "zero_unlink": True})
            if jpeg_locs and not meta_locs:
                parts["orphan_jpegs"].append(sid)
            if meta_locs and not jpeg_locs:
                parts["orphan_metas"].append(sid)
            return self._reconcile_tombstone(
                sid, parsed, parsed, jpeg, meta, jpeg_locs,
                meta_locs, other, parts)
        if base_rec is None and not complete_pair:
            if protected_orphan:
                # S2 patch2 HIGH: never quarantine protected evidence
                # away and free the id. Tombstone it (any reconcile,
                # not only explicit recover: protection must not
                # depend on which op notices first).
                if jpeg_locs and not meta_locs:
                    parts["orphan_jpegs"].append(sid)
                if meta_locs and not jpeg_locs:
                    parts["orphan_metas"].append(sid)
                return self._reconcile_tombstone(
                    sid, None, parsed, jpeg, meta, jpeg_locs,
                    meta_locs, other, parts)
            if not quarantine_orphans:
                return None  # foreign/preexisting: leave untouched
            # Incomplete/corrupt orphan: never index it. S4: explicit
            # recover quarantines regular AND symlink/other entries
            # unique (bytes/link preserved, victim untouched, id
            # stays retryable) -- no protected evidence exists here,
            # so this cannot free a protected shot.
            if jpeg_locs and not meta_locs:
                parts["orphan_jpegs"].append(sid)
            if meta_locs:
                parts["orphan_metas"].append(sid)
                if parsed is None or parsed.get("recovered_orphan"):
                    parts["corrupt_metas"].append(sid)
            moved = False
            for states, suffix in ((jpeg, ".jpg"), (meta, ".json")):
                for loc in list(states):
                    dest = _quarantine_path(
                        self.quarantine_dir,
                        self._loc_dir(loc) / f"{sid}{suffix}",
                        f"orphan-{sid}")
                    parts["quarantine_events"].append({
                        "event": "quarantine", "shot_id": sid,
                        "kind": "orphan",
                        "quarantined_to": str(dest),
                        "zero_unlink": True})
                    moved = True
            if moved:
                parts["quarantined_orphans"].append(sid)
            return None
        if base_rec is not None and (
                base_rec.get("protected_tombstone")
                or base_rec.get("recovered_orphan")):
            base_protected = base_rec.get("protect") is True \
                or _rel_protected(base_rec)
            if base_rec.get("protected_tombstone") or base_protected \
                    or protected_orphan:
                return self._reconcile_tombstone(
                    sid, base_rec, parsed, jpeg, meta, jpeg_locs,
                    meta_locs, other, parts)
            # Unprotected legacy recovered_orphan: patch1 contract.
            if not quarantine_orphans:
                parts["corrupt_metas"].append(sid)
                return base_rec
            parts["dropped"].append(sid)
            parts["corrupt_metas"].append(sid)
            self._reconcile_shot(sid, None, entry, parts,
                                 quarantine_orphans=True)
            return None
        if base_rec is None:
            base_rec = parsed  # unindexed complete pair: merge it
            parts["merged"].append(sid)
        if other or len(jpeg_locs) > 1 or len(meta_locs) > 1:
            # Symlink/non-regular entry or duplicate regular copies:
            # never write through a link, never guess the authentic
            # duplicate. S4: with any protected evidence (record/
            # meta protect or protected rel, or a protected-location
            # entry) the record becomes a protected tombstone --
            # delete blocked, explicit unprotect is the deterministic
            # exit that quarantines the extras. Without protected
            # evidence keep the record corrupt (delete_exported is
            # the exit; no false protect success).
            if base_rec.get("protect") is True \
                    or _rel_protected(base_rec) \
                    or protected_orphan:
                return self._reconcile_tombstone(
                    sid, base_rec, parsed, jpeg, meta, jpeg_locs,
                    meta_locs, other, parts)
            parts["corrupt_metas"].append(sid)
            return base_rec
        base = self._normalised_record(base_rec)
        protected_evidence = base["protect"] is True \
            or (parsed is not None and (
                parsed.get("protect") is True
                or _rel_protected(parsed))) \
            or "protected" in jpeg_locs or "protected" in meta_locs
        target = "protected" if protected_evidence else "captures"
        epoch = base["protect_epoch"]
        if parsed is not None:
            meta_epoch = parsed.get("protect_epoch", 0)
            # S2 patch2: a meta epoch far ahead of the index record
            # is poison/corruption, not split state -- a real split
            # protect is exactly index+1. Never adopt it (it would
            # brick protect at exhaustion); the meta is rewritten
            # with the sane epoch by the split-only heal below.
            if meta_epoch <= epoch + 1:
                epoch = max(epoch, meta_epoch)
        epoch = self._sane_epoch(epoch)
        # Bump when recovery itself completes a protect that neither
        # raw record flag recorded (file-location or rel-only
        # evidence; normalised protect=True must not hide that).
        if target == "protected" \
                and base_rec.get("protect") is not True \
                and (parsed is None
                     or parsed.get("protect") is not True):
            epoch = self._next_epoch(epoch)
        new_rec = dict(base)
        new_rec.update({"protect": target == "protected",
                        "jpeg_rel": f"{target}/{sid}.jpg",
                        "meta_rel": f"{target}/{sid}.json",
                        "protect_epoch": epoch})
        changed = new_rec != base
        # JPEG: move the sole regular copy into the target location.
        if len(jpeg_locs) == 1 and jpeg_locs[0] != target:
            self._move_file(
                self._loc_dir(jpeg_locs[0]) / f"{sid}.jpg",
                self._loc_dir(target) / f"{sid}.jpg")
            jpeg_locs = [target]
            changed = True
        if not jpeg_locs and not new_rec.get("protected_tombstone"):
            parts["corrupt_metas"].append(sid)  # jpeg missing: dangling
        # S7: dangling fail-safe tombstone (symlink/dir/missing jpeg)
        # is a stable protected state, not repeated corruption:
        # second recovery stays idempotent ("none").
        # Meta: move an already-correct meta, otherwise quarantine
        # the corrupt/mismatched meta (bytes preserved) and rewrite
        # it from the reconciled record; regenerate a missing meta
        # from the index record when the JPEG survives.
        meta_ok = parsed is not None \
            and sid not in self._meta_epoch_sanitized \
            and self._normalised_record(parsed) == new_rec
        if meta_ok and meta_locs and meta_locs[0] != target:
            self._move_file(
                self._loc_dir(meta_locs[0]) / f"{sid}.json",
                self._loc_dir(target) / f"{sid}.json")
            changed = True
        elif not meta_ok:
            # A meta differing only in protect/rel/epoch is split
            # protect state, not corruption: move + rewrite it. A
            # substantively different or unparseable meta is
            # quarantined (bytes preserved) and healed from the index.
            loc_fields = {"protect", "jpeg_rel", "meta_rel",
                          "protect_epoch"}
            split_only = parsed is not None and {
                k: v for k, v in self._normalised_record(parsed).items()
                if k not in loc_fields} == {
                k: v for k, v in new_rec.items()
                if k not in loc_fields}
            if meta_locs and split_only:
                if meta_locs[0] != target:
                    self._move_file(
                        self._loc_dir(meta_locs[0]) / f"{sid}.json",
                        self._loc_dir(target) / f"{sid}.json")
            elif meta_locs:
                dest = _quarantine_path(
                    self.quarantine_dir,
                    self._loc_dir(meta_locs[0]) / f"{sid}.json",
                    f"corrupt-meta-{sid}")
                parts["corrupt_metas"].append(sid)
                parts["quarantine_events"].append({
                    "event": "quarantine", "shot_id": sid,
                    "kind": "corrupt_meta",
                    "reason": self._meta_invalid.get(
                        sid, "meta_mismatch"),
                    "quarantined_to": str(dest),
                    "zero_unlink": True})
            elif jpeg_locs and not new_rec.get("protected_tombstone"):
                parts["corrupt_metas"].append(sid)  # meta missing
            if jpeg_locs or meta_locs:
                self._write_meta(target, sid, new_rec)
                changed = True
        if changed:
            parts["reconciled"].append(sid)
        # Keep the original record object when nothing changed so a
        # healthy index is byte-stable (second recovery is "none").
        return new_rec if changed else base_rec

    def _reconcile_disk(self, index: dict[str, Any] | None,
                        quarantine_orphans: bool = False,
                        fail_safe_all: bool = False,
                        record_only_ids=()):
        """Reconcile every shot on disk against `index` (None =
        rebuild from disk evidence). fail_safe_all (strict-invalid
        index was quarantined): EVERY shot on disk becomes a
        protected tombstone -- the invalid index may have recorded
        protection we must not salvage-guess or drop. S8-A:
        record_only_ids (ids enumerated fail-safe-only from a
        strict-invalid index, no files on disk) also become protected
        tombstones so their ids are never freed; a directory
        scan_error fail-safe protects every indexed/visible shot
        record-only with zero moves/quarantine. Under flock."""
        parts: dict[str, list] = {
            k: [] for k in ("merged", "reconciled",
                            "quarantined_orphans", "dropped",
                            "orphan_jpegs", "orphan_metas",
                            "corrupt_metas", "tombstones",
                            "epoch_sanitized", "quarantined_extras",
                            "fail_safe_protected")}
        parts["quarantine_events"] = []
        pending_epoch = list(self._pending_epoch_sanitized)
        self._pending_epoch_sanitized = []
        self._meta_epoch_sanitized = set()
        self._meta_invalid = {}
        self._meta_unreadable = {}
        stems = self._disk_stems()
        parts["scan_errors"] = list(self._scan_errors)
        parts["stat_errors"] = list(self._stat_errors)
        floor = self._seq_floor(stems)
        kept: list[dict[str, Any]] = []
        indexed: set[str] = set()
        if self._scan_errors:
            # S8-A MED iterdir: a directory could not be scanned
            # (EACCES/...). Entries there are unknown -- they may be
            # protected shots. Fail-safe protect every indexed and
            # every visible shot as a record-only tombstone: no file
            # moves (destination unproven; os.replace could overwrite
            # an unknown entry), no orphan quarantine, no id release,
            # no delete. Session does not crash; after the error
            # clears, reconcile moves files to protected/ and only an
            # explicit unprotect exits.
            reason = "scan_error:" + ",".join(
                f"{e['loc']}:errno={e['errno']}"
                for e in self._scan_errors)
            if index is not None:
                floor = max(floor, index["next_seq"])
                for rec in index["shots"]:
                    sid = rec["shot_id"]
                    indexed.add(sid)
                    entry = stems.get(sid, {"jpeg": {}, "meta": {}})
                    kept.append(self._stat_error_tombstone(
                        sid, rec, None, entry["jpeg"], entry["meta"],
                        parts, reason, move_regular=False))
            for sid in sorted(stems):
                if sid in indexed:
                    continue
                entry = stems[sid]
                parsed = None
                meta_locs = [loc for loc, st in entry["meta"].items()
                             if st == "regular"]
                if len(meta_locs) == 1:
                    parsed = self._parse_meta(
                        self._loc_dir(meta_locs[0]) / f"{sid}.json",
                        sid)
                kept.append(self._stat_error_tombstone(
                    sid, None, parsed, entry["jpeg"], entry["meta"],
                    parts, reason, move_regular=False))
                indexed.add(sid)
            for sid in sorted(set(record_only_ids) - indexed):
                kept.append(self._stat_error_tombstone(
                    sid, None, None, {}, {}, parts,
                    "record_only_strict_invalid_index",
                    move_regular=False))
                indexed.add(sid)
        else:
            if index is not None:
                floor = max(floor, index["next_seq"])
                for rec in index["shots"]:
                    sid = rec["shot_id"]
                    indexed.add(sid)
                    entry = stems.get(sid, {"jpeg": {}, "meta": {}})
                    reconciled = self._reconcile_shot(
                        sid, rec, entry, parts,
                        quarantine_orphans=quarantine_orphans)
                    if reconciled is not None:
                        kept.append(reconciled)
            for sid in sorted(stems):
                if sid in indexed:
                    continue
                rec = self._reconcile_shot(
                    sid, None, stems[sid], parts,
                    quarantine_orphans=quarantine_orphans,
                    fail_safe=fail_safe_all)
                if rec is not None:
                    kept.append(rec)
                    indexed.add(sid)
            # S8-A MED: record-only protected evidence in a
            # strict-invalid index (no jpeg/meta on disk) must not be
            # dropped with its id freed for re-export+delete. The id
            # becomes a protected tombstone; explicit unprotect is
            # the exit. Enumeration is fail-safe-only (see
            # _enumerate_index_shot_ids): it can only add protection.
            for sid in sorted(set(record_only_ids) - indexed):
                kept.append(self._stat_error_tombstone(
                    sid, None, None, {}, {}, parts,
                    "record_only_strict_invalid_index",
                    move_regular=False))
                indexed.add(sid)
        # S8-A patch (Critic HIGH-3): the kept set must be
        # casefold-unique or the rebuilt index fails its own schema
        # and persist silently drops it. Indexed records come first
        # and win, except a protected/tombstone record always wins
        # over an unprotected case-variant (fail-safe direction);
        # the losing spelling stays burned via the winner
        # (export DuplicateShot / delete refusal are casefold).
        deduped: list[dict[str, Any]] = []
        kept_pos: dict[str, int] = {}
        for rec in kept:
            folded = rec["shot_id"].casefold()
            if folded not in kept_pos:
                kept_pos[folded] = len(deduped)
                deduped.append(rec)
            elif (rec.get("protect") is True
                  or rec.get("protected_tombstone")) and not (
                    deduped[kept_pos[folded]].get("protect") is True
                    or deduped[kept_pos[folded]].get(
                        "protected_tombstone")):
                deduped[kept_pos[folded]] = rec
        kept = deduped
        parts["epoch_sanitized"].extend(pending_epoch)
        parts["epoch_sanitized"].extend(self._meta_epoch_sanitized)
        self._meta_epoch_sanitized = set()
        for key in parts:
            if key not in ("quarantine_events", "scan_errors",
                           "stat_errors"):
                parts[key] = sorted(set(parts[key]))
        new_index = {"schema_version": 1,
                     "next_seq": _clamp_next_seq(floor),
                     "shots": kept}
        return new_index, parts

    @staticmethod
    def _report_parts(parts: dict[str, list]) -> dict[str, Any]:
        return {"orphan_jpegs": parts["orphan_jpegs"],
                "orphan_metas": parts["orphan_metas"],
                "corrupt_metas": parts["corrupt_metas"],
                "reconciled_shots": parts["reconciled"],
                "quarantined_orphans": parts["quarantined_orphans"],
                "dropped_orphan_records": parts["dropped"],
                "protected_tombstones": parts["tombstones"],
                "epoch_sanitized": parts.get("epoch_sanitized", []),
                "quarantined_extras": parts.get(
                    "quarantined_extras", []),
                "fail_safe_protected": parts.get(
                    "fail_safe_protected", []),
                "scan_errors": parts.get("scan_errors", []),
                "stat_errors": parts.get("stat_errors", []),
                "quarantine_events": parts.get(
                    "quarantine_events", [])}

    def _persist_reconciled(self, index: dict[str, Any]) -> None:
        try:
            self._persist_index(index)
        except InvalidRecord:
            # recover_index reports rebuild_blocked; files kept.
            # S8-A patch: an unpersistable rebuild no longer frees
            # record-only ids -- the missing-index path re-enumerates
            # the quarantined index and re-tombstones them in memory
            # on every op until a persistable index lands.
            pass

    @staticmethod
    def _enumerate_index_shot_ids(path: Path) -> list[str]:
        """S8-A fail-safe-only shot_id enumeration from a strict-
        invalid (already quarantined) index.

        This is NOT salvage parsing: no protect/epoch/rel/record
        value is ever trusted or used to unprotect, delete or heal.
        The only use is adding protected tombstones for record-only
        ids (no files on disk) so a strict-invalid index cannot free
        a protected shot_id for re-export+delete. False positives
        only over-protect (explicit unprotect exits). Bounded:
        regular file only (symlink/FIFO/dir never opened),
        O_NOFOLLOW, at most _MAX_INDEX_BYTES scanned, at most
        _MAX_INDEX_SHOTS ids, exact shot_id shape only.

        S8-A patch (Critic HIGH-3/MED-1): ids are deduped by
        casefold (first spelling kept) -- enumerating both
        SIM_000009_X and sim_000009_x built a rebuilt index that
        failed its own casefold-unique schema, persist silently
        dropped it, and the next (missing-index) recovery freed
        the ids. The kept spelling tombstones the casefold class:
        re-export of any spelling is DuplicateShot and delete of
        any spelling refuses. JSON unicode escapes in the key
        ("\\u0073hot_id") and/or value ("SIM_000009_\\u0058") are
        matched too (semantically identical JSON); the delimiting
        quotes must be literal, so a pattern inside a string value
        (escaped quotes) still does not match. An unreadable
        quarantined index raises typed StatUnreadable instead of
        returning []: unknown record-only ids must never be freed
        by an enumeration that could not read its evidence.

        S8-B (Critic re-judge MED-1 residual): the bounded scan
        (<=_MAX_INDEX_BYTES) is read whole, so a key/value token
        split across any read-chunk boundary -- including a
        >1 KiB whitespace gap between key, colon and value -- is
        still enumerated (no overlap-tail heuristic).

        S8-B patch (Critic MED-1 dilution): NO sniff-then-one-codec.
        Every plausible transcoding is tried and matches are
        UNIONED: raw UTF-8, plus UTF-16LE/BE and UTF-32LE/BE at
        every byte alignment (offsets 0-1 / 0-3), BOM or BOM-less.
        A BOM-less UTF-16/32 index diluted by a long non-ASCII
        (e.g. CJK) prefix, or a UTF-8 prefix followed by a UTF-16
        body at any alignment, therefore still enumerates its
        record-only ids instead of returning [] and freeing a
        protected tombstone. Decode errors replace, never raise;
        false positives across transcodings only over-protect
        (the literal-quote pattern still excludes shot_id patterns
        inside string values in the true encoding). Residual bound
        unchanged: ids past the first _MAX_INDEX_BYTES /
        _MAX_INDEX_SHOTS are not enumerated (exporter only ever
        writes UTF-8 compact indexes well inside the bound)."""
        try:
            st = os.lstat(path)
        except OSError as exc:
            if _is_absent_oserror(exc):
                return []
            raise StatUnreadable(
                f"quarantined index stat unreadable: {exc}",
                errno_value=exc.errno, path=path) from exc
        if not stat.S_ISREG(st.st_mode):
            return []

        def _esc_alt(ch: str) -> bytes:
            # literal ch, or its JSON \uXXXX escape (hex any case)
            hexpart = b"".join(
                (b"[" + bytes([c]) + b"]" if chr(c).isdigit() else
                 b"[" + bytes([c]).lower() + bytes([c]).upper() + b"]")
                for c in f"{ord(ch):04x}".encode())
            return b"(?:" + re.escape(ch.encode()) + rb"|\\u" \
                + hexpart + b")"

        key = b"".join(_esc_alt(c) for c in "shot_id")
        pattern = re.compile(
            b'"' + key + rb'"\s*:\s*"'
            rb'((?:[A-Za-z0-9_\-]|\\u[0-9a-fA-F]{4}){1,64})"')
        ids: list[str] = []
        seen: set[str] = set()  # casefolded ids already kept
        try:
            fd = os.open(path, os.O_RDONLY
                         | getattr(os, "O_NOFOLLOW", 0)
                         | getattr(os, "O_NONBLOCK", 0))
        except OSError as exc:
            if _is_absent_oserror(exc):
                return []
            raise StatUnreadable(
                f"quarantined index unreadable: {exc}",
                errno_value=exc.errno, path=path) from exc
        try:
            chunks = []
            remaining = _MAX_INDEX_BYTES
            while remaining > 0:
                chunk = os.read(fd, min(1 << 20, remaining))
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
            raw_all = b"".join(chunks)
            del chunks
        except OSError as exc:
            raise StatUnreadable(
                f"quarantined index read unreadable: {exc}",
                errno_value=exc.errno, path=path) from exc
        finally:
            os.close(fd)
        # S8-B patch: union of ALL plausible transcodings (see
        # docstring). Raw first so the true-encoding spelling wins
        # casefold dedupe; then UTF-16/32 LE/BE at each alignment.
        candidates: list[bytes] = [raw_all]
        if raw_all[:3] == b"\xef\xbb\xbf":
            candidates.append(raw_all[3:])
        for codec, width in (("utf-16-le", 2), ("utf-16-be", 2),
                             ("utf-32-le", 4), ("utf-32-be", 4)):
            for offset in range(width):
                if offset >= len(raw_all):
                    continue
                try:
                    text = raw_all[offset:].decode(
                        codec, errors="replace")
                except Exception:
                    continue
                # Cheap gate before re-encoding: the pattern needs
                # a literal shot_id key (or its \u escape, which
                # still contains "shot" only if unescaped; escaped
                # keys contain "u0073hot_id" -- accept either).
                if "shot_id" not in text and "hot_id" not in text \
                        and "\\u" not in text:
                    continue
                candidates.append(
                    text.encode("utf-8", errors="replace"))
        del raw_all
        for data in candidates:
            for m in pattern.finditer(data):
                raw = re.sub(
                    rb"\\u([0-9a-fA-F]{4})",
                    lambda mm: bytes([int(mm.group(1), 16)])
                    if int(mm.group(1), 16) < 128 else b"\x00",
                    m.group(1))
                try:
                    sid = raw.decode("ascii")
                except UnicodeDecodeError:
                    continue
                if not _SHOT_ID_RE.match(sid):
                    continue
                folded = sid.casefold()
                if folded not in seen:
                    seen.add(folded)
                    ids.append(sid)
                    if len(ids) >= _MAX_INDEX_SHOTS:
                        return ids
        return ids

    def _quarantined_index_ids(self) -> list[str]:
        """S8-A patch (Critic HIGH-3): record-only ids from every
        previously quarantined strict-invalid index still in
        quarantine/. Consulted on the missing-index path too: if a
        rebuilt index could not persist (or the index file was
        later removed), the quarantined evidence still tombstones
        its ids on every recovery instead of freeing them on the
        second pass. Casefold-deduped, first spelling kept. A
        quarantine scan failure raises typed StatUnreadable
        (unknown evidence never frees ids); a proven-absent
        quarantine dir means no such evidence."""
        try:
            entries = sorted(self.quarantine_dir.iterdir(),
                             key=lambda x: x.name)
        except OSError as exc:
            if _is_absent_oserror(exc):
                return []
            raise StatUnreadable(
                f"quarantine scan unreadable: {exc}",
                errno_value=exc.errno,
                path=self.quarantine_dir) from exc
        ids: list[str] = []
        seen: set[str] = set()
        for entry in entries:
            if not (entry.name.startswith("session_index.corrupt-")
                    and entry.name.endswith("-session_index.json")):
                continue
            for sid in self._enumerate_index_shot_ids(entry):
                folded = sid.casefold()
                if folded not in seen:
                    seen.add(folded)
                    ids.append(sid)
        return ids

    def _read_or_recover_index(
            self, quarantine_orphans: bool = False,
            ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        """Under flock. Corrupt/truncated/missing index -> quarantine
        by rename + rebuild from complete jpeg+meta pairs only;
        incomplete orphans are quarantined, never indexed. A valid
        index is reconciled against the files (split protect state
        toward protected, meta healed from the index, complete
        unindexed pairs merged, incomplete orphans quarantined,
        legacy recovered_orphan records dropped). Returns
        (index, report|None); report is None only when disk and
        index already agree exactly. A reconciled index that differs
        from disk is persisted here (under the caller's flock), so a
        direct retry protect/adopt/delete -- not only an explicit
        recover_index -- leaves index, meta and files coherent; an
        index too large to persist is left for recover_index to
        report as rebuild_blocked, files preserved."""
        # S8-A: proven-absent only via ENOENT/ENOTDIR; stat_error
        # raises typed StatUnreadable below (nothing quarantined,
        # replaced or released while the index is unreadable).
        index_exists = self._file_state(self.index_path) != "absent"
        try:
            index = self._read_index_strict()
        except StatUnreadable:
            raise
        except CorruptIndex as exc:
            # S7: NO salvage parse. Quarantine the strict-invalid
            # index by rename (zero unlink, structured event) and
            # FAIL-SAFE PROTECT every shot on disk: protection the
            # invalid index may have recorded is never dropped.
            dest = _quarantine_path(self.quarantine_dir, self.index_path,
                                    "session_index.corrupt")
            rebuilt, parts = self._reconcile_disk(
                None, quarantine_orphans=quarantine_orphans,
                fail_safe_all=True,
                record_only_ids=self._enumerate_index_shot_ids(dest))
            parts["quarantine_events"].insert(0, {
                "event": "quarantine", "kind": "session_index",
                "reason": str(exc), "quarantined_to": str(dest),
                "fail_safe_protect": True, "zero_unlink": True})
            report = {"action": "quarantine_and_rebuild",
                      "reason": str(exc), "quarantined_to": str(dest),
                      "recovered_shots": [s["shot_id"]
                                          for s in rebuilt["shots"]],
                      "next_seq": rebuilt["next_seq"],
                      **self._report_parts(parts)}
            self._persist_reconciled(rebuilt)
            self.last_recovery = report
            return rebuilt, report
        if not index_exists:
            # S8-A patch (Critic HIGH-3): a missing index must not
            # forget record-only evidence from a previously
            # quarantined strict-invalid index (unpersistable
            # rebuild, or index file later removed): re-enumerate
            # quarantine/ so those ids stay tombstoned on every
            # recovery, never freed on the second pass.
            rebuilt, parts = self._reconcile_disk(
                None, quarantine_orphans=quarantine_orphans,
                record_only_ids=self._quarantined_index_ids())
            if rebuilt["shots"] or parts["quarantined_orphans"] \
                    or parts["reconciled"] or parts["scan_errors"] \
                    or parts["stat_errors"] \
                    or parts["fail_safe_protected"]:
                report = {"action": "rebuild_missing_index",
                          "reason": "index missing but captures present",
                          "quarantined_to": None,
                          "recovered_shots": [s["shot_id"] for s in
                                              rebuilt["shots"]],
                          "next_seq": rebuilt["next_seq"],
                          **self._report_parts(parts)}
                self._persist_reconciled(rebuilt)
                self.last_recovery = report
                return rebuilt, report
            return index, None
        reconciled, parts = self._reconcile_disk(
            index, quarantine_orphans=quarantine_orphans)
        if reconciled == index and not any(parts.values()):
            return index, None
        if parts["scan_errors"] or parts["stat_errors"]:
            action = "stat_error_fail_safe"
            reason = ("unreadable stat/scan evidence (EACCES/...); "
                      "shots fail-safe protected, delete refused, "
                      "nothing quarantined or released")
        elif parts["epoch_sanitized"] and not parts["merged"] \
                and not parts["corrupt_metas"]:
            action = "epoch_sanitized"
            reason = ("invalid protect_epoch sanitised to 0 in "
                      "index/meta; protect preserved, healed index "
                      "persisted")
        elif parts["merged"]:
            action = "merge_orphans"
            reason = "complete captures on disk missing from valid index"
        elif parts["corrupt_metas"]:
            action = "report_corrupt_meta"
            reason = ("index/meta/files diverged; reconciled toward "
                      "protected and meta healed from the index where "
                      "possible, unhealable records preserved")
        else:
            action = "reconcile_files"
            reason = ("split captures/protected state or incomplete "
                      "orphans reconciled; orphans quarantined, "
                      "never indexed")
        report = {"action": action, "reason": reason,
                  "quarantined_to": None,
                  "recovered_shots": [s["shot_id"]
                                      for s in reconciled["shots"]],
                  "next_seq": reconciled["next_seq"],
                  **self._report_parts(parts)}
        if reconciled != index or parts["epoch_sanitized"]:
            # Persist also when only the on-disk epoch was poisoned:
            # the in-memory index is already sanitised, disk is not.
            self._persist_reconciled(reconciled)
        self.last_recovery = report
        return reconciled, report

    def _index_bytes_checked(self, index: dict[str, Any]) -> bytes:
        """Encode an index only if our own reader would accept it back:
        full schema validation (incl. next_seq cap) + byte cap +
        structural prescan, all before commit. Refuse rather than
        write a self-corrupt index. Compact encoding is the fallback
        when indent whitespace alone would exceed the byte cap."""
        try:
            self._validate_index_schema(index)
        except CorruptIndex as exc:
            raise InvalidRecord(
                f"session index fails its own schema; refusing commit: {exc}"
            ) from exc
        data = _strict_json_bytes(index)
        if len(data) > _MAX_INDEX_BYTES:
            data = _compact_json_bytes(index)
        if len(data) > _MAX_INDEX_BYTES or not _prescan_index(data):
            raise InvalidRecord(
                "session index would exceed its read caps; "
                "refusing commit before anything is linked")
        return data

    def _sweep_stale_tmps(self) -> list[str]:
        """S8-B soak finding: SIGKILL mid-export leaves .cand_* tmp
        files that recover_index never swept (index still valid).
        Quarantine-by-rename (zero-unlink) only tmp files whose
        embedded writer pid is provably dead: own pid (in-flight
        threads), live/reused pid, unreadable scan, symlink or
        non-regular entries are all left exactly as-is. Called
        only from recover_index under the flock; encode happens
        outside the flock, so the dead-pid check is what makes
        this safe against a concurrent live exporter."""
        swept = []
        pat = re.compile(
            r"^\.cand_(?:jpg|meta|index)_(\d+)_\d+_\d+_"
            r"[0-9a-f]+\.(?:jpg|json)\.tmp$")
        for directory in (self.output_dir, self.captures_dir,
                          self.protected_dir):
            try:
                entries = list(directory.iterdir())
            except OSError:
                continue  # scan error: fail-safe, sweep nothing
            for entry in entries:
                m = pat.match(entry.name)
                if not m:
                    continue
                try:
                    pid = int(m.group(1))
                except ValueError:
                    continue  # unparseable pid: cannot prove dead
                # S8-B patch (Critic MED-3): a planted tmp with a
                # huge pid (e.g. 99999999999999999999) must not
                # crash recover_index via os.kill OverflowError.
                # Out-of-range pid = cannot prove dead: keep.
                if pid == os.getpid() or pid <= 1 \
                        or pid > 2 ** 31 - 1:
                    continue
                try:
                    st = os.lstat(entry)
                except OSError:
                    continue
                if not stat.S_ISREG(st.st_mode):
                    continue
                try:
                    os.kill(pid, 0)
                    continue  # writer alive (or pid reused): keep
                except ProcessLookupError:
                    pass  # provably dead: stale
                except (OSError, OverflowError):
                    continue  # cannot prove dead: keep
                try:
                    dest = _quarantine_path(
                        self.quarantine_dir, entry, "stale-tmp")
                    swept.append(dest.name)
                except OSError:
                    continue
        return swept

    def recover_index(self) -> dict[str, Any]:
        """Public structured recovery: flock, quarantine+rebuild if needed,
        persist rebuilt index atomically, return the report dict."""
        self._check_dirs()
        with self._op_guard():
            fd = self._acquire_flock()
            try:
                stale_tmps = self._sweep_stale_tmps()
                try:
                    index, report = self._read_or_recover_index(
                        quarantine_orphans=True)
                except StatUnreadable as exc:
                    # S8-A: index itself unreadable. Structured
                    # fail-safe report, no crash, nothing quarantined/
                    # replaced/released; retry after the error clears.
                    report = {"action": "stat_error_fail_safe",
                              "reason": str(exc),
                              "quarantined_to": None,
                              "recovered_shots": [],
                              "orphan_jpegs": [], "orphan_metas": [],
                              "corrupt_metas": [],
                              "reconciled_shots": [],
                              "quarantined_orphans": [],
                              "dropped_orphan_records": [],
                              "protected_tombstones": [],
                              "epoch_sanitized": [],
                              "quarantined_extras": [],
                              "fail_safe_protected": [],
                              "scan_errors": [],
                              "stat_errors": [exc.to_dict()],
                              "quarantine_events": [{
                                  "event": "fail_safe_protect",
                                  "kind": "session_index",
                                  "reason": str(exc),
                                  "delete_refused": True,
                                  "zero_unlink": True}],
                              "next_seq": None,
                              "stale_tmps_quarantined": stale_tmps}
                    self.last_recovery = report
                    return report
                if report is None:
                    report = {"action": "none", "reason": "index valid",
                              "quarantined_to": None,
                              "recovered_shots": [s["shot_id"] for s in index["shots"]],
                              "orphan_jpegs": [], "orphan_metas": [],
                              "corrupt_metas": [],
                              "reconciled_shots": [],
                              "quarantined_orphans": [],
                              "dropped_orphan_records": [],
                              "protected_tombstones": [],
                              "epoch_sanitized": [],
                              "quarantined_extras": [],
                              "fail_safe_protected": [],
                              "scan_errors": [], "stat_errors": [],
                              "quarantine_events": [],
                              "next_seq": index["next_seq"],
                              "stale_tmps_quarantined": stale_tmps}
                    self.last_recovery = report
                    return report
                try:
                    index_bytes = self._index_bytes_checked(index)
                except InvalidRecord as e:
                    # Never persist an index our reader would quarantine
                    # next time; files on disk are preserved as-is.
                    report = {**report,
                              "action": "rebuild_blocked_index_too_large",
                              "stale_tmps_quarantined": stale_tmps,
                              "reason": str(e)}
                    self.last_recovery = report
                    return report
                tmp = _write_tmp_excl(self.output_dir, ".cand_index_", ".json.tmp",
                                      lambda fh: fh.write(index_bytes),
                                      self.quarantine_dir)
                os.replace(tmp, self.index_path)
                _fsync_dir(self.output_dir)
                fd = self._reconcile_index_after_replace(fd)
                report = {**report,
                          "stale_tmps_quarantined": stale_tmps}
                self.last_recovery = report
                return report
            finally:
                _release_lock_fd(fd)

    def next_seq_floor(self) -> int:
        """Never reuse a seq that exists on disk or in the index. Read-only:
        a corrupt index floors from the disk scan without mutating it."""
        floor = 1
        for directory in (self.captures_dir, self.protected_dir):
            if directory.is_symlink() or not directory.is_dir():
                continue
            try:
                entries = list(directory.iterdir())
            except OSError as exc:
                # S8-A: unreadable directory => seq floor unproven;
                # typed refusal instead of a floor that could reuse
                # a protected shot's seq/id.
                raise StatUnreadable(
                    f"next_seq_floor scan unreadable: {exc}",
                    errno_value=exc.errno, path=directory) from exc
            for p in entries:
                m = re.match(r"SIM_(\d+)_", p.name)
                if m:
                    seq = int(m.group(1)) if len(m.group(1)) <= 9 else _MAX_NEXT_SEQ
                    floor = max(floor, _clamp_next_seq(seq + 1))
        try:
            idx = self._read_index_strict()
            floor = max(floor, idx["next_seq"])
            for s in idx["shots"]:
                m = re.match(r"SIM_(\d+)_", s["shot_id"])
                if m:
                    seq = int(m.group(1)) if len(m.group(1)) <= 9 else _MAX_NEXT_SEQ
                    floor = max(floor, _clamp_next_seq(seq + 1))
        except CorruptIndex:
            pass
        return _clamp_next_seq(floor)

    # -- protect / delete / validate (integrated semantics) -------------
    def _loc_dir(self, loc: str) -> Path:
        return self.protected_dir if loc == "protected" else self.captures_dir

    @staticmethod
    def _record_loc(rec: dict[str, Any]) -> str:
        if rec.get("protect") is True or _rel_protected(rec):
            return "protected"
        return "captures"

    def validate_exported(self, shot_id: str) -> tuple[dict[str, Any], Path, Path]:
        """Strictly validate an exporter-committed shot for adoption:
        index record present, jpeg+meta regular non-symlink files in
        the recorded location, meta strict-parses and equals the index
        record. Symlinked/unindexed files are refused typed."""
        if type(shot_id) is not str or not _SHOT_ID_RE.match(shot_id):
            raise ExporterNotFound(f"unsafe shot_id {shot_id!r}")
        self._check_dirs()
        with self._op_guard():
            fd = self._acquire_flock()
            try:
                index, _report = self._read_or_recover_index()
                # S8-A patch: no adopt on scan-error evidence (a
                # duplicate/protected entry may be hidden).
                self._raise_if_scan_error(shot_id)
                rec = next((r for r in index["shots"]
                            if r["shot_id"] == shot_id), None)
                if rec is None:
                    raise ExporterNotFound(
                        f"{shot_id} not in exporter index; refusing adopt")
                if rec.get("protected_tombstone"):
                    # S7: explicit adopt of a fail-safe tombstone is
                    # allowed ONLY as a complete regular protected
                    # pair with no duplicate/other-location entries
                    # (checked below: regular files + meta == index);
                    # protect is preserved into the store. Dangling/
                    # corrupt/duplicate tombstones still refuse.
                    other = (self.captures_dir
                             if self._record_loc(rec) == "protected"
                             else self.protected_dir)
                    if not (type(rec.get("width")) is int
                            and type(rec.get("height")) is int
                            and rec["width"] > 0
                            and rec["height"] > 0):
                        raise CorruptIndex(
                            f"{shot_id} tombstone lacks complete "
                            "exporter record (width/height); "
                            "refusing adopt")
                    if any(self._file_state(other / f"{shot_id}{sfx}")
                           != "absent"
                           for sfx in (".jpg", ".json")):
                        raise CorruptIndex(
                            f"{shot_id} tombstone has duplicate/"
                            "other-location entries; refusing adopt")
                loc = self._record_loc(rec)
                jpeg_path = self._loc_dir(loc) / f"{shot_id}.jpg"
                meta_path = self._loc_dir(loc) / f"{shot_id}.json"
                self._raise_if_stat_error(
                    (jpeg_path, meta_path), shot_id)
                for path in (jpeg_path, meta_path):
                    if self._file_state(path) != "regular":
                        raise CorruptIndex(
                            f"{path} is not a regular file; refusing adopt")
                on_disk = self._parse_meta(meta_path, shot_id)
                if on_disk is None or on_disk.get("recovered_orphan") \
                        or self._normalised_record(on_disk) \
                        != self._normalised_record(rec):
                    raise CorruptIndex(
                        f"{shot_id} meta on disk does not match index; "
                        "refusing adopt")
                return self._normalised_record(rec), jpeg_path, meta_path
            finally:
                _release_lock_fd(fd)

    def exported_record(self, shot_id: str) -> dict[str, Any] | None:
        """Current index record for shot_id (normalised) or None, under
        flock. Integrated delete prechecks exporter protect/corruption
        through this before touching the ShotStore, so a protected or
        corrupt exporter copy blocks delete with nothing moved."""
        if type(shot_id) is not str or not _SHOT_ID_RE.match(shot_id):
            raise ExporterNotFound(f"unsafe shot_id {shot_id!r}")
        self._check_dirs()
        with self._op_guard():
            fd = self._acquire_flock()
            try:
                index, _report = self._read_or_recover_index()
                rec = next((r for r in index["shots"]
                            if r["shot_id"] == shot_id), None)
                return self._normalised_record(rec) if rec else None
            finally:
                _release_lock_fd(fd)

    def _unprotect_exit(self, fd, index, rec):
        """S4 deterministic public exit from an abnormal protected
        state (tombstone / symlink / directory / duplicate /
        corrupt-meta / protected-extra) on explicit
        set_protected(False). Caller holds the flock.

        Rules (zero-unlink, no protected loss): the protected
        regular JPEG wins and becomes the captures/ shot; else a
        captures/ regular JPEG stays live; else the shot exits
        dangling (meta-only). Every other entry -- duplicates,
        symlink/other plants, corrupt or substantively mismatched
        metas -- is quarantined by rename (link targets never
        touched), never overwritten. The healed meta + index commit
        last; any failure before the index replace rolls every
        rename back, and a kill/ENOSPC between steps leaves a state
        reconcile + retry unprotect converges from. Returns
        (new_rec, fd)."""
        shot_id = rec["shot_id"]
        paths = {(loc, kind): self._loc_dir(loc) / f"{shot_id}{suffix}"
                 for loc in ("captures", "protected")
                 for kind, suffix in (("jpeg", ".jpg"),
                                      ("meta", ".json"))}
        states = {k: self._file_state(v) for k, v in paths.items()}
        if "stat_error" in states.values():
            # S8-A: explicit unprotect exits only after the error
            # clears; while evidence is unreadable nothing moves.
            self._raise_if_stat_error(paths.values(), shot_id)
        if states[("protected", "jpeg")] == "regular":
            live_jpeg_loc = "protected"
        elif states[("captures", "jpeg")] == "regular":
            live_jpeg_loc = "captures"
        else:
            live_jpeg_loc = None
        # Live meta: prefer the live JPEG's location, else protected.
        meta_order = [live_jpeg_loc, "protected", "captures"] \
            if live_jpeg_loc else ["protected", "captures"]
        live_meta_loc = None
        live_meta_parsed = None
        for loc in dict.fromkeys(x for x in meta_order if x):
            if states[(loc, "meta")] == "regular":
                live_meta_loc = loc
                live_meta_parsed = self._parse_meta(
                    paths[(loc, "meta")], shot_id)
                break
        loc_fields = {"protect", "jpeg_rel", "meta_rel",
                      "protect_epoch", "protected_tombstone",
                      "recovered_orphan"}
        meta_corrupt = live_meta_loc is not None and (
            live_meta_parsed is None or {
                k: v for k, v in
                self._normalised_record(live_meta_parsed).items()
                if k not in loc_fields} != {
                k: v for k, v in self._normalised_record(rec).items()
                if k not in loc_fields})
        new_rec = self._normalised_record(rec)
        new_rec.pop("protected_tombstone", None)
        new_rec.pop("recovered_orphan", None)
        new_rec.update({"protect": False,
                        "jpeg_rel": f"captures/{shot_id}.jpg",
                        "meta_rel": f"captures/{shot_id}.json",
                        "protect_epoch": self._next_epoch(
                            new_rec["protect_epoch"])})
        _validate_record(new_rec, committed=True)
        meta_bytes = _strict_json_bytes(new_rec)
        if len(meta_bytes) > _MAX_RECORD_BYTES:
            meta_bytes = _compact_json_bytes(new_rec)
        if len(meta_bytes) > _MAX_RECORD_BYTES:
            raise InvalidRecord("committed meta exceeds cap")
        new_index = {"schema_version": 1,
                     "next_seq": index["next_seq"],
                     "shots": [new_rec if r["shot_id"] == shot_id
                               else r for r in index["shots"]]}
        index_bytes = self._index_bytes_checked(new_index)
        orig_meta_bytes = None
        if live_meta_parsed is not None and not meta_corrupt:
            orig_meta_bytes = _strict_json_bytes(
                self._normalised_record(live_meta_parsed))
            if len(orig_meta_bytes) > _MAX_RECORD_BYTES:
                orig_meta_bytes = _compact_json_bytes(
                    self._normalised_record(live_meta_parsed))
        keep = set()
        if live_jpeg_loc:
            keep.add((live_jpeg_loc, "jpeg"))
        if live_meta_loc and not meta_corrupt:
            keep.add((live_meta_loc, "meta"))
        moved: list[tuple[Path, Path]] = []  # (current, original)
        meta_replaced = False
        index_replaced = False
        try:
            # Quarantine every non-live entry first (duplicates,
            # symlink/other, corrupt meta), freeing captures/ names.
            for key in (("captures", "jpeg"), ("captures", "meta"),
                        ("protected", "jpeg"), ("protected", "meta")):
                if key not in keep and states[key] != "absent":
                    dest = _quarantine_path(
                        self.quarantine_dir, paths[key],
                        f"exit-{shot_id}")
                    moved.append((dest, paths[key]))
            if live_jpeg_loc == "protected":
                os.replace(paths[("protected", "jpeg")],
                           paths[("captures", "jpeg")])
                moved.append((paths[("captures", "jpeg")],
                              paths[("protected", "jpeg")]))
            if live_meta_loc == "protected" and not meta_corrupt:
                os.replace(paths[("protected", "meta")],
                           paths[("captures", "meta")])
                moved.append((paths[("captures", "meta")],
                              paths[("protected", "meta")]))
            tmp_meta = _write_tmp_excl(
                self.captures_dir, ".cand_meta_", ".json.tmp",
                lambda fh: fh.write(meta_bytes), self.quarantine_dir)
            os.replace(tmp_meta, paths[("captures", "meta")])
            meta_replaced = True
            tmp_index = _write_tmp_excl(
                self.output_dir, ".cand_index_", ".json.tmp",
                lambda fh: fh.write(index_bytes), self.quarantine_dir)
            os.replace(tmp_index, self.index_path)
            index_replaced = True
            fd = self._reconcile_index_after_replace(fd)
            _fsync_dir(self.captures_dir)
            _fsync_dir(self.protected_dir)
            _fsync_dir(self.output_dir)
        except BaseException:
            if not index_replaced:
                # Healed meta first: quarantine it when the original
                # meta was quarantined/absent/corrupt, so restoring
                # the quarantines cannot collide with it.
                if meta_replaced and (live_meta_loc is None
                                      or meta_corrupt) and \
                        os.path.lexists(paths[("captures", "meta")]):
                    try:
                        _quarantine_path(
                            self.quarantine_dir,
                            paths[("captures", "meta")],
                            "rollback-meta")
                    except OSError:
                        pass
                for current, original in reversed(moved):
                    try:
                        if os.path.lexists(current) \
                                and not os.path.lexists(original):
                            os.replace(current, original)
                    except OSError:
                        pass
                if meta_replaced and orig_meta_bytes is not None \
                        and live_meta_loc is not None and \
                        os.path.lexists(paths[(live_meta_loc, "meta")]):
                    try:
                        tmp_restore = _write_tmp_excl(
                            self._loc_dir(live_meta_loc),
                            ".cand_meta_", ".json.tmp",
                            lambda fh: fh.write(orig_meta_bytes),
                            self.quarantine_dir)
                        os.replace(tmp_restore,
                                   paths[(live_meta_loc, "meta")])
                    except OSError:
                        pass
            raise
        return new_rec, fd

    def set_protected(self, shot_id: str, value: bool,
                      _restore_tombstone: bool = False) -> dict[str, Any]:
        """Move an exported shot captures/ <-> protected/ and mirror
        the flag in meta+index, under flock. A protected exporter JPEG
        is therefore not sitting plainly in captures/ while the store
        claims protect; delete_exported refuses it. Zero unlink:
        moves are renames, meta/index are tmp+replace. S2 patch2:
        explicit unprotect also exits a protected tombstone / dangling
        protected record (record-only when no JPEG survives); epoch
        wrap-resets at exhaustion instead of bricking protect.
        S2.3: set_protected(False) is idempotent-success on an
        already-unprotected dangling record (jpeg absent, meta
        regular/absent, no protected-location file, no tombstone
        marker) -- the half state left when ENOSPC/SIGKILL lands
        between the exporter exit and the store half must converge
        on retry, never stick protected. Protecting a dangling
        record still refuses (no false Protect success), except the
        internal _restore_tombstone revert, which only restores a
        tombstone marker+protection that an exit just removed."""
        if type(shot_id) is not str or not _SHOT_ID_RE.match(shot_id):
            raise ExporterNotFound(f"unsafe shot_id {shot_id!r}")
        if type(value) is not bool:
            raise InvalidRecord("protect value must be bool")
        self._check_dirs()
        with self._op_guard():
            fd = self._acquire_flock()
            try:
                index, _report = self._read_or_recover_index()
                # S8-A patch (Critic MED-2/HIGH-1): no protect/
                # unprotect transition while a directory scan_error
                # persists -- checked before the record lookup so an
                # invisible protected orphan cannot be mistaken for
                # a store-only/absent shot. Explicit unprotect is
                # the exit only after the error clears.
                self._raise_if_scan_error(shot_id)
                rec = next((r for r in index["shots"]
                            if r["shot_id"] == shot_id), None)
                if rec is None:
                    # Case-variant record exists: never report
                    # absent/store-only (integrated would toggle
                    # the store half alone); exit via exact
                    # spelling. Typed refusal, nothing touched.
                    if any(r["shot_id"].casefold()
                           == shot_id.casefold()
                           for r in index["shots"]):
                        raise CorruptIndex(
                            f"{shot_id} case-variant of an indexed "
                            "shot; refusing protect transition")
                    raise ExporterNotFound(f"{shot_id} not in exporter index")
                # S8-A: no protect/unprotect transition while any of
                # the shot's entries is unreadable (stat_error).
                # Explicit unprotect is the exit only after it clears.
                self._raise_if_stat_error(
                    [self._loc_dir(loc) / f"{shot_id}{suffix}"
                     for loc in ("captures", "protected")
                     for suffix in (".jpg", ".json")], shot_id)
                if not value:
                    # S4: abnormal protected state (tombstone /
                    # symlink / duplicate / directory / protected
                    # extra beside an unprotected record) exits via
                    # the deterministic quarantine exit, never a
                    # false success or a no-exit refusal. The normal
                    # complete-pair / dangling shapes keep the
                    # original path below byte-for-byte.
                    _states = {
                        (loc, kind): self._file_state(
                            self._loc_dir(loc) / f"{shot_id}{suffix}")
                        for loc in ("captures", "protected")
                        for kind, suffix in (("jpeg", ".jpg"),
                                             ("meta", ".json"))}
                    _src = self._record_loc(rec)
                    _normal_shape = _src == "protected" and \
                        _states[("captures", "jpeg")] == "absent" and \
                        _states[("captures", "meta")] == "absent" and \
                        _states[("protected", "jpeg")] in (
                            "regular", "absent") and \
                        _states[("protected", "meta")] in (
                            "regular", "absent")
                    _protected_entries = any(
                        _states[("protected", kind)] != "absent"
                        for kind in ("jpeg", "meta"))
                    if not _normal_shape and (
                            _src == "protected" or _protected_entries
                            or rec.get("protected_tombstone")):
                        new_rec, fd = self._unprotect_exit(
                            fd, index, rec)
                        return new_rec
                src_loc = self._record_loc(rec)
                dst_loc = "protected" if value else "captures"
                src_jpeg = self._loc_dir(src_loc) / f"{shot_id}.jpg"
                src_meta = self._loc_dir(src_loc) / f"{shot_id}.json"
                dst_jpeg = self._loc_dir(dst_loc) / f"{shot_id}.jpg"
                dst_meta = self._loc_dir(dst_loc) / f"{shot_id}.json"
                jpeg_state = self._file_state(src_jpeg)
                meta_state = self._file_state(src_meta)
                if src_loc == dst_loc:
                    # Reconcile already healed split state toward
                    # protected; only claim success when the files
                    # really are here (never false success on a
                    # dangling record). A tombstone stays a tombstone
                    # on protect-again; only explicit unprotect exits.
                    if jpeg_state == "regular" and meta_state == "regular":
                        return self._normalised_record(rec)
                    # S2.3 dangling-exit idempotence: already
                    # unprotected, jpeg gone, meta regular/absent,
                    # nothing in protected/, no tombstone marker.
                    # This is the exited half state; succeeding is
                    # what lets the store half converge on retry.
                    # Any protected-location file, symlink/other
                    # entry, tombstone marker or protect=True record
                    # still refuses -- no bypass of a real Protect.
                    if (not value and jpeg_state == "absent"
                            and meta_state in ("regular", "absent")
                            and rec.get("protect") is not True
                            and not rec.get("protected_tombstone")
                            and self._file_state(
                                self.protected_dir / f"{shot_id}.jpg")
                            == "absent"
                            and self._file_state(
                                self.protected_dir / f"{shot_id}.json")
                            == "absent"):
                        return self._normalised_record(rec)
                    raise CorruptIndex(
                        f"{shot_id} dangling in {src_loc}/; "
                        "refusing false protect success")
                # S2 patch2 dangling/tombstone exit: explicit unprotect
                # is the owner exit from a protected tombstone and
                # from a dangling protected record whose JPEG no
                # longer survives (nothing left to protect; record /
                # meta move to captures/, then delete can drop it).
                # Protecting a dangling record still refuses, and a
                # symlink/other entry is never moved or written
                # through in either direction.
                dangling_unprotect = not value \
                    and jpeg_state == "absent" \
                    and self._file_state(dst_jpeg) == "absent"
                # S2.3 revert of a tombstone exit whose jpeg does not
                # survive: record-only restore of marker+protection.
                dangling_restore = _restore_tombstone and value \
                    and jpeg_state == "absent" \
                    and self._file_state(dst_jpeg) == "absent"
                if jpeg_state != "regular" and not dangling_unprotect \
                        and not dangling_restore:
                    raise CorruptIndex(
                        f"{src_jpeg} is not a regular file")
                if meta_state in ("other", "stat_error"):
                    raise CorruptIndex(
                        f"{src_meta} is not a regular file")
                if jpeg_state == "regular" and \
                        self._file_state(dst_jpeg) != "absent":
                    raise DuplicateShot(
                        f"{shot_id} already present in {dst_loc}/")
                if self._file_state(dst_meta) != "absent":
                    raise DuplicateShot(
                        f"{shot_id} already present in {dst_loc}/")
                new_rec = self._normalised_record(rec)
                new_rec.pop("protected_tombstone", None)
                if _restore_tombstone and value:
                    # Revert preserves the tombstone marker (S2.3
                    # MED4): a failed integrated exit must not turn
                    # a tombstone into a normal adoptable record.
                    new_rec["protected_tombstone"] = True
                new_rec.pop("recovered_orphan", None)
                new_rec.update({"protect": value,
                                "jpeg_rel": f"{dst_loc}/{shot_id}.jpg",
                                "meta_rel": f"{dst_loc}/{shot_id}.json",
                                # S2 patch2: wrap-reset at exhaustion,
                                # never brick protect (epoch poisoning).
                                "protect_epoch": self._next_epoch(
                                    new_rec["protect_epoch"])})
                _validate_record(new_rec, committed=True)
                meta_bytes = _strict_json_bytes(new_rec)
                if len(meta_bytes) > _MAX_RECORD_BYTES:
                    meta_bytes = _compact_json_bytes(new_rec)
                if len(meta_bytes) > _MAX_RECORD_BYTES:
                    raise InvalidRecord("committed meta exceeds cap")
                new_index = {"schema_version": 1,
                             "next_seq": index["next_seq"],
                             "shots": [new_rec if r["shot_id"] == shot_id
                                       else r for r in index["shots"]]}
                index_bytes = self._index_bytes_checked(new_index)
                # S2 rollback contract: before the index replace, any
                # failure (ENOSPC at meta/index tmp, replace, ...) must
                # restore files AND the original meta content -- moving
                # the already-rewritten meta back to captures/ left
                # meta protect=true vs index protect=false. After the
                # index replace the protect is committed: never roll
                # back, callers reconcile by re-reading the record.
                orig_meta_bytes = _strict_json_bytes(
                    self._normalised_record(rec))
                if len(orig_meta_bytes) > _MAX_RECORD_BYTES:
                    orig_meta_bytes = _compact_json_bytes(
                        self._normalised_record(rec))
                moved: list[tuple[Path, Path]] = []
                # A corrupt/mismatched meta (tombstone exit) is
                # quarantined byte-identical, never overwritten by
                # the healed meta (zero-unlink).
                meta_corrupt = meta_state == "regular" and (
                    self._parse_meta(src_meta, shot_id) is None
                    or self._normalised_record(
                        self._parse_meta(src_meta, shot_id))
                    != self._normalised_record(rec))
                meta_replaced = False
                index_replaced = False
                try:
                    if jpeg_state == "regular":
                        os.replace(src_jpeg, dst_jpeg); moved.append((dst_jpeg, src_jpeg))
                    if meta_state == "regular" and meta_corrupt:
                        dest = _quarantine_path(
                            self.quarantine_dir, src_meta,
                            f"corrupt-meta-{shot_id}")
                        moved.append((dest, src_meta))
                    elif meta_state == "regular":
                        os.replace(src_meta, dst_meta); moved.append((dst_meta, src_meta))
                    tmp_meta = _write_tmp_excl(
                        self._loc_dir(dst_loc), ".cand_meta_", ".json.tmp",
                        lambda fh: fh.write(meta_bytes), self.quarantine_dir)
                    os.replace(tmp_meta, dst_meta); meta_replaced = True
                    tmp_index = _write_tmp_excl(
                        self.output_dir, ".cand_index_", ".json.tmp",
                        lambda fh: fh.write(index_bytes), self.quarantine_dir)
                    try:
                        _assert_lock_held(self.lock_path, fd)
                    except LockLostError:
                        if os.path.lexists(tmp_index):
                            _quarantine_path(self.quarantine_dir, tmp_index, "locklost-index")
                        raise
                    os.replace(tmp_index, self.index_path)
                    index_replaced = True
                    fd = self._reconcile_index_after_replace(fd)
                    _fsync_dir(self._loc_dir(src_loc))
                    _fsync_dir(self._loc_dir(dst_loc))
                    _fsync_dir(self.output_dir)
                except BaseException:
                    if not index_replaced:
                        for dst, src in reversed(moved):
                            try:
                                if os.path.lexists(dst) \
                                        and not os.path.lexists(src):
                                    os.replace(dst, src)
                            except OSError:
                                pass
                        if meta_replaced and meta_state == "regular" \
                                and not meta_corrupt \
                                and os.path.lexists(src_meta):
                            try:
                                tmp_restore = _write_tmp_excl(
                                    self._loc_dir(src_loc), ".cand_meta_",
                                    ".json.tmp",
                                    lambda fh: fh.write(orig_meta_bytes),
                                    self.quarantine_dir)
                                os.replace(tmp_restore, src_meta)
                            except OSError:
                                pass
                        elif meta_replaced and (meta_state != "regular"
                                                or meta_corrupt) \
                                and os.path.lexists(dst_meta):
                            # Healed meta for a dangling/tombstone
                            # exit: quarantine it on rollback so the
                            # pre-op dangling state is restored.
                            try:
                                _quarantine_path(
                                    self.quarantine_dir, dst_meta,
                                    "rollback-meta")
                            except OSError:
                                pass
                    raise
                return new_rec
            finally:
                _release_lock_fd(fd)

    def delete_exported(self, shot_id: str) -> bool:
        """Delete the exporter copy: jpeg+meta renamed to quarantine
        (zero unlink, bytes preserved) and the index record removed,
        under flock. Returns False iff protected or unreadable
        (S8-A stat_error/scan_error: nothing touched, id not
        released); True if deleted or already proven absent
        (idempotent retry)."""
        if type(shot_id) is not str or not _SHOT_ID_RE.match(shot_id):
            raise ExporterNotFound(f"unsafe shot_id {shot_id!r}")
        self._check_dirs()
        with self._op_guard():
            fd = self._acquire_flock()
            try:
                try:
                    index, _report = self._read_or_recover_index()
                except StatUnreadable:
                    return False  # S8-A: unreadable index, fail-safe
                # S8-A patch (Critic HIGH-1): any scan_error in the
                # reconcile just run refuses delete outright -- the
                # unscannable directory may hide an unindexed
                # protected orphan reconcile could not tombstone.
                # No delete, no id release, nothing quarantined.
                if self._scan_errors:
                    return False
                rec = next((r for r in index["shots"]
                            if r["shot_id"] == shot_id), None)
                if rec is not None and self._record_loc(rec) == "protected":
                    return False
                # Casefold class: a protected/tombstone record under
                # a case-variant spelling burns this spelling too
                # (record-only enumeration keeps one spelling).
                if any(r["shot_id"].casefold() == shot_id.casefold()
                       and self._record_loc(r) == "protected"
                       for r in index["shots"]):
                    return False
                # Direct meta probe (defence in depth): a regular
                # meta in either location that is unreadable,
                # strict-invalid, or carries protect/tombstone/
                # protected-rel evidence blocks delete even if the
                # index record is missing/stale. A healed/normal
                # unprotected meta (protect=False, captures rel)
                # does not block the normal delete exit.
                for loc in ("captures", "protected"):
                    meta_path = self._loc_dir(loc) / f"{shot_id}.json"
                    if self._file_state(meta_path) == "regular":
                        parsed = self._parse_meta(meta_path, shot_id)
                        if parsed is None or parsed.get(
                                "protect") is True or parsed.get(
                                "protected_tombstone") \
                                or _rel_protected(parsed):
                            return False
                loc = self._record_loc(rec) if rec else "captures"
                paths = [self._loc_dir(loc) / f"{shot_id}.jpg",
                         self._loc_dir(loc) / f"{shot_id}.json",
                         self.protected_dir / f"{shot_id}.jpg",
                         self.protected_dir / f"{shot_id}.json"]
                states = [self._file_state(p) for p in paths]
                # S8-A: any unreadable entry blocks delete (False,
                # never True, no quarantine, id not released).
                if "stat_error" in states:
                    return False
                # A protected-location file blocks delete even if the
                # index record is missing/stale.
                if any(st != "absent" for st in states[2:]):
                    return False
                new_index = {"schema_version": 1,
                             "next_seq": index["next_seq"],
                             "shots": [r for r in index["shots"]
                                       if r["shot_id"] != shot_id]}
                index_bytes = self._index_bytes_checked(new_index)
                # S2 rollback contract: before the index replace, any
                # failure (ENOSPC quarantining the second file or
                # writing the index tmp) restores already-quarantined
                # files to captures/ so the index never points at
                # missing files. After the index replace the delete is
                # committed: never roll back.
                quarantined: list[tuple[Path, Path]] = []
                index_replaced = False
                try:
                    for path in paths[:2]:
                        if self._file_state(path) in ("regular",
                                                      "other"):
                            dest = _quarantine_path(
                                self.quarantine_dir, path, "deleted-export")
                            quarantined.append((dest, path))
                    if rec is not None:
                        tmp_index = _write_tmp_excl(
                            self.output_dir, ".cand_index_", ".json.tmp",
                            lambda fh: fh.write(index_bytes),
                            self.quarantine_dir)
                        try:
                            _assert_lock_held(self.lock_path, fd)
                        except LockLostError:
                            if os.path.lexists(tmp_index):
                                _quarantine_path(self.quarantine_dir, tmp_index, "locklost-index")
                            raise
                        os.replace(tmp_index, self.index_path)
                        index_replaced = True
                        fd = self._reconcile_index_after_replace(fd)
                        _fsync_dir(self.output_dir)
                except BaseException:
                    if not index_replaced:
                        for dest, path in reversed(quarantined):
                            try:
                                if os.path.lexists(dest) \
                                        and not os.path.lexists(path):
                                    os.rename(dest, path)
                            except OSError:
                                pass
                    raise
                _fsync_dir(self.captures_dir)
                return True
            finally:
                _release_lock_fd(fd)

    # -- export ---------------------------------------------------------
    def export(
        self,
        *,
        pixels_u8: np.ndarray,
        shot_id: str,
        record: dict[str, Any],
        exif_bytes: bytes | None = None,
        icc_bytes: bytes | None = None,
        quality: int = 95,
        subsampling: int = 0,
        cancel_event: threading.Event | None = None,
        fault_hook: Callable[[str], None] | None = None,
        _test_only_fault_hook: bool = False,
    ) -> ExportResult:
        if type(shot_id) is not str or not _SHOT_ID_RE.match(shot_id):
            raise ValueError(f"unsafe shot_id {shot_id!r}")
        # S8-A: fault_hook is caller code inside the export boundary
        # (it could mutate pixels/record mid-commit). Locked: it is
        # honoured ONLY behind the explicit test flag; the public
        # capture API (IntegratedSession.capture) never exposes it.
        if fault_hook is not None and _test_only_fault_hook is not True:
            raise TypeError(
                "fault_hook is test-only; pass "
                "_test_only_fault_hook=True explicitly")
        if type(_test_only_fault_hook) is not bool:
            raise TypeError("_test_only_fault_hook must be bool")
        _validate_cancel_event(cancel_event)
        _validate_rgb_array(pixels_u8, "pixels_u8")
        if type(quality) is not int or not (1 <= quality <= 100):
            raise ValueError("quality must be int 1..100")
        if type(subsampling) is not int or subsampling not in (0, 1, 2):
            raise ValueError("subsampling must be int 0, 1 or 2")
        if not (1 <= int(pixels_u8.shape[0]) <= 65500) \
                or not (1 <= int(pixels_u8.shape[1]) <= 65500):
            raise ValueError(
                "JPEG dimensions must be 1..65500 px; refusing "
                "untyped encoder failure")
        for blob, name in ((exif_bytes, "exif_bytes"),
                           (icc_bytes, "icc_bytes")):
            if blob is not None and not isinstance(
                    blob, (bytes, bytearray, memoryview)):
                raise ValueError(f"{name} must be bytes or None")
        self._check_dirs()
        # S8-A precheck before encode: unreadable index/shot entries
        # refuse typed with nothing written/quarantined (the commit
        # loop rechecks under flock; this only avoids tmp noise).
        self._raise_if_stat_error([self.index_path], shot_id)
        # S8-A patch (MED-2): scan precheck before encode so a
        # scan_error refusal writes/quarantines nothing at all
        # (not even a rollback tmp). Known ids keep DuplicateShot;
        # a brand-new id refuses typed StatUnreadable. The commit
        # loop rechecks under flock.
        for _loc, _dir in (("captures", self.captures_dir),
                           ("protected", self.protected_dir)):
            try:
                list(_dir.iterdir())
            except OSError as exc:
                try:
                    _idx = self._read_index_strict()
                except Exception:
                    _idx = None
                if _idx is not None and any(
                        s["shot_id"].casefold()
                        == shot_id.casefold()
                        for s in _idx["shots"]):
                    raise DuplicateShot(
                        f"{shot_id} already in index") from exc
                raise StatUnreadable(
                    f"{shot_id} directory scan unreadable "
                    f"({_loc}: errno={exc.errno}); fail-safe "
                    "protect, refusing until the error clears",
                    errno_value=exc.errno, path=_dir) from exc
        if any(self._file_state(p) == "stat_error" for p in (
                self.captures_dir / f"{shot_id}.jpg",
                self.captures_dir / f"{shot_id}.json",
                self.protected_dir / f"{shot_id}.jpg",
                self.protected_dir / f"{shot_id}.json")):
            raise DuplicateShot(
                f"{shot_id} stat unreadable; refusing overwrite")
        _validate_record(record)  # exact-type strict JSON, caps, pre-encode
        # Deep snapshot via strict JSON round-trip: later mutation of
        # the caller's nested record (e.g. during encode) cannot make
        # meta and index diverge.
        record = parse_strict_json_bytes(
            _strict_json_bytes(record),
            max_bytes=8 * _MAX_RECORD_BYTES)
        h, w = int(pixels_u8.shape[0]), int(pixels_u8.shape[1])
        jpeg_path = self.captures_dir / f"{shot_id}.jpg"
        meta_path = self.captures_dir / f"{shot_id}.json"
        if jpeg_path.suffix.lower() in RAW_EXTENSIONS:
            raise ValueError("RAW output forbidden")

        _fired_stages: set[str] = set()

        def hook(stage: str) -> None:
            # Each stage fires at most once per export, even if the
            # commit loop retries after a lock/index change.
            if fault_hook is not None and stage not in _fired_stages:
                _fired_stages.add(stage)
                fault_hook(stage)

        rec = dict(record)
        rec.update({"shot_id": shot_id, "width": w, "height": h,
                    "jpeg_rel": f"captures/{shot_id}.jpg",
                    "meta_rel": f"captures/{shot_id}.json",
                    "protect": False, "protect_epoch": 0})
        _validate_record(rec, committed=True)
        meta_bytes = _strict_json_bytes(rec)  # allow_nan=False
        if len(meta_bytes) > _MAX_RECORD_BYTES:
            meta_bytes = _compact_json_bytes(rec)
        if len(meta_bytes) > _MAX_RECORD_BYTES:
            raise InvalidRecord(
                f"committed meta {len(meta_bytes)}B exceeds "
                f"{_MAX_RECORD_BYTES}B cap; refusing false success")
        exif_out = sanitize_exif(exif_bytes, w, h)

        tmp_jpg = tmp_meta = tmp_index = None
        linked: list[Path] = []
        index_committed = False  # S2: after index replace, no rollback
        recovery: dict[str, Any] | None = None
        try:
            _check_cancel(cancel_event, "cancelled_before_export")
            # Encode OUTSIDE the flock: lock hold is commit-only, so a
            # concurrent exporter/process is delayed by milliseconds,
            # not by JPEG encode time.
            def write_jpeg(fh: io.BufferedWriter) -> None:
                hook("encode_start")
                img = Image.fromarray(pixels_u8, mode="RGB")
                kw: dict[str, Any] = {"format": "JPEG", "quality": quality,
                                      "subsampling": subsampling}
                if icc_bytes:
                    kw["icc_profile"] = icc_bytes
                if exif_out:
                    kw["exif"] = exif_out
                img.save(fh, **kw)
                hook("encode_done")

            tmp_jpg = _write_tmp_excl(self.captures_dir, ".cand_jpg_", ".jpg.tmp",
                                      write_jpeg, self.quarantine_dir)
            _check_cancel(cancel_event, "cancelled_after_jpeg_encode")

            with self._op_guard():
                # Commit loop: if the lock file or index changed under
                # us mid-commit (split-brain plant / non-flock writer),
                # roll back our links and retry against the fresh
                # index instead of overwriting another commit.
                for _attempt in range(4):
                    fd = self._acquire_flock()  # timeout -> typed, fail-closed
                    try:
                        self._check_dirs()
                        _check_cancel(cancel_event, "cancelled_before_commit")
                        index, recovery = self._read_or_recover_index()
                        index_snap = self._index_snapshot()
                        if any(s["shot_id"].casefold() == shot_id.casefold()
                               for s in index["shots"]):
                            raise DuplicateShot(f"{shot_id} already in index")
                        # S8-A patch (Critic MED-2/HIGH-1): export of
                        # a brand-new id also refuses typed while a
                        # scan_error persists (the unscannable dir
                        # may hide this id as a protected orphan;
                        # DuplicateShot above still wins for known
                        # ids). Nothing is linked/committed.
                        self._raise_if_scan_error(shot_id)
                        if any(self._file_state(p) != "absent" for p in (
                                jpeg_path, meta_path,
                                self.protected_dir / f"{shot_id}.jpg",
                                self.protected_dir / f"{shot_id}.json")):
                            # S8-A: stat_error also blocks (id not
                            # released, never overwrite unknown).
                            raise DuplicateShot(
                                f"{shot_id} already on disk; refusing overwrite")
                        new_index = {"schema_version": 1,
                                     "next_seq": index["next_seq"],
                                     "shots": list(index["shots"]) + [rec]}
                        m = re.match(r"SIM_(\d+)_", shot_id)
                        if m:
                            seq = int(m.group(1)) if len(m.group(1)) <= 9 \
                                else _MAX_NEXT_SEQ
                            new_index["next_seq"] = _clamp_next_seq(max(
                                index["next_seq"], seq + 1))
                        index_bytes = self._index_bytes_checked(new_index)
                        hook("meta_write")
                        tmp_meta = _write_tmp_excl(
                            self.captures_dir, ".cand_meta_", ".json.tmp",
                            lambda fh: fh.write(meta_bytes),
                            self.quarantine_dir)
                        hook("index_write")
                        tmp_index = _write_tmp_excl(
                            self.output_dir, ".cand_index_", ".json.tmp",
                            lambda fh: fh.write(index_bytes),
                            self.quarantine_dir)
                        _check_cancel(cancel_event, "cancelled_before_commit")
                        hook("commit")
                        if not self._lock_still_ours(fd) \
                                or self._index_snapshot() != index_snap:
                            for tmp in (tmp_meta, tmp_index):
                                if tmp is not None and os.path.lexists(tmp):
                                    _quarantine_path(
                                        self.quarantine_dir, tmp, "tmp")
                            tmp_meta = tmp_index = None
                            continue
                        # No-overwrite commit: link() raises EEXIST
                        # rather than clobber, even vs a non-flock writer.
                        os.link(tmp_jpg, jpeg_path)
                        linked.append(jpeg_path)
                        os.link(tmp_meta, meta_path)
                        linked.append(meta_path)
                        hook("index_commit")
                        _check_cancel(cancel_event,
                                      "cancelled_at_index_commit")
                        if not self._lock_still_ours(fd) \
                                or self._index_snapshot() != index_snap:
                            # A concurrent export under a replaced lock
                            # may have orphan-merged OUR just-linked
                            # shot into the fresh index. That is our
                            # commit, not a duplicate: recognise the
                            # exact record + files and succeed instead
                            # of quarantining indexed files and then
                            # failing DuplicateShot on retry.
                            own_merged = False
                            try:
                                fresh = self._read_index_strict()
                                own_merged = any(
                                    self._normalised_record(r)
                                    == self._normalised_record(rec)
                                    for r in fresh["shots"]) \
                                    and jpeg_path.is_file() \
                                    and not jpeg_path.is_symlink() \
                                    and meta_path.is_file() \
                                    and not meta_path.is_symlink()
                            except CorruptIndex:
                                own_merged = False
                            if tmp_index is not None \
                                    and os.path.lexists(tmp_index):
                                _quarantine_path(self.quarantine_dir,
                                                 tmp_index, "tmp")
                            tmp_index = None
                            if own_merged:
                                index_committed = True
                                recovery = {
                                    "action": "merge_orphans",
                                    "reason": "concurrent export merged "
                                              "this shot into the index",
                                    "quarantined_to": None,
                                    "recovered_shots": [shot_id],
                                    "orphan_jpegs": [], "orphan_metas": [],
                                    "corrupt_metas": [],
                                    "reconciled_shots": [],
                                    "quarantined_orphans": [],
                                    "dropped_orphan_records": [],
                                    "protected_tombstones": [],
                                    "epoch_sanitized": [],
                                    "quarantined_extras": [],
                                    "next_seq": fresh["next_seq"]}
                                break
                            for path in linked:
                                _quarantine_path(self.quarantine_dir, path,
                                                 "rollback")
                            linked = []
                            continue
                        os.replace(tmp_index, self.index_path)
                        tmp_index = None
                        index_committed = True
                        fd = self._reconcile_index_after_replace(fd)
                        _fsync_dir(self.captures_dir)
                        _fsync_dir(self.output_dir)
                        break
                    finally:
                        _release_lock_fd(fd)
                else:
                    raise ExportLockTimeout(
                        "index lock/index kept changing mid-commit; "
                        "fail-closed, nothing committed")
        except BaseException:
            # Zero-unlink rollback: only files this call linked, renamed
            # to quarantine. A path someone else replaced is still only
            # renamed (preserved), never deleted. S2: if the index
            # replace already landed, the shot is committed -- rolling
            # the linked files into quarantine would leave the index
            # pointing at missing files, so committed files stay.
            for p in ([] if index_committed else linked):
                try:
                    _quarantine_path(self.quarantine_dir, p, "rollback")
                except OSError:
                    pass
            raise
        finally:
            for tmp in (tmp_jpg, tmp_meta, tmp_index):
                if tmp is not None and os.path.lexists(tmp):
                    try:
                        _quarantine_path(self.quarantine_dir, tmp, "tmp")
                    except OSError:
                        pass

        data_hash = hashlib.sha256()
        size = 0
        with jpeg_path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                data_hash.update(chunk)
                size += len(chunk)
        return ExportResult(shot_id, jpeg_path, meta_path,
                            data_hash.hexdigest(), size, w, h,
                            recovery=recovery)


# ---------------------------------------------------------------- core
@dataclass(frozen=True)
class CaptureSnapshot:
    look_id: str
    strength: float
    params: Any  # plain tone dict/None, frozen at capture
    source_rgb: np.ndarray  # read-only
    exif_bytes: bytes | None = None
    icc_bytes: bytes | None = None
    record: dict[str, Any] = field(default_factory=dict)


class CaptureCore:
    """max_in_flight=1 capture: snapshot -> internal chunked render
    -> safe export. S7: no caller callback/buffer/override, no
    shared pool; source/LUT always private-copied writeable=False,
    tone params plain data frozen, scratch local to render call.
    Cancel checked per chunk and before export commit; a cancelled
    capture exports nothing. Chunk rows {16,32,48,64} only."""

    def __init__(self, *, exporter: SafeExporter,
                 chunk_rows: int = DEFAULT_CHUNK_ROWS) -> None:
        validate_chunk_rows(chunk_rows)
        self.exporter = exporter
        self.chunk_rows = chunk_rows
        self._sem = threading.BoundedSemaphore(1)
        self._counter_lock = threading.Lock()
        self.in_flight = 0
        self.max_in_flight_observed = 0
        self.rejected_busy = 0
        self.completed = 0
        self.cancelled = 0

    def capture(self, snap: CaptureSnapshot, *, lut: np.ndarray | None,
                shot_id: str, cancel_event: threading.Event | None = None,
                fault_hook=None,
                _test_only_fault_hook: bool = False) -> ExportResult:
        # S8-A: fault_hook locked behind explicit test flag (see
        # SafeExporter.export); refused before any render/export.
        if fault_hook is not None and _test_only_fault_hook is not True:
            raise TypeError(
                "fault_hook is test-only; pass "
                "_test_only_fault_hook=True explicitly")
        if not self._sem.acquire(blocking=False):
            with self._counter_lock:
                self.rejected_busy += 1
            raise CaptureBusy("capture already in flight (max_in_flight=1)")
        with self._counter_lock:
            self.in_flight += 1
            self.max_in_flight_observed = max(
                self.max_in_flight_observed, self.in_flight)
        try:
            _validate_cancel_event(cancel_event)
            _check_cancel(cancel_event, "cancelled_before_render")
            _validate_strength(snap.strength)
            src = freeze_source(snap.source_rgb,
                                chunk_rows=self.chunk_rows,
                                cancel_event=cancel_event)
            frozen_lut = freeze_lut(lut)
            frozen_params = freeze_params(snap.params)
            _validate_record(snap.record)
            record = parse_strict_json_bytes(
                _strict_json_bytes(snap.record),
                max_bytes=8 * _MAX_RECORD_BYTES)
            exif_bytes = freeze_blob(snap.exif_bytes, "exif_bytes")
            icc_bytes = freeze_blob(snap.icc_bytes, "icc_bytes")
            pixels = render_chunked(
                src, lut=frozen_lut, strength=snap.strength,
                params=frozen_params, chunk_rows=self.chunk_rows,
                cancel_event=cancel_event)
            del src, frozen_lut
            _check_cancel(cancel_event, "cancelled_before_export")
            result = self.exporter.export(
                pixels_u8=pixels, shot_id=shot_id, record=record,
                exif_bytes=exif_bytes, icc_bytes=icc_bytes,
                cancel_event=cancel_event, fault_hook=fault_hook,
                _test_only_fault_hook=_test_only_fault_hook)
            del pixels
            with self._counter_lock:
                self.completed += 1
            return result
        except CaptureCancelled:
            with self._counter_lock:
                self.cancelled += 1
            raise
        finally:
            with self._counter_lock:
                self.in_flight -= 1
            self._sem.release()


def enospc_hook(stage_to_fail: str) -> Callable[[str], None]:
    """Test helper: raise ENOSPC at one export stage."""
    def hook(stage: str) -> None:
        if stage == stage_to_fail:
            raise OSError(errno.ENOSPC, "No space left on device (injected)")
    return hook


# ---------------------------------------------------------------- loading
@dataclass
class OrientedSample:
    path: Path
    width: int
    height: int
    source_sha256: str
    exif_bytes_reset: bytes | None
    icc_bytes: bytes | None
    full_rgb_u8: np.ndarray  # oriented, read-only


def load_oriented_rgb(path: Path | str) -> OrientedSample:
    """Read-only sample load with correct EXIF orientation handling.

    Baseline bug (verified): load_sample_readonly sets exif[274]=1 on the
    cached PIL Exif object BEFORE ImageOps.exif_transpose(raw), so the
    transpose sees orientation 1 and portrait samples (5-8) are loaded
    unrotated, then exported with orientation reset -- sideways output.
    Here the raw EXIF bytes are copied and pixels transposed first; only
    the exported copy gets orientation=1 + corrected dimensions.
    Source file is opened read-only and never written.
    """
    from PIL import ImageOps

    p = Path(path)
    if p.suffix.lower() in RAW_EXTENSIONS:
        raise ValueError(f"RAW decoding disabled / read-only: {p.name}")
    # S2: refuse symlinks / non-regular files (fifo would block forever,
    # a .jpg symlink could alias a RAW original). Typed refusal, the
    # target is never opened, its hash cannot change.
    try:
        st = os.lstat(p)
    except OSError as e:
        raise ValueError(f"sample not readable: {p.name}: {e}") from e
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        raise ValueError(f"sample is not a regular non-symlink file: {p.name}")
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    with Image.open(p) as raw:
        raw_exif = raw.info.get("exif")
        raw_exif = bytes(raw_exif) if raw_exif else None
        icc = raw.info.get("icc_profile")
        oriented = ImageOps.exif_transpose(raw).convert("RGB")
        full = np.array(oriented, dtype=np.uint8, copy=True)
        del oriented
    full.flags.writeable = False
    fh_, fw = int(full.shape[0]), int(full.shape[1])
    return OrientedSample(
        path=p, width=fw, height=fh_, source_sha256=h.hexdigest(),
        exif_bytes_reset=sanitize_exif(raw_exif, fw, fh_),
        icc_bytes=bytes(icc) if icc else None,
        full_rgb_u8=full,
    )
