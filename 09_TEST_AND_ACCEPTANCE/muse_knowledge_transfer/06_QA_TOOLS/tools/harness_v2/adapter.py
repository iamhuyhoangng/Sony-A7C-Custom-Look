"""Black-box adapter contract for HOANG A7C independent product QA (Dec 29),
hardened harness_v2.

Transports (identical semantics):
1. Python: any object implementing :class:`ProductAdapter` (duck-typed;
   every method returns a JSON-serialisable ``dict``).
2. CLI/JSON-lines: a subprocess reading one JSON object per line on stdin,
   ``{"method": <name>, "params": {...}}``, and writing exactly one JSON
   object per line on stdout. Strict JSON only: ``NaN``/``Infinity``
   tokens, non-object responses, a non-bool ``ok`` or an unknown
   ``error_code`` are contract violations and raise TransportError.
   :class:`CliAdapter` enforces a real per-call timeout (the v1 client
   accepted ``timeout_s`` but blocked forever on readline), detects
   process crash/EOF, and kills the child on timeout.

Return convention (fail-closed): success ``{"ok": True, ...}``; failure
``{"ok": False, "error_code": <code>, "message": <str>, ...}``. Product
errors are returned, never raised across the transport. On any failure
the session state must be unchanged unless CONTRACT.md says otherwise.

:class:`ValidatingAdapter` wraps any adapter (the runner applies it to
every adapter under test) and, on every call, checks required fields,
field types, hello capabilities, state/snapshot digest consistency,
render output-hash consistency, and -- for state-changing successes --
that the side effect actually happened by re-reading state. An adapter
that returns ok without executing, returns canned/fixed data, or omits
required fields therefore fails instead of passing vacuously.

No candidate/product code. See CONTRACT.md. Stdlib only.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import select
import subprocess
import sys
import threading
import time
from typing import Any, Protocol, runtime_checkable

from .checks import CheckFailure, check, require_fields

CONTRACT_VERSION = "1.0.0"
REQUIRED_GRID_SIZES = (17, 32, 33, 65)
MIN_GRID, MAX_GRID = 2, 65

REQUIRED_CAPABILITIES = (
    "lut_import", "two_phase_import", "rollback", "snapshot",
    "processing_jobs", "render_liveview_jpeg", "state_recovery",
    "resource_stats",
)
REQUIRED_METHODS = (
    "hello", "create_session", "close_session", "get_state", "import_lut",
    "begin_import", "write_chunk", "commit_import", "abort_import",
    "switch_look", "rollback_look", "capture_snapshot",
    "begin_processing", "finish_processing", "render",
    "validate_metadata", "export_state", "restore_state",
    "resource_stats",
)

# Error codes (closed set for this contract version; see CONTRACT.md).
ERR = {
    "MALFORMED_LUT", "NON_FINITE_VALUE", "VALUE_OUT_OF_RANGE",
    "GRID_SIZE_UNSUPPORTED", "GRID_MISMATCH", "HASH_MISMATCH",
    "SOURCE_MUTATED_DURING_READ", "PARTIAL_FILE", "IMPORT_OUT_OF_RANGE",
    "UNKNOWN_SESSION", "UNKNOWN_LOOK", "UNKNOWN_JOB", "UNKNOWN_IMPORT",
    "LOOK_ID_CONFLICT", "NO_PREVIOUS_LOOK", "WRONG_IMAGE",
    "METADATA_MISMATCH", "STATE_CORRUPT", "INVALID_REQUEST",
}


class TransportError(RuntimeError):
    """CLI transport / wire-contract failure (malformed JSON, bad shape)."""


class TransportTimeout(TransportError):
    """Adapter subprocess did not answer within timeout_s; it was killed."""


class TransportCrash(TransportError):
    """Adapter subprocess exited / closed stdout mid-call."""


def canonical_digest(obj: Any) -> str:
    """SHA-256 of canonical strict JSON (sorted keys, no NaN/Inf)."""
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def output_pixels_sha256(pixels: list) -> str:
    """Contract v2: render output_sha256 is the SHA-256 of the canonical
    JSON encoding of the output pixel list (separators (",", ":"))."""
    return hashlib.sha256(
        json.dumps(pixels, separators=(",", ":"), allow_nan=False)
        .encode("utf-8")).hexdigest()


@runtime_checkable
class ProductAdapter(Protocol):
    """Documented Python protocol. All methods return dicts (see above).

    Session/state model: a session has an active Look (``look_id``,
    ``lut_sha256``, ``grid_size``), a monotonic ``generation`` bumped by every
    successful import/switch/rollback/restore, a history stack for rollback,
    and ``expected_metadata`` fixed at creation. ``state_digest`` is the
    canonical digest of {look_id, lut_sha256, grid_size, generation}.
    """

    def hello(self) -> dict:
        """-> {ok, contract_version, adapter_name, adapter_version,
        candidate_id (str|null), capabilities: [str]}"""
        ...

    def create_session(self, expected_metadata: dict) -> dict:
        """-> {ok, session_id, state...}. Starts on builtin look, gen 0."""
        ...

    def close_session(self, session_id: str) -> dict:
        """-> {ok}. Unknown session -> UNKNOWN_SESSION."""
        ...

    def get_state(self, session_id: str) -> dict:
        """-> {ok, session_id, look_id, lut_sha256, grid_size, generation,
        state_digest, expected_metadata, known_look_ids}"""
        ...

    def import_lut(self, session_id: str, look_id: str, data_b64: str,
                   declared_sha256: str, declared_grid: int) -> dict:
        """Single-shot .cube import; registers + activates ``look_id``.
        -> {ok, look_id, lut_sha256, grid_size, generation, state_digest}
        or a failure dict with state unchanged."""
        ...

    def begin_import(self, session_id: str, look_id: str,
                     declared_sha256: str, declared_grid: int,
                     total_bytes: int) -> dict:
        """Start two-phase import -> {ok, import_id}. No state change."""
        ...

    def write_chunk(self, session_id: str, import_id: str, offset: int,
                    data_b64: str) -> dict:
        """Write bytes at offset. Rewriting an offset with *different* bytes
        poisons the import (SOURCE_MUTATED_DURING_READ at commit); rewriting
        identical bytes is idempotent. No state change."""
        ...

    def commit_import(self, session_id: str, import_id: str) -> dict:
        """Validate + activate staged import, or fail with state unchanged.
        The import handle is consumed either way."""
        ...

    def abort_import(self, session_id: str, import_id: str) -> dict:
        """Discard a staged import. No state change."""
        ...

    def switch_look(self, session_id: str, look_id: str) -> dict:
        """Activate a previously imported look (or the builtin look).
        Unknown -> UNKNOWN_LOOK, state unchanged."""
        ...

    def rollback_look(self, session_id: str) -> dict:
        """Pop history: A->B->C rolls back to B, then A, then
        NO_PREVIOUS_LOOK (state unchanged)."""
        ...

    def capture_snapshot(self, session_id: str, image_id: str) -> dict:
        """Atomically capture {snapshot_id, session_id, image_id, look_id,
        lut_sha256, grid_size, generation, metadata, snapshot_digest};
        every field from the same generation."""
        ...

    def begin_processing(self, session_id: str, image_id: str,
                         image_sha256: str, metadata: dict) -> dict:
        """-> {ok, job_id, snapshot}. Snapshot is frozen for the job even if
        the Look is switched while processing."""
        ...

    def finish_processing(self, session_id: str, job_id: str,
                          image_id: str, image_sha256: str) -> dict:
        """-> {ok, job_id, snapshot} with the begin-time snapshot.
        Wrong image -> WRONG_IMAGE and the job is NOT consumed.
        Job from another session -> UNKNOWN_JOB."""
        ...

    def render(self, session_id: str, surface: str, image_id: str,
               pixels: list, metadata: dict) -> dict:
        """Offline render of small RGB pixel list [[r,g,b],...] (0-255).
        surface is "liveview" or "jpeg". -> {ok, surface, pixels,
        output_sha256, snapshot}. Same snapshot+input on both surfaces must
        give identical output (LiveView/JPEG sync)."""
        ...

    def validate_metadata(self, session_id: str, metadata: dict) -> dict:
        """Compare metadata {camera_model, firmware, color_space, bit_depth,
        look_id, lut_sha256} against expected + active state. Any mismatch
        -> METADATA_MISMATCH with ``mismatched_fields``; state unchanged."""
        ...

    def export_state(self, session_id: str) -> dict:
        """-> {ok, state_blob_b64, state_digest}. Opaque to the harness."""
        ...

    def restore_state(self, session_id: str, state_blob_b64: str) -> dict:
        """Restore an exported state into a session (recovery). Corrupt or
        truncated blob -> STATE_CORRUPT, current state unchanged."""
        ...

    def resource_stats(self, session_id: str | None = None) -> dict:
        """-> {ok, allocated_bytes, open_handles, sessions}. With no
        session_id: global totals. Used for RAM/handle cycle checks; a real
        candidate adapter must back this with real allocator/RSS sampling."""
        ...


def _reject_constant(token: str) -> Any:
    raise ValueError(f"non-strict JSON token in adapter response: {token}")


def validate_wire_response(method: str, resp: Any, raw: str = "") -> dict:
    """Shared wire-shape validation for both transports."""
    if not isinstance(resp, dict):
        raise TransportError(
            f"contract violation: {method} response is not a JSON object: "
            f"{raw[:300]!r}")
    if type(resp.get("ok")) is not bool:
        raise TransportError(
            f"contract violation: {method} response 'ok' is not a bool: "
            f"{raw[:300]!r} {resp!r:.300}")
    if not resp["ok"]:
        if resp.get("error_code") not in ERR:
            raise TransportError(
                f"contract violation: {method} unknown/missing error_code "
                f"in {resp!r:.300}")
        if not isinstance(resp.get("message"), str):
            raise TransportError(
                f"contract violation: {method} failure without string "
                f"'message' in {resp!r:.300}")
    return resp


class CliAdapter:
    """Client for a CLI/JSON-lines adapter subprocess.

    ``command`` is an argv list, e.g.
    ``[sys.executable, "-m", "harness_v2.reference_mock"]`` with ``cwd``
    set to the QA root. Transport errors raise TransportError subclasses;
    product errors return dicts. ``timeout_s`` is enforced per call: on
    timeout the child is killed and TransportTimeout is raised -- a hung
    candidate can never hang or pass the harness.
    """

    def __init__(self, command: list[str], cwd: str | None = None,
                 timeout_s: float = 60.0) -> None:
        if timeout_s <= 0:
            raise ValueError("timeout_s must be > 0")
        self._proc = subprocess.Popen(
            command, cwd=cwd, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self._timeout_s = float(timeout_s)
        self._buf = b""
        self._stderr_tail: list[bytes] = []
        self._stderr_thread = threading.Thread(
            target=self._drain_stderr, daemon=True)
        self._stderr_thread.start()

    def _drain_stderr(self) -> None:
        try:
            while True:
                chunk = os.read(self._proc.stderr.fileno(), 4096)
                if not chunk:
                    return
                self._stderr_tail.append(chunk)
                del self._stderr_tail[:-4]  # keep last ~16 KiB
        except OSError:
            return

    def _stderr_text(self) -> str:
        return b"".join(self._stderr_tail).decode("utf-8", "replace")[-500:]

    def _readline(self, method: str) -> bytes:
        deadline = time.monotonic() + self._timeout_s
        fd = self._proc.stdout.fileno()
        while b"\n" not in self._buf:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self._kill()
                raise TransportTimeout(
                    f"adapter timed out after {self._timeout_s}s on "
                    f"{method} (child killed); stderr: {self._stderr_text()}")
            ready, _, _ = select.select([fd], [], [], remaining)
            if not ready:
                continue
            chunk = os.read(fd, 65536)
            if not chunk:  # EOF: crash / closed stdout
                rc = self._proc.poll()
                raise TransportCrash(
                    f"adapter closed stdout on {method} "
                    f"(exit={rc}); stderr: {self._stderr_text()}")
            self._buf += chunk
        line, self._buf = self._buf.split(b"\n", 1)
        return line

    def _kill(self) -> None:
        try:
            if self._proc.poll() is None:
                self._proc.kill()
                self._proc.wait(timeout=5)
        except Exception:
            pass

    def _call(self, method: str, **params: Any) -> dict:
        if self._proc.poll() is not None:
            raise TransportCrash(
                f"adapter process already exited ({self._proc.returncode}) "
                f"before {method}; stderr: {self._stderr_text()}")
        line = json.dumps({"method": method, "params": params},
                          allow_nan=False)
        try:
            self._proc.stdin.write((line + "\n").encode("utf-8"))
            self._proc.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            raise TransportCrash(
                f"adapter stdin closed on {method}: {exc}; "
                f"stderr: {self._stderr_text()}") from exc
        raw_bytes = self._readline(method)
        try:
            raw = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise TransportError(
                f"contract violation: {method} response is not UTF-8") from exc
        if not raw.strip():
            raise TransportError(
                f"contract violation: {method} returned an empty line")
        try:
            resp = json.loads(raw, parse_constant=_reject_constant)
        except ValueError as exc:
            raise TransportError(
                f"contract violation: malformed JSON from adapter on "
                f"{method}: {exc}: {raw[:300]!r}") from exc
        return validate_wire_response(method, resp, raw)

    def close(self) -> None:
        if self._proc.poll() is None:
            try:
                self._proc.stdin.close()
                self._proc.wait(timeout=5)
            except Exception:
                self._kill()

    # Protocol surface (thin forwards) -------------------------------------
    def hello(self) -> dict: return self._call("hello")
    def create_session(self, expected_metadata: dict) -> dict:
        return self._call("create_session", expected_metadata=expected_metadata)
    def close_session(self, session_id: str) -> dict:
        return self._call("close_session", session_id=session_id)
    def get_state(self, session_id: str) -> dict:
        return self._call("get_state", session_id=session_id)
    def import_lut(self, session_id: str, look_id: str, data_b64: str,
                   declared_sha256: str, declared_grid: int) -> dict:
        return self._call("import_lut", session_id=session_id, look_id=look_id,
                          data_b64=data_b64, declared_sha256=declared_sha256,
                          declared_grid=declared_grid)
    def begin_import(self, session_id: str, look_id: str,
                     declared_sha256: str, declared_grid: int,
                     total_bytes: int) -> dict:
        return self._call("begin_import", session_id=session_id, look_id=look_id,
                          declared_sha256=declared_sha256,
                          declared_grid=declared_grid, total_bytes=total_bytes)
    def write_chunk(self, session_id: str, import_id: str, offset: int,
                    data_b64: str) -> dict:
        return self._call("write_chunk", session_id=session_id,
                          import_id=import_id, offset=offset, data_b64=data_b64)
    def commit_import(self, session_id: str, import_id: str) -> dict:
        return self._call("commit_import", session_id=session_id,
                          import_id=import_id)
    def abort_import(self, session_id: str, import_id: str) -> dict:
        return self._call("abort_import", session_id=session_id,
                          import_id=import_id)
    def switch_look(self, session_id: str, look_id: str) -> dict:
        return self._call("switch_look", session_id=session_id, look_id=look_id)
    def rollback_look(self, session_id: str) -> dict:
        return self._call("rollback_look", session_id=session_id)
    def capture_snapshot(self, session_id: str, image_id: str) -> dict:
        return self._call("capture_snapshot", session_id=session_id,
                          image_id=image_id)
    def begin_processing(self, session_id: str, image_id: str,
                         image_sha256: str, metadata: dict) -> dict:
        return self._call("begin_processing", session_id=session_id,
                          image_id=image_id, image_sha256=image_sha256,
                          metadata=metadata)
    def finish_processing(self, session_id: str, job_id: str, image_id: str,
                          image_sha256: str) -> dict:
        return self._call("finish_processing", session_id=session_id,
                          job_id=job_id, image_id=image_id,
                          image_sha256=image_sha256)
    def render(self, session_id: str, surface: str, image_id: str,
               pixels: list, metadata: dict) -> dict:
        return self._call("render", session_id=session_id, surface=surface,
                          image_id=image_id, pixels=pixels, metadata=metadata)
    def validate_metadata(self, session_id: str, metadata: dict) -> dict:
        return self._call("validate_metadata", session_id=session_id,
                          metadata=metadata)
    def export_state(self, session_id: str) -> dict:
        return self._call("export_state", session_id=session_id)
    def restore_state(self, session_id: str, state_blob_b64: str) -> dict:
        return self._call("restore_state", session_id=session_id,
                          state_blob_b64=state_blob_b64)
    def resource_stats(self, session_id: str | None = None) -> dict:
        return self._call("resource_stats", session_id=session_id)


def mock_cli_command() -> list[str]:
    """Argv for the harness-validation reference mock CLI (NOT a candidate)."""
    return [sys.executable, "-m", "harness_v2.reference_mock"]


# -- validating proxy -------------------------------------------------------

_STATE_FIELDS = ("session_id", "look_id", "lut_sha256", "grid_size",
                 "generation", "state_digest", "expected_metadata",
                 "known_look_ids")
_SNAPSHOT_FIELDS = ("snapshot_id", "snapshot_digest", "session_id",
                    "image_id", "look_id", "lut_sha256", "grid_size",
                    "generation", "metadata")
_SUCCESS_FIELDS = {
    "hello": ("contract_version", "adapter_name", "adapter_version",
              "candidate_id", "capabilities"),
    "create_session": _STATE_FIELDS,
    "close_session": (),
    "get_state": _STATE_FIELDS,
    "import_lut": ("look_id", "lut_sha256", "grid_size", "generation",
                   "state_digest"),
    "begin_import": ("import_id",),
    "write_chunk": ("import_id",),
    "commit_import": ("look_id", "lut_sha256", "grid_size", "generation",
                      "state_digest"),
    "abort_import": (),
    "switch_look": _STATE_FIELDS,
    "rollback_look": _STATE_FIELDS,
    "capture_snapshot": ("snapshot",),
    "begin_processing": ("job_id", "snapshot"),
    "finish_processing": ("job_id", "snapshot"),
    "render": ("surface", "pixels", "output_sha256", "snapshot"),
    "validate_metadata": (),
    "export_state": ("state_blob_b64", "state_digest"),
    "restore_state": _STATE_FIELDS,
    "resource_stats": ("allocated_bytes", "open_handles", "sessions"),
}
# Successful calls whose claimed state must match a fresh get_state.
_STATE_CHANGING = {"import_lut", "commit_import", "switch_look",
                   "rollback_look", "restore_state"}


def _is_hex64(v) -> bool:
    return (isinstance(v, str) and len(v) == 64
            and all(c in "0123456789abcdef" for c in v))


def _check_state_shape(resp: dict, where: str) -> None:
    check(isinstance(resp["look_id"], str) and resp["look_id"], f"{where}: {resp}")
    check(resp["lut_sha256"] is None or _is_hex64(resp["lut_sha256"]),
          f"{where}: bad lut_sha256 {resp}")
    check(resp["grid_size"] is None
          or (type(resp["grid_size"]) is int
              and MIN_GRID <= resp["grid_size"] <= MAX_GRID),
          f"{where}: bad grid_size {resp}")
    check(type(resp["generation"]) is int and resp["generation"] >= 0,
          f"{where}: bad generation {resp}")
    check(_is_hex64(resp["state_digest"]), f"{where}: bad state_digest {resp}")
    recomputed = canonical_digest({
        "look_id": resp["look_id"], "lut_sha256": resp["lut_sha256"],
        "grid_size": resp["grid_size"], "generation": resp["generation"]})
    check(resp["state_digest"] == recomputed,
          f"{where}: state_digest inconsistent with reported fields {resp}")


def _check_snapshot(snap, where: str) -> dict:
    require_fields(snap, _SNAPSHOT_FIELDS, where + ".snapshot")
    check(isinstance(snap["snapshot_id"], str) and snap["snapshot_id"],
          f"{where}: bad snapshot_id {snap}")
    check(_is_hex64(snap["snapshot_digest"]),
          f"{where}: bad snapshot_digest {snap}")
    check(type(snap["generation"]) is int and snap["generation"] >= 0,
          f"{where}: bad snapshot generation {snap}")
    check(isinstance(snap["metadata"], dict), f"{where}: bad metadata {snap}")
    return snap


class ValidatingAdapter:
    """Fail-closed wrapper applied by the runner to every adapter.

    Checks, per call: required methods exist (preflight), wire shape,
    required success/failure fields, hello contract/capabilities, state
    and snapshot internal consistency, render pixel/hash consistency,
    import hash/grid echoing the actual input bytes (fixed-fixture
    returns fail), and side effects of state-changing successes by
    re-reading get_state (ok-without-executing fails).
    """

    def __init__(self, inner):
        missing = [m for m in REQUIRED_METHODS
                   if not callable(getattr(inner, m, None))]
        if missing:
            raise CheckFailure(
                f"adapter missing required method(s)/capability: {missing}")
        self._inner = inner
        self._jobs: dict[str, dict] = {}  # job_id -> begin snapshot

    def close(self) -> None:
        close = getattr(self._inner, "close", None)
        if callable(close):
            close()

    def _state_now(self, session_id: str, where: str) -> dict:
        resp = self._inner.get_state(session_id)
        validate_wire_response("get_state", resp)
        require_fields(resp, ("ok",) + _STATE_FIELDS, where + " get_state")
        check(resp["ok"], f"{where}: get_state failed after success: {resp}")
        _check_state_shape(resp, where + " get_state")
        return resp

    def _call(self, method: str, *args, **kwargs) -> dict:
        resp = getattr(self._inner, method)(*args, **kwargs)
        try:
            validate_wire_response(method, resp)
        except TransportError as exc:
            raise CheckFailure(str(exc)) from exc
        if not resp["ok"]:
            if resp["error_code"] == "METADATA_MISMATCH":
                require_fields(resp, ("mismatched_fields",), method)
                check(isinstance(resp["mismatched_fields"], list)
                      and resp["mismatched_fields"],
                      f"{method}: empty mismatched_fields {resp}")
            return resp
        require_fields(resp, _SUCCESS_FIELDS[method], method)
        session_id = kwargs.get("session_id")
        if method == "hello":
            check(resp["contract_version"] == CONTRACT_VERSION,
                  f"hello: contract_version {resp['contract_version']!r} "
                  f"!= {CONTRACT_VERSION!r}")
            check(isinstance(resp["adapter_name"], str)
                  and resp["adapter_name"], f"hello: bad adapter_name {resp}")
            check(resp["candidate_id"] is None
                  or isinstance(resp["candidate_id"], str),
                  f"hello: bad candidate_id {resp}")
            check(isinstance(resp["capabilities"], list),
                  f"hello: capabilities not a list {resp}")
            missing = sorted(set(REQUIRED_CAPABILITIES)
                             - set(resp["capabilities"]))
            check(not missing,
                  f"hello: missing required capabilities {missing}")
        elif method in ("create_session", "get_state", "switch_look",
                        "rollback_look", "restore_state"):
            _check_state_shape(resp, method)
            check(isinstance(resp["expected_metadata"], dict),
                  f"{method}: bad expected_metadata {resp}")
            check(isinstance(resp["known_look_ids"], list),
                  f"{method}: bad known_look_ids {resp}")
            if method == "create_session":
                check(resp["expected_metadata"]
                      == kwargs["expected_metadata"],
                    f"create_session: expected_metadata not echoed {resp}")
        elif method in ("import_lut", "commit_import"):
            check(_is_hex64(resp["lut_sha256"]), f"{method}: {resp}")
            check(type(resp["grid_size"]) is int, f"{method}: {resp}")
            if method == "import_lut":
                data_b64 = kwargs["data_b64"]
                try:
                    actual = sha256_hex(base64.b64decode(data_b64,
                                                         validate=True))
                except Exception as exc:
                    raise CheckFailure(
                        f"import_lut: harness sent bad base64: {exc}")
                check(resp["lut_sha256"] == actual,
                      f"import_lut: returned lut_sha256 {resp['lut_sha256']} "
                      f"!= hash of input bytes {actual} (fixed/canned "
                      f"return?)")
                check(resp["look_id"] == kwargs["look_id"],
                      f"import_lut: look_id not echoed {resp}")
                check(resp["grid_size"] == kwargs["declared_grid"],
                      f"import_lut: grid_size not echoed {resp}")
        elif method in ("capture_snapshot", "begin_processing",
                        "finish_processing", "render"):
            snap = _check_snapshot(resp["snapshot"], method)
            if method in ("capture_snapshot", "begin_processing", "render"):
                st = self._state_now(session_id, method)
                for field in ("look_id", "lut_sha256", "grid_size",
                              "generation"):
                    check(snap[field] == st[field],
                          f"{method}: snapshot {field}={snap[field]!r} != "
                          f"current state {st[field]!r} (stale/wrong data)")
                check(snap["session_id"] == session_id,
                      f"{method}: snapshot session mismatch {snap}")
                check(snap["metadata"] == st["expected_metadata"],
                      f"{method}: snapshot metadata {snap['metadata']} != "
                      f"expected {st['expected_metadata']}")
                image_id = kwargs["image_id"]
                check(snap["image_id"] == image_id,
                      f"{method}: snapshot image_id mismatch {snap}")
            if method == "begin_processing":
                self._jobs[resp["job_id"]] = snap
            if method == "finish_processing":
                begin_snap = self._jobs.pop(kwargs["job_id"],
                                            None)
                if begin_snap is not None:
                    check(snap == begin_snap,
                          "finish_processing: snapshot != begin snapshot "
                          f"({begin_snap} -> {snap})")
            if method == "render":
                pixels_in = kwargs["pixels"]
                surface = kwargs["surface"]
                check(resp["surface"] == surface,
                      f"render: surface not echoed {resp}")
                out = resp["pixels"]
                check(isinstance(out, list) and len(out) == len(pixels_in),
                      f"render: pixel count changed {resp}")
                for px in out:
                    check(isinstance(px, list) and len(px) == 3 and all(
                        type(c) is int and 0 <= c <= 255 for c in px),
                        f"render: bad output pixel {px!r}")
                check(resp["output_sha256"] == output_pixels_sha256(out),
                      "render: output_sha256 inconsistent with pixels "
                      f"{resp}")
        elif method == "export_state":
            check(isinstance(resp["state_blob_b64"], str)
                  and resp["state_blob_b64"], f"export_state: {resp}")
            st = self._state_now(session_id, method)
            check(resp["state_digest"] == st["state_digest"],
                  f"export_state: digest != current state {resp} vs {st}")
        elif method == "resource_stats":
            for field in ("allocated_bytes", "open_handles", "sessions"):
                check(type(resp[field]) is int and resp[field] >= 0,
                      f"resource_stats: bad {field} {resp}")
        # Side-effect verification for state-changing successes.
        if method in _STATE_CHANGING and session_id is not None:
            st = self._state_now(session_id, method)
            for field in ("look_id", "lut_sha256", "grid_size",
                          "generation", "state_digest"):
                check(st[field] == resp[field],
                      f"{method}: ok claimed {field}={resp[field]!r} but "
                      f"re-read state has {st[field]!r} "
                      f"(success without executing?)")
        if method == "close_session" and session_id is not None:
            after = self._inner.get_state(session_id)
            validate_wire_response("get_state", after)
            check(not after["ok"]
                  and after["error_code"] == "UNKNOWN_SESSION",
                  f"close_session: ok but session still readable: {after}")
        return resp

    # Protocol surface -------------------------------------------------------
    def hello(self): return self._call("hello")
    def create_session(self, expected_metadata):
        return self._call("create_session", expected_metadata=expected_metadata)
    def close_session(self, session_id):
        return self._call("close_session", session_id=session_id)
    def get_state(self, session_id):
        return self._call("get_state", session_id=session_id)
    def import_lut(self, session_id, look_id, data_b64, declared_sha256,
                   declared_grid):
        return self._call("import_lut", session_id=session_id,
                          look_id=look_id, data_b64=data_b64,
                          declared_sha256=declared_sha256,
                          declared_grid=declared_grid)
    def begin_import(self, session_id, look_id, declared_sha256,
                     declared_grid, total_bytes):
        return self._call("begin_import", session_id=session_id,
                          look_id=look_id, declared_sha256=declared_sha256,
                          declared_grid=declared_grid,
                          total_bytes=total_bytes)
    def write_chunk(self, session_id, import_id, offset, data_b64):
        return self._call("write_chunk", session_id=session_id,
                          import_id=import_id, offset=offset,
                          data_b64=data_b64)
    def commit_import(self, session_id, import_id):
        return self._call("commit_import", session_id=session_id,
                          import_id=import_id)
    def abort_import(self, session_id, import_id):
        return self._call("abort_import", session_id=session_id,
                          import_id=import_id)
    def switch_look(self, session_id, look_id):
        return self._call("switch_look", session_id=session_id,
                          look_id=look_id)
    def rollback_look(self, session_id):
        return self._call("rollback_look", session_id=session_id)
    def capture_snapshot(self, session_id, image_id):
        return self._call("capture_snapshot", session_id=session_id,
                          image_id=image_id)
    def begin_processing(self, session_id, image_id, image_sha256, metadata):
        return self._call("begin_processing", session_id=session_id,
                          image_id=image_id, image_sha256=image_sha256,
                          metadata=metadata)
    def finish_processing(self, session_id, job_id, image_id, image_sha256):
        return self._call("finish_processing", session_id=session_id,
                          job_id=job_id, image_id=image_id,
                          image_sha256=image_sha256)
    def render(self, session_id, surface, image_id, pixels, metadata):
        return self._call("render", session_id=session_id, surface=surface,
                          image_id=image_id, pixels=pixels,
                          metadata=metadata)
    def validate_metadata(self, session_id, metadata):
        return self._call("validate_metadata", session_id=session_id,
                          metadata=metadata)
    def export_state(self, session_id):
        return self._call("export_state", session_id=session_id)
    def restore_state(self, session_id, state_blob_b64):
        return self._call("restore_state", session_id=session_id,
                          state_blob_b64=state_blob_b64)
    def resource_stats(self, session_id=None):
        return self._call("resource_stats", session_id=session_id)
