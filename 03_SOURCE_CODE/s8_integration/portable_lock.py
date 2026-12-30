"""Cross-platform exclusive file locking helper for S8 integration modules.

Uses ``fcntl.flock`` on POSIX and ``msvcrt.locking`` on Windows, with
deterministic retry/timeout, split-brain inode verification, and guaranteed
unlock+close on release or exception. Zero unlink/remove/rmtree calls.
"""
from __future__ import annotations

import contextlib
import ctypes
import errno
import hashlib
import math
import os
import stat
import threading
import time
from pathlib import Path
from typing import Callable, Iterator

try:
    import fcntl as _fcntl
except ImportError:
    _fcntl = None  # type: ignore[assignment]

try:
    import msvcrt as _msvcrt
except ImportError:
    _msvcrt = None  # type: ignore[assignment]

if _fcntl is not None:
    LOCK_BACKEND: str | None = "fcntl"
elif _msvcrt is not None:
    LOCK_BACKEND = "msvcrt"
else:
    LOCK_BACKEND = None

_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_REGISTRY_LOCK = threading.Lock()
_ACTIVE_LOCK_PATHS: dict[str, int] = {}
_FD_TO_LOCK_KEY: dict[int, str] = {}


def _canonical_lock_key(lock_path: Path | str) -> str:
    """Normalize lock path without following a final symlink component."""
    p = Path(lock_path)
    parent = os.path.realpath(str(p.parent)) if str(p.parent) else os.getcwd()
    key = os.path.join(parent, p.name)
    return os.path.normcase(os.path.normpath(key))


def _fd_is_open(fd: int) -> bool:
    try:
        os.fstat(fd)
        return True
    except OSError:
        return False


def _reserve_active_key(key: str) -> bool:
    """Return True if ``key`` is not currently held by another live local fd."""
    with _REGISTRY_LOCK:
        holder_fd = _ACTIVE_LOCK_PATHS.get(key)
        if holder_fd is not None:
            if _fd_is_open(holder_fd):
                return False
            # Stale fd closed without release_lock_fd: purge it.
            _ACTIVE_LOCK_PATHS.pop(key, None)
            _FD_TO_LOCK_KEY.pop(holder_fd, None)
        return True


def _register_active_lock(key: str, fd: int) -> bool:
    """Atomically bind ``key -> fd`` if no other live fd holds ``key``."""
    with _REGISTRY_LOCK:
        holder_fd = _ACTIVE_LOCK_PATHS.get(key)
        if holder_fd is not None and holder_fd != fd:
            if _fd_is_open(holder_fd):
                return False
            _FD_TO_LOCK_KEY.pop(holder_fd, None)
        _ACTIVE_LOCK_PATHS[key] = fd
        _FD_TO_LOCK_KEY[fd] = key
        return True


def _unregister_active_lock(fd: int) -> None:
    with _REGISTRY_LOCK:
        key = _FD_TO_LOCK_KEY.pop(fd, None)
        if key is not None and _ACTIVE_LOCK_PATHS.get(key) == fd:
            _ACTIVE_LOCK_PATHS.pop(key, None)


def verify_lock_held(lock_path: Path | str, fd: int) -> bool:
    """Verify ``fd`` is still open and bound to the active regular inode at ``lock_path``."""
    if _is_symlink_or_reparse(lock_path):
        return False
    return _same_regular_inode(lock_path, fd)


class LockUnavailableError(RuntimeError):
    """Raised when no OS-level file locking backend is available."""


class LockLostError(RuntimeError):
    """Raised when an active lock holder detects its lock file was replaced/unlinked."""


class ConcurrentWriteError(RuntimeError):
    """Raised when a target file changed on disk between locked read and commit (CAS mismatch)."""


def file_sha256_or_none(path: Path | str) -> str | None:
    """Return lowercase SHA-256 hex of regular non-symlink file, or None if absent.

    Raises OSError if the path exists as a symlink/reparse/non-regular file or cannot be read.
    """
    p = Path(path)
    if _is_symlink_or_reparse(p):
        raise OSError(
            getattr(errno, "ELOOP", errno.EACCES),
            f"refusing symlink/reparse target file: {p}",
        )
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(st.st_mode):
        raise OSError(errno.EINVAL, f"target is not a regular file: {p}")
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def assert_lock_and_digest(
    lock_path: Path | str,
    fd: int,
    target_path: Path | str,
    expected_sha256: str | None,
) -> None:
    """Verify lock ownership AND on-disk target SHA-256 immediately before commit.

    Raises ``LockLostError`` if the lock file was unlinked/rotated/replaced, or
    ``ConcurrentWriteError`` if ``target_path`` no longer matches ``expected_sha256``.
    """
    assert_lock_held(lock_path, fd)
    actual_sha = file_sha256_or_none(target_path)
    if actual_sha != expected_sha256:
        raise ConcurrentWriteError(
            f"concurrent write detected on {target_path}: "
            f"expected sha256={expected_sha256}, actual={actual_sha}"
        )


class _BY_HANDLE_FILE_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("dwFileAttributes", ctypes.c_uint32),
        ("ftCreationTime_low", ctypes.c_uint32),
        ("ftCreationTime_high", ctypes.c_uint32),
        ("ftLastAccessTime_low", ctypes.c_uint32),
        ("ftLastAccessTime_high", ctypes.c_uint32),
        ("ftLastWriteTime_low", ctypes.c_uint32),
        ("ftLastWriteTime_high", ctypes.c_uint32),
        ("dwVolumeSerialNumber", ctypes.c_uint32),
        ("nFileSizeHigh", ctypes.c_uint32),
        ("nFileSizeLow", ctypes.c_uint32),
        ("nNumberOfLinks", ctypes.c_uint32),
        ("nFileIndexHigh", ctypes.c_uint32),
        ("nFileIndexLow", ctypes.c_uint32),
    ]


_WIN32_INVALID_HANDLE = ctypes.c_void_p(-1).value
_WIN32_FILE_SHARE_ALL = 0x00000001 | 0x00000002 | 0x00000004
_WIN32_OPEN_EXISTING = 3
_WIN32_FLAG_OPEN_REPARSE_POINT = 0x00200000
_WIN32_ATTR_DIRECTORY = 0x00000010
_WIN32_ATTR_REPARSE_POINT = 0x00000400


def _win32_file_id_by_handle(handle: int) -> tuple[int, int, int, int, int] | None:
    """Return (vol_serial, idx_high, idx_low, num_links, attrs) via Win32 API."""
    if os.name != "nt":
        return None
    k32 = ctypes.windll.kernel32
    k32.GetFileInformationByHandle.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_BY_HANDLE_FILE_INFORMATION),
    ]
    k32.GetFileInformationByHandle.restype = ctypes.c_int
    info = _BY_HANDLE_FILE_INFORMATION()
    ok = k32.GetFileInformationByHandle(ctypes.c_void_p(handle), ctypes.byref(info))
    if not ok:
        return None
    return (
        int(info.dwVolumeSerialNumber),
        int(info.nFileIndexHigh),
        int(info.nFileIndexLow),
        int(info.nNumberOfLinks),
        int(info.dwFileAttributes),
    )


def _win32_file_id_by_path(lock_path: Path | str) -> tuple[int, int, int, int, int] | None:
    """Inspect path's Win32 file ID without following reparse points or taking access locks."""
    if os.name != "nt":
        return None
    k32 = ctypes.windll.kernel32
    k32.CreateFileW.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
    ]
    k32.CreateFileW.restype = ctypes.c_void_p
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    k32.CloseHandle.restype = ctypes.c_int
    h = k32.CreateFileW(
        str(lock_path),
        0,  # metadata query only
        _WIN32_FILE_SHARE_ALL,
        None,
        _WIN32_OPEN_EXISTING,
        _WIN32_FLAG_OPEN_REPARSE_POINT,
        None,
    )
    if not h or h == _WIN32_INVALID_HANDLE:
        return None
    try:
        return _win32_file_id_by_handle(h)
    finally:
        k32.CloseHandle(ctypes.c_void_p(h))


def assert_lock_held(lock_path: Path | str, fd: int) -> None:
    """Raise ``LockLostError`` immediately if ``fd`` no longer owns ``lock_path``."""
    if not verify_lock_held(lock_path, fd):
        raise LockLostError(
            f"lock ownership lost (file unlinked/replaced/reparse): {lock_path}"
        )


def try_lock_exclusive(fd: int) -> None:
    """Acquire an exclusive non-blocking lock on ``fd``.

    Raises ``BlockingIOError`` when the lock is already held by another
    handle/process, or ``LockUnavailableError`` if no backend exists.
    """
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
                raise BlockingIOError(
                    errno.EAGAIN, "file lock is currently held"
                ) from exc
            raise
    raise LockUnavailableError(
        "no OS file locking backend (fcntl/msvcrt) available; fail-closed"
    )


def lock_exclusive_blocking(
    fd: int,
    timeout_s: float = 10.0,
    poll_interval_s: float = 0.01,
) -> None:
    """Acquire an exclusive lock on ``fd``, waiting up to ``timeout_s``."""
    deadline = time.monotonic() + float(timeout_s)
    while True:
        try:
            try_lock_exclusive(fd)
            return
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"file lock not acquired within {timeout_s}s"
                )
            time.sleep(poll_interval_s)


def unlock_fd(fd: int) -> None:
    """Release an exclusive lock on ``fd`` (best-effort, idempotent)."""
    if _fcntl is not None:
        try:
            _fcntl.flock(fd, _fcntl.LOCK_UN)
        except OSError:
            pass
        return
    if _msvcrt is not None:
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            _msvcrt.locking(fd, _msvcrt.LK_UNLCK, 1)
        except OSError:
            pass


def release_lock_fd(fd: int) -> None:
    """Guarantee unlock before closing ``fd`` and clearing active registry."""
    try:
        unlock_fd(fd)
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
        finally:
            _unregister_active_lock(fd)


def _is_symlink_or_reparse(lock_path: Path | str) -> bool:
    try:
        st = os.lstat(lock_path)
    except FileNotFoundError:
        return False
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    if getattr(st, "st_file_attributes", 0) & reparse_flag:
        return True
    return False


def _same_regular_inode(lock_path: Path | str, fd: int) -> bool:
    if os.name == "nt" and _msvcrt is not None:
        try:
            os_handle = _msvcrt.get_osfhandle(fd)
        except OSError:
            return False
        fd_id = _win32_file_id_by_handle(os_handle)
        path_id = _win32_file_id_by_path(lock_path)
        if fd_id is None or path_id is None:
            return False
        fd_vol, fd_hi, fd_lo, fd_links, fd_attrs = fd_id
        p_vol, p_hi, p_lo, p_links, p_attrs = path_id
        if fd_links <= 0 or p_links <= 0:
            return False
        if (fd_attrs | p_attrs) & (_WIN32_ATTR_REPARSE_POINT | _WIN32_ATTR_DIRECTORY):
            return False
        return (fd_vol, fd_hi, fd_lo) == (p_vol, p_hi, p_lo)
    try:
        st_path = os.lstat(lock_path)
        st_fd = os.fstat(fd)
    except OSError:
        return False
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    if getattr(st_path, "st_file_attributes", 0) & reparse_flag:
        return False
    return stat.S_ISREG(st_path.st_mode) and (
        st_path.st_ino,
        st_path.st_dev,
    ) == (st_fd.st_ino, st_fd.st_dev)


def acquire_lock_fd(
    lock_path: Path | str,
    timeout_s: float = 10.0,
    poll_interval_s: float = 0.01,
    timeout_exc_factory: Callable[[str], Exception] | None = None,
    open_exc_factory: Callable[[OSError], Exception] | None = None,
    verify_inode: bool = True,
) -> int:
    """Open and exclusively lock ``lock_path`` with timeout and inode check.

    Returns the locked file descriptor. Caller must release with
    ``release_lock_fd(fd)``.
    """
    make_timeout = timeout_exc_factory or (lambda msg: TimeoutError(msg))
    if LOCK_BACKEND is None:
        raise make_timeout(
            "no OS file locking backend available; refusing unlocked operation"
        )
    if (
        type(timeout_s) not in (int, float)
        or not math.isfinite(timeout_s)
        or timeout_s < 0
    ):
        raise make_timeout("invalid lock_timeout_s; fail-closed")
    deadline = time.monotonic() + float(timeout_s)
    lock_key = _canonical_lock_key(lock_path)
    while True:
        if not _reserve_active_key(lock_key):
            if time.monotonic() >= deadline:
                raise make_timeout(
                    f"lock not acquired within {timeout_s}s (active holder on path); fail-closed"
                )
            time.sleep(poll_interval_s)
            continue
        if _is_symlink_or_reparse(lock_path):
            exc = OSError(
                getattr(errno, "ELOOP", errno.EACCES),
                f"refusing symlink/reparse lock path: {lock_path}",
            )
            if open_exc_factory is not None:
                raise open_exc_factory(exc) from exc
            raise make_timeout(f"lock unavailable: {exc}") from exc
        try:
            fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | _NOFOLLOW, 0o644)
        except OSError as exc:
            if open_exc_factory is not None:
                raise open_exc_factory(exc) from exc
            raise make_timeout(f"lock unavailable: {exc}") from exc
        try:
            while True:
                try:
                    try_lock_exclusive(fd)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise make_timeout(
                            f"lock not acquired within {timeout_s}s; fail-closed"
                        )
                    time.sleep(poll_interval_s)
            if (not verify_inode or _same_regular_inode(lock_path, fd)) and _register_active_lock(lock_key, fd):
                return fd
            if time.monotonic() >= deadline:
                raise make_timeout(
                    "lock file replaced repeatedly or path still held; fail-closed"
                )
        except BaseException:
            release_lock_fd(fd)
            raise
        release_lock_fd(fd)
        time.sleep(poll_interval_s)


@contextlib.contextmanager
def portable_file_lock(
    lock_path: Path | str,
    timeout_s: float = 10.0,
    poll_interval_s: float = 0.01,
    timeout_exc_factory: Callable[[str], Exception] | None = None,
    open_exc_factory: Callable[[OSError], Exception] | None = None,
    verify_inode: bool = True,
) -> Iterator[int]:
    """Context manager acquiring ``lock_path`` and guaranteeing unlock/close."""
    fd = acquire_lock_fd(
        lock_path,
        timeout_s=timeout_s,
        poll_interval_s=poll_interval_s,
        timeout_exc_factory=timeout_exc_factory,
        open_exc_factory=open_exc_factory,
        verify_inode=verify_inode,
    )
    try:
        yield fd
    finally:
        release_lock_fd(fd)


__all__ = [
    "ConcurrentWriteError",
    "LOCK_BACKEND",
    "LockLostError",
    "LockUnavailableError",
    "acquire_lock_fd",
    "assert_lock_and_digest",
    "assert_lock_held",
    "file_sha256_or_none",
    "lock_exclusive_blocking",
    "portable_file_lock",
    "release_lock_fd",
    "try_lock_exclusive",
    "unlock_fd",
    "verify_lock_held",
]
