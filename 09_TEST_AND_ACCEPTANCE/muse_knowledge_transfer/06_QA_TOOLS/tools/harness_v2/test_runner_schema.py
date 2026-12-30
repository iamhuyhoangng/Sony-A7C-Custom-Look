"""Negative schema tests for acceptance_gate/summarise (Astra P0
2026-12-29: executed="false" string produced PASS) + truthiness audit
of the other gates (RC1 intake, envelope).

Run: python3 -m harness_v2.test_runner_schema   (from package root)
No assert statements: explicit checks raise, so -O cannot strip them
(the runner also refuses -O outright).
"""
from __future__ import annotations

import sys

from .cases import CASES
from .checks import BlockedError
from .envelope import make_envelope, verify_envelope
from .runner import acceptance_gate, summarise, validate_result

IDS = [c.case_id for c in CASES]
FAILURES = []
COUNT = 0


def row(case_id, **over):
    r = {"case_id": case_id, "category": "c", "description": "d",
         "expected": "e", "expected_error_code": None,
         "state_preserved_on_failure": None, "status": "PASS",
         "error": None, "evidence": {}, "executed": True,
         "started_at": "2026-12-29T00:00:00+00:00",
         "finished_at": "2026-12-29T00:00:01+00:00", "duration_s": 0.1}
    r.update(over)
    return r


def expect_blocked(name, results, expected=IDS):
    global COUNT
    COUNT += 1
    gate = acceptance_gate(results, expected, name)
    if gate["verdict"] == "PASS":
        FAILURES.append(f"{name}: gate PASSed invalid input {gate}")
    return gate


def expect(name, cond, detail=""):
    global COUNT
    COUNT += 1
    if not cond:
        FAILURES.append(f"{name}: {detail}")


def main() -> int:
    valid = [row(i) for i in IDS]
    gate = acceptance_gate(valid, IDS, "valid-35")
    expect("valid rows PASS", gate["verdict"] == "PASS"
           and gate["executed_count"] == 35, gate)
    expect("summarise valid", summarise(valid)["executed"] == 35)

    # Astra reproduction + every truthy/falsy non-bool executed value.
    for bad in ("false", "true", "0", "1", 0, 1, None, [], [True], {},
                {"x": 1}, ""):
        g = expect_blocked(f"executed={bad!r}",
                           [row(i, executed=bad) for i in IDS])
        expect(f"executed={bad!r} counted 0", g["executed_count"] == 0, g)
        expect(f"executed={bad!r} BLOCKED", g["verdict"] == "BLOCKED", g)
    # One bad row among 34 valid still cannot PASS.
    mixed = [row(i) for i in IDS]
    mixed[7] = row(IDS[7], executed="false")
    expect_blocked("one string-executed row", mixed)

    # Missing / wrong-typed fields.
    for field in ("case_id", "status", "executed", "evidence",
                  "duration_s", "category"):
        rows = [row(i) for i in IDS]
        del rows[3][field]
        expect_blocked(f"missing {field}", rows)
    for over in ({"case_id": 35}, {"case_id": None}, {"case_id": ""},
                 {"status": 1}, {"status": None}, {"status": "pass"},
                 {"status": "PASSED"}, {"status": ""},
                 {"evidence": []}, {"duration_s": "0.1"},
                 {"duration_s": True}, {"duration_s": -1},
                 {"error": 0}, {"expected_error_code": 7},
                 {"state_preserved_on_failure": "true"}):
        rows = [row(i) for i in IDS]
        rows[0].update(over)
        expect_blocked(f"wrong type {over}", rows)
    expect_blocked("row not dict", ["PASS"] * 35)
    expect_blocked("results not list", {"case_id": IDS[0]})

    # Contradictory status/executed and PASS-with-error.
    for over in ({"status": "PASS", "executed": False},
                 {"status": "FAIL", "executed": False},
                 {"status": "ERROR", "executed": False},
                 {"status": "NOT_RUN", "executed": True},
                 {"status": "BLOCKED", "executed": True},
                 {"status": "PASS", "error": "boom"}):
        rows = [row(i) for i in IDS]
        rows[0].update(over)
        expect_blocked(f"contradictory {over}", rows)

    # Duplicate expected ids / duplicate results / extra / missing.
    expect_blocked("duplicate expected ids", valid, IDS + [IDS[0]])
    expect_blocked("duplicate expected ids only", valid[:1],
                   [IDS[0], IDS[0]])
    expect_blocked("expected id wrong type", valid, IDS[:-1] + [35])
    expect_blocked("duplicate results", valid + [row(IDS[0])])
    expect_blocked("extra result", valid + [row("EXTRA-99")])
    expect_blocked("missing result", valid[:-1])
    expect_blocked("empty expected", [], [])
    # Genuine FAIL still FAILs (not masked as BLOCKED).
    rows = [row(i) for i in IDS]
    rows[0].update(status="FAIL", error="nope")
    g = acceptance_gate(rows, IDS, "genuine-fail")
    expect("genuine FAIL verdict", g["verdict"] == "FAIL", g)

    # summarise rejects instead of aggregating by truthiness.
    for bad in ("false", 1, None):
        COUNT_INC = None  # noqa - keep linters quiet
        try:
            summarise([row(IDS[0], executed=bad)])
            FAILURES.append(f"summarise executed={bad!r} did not raise")
        except BlockedError:
            pass
        globals()["COUNT"] += 1
    expect("validate_result valid", validate_result(row(IDS[0])) == [])

    # --- other gates: RC1 intake truthiness ---
    sys.path.insert(0, str(__import__("pathlib").Path(__file__)
                           .resolve().parent.parent / "rc1_color"))
    from rc1_adapter_skeleton import IntakeEvidence, evaluate_intake
    full = dict(checkpoint_id="abc", artifact_name="rc1.zip",
                artifact_sha256="0" * 64, artifact_crc_ok=True,
                manifest_present=True, manifest_match=True,
                manifest_extra_missing=0, source_diff_reviewed=True,
                harness_35_cases_run=True, harness_35_cases_passed=35,
                lut_integrity_ok=True, staging_54_164_reconciled=True,
                windows_locking_checked=True, ram_time_measured=True,
                live_jpeg_sync_checked=True, id11_13_checked=True,
                recovery_id18_checked=True,
                pending_ids_reconciled={"ID03": True, "ID14": True,
                                        "ID15": True})
    expect("rc1 intake full READY",
           evaluate_intake(IntakeEvidence(**full))["verdict"]
           == "READY_FOR_CANDIDATE_QA")
    for field, bad in (("artifact_crc_ok", "false"),
                       ("manifest_match", 1), ("lut_integrity_ok", "true"),
                       ("manifest_extra_missing", False),
                       ("manifest_extra_missing", "0"),
                       ("harness_35_cases_passed", "35"),
                       ("harness_35_cases_passed", True),
                       ("checkpoint_id", 123), ("artifact_name", "")):
        ev = IntakeEvidence(**{**full, field: bad})
        expect(f"rc1 {field}={bad!r} BLOCKED",
               evaluate_intake(ev)["verdict"] == "BLOCKED")
    ev = IntakeEvidence(**{**full, "pending_ids_reconciled":
                           {"ID03": "true", "ID14": True, "ID15": 1}})
    expect("rc1 pending truthy strings stay pending",
           evaluate_intake(ev)["pending_reconciliation"] == ["ID03", "ID15"])

    # --- envelope strict types ---
    from datetime import datetime, timezone
    env = make_envelope({"a": 1}, started_at=datetime.now(timezone.utc))
    expect("envelope valid", verify_envelope(env) == {"a": 1})
    for field, bad in (("run_id", 1), ("payload", []),
                       ("payload_sha256", None), ("finished_at", 0)):
        try:
            verify_envelope({**env, field: bad})
            FAILURES.append(f"envelope {field}={bad!r} did not raise")
        except BlockedError:
            pass
        globals()["COUNT"] += 1

    print(f"schema negative tests: {COUNT - len(FAILURES)}/{COUNT} ok")
    for f in FAILURES:
        print("FAIL:", f)
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
