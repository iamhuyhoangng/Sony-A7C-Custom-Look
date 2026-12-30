"""VM_STAGING_UNMERGED (S7 rearchitecture): integrated G2->G1->G4.

SIMULATOR_CONTRACT_PENDING_BODY_VERIFY; 0/18 body-verified; REAL CAMERA
NO-GO; isp_sync_gate=0. VM only.

Capture: freeze source/.cube into owned contiguous private copies
(writeable=False, no mmap/shared aliasing) -> internal tetra_fast +
tone_internal render (no caller callback/buffer/override injection,
params plain data; chunk rows {16,32,48,64} default 32 typed error;
local lifecycle scratch, no shared pool) -> SafeExporter flock commit
-> ShotStore commit (same JPEG bytes) -> playback. Protect/delete act
on both stores under one integrated lock; modal binds exporter+store
file identity (incl. symlink target stat/hash). Strict JSON only
(strict_json): invalid index/meta/manifest fails safe protect +
structured quarantine event, zero unlink; invalid epoch sanitises
to 0, protect preserved. No cross-store atomicity claimed; bytes
preserved and adopt/retry reconciles.
"""
from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import math
import os
import stat
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

_PORTABLE_LOCK_PARENT = str(Path(__file__).resolve().parents[1])
if _PORTABLE_LOCK_PARENT not in sys.path:
    sys.path.append(_PORTABLE_LOCK_PARENT)
try:
    from portable_lock import (
        LockLostError as LockLostError,
        assert_lock_held as _assert_lock_held,
        release_lock_fd as _release_lock_fd,
        try_lock_exclusive as _try_lock_exclusive,
        verify_lock_held as _verify_lock_held,
    )
except ImportError:
    class LockLostError(RuntimeError):
        pass

    try:
        import fcntl as _fcntl
    except ImportError:
        _fcntl = None  # type: ignore[assignment]
    try:
        import msvcrt as _msvcrt
    except ImportError:
        _msvcrt = None  # type: ignore[assignment]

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

import numpy as np

from capture_candidate import (
    ALLOWED_CHUNK_ROWS,
    DEFAULT_CHUNK_ROWS,
    CaptureCancelled,
    CaptureCore,
    CaptureSnapshot,
    CorruptIndex,
    DuplicateShot,
    ExporterNotFound,
    ExportResult,
    InvalidRecord,
    SafeExporter,
    StatUnreadable,
    _SHOT_ID_RE,
    _check_cancel,
    validate_chunk_rows,
    _validate_cancel_event,
    _validate_record,
    _validate_rgb_array,
    _validate_strength,
    freeze_blob,
    freeze_lut,
    freeze_params,
    freeze_source,
    render_chunked,
)
from playback import PlaybackController
from strict_json import parse_strict_json_bytes
from shot_store import Conflict, NotFound, ShotStore, _manifest_bytes, _valid_id

STAGING_LABEL = "VM_STAGING_UNMERGED"
LABEL = "SIMULATOR_CONTRACT_PENDING_BODY_VERIFY"


_INTEGRATED_LOCAL = threading.local()
_RESERVED_RECORD_KEYS = {"shot_id", "protect", "protect_epoch",
                         "jpeg_rel", "meta_rel", "width", "height",
                         "protected_tombstone", "recovered_orphan"}


class _IntegratedBusy(Exception):
    """Same-thread nested integrated mutation; refused, never queued."""


def _has_surrogate(text) -> bool:
    return type(text) is str and any(0xD800 <= ord(c) <= 0xDFFF
                                     for c in text)



# S5 patch2: modal symlink identity binds the TARGET, not just the
# link. Hashing the target is bounded and safe: only a regular file
# at/under the cap is opened (O_NONBLOCK + fstat identity check, so
# a race swapping in a FIFO/device cannot block or be read); other
# targets (dir/device/FIFO/oversize/dangling/loop) bind stat only.
_LINK_TARGET_HASH_CAP = 64 * 1024 * 1024


def _link_target_stat_identity(path):
    """Followed-target stat identity; never opens, never raises."""
    try:
        st = os.stat(path)  # follows the link (chain to final target)
    except OSError as e:
        # S8-A: only ENOENT/ENOTDIR prove the target absent; EACCES/
        # ELOOP/EIO/... are unreadable identity, never absent.
        if e.errno in (errno.ENOENT, errno.ENOTDIR):
            return ("target-absent", type(e).__name__)
        return ("target-stat-error", e.errno, type(e).__name__)
    return ("target-stat", st.st_dev, st.st_ino, st.st_size,
            st.st_mtime_ns, st.st_ctime_ns, st.st_mode)


def _link_target_full_identity(path, link_st, target):
    """Followed-target full identity for modal open/confirm.

    Regular target at/under cap: stream-hash with the opened fd's
    fstat verified against the pre-open stat, read bounded to
    size+1, then link + target re-stat'ed -- any swap during the
    hash is an identity-race state mismatching every snapshot.
    Non-regular/oversize target: stat identity + "unhashed" (never
    opened, so no FIFO/device/dir read). Never raises."""
    try:
        tst = os.stat(path)
    except OSError as e:
        if e.errno in (errno.ENOENT, errno.ENOTDIR):
            return ("target-absent", type(e).__name__)
        return ("target-stat-error", e.errno, type(e).__name__)
    base = ("target", tst.st_dev, tst.st_ino, tst.st_size,
            tst.st_mtime_ns, tst.st_ctime_ns, tst.st_mode)
    if not stat.S_ISREG(tst.st_mode) \
            or tst.st_size > _LINK_TARGET_HASH_CAP:
        return base + ("unhashed",)
    try:
        fd = os.open(path, os.O_RDONLY
                     | getattr(os, "O_NONBLOCK", 0))
        try:
            fst = os.fstat(fd)
            if (fst.st_dev, fst.st_ino, fst.st_size) != \
                    (tst.st_dev, tst.st_ino, tst.st_size) \
                    or not stat.S_ISREG(fst.st_mode):
                return ("error", "identity-race")
            h = hashlib.sha256()
            remaining = tst.st_size + 1  # +1 detects growth
            while remaining > 0:
                chunk = os.read(fd, min(1 << 20, remaining))
                if not chunk:
                    break
                h.update(chunk)
                remaining -= len(chunk)
            if remaining != 1:  # shrank or grew during hash
                return ("error", "identity-race")
        finally:
            os.close(fd)
        lst = os.lstat(path)
        if (lst.st_dev, lst.st_ino) != (link_st.st_dev, link_st.st_ino) \
                or not stat.S_ISLNK(lst.st_mode) \
                or os.readlink(path) != target:
            return ("error", "identity-race")
        tst2 = os.stat(path)
        if (tst2.st_dev, tst2.st_ino, tst2.st_size,
                tst2.st_mtime_ns, tst2.st_ctime_ns) != \
                (tst.st_dev, tst.st_ino, tst.st_size,
                 tst.st_mtime_ns, tst.st_ctime_ns):
            return ("error", "identity-race")
        return base + (h.hexdigest(),)
    except OSError as e:
        return ("error", type(e).__name__)

class IntegratedSession:
    """One staging session: exporter dir + ShotStore root + playback."""

    def __init__(self, exporter_dir: Path | str, store_root: Path | str,
                 *, lock_timeout_s: float = 10.0) -> None:
        self.exporter = SafeExporter(exporter_dir,
                                     lock_timeout_s=lock_timeout_s)
        self.store = ShotStore(store_root, lock_timeout_s=lock_timeout_s)
        self.lock_timeout_s = float(lock_timeout_s)
        self._integrated_lock_path = \
            self.exporter.output_dir / ".integrated.lock"
        self._pair_key = (os.path.realpath(self.exporter.output_dir),
                          os.path.realpath(self.store.root))
        self.last_delete_error = None
        self.playback = PlaybackController(
            self.store,
            protect_callback=self._set_protect_both,
            delete_callback=self._delete_both,
            modal_state_callback=self._exporter_modal_state,
            modal_stat_state_callback=lambda sid:
                self._exporter_modal_state(sid, full=False))

    # -- common integrated lock -----------------------------------------
    @contextlib.contextmanager
    def _integrated_lock(self):
        """One ordering lock for both stores. Held across the whole
        protect/delete/capture-commit/adopt sequence; sub-store flocks
        are taken and released inside it, never the reverse, so no
        lock-order deadlock. Same-thread re-entry raises
        _IntegratedBusy (callers map protect/delete to False) instead
        of interleaving two half-committed operations."""
        held = getattr(_INTEGRATED_LOCAL, "held", None)
        if held is None:
            held = _INTEGRATED_LOCAL.held = set()
        if self._pair_key in held:
            raise _IntegratedBusy(
                "integrated operation already in progress on this thread")
        # Refuse symlinked/missing store dirs before creating the lock
        # file through them; revalidate timeout (mutated NaN must not
        # hang forever on a held flock).
        self.exporter._check_dirs()
        self.store._check_store_dirs()
        timeout = getattr(self, "lock_timeout_s", 10.0)
        if type(timeout) not in (int, float) \
                or not math.isfinite(timeout) or timeout < 0:
            raise Conflict("invalid lock_timeout_s; fail-closed",
                           code="STORE_LOCK_TIMEOUT")
        deadline = time.monotonic() + float(timeout)
        lock_path = self._integrated_lock_path
        while True:
            try:
                fd = os.open(lock_path, os.O_RDWR | os.O_CREAT
                             | getattr(os, "O_NOFOLLOW", 0), 0o644)
            except OSError as e:
                raise Conflict(f"integrated lock unavailable: {e}",
                               code="STORE_LOCK_TIMEOUT") from e
            try:
                while True:
                    try:
                        _try_lock_exclusive(fd)
                        break
                    except BlockingIOError:
                        if time.monotonic() >= deadline:
                            raise Conflict(
                                "integrated lock not acquired within "
                                f"{timeout}s; fail-closed, nothing touched",
                                code="STORE_LOCK_TIMEOUT")
                        time.sleep(0.01)
                same = _verify_lock_held(lock_path, fd)
                if same:
                    break
                if time.monotonic() >= deadline:
                    raise Conflict("integrated lock replaced repeatedly; "
                                   "fail-closed", code="STORE_LOCK_TIMEOUT")
            except BaseException:
                _release_lock_fd(fd)
                raise
            _release_lock_fd(fd)  # replaced inode: retry on current lock file
        held.add(self._pair_key)
        try:
            yield fd
        finally:
            held.discard(self._pair_key)
            _release_lock_fd(fd)

    @staticmethod
    def _file_identity(path):
        """S8-A modal target identity, verified before confirm.

        (kind, dev, inode, size, hash|marker, mtime_ns, ctime_ns,
        mode) for regular/other; symlink binds link stat + target
        string + followed-target identity (stat+bounded hash).
        Only ENOENT/ENOTDIR are "absent"; any other lstat/readlink/
        open OSError is ("error", "stat_error", errno) -- unreadable
        identity that must refuse confirm, never match an absent
        snapshot. Regular files over the 64 MiB cap are NOT hashed
        unbounded (anti symlink-oversize / stall): stat identity +
        "unhashed-oversize" (ctime cannot be restored by utime, so
        in-place mutation still moves the identity). At/under cap:
        stream-hash O_NOFOLLOW|O_NONBLOCK, fstat-verified, bounded
        to size+1, re-lstat'ed full-stat -- a swap during hashing is
        an identity-race state mismatching every snapshot. Never
        raises."""
        try:
            st = os.lstat(path)
        except OSError as e:
            if e.errno in (errno.ENOENT, errno.ENOTDIR):
                return ("absent",)
            return ("error", "stat_error", e.errno)
        base = (st.st_dev, st.st_ino, st.st_size,
                st.st_mtime_ns, st.st_ctime_ns, st.st_mode)
        if stat.S_ISLNK(st.st_mode):
            try:
                target = os.readlink(path)
            except OSError as e:
                return ("error", "stat_error", e.errno)
            return ("other", st.st_dev, st.st_ino, st.st_size, target,
                    _link_target_full_identity(path, st, target))
        if not stat.S_ISREG(st.st_mode):
            return ("other",) + base[:3] + (None,) + base[3:]
        if st.st_size > _LINK_TARGET_HASH_CAP:
            return ("regular",) + base[:3] + \
                ("unhashed-oversize",) + base[3:]
        try:
            fd = os.open(path, os.O_RDONLY
                         | getattr(os, "O_NOFOLLOW", 0)
                         | getattr(os, "O_NONBLOCK", 0))
            try:
                fst = os.fstat(fd)
                if (fst.st_dev, fst.st_ino, fst.st_size) != base[:3] \
                        or not stat.S_ISREG(fst.st_mode):
                    return ("error", "identity-race")
                h = hashlib.sha256()
                remaining = st.st_size + 1  # +1 detects growth
                while remaining > 0:
                    chunk = os.read(fd, min(1 << 20, remaining))
                    if not chunk:
                        break
                    h.update(chunk)
                    remaining -= len(chunk)
                if remaining != 1:  # shrank or grew during hash
                    return ("error", "identity-race")
            finally:
                os.close(fd)
            st2 = os.lstat(path)
            if (st2.st_dev, st2.st_ino, st2.st_size,
                    st2.st_mtime_ns, st2.st_ctime_ns, st2.st_mode) \
                    != base or not stat.S_ISREG(st2.st_mode):
                return ("error", "identity-race")
            return ("regular",) + base[:3] + (h.hexdigest(),) + base[3:]
        except OSError as e:
            return ("error", "stat_error", e.errno)

    @staticmethod
    def _file_stat_identity(path):
        """S8-A stat identity: kind/dev/inode/size/mtime_ns/ctime_ns/
        mode[, link-target]; no hash, never raises. Only ENOENT/
        ENOTDIR are absent; other OSError is ("stat-error", errno).
        Render-path only; confirm uses _file_identity."""
        try:
            st = os.lstat(path)
        except OSError as e:
            if e.errno in (errno.ENOENT, errno.ENOTDIR):
                return ("absent",)
            return ("stat-error", e.errno)
        base = (st.st_dev, st.st_ino, st.st_size,
                st.st_mtime_ns, st.st_ctime_ns, st.st_mode)
        if stat.S_ISLNK(st.st_mode):
            try:
                target = os.readlink(path)
            except OSError as e:
                return ("stat-error", e.errno)
            return ("stat-other",) + base + (
                target, _link_target_stat_identity(path))
        if not stat.S_ISREG(st.st_mode):
            return ("stat-other",) + base + (None,)
        return ("stat-regular",) + base

    def _exporter_modal_state(self, shot_id: str, full=True):
        """S2 patch2 + S2.3: exporter existence/protect/epoch/
        tombstone + actual file identity (inode/size/hash/type for
        captures/+protected/ jpeg+meta) + canonical record hash for
        the trash-modal snapshot. An exporter-only ABA flip, delete,
        delete+re-export same-id (new bytes/record, epoch reset), a
        regular->symlink swap, or a tombstone appearing mid-modal
        must refuse the first confirm exactly like a store-side
        change. Never raises: an exporter error is itself a state
        the snapshot can mismatch against. full=False (S5 patch1)
        binds stat identity instead of file hashes for render/
        pointer-context; record/protect/epoch/tombstone/record-hash
        are identical, and confirm always rechecks full=True."""
        try:
            rec = self.exporter.exported_record(shot_id)
            fn = self._file_identity if full else self._file_stat_identity
            files = tuple(
                fn(d / f"{shot_id}{sfx}")
                for d in (self.exporter.captures_dir,
                          self.exporter.protected_dir)
                for sfx in (".jpg", ".json"))
            if rec is None:
                return (False, None, None, False, files, None)
            rec_hash = hashlib.sha256(json.dumps(
                rec, sort_keys=True, allow_nan=False,
                ensure_ascii=False).encode("utf-8")).hexdigest()
            return (True, rec.get("protect") is True,
                    rec.get("protect_epoch", 0),
                    rec.get("protected_tombstone") is True, files,
                    rec_hash)
        except Exception as e:
            return ("error", type(e).__name__)

    # -- two-store protect/delete --------------------------------------
    def _exporter_protect_is(self, shot_id: str, value: bool) -> bool:
        """S2 reconcile-on-error: True iff the exporter record already
        shows `value` with files in the matching location (the protect
        committed before a post-commit failure such as fsync/reconcile
        ENOSPC). Never raises."""
        try:
            rec = self.exporter.exported_record(shot_id)
            if self.exporter._scan_errors:
                return False  # S8-A patch: unproven on scan error
            if rec is None or rec.get("protect") is not value:
                return False
            loc = self.exporter.protected_dir if value \
                else self.exporter.captures_dir
            if all((loc / f"{shot_id}{sfx}").is_file()
                   and not (loc / f"{shot_id}{sfx}").is_symlink()
                   for sfx in (".jpg", ".json")):
                return True
            # S2.3 dangling-exited half state: unprotect committed
            # (record protect=False, no tombstone) but the jpeg no
            # longer survives and nothing sits in protected/. This
            # is done, not divergence -- recognising it lets the
            # store half converge after ENOSPC/SIGKILL between the
            # halves. Protect=True never accepts a dangling record.
            if value is False and not rec.get("protected_tombstone"):
                state = self.exporter._file_state
                return state(self.exporter.captures_dir
                             / f"{shot_id}.jpg") == "absent" \
                    and state(self.exporter.captures_dir
                              / f"{shot_id}.json") in ("regular",
                                                       "absent") \
                    and state(self.exporter.protected_dir
                              / f"{shot_id}.jpg") == "absent" \
                    and state(self.exporter.protected_dir
                              / f"{shot_id}.json") == "absent"
            return False
        except Exception:
            return False

    def _store_protect_is(self, shot_id: str, value: bool) -> bool:
        try:
            # S8-A patch: last-good index alone never proves a
            # protect transition while scan/manifest evidence is
            # unreadable.
            if self.store._scan_error() is not None:
                return False
            _m, _state, _detail = self.store._read_manifest_state(
                self.store.root / "captures" / shot_id)
            if _state == "unreadable":
                return False
            m = self.store.index().get(shot_id)
            return m is not None and m["protect"] is value
        except Exception:
            return False

    def _set_protect_both(self, shot_id: str, value: bool) -> bool:
        """Under the common lock: exporter copy first, then store flag;
        revert exporter if the store refuses. Store-only shots (no
        exporter record) toggle store-only. Returns False on any
        failure, including nested/busy (nothing half-claimed).
        S2: a failure AFTER a half's commit point (manifest/index
        replace landed, then fsync/reconcile ENOSPC) is reconciled by
        re-reading that half instead of blindly reverting the other
        half into divergence."""
        try:
            with self._integrated_lock() as lock_fd:
                _assert_lock_held(self._integrated_lock_path, lock_fd)
                exporter_done = False
                # S2.3 MED4: remember a tombstone before the exit
                # removes its marker, so a failed store half reverts
                # to tombstone+protected, never a normal record.
                pre_tombstone = False
                try:
                    pre_rec = self.exporter.exported_record(shot_id)
                    pre_tombstone = bool(
                        pre_rec and pre_rec.get("protected_tombstone"))
                except Exception:
                    pre_rec = None
                try:
                    try:
                        self.exporter.set_protected(shot_id, value)
                        exporter_done = True
                    except ExporterNotFound:
                        exporter_done = False  # store-only shot
                    except Exception:
                        if not self._exporter_protect_is(shot_id, value):
                            raise
                        exporter_done = True  # committed, then failed
                    try:
                        _assert_lock_held(self._integrated_lock_path, lock_fd)
                        self.store.set_protect(shot_id, value)
                    except NotFound:
                        # S2.3 MED4 store-absent: an exporter-only
                        # shot (e.g. tombstone with no store copy)
                        # converges on the exporter half alone. A
                        # corrupt-but-present store dir is not absent:
                        # fall through to revert + False.
                        if exporter_done and SafeExporter._file_state(
                                self.store.root / "captures" / shot_id) \
                                == "absent":
                            return True
                        raise
                    except Exception:
                        if self._store_protect_is(shot_id, value):
                            return True  # committed, then failed
                        raise
                    return True
                except Exception:
                    # Revert only an exporter state this call actually
                    # changed: a same-value no-op (e.g. protect-again
                    # on a tombstone) must never revert into an exit.
                    exporter_changed = pre_rec is None \
                        or pre_rec.get("protect") is not value \
                        or (pre_tombstone and not value)
                    if exporter_done and exporter_changed \
                            and not self._store_protect_is(shot_id, value):
                        try:
                            self.exporter.set_protected(
                                shot_id, not value,
                                _restore_tombstone=pre_tombstone
                                and not value)
                        except Exception:
                            pass
                    return False
        except Exception:
            return False

    def _delete_both(self, shot_id: str) -> bool:
        """Under the common lock. False iff protected in either store
        or nested/busy (nothing touched in either case). Ordering:
        exporter protect/corruption precheck first (nothing moved on
        refusal), store copy trashed next, exporter copy quarantined
        last; if the exporter half fails after the store half landed,
        the store copy is restored from trash before reporting.
        Idempotent True for an already-deleted shot; NotFound only if
        it never existed in either store."""
        try:
            with self._integrated_lock() as lock_fd:
                _assert_lock_held(self._integrated_lock_path, lock_fd)
                return self._delete_both_locked(shot_id)
        except _IntegratedBusy:
            return False
        except StatUnreadable as exc:
            # S8-A patch (Critic MED-4): unreadable evidence
            # (exporter index / scan / quarantined-index
            # enumeration) is a typed False -- nothing touched,
            # id not released -- never a raise through delete.
            self.last_delete_error = exc.to_dict()
            return False
        except Conflict as exc:
            if exc.code in ("STAT_UNREADABLE", "STORE_CORRUPT",
                            "STORE_BUSY"):
                self.last_delete_error = exc.to_dict()
                return False
            raise

    def _delete_both_locked(self, shot_id: str) -> bool:
        # S8-A patch (HIGH-1/HIGH-2/MED-4/MED-5): scan_error or
        # unreadable manifest/image evidence refuses delete
        # (False, nothing touched in either store) BEFORE any
        # half is moved -- an unscannable exporter/store directory
        # may hide a protected orphan, and unreadable store
        # evidence is not STORE_CORRUPT to raise through delete.
        if self.store._scan_error() is not None:
            return False
        _m, _mstate, _mdetail = self.store._read_manifest_state(
            self.store.root / "captures" / shot_id)
        if _mstate == "unreadable":
            self.store.last_recovery_errors = [
                {**_mdetail, "event": "fail_safe_protect"}]
            return False
        manifest = self.store.index().get(shot_id)
        store_dir = self.store.root / "captures" / shot_id
        # S8-A: stat_error anywhere in the shot's entries refuses
        # delete (False, nothing touched, id not released); only
        # ENOENT/ENOTDIR prove absence.
        _states = [SafeExporter._file_state(store_dir),
                   SafeExporter._file_state(self.store.root / "trash" / shot_id)] + [
            SafeExporter._file_state(d / f"{shot_id}{sfx}")
            for d in (self.exporter.captures_dir,
                      self.exporter.protected_dir)
            for sfx in (".jpg", ".json")]
        if "stat_error" in _states:
            return False
        store_dir_exists = _states[0] != "absent"
        if store_dir_exists and manifest is None:
            raise Conflict(f"store shot {shot_id} corrupt; refusing "
                           "delete, nothing touched", code="STORE_CORRUPT")
        # Precheck exporter before touching the store: a protected or
        # corrupt (e.g. symlinked protected/) exporter copy blocks the
        # whole delete with both copies intact. StatUnreadable from
        # an unreadable exporter index propagates to _delete_both,
        # which returns typed False (MED-4); a scan_error in the
        # reconcile just run also refuses here, before the store
        # half moves (HIGH-1 invisible-orphan class).
        exp_rec = self.exporter.exported_record(shot_id)
        if self.exporter._scan_errors:
            return False
        exp_protected_files = any(
            SafeExporter._file_state(self.exporter.protected_dir / f"{shot_id}{sfx}")
            != "absent" for sfx in (".jpg", ".json"))
        exp_files = any(
            SafeExporter._file_state(self.exporter.captures_dir / f"{shot_id}{sfx}")
            != "absent" for sfx in (".jpg", ".json"))
        if (manifest is not None and manifest["protect"]) \
                or (exp_rec is not None and exp_rec.get("protect") is True) \
                or exp_protected_files:
            return False
        # S8-B (Critic re-judge LOW): a pre-existing trash/<id>
        # collision refuses as typed False (nothing touched in
        # either store), never a Conflict raise through delete.
        if manifest is not None and SafeExporter._file_state(
                self.store.root / "trash" / shot_id) != "absent":
            self.last_delete_error = {
                "code": "TRASH_COLLISION", "shot_id": shot_id,
                "delete_refused": True, "zero_unlink": True,
                "error": "trash entry already exists; delete "
                         "refused, nothing touched"}
            return False
        existed = manifest is not None or store_dir_exists \
            or exp_rec is not None or exp_files
        if not existed:
            if SafeExporter._file_state(self.store.root / "trash" / shot_id) != "absent":
                return True  # already deleted: idempotent, not NotFound
            raise NotFound(f"shot {shot_id} in neither store")
        store_deleted = False
        if manifest is not None:
            try:
                if not self.store.delete(shot_id):
                    return False  # protect raced in via direct store op
            except Conflict as exc:
                # S8-B LOW, raced variant: trash collision raised
                # before the rename (nothing touched) is False.
                if "already exists" in str(exc) \
                        and SafeExporter._file_state(store_dir) \
                        != "absent":
                    self.last_delete_error = {
                        "code": "TRASH_COLLISION",
                        "shot_id": shot_id,
                        "delete_refused": True, "zero_unlink": True,
                        "error": str(exc)}
                    return False
                raise
            except Exception:
                # S2: rename to trash may have landed before a
                # post-commit fsync failure; reconcile, don't strand
                # the exporter copy as a half-delete.
                if not (SafeExporter._file_state(
                        self.store.root / "trash" / shot_id) != "absent"
                        and SafeExporter._file_state(store_dir) == "absent"):
                    raise
            store_deleted = True
        try:
            exp_deleted = self.exporter.delete_exported(shot_id)
        except ExporterNotFound:
            exp_deleted = True
        except BaseException:
            # S2: exporter delete may have committed (index replace)
            # before failing; only restore the store copy if the
            # exporter copy is still actually present.
            exp_gone = False
            try:
                exp_gone = self.exporter.exported_record(shot_id) is None \
                    and all(
                        SafeExporter._file_state(d / f"{shot_id}{sfx}") == "absent"
                        for d in (self.exporter.captures_dir,
                                  self.exporter.protected_dir)
                        for sfx in (".jpg", ".json"))
            except Exception:
                exp_gone = False
            if exp_gone:
                return True
            if store_deleted:
                self._restore_store(shot_id)
            raise
        if not exp_deleted:
            if store_deleted:
                self._restore_store(shot_id)
            return False
        return True

    def _restore_store(self, shot_id: str) -> None:
        """Restore from trash, reconciling a post-rename fsync failure
        (restore actually landed) instead of masking the real error."""
        try:
            self.store.restore_from_trash(shot_id)
        except Exception:
            if shot_id not in self.store.index():
                raise

    # -- capture ---------------------------------------------------------
    def _prevalidate(self, *, shot_id, display_name, record,
                     width: int, height: int,
                     chunk_rows: int = DEFAULT_CHUNK_ROWS) -> dict:
        """Validate every deterministic ShotStore/exporter rejection
        BEFORE render/export. Returns the snapshotted record."""
        if type(shot_id) is not str or not _SHOT_ID_RE.match(shot_id) \
                or not _valid_id(shot_id):
            raise Conflict(f"invalid integrated shot_id {shot_id!r}",
                           code="INVALID_SHOT_ID")
        if type(display_name) is not str \
                or not (1 <= len(display_name) <= 255) \
                or _has_surrogate(display_name):
            raise Conflict("invalid display_name")
        _validate_record(record)  # exact types, caps, byte cap, surrogates
        record = parse_strict_json_bytes(
            json.dumps(record, allow_nan=False,
                       sort_keys=True).encode("utf-8"),
            max_bytes=16 * 1024 * 1024)
        look = record.get("look_id")
        if look is not None and not (type(look) is str and len(look) <= 128
                                     and not _has_surrogate(look)):
            raise Conflict("record.look_id must be str or None")
        # Store meta = record (reserved committed-field keys stripped,
        # so store meta can never diverge from the exporter record on
        # protect/shot_id/width) + these 5 fields; validate the exact
        # manifest the store will encode (sha is fixed-length hex, so
        # a placeholder gives exact byte accounting).
        meta = {k: v for k, v in record.items()
                if k not in _RESERVED_RECORD_KEYS}
        meta.update({"width": width, "height": height,
                     "exporter_sha256": "0" * 64,
                     "chunk_rows": chunk_rows, "label": LABEL})
        _manifest_bytes({"shot_id": shot_id,
                         "display_name": display_name,
                         "sha256": "0" * 64, "look": look,
                         "protect": False, "protect_epoch": 0, "meta": meta})
        if self.store._exists_anywhere(shot_id):
            raise Conflict(f"shot_id {shot_id} already in ShotStore",
                           code="SHOT_APPEARED")
        for directory in (self.exporter.captures_dir,
                          self.exporter.protected_dir):
            for suffix in (".jpg", ".json"):
                if SafeExporter._file_state(directory / f"{shot_id}{suffix}") \
                        != "absent":
                    raise DuplicateShot(
                        f"{shot_id} already exported; refusing overwrite")
        return record

    def capture(self, *, source_rgb: np.ndarray, shot_id: str,
                display_name: str, record: dict[str, Any],
                lut: np.ndarray | None = None, strength: float = 1.0,
                params: Any = None,
                chunk_rows: int = DEFAULT_CHUNK_ROWS,
                exif_bytes: bytes | None = None,
                icc_bytes: bytes | None = None,
                cancel_event: threading.Event | None = None,
                ) -> dict[str, Any]:
        """Freeze inputs (owned private copies) -> internal chunked
        render (chunk {16,32,48,64}, default 32) -> exporter commit
        -> ShotStore commit -> playback. No caller callback/buffer/
        override; params plain tone data. Cancel honoured during
        snapshot copy, per chunk, before commit; after exporter
        commit the store commit finishes (cancel too late)."""
        validate_chunk_rows(chunk_rows)
        _validate_rgb_array(source_rgb, "source_rgb")
        if not (1 <= int(source_rgb.shape[0]) <= 65500) \
                or not (1 <= int(source_rgb.shape[1]) <= 65500):
            raise ValueError("source_rgb dimensions must be 1..65500 px")
        _validate_strength(strength)
        _validate_cancel_event(cancel_event)
        _check_cancel(cancel_event, "cancelled_before_capture")
        height, width = int(source_rgb.shape[0]), int(source_rgb.shape[1])
        record = self._prevalidate(shot_id=shot_id,
                                   display_name=display_name,
                                   record=record,
                                   width=width, height=height,
                                   chunk_rows=chunk_rows)
        frozen_params = freeze_params(params)
        frozen_lut = freeze_lut(lut)
        exif_bytes = freeze_blob(exif_bytes, "exif_bytes")
        icc_bytes = freeze_blob(icc_bytes, "icc_bytes")
        frozen_source = freeze_source(source_rgb, chunk_rows=chunk_rows,
                                      cancel_event=cancel_event)
        pixels = render_chunked(
            frozen_source, lut=frozen_lut, strength=strength,
            params=frozen_params, chunk_rows=chunk_rows,
            cancel_event=cancel_event)
        del frozen_source, frozen_lut
        _check_cancel(cancel_event, "cancelled_before_commit")
        # Commit section under the common lock (render stays outside):
        # protect/delete cannot interleave between exporter and store
        # commits. Nested capture is a typed busy refusal.
        try:
            with self._integrated_lock():
                _check_cancel(cancel_event, "cancelled_before_commit")
                try:
                    result = self.exporter.export(
                        pixels_u8=pixels, shot_id=shot_id,
                        record=dict(record),
                        exif_bytes=exif_bytes, icc_bytes=icc_bytes,
                        cancel_event=cancel_event)
                except Exception as export_exc:
                    # S2: index replace may have landed before a
                    # post-commit failure; if the exporter shot is
                    # strictly valid, it is committed -- finish the
                    # store half instead of orphaning it.
                    try:
                        rec, jpeg_path, meta_path = \
                            self.exporter.validate_exported(shot_id)
                    except Exception:
                        raise export_exc
                    data = jpeg_path.read_bytes()
                    result = ExportResult(
                        shot_id, jpeg_path, meta_path,
                        hashlib.sha256(data).hexdigest(), len(data),
                        int(rec["width"]), int(rec["height"]),
                        recovery={"action": "reconciled_post_commit",
                                  "reason": "export failed after index "
                                            "commit; shot validated",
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
                                  "fail_safe_protected": [],
                                  "scan_errors": [], "stat_errors": [],
                                  "quarantine_events": []})
                # Exporter committed: finish the store commit even if
                # cancel landed during export, so the two stores stay
                # consistent (documented cancel-too-late point).
                jpeg_bytes = result.jpeg_path.read_bytes()
                assert hashlib.sha256(jpeg_bytes).hexdigest() == \
                    result.jpeg_sha256
                meta = {k: v for k, v in record.items()
                        if k not in _RESERVED_RECORD_KEYS}
                meta.update({"width": result.width, "height": result.height,
                             "exporter_sha256": result.jpeg_sha256,
                             "chunk_rows": chunk_rows, "label": LABEL})
                try:
                    manifest = self.store.capture(shot_id, display_name,
                                                  jpeg_bytes, meta)
                except Exception:
                    # S2: staging->captures rename may have landed
                    # before a post-commit fsync failure. Reconcile
                    # by hash; otherwise the exporter shot stays
                    # adoptable (stage quarantined non-burning).
                    existing = self.store.index().get(shot_id)
                    if existing is None or existing["sha256"] != \
                            result.jpeg_sha256:
                        raise
                    manifest = existing
                assert manifest["sha256"] == result.jpeg_sha256
        except _IntegratedBusy as e:
            raise Conflict(str(e), code="STORE_BUSY") from e
        self.playback.refresh()
        return {"label": LABEL, "shot_id": shot_id,
                "export": result, "manifest": manifest,
                "recovery": result.recovery}

    def adopt_exported(self, shot_id: str, display_name: str) -> dict:
        """Adopt an exporter-committed shot into the ShotStore (recovery
        path if a store commit failed after export; bytes preserved).
        Strict: exporter index record + regular non-symlink jpeg/meta
        with meta == index are required; unindexed/symlinked files are
        refused. Width/height/look_id/sha carry into store meta."""
        if type(display_name) is not str \
                or not (1 <= len(display_name) <= 255) \
                or _has_surrogate(display_name):
            raise Conflict("invalid display_name")
        if type(shot_id) is not str or not _valid_id(shot_id):
            raise Conflict(f"invalid shot_id {shot_id!r}",
                           code="INVALID_SHOT_ID")
        try:
            with self._integrated_lock():
                if self.store._exists_anywhere(shot_id):
                    raise Conflict(f"shot_id {shot_id} already in ShotStore",
                                   code="SHOT_APPEARED")
                try:
                    rec, jpeg_path, _meta_path = \
                        self.exporter.validate_exported(shot_id)
                except ExporterNotFound as e:
                    raise NotFound(str(e)) from e
                except CorruptIndex as e:
                    raise Conflict(str(e), code="EXPORTER_CORRUPT") from e
                jpeg_bytes = jpeg_path.read_bytes()
                sha = hashlib.sha256(jpeg_bytes).hexdigest()
                meta = {k: v for k, v in rec.items()
                        if k not in ("shot_id", "jpeg_rel", "meta_rel",
                                     "protect", "protect_epoch",
                                     "protected_tombstone",
                                     "recovered_orphan")}
                meta.update({"adopted_from_exporter": True, "label": LABEL,
                             "exporter_sha256": sha,
                             "chunk_rows": DEFAULT_CHUNK_ROWS})
                # Prevalidate the exact store manifest before committing.
                _manifest_bytes({"shot_id": shot_id,
                                 "display_name": display_name,
                                 "sha256": sha, "look": meta.get("look_id"),
                                 "protect": False, "protect_epoch": 0, "meta": meta})
                # S2: protect lands in the staged manifest, atomically
                # with the commit rename -- no capture-then-set_protect
                # ENOSPC gap leaving a protected exporter shot adopted
                # unprotected.
                try:
                    manifest = self.store.capture(
                        shot_id, display_name, jpeg_bytes, meta,
                        protect=rec.get("protect") is True)
                except Exception:
                    existing = self.store.index().get(shot_id)
                    if existing is None or existing["sha256"] != sha \
                            or existing["protect"] is not (
                                rec.get("protect") is True):
                        raise
                    manifest = existing
        except _IntegratedBusy as e:
            raise Conflict(str(e), code="STORE_BUSY") from e
        self.playback.refresh()
        return manifest
