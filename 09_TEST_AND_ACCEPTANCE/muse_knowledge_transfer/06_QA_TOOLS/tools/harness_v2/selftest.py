"""Harness self-test (harness_v2) -- validates the HARNESS, not a candidate.

Runs: all 35 cases vs the reference mock (direct Python), a CLI
JSON-lines subset vs the mock subprocess, the adversarial adapter
suite, and mutation testing by functional group.  Writes
harness_v2/results.json (envelope with run_id/timestamps/source hash).

Strict separation of verdicts:
- ``harness_selftest`` PASS means only: cases pass a contract-conforming
  mock, adversarial adapters are detected, and every mutant is killed.
- ``candidate_acceptance`` is BLOCKED / NOT_RUN (executed 0 of 35)
  because no RC1 candidate adapter was supplied to this task.  No
  candidate PASS is claimed anywhere, and mock results are never
  relabelled as candidate results.

Under ``python -O`` / ``PYTHONOPTIMIZE`` this refuses to run: prints
BLOCKED, exits 3, and does not write/overwrite results.json.

Usage (from HOANG_A7C_QA_CONTINUE_DEC29/):
    python3 -m harness_v2.selftest
Stdlib only.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from .adapter import CONTRACT_VERSION, CliAdapter, mock_cli_command
from .adversarial import run_adversarial_suite
from .cases import CASES
from .checks import BlockedError
from .envelope import make_envelope, verify_envelope
from .mutants import run_mutation_suite
from .reference_mock import ReferenceMock
from .runner import acceptance_gate, guard_optimized, run_cases, summarise

PACKAGE_DIR = Path(__file__).resolve().parent
QA_ROOT = PACKAGE_DIR.parent
RESULTS_PATH = PACKAGE_DIR / "results.json"
ALL_CASE_IDS = [c.case_id for c in CASES]

CLI_CASE_IDS = [
    "HELLO-01", "LUT-VALID-17", "LUT-VALID-33", "LUT-NAN",
    "LUT-MUTATE-DURING-READ", "LUT-FAILED-PRESERVES", "LOOK-ROLLBACK",
    "LOOK-SWITCH-DURING-PROCESSING", "CROSS-SESSION-WRONG-IMAGE",
    "STATE-RECOVERY-CORRUPT", "METADATA-MISMATCH", "LIVEVIEW-JPEG-SYNC",
]

CANDIDATE_ACCEPTANCE = {
    "status": "BLOCKED",
    "result": "NOT_RUN",
    "executed_count": 0,
    "expected_count": len(ALL_CASE_IDS),
    "candidate_pass_claimed": False,
    "reason": "No RC1 candidate adapter was supplied to this harness_v2 "
              "task; candidate acceptance was not run. Harness self-test "
              "PASS (reference mock / adversarial / mutants) is not "
              "candidate acceptance and must not be reported as such.",
}


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def main() -> int:
    try:
        guard_optimized()
    except BlockedError as exc:
        print(str(exc))
        print("harness_selftest: BLOCKED (no PASS, results.json untouched)")
        print("candidate_acceptance: BLOCKED/NOT_RUN (executed 0/"
              f"{len(ALL_CASE_IDS)})")
        return 3
    started_at = datetime.now(timezone.utc)

    direct = run_cases(lambda: ReferenceMock())
    direct_gate = acceptance_gate(direct, ALL_CASE_IDS,
                                  "direct_python_reference_mock")
    cli = run_cases(
        lambda: CliAdapter(mock_cli_command(), cwd=str(QA_ROOT)),
        case_ids=CLI_CASE_IDS)
    cli_gate = acceptance_gate(cli, CLI_CASE_IDS, "cli_json_lines_mock")
    adversarial = run_adversarial_suite()
    mutation = run_mutation_suite()

    harness_ok = (
        direct_gate["verdict"] == "PASS"
        and cli_gate["verdict"] == "PASS"
        and adversarial["all_detected"]
        and mutation["all_killed"])

    payload = {
        "report_kind": "harness_v2_selftest",
        "harness_validation_only": True,
        "contract_version": CONTRACT_VERSION,
        "harness_selftest": {
            "verdict": "PASS" if harness_ok else "FAIL",
            "meaning": "Cases pass the contract-conforming reference "
                       "mock, adversarial adapters are detected, and "
                       "all mutants are killed. This validates the "
                       "harness only.",
            "direct_python_mock": {
                "gate": direct_gate, "counts": summarise(direct),
                "cases": direct},
            "cli_json_lines_mock": {
                "gate": cli_gate, "counts": summarise(cli), "cases": cli},
            "adversarial": adversarial,
            "mutation": mutation,
        },
        "candidate_acceptance": CANDIDATE_ACCEPTANCE,
        "reference_mock": "harness_v2.reference_mock.ReferenceMock "
                          "(HARNESS-VALIDATION ONLY, not a candidate)",
    }
    envelope = make_envelope(payload, started_at=started_at)
    # Self-verify freshness/integrity before writing anything.
    verify_envelope(envelope, expected_run_id=envelope["run_id"])
    _atomic_write(RESULTS_PATH,
                  json.dumps(envelope, indent=2, allow_nan=False) + "\n")

    print(f"run_id: {envelope['run_id']}")
    print(f"direct mock: {summarise(direct)} gate={direct_gate['verdict']}")
    print(f"cli mock:    {summarise(cli)} gate={cli_gate['verdict']}")
    print(f"adversarial: {adversarial['detected']}/{adversarial['total']} "
          f"detected, undetected={adversarial['undetected']}")
    print(f"mutation:    {mutation['killed']}/{mutation['total_mutants']} "
          f"killed, survived={mutation['survived']} "
          f"(score={mutation['mutation_score']})")
    for group, g in mutation["groups"].items():
        print(f"  {group}: killed={g['killed']} survived={g['survived']}")
    print("candidate_acceptance: BLOCKED/NOT_RUN (executed 0/"
          f"{len(ALL_CASE_IDS)}; no RC1 adapter supplied; "
          "no candidate PASS claimed)")
    print(f"harness_selftest: {'PASS' if harness_ok else 'FAIL'} "
          "(harness validation only, NOT candidate acceptance)")
    print(f"wrote {RESULTS_PATH}")
    return 0 if harness_ok else 1


if __name__ == "__main__":
    sys.exit(main())
