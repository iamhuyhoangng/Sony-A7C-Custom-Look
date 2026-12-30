#!/usr/bin/env python3
"""VM_STAGING_UNMERGED (S0 builder): G1 candidate shot_store + HIGH closures.
SIMULATOR_CONTRACT_PENDING_BODY_VERIFY; 0/18 body-verified; camera NO-GO.
S0 changes vs candidate: manifest cap 2 MiB (write+read, stat+prescan before
deep parse), meta depth<=64 / breadth<=10000 early-stop before staging or
version allocation, JSON-only meta (non-str keys / tuples / NaN-Inf rejected
pre-serialise, allow_nan=False everywhere), versions real-dir precheck before
staging and recheck before commit with typed Conflict and zero-unlink
quarantine that never burns the version (retry after recover succeeds).
Patch round 1 (critic_s0): exact-type meta validation, symlinked
root/subdir/cube-parent refusal, .store.lock flock commit sections with
revalidation (protect/delete, case-variant, cube pointer chain).
Patch round 2 (critic_rerun): lock timeout revalidated on acquire
(mutated NaN cannot hang), alias-path nesting key (realpath), capture
stage quarantined non-burning on lock failure, delete/capture
post-rename lock-inode verification with rollback, lone-surrogate
rejection (same contract as the exporter).
S2 patch1 (critic_s2 HIGH-2 + modal ABA): recover() quarantines
staging under unique NON-burning names (like staging_cubes), so a
SIGKILL / multi-fault / persistent-ENOSPC capture or adopt stage no
longer burns the shot_id forever -- retry/adopt after recover
converges; committed captures/trash/exact quarantine still burn.
Manifests carry a monotonic protect_epoch (legacy manifests without
it read as epoch 0) incremented on every set_protect, so a trash
modal can detect a protect->unprotect ABA flip, not just net state.

G1 v2 shot-directory store, final round. No shared journal; recovery never unlinks.

Layout (unchanged design):
  staging/<shot_id>/image.jpg + manifest.json   (uncommitted)
  captures/<shot_id>/image.jpg + manifest.json  (committed, rename of staging dir)
  trash/<shot_id>/...                           (delete = rename, no purge)
  quarantine/<name>/...                         (recovery moves, never deletes)
  cubes/<cube_id>/versions/<version>/profile.cube + manifest.json
  cubes/<cube_id>/current.json                  (pointer, unique tmp -> replace)

shot_id is unique and never reused; IMG_#### is display metadata only.
FAT/exFAT: UNSUPPORTED (rename/fsync semantics not verified there).

Final-round hardening (no design change):
- ALL JSON reads go through _read_json_strict(): one strict schema validator
  (exact required/allowed keys, exact types, ID format, identity must match
  the folder name, no duplicate keys, no NaN/Infinity, size cap). Any invalid
  item is treated as absent/corrupt for that item only.
- index() never raises; recover() collects per-item errors in
  last_recovery_errors and continues; one bad item quarantines only itself.
- Pointer/identity are validated BEFORE any rename in import/rollback/adopt;
  path traversal in pointer/version/ids is rejected by ID format.
- Tmp files: unique name, O_CREAT|O_EXCL|O_NOFOLLOW (where supported);
  nothing in this module unlinks/removes/rmtrees (grep-verifiable).
- Cube version orphaned by a cut after rename can be adopted explicitly via
  adopt_cube_version() (validated before pointer swap); never auto-adopted.
- Candidate fix R01/R02/R03/R31 (offline candidate only, verdict unchanged):
  write path enforces the SAME manifest cap as the read path before staging
  (encoded manifest > _MAX_JSON -> structured Conflict, nothing written, id/
  version not burned); meta depth is validated iteratively (no recursion,
  cycles rejected) so deep meta is an explicit Conflict, never RecursionError
  and never a manifest the reader cannot parse back; a non-directory or
  symlinked cubes/<id>/versions is rejected before staging/any rename.
  Conflict carries a machine-readable .code and .detail (structured error).
"""
import contextlib, errno, hashlib, json, math, os, re, secrets, stat, sys
import threading, time
from pathlib import Path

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
        return _sha_file(path)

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

from strict_json import (StrictJsonError, epoch_valid,
                         parse_strict_json_bytes,
                         read_strict_json_file, sanitize_epoch)

STEPS = ["staging_created", "image_writing", "image_fsynced",
         "manifest_writing", "manifest_fsynced", "staging_fsynced",
         "renamed", "captures_fsynced"]
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_SHA = re.compile(r"^[0-9a-f]{64}$")
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} \
    | {f"LPT{i}" for i in range(1, 10)}
_MAX_JSON = 2 * 1024 * 1024  # S0 staging cap: manifest bytes, write AND read path
_MAX_META_DEPTH = 64  # meta nesting; manifest adds 1, reader parses this back safely
_MAX_META_BREADTH = 10000  # per-container length AND total expanded meta nodes
_MAX_PROTECT_EPOCH = 10 ** 18
STAGING_LABEL = "VM_STAGING_UNMERGED"
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)

class PowerCut(Exception): pass
class Conflict(Exception):
    """Fail-closed structured error: human message + machine-readable code/detail."""
    def __init__(self, message, code="CONFLICT", detail=None):
        super().__init__(message)
        self.code = code
        self.detail = dict(detail) if detail else {}
    def to_dict(self):
        return {"error": "Conflict", "code": self.code,
                "message": str(self), "detail": self.detail}
class NotFound(Exception): pass

def _has_surrogate(text):
    return any(0xD800 <= ord(c) <= 0xDFFF for c in text)

def _is_absent_oserror(e):
    """Absence is proven by errno ENOENT/ENOTDIR only (S8-A patch:
    exception type alone never proves it)."""
    return e.errno in (errno.ENOENT, errno.ENOTDIR)

def _path_state(path):
    """S8-A: absent|regular|other|stat_error. Only ENOENT/ENOTDIR
    prove absence; EACCES/EPERM/EIO/ELOOP/... are unreadable
    evidence (fail-safe protect), never absent."""
    try:
        st = os.lstat(path)
    except OSError as e:
        return "absent" if _is_absent_oserror(e) else "stat_error"
    return "regular" if stat.S_ISREG(st.st_mode) else "other"

def _path_state_detail(path):
    """(state, errno|None); errno only for stat_error."""
    try:
        st = os.lstat(path)
    except OSError as e:
        if _is_absent_oserror(e):
            return "absent", None
        return "stat_error", e.errno
    return ("regular" if stat.S_ISREG(st.st_mode) else "other"), None

def _dir_state(path):
    """absent|dir|other|stat_error for a shot directory itself."""
    try:
        st = os.lstat(path)
    except OSError as e:
        return "absent" if _is_absent_oserror(e) else "stat_error"
    return "dir" if stat.S_ISDIR(st.st_mode) else "other"

def _str_lb(obj):
    """Lower bound on JSON-encoded length of a string, without materialising
    the encoding. Early-stops above the cap so a huge string is never scanned
    char-by-char in Python beyond C-speed isascii/len checks."""
    if len(obj) > _MAX_JSON:
        return _MAX_JSON + 1
    if obj.isascii():
        return len(obj) + 2
    # ensure_ascii escapes each non-ASCII char to >=6 bytes (\\uXXXX, surrogate
    # pairs 12) vs 2-4 UTF-8 bytes: utf8_len + 2*nonascii is a safe lower bound.
    nonascii = sum(1 for c in obj if ord(c) > 127)
    return len(obj.encode("utf-8", "surrogatepass")) + 2 * nonascii + 2

def _validate_meta(meta):
    """Iterative (non-recursive) JSON-only meta check BEFORE any staging,
    serialisation or version allocation. Caps, all early-stop:
    encoded-size lower bound <= _MAX_JSON (2 MiB), depth <= 64, breadth
    <= 10000 (per-container length checked BEFORE pushing children, and
    total expanded nodes budgeted before pushing, so the work stack itself
    never exceeds the breadth cap -- a 2M-element list is rejected from its
    len() alone). Non-str dict keys (int/bool/None/float/tuple keys, which
    json would silently collapse/coerce), tuples, non-finite floats and
    non-JSON types are rejected explicitly pre-serialise; success therefore
    implies exact readback. Raises structured Conflict."""
    size_lb = 2  # "{}"
    stack = [(meta, 1, False)]  # (obj, depth, is_exit_marker)
    pending = 1  # non-exit entries currently on the stack
    nodes = 0
    path_ids = set()
    def too_large():
        return Conflict("meta too large: encoded manifest would exceed "
                        f"{_MAX_JSON} byte cap", code="META_TOO_LARGE",
                        detail={"cap_bytes": _MAX_JSON, "size_lower_bound": size_lb})
    def too_broad(detail):
        return Conflict(f"meta breadth exceeds {_MAX_META_BREADTH}",
                        code="META_TOO_BROAD",
                        detail={"max_breadth": _MAX_META_BREADTH, **detail})
    while stack:
        obj, depth, is_exit = stack.pop()
        if is_exit:
            path_ids.discard(id(obj)); continue
        pending -= 1; nodes += 1
        if nodes > _MAX_META_BREADTH:
            raise too_broad({"nodes": nodes})
        if depth > _MAX_META_DEPTH:
            raise Conflict(f"meta nesting deeper than {_MAX_META_DEPTH}",
                           code="META_TOO_DEEP",
                           detail={"max_depth": _MAX_META_DEPTH})
        if type(obj) is dict:
            if id(obj) in path_ids:
                raise Conflict("meta contains a cycle", code="META_CYCLE")
            if len(obj) > _MAX_META_BREADTH:
                raise too_broad({"container_len": len(obj)})
            if nodes + pending + len(obj) > _MAX_META_BREADTH:
                raise too_broad({"nodes": nodes, "pending": pending,
                                 "children": len(obj)})
            path_ids.add(id(obj)); stack.append((obj, depth, True))
            size_lb += 2
            items = list(obj.items())
            for k, v in items:
                if type(k) is not str:
                    raise Conflict(
                        f"meta dict key must be str, got {type(k).__name__}; "
                        "refusing silent JSON key coercion/collapse",
                        code="META_NON_STR_KEY",
                        detail={"key_type": type(k).__name__})
                if _has_surrogate(k):
                    raise Conflict(
                        "meta dict key contains a lone surrogate; "
                        "not UTF-8 encodable",
                        code="META_NOT_SERIALIZABLE",
                        detail={"value_type": "str"})
                size_lb += _str_lb(k) + 1
                if size_lb > _MAX_JSON:
                    raise too_large()
            for k, v in reversed(items):  # visit in insertion order
                stack.append((v, depth + 1, False)); pending += 1
        elif type(obj) is list:
            if id(obj) in path_ids:
                raise Conflict("meta contains a cycle", code="META_CYCLE")
            if len(obj) > _MAX_META_BREADTH:
                raise too_broad({"container_len": len(obj)})
            if nodes + pending + len(obj) > _MAX_META_BREADTH:
                raise too_broad({"nodes": nodes, "pending": pending,
                                 "children": len(obj)})
            path_ids.add(id(obj)); stack.append((obj, depth, True))
            size_lb += 2
            for v in reversed(obj):
                stack.append((v, depth + 1, False)); pending += 1
        elif type(obj) is tuple:
            raise Conflict("meta tuple is not JSON (would read back as list); "
                           "refusing silent coercion",
                           code="META_NOT_SERIALIZABLE",
                           detail={"value_type": "tuple"})
        elif type(obj) is str:
            if _has_surrogate(obj):
                raise Conflict(
                    "meta string contains a lone surrogate; "
                    "not UTF-8 encodable",
                    code="META_NOT_SERIALIZABLE",
                    detail={"value_type": "str"})
            size_lb += _str_lb(obj)
        elif type(obj) is bool or obj is None:
            size_lb += 5
        elif type(obj) is int:
            if abs(obj) > 10 ** 19 - 1:
                raise Conflict("meta int too large to encode safely",
                               code="META_TOO_LARGE",
                               detail={"value_type": "int"})
            size_lb += int(obj.bit_length() * 0.30103) + 2
        elif type(obj) is float:
            if not math.isfinite(obj):
                raise Conflict("meta float must be finite (NaN/Inf rejected)",
                               code="META_NOT_SERIALIZABLE",
                               detail={"value_type": "float"})
            size_lb += 24
        else:
            raise Conflict(f"meta value of type {type(obj).__name__} is not JSON",
                           code="META_NOT_SERIALIZABLE",
                           detail={"value_type": type(obj).__name__})
        if size_lb > _MAX_JSON:
            raise too_large()

def _epoch_valid(value):
    return epoch_valid(value, _MAX_PROTECT_EPOCH)

def _manifest_bytes(manifest):
    """Encode a manifest enforcing the read-path cap on the write path.
    Any failure is a structured Conflict raised before staging, so no id or
    version is burned and success always implies readable-back."""
    if "protect_epoch" in manifest and not _epoch_valid(
            manifest["protect_epoch"]):
        raise Conflict("protect_epoch invalid; refusing to write a "
                       "manifest the reader would sanitise",
                       code="EPOCH_INVALID",
                       detail={"value_type":
                               type(manifest["protect_epoch"]).__name__})
    _validate_meta(manifest["meta"])
    for field in ("display_name", "look"):
        value = manifest.get(field)
        if type(value) is str and _has_surrogate(value):
            raise Conflict(f"{field} contains a lone surrogate; "
                           "not UTF-8 encodable",
                           code="META_NOT_SERIALIZABLE",
                           detail={"value_type": "str"})
    try:
        data = json.dumps(manifest, sort_keys=True, allow_nan=False).encode()
    except RecursionError as e:
        raise Conflict("meta nesting too deep to encode",
                       code="META_TOO_DEEP",
                       detail={"max_depth": _MAX_META_DEPTH}) from e
    except (TypeError, ValueError) as e:
        raise Conflict(f"meta not JSON-serializable: {e}",
                       code="META_NOT_SERIALIZABLE") from e
    if len(data) > _MAX_JSON:
        raise Conflict(f"encoded manifest {len(data)}B exceeds "
                       f"{_MAX_JSON}B read cap; refusing false success",
                       code="META_TOO_LARGE",
                       detail={"cap_bytes": _MAX_JSON, "size_bytes": len(data)})
    return data

def _valid_id(sid):
    if type(sid) is not str or not _ID.match(sid):
        return False
    if sid.endswith("."):
        return False
    if sid.split(".", 1)[0].upper() in _RESERVED:
        return False
    return True

def _fsync_dir(p):
    if os.name == "nt":
        return  # directory fsync unsupported on Windows; file fsync done
    fd = os.open(p, os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)

def _write_fsync_excl(path, data):
    """Create a brand-new file (never follow a symlink, never overwrite)."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW, 0o644)
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view):]
        os.fsync(fd)
    finally:
        os.close(fd)

def _sha(data): return hashlib.sha256(data).hexdigest()

def _sha_file(path):
    h = hashlib.sha256()
    fd = os.open(path, os.O_RDONLY | _NOFOLLOW)
    try:
        while True:
            chunk = os.read(fd, 1 << 20)
            if not chunk:
                break
            h.update(chunk)
    finally:
        os.close(fd)
    return h.hexdigest()

def _prescan_json(raw):
    """Compat shim: structural caps now live in strict_json.prescan
    (called by parse_strict_json_bytes); kept for any external probe
    importing the old name. Cap check only."""
    from strict_json import prescan as _prescan
    return _prescan(raw, max_depth=_MAX_META_DEPTH + 1,
                    max_tokens=2 * _MAX_META_BREADTH + 64)


def _read_json_strict_state(path, kind, identity):
    """THE single JSON read path. Returns (validated dict|None,
    state, errno|None); never raises. state: ok|missing|
    unreadable|invalid. S8-A patch (QA/Critic HIGH-2): unreadable
    (lstat/open/read EACCES/EPERM/EIO/ELOOP/... or a torn read)
    is distinguished from strict-invalid -- callers must
    fail-safe protect unreadable evidence (keep last-good, never
    quarantine, never delete/unprotect) instead of treating it
    as a corrupt manifest to quarantine away.

    kind: "capture" | "cube" | "pointer".
    identity: dict of fields that must equal the folder-derived values
              (capture: {"shot_id": folder}; cube: {"cube_id":..,"version":..};
               pointer: {}).
    """
    try:
        m = read_strict_json_file(
            path, max_bytes=_MAX_JSON,
            max_depth=_MAX_META_DEPTH + 1,
            max_tokens=2 * _MAX_META_BREADTH + 64)
        if not isinstance(m, dict):
            return None, "invalid", None
        if kind == "capture":
            # protect_epoch optional for legacy manifests (epoch 0);
            # new captures always write it (S2 patch1 modal ABA).
            if set(m) not in (
                    {"shot_id", "display_name", "sha256", "look",
                     "protect", "meta"},
                    {"shot_id", "display_name", "sha256", "look",
                     "protect", "protect_epoch", "meta"}):
                return None, "invalid", None
            if "protect_epoch" in m and not _epoch_valid(
                    m["protect_epoch"]):
                # S4: epoch poison only (MAX+1 / negative / bool /
                # float / str). Sanitise to 0 on read instead of
                # excluding + quarantining + burning the shot: the
                # protect flag and sha identity are still validated
                # below, so a protected shot stays protected and
                # delete-blocked. recover() heals the manifest on
                # disk explicitly (original bytes quarantined);
                # set_protect also rewrites it sane. Modal ABA is
                # still bound by manifest file identity (S2.3).
                m["protect_epoch"] = sanitize_epoch(
                    m["protect_epoch"], _MAX_PROTECT_EPOCH)
            if not _valid_id(m["shot_id"]):
                return None, "invalid", None
            if not type(m["display_name"]) is str or not (1 <= len(m["display_name"]) <= 255) \
                    or _has_surrogate(m["display_name"]):
                return None, "invalid", None
            if not type(m["sha256"]) is str or not _SHA.match(m["sha256"]):
                return None, "invalid", None
            if m["look"] is not None and not (type(m["look"]) is str and len(m["look"]) <= 128
                                              and not _has_surrogate(m["look"])):
                return None, "invalid", None
            if type(m["protect"]) is not bool:
                return None, "invalid", None
            if not type(m["meta"]) is dict:
                return None, "invalid", None
        elif kind == "cube":
            if set(m) != {"cube_id", "version", "sha256", "meta"}:
                return None, "invalid", None
            if not _valid_id(m["cube_id"]) or not _valid_id(m["version"]):
                return None, "invalid", None
            if not type(m["sha256"]) is str or not _SHA.match(m["sha256"]):
                return None, "invalid", None
            if not type(m["meta"]) is dict:
                return None, "invalid", None
        elif kind == "pointer":
            if set(m) != {"current", "previous"}:
                return None, "invalid", None
            if not _valid_id(m["current"]):
                return None, "invalid", None
            if m["previous"] is not None and not _valid_id(m["previous"]):
                return None, "invalid", None
        else:
            return None, "invalid", None
        for k, v in identity.items():
            if m.get(k) != v:
                return None, "invalid", None
        if kind in ("capture", "cube"):
            _validate_meta(m["meta"])  # exact depth/breadth/type on read too
        return m, "ok", None
    except StrictJsonError as e:
        if e.reason == "missing":
            return None, "missing", e.errno
        if e.reason in ("unreadable", "torn_read"):
            return None, "unreadable", e.errno
        return None, "invalid", e.errno
    except Exception:
        return None, "invalid", None


def _read_json_strict(path, kind, identity):
    """Compat wrapper: validated dict or None (state discarded).
    Capture-manifest callers use _read_json_strict_state so
    unreadable evidence is never conflated with strict-invalid."""
    m, _state, _errno = _read_json_strict_state(path, kind, identity)
    return m

_SUBDIRS = ("staging", "captures", "trash", "quarantine", "cubes",
            "staging_cubes")
# Roots whose flock is held by the current thread (nested-op detection).
_LOCK_LOCAL = threading.local()


class ShotStore:
    def __init__(self, root, hook=None, lock_timeout_s=10.0):
        self.root = Path(root); self.hook = hook or (lambda s: None)
        self.last_recovery_errors = []
        self.last_index_errors = []
        self._last_good_index = {}
        if type(lock_timeout_s) not in (int, float) \
                or not math.isfinite(lock_timeout_s) or lock_timeout_s < 0:
            raise Conflict("lock_timeout_s must be a finite number >= 0",
                           code="STORE_LOCK_TIMEOUT")
        self.lock_timeout_s = float(lock_timeout_s)
        # Refuse a symlinked root/subdir: a planted link would redirect
        # capture/delete/recover/import writes outside the store (critic
        # S0 HIGH). Missing dirs are created; existing ones must be real.
        self._ensure_real_dir(self.root, parents=True)
        for d in _SUBDIRS:
            self._ensure_real_dir(self.root / d)

    # ---------- helpers ----------
    @staticmethod
    def _ensure_real_dir(path, parents=False):
        if os.path.lexists(path):
            if path.is_symlink() or not path.is_dir():
                raise Conflict(f"{path} is not a real directory; "
                               "refusing symlinked/non-dir store path",
                               code="STORE_DIR_SYMLINK",
                               detail={"path": str(path)})
            return
        path.mkdir(parents=parents)
        if path.is_symlink() or not path.is_dir():
            raise Conflict(f"{path} is not a real directory",
                           code="STORE_DIR_SYMLINK",
                           detail={"path": str(path)})

    def _check_store_dirs(self):
        """Re-verify root+subdirs are real dirs before a mutating op
        (a symlink may have been planted after __init__)."""
        for path in [self.root] + [self.root / d for d in _SUBDIRS]:
            if os.path.lexists(path) and (path.is_symlink()
                                          or not path.is_dir()):
                raise Conflict(f"{path} is not a real directory; "
                               "refusing symlinked/non-dir store path",
                               code="STORE_DIR_SYMLINK",
                               detail={"path": str(path)})
            if not os.path.lexists(path):
                raise Conflict(f"{path} is missing",
                               code="STORE_DIR_MISSING",
                               detail={"path": str(path)})

    def _check_cube_parent(self, cube_id):
        """cubes/<id> and cubes/<id>/versions, when present, must be real
        dirs -- a symlinked cube parent must never be read/written
        through (critic S0 HIGH)."""
        self._check_store_dirs()
        for path in (self._cube_dir(cube_id),
                     self._cube_dir(cube_id) / "versions"):
            if os.path.lexists(path) and (path.is_symlink()
                                          or not path.is_dir()):
                raise Conflict(f"{path} is not a real directory; "
                               "refusing symlinked cube path",
                               code="STORE_DIR_SYMLINK",
                               detail={"path": str(path)})

    @contextlib.contextmanager
    def _locked(self):
        """Store-wide flock for short commit critical sections.

        Callers stage/validate/read OUTSIDE the lock and revalidate
        inside it, so protect-vs-delete, case-variant capture and cube
        pointer lost-update are serialised across processes without
        holding the lock across staging or hooks that other processes
        must interleave with. Same-thread nesting (e.g. a hook calling
        back into the store) raises typed STORE_BUSY instead of
        deadlocking on flock; delete() maps that to its False refusal.
        The lock file is created lazily (invalid-id ops create nothing)
        and its inode is verified after acquisition so a replaced lock
        file cannot split the lock domain."""
        # realpath, not absolute: alias paths (st/../st, symlinked
        # parent) must hit the same nesting key, or a nested delete
        # waits out the full flock timeout instead of STORE_BUSY.
        key = os.path.realpath(self.root)
        held = getattr(_LOCK_LOCAL, "held", None)
        if held is None:
            held = _LOCK_LOCAL.held = set()
        if key in held:
            raise Conflict("store operation already in progress on this "
                           "thread; refusing nested mutation",
                           code="STORE_BUSY")
        self._check_store_dirs()
        lock_path = self.root / ".store.lock"
        # Revalidate on acquire: a timeout mutated to NaN/Inf/bool
        # post-init would make deadline comparisons false and hang
        # forever on a held flock (critic_rerun MED; exporter already
        # revalidates, store now matches).
        timeout = getattr(self, "lock_timeout_s", 10.0)
        if type(timeout) not in (int, float) \
                or not math.isfinite(timeout) or timeout < 0:
            raise Conflict("invalid lock_timeout_s; fail-closed",
                           code="STORE_LOCK_TIMEOUT")
        deadline = time.monotonic() + float(timeout)
        while True:
            try:
                fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | _NOFOLLOW,
                             0o644)
            except OSError as e:
                raise Conflict(f"store lock unavailable: {e}",
                               code="STORE_LOCK_TIMEOUT") from e
            try:
                while True:
                    try:
                        _try_lock_exclusive(fd)
                        break
                    except BlockingIOError:
                        if time.monotonic() >= deadline:
                            raise Conflict(
                                "store lock not acquired within "
                                f"{timeout}s; "
                                "fail-closed",
                                code="STORE_LOCK_TIMEOUT")
                        time.sleep(0.01)
                # Split-brain guard: the path must still name our inode/file-ID.
                same = _verify_lock_held(lock_path, fd)
                if same:
                    break
                if time.monotonic() >= deadline:
                    raise Conflict("store lock file replaced repeatedly; "
                                   "fail-closed", code="STORE_LOCK_TIMEOUT")
            except BaseException:
                _release_lock_fd(fd)
                raise
            _release_lock_fd(fd)  # replaced inode: retry on the current lock file
        held.add(key)
        try:
            yield fd
        finally:
            held.discard(key)
            _release_lock_fd(fd)

    def _lock_still_ours(self, fd):
        """True iff .store.lock still names the inode/file-ID we locked.
        Verified before and after commit renames: a lock file replaced
        mid-commit (hostile local writer) lets a concurrent protect
        commit under the new inode, and the in-flight writer must abort
        or roll back instead of overwriting it."""
        return _verify_lock_held(self.root / ".store.lock", fd)

    def _check_id(self, sid):
        if not _valid_id(sid):
            raise Conflict(f"invalid id: {sid!r}")
    def _name_taken(self, parent, name):
        """Exact or case-insensitive name collision inside parent dir.
        S8-A: an unreadable parent (iterdir EACCES/...) proves
        nothing -- the name is treated as taken (fail-safe: no id
        reuse/overwrite) unless the exact path is proven absent AND
        the scan failure was proven absence of the parent itself."""
        try:
            return any(e.name == name or e.name.lower() == name.lower()
                       for e in parent.iterdir())
        except OSError as e:
            if _is_absent_oserror(e):
                return _path_state(parent / name) != "absent"
            return True
        except Exception:
            return True
    def _exists_anywhere(self, sid):
        return any(self._name_taken(self.root / d, sid)
                   for d in ("captures", "trash", "staging", "quarantine"))
    def _read_manifest_state(self, d, verify_sha=True):
        """(manifest|None, state, detail) for capture dir d. Never
        raises. state: ok|missing|unreadable|invalid.

        S8-A patch (QA/Critic HIGH-2): a manifest/image lstat or
        open/read error (EACCES/EPERM/EIO/ELOOP/...) inside the
        shot dir is "unreadable", NOT strict-invalid. Callers
        fail-safe protect it: index keeps last-good + typed
        STAT_UNREADABLE, recover never quarantines it, delete
        returns False, set_protect raises typed STAT_UNREADABLE;
        after the error clears the shot is intact live and
        explicit unprotect is the exit. Proven-absent manifest/
        image or a strict-schema/sha failure stays "invalid"
        (existing quarantine-exact-name class); a proven-absent
        shot dir is "missing".
        verify_sha=False (S5 patch1) skips hashing image.jpg: the
        manifest is still strict-parsed and image.jpg must still
        be a regular non-symlink file, but content identity is
        NOT proven. Render-path only."""
        detail = {"item": f"captures/{d.name}",
                  "code": "STAT_UNREADABLE", "state": "stat_error",
                  "fail_safe_protect": True, "delete_refused": True,
                  "zero_unlink": True}
        try:
            dir_state = _dir_state(d)
            if dir_state == "stat_error":
                _st, err = _path_state_detail(d)
                return None, "unreadable", {**detail, "errno": err,
                    "error": "shot dir stat unreadable; "
                             "fail-safe protect"}
            if dir_state == "absent":
                return None, "missing", None
            if dir_state != "dir":
                return None, "invalid", None  # symlink/file plant
            m, mstate, merr = _read_json_strict_state(
                d / "manifest.json", "capture", {"shot_id": d.name})
            if m is None:
                if mstate == "unreadable":
                    return None, "unreadable", {**detail,
                        "errno": merr,
                        "error": "manifest unreadable; "
                                 "fail-safe protect"}
                # missing/invalid manifest in a present dir:
                # strict-invalid class (quarantine exact-name).
                return None, "invalid", None
            img = d / "image.jpg"
            img_state, img_err = _path_state_detail(img)
            if img_state == "stat_error":
                return None, "unreadable", {**detail,
                    "errno": img_err,
                    "error": "image stat unreadable; "
                             "fail-safe protect"}
            if img_state != "regular":
                return None, "invalid", None
            if verify_sha:
                try:
                    digest = _sha_file(img)
                except OSError as e:
                    if _is_absent_oserror(e):
                        return None, "invalid", None
                    return None, "unreadable", {**detail,
                        "errno": e.errno,
                        "error": "image unreadable; "
                                 "fail-safe protect"}
                if m["sha256"] != digest:
                    return None, "invalid", None
            return m, "ok", None
        except Exception:
            return None, "invalid", None

    def _read_manifest(self, d, verify_sha=True):
        """Validated capture manifest for dir d, or None. Never
        raises. Compat wrapper over _read_manifest_state; callers
        that act on protect state use the state form so unreadable
        evidence is never conflated with strict-invalid."""
        m, _state, _detail = self._read_manifest_state(
            d, verify_sha=verify_sha)
        return m

    def _case_variant_sibling(self, shot_id):
        """Name of a captures/ entry that casefold-collides with
        shot_id under a different spelling, else None. Planted
        case-variant siblings must not let delete/unprotect of
        one spelling bypass a protected/unreadable other."""
        try:
            for entry in (self.root / "captures").iterdir():
                if entry.name != shot_id and \
                        entry.name.casefold() == shot_id.casefold():
                    return entry.name
        except OSError:
            return shot_id  # unscannable: fail-safe (scan check
            # in callers reports the typed detail)
        return None

    def _scan_error(self, parent_name="captures"):
        """Typed detail dict if parent_name/ cannot be scanned
        (iterdir EACCES/...), else None. S8-A patch (Critic
        MED-5): mutating store ops refuse on scan_error evidence
        even when the target shot itself is readable -- the
        unscannable directory may hide protected evidence."""
        try:
            list((self.root / parent_name).iterdir())
        except OSError as e:
            if _is_absent_oserror(e):
                return None
            return {"item": parent_name, "code": "STAT_UNREADABLE",
                    "state": "scan_error", "errno": e.errno,
                    "fail_safe_protect": True,
                    "delete_refused": True, "zero_unlink": True,
                    "error": f"{parent_name} scan unreadable: {e}"}
        return None

    def _quarantine(self, d):
        self._check_store_dirs()
        dest = self.root / "quarantine" / d.name
        n = 2
        while dest.exists() or dest.is_symlink():
            dest = self.root / "quarantine" / f"{d.name}__{n}"; n += 1
        os.replace(d, dest)
        _fsync_dir(self.root / "quarantine"); _fsync_dir(d.parent)
        return dest
    def _quarantine_unique(self, d, base_name):
        """Rename d into quarantine under a unique tokenised name (zero
        unlink; the name never collides with a future staging name)."""
        self._check_store_dirs()
        dest = self.root / "quarantine" / f"{base_name}-{secrets.token_hex(6)}"
        while dest.exists() or dest.is_symlink():
            dest = self.root / "quarantine" / f"{base_name}-{secrets.token_hex(6)}"
        os.replace(d, dest)
        _fsync_dir(self.root / "quarantine"); _fsync_dir(d.parent)
        return dest
    def _tmp_replace(self, directory, filename, data, hook_step,
                     lock_fd=None, expected_sha256=_UNSET):
        """Unique tmp (O_EXCL|O_NOFOLLOW) -> fsync -> hook -> lock+CAS -> os.replace.
        RC2.1 Hotfix (B7 integrated write safety): when lock_fd and/or
        expected_sha256 are supplied, immediately before os.replace() we verify
        lock ownership (assert_lock_held) AND that the on-disk target still
        matches expected_sha256 (CAS). If lock ownership was lost or another
        process already updated the target, quarantine tmp (zero unlink) and
        raise LockLostError/ConcurrentWriteError without calling os.replace().
        S2: a live-process write failure (e.g. ENOSPC) before the replace
        quarantines the partial tmp under a unique non-burning name
        (zero unlink) instead of littering the shot dir; PowerCut (hook,
        simulated process death) runs no cleanup, as before."""
        tmp = directory / f".{filename}.{os.getpid()}.{secrets.token_hex(8)}.tmp"
        target = directory / filename
        try:
            _write_fsync_excl(tmp, data)
            self.hook(hook_step)
            if lock_fd is not None:
                _assert_lock_held(self.root / ".store.lock", lock_fd)
            if expected_sha256 is not _UNSET:
                actual_sha = _file_sha256_or_none(target)
                if actual_sha != expected_sha256:
                    raise ConcurrentWriteError(
                        f"concurrent modification on {target}: "
                        f"expected sha256={expected_sha256}, actual={actual_sha}"
                    )
            os.replace(tmp, target)
        except (OSError, LockLostError, ConcurrentWriteError):
            try:
                if os.path.lexists(tmp):
                    self._quarantine_unique(tmp, f"{filename}__tmpfailed")
            except Exception:
                pass
            raise
        _fsync_dir(directory)

    # ---------- capture ----------
    def capture(self, shot_id, display_name, jpeg, meta, protect=False):
        self._check_id(shot_id)
        self._check_store_dirs()
        # Validate EVERYTHING before staging so bad input burns no id.
        # Exact types only: a str/dict/list subclass can lie about
        # len()/items() to the validator while json encodes the real
        # underlying value (critic S0 HIGH false-success).
        if type(display_name) is not str or not (1 <= len(display_name) <= 255) \
                or _has_surrogate(display_name):
            raise Conflict("invalid display_name")
        if not isinstance(jpeg, (bytes, bytearray, memoryview)) or not bytes(jpeg):
            raise Conflict("empty/invalid jpeg")
        jpeg = bytes(jpeg)
        if meta is None:
            meta = {}
        if type(meta) is not dict:
            raise Conflict("meta must be a dict")
        look = meta.get("look_id")
        if look is not None and not (type(look) is str and len(look) <= 128
                                     and not _has_surrogate(look)):
            raise Conflict("meta.look_id must be str or None")
        if type(protect) is not bool:
            raise Conflict("protect value must be bool",
                           code="PROTECT_NOT_BOOL",
                           detail={"value_type": type(protect).__name__})
        # S2: protect is part of the staged manifest, so the commit
        # rename lands shot+protect atomically (adopt of a protected
        # exporter shot no longer has a capture-then-set_protect gap
        # where ENOSPC left it committed unprotected).
        manifest = {"shot_id": shot_id, "display_name": display_name,
                    "sha256": _sha(jpeg), "look": look,
                    "protect": protect, "protect_epoch": 0, "meta": meta}
        manifest_bytes = _manifest_bytes(manifest)  # R01/R03: before staging
        if self._exists_anywhere(shot_id):
            raise Conflict(f"shot_id {shot_id} already exists/trash/staging/quarantine; never reuse")
        stage = self.root / "staging" / shot_id
        try:
            stage.mkdir()
        except FileExistsError as e:
            raise Conflict(f"shot_id {shot_id} appeared concurrently",
                           code="SHOT_APPEARED") from e
        try:
            self.hook("staging_created")
            self.hook("image_writing")
            _write_fsync_excl(stage / "image.jpg", jpeg)
            self.hook("image_fsynced")
            self.hook("manifest_writing")
            _write_fsync_excl(stage / "manifest.json", manifest_bytes)
            self.hook("manifest_fsynced")
            _fsync_dir(stage); _fsync_dir(self.root / "staging")
            self.hook("staging_fsynced")
        except OSError:
            # S2 ENOSPC/live write failure while staging: the process is
            # alive, so preserve the partial stage in quarantine under a
            # unique NON-burning name and re-raise. Leaving it in
            # staging/<shot_id> (or quarantining under the exact name)
            # burned the id forever and made an exporter-committed
            # integrated shot unadoptable. PowerCut hooks simulate
            # process death and deliberately run no cleanup; S2
            # patch1 recover() quarantines the leftover staging
            # under a unique non-burning name too, so retry/adopt
            # after a kill converges instead of burning the id.
            try:
                if os.path.lexists(stage):
                    self._quarantine_unique(
                        stage, f"{shot_id}__stagefailed")
            except Exception:
                pass
            raise
        dest = self.root / "captures" / shot_id
        # Commit under the store flock with full revalidation: a
        # case-variant capture, delete or recover in another process
        # cannot slip between the existence check and the rename.
        try:
            with self._locked() as lock_fd:
                self._check_store_dirs()
                if dest.exists() or dest.is_symlink() \
                        or self._name_taken(self.root / "captures", shot_id) \
                        or self._name_taken(self.root / "trash", shot_id) \
                        or self._name_taken(self.root / "quarantine", shot_id):
                    # Preserve staged bytes in quarantine (exact name:
                    # the id stays burned, per the shot-id contract)
                    # instead of leaving them in staging.
                    self._quarantine(stage)
                    raise Conflict(f"shot_id {shot_id} appeared concurrently",
                                   code="SHOT_APPEARED")
                stage_ino = os.lstat(stage).st_ino
                try:
                    _assert_lock_held(self.root / ".store.lock", lock_fd)
                except LockLostError:
                    try:
                        if os.path.lexists(stage):
                            self._quarantine_unique(
                                stage, f"{shot_id}__locklost")
                    except Exception:
                        pass
                    raise
                try:
                    os.replace(stage, dest)
                except OSError as e:
                    # Dest planted meanwhile: exact-name quarantine, id
                    # burned (shot-id contract). Dest absent + live
                    # write failure (ENOSPC): unique non-burning
                    # quarantine so adopt/retry can still succeed (S2).
                    try:
                        if os.path.lexists(dest):
                            self._quarantine(stage)
                        else:
                            self._quarantine_unique(
                                stage, f"{shot_id}__commitfailed")
                    except Exception:
                        pass
                    raise Conflict(f"shot_id {shot_id} commit failed: {e}",
                                   code="SHOT_APPEARED") from e
                if not self._lock_still_ours(lock_fd):
                    # Lock replaced mid-commit: a concurrent commit may
                    # have landed under the new inode. Roll our dir
                    # back (only if it is still our inode) to a
                    # non-burning quarantine name and fail typed;
                    # retry under the current lock succeeds.
                    try:
                        if os.lstat(dest).st_ino == stage_ino \
                                and not os.path.lexists(stage):
                            os.replace(dest, stage)
                            self._quarantine_unique(
                                stage, f"{shot_id}__lockreplaced")
                    except OSError:
                        pass
                    raise Conflict(
                        "store lock replaced mid-commit; capture "
                        "rolled back, retry", code="STORE_LOCK_TIMEOUT")
                self.hook("renamed")
                _fsync_dir(self.root / "captures")
                _fsync_dir(self.root / "staging")
        except Conflict as e:
            if e.code in ("STORE_LOCK_TIMEOUT", "STORE_BUSY") \
                    and os.path.lexists(stage):
                # Lock never acquired: staged bytes must not sit in
                # staging/ burning the id (retry and recover both
                # kept it burned). Quarantine under a unique
                # non-burning name, bytes preserved, retry succeeds.
                try:
                    self._quarantine_unique(stage, f"{shot_id}__lockfailed")
                except Exception:
                    pass
            raise
        self.hook("captures_fsynced")
        return dict(manifest)

    # ---------- index / recovery ----------
    def recover(self):
        """Quarantine uncommitted/corrupt items one by one; never stops midway."""
        try:
            self._check_store_dirs()
            with self._locked() as lock_fd:
                return self._recover_locked(lock_fd=lock_fd)
        except Conflict as e:
            # recover() never raises (contract): a symlinked/missing/
            # non-dir store path is recorded and nothing is swept
            # through it; index() still reports what is safely readable.
            self.last_recovery_errors = [
                {"item": "store", "error": f"Conflict[{e.code}]: {e}"}]
            return self.index()

    def _recover_locked(self, lock_fd=None):
        errors = []
        def sweep(parent_name, is_bad):
            try:
                entries = sorted((self.root / parent_name).iterdir(),
                                 key=lambda p: p.name)
            except OSError as e:
                errors.append({"item": parent_name,
                               "code": "STAT_UNREADABLE",
                               "state": "scan_error", "errno": e.errno,
                               "fail_safe_protect": True,
                               "delete_refused": True,
                               "zero_unlink": True,
                               "error": f"{type(e).__name__}: {e}"})
                return
            except Exception as e:
                errors.append({"item": parent_name, "error": f"{type(e).__name__}: {e}"})
                return
            for d in entries:
                try:
                    if _path_state(d) == "stat_error":
                        # S8-A: unreadable entry may be protected;
                        # never quarantine it out of the live set.
                        errors.append({
                            "item": f"{parent_name}/{d.name}",
                            "event": "fail_safe_protect",
                            "code": "STAT_UNREADABLE",
                            "state": "stat_error",
                            "delete_refused": True,
                            "zero_unlink": True,
                            "error": "entry stat unreadable; "
                                     "kept in place fail-safe"})
                        continue
                    if is_bad(d):
                        self._quarantine(d)
                except Exception as e:
                    errors.append({"item": f"{parent_name}/{d.name}",
                                   "error": f"{type(e).__name__}: {e}"})
        # staging is uncommitted by definition -> quarantine under
        # unique NON-burning names (preserve bytes), including
        # non-dir/symlink entries. S2 patch1 (critic HIGH-2): the old
        # exact-name quarantine burned the shot_id forever after a
        # kill/multi-fault, stranding an exporter-committed shot
        # outside the store; unique names keep adopt/retry possible,
        # exactly as staging_cubes already did.
        try:
            for d in sorted((self.root / "staging").iterdir(),
                            key=lambda p: p.name):
                try:
                    if _path_state(d) == "stat_error":
                        errors.append({
                            "item": f"staging/{d.name}",
                            "event": "fail_safe_protect",
                            "code": "STAT_UNREADABLE",
                            "state": "stat_error",
                            "delete_refused": True,
                            "zero_unlink": True,
                            "error": "entry stat unreadable; "
                                     "kept in place fail-safe"})
                        continue
                    self._quarantine_unique(d, f"{d.name}__recovered")
                except Exception as e:
                    errors.append({"item": f"staging/{d.name}",
                                   "error": f"{type(e).__name__}: {e}"})
        except Exception as e:
            errors.append({"item": "staging",
                           "error": f"{type(e).__name__}: {e}"})
        # staging_cubes items quarantine under unique names so an
        # uncommitted cube stage never burns its version on retry.
        try:
            for d in sorted((self.root / "staging_cubes").iterdir(),
                            key=lambda p: p.name):
                try:
                    if _path_state(d) == "stat_error":
                        errors.append({
                            "item": f"staging_cubes/{d.name}",
                            "event": "fail_safe_protect",
                            "code": "STAT_UNREADABLE",
                            "state": "stat_error",
                            "delete_refused": True,
                            "zero_unlink": True,
                            "error": "entry stat unreadable; "
                                     "kept in place fail-safe"})
                        continue
                    self._quarantine_unique(d, f"{d.name}__recovered")
                except Exception as e:
                    errors.append({"item": f"staging_cubes/{d.name}",
                                   "error": f"{type(e).__name__}: {e}"})
        except Exception as e:
            errors.append({"item": "staging_cubes",
                           "error": f"{type(e).__name__}: {e}"})
        # S4 epoch heal: a manifest whose ONLY defect is an invalid
        # protect_epoch reads sanitised (epoch 0, protect preserved)
        # and is healed in place here -- original manifest bytes are
        # quarantined copy-first (zero unlink), then the healed
        # manifest replaces it. Explicit in last_recovery_errors.
        try:
            for d in sorted((self.root / "captures").iterdir(),
                            key=lambda p: p.name):
                try:
                    m = self._read_manifest(d)
                    if m is None or d.is_symlink() or not d.is_dir():
                        continue
                    raw = (d / "manifest.json").read_bytes()
                    parsed = parse_strict_json_bytes(
                        raw, max_bytes=_MAX_JSON,
                        max_depth=_MAX_META_DEPTH + 1,
                        max_tokens=2 * _MAX_META_BREADTH + 64)
                    if type(parsed) is not dict \
                            or "protect_epoch" not in parsed \
                            or _epoch_valid(parsed["protect_epoch"]):
                        continue
                    dest = self.root / "quarantine" / (
                        f"{d.name}__epoch-poison-"
                        f"{secrets.token_hex(6)}.json")
                    _write_fsync_excl(dest, raw)
                    healed = dict(m); healed["protect_epoch"] = 0
                    data = json.dumps(healed, sort_keys=True,
                                      allow_nan=False).encode()
                    if len(data) > _MAX_JSON:
                        data = json.dumps(
                            healed, sort_keys=True, allow_nan=False,
                            separators=(",", ":")).encode()
                    self._tmp_replace(d, "manifest.json", data,
                                      "epoch_heal_tmp_written",
                                      lock_fd=lock_fd,
                                      expected_sha256=_sha(raw))
                    errors.append({
                        "item": f"captures/{d.name}",
                        "event": "quarantine",
                        "kind": "epoch_poison_manifest",
                        "quarantined_to": dest.name,
                        "zero_unlink": True,
                        "error": "protect_epoch invalid; sanitised "
                                 "to 0, protect preserved, original "
                                 f"manifest quarantined to {dest.name}"})
                except Exception as e:
                    errors.append({
                        "item": f"captures/{d.name}",
                        "error": f"epoch heal failed: "
                                 f"{type(e).__name__}: {e}"})
        except Exception as e:
            errors.append({"item": "captures",
                           "error": f"{type(e).__name__}: {e}"})
        # captures with invalid manifest/image -> quarantine only
        # that item, under its exact name: a committed-but-corrupt
        # shot_id stays burned (never silently reused).
        def _capture_bad(d):
            _m, mstate, mdetail = self._read_manifest_state(d)
            if mstate == "unreadable":
                # S8-A patch (HIGH-2): manifest/image stat/open
                # error inside the dir -- keep in place fail-safe,
                # NEVER quarantine a possibly-protected shot out
                # of the live set on transient unreadable evidence.
                errors.append({**mdetail,
                               "event": "fail_safe_protect"})
                return False
            bad = _m is None
            if bad:
                errors.append({
                    "item": f"captures/{d.name}",
                    "event": "quarantine",
                    "kind": "strict_invalid_manifest",
                    "fail_safe_protect": True,
                    "delete_refused": True, "zero_unlink": True,
                    "error": "manifest strict-invalid; fail-safe "
                             "protect, quarantined exact-name"})
            return bad
        sweep("captures", _capture_bad)
        self.last_recovery_errors = errors
        return self.index()

    def index(self):
        """Scan captures; never raises; bad items are simply absent.
        S8-A: an iterdir scan failure (EACCES/...) is typed in
        last_index_errors (code STAT_UNREADABLE) and returns the
        last proven-good index instead of {} -- a transient scan
        error must not swallow protected shots from the live set or
        crash the session. Mutating ops revalidate under flock and
        refuse on unreadable evidence, so a stale-but-protected
        listing can only over-protect, never delete."""
        out = {}; errors = []
        if (self.root / "captures").is_symlink() \
                or not (self.root / "captures").is_dir():
            self.last_index_errors = [{"item": "captures",
                                       "code": "STAT_UNREADABLE",
                                       "state": "scan_error",
                                       "fail_safe_protect": True,
                                       "error": "captures is not a real directory"}]
            return dict(getattr(self, "_last_good_index", {}))
        try:
            entries = sorted((self.root / "captures").iterdir(), key=lambda p: p.name)
        except OSError as e:
            self.last_index_errors = [{"item": "captures",
                                       "code": "STAT_UNREADABLE",
                                       "state": "scan_error",
                                       "errno": e.errno,
                                       "fail_safe_protect": True,
                                       "delete_refused": True,
                                       "zero_unlink": True,
                                       "error": f"{type(e).__name__}: {e}"}]
            return dict(getattr(self, "_last_good_index", {}))
        except Exception as e:
            self.last_index_errors = [{"item": "captures",
                                       "error": f"{type(e).__name__}: {e}"}]
            return dict(getattr(self, "_last_good_index", {}))
        last_good = dict(getattr(self, "_last_good_index", {}))
        for d in entries:
            try:
                m, mstate, mdetail = self._read_manifest_state(d)
                if m is not None:
                    out[d.name] = m
                elif mstate == "unreadable":
                    # S8-A patch (HIGH-2): manifest/image unreadable
                    # -- typed STAT_UNREADABLE and keep the last-good
                    # entry (protected shots not swallowed); the
                    # last-good cache is never poisoned by dropping
                    # the shot. Without a last-good entry nothing is
                    # invented, but the typed error stands and
                    # mutating ops refuse on the unreadable state.
                    errors.append(mdetail)
                    if d.name in last_good:
                        out[d.name] = last_good[d.name]
            except Exception as e:  # state read already guards; belt+braces
                errors.append({"item": f"captures/{d.name}",
                               "error": f"{type(e).__name__}: {e}"})
                if d.name in last_good:
                    out[d.name] = last_good[d.name]
        self.last_index_errors = errors
        self._last_good_index = dict(out)
        return out

    def manifest_stat(self, shot_id):
        """S5 patch1 render-path manifest for one shot, or None.
        Strict manifest parse + regular-file check, WITHOUT hashing
        image.jpg (8/16 MB modal renders must not hash per frame).
        Never raises. Callers that act on the shot (open/confirm/
        protect/delete) must use index()/_read_manifest full checks;
        this only feeds banner/protect/epoch display, and the full
        identity recheck at confirm gates any delete."""
        try:
            if not _valid_id(shot_id):
                return None
            if (self.root / "captures").is_symlink():
                return None
            return self._read_manifest(
                self.root / "captures" / shot_id, verify_sha=False)
        except Exception:
            return None

    # ---------- protect / delete ----------
    def set_protect(self, shot_id, value):
        self._check_id(shot_id)
        self._check_store_dirs()
        if type(value) is not bool:
            raise Conflict("protect value must be bool",
                           code="PROTECT_NOT_BOOL",
                           detail={"value_type": type(value).__name__})
        d = self.root / "captures" / shot_id
        # S8-A patch (HIGH-2/MED-2): no protect/unprotect
        # transition while captures/ scan or the shot's
        # manifest/image is unreadable; explicit unprotect is the
        # exit only after the error clears. Typed, never NotFound.
        scan_err = self._scan_error()
        if scan_err is not None:
            raise Conflict(f"shot {shot_id} captures scan "
                           "unreadable; fail-safe protect",
                           code="STAT_UNREADABLE",
                           detail={"shot_id": shot_id, **scan_err})
        if self._case_variant_sibling(shot_id) is not None:
            raise Conflict(f"shot {shot_id} case-variant sibling "
                           "present; fail-safe protect",
                           code="STAT_UNREADABLE",
                           detail={"shot_id": shot_id})
        _m, mstate, mdetail = self._read_manifest_state(d)
        if mstate == "unreadable":
            raise Conflict(f"shot {shot_id} manifest/image "
                           "unreadable; fail-safe protect",
                           code="STAT_UNREADABLE",
                           detail={"shot_id": shot_id, **mdetail})
        if _m is None:
            raise NotFound(f"shot {shot_id} not in captures (deleted/unknown/corrupt)")
        # Whole read->tmp->replace under the flock: a concurrent delete
        # in another process blocks, then re-reads protect and refuses;
        # a nested same-thread delete (hook) gets STORE_BUSY -> False.
        with self._locked() as lock_fd:
            self._check_store_dirs()
            scan_err = self._scan_error()
            if scan_err is not None:
                raise Conflict(f"shot {shot_id} captures scan "
                               "unreadable; fail-safe protect",
                               code="STAT_UNREADABLE",
                               detail={"shot_id": shot_id,
                                       **scan_err})
            m, mstate, mdetail = self._read_manifest_state(d)
            if mstate == "unreadable":
                raise Conflict(f"shot {shot_id} manifest/image "
                               "unreadable; fail-safe protect",
                               code="STAT_UNREADABLE",
                               detail={"shot_id": shot_id, **mdetail})
            if m is None:
                raise NotFound(f"shot {shot_id} not in captures "
                               "(deleted/unknown/corrupt)")
            pre_manifest_sha = _file_sha256_or_none(d / "manifest.json")
            _validate_meta(m["meta"])
            epoch = sanitize_epoch(m.get("protect_epoch", 0),
                                   _MAX_PROTECT_EPOCH)
            # S2 patch1: every protect write bumps the monotonic
            # epoch (even a same-value write), so a trash modal
            # snapshot detects protect->unprotect ABA, not just the
            # net protect value. S2 patch2: at exhaustion (planted/
            # poisoned epoch) wrap-reset to 0 instead of refusing
            # forever and bricking protect; the jump still mismatches
            # any modal snapshot taken before it.
            m = dict(m); m["protect"] = value
            m["protect_epoch"] = 0 if epoch >= _MAX_PROTECT_EPOCH - 1 \
                else epoch + 1
            try:
                data = json.dumps(m, sort_keys=True,
                                  allow_nan=False).encode()
                if len(data) > _MAX_JSON:
                    # Whitespace must not make a valid exact-cap
                    # protect=true manifest un-unprotectable
                    # (false is 1B longer): compact encoding of the
                    # same manifest is still strict-readable.
                    data = json.dumps(m, sort_keys=True, allow_nan=False,
                                      separators=(",", ":")).encode()
            except (TypeError, ValueError, RecursionError) as e:
                raise Conflict(f"manifest not re-encodable: {e}",
                               code="META_NOT_SERIALIZABLE") from e
            if len(data) > _MAX_JSON:  # never write what reader rejects
                raise Conflict(f"encoded manifest {len(data)}B exceeds "
                               f"{_MAX_JSON}B read cap",
                               code="META_TOO_LARGE",
                               detail={"cap_bytes": _MAX_JSON,
                                       "size_bytes": len(data)})
            self._tmp_replace(d, "manifest.json", data,
                              "protect_tmp_written",
                              lock_fd=lock_fd,
                              expected_sha256=pre_manifest_sha)
            self.hook("protect_replaced")
            return m

    def delete(self, shot_id):
        self._check_id(shot_id)
        self._check_store_dirs()
        d = self.root / "captures" / shot_id
        # S8-A patch (Critic MED-5/HIGH-2): delete refuses (False,
        # nothing touched) while captures/ scan_error persists --
        # even if this shot is readable+unprotected -- or while
        # its manifest/image is unreadable.
        scan_err = self._scan_error()
        if scan_err is not None:
            self.last_recovery_errors = [
                {**scan_err, "event": "fail_safe_protect"}]
            return False
        if self._case_variant_sibling(shot_id) is not None:
            self.last_recovery_errors = [{
                "item": f"captures/{shot_id}",
                "event": "fail_safe_protect",
                "code": "STAT_UNREADABLE",
                "delete_refused": True, "zero_unlink": True,
                "error": "case-variant sibling present; delete "
                         "refused fail-safe"}]
            return False
        m, mstate, mdetail = self._read_manifest_state(d)
        if m is None:
            if mstate == "unreadable":
                self.last_recovery_errors = [
                    {**mdetail, "event": "fail_safe_protect",
                     "kind": "stat_error"}]
                return False
            if _path_state(d) != "absent":
                # S7 FAIL-SAFE PROTECT: present but strict-invalid
                # manifest -- protect state unknown, refuse delete
                # (nothing touched); recover() quarantines with a
                # structured event, zero unlink.
                self.last_recovery_errors = [{
                    "item": f"captures/{shot_id}",
                    "event": "fail_safe_protect",
                    "kind": "strict_invalid_manifest",
                    "delete_refused": True, "zero_unlink": True,
                    "error": "manifest strict-invalid; delete "
                             "refused fail-safe"}]
                return False
            raise NotFound(f"shot {shot_id} not in captures")
        if m["protect"]:
            return False
        # Commit under the flock with a fresh manifest re-read: if
        # protect committed while this delete was in flight (another
        # process), the re-read sees it and the delete refuses instead
        # of trashing a protected shot (critic S0 HIGH race).
        try:
            with self._locked() as lock_fd:
                self._check_store_dirs()
                if self._scan_error() is not None:
                    return False
                m, mstate, _mdetail = self._read_manifest_state(d)
                if m is None:
                    if mstate == "unreadable":
                        return False
                    if _dir_state(d) != "absent":
                        return False  # present but invalid: fail-safe
                    raise NotFound(f"shot {shot_id} not in captures")
                if m["protect"]:
                    return False
                pre_manifest_sha = _file_sha256_or_none(d / "manifest.json")
                if self._scan_error("trash") is not None:
                    return False  # trash evidence unreadable
                dest = self.root / "trash" / shot_id
                if _path_state(dest) != "absent" \
                        or self._name_taken(self.root / "trash", shot_id):
                    raise Conflict(f"trash/{shot_id} already exists")
                if not self._lock_still_ours(lock_fd) \
                        or _file_sha256_or_none(d / "manifest.json") != pre_manifest_sha:
                    return False
                dir_ino = os.lstat(d).st_ino
                os.replace(d, dest)
                if not self._lock_still_ours(lock_fd):
                    # Lock replaced at the rename (hostile writer): a
                    # protect may have committed under the new inode
                    # before our rename landed. Never trash a shot
                    # whose protect state we can no longer trust:
                    # roll the same inode back to captures/ and
                    # refuse (False); a fresh delete re-reads state
                    # under the current lock.
                    try:
                        if os.lstat(dest).st_ino == dir_ino \
                                and not os.path.lexists(d):
                            os.replace(dest, d)
                            _fsync_dir(self.root / "captures")
                            _fsync_dir(self.root / "trash")
                    except OSError:
                        pass
                    return False
                self.hook("delete_renamed")
                _fsync_dir(self.root / "trash")
                _fsync_dir(self.root / "captures")
        except Conflict as e:
            if e.code == "STORE_BUSY":
                return False  # nested in an in-flight protect/delete
            raise
        self.hook("trash_fsynced")
        return True

    def restore_from_trash(self, shot_id):
        """Undo a delete rename (integrated rollback when the exporter
        half of a two-store delete fails after the store half landed).
        Validates the trash manifest and that captures/ is free, under
        the flock. Returns True iff restored."""
        self._check_id(shot_id)
        self._check_store_dirs()
        src = self.root / "trash" / shot_id
        dest = self.root / "captures" / shot_id
        try:
            with self._locked() as lock_fd:
                self._check_store_dirs()
                if os.path.lexists(dest) \
                        or self._name_taken(self.root / "captures", shot_id):
                    return False
                if self._read_manifest(src) is None:
                    return False
                if not self._lock_still_ours(lock_fd):
                    return False
                os.replace(src, dest)
                _fsync_dir(self.root / "captures")
                _fsync_dir(self.root / "trash")
                return True
        except Conflict:
            return False

    # ---------- ID03 .cube versions ----------
    def _cube_dir(self, cube_id): return self.root / "cubes" / cube_id
    def _pointer(self, cube_id):
        """Validated pointer dict or None (missing OR invalid). Never raises.
        A symlinked cube parent is never read through."""
        if self._cube_dir(cube_id).is_symlink():
            return None
        return _read_json_strict(self._cube_dir(cube_id) / "current.json",
                                 "pointer", {})
    def _quarantine_invalid_pointer(self, cube_id):
        """If a pointer file exists but is invalid, quarantine it (rename only)
        BEFORE any other rename, so import/adopt never orphans a version."""
        p = self._cube_dir(cube_id) / "current.json"
        if (p.exists() or p.is_symlink()) and self._pointer(cube_id) is None:
            dest = self.root / "quarantine" / f"{cube_id}__pointer"
            n = 2
            while dest.exists() or dest.is_symlink():
                dest = self.root / "quarantine" / f"{cube_id}__pointer__{n}"; n += 1
            os.replace(p, dest)
            _fsync_dir(self.root / "quarantine"); _fsync_dir(p.parent)
            return dest
        return None
    def _set_pointer_locked(self, cube_id, current, lock_fd=None):
        """Pointer swap; caller holds the flock. `previous` is always
        recomputed from the pointer on disk at swap time, never taken
        from a stale caller read -- parallel imports therefore chain
        (current=new, previous=whoever committed last) instead of
        orphaning a version from the rollback chain."""
        self._check_cube_parent(cube_id)
        d = self._cube_dir(cube_id)
        if not os.path.lexists(d):
            d.mkdir(parents=True)
            self._check_cube_parent(cube_id)
        self._quarantine_invalid_pointer(cube_id)
        pre_ptr_sha = _file_sha256_or_none(d / "current.json")
        prev = self._pointer(cube_id)
        previous = prev["current"] if prev and prev["current"] != current \
            else (prev["previous"] if prev else None)
        data = json.dumps({"current": current, "previous": previous},
                          sort_keys=True, allow_nan=False).encode()
        self._tmp_replace(d, "current.json", data, "cube_pointer_tmp_written",
                          lock_fd=lock_fd, expected_sha256=pre_ptr_sha)
        self.hook("cube_pointer_replaced")

    def _set_pointer(self, cube_id, current, previous=None):
        self._check_id(cube_id); self._check_id(current)
        if previous is not None:
            self._check_id(previous)  # validated, but recomputed under lock
        with self._locked() as lock_fd:
            self._set_pointer_locked(cube_id, current, lock_fd=lock_fd)
    def _read_cube_manifest(self, cube_id, version):
        """Validated cube manifest (identity+hash) or None. Never raises."""
        try:
            if self._cube_dir(cube_id).is_symlink() \
                    or (self._cube_dir(cube_id) / "versions").is_symlink():
                return None
            vdir = self._cube_dir(cube_id) / "versions" / version
            if vdir.is_symlink() or not vdir.is_dir():
                return None
            m = _read_json_strict(vdir / "manifest.json", "cube",
                                  {"cube_id": cube_id, "version": version})
            if m is None:
                return None
            prof = vdir / "profile.cube"
            if prof.is_symlink() or not prof.is_file():
                return None
            if m["sha256"] != _sha_file(prof):
                return None
            return m
        except Exception:
            return None

    def import_cube(self, cube_id, version, data, meta=None):
        self._check_id(cube_id); self._check_id(version)
        self._check_store_dirs()
        if self._cube_dir(cube_id).is_symlink():
            raise Conflict(f"cube {cube_id} dir is a symlink; refusing",
                           code="STORE_DIR_SYMLINK")
        if not isinstance(data, (bytes, bytearray, memoryview)) or not bytes(data):
            raise Conflict("empty/invalid cube")
        data = bytes(data)
        if meta is None:
            meta = {}
        if type(meta) is not dict:
            raise Conflict("meta must be a dict")
        manifest = {"cube_id": cube_id, "version": version,
                    "sha256": _sha(data), "meta": meta}
        manifest_bytes = _manifest_bytes(manifest)  # R02/R03: before staging
        # Validate pointer/identity BEFORE staging or any rename.
        if self._name_taken(self.root / "cubes", cube_id) and \
                not (self._cube_dir(cube_id).is_dir()
                     and not self._cube_dir(cube_id).is_symlink()):
            raise Conflict(f"cube {cube_id} name collision")
        versions_dir = self._cube_dir(cube_id) / "versions"
        # R31: versions must be a real directory (or absent) BEFORE staging,
        # so a planted file/symlink is an explicit Conflict with nothing
        # written, no version burned, and the planted entry untouched.
        if (versions_dir.exists() or versions_dir.is_symlink()) and \
                not (versions_dir.is_dir() and not versions_dir.is_symlink()):
            raise Conflict(f"cube {cube_id} versions is not a directory; "
                           "refusing import, nothing written",
                           code="VERSIONS_NOT_DIR",
                           detail={"cube_id": cube_id, "version": version})
        vdir = versions_dir / version
        stage_name = f"{cube_id}__{version}"
        stage = self.root / "staging_cubes" / stage_name
        if vdir.exists() or vdir.is_symlink() \
                or (versions_dir.is_dir() and not versions_dir.is_symlink()
                    and self._name_taken(versions_dir, version)) \
                or stage.exists() or stage.is_symlink():
            raise Conflict(f"cube {cube_id} version {version} already exists; no overwrite",
                           code="VERSION_APPEARED",
                           detail={"cube_id": cube_id, "version": version})
        # NOTE: quarantine presence deliberately does NOT burn a version:
        # quarantined staging is uncommitted by definition, so after
        # recover() + removal of a planted versions entry the same
        # cube/version retry must succeed (critic G1c).
        prev = self._pointer(cube_id)
        try:
            stage.mkdir()
        except FileExistsError as e:
            raise Conflict(f"cube {cube_id} version {version} appeared concurrently",
                           code="VERSION_APPEARED") from e
        self.hook("cube_staging_created")
        _write_fsync_excl(stage / "profile.cube", data)
        self.hook("cube_writing")
        _write_fsync_excl(stage / "manifest.json", manifest_bytes)
        self.hook("cube_manifest_fsynced")
        _fsync_dir(stage); _fsync_dir(self.root / "staging_cubes")
        def fail_no_burn(message, code):
            # Zero-unlink atomic failure: staged bytes are renamed (never
            # unlinked) to a unique quarantine name that cannot burn the
            # version; pointer has not been touched yet.
            dest = self._quarantine_unique(stage, f"{stage_name}__failed")
            raise Conflict(message, code=code,
                           detail={"cube_id": cube_id, "version": version,
                                   "quarantined_to": dest.name})
        # Version commit under the flock with revalidation; the pointer
        # swap is a separate locked step that recomputes `previous`
        # from disk, so parallel imports cannot lost-update it.
        try:
            with self._locked() as lock_fd:
                if self._cube_dir(cube_id).is_symlink() \
                        or (os.path.lexists(versions_dir)
                            and (versions_dir.is_symlink()
                                 or not versions_dir.is_dir())):
                    fail_no_burn(f"cube {cube_id} versions is not a real directory; "
                                 "staged bytes quarantined, version not burned",
                                 "VERSIONS_NOT_DIR")
                try:
                    versions_dir.mkdir(parents=True, exist_ok=True)
                except (FileExistsError, NotADirectoryError):
                    fail_no_burn(f"cube {cube_id} versions is not a directory; "
                                 "staged bytes quarantined, version not burned",
                                 "VERSIONS_NOT_DIR")
                if versions_dir.is_symlink() or not versions_dir.is_dir() \
                        or self._cube_dir(cube_id).is_symlink():
                    fail_no_burn(f"cube {cube_id} versions is not a real directory; "
                                 "staged bytes quarantined, version not burned",
                                 "VERSIONS_NOT_DIR")
                if vdir.exists() or vdir.is_symlink() \
                        or self._name_taken(versions_dir, version):
                    fail_no_burn(f"cube {cube_id} version {version} appeared concurrently",
                                 "VERSION_APPEARED")
                try:
                    _assert_lock_held(self.root / ".store.lock", lock_fd)
                except LockLostError:
                    try:
                        if os.path.lexists(stage):
                            self._quarantine_unique(
                                stage, f"{stage_name}__locklost")
                    except Exception:
                        pass
                    raise
                os.replace(stage, vdir)
                self.hook("cube_renamed")
                _fsync_dir(versions_dir); _fsync_dir(self.root / "staging_cubes")
        except Conflict as e:
            if e.code in ("STORE_LOCK_TIMEOUT", "STORE_BUSY") \
                    and os.path.lexists(stage):
                try:
                    self._quarantine_unique(stage, f"{stage_name}__lockfailed")
                except Exception:
                    pass
            raise
        # Only now, after the version is committed, swap the pointer
        # (invalid pointer quarantined inside, preserving its bytes).
        prev = self._pointer(cube_id)
        self._set_pointer(cube_id, version,
                          prev["current"] if prev else None)
        return dict(manifest)

    def current_cube(self, cube_id):
        self._check_id(cube_id)
        self._check_cube_parent(cube_id)
        p = self._pointer(cube_id)
        if p is None:
            raise NotFound(f"no valid cube pointer for {cube_id}")
        vdir = self._cube_dir(cube_id) / "versions" / p["current"]
        if not vdir.is_dir() or vdir.is_symlink():
            raise NotFound(f"cube {cube_id} current version missing")
        m = self._read_cube_manifest(cube_id, p["current"])
        if m is None:
            raise Conflict(f"cube {cube_id} current manifest/hash invalid")
        return m

    def rollback_cube(self, cube_id):
        self._check_id(cube_id)
        self._check_cube_parent(cube_id)
        with self._locked() as lock_fd:
            p = self._pointer(cube_id)
            if p is None or p["previous"] is None:
                raise NotFound(f"cube {cube_id} has no previous version")
            # Validate target BEFORE swapping the pointer.
            m = self._read_cube_manifest(cube_id, p["previous"])
            if m is None:
                raise Conflict(f"cube {cube_id} previous version invalid; pointer unchanged")
            self._set_pointer_locked(cube_id, p["previous"], lock_fd=lock_fd)
            return m

    def adopt_cube_version(self, cube_id, version):
        """Explicitly adopt an existing (e.g. cut-orphaned) version as current.
        Validates identity+hash and pointer BEFORE any rename."""
        self._check_id(cube_id); self._check_id(version)
        self._check_cube_parent(cube_id)  # symlinked parent: refuse
        m = self._read_cube_manifest(cube_id, version)
        if m is None:
            raise NotFound(f"cube {cube_id} version {version} missing/invalid; not adopted")
        with self._locked() as lock_fd:
            self._check_cube_parent(cube_id)
            m = self._read_cube_manifest(cube_id, version)
            if m is None:
                raise NotFound(f"cube {cube_id} version {version} missing/invalid; not adopted")
            prev = self._pointer(cube_id)
            if prev is not None and prev["current"] == version:
                return m  # already current: idempotent, no pointer rewrite
            self._set_pointer_locked(cube_id, version, lock_fd=lock_fd)
            return m
