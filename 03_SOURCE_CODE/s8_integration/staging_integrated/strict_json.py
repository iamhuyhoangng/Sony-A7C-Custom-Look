"""VM_STAGING_UNMERGED (S7 rearchitecture): the ONE strict JSON parser.

SIMULATOR_CONTRACT_PENDING_BODY_VERIFY; 0/18 body-verified; REAL CAMERA
NO-GO; isp_sync_gate=0. VM only.

Every on-disk JSON read in staging (exporter index, exporter meta,
ShotStore manifest/cube/pointer) goes through this module. There is no
salvage/best-effort parse anywhere: a document either strict-parses or
the caller treats it as invalid and fails safe (protect / quarantine
event, zero unlink). Rules, all depths:

- duplicate object keys rejected (object_pairs_hook, every object);
- NaN / Infinity / -Infinity constants rejected (parse_constant);
- float overflow (1e999 -> inf) and non-finite floats rejected;
- int overflow rejected: more than 19 digits or abs > 10^19-1 is not a
  staging JSON int (epoch/next_seq/schema ints all live far below;
  user-record ints above the cap are refused at write time too, so a
  written record always reads back -- see capture_candidate
  _validate_record / shot_store _validate_meta, aligned to this cap);
- bool is never an int (schema layer checks exact types; the parser
  keeps bool distinct from int, unlike a salvage ``== 1`` check);
- file size bound enforced by lstat BEFORE reading, bounded
  O_NOFOLLOW read, structural prescan (depth/token caps) before parse;
- UTF-8 strict, lone surrogates in strings rejected by schema layer.
"""
from __future__ import annotations

import errno
import json
import math
import os
import re
import stat
from pathlib import Path

MAX_JSON_INT = 10 ** 19 - 1  # 19-digit cap; epoch MAX=10^18 schema-sanitised above it
_MAX_INT_DIGITS = 19

_JSON_TOKEN = re.compile(
    rb'"(?>[^"\\]+|\\.)*"|[{\[\]}]|[^\s,\]}:{\[\]"]+')


class StrictJsonError(ValueError):
    """Structured strict-parse failure (never a salvage guess)."""

    code = "STRICT_JSON_INVALID"

    def __init__(self, message, *, reason="invalid", errno_value=None):
        super().__init__(message)
        self.reason = reason
        # S8-A: OSError errno for reason="unreadable" (stat_error);
        # only ENOENT/ENOTDIR are reason="missing" (proven absent).
        self.errno = errno_value

    def to_dict(self):
        return {"error": "StrictJsonError", "code": self.code,
                "reason": self.reason, "errno": self.errno,
                "message": str(self)}


def _no_dupes(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise StrictJsonError(f"duplicate key {k!r}",
                                  reason="duplicate_key")
        obj[k] = v
    return obj


def _reject_constant(x):
    raise StrictJsonError(f"non-JSON constant {x}", reason="constant")


def _strict_float(x):
    v = float(x)
    if not math.isfinite(v):
        raise StrictJsonError(f"non-finite/overflow float {x}",
                              reason="float_overflow")
    return v


def _strict_int(x):
    digits = x[1:] if x[:1] in "+-" else x
    if len(digits) > _MAX_INT_DIGITS:
        raise StrictJsonError(f"int overflow ({len(digits)} digits)",
                              reason="int_overflow")
    v = int(x)
    if abs(v) > MAX_JSON_INT:
        raise StrictJsonError(f"int overflow {x}", reason="int_overflow")
    return v


def prescan(raw: bytes, *, max_depth: int, max_tokens: int) -> bool:
    """Structural cap scan before parse: depth/token caps, early stop,
    no object graph built. Cap check only; parse remains validator."""
    depth = 0
    tokens = 0
    for m in _JSON_TOKEN.finditer(raw):
        tok = m.group()
        tokens += 1
        if tokens > max_tokens:
            return False
        if tok == b"{" or tok == b"[":
            depth += 1
            if depth > max_depth:
                return False
        elif tok == b"}" or tok == b"]":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def parse_strict_json_bytes(raw: bytes, *, max_bytes: int,
                            max_depth: int = 66,
                            max_tokens: int = 1_000_000):
    """Strict-parse ``raw`` or raise StrictJsonError. Size bound first."""
    if type(raw) is not bytes:
        raise StrictJsonError("raw must be bytes", reason="type")
    if not (0 < len(raw) <= max_bytes):
        raise StrictJsonError(
            f"size {len(raw)} outside 1..{max_bytes}", reason="size")
    if not prescan(raw, max_depth=max_depth, max_tokens=max_tokens):
        raise StrictJsonError("structural caps exceeded",
                              reason="structure")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise StrictJsonError(f"not UTF-8: {e}", reason="utf8") from e
    try:
        return json.loads(text, object_pairs_hook=_no_dupes,
                          parse_constant=_reject_constant,
                          parse_float=_strict_float,
                          parse_int=_strict_int)
    except StrictJsonError:
        raise
    except Exception as e:
        raise StrictJsonError(f"unparseable: {e}",
                              reason="syntax") from e


def read_strict_json_file(path, *, max_bytes: int,
                          max_depth: int = 66,
                          max_tokens: int = 1_000_000):
    """lstat size/type bound BEFORE reading, bounded O_NOFOLLOW read,
    then parse_strict_json_bytes. Raises StrictJsonError (reason
    missing/not_regular/size/structure/duplicate_key/...) -- callers
    decide fail-safe handling; nothing is salvaged here."""
    p = Path(path)
    try:
        st = os.lstat(p)
    except OSError as e:
        # S8-A: only errno ENOENT/ENOTDIR prove absence (patch:
        # errno-only, exception type alone never proves it);
        # EACCES/EPERM/EIO/ELOOP/... are unreadable, never "missing".
        if e.errno in (errno.ENOENT, errno.ENOTDIR):
            raise StrictJsonError(f"{p.name} missing",
                                  reason="missing",
                                  errno_value=e.errno) from e
        raise StrictJsonError(f"{p.name} unreadable: {e}",
                              reason="unreadable",
                              errno_value=e.errno) from e
    if not stat.S_ISREG(st.st_mode):
        raise StrictJsonError(f"{p.name} is not a regular file",
                              reason="not_regular")
    if not (0 < st.st_size <= max_bytes):
        raise StrictJsonError(
            f"{p.name} size {st.st_size} outside 1..{max_bytes}",
            reason="size")
    # S7 small patch (Critic MED-4): lstat->open races (regular file
    # swapped to symlink => ELOOP under O_NOFOLLOW, permission
    # change, FIFO swap) must surface as structured StrictJsonError
    # so callers converge fail-safe, never as a raw OSError crashing
    # recovery. O_NONBLOCK so a FIFO swap cannot block the open;
    # fstat re-checks regular/size on the opened fd itself.
    try:
        fd = os.open(p, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                     | getattr(os, "O_NONBLOCK", 0))
    except OSError as e:
        raise StrictJsonError(f"{p.name} unreadable: {e}",
                              reason="unreadable",
                              errno_value=e.errno) from e
    try:
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode):
            raise StrictJsonError(f"{p.name} is not a regular file",
                                  reason="not_regular")
        if not (0 < fst.st_size <= max_bytes):
            raise StrictJsonError(
                f"{p.name} size {fst.st_size} outside 1..{max_bytes}",
                reason="size")
        chunks = []
        remaining = max_bytes + 1
        while remaining > 0:
            chunk = os.read(fd, min(1 << 20, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        raw = b"".join(chunks)
    except StrictJsonError:
        raise
    except OSError as e:
        raise StrictJsonError(f"{p.name} unreadable: {e}",
                              reason="unreadable",
                              errno_value=e.errno) from e
    finally:
        os.close(fd)
    if len(raw) != st.st_size:
        # Grew/shrank under us: do not parse a torn document.
        raise StrictJsonError(f"{p.name} changed size during read",
                              reason="torn_read")
    return parse_strict_json_bytes(raw, max_bytes=max_bytes,
                                   max_depth=max_depth,
                                   max_tokens=max_tokens)


MAX_EPOCH = 10 ** 18


def epoch_valid(value, max_epoch: int = MAX_EPOCH) -> bool:
    """Epoch is an exact int (never bool/str/float) in 0..MAX."""
    return type(value) is int and 0 <= value <= max_epoch


def sanitize_epoch(value, max_epoch: int = MAX_EPOCH) -> int:
    """Invalid epoch -> 0, never raises, never wraps a valid epoch.
    Protect evidence is carried by the protect flag / location, not
    by the epoch, so sanitising cannot unprotect a shot."""
    return value if epoch_valid(value, max_epoch) else 0
