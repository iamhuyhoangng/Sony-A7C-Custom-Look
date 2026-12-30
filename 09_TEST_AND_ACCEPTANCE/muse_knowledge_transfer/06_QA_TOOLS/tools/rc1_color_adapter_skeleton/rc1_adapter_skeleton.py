"""RC1 integration adapter SKELETON — independent QA, VM-only (Dec 29).

This is NOT a replacement engine and contains NO product/LUT/render logic.
It only:
  1. tags every result with its provenance (origin), so a mock/simulator/
     staging/Golden-S8 result can never be relabelled as a candidate result;
  2. evaluates an intake checklist fail-closed before any candidate case runs;
  3. delegates product operations to an injected backend (the real candidate
     adapter, supplied later) and passes its dicts through unchanged apart
     from provenance tagging.

With no backend connected, every product operation returns
``CANDIDATE_NOT_CONNECTED`` — never a fabricated success. The reference mock
in the Dec29 harness is for harness validation only and must not be plugged
in here as a candidate.

Contract surface mirrors HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/harness/
CONTRACT.md v1.0.0 (method names only; semantics belong to the candidate).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

CONTRACT_VERSION = "1.0.0"
SKELETON_VERSION = "0.1.0-prep"


class Origin(str, Enum):
    """Provenance of the thing being exercised. Exactly one per run."""

    SOURCE_SNAPSHOT = "source_snapshot"   # static source tree, not executed
    DIFF = "diff"                          # patch/diff review only
    SIMULATOR = "simulator"                # desktop simulator
    STAGING = "staging"                    # GATE-02 staging tree
    GOLDEN_S8 = "golden_s8"                # S8 PASS OFFLINE Golden Snapshot
    MOCK = "mock"                          # reference mock (harness validation)
    REAL_CANDIDATE = "real_candidate"      # RC1 artifact under test

    @property
    def is_candidate(self) -> bool:
        return self is Origin.REAL_CANDIDATE


# Feature IDs whose status must be reconciled against the latest commit
# before any claim is made about them. Until then: PENDING RECONCILIATION.
PENDING_RECONCILIATION_IDS = ("ID03", "ID14", "ID15")


@dataclass
class IntakeEvidence:
    """One field per intake gate. ``None``/empty = not supplied = BLOCKED.

    Nothing here is inferred: the caller fills each field from the received
    artifact (hashes computed on the VM copy), never from a claim in a report.
    """

    checkpoint_id: Optional[str] = None            # e.g. commit/checkpoint id
    artifact_name: Optional[str] = None            # exact zip/file name received
    artifact_sha256: Optional[str] = None          # computed on VM copy
    artifact_crc_ok: Optional[bool] = None         # zip CRC / integrity test
    manifest_present: Optional[bool] = None
    manifest_match: Optional[bool] = None          # every entry hash-matches
    manifest_extra_missing: Optional[int] = None   # must be 0
    source_diff_reviewed: Optional[bool] = None    # diff vs S8/staging baseline
    harness_35_cases_run: Optional[bool] = None    # candidate rows, not mock
    harness_35_cases_passed: Optional[int] = None  # of 35
    lut_integrity_ok: Optional[bool] = None        # grids 17/32/33/65 + malformed
    # 54 explained (Astra 2026-12-29, _staging_files() in Anti diff):
    # 164 manifest entries - 111 excluded = 53 included + MANIFEST.sha256
    # = 54 applied files. Still BLOCKED until apply/verify/rollback share
    # one applied inventory and pass on the real RC1.
    staging_54_164_reconciled: Optional[bool] = None
    windows_locking_checked: Optional[bool] = None
    ram_time_measured: Optional[bool] = None       # external RSS + wall time
    live_jpeg_sync_checked: Optional[bool] = None
    id11_13_checked: Optional[bool] = None
    recovery_id18_checked: Optional[bool] = None
    pending_ids_reconciled: dict = field(
        default_factory=lambda: {i: False for i in PENDING_RECONCILIATION_IDS}
    )


# (field, human label) in gate order. A gate passes only on explicit True /
# exact value; missing or False keeps the run BLOCKED (fail-closed).
_GATES = [
    ("checkpoint_id", "checkpoint/commit id supplied"),
    ("artifact_name", "RC1 artifact received (exact name)"),
    ("artifact_sha256", "artifact SHA-256 computed on VM copy"),
    ("artifact_crc_ok", "artifact CRC/integrity OK"),
    ("manifest_present", "manifest present"),
    ("manifest_match", "manifest hashes all match"),
    ("source_diff_reviewed", "source diff vs baseline reviewed"),
    ("harness_35_cases_run", "35 harness cases run on candidate"),
    ("lut_integrity_ok", "LUT integrity (17/32/33/65 + malformed/NaN/Inf)"),
    ("staging_54_164_reconciled",
     "staging applied inventory shared by apply/verify/rollback and "
     "tested on RC1 (54 = 53 included + MANIFEST.sha256 of 164)"),
    ("windows_locking_checked", "Windows file-locking behaviour checked"),
    ("ram_time_measured", "RAM/time measured externally"),
    ("live_jpeg_sync_checked", "LiveView/JPEG sync checked"),
    ("id11_13_checked", "ID11-13 checked"),
    ("recovery_id18_checked", "recovery ID18 checked"),
]


_STR_GATES = ("checkpoint_id", "artifact_name", "artifact_sha256")


def evaluate_intake(ev: IntakeEvidence) -> dict:
    """Fail-closed intake verdict. Never PASS on missing evidence.
    Strict types (Astra truthiness audit 2026-12-29): bool gates pass
    only on ``value is True`` ("false"/1/[True] never pass), string
    gates only on a non-empty str, counts only on a real int (bool is
    not an int here: manifest_extra_missing=False must not pass as 0)."""
    blockers: list[str] = []
    for name, label in _GATES:
        value = getattr(ev, name)
        ok = (type(value) is str and bool(value)) if name in _STR_GATES \
            else value is True
        if not ok:
            blockers.append(f"{name}: {label} — NOT SUPPLIED/FAILED/"
                            f"WRONG-TYPE ({value!r:.60})")
    if type(ev.manifest_extra_missing) is not int or \
            ev.manifest_extra_missing != 0:
        blockers.append(
            f"manifest_extra_missing={ev.manifest_extra_missing!r} (must be int 0)"
        )
    if type(ev.harness_35_cases_passed) is not int or \
            not 0 <= ev.harness_35_cases_passed <= 35:
        blockers.append("harness_35_cases_passed: NOT SUPPLIED/WRONG-TYPE "
                        f"({ev.harness_35_cases_passed!r:.60}, of 35)")
    reconciled = ev.pending_ids_reconciled \
        if type(ev.pending_ids_reconciled) is dict else {}
    pending = [
        i for i in PENDING_RECONCILIATION_IDS
        if reconciled.get(i) is not True
    ]
    return {
        "verdict": "READY_FOR_CANDIDATE_QA" if not blockers else "BLOCKED",
        "blockers": blockers,
        # ID03/14/15 stay explicitly pending until reconciled with the
        # latest commit; they do not silently inherit an older status.
        "pending_reconciliation": pending,
        "pending_status": "PENDING RECONCILIATION" if pending else "RECONCILED",
    }


class Rc1AdapterSkeleton:
    """Provenance-tagging delegate. No product logic of its own.

    ``backend`` is the real candidate adapter object (duck-typed per the
    harness contract) or ``None`` while RC1 has not arrived. Candidate
    labelling requires BOTH origin == REAL_CANDIDATE and a READY intake;
    anything else is reported as what it is and candidate cases refuse to run.
    """

    def __init__(
        self,
        origin: Origin,
        backend: Any = None,
        candidate_id: Optional[str] = None,
        intake: Optional[IntakeEvidence] = None,
    ) -> None:
        self.origin = origin
        self.backend = backend
        # A candidate_id is only meaningful for the real candidate.
        self.candidate_id = candidate_id if origin.is_candidate else None
        self.intake = intake or IntakeEvidence()

    # -- introspection -----------------------------------------------------
    def hello(self) -> dict:
        verdict = evaluate_intake(self.intake)
        return {
            "ok": True,
            "contract_version": CONTRACT_VERSION,
            "adapter_name": "rc1-adapter-skeleton",
            "adapter_version": SKELETON_VERSION,
            "origin": self.origin.value,
            "candidate_id": self.candidate_id,
            "backend_connected": self.backend is not None,
            "intake_verdict": verdict["verdict"],
            "pending_reconciliation": verdict["pending_reconciliation"],
            "capabilities": ["provenance_tagging", "intake_gate", "delegation"],
        }

    def _candidate_gate(self) -> Optional[dict]:
        """Return a failure dict if candidate work may not run, else None."""
        if not self.origin.is_candidate:
            return {
                "ok": False,
                "error_code": "NOT_A_CANDIDATE",
                "message": (
                    f"origin={self.origin.value} is not the real candidate; "
                    "results must not be reported as candidate results"
                ),
                "origin": self.origin.value,
            }
        verdict = evaluate_intake(self.intake)
        if verdict["verdict"] != "READY_FOR_CANDIDATE_QA":
            return {
                "ok": False,
                "error_code": "INTAKE_BLOCKED",
                "message": "intake checklist not satisfied (fail-closed)",
                "blockers": verdict["blockers"],
                "origin": self.origin.value,
            }
        if self.backend is None:
            return {
                "ok": False,
                "error_code": "CANDIDATE_NOT_CONNECTED",
                "message": "no RC1 backend connected; nothing was executed",
                "origin": self.origin.value,
            }
        return None

    def _delegate(self, method: str, **params: Any) -> dict:
        gate = self._candidate_gate()
        if gate is not None:
            return gate
        fn = getattr(self.backend, method, None)
        if fn is None:
            return {
                "ok": False,
                "error_code": "INVALID_REQUEST",
                "message": f"backend does not implement {method}",
                "origin": self.origin.value,
            }
        result = fn(**params)
        if not isinstance(result, dict) or type(result.get("ok")) is not bool:
            return {
                "ok": False,
                "error_code": "INVALID_REQUEST",
                "message": f"backend {method} returned a non-contract result",
                "origin": self.origin.value,
            }
        # Tag provenance; never overwrite the candidate's own fields.
        tagged = dict(result)
        tagged.setdefault("origin", self.origin.value)
        tagged.setdefault("candidate_id", self.candidate_id)
        return tagged

    # -- contract surface (delegation only) --------------------------------
    def create_session(self, expected_metadata: dict) -> dict:
        return self._delegate("create_session", expected_metadata=expected_metadata)

    def close_session(self, session_id: str) -> dict:
        return self._delegate("close_session", session_id=session_id)

    def get_state(self, session_id: str) -> dict:
        return self._delegate("get_state", session_id=session_id)

    def import_lut(self, session_id: str, look_id: str, data_b64: str,
                   declared_sha256: str, declared_grid: int) -> dict:
        return self._delegate(
            "import_lut", session_id=session_id, look_id=look_id,
            data_b64=data_b64, declared_sha256=declared_sha256,
            declared_grid=declared_grid,
        )

    def begin_import(self, session_id: str, look_id: str,
                     declared_sha256: str, declared_grid: int,
                     total_bytes: int) -> dict:
        return self._delegate(
            "begin_import", session_id=session_id, look_id=look_id,
            declared_sha256=declared_sha256, declared_grid=declared_grid,
            total_bytes=total_bytes,
        )

    def write_chunk(self, session_id: str, import_id: str, offset: int,
                    data_b64: str) -> dict:
        return self._delegate(
            "write_chunk", session_id=session_id, import_id=import_id,
            offset=offset, data_b64=data_b64,
        )

    def commit_import(self, session_id: str, import_id: str) -> dict:
        return self._delegate(
            "commit_import", session_id=session_id, import_id=import_id)

    def abort_import(self, session_id: str, import_id: str) -> dict:
        return self._delegate(
            "abort_import", session_id=session_id, import_id=import_id)

    def switch_look(self, session_id: str, look_id: str) -> dict:
        return self._delegate(
            "switch_look", session_id=session_id, look_id=look_id)

    def rollback_look(self, session_id: str) -> dict:
        return self._delegate("rollback_look", session_id=session_id)

    def capture_snapshot(self, session_id: str, image_id: str) -> dict:
        return self._delegate(
            "capture_snapshot", session_id=session_id, image_id=image_id)

    def begin_processing(self, session_id: str, image_id: str,
                         image_sha256: str, metadata: dict) -> dict:
        return self._delegate(
            "begin_processing", session_id=session_id, image_id=image_id,
            image_sha256=image_sha256, metadata=metadata)

    def finish_processing(self, session_id: str, job_id: str,
                          image_id: str, image_sha256: str) -> dict:
        return self._delegate(
            "finish_processing", session_id=session_id, job_id=job_id,
            image_id=image_id, image_sha256=image_sha256)

    def render(self, session_id: str, surface: str, image_id: str,
               pixels: list, metadata: dict) -> dict:
        return self._delegate(
            "render", session_id=session_id, surface=surface,
            image_id=image_id, pixels=pixels, metadata=metadata)

    def validate_metadata(self, session_id: str, metadata: dict) -> dict:
        return self._delegate(
            "validate_metadata", session_id=session_id, metadata=metadata)

    def export_state(self, session_id: str) -> dict:
        return self._delegate("export_state", session_id=session_id)

    def restore_state(self, session_id: str, state_blob_b64: str) -> dict:
        return self._delegate(
            "restore_state", session_id=session_id,
            state_blob_b64=state_blob_b64)

    def resource_stats(self, session_id: Optional[str] = None) -> dict:
        return self._delegate("resource_stats", session_id=session_id)
