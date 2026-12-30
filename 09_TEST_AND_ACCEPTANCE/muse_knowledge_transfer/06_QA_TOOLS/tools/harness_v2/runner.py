"""Case runner (harness_v2, hardened).

Fail-closed rules:
- Refuses to run at all under ``python -O`` / ``PYTHONOPTIMIZE``
  (``__debug__`` False or optimize flag set): raises BlockedError, so no
  PASS verdict can be produced by an optimised interpreter.  (v2 cases
  use explicit check() calls anyway; this is defence in depth.)
- Every adapter from the factory is wrapped in ValidatingAdapter
  (required methods/fields, capabilities, digest/hash consistency,
  side-effect verification).
- Executed count is tracked explicitly.  ``acceptance_gate`` only
  returns PASS when executed == expected > 0, there are no duplicate or
  missing case ids, and every executed case PASSed.  Zero/subset runs
  are NOT_RUN/BLOCKED, never PASS.
- Result rows are schema-validated BEFORE any aggregation (Astra P0
  2026-12-29): ``executed`` must be a real bool and only ``executed is
  True`` counts as executed -- truthy values such as "false"/"true"/1
  are rejected, never counted.  ``status`` must be a known status string
  consistent with ``executed``; missing/wrong-typed fields, duplicate
  expected ids and contradictory rows make the gate BLOCKED.
- A case PASS means only that the adapter under test satisfied that
  case; callers label whose results these are (self-test vs candidate
  are strictly separate -- see selftest.py).
Stdlib only.
"""

from __future__ import annotations

import json
import os
import sys
import time
import traceback
from datetime import datetime, timezone
from typing import Callable

from .adapter import ValidatingAdapter
from .cases import CASES, CASES_BY_ID
from .checks import BlockedError, CheckFailure


def guard_optimized(debug: bool | None = None,
                    optimize: int | None = None,
                    environ: dict | None = None) -> None:
    """Raise BlockedError if running under -O / PYTHONOPTIMIZE.
    Parameters are injectable for adversarial tests; defaults read the
    real interpreter state."""
    if debug is None:
        debug = __debug__
    if optimize is None:
        optimize = sys.flags.optimize
    if environ is None:
        environ = os.environ
    env_opt = environ.get("PYTHONOPTIMIZE", "")
    if (not debug) or optimize > 0 or env_opt not in ("", "0"):
        raise BlockedError(
            "BLOCKED: refusing to run/pass under optimised interpreter "
            f"(__debug__={debug}, sys.flags.optimize={optimize}, "
            f"PYTHONOPTIMIZE={env_opt!r}); rerun without -O")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run_cases(factory: Callable, case_ids: list[str] | None = None,
              validate: bool = True) -> list[dict]:
    guard_optimized()
    if case_ids is not None:
        unknown = [i for i in case_ids if i not in CASES_BY_ID]
        if unknown:
            raise BlockedError(f"BLOCKED: unknown case id(s) {unknown}")
        if len(set(case_ids)) != len(case_ids):
            raise BlockedError("BLOCKED: duplicate case id(s) in selection")
        selected = [CASES_BY_ID[i] for i in case_ids]
    else:
        selected = list(CASES)
    results = []
    for case in selected:
        started = time.monotonic()
        started_at = _utc_now()
        created: list = []

        def tracking_factory(_f=factory, _created=created):
            adapter = _f()
            if validate:
                adapter = ValidatingAdapter(adapter)
            _created.append(adapter)
            return adapter

        evidence: dict = {}
        try:
            evidence = case.fn(tracking_factory)
            if not isinstance(evidence, dict):
                raise CheckFailure(
                    f"case returned non-dict evidence {evidence!r:.200}")
            json.dumps(evidence, allow_nan=False)
            status, error = "PASS", None
        except CheckFailure as exc:
            evidence, status, error = {}, "FAIL", f"CheckFailure: {exc}"
        except AssertionError as exc:
            evidence, status, error = {}, "FAIL", f"AssertionError: {exc}"
        except BlockedError:
            raise
        except Exception as exc:
            evidence, status = {}, "ERROR"
            error = f"{type(exc).__name__}: {exc}"
            traceback.print_exc()
        finally:
            for adapter in created:
                close = getattr(adapter, "close", None)
                if callable(close):
                    try:
                        close()
                    except Exception:
                        pass
        results.append({
            "case_id": case.case_id, "category": case.category,
            "description": case.description, "expected": case.expected,
            "expected_error_code": case.expected_error_code,
            "state_preserved_on_failure": case.state_preserved_on_failure,
            "status": status, "error": error, "evidence": evidence,
            "executed": True, "started_at": started_at,
            "finished_at": _utc_now(),
            "duration_s": round(time.monotonic() - started, 4),
        })
    return results


VALID_STATUSES = ("PASS", "FAIL", "ERROR", "BLOCKED", "NOT_RUN")
# status -> the only executed value consistent with it.  A case that ran
# ends PASS/FAIL/ERROR; a case that did not run is BLOCKED/NOT_RUN.
_EXECUTED_FOR_STATUS = {"PASS": True, "FAIL": True, "ERROR": True,
                        "BLOCKED": False, "NOT_RUN": False}
_RESULT_FIELDS = ("case_id", "category", "description", "expected",
                  "expected_error_code", "state_preserved_on_failure",
                  "status", "error", "evidence", "executed",
                  "started_at", "finished_at", "duration_s")


def validate_result(r) -> list[str]:
    """Full-schema validation of one result row. Returns error strings;
    empty list = valid. No truthiness: types are checked exactly."""
    if type(r) is not dict:
        return [f"result row is not a dict: {type(r).__name__}"]
    errs = [f"missing field {f!r}" for f in _RESULT_FIELDS if f not in r]
    if errs:
        return errs
    for f in ("case_id", "category", "description", "expected",
              "started_at", "finished_at"):
        if type(r[f]) is not str or not r[f]:
            errs.append(f"{f} must be a non-empty str, got {r[f]!r:.80}")
    if r["expected_error_code"] is not None and \
            type(r["expected_error_code"]) is not str:
        errs.append(f"expected_error_code must be str|None, got "
                    f"{r['expected_error_code']!r:.80}")
    if r["state_preserved_on_failure"] is not None and \
            type(r["state_preserved_on_failure"]) is not bool:
        errs.append("state_preserved_on_failure must be bool|None, got "
                    f"{r['state_preserved_on_failure']!r:.80}")
    if type(r["status"]) is not str or r["status"] not in VALID_STATUSES:
        errs.append(f"status must be one of {VALID_STATUSES}, got "
                    f"{r['status']!r:.80}")
    if type(r["executed"]) is not bool:
        errs.append(f"executed must be a real bool, got "
                    f"{type(r['executed']).__name__} {r['executed']!r:.80}")
    elif type(r["status"]) is str and r["status"] in VALID_STATUSES and \
            r["executed"] is not _EXECUTED_FOR_STATUS[r["status"]]:
        errs.append(f"contradictory status/executed: status="
                    f"{r['status']!r} executed={r['executed']!r}")
    if r["error"] is not None and type(r["error"]) is not str:
        errs.append(f"error must be str|None, got {r['error']!r:.80}")
    if type(r["status"]) is str and r["status"] == "PASS" and \
            r["error"] is not None:
        errs.append("contradictory PASS row carrying an error")
    if type(r["evidence"]) is not dict:
        errs.append(f"evidence must be a dict, got "
                    f"{type(r['evidence']).__name__}")
    if type(r["duration_s"]) not in (int, float) or \
            isinstance(r["duration_s"], bool) or r["duration_s"] < 0:
        errs.append(f"duration_s must be a number >= 0, got "
                    f"{r['duration_s']!r:.80}")
    return errs


def _validate_all(results) -> list[str]:
    if type(results) is not list:
        return [f"results must be a list, got {type(results).__name__}"]
    errs = []
    for i, r in enumerate(results):
        errs += [f"row {i}: {e}" for e in validate_result(r)]
    return errs


def summarise(results: list[dict]) -> dict:
    """Counts over schema-valid rows only; invalid input is rejected
    (BlockedError), never silently aggregated by truthiness."""
    errs = _validate_all(results)
    if errs:
        raise BlockedError("BLOCKED: invalid result row(s): "
                           + "; ".join(errs[:10]))
    counts = {"total": len(results), "executed": 0, "PASS": 0, "FAIL": 0,
              "ERROR": 0, "BLOCKED": 0, "NOT_RUN": 0}
    for r in results:
        if r["executed"] is True:
            counts["executed"] += 1
        counts[r["status"]] += 1
    return counts


def acceptance_gate(results: list[dict], expected_case_ids: list[str],
                    label: str) -> dict:
    """PASS only if every expected case was executed exactly once and
    PASSed, on schema-valid rows. Anything else is
    BLOCKED/NOT_RUN/FAIL -- never PASS."""
    reasons = []
    if type(label) is not str or not label:
        reasons.append(f"label must be a non-empty str, got {label!r:.80}")
    if type(expected_case_ids) is not list or \
            any(type(i) is not str or not i for i in expected_case_ids):
        reasons.append("expected_case_ids must be a list of non-empty str")
        expected = []
    else:
        expected = list(expected_case_ids)
        if len(set(expected)) != len(expected):
            reasons.append("duplicate id(s) in expected_case_ids")
    schema_errs = _validate_all(results)
    if schema_errs:
        reasons.append("invalid result row(s): "
                       + "; ".join(schema_errs[:10]))
    valid = [r for r in results if not validate_result(r)] \
        if type(results) is list else []
    seen = [r["case_id"] for r in valid]
    executed = [r for r in valid if r["executed"] is True]
    counts = {"total": len(valid), "executed": len(executed),
              "PASS": 0, "FAIL": 0, "ERROR": 0, "BLOCKED": 0, "NOT_RUN": 0}
    for r in valid:
        counts[r["status"]] += 1
    if not expected:
        reasons.append("expected case set is empty")
    if len(seen) != len(set(seen)):
        reasons.append("duplicate case results")
    missing = [i for i in expected if i not in seen]
    extra = [i for i in seen if i not in set(expected)]
    if missing:
        reasons.append(f"not-run/missing case(s): {missing}")
    if extra:
        reasons.append(f"unexpected case(s): {extra}")
    if len(executed) != len(expected):
        reasons.append(
            f"executed count {len(executed)} != expected {len(expected)}")
    not_pass = [r["case_id"] for r in valid if r["status"] != "PASS"]
    if not_pass:
        reasons.append(f"non-PASS case(s): {not_pass}")
    if reasons:
        if schema_errs or not expected or not executed:
            verdict = "BLOCKED"
        elif (missing or len(executed) != len(expected)) and \
                counts["FAIL"] == 0 and counts["ERROR"] == 0:
            verdict = "NOT_RUN"
        else:
            verdict = "FAIL"
        return {"label": label, "verdict": verdict, "counts": counts,
                "expected_count": len(expected),
                "executed_count": len(executed), "reasons": reasons}
    return {"label": label, "verdict": "PASS", "counts": counts,
            "expected_count": len(expected),
            "executed_count": len(executed), "reasons": []}
