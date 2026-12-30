"""Reference mock adapter (harness_v2) -- HARNESS-VALIDATION ONLY.
NOT A CANDIDATE.

This in-memory implementation exists solely to prove the harness cases can
pass against a contract-conforming adapter and fail against broken ones
(mutant ``faults`` below). It is not the HOANG A7C candidate, shares no code
with any candidate/S8/LUT/XMP source, and a pass here must never be reported
as a candidate/product PASS. No RC1 candidate adapter was supplied to
the harness_v2 task, so candidate acceptance is BLOCKED/NOT_RUN
(executed 0/35) -- see selftest.py / results.json.

Stdlib only. Run as CLI adapter: ``python3 -m harness_v2.reference_mock``
(JSON-lines on stdin/stdout, see adapter.py).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import itertools
import json
import math
import sys

from .adapter import CONTRACT_VERSION, MAX_GRID, MIN_GRID, canonical_digest, sha256_hex

BUILTIN_LOOK = "builtin:none"
# Mutant faults for harness negative controls / mutation testing
# (selftest only; registry + functional groups in mutants.py):
FAULTS = {
    # lut_validation
    "accept_nonfinite", "accept_out_of_range", "accept_malformed_rows",
    "accept_unsupported_grid", "ignore_hash_mismatch",
    "ignore_grid_mismatch", "look_conflict_overwrite",
    "mutate_not_detected", "partial_commit_accepted",
    # state_preservation
    "clobber_on_failed_import", "generation_bump_on_failure",
    "import_no_execute",
    # switch_rollback
    "switch_unknown_succeeds", "switch_no_execute",
    "rollback_wrong_order", "rollback_no_execute",
    # processing_snapshot
    "leak_switch_into_job", "wrong_image_accepted",
    "cross_session_job_visible", "job_consumed_on_wrong_image",
    "snapshot_stale_generation", "snapshot_wrong_metadata",
    # metadata
    "metadata_ignore_missing", "metadata_ignore_firmware",
    "metadata_no_mismatched_fields",
    # render_sync
    "render_identity_always", "render_surface_diverge",
    "render_wrong_output_hash",
    # recovery
    "restore_corrupt_accepted", "restore_no_history",
    "restore_no_execute",
    # resources
    "resource_leak_bytes", "resource_leak_handles",
    # contract
    "hello_missing_capability", "unknown_session_succeeds",
}


def _fail(code: str, message: str, **extra) -> dict:
    return {"ok": False, "error_code": code, "message": message, **extra}


class _Session:
    def __init__(self, session_id: str, expected_metadata: dict) -> None:
        self.id = session_id
        self.expected_metadata = dict(expected_metadata)
        self.look_id = BUILTIN_LOOK
        self.lut_sha256: str | None = None
        self.grid_size: int | None = None
        self.generation = 0
        self.history: list[tuple[str, str | None, int | None]] = []
        # look_id -> (lut_sha256, grid, values tuple | None for builtin)
        self.looks: dict[str, tuple] = {BUILTIN_LOOK: (None, None, None)}
        self.jobs: dict[str, dict] = {}
        self.imports: dict[str, dict] = {}

    def digest(self) -> str:
        return canonical_digest({
            "look_id": self.look_id, "lut_sha256": self.lut_sha256,
            "grid_size": self.grid_size, "generation": self.generation})

    def state(self) -> dict:
        return {"ok": True, "session_id": self.id, "look_id": self.look_id,
                "lut_sha256": self.lut_sha256, "grid_size": self.grid_size,
                "generation": self.generation, "state_digest": self.digest(),
                "expected_metadata": dict(self.expected_metadata),
                "known_look_ids": sorted(self.looks)}

    def snapshot(self, image_id: str) -> dict:
        snap = {"session_id": self.id, "image_id": image_id,
                "look_id": self.look_id, "lut_sha256": self.lut_sha256,
                "grid_size": self.grid_size, "generation": self.generation,
                "metadata": dict(self.expected_metadata)}
        snap["snapshot_digest"] = canonical_digest(snap)
        snap["snapshot_id"] = "snap:" + snap["snapshot_digest"][:16]
        return snap

    def activate(self, look_id: str, lut_sha256, grid_size) -> None:
        self.history.append((self.look_id, self.lut_sha256, self.grid_size))
        self.look_id, self.lut_sha256, self.grid_size = look_id, lut_sha256, grid_size
        self.generation += 1


def _parse_cube(data: bytes, accept_nonfinite: bool = False,
                accept_out_of_range: bool = False,
                accept_malformed_rows: bool = False,
                accept_unsupported_grid: bool = False):
    """-> (grid, values tuple) or failure dict. Precedence: CONTRACT.md §4
    steps 4-7 (header/grid support, per-row checks, then row count)."""
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        return _fail("MALFORMED_LUT", "LUT is not ASCII text")
    grid = None
    values: list[float] = []
    rows = 0
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        head = parts[0].upper()
        if head == "TITLE":
            continue
        if head == "LUT_3D_SIZE":
            if len(parts) != 2:
                return _fail("MALFORMED_LUT", "bad LUT_3D_SIZE line")
            try:
                grid = int(parts[1])
            except ValueError:
                return _fail("MALFORMED_LUT", "LUT_3D_SIZE is not an integer")
            if not (MIN_GRID <= grid <= MAX_GRID) \
                    and not accept_unsupported_grid:
                return _fail("GRID_SIZE_UNSUPPORTED",
                             f"grid {grid} outside {MIN_GRID}..{MAX_GRID}")
            continue
        if head in ("DOMAIN_MIN", "DOMAIN_MAX", "LUT_1D_SIZE"):
            continue
        if grid is None:
            return _fail("MALFORMED_LUT", "data row before LUT_3D_SIZE")
        if len(parts) != 3:
            return _fail("MALFORMED_LUT", f"row has {len(parts)} columns")
        for tok in parts:
            try:
                v = float(tok)
            except ValueError:
                return _fail("MALFORMED_LUT", f"non-numeric token {tok!r}")
            if not math.isfinite(v):
                if not accept_nonfinite:
                    return _fail("NON_FINITE_VALUE", f"non-finite value {tok!r}")
                v = 0.0  # mutant only: silently swallow NaN/Inf
            if not (0.0 <= v <= 1.0):
                if not accept_out_of_range:
                    return _fail("VALUE_OUT_OF_RANGE",
                                 f"value {v} outside [0,1]")
                v = min(1.0, max(0.0, v))  # mutant: clamp silently
            values.append(v)
        rows += 1
    if grid is None:
        return _fail("MALFORMED_LUT", "missing LUT_3D_SIZE")
    if rows != grid ** 3:
        if not accept_malformed_rows:
            return _fail("MALFORMED_LUT",
                         f"row count {rows} != {grid}^3 = {grid ** 3}")
        # mutant: pad/truncate to grid^3 and accept anyway
        need = grid ** 3 * 3
        values = (values + [0.0] * need)[:need]
    return grid, tuple(values)


class ReferenceMock:
    """Contract-conforming in-memory mock. HARNESS-VALIDATION ONLY."""

    def __init__(self, faults: frozenset | set = frozenset()) -> None:
        unknown = set(faults) - FAULTS
        if unknown:
            raise ValueError(f"unknown faults {unknown}")
        self.faults = set(faults)
        self._stats_calls = 0
        self._sessions: dict[str, _Session] = {}
        self._ids = itertools.count(1)

    # -- helpers -----------------------------------------------------------
    def _session(self, session_id: str):
        s = self._sessions.get(session_id)
        return s if s is not None else _fail("UNKNOWN_SESSION", session_id)

    def _preserved_fail(self, s: _Session, failure: dict) -> dict:
        if "clobber_on_failed_import" in self.faults and \
                failure["error_code"] not in ("UNKNOWN_SESSION",):
            # Mutant: failed import resets to builtin (state not preserved).
            s.look_id, s.lut_sha256, s.grid_size = BUILTIN_LOOK, None, None
            s.generation += 1
        if "generation_bump_on_failure" in self.faults and \
                failure["error_code"] not in ("UNKNOWN_SESSION",):
            s.generation += 1  # mutant: failure still bumps generation
        if "metadata_no_mismatched_fields" in self.faults:
            failure = {k: v for k, v in failure.items()
                       if k != "mismatched_fields"}
        return {**failure, "state_digest": s.digest()}

    def _maybe_corrupt_snapshot(self, snap: dict) -> dict:
        snap = dict(snap)
        if "snapshot_stale_generation" in self.faults:
            snap["generation"] = max(0, snap["generation"] - 1)
            core = {k: snap[k] for k in
                    ("session_id", "image_id", "look_id", "lut_sha256",
                     "grid_size", "generation", "metadata")}
            snap["snapshot_digest"] = canonical_digest(core)
            snap["snapshot_id"] = "snap:" + snap["snapshot_digest"][:16]
        if "snapshot_wrong_metadata" in self.faults:
            snap["metadata"] = {**snap["metadata"],
                                "firmware": "9.9-wrong"}
        return snap

    def _do_import(self, s: _Session, look_id: str, data: bytes,
                   declared_sha256: str, declared_grid: int) -> dict:
        """Shared validation+activation. Precedence: CONTRACT.md §4."""
        if len(data) == 0:
            return self._preserved_fail(s, _fail("PARTIAL_FILE", "empty LUT"))
        actual_sha = sha256_hex(data)
        if actual_sha != declared_sha256 \
                and "ignore_hash_mismatch" not in self.faults:
            return self._preserved_fail(s, _fail(
                "HASH_MISMATCH", "declared sha256 does not match bytes"))
        parsed = _parse_cube(
            data, "accept_nonfinite" in self.faults,
            accept_out_of_range="accept_out_of_range" in self.faults,
            accept_malformed_rows="accept_malformed_rows" in self.faults,
            accept_unsupported_grid="accept_unsupported_grid" in self.faults)
        if isinstance(parsed, dict):
            return self._preserved_fail(s, parsed)
        grid, values = parsed
        if grid != declared_grid \
                and "ignore_grid_mismatch" not in self.faults:
            return self._preserved_fail(s, _fail(
                "GRID_MISMATCH",
                f"declared grid {declared_grid} != header grid {grid}"))
        existing = s.looks.get(look_id)
        if existing is not None and existing[0] not in (None, actual_sha) \
                and "look_conflict_overwrite" not in self.faults:
            return self._preserved_fail(s, _fail(
                "LOOK_ID_CONFLICT", f"{look_id} already bound to another LUT"))
        if "import_no_execute" in self.faults:
            # Mutant: claim success, change nothing.
            return {"ok": True, "look_id": look_id,
                    "lut_sha256": actual_sha, "grid_size": grid,
                    "generation": s.generation + 1,
                    "state_digest": canonical_digest({
                        "look_id": look_id, "lut_sha256": actual_sha,
                        "grid_size": grid,
                        "generation": s.generation + 1})}
        s.looks[look_id] = (actual_sha, grid, values)
        if not (s.look_id == look_id and s.lut_sha256 == actual_sha):
            s.activate(look_id, actual_sha, grid)
        return {"ok": True, "look_id": look_id, "lut_sha256": actual_sha,
                "grid_size": grid, "generation": s.generation,
                "state_digest": s.digest()}

    @staticmethod
    def _decode(b64_text: str):
        try:
            return base64.b64decode(b64_text, validate=True)
        except (binascii.Error, ValueError):
            return None

    def _metadata_mismatches(self, s: _Session, metadata: dict,
                             check_look: bool = True) -> list[str]:
        def differs(k, v):
            if "metadata_ignore_missing" in self.faults and k not in metadata:
                return False  # mutant: missing field assumed correct
            if "metadata_ignore_firmware" in self.faults and k == "firmware":
                return False  # mutant: firmware never checked
            return metadata.get(k) != v
        bad = [k for k, v in s.expected_metadata.items() if differs(k, v)]
        if check_look:
            if differs("look_id", s.look_id):
                bad.append("look_id")
            if differs("lut_sha256", s.lut_sha256):
                bad.append("lut_sha256")
        return sorted(set(bad))

    # -- protocol ----------------------------------------------------------
    def hello(self) -> dict:
        return {"ok": True, "contract_version": CONTRACT_VERSION,
                "adapter_name": "reference-mock-HARNESS-VALIDATION-ONLY",
                "adapter_version": "0.0.0", "candidate_id": None,
                "capabilities": [c for c in
                                 ["lut_import", "two_phase_import",
                                  "rollback", "snapshot", "processing_jobs",
                                  "render_liveview_jpeg", "state_recovery",
                                  "resource_stats"]
                                 if not ("hello_missing_capability"
                                         in self.faults
                                         and c == "render_liveview_jpeg")]}

    def create_session(self, expected_metadata: dict) -> dict:
        sid = f"session-{next(self._ids)}"
        self._sessions[sid] = _Session(sid, expected_metadata)
        return self._sessions[sid].state()

    def close_session(self, session_id: str) -> dict:
        if self._sessions.pop(session_id, None) is None:
            return _fail("UNKNOWN_SESSION", session_id)
        return {"ok": True}

    def get_state(self, session_id: str) -> dict:
        s = self._session(session_id)
        if isinstance(s, dict):
            if "unknown_session_succeeds" in self.faults:
                return _Session(session_id, {}).state()  # mutant
            return s
        return s.state()

    def import_lut(self, session_id: str, look_id: str, data_b64: str,
                   declared_sha256: str, declared_grid: int) -> dict:
        s = self._session(session_id)
        if isinstance(s, dict):
            return s
        data = self._decode(data_b64)
        if data is None:
            return self._preserved_fail(s, _fail("INVALID_REQUEST", "bad base64"))
        return self._do_import(s, look_id, data, declared_sha256, declared_grid)

    def begin_import(self, session_id: str, look_id: str,
                     declared_sha256: str, declared_grid: int,
                     total_bytes: int) -> dict:
        s = self._session(session_id)
        if isinstance(s, dict):
            return s
        if total_bytes < 0:
            return self._preserved_fail(s, _fail("INVALID_REQUEST", "total_bytes<0"))
        iid = f"import-{next(self._ids)}"
        s.imports[iid] = {"look_id": look_id, "declared_sha256": declared_sha256,
                          "declared_grid": declared_grid,
                          "total_bytes": total_bytes,
                          "buf": bytearray(total_bytes),
                          "written": bytearray(total_bytes), "poisoned": False}
        return {"ok": True, "import_id": iid, "state_digest": s.digest()}

    def write_chunk(self, session_id: str, import_id: str, offset: int,
                    data_b64: str) -> dict:
        s = self._session(session_id)
        if isinstance(s, dict):
            return s
        imp = s.imports.get(import_id)
        if imp is None:
            return self._preserved_fail(s, _fail("UNKNOWN_IMPORT", import_id))
        data = self._decode(data_b64)
        if data is None:
            return self._preserved_fail(s, _fail("INVALID_REQUEST", "bad base64"))
        if offset < 0 or offset + len(data) > imp["total_bytes"]:
            return self._preserved_fail(s, _fail(
                "IMPORT_OUT_OF_RANGE", "chunk outside declared total_bytes"))
        for i, byte in enumerate(data):
            pos = offset + i
            if imp["written"][pos] and imp["buf"][pos] != byte:
                imp["poisoned"] = True  # mutated during read
            imp["buf"][pos] = byte
            imp["written"][pos] = 1
        return {"ok": True, "import_id": import_id, "state_digest": s.digest()}

    def commit_import(self, session_id: str, import_id: str) -> dict:
        s = self._session(session_id)
        if isinstance(s, dict):
            return s
        imp = s.imports.pop(import_id, None)  # consumed either way
        if imp is None:
            return self._preserved_fail(s, _fail("UNKNOWN_IMPORT", import_id))
        if imp["poisoned"] and "mutate_not_detected" not in self.faults:
            return self._preserved_fail(s, _fail(
                "SOURCE_MUTATED_DURING_READ",
                "bytes changed between staged writes"))
        if not all(imp["written"]) \
                and "partial_commit_accepted" not in self.faults:
            return self._preserved_fail(s, _fail(
                "PARTIAL_FILE",
                f"{imp['written'].count(0)} of {imp['total_bytes']} bytes missing"))
        return self._do_import(s, imp["look_id"], bytes(imp["buf"]),
                               imp["declared_sha256"], imp["declared_grid"])

    def abort_import(self, session_id: str, import_id: str) -> dict:
        s = self._session(session_id)
        if isinstance(s, dict):
            return s
        if s.imports.pop(import_id, None) is None:
            return self._preserved_fail(s, _fail("UNKNOWN_IMPORT", import_id))
        return {"ok": True, "state_digest": s.digest()}

    def switch_look(self, session_id: str, look_id: str) -> dict:
        s = self._session(session_id)
        if isinstance(s, dict):
            return s
        entry = s.looks.get(look_id)
        if entry is None:
            if "switch_unknown_succeeds" in self.faults:
                return s.state()  # mutant: unknown look "succeeds"
            return self._preserved_fail(s, _fail("UNKNOWN_LOOK", look_id))
        if "switch_no_execute" in self.faults:
            # Mutant: report target state, change nothing.
            fake = _Session(s.id, s.expected_metadata)
            fake.look_id, fake.lut_sha256, fake.grid_size = \
                look_id, entry[0], entry[1]
            fake.generation = s.generation + 1
            fake.looks = dict(s.looks)
            return fake.state()
        if look_id != s.look_id:
            s.activate(look_id, entry[0], entry[1])
        return s.state()

    def rollback_look(self, session_id: str) -> dict:
        s = self._session(session_id)
        if isinstance(s, dict):
            return s
        if not s.history:
            return self._preserved_fail(s, _fail("NO_PREVIOUS_LOOK", "empty history"))
        if "rollback_no_execute" in self.faults:
            look_id, sha, grid = s.history[-1]  # mutant: report, no change
            fake = _Session(s.id, s.expected_metadata)
            fake.look_id, fake.lut_sha256, fake.grid_size = look_id, sha, grid
            fake.generation = s.generation + 1
            fake.looks = dict(s.looks)
            return fake.state()
        if "rollback_wrong_order" in self.faults:
            s.look_id, s.lut_sha256, s.grid_size = s.history.pop(0)
        else:
            s.look_id, s.lut_sha256, s.grid_size = s.history.pop()
        s.generation += 1
        return s.state()

    def capture_snapshot(self, session_id: str, image_id: str) -> dict:
        s = self._session(session_id)
        if isinstance(s, dict):
            return s
        return {"ok": True,
                "snapshot": self._maybe_corrupt_snapshot(s.snapshot(image_id))}

    def begin_processing(self, session_id: str, image_id: str,
                         image_sha256: str, metadata: dict) -> dict:
        s = self._session(session_id)
        if isinstance(s, dict):
            return s
        bad = self._metadata_mismatches(s, metadata)
        if bad:
            return self._preserved_fail(s, _fail(
                "METADATA_MISMATCH", f"fields {bad}", mismatched_fields=bad))
        job_id = f"job-{next(self._ids)}"
        snap = s.snapshot(image_id)
        s.jobs[job_id] = {"image_id": image_id, "image_sha256": image_sha256,
                          "snapshot": snap}
        return {"ok": True, "job_id": job_id,
                "snapshot": self._maybe_corrupt_snapshot(snap)}

    def finish_processing(self, session_id: str, job_id: str, image_id: str,
                          image_sha256: str) -> dict:
        s = self._session(session_id)
        if isinstance(s, dict):
            return s
        job = s.jobs.get(job_id)
        owner = s
        if job is None and "cross_session_job_visible" in self.faults:
            for other in self._sessions.values():  # mutant: jobs leak
                if job_id in other.jobs:
                    job, owner = other.jobs[job_id], other
                    break
        if job is None:
            return self._preserved_fail(s, _fail("UNKNOWN_JOB", job_id))
        if (image_id != job["image_id"]
                or image_sha256 != job["image_sha256"]) \
                and "wrong_image_accepted" not in self.faults:
            if "job_consumed_on_wrong_image" in self.faults:
                del owner.jobs[job_id]  # mutant: job lost on wrong image
            return self._preserved_fail(s, _fail(
                "WRONG_IMAGE", "finish image does not match begin image"))
        del owner.jobs[job_id]
        snap = job["snapshot"]
        if "leak_switch_into_job" in self.faults:
            snap = s.snapshot(image_id)  # mutant: switch leaks into job
        return {"ok": True, "job_id": job_id, "snapshot": snap}

    def render(self, session_id: str, surface: str, image_id: str,
               pixels: list, metadata: dict) -> dict:
        s = self._session(session_id)
        if isinstance(s, dict):
            return s
        if surface not in ("liveview", "jpeg"):
            return self._preserved_fail(s, _fail("INVALID_REQUEST", surface))
        bad = self._metadata_mismatches(s, metadata)
        if bad:
            return self._preserved_fail(s, _fail(
                "METADATA_MISMATCH", f"fields {bad}", mismatched_fields=bad))
        for px in pixels:
            if (not isinstance(px, (list, tuple)) or len(px) != 3 or
                    any(not isinstance(c, int) or not 0 <= c <= 255 for c in px)):
                return self._preserved_fail(s, _fail("INVALID_REQUEST", "bad pixel"))
        entry = s.looks[s.look_id]
        if "render_identity_always" in self.faults:
            entry = (entry[0], entry[1], None)  # mutant: LUT never applied
        out = [self._apply(entry, px) for px in pixels]
        if "render_surface_diverge" in self.faults and surface == "jpeg":
            out = [[min(255, c + 1) for c in px] for px in out]
        out_sha = hashlib.sha256(
            json.dumps(out, separators=(",", ":")).encode()).hexdigest()
        if "render_wrong_output_hash" in self.faults:
            out_sha = "0" * 64  # mutant: hash does not match pixels
        return {"ok": True, "surface": surface, "pixels": out,
                "output_sha256": out_sha,
                "snapshot": self._maybe_corrupt_snapshot(s.snapshot(image_id))}

    @staticmethod
    def _apply(entry: tuple, px: list) -> list:
        _sha, grid, values = entry
        if values is None:  # builtin identity
            return list(px)
        # Trilinear interpolation; red fastest in the cube.
        coords = [c / 255.0 * (grid - 1) for c in px]
        lo = [min(int(math.floor(c)), grid - 2) for c in coords]
        frac = [coords[i] - lo[i] for i in range(3)]
        result = []
        for ch in range(3):
            total = 0.0
            for dr, gr, br in itertools.product((0, 1), repeat=3):
                idx = (((lo[2] + br) * grid + (lo[1] + gr)) * grid
                       + (lo[0] + dr)) * 3 + ch
                w = ((frac[0] if dr else 1 - frac[0]) *
                     (frac[1] if gr else 1 - frac[1]) *
                     (frac[2] if br else 1 - frac[2]))
                total += w * values[idx]
            result.append(max(0, min(255, round(total * 255))))
        return result

    def validate_metadata(self, session_id: str, metadata: dict) -> dict:
        s = self._session(session_id)
        if isinstance(s, dict):
            return s
        bad = self._metadata_mismatches(s, metadata)
        if bad:
            return self._preserved_fail(s, _fail(
                "METADATA_MISMATCH", f"fields {bad}", mismatched_fields=bad))
        return {"ok": True, "state_digest": s.digest()}

    def export_state(self, session_id: str) -> dict:
        s = self._session(session_id)
        if isinstance(s, dict):
            return s
        payload = {"version": 1, "look_id": s.look_id,
                   "lut_sha256": s.lut_sha256, "grid_size": s.grid_size,
                   "generation": s.generation,
                   "history": [list(h) for h in s.history],
                   "looks": {k: [v[0], v[1]] for k, v in s.looks.items()},
                   # Values omitted for builtin; LUT bytes re-derivable only
                   # in-mock, so store values for non-builtin looks.
                   "values": {k: list(v[2]) for k, v in s.looks.items()
                              if v[2] is not None}}
        payload["checksum"] = canonical_digest(payload)
        blob = json.dumps(payload, sort_keys=True, allow_nan=False).encode()
        return {"ok": True, "state_blob_b64": base64.b64encode(blob).decode(),
                "state_digest": s.digest()}

    def restore_state(self, session_id: str, state_blob_b64: str) -> dict:
        s = self._session(session_id)
        if isinstance(s, dict):
            return s
        raw = self._decode(state_blob_b64)
        try:
            payload = json.loads(raw.decode("utf-8")) if raw else None
            checksum = payload.pop("checksum")
            if checksum != canonical_digest(payload) or payload["version"] != 1:
                raise ValueError("checksum/version")
            looks = {}
            for look_id, (sha, grid) in payload["looks"].items():
                vals = payload["values"].get(look_id)
                looks[look_id] = (sha, grid,
                                  tuple(vals) if vals is not None else None)
            if payload["look_id"] not in looks:
                raise ValueError("active look missing")
        except Exception:
            if "restore_corrupt_accepted" in self.faults:
                return s.state()  # mutant: corrupt blob "restores" ok
            return self._preserved_fail(s, _fail("STATE_CORRUPT", "bad state blob"))
        if "restore_no_execute" in self.faults:
            fake = _Session(s.id, s.expected_metadata)  # mutant: no change
            fake.look_id = payload["look_id"]
            fake.lut_sha256 = payload["lut_sha256"]
            fake.grid_size = payload["grid_size"]
            fake.generation = payload["generation"]
            fake.looks = looks
            return fake.state()
        s.looks = looks
        s.look_id = payload["look_id"]
        s.lut_sha256 = payload["lut_sha256"]
        s.grid_size = payload["grid_size"]
        s.generation = payload["generation"]
        s.history = ([] if "restore_no_history" in self.faults
                     else [tuple(h) for h in payload["history"]])
        s.jobs.clear()
        s.imports.clear()
        return s.state()

    def resource_stats(self, session_id: str | None = None) -> dict:
        if session_id is not None and session_id not in self._sessions:
            return _fail("UNKNOWN_SESSION", session_id)
        sessions = ([self._sessions[session_id]] if session_id
                    else list(self._sessions.values()))
        allocated = 0
        handles = 0
        for s in sessions:
            allocated += 1024  # per-session overhead (mock accounting)
            for _sha, _grid, values in s.looks.values():
                if values is not None:
                    allocated += len(values) * 8
            for imp in s.imports.values():
                allocated += imp["total_bytes"] * 2
            handles += 1 + len(s.jobs) + len(s.imports)
        self._stats_calls += 1
        if "resource_leak_bytes" in self.faults:
            allocated += self._stats_calls * 2 * 1024 * 1024  # mutant leak
        if "resource_leak_handles" in self.faults:
            handles += self._stats_calls * 10  # mutant handle leak
        return {"ok": True, "allocated_bytes": allocated,
                "open_handles": handles, "sessions": len(self._sessions)}


_METHODS = {name for name in dir(ReferenceMock) if not name.startswith("_")}


def main() -> int:
    """CLI/JSON-lines loop. HARNESS-VALIDATION ONLY (see module docstring)."""
    mock = ReferenceMock()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            method = req["method"]
            if method not in _METHODS:
                raise ValueError(f"unknown method {method!r}")
            resp = getattr(mock, method)(**req.get("params", {}))
        except Exception as exc:  # transport/request error, still one line out
            resp = _fail("INVALID_REQUEST", f"{type(exc).__name__}: {exc}")
        sys.stdout.write(json.dumps(resp, allow_nan=False) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
