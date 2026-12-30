"""Mutation testing by functional group (harness_v2).

Each mutant is a meaningful fault injected into the reference mock
(``ReferenceMock(faults={...})`` -- harness-validation only, never a
candidate).  A mutant is KILLED when its targeted case FAILs/ERRORs
against it, SURVIVED when the targeted case still PASSes (a harness
hole that must be reported, not hidden).  The self-test requires every
mutant killed; any survivor makes the harness self-test FAIL.
Stdlib only.
"""

from __future__ import annotations

from .reference_mock import FAULTS, ReferenceMock
from .runner import run_cases

# group -> [(fault, targeted_case, what the mutant breaks)]
MUTANT_GROUPS: dict[str, list[tuple[str, str, str]]] = {
    "lut_validation": [
        ("accept_nonfinite", "LUT-NAN", "NaN/Inf silently swallowed"),
        ("accept_out_of_range", "LUT-OUT-OF-RANGE", "value >1 clamped"),
        ("accept_malformed_rows", "LUT-MALFORMED-SHORT",
         "wrong row count padded/truncated and accepted"),
        ("accept_unsupported_grid", "LUT-GRID-UNSUPPORTED-66",
         "grid range check skipped (wrong error precedence)"),
        ("ignore_hash_mismatch", "LUT-HASH-MISMATCH",
         "declared sha256 never verified"),
        ("ignore_grid_mismatch", "LUT-GRID-MISMATCH",
         "declared grid never verified"),
        ("look_conflict_overwrite", "LUT-LOOK-ID-CONFLICT",
         "look_id silently re-bound to a different LUT"),
        ("mutate_not_detected", "LUT-MUTATE-DURING-READ",
         "staged-byte mutation not detected at commit"),
        ("partial_commit_accepted", "LUT-PARTIAL-TWO-PHASE",
         "commit with missing bytes not reported PARTIAL_FILE"),
    ],
    "state_preservation": [
        ("clobber_on_failed_import", "LUT-FAILED-PRESERVES",
         "failed import resets active Look to builtin"),
        ("generation_bump_on_failure", "LUT-NAN",
         "failure still bumps generation/digest"),
        ("import_no_execute", "LUT-VALID-17",
         "import returns ok but state never changes"),
    ],
    "switch_rollback": [
        ("switch_unknown_succeeds", "LOOK-SWITCH",
         "switch to unknown Look returns ok"),
        ("switch_no_execute", "LOOK-SWITCH-DURING-PROCESSING",
         "switch returns ok/target state but does not execute"),
        ("rollback_wrong_order", "LOOK-ROLLBACK",
         "rollback pops oldest history entry, not newest"),
        ("rollback_no_execute", "LOOK-ROLLBACK",
         "rollback returns ok/previous Look but does not execute"),
    ],
    "processing_snapshot": [
        ("leak_switch_into_job", "LOOK-SWITCH-DURING-PROCESSING",
         "mid-processing switch leaks into finished job snapshot"),
        ("wrong_image_accepted", "CROSS-SESSION-WRONG-IMAGE",
         "finish with wrong image/hash accepted"),
        ("cross_session_job_visible", "CROSS-SESSION-WRONG-IMAGE",
         "job id usable from another session"),
        ("job_consumed_on_wrong_image", "CROSS-SESSION-WRONG-IMAGE",
         "wrong-image finish consumes the job"),
        ("snapshot_stale_generation", "SNAPSHOT-CONSISTENCY",
         "snapshot reports previous generation"),
        ("snapshot_wrong_metadata", "SNAPSHOT-CONSISTENCY",
         "snapshot metadata does not match expected metadata"),
    ],
    "metadata": [
        ("metadata_ignore_missing", "METADATA-MISMATCH",
         "missing metadata field assumed correct"),
        ("metadata_ignore_firmware", "METADATA-MISMATCH",
         "firmware field never checked"),
        ("metadata_no_mismatched_fields", "METADATA-MISMATCH",
         "METADATA_MISMATCH without mismatched_fields"),
    ],
    "render_sync": [
        ("render_identity_always", "LIVEVIEW-JPEG-SYNC",
         "LUT never applied; render always identity"),
        ("render_surface_diverge", "LIVEVIEW-JPEG-SYNC",
         "JPEG surface output differs from LiveView"),
        ("render_wrong_output_hash", "LIVEVIEW-JPEG-SYNC",
         "output_sha256 does not match output pixels"),
    ],
    "recovery": [
        ("restore_corrupt_accepted", "STATE-RECOVERY-CORRUPT",
         "corrupt state blob restores with ok"),
        ("restore_no_history", "STATE-RECOVERY",
         "restore drops rollback history"),
        ("restore_no_execute", "STATE-RECOVERY",
         "restore returns ok/restored state but does not execute"),
    ],
    "resources": [
        ("resource_leak_bytes", "RAM-CYCLES",
         "allocated_bytes grows every cycle"),
        ("resource_leak_handles", "RAM-CYCLES",
         "open_handles grows every cycle"),
    ],
    "contract": [
        ("hello_missing_capability", "HELLO-01",
         "hello omits a required capability"),
        ("unknown_session_succeeds", "SESSION-UNKNOWN",
         "get_state on unknown session returns ok"),
    ],
}


def run_mutation_suite() -> dict:
    registered = {fault for group in MUTANT_GROUPS.values()
                  for fault, _case, _desc in group}
    unregistered = sorted(FAULTS - registered)
    unknown = sorted(registered - FAULTS)
    groups: dict[str, dict] = {}
    killed = survived = 0
    for group, mutants in MUTANT_GROUPS.items():
        rows = []
        for fault, case_id, desc in mutants:
            [result] = run_cases(
                lambda f=fault: ReferenceMock(faults={f}),
                case_ids=[case_id])
            is_killed = result["status"] in ("FAIL", "ERROR")
            killed += 1 if is_killed else 0
            survived += 0 if is_killed else 1
            rows.append({
                "mutant": fault, "description": desc,
                "target_case": case_id,
                "case_status_against_mutant": result["status"],
                "verdict": "KILLED" if is_killed else "SURVIVED",
                "error": result["error"],
            })
        groups[group] = {
            "mutants": rows,
            "killed": sum(1 for r in rows if r["verdict"] == "KILLED"),
            "survived": sum(1 for r in rows if r["verdict"] == "SURVIVED"),
        }
    return {
        "kind": "mutation_testing_reference_mock_only",
        "note": "Mutants are faults injected into the harness-validation "
                "reference mock, not a candidate. KILLED = targeted case "
                "detected the fault; SURVIVED = harness hole.",
        "groups": groups,
        "total_mutants": killed + survived,
        "killed": killed, "survived": survived,
        "mutation_score": (killed / (killed + survived))
        if (killed + survived) else None,
        "unregistered_mock_faults": unregistered,
        "unknown_registered_faults": unknown,
        "all_killed": survived == 0 and not unregistered and not unknown,
    }
