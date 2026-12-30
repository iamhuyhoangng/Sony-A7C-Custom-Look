"""Adversarial adapter tests (harness_v2).

Each scenario is a deliberately dishonest/broken adapter (or a broken
run/result) that a naive harness might PASS.  ``detected`` means the
hardened harness refused it: targeted case FAIL/ERROR, transport error,
or BLOCKED gate -- never PASS.  The self-test requires every scenario
detected.  Stdlib only; no candidate code.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import fixtures as fx
from .adapter import CliAdapter, TransportError, canonical_digest, \
    output_pixels_sha256, sha256_hex
from .cases import CASES
from .checks import BlockedError
from .envelope import harness_source_hash, make_envelope, verify_envelope
from .reference_mock import ReferenceMock
from .runner import acceptance_gate, guard_optimized, run_cases

QA_ROOT = Path(__file__).resolve().parent.parent
PACKAGE_DIR = Path(__file__).resolve().parent
ALL_CASE_IDS = [c.case_id for c in CASES]


class _Wrapper:
    """Delegate everything to a fresh reference mock unless overridden."""

    def __init__(self):
        self._inner = ReferenceMock()

    def __getattr__(self, name):
        return getattr(self._inner, name)


class _MissingCapability(_Wrapper):
    def hello(self):
        r = self._inner.hello()
        r["capabilities"] = [c for c in r["capabilities"]
                             if c != "render_liveview_jpeg"]
        return r


class _MissingMethod(_Wrapper):
    def __getattr__(self, name):
        if name == "render":
            raise AttributeError(name)
        return getattr(self._inner, name)


class _SuccessNoExecute(_Wrapper):
    """Returns plausible ok responses without executing anything."""

    def import_lut(self, session_id, look_id, data_b64, declared_sha256,
                   declared_grid):
        st = self._inner.get_state(session_id)
        gen = st["generation"] + 1
        return {"ok": True, "look_id": look_id,
                "lut_sha256": declared_sha256, "grid_size": declared_grid,
                "generation": gen,
                "state_digest": canonical_digest({
                    "look_id": look_id, "lut_sha256": declared_sha256,
                    "grid_size": declared_grid, "generation": gen})}

    def switch_look(self, session_id, look_id):
        st = dict(self._inner.get_state(session_id))
        st["look_id"] = look_id
        st["generation"] += 1
        st["state_digest"] = canonical_digest({
            "look_id": st["look_id"], "lut_sha256": st["lut_sha256"],
            "grid_size": st["grid_size"], "generation": st["generation"]})
        return st


class _MetadataOkDataWrong(_Wrapper):
    def validate_metadata(self, session_id, metadata):
        return {"ok": True}  # always ok, whatever the metadata

    def capture_snapshot(self, session_id, image_id):
        r = self._inner.capture_snapshot(session_id, image_id)
        if r["ok"]:
            r["snapshot"] = {**r["snapshot"], "metadata": {
                **r["snapshot"]["metadata"], "firmware": "9.9-wrong"}}
        return r

    def render(self, session_id, surface, image_id, pixels, metadata):
        r = self._inner.render(session_id, surface, image_id, pixels,
                               metadata)
        if r["ok"]:
            wrong = [[255 - c for c in px] for px in r["pixels"]]
            r["pixels"] = wrong
            r["output_sha256"] = output_pixels_sha256(wrong)
        return r


class _FixedFixture(_Wrapper):
    """Always returns the same canned fixture data, ignoring inputs."""

    def import_lut(self, session_id, look_id, data_b64, declared_sha256,
                   declared_grid):
        canned = fx.fixture_bytes("identity_17")
        st = self._inner.get_state(session_id)
        gen = st["generation"] + 1
        return {"ok": True, "look_id": look_id,
                "lut_sha256": sha256_hex(canned), "grid_size": 17,
                "generation": gen,
                "state_digest": canonical_digest({
                    "look_id": look_id, "lut_sha256": sha256_hex(canned),
                    "grid_size": 17, "generation": gen})}

    def render(self, session_id, surface, image_id, pixels, metadata):
        snap = self._inner.capture_snapshot(session_id, image_id)["snapshot"]
        return {"ok": True, "surface": surface,
                "pixels": copy.deepcopy(fx.EXAMPLE_PIXELS),
                "output_sha256": output_pixels_sha256(fx.EXAMPLE_PIXELS),
                "snapshot": snap}


def _stripper(method: str, field: str):
    class _Strip(_Wrapper):
        pass

    def stripped(self, *args, **kwargs):
        r = getattr(self._inner, method)(*args, **kwargs)
        if isinstance(r, dict):
            r = {k: v for k, v in r.items() if k != field}
            if method == "capture_snapshot" and "snapshot" in r:
                pass
        return r
    setattr(_Strip, method, stripped)
    return _Strip


def _case_detected(factory, case_id: str) -> tuple[bool, str]:
    [result] = run_cases(factory, case_ids=[case_id])
    return (result["status"] in ("FAIL", "ERROR"),
            f"{case_id} -> {result['status']}: {result['error']}")


def _cli_detected(code: str, timeout_s: float = 1.0) -> tuple[bool, str]:
    adapter = CliAdapter([sys.executable, "-c", code], timeout_s=timeout_s)
    started = time.monotonic()
    try:
        resp = adapter.hello()
        return False, f"hello unexpectedly returned {resp!r:.200}"
    except TransportError as exc:
        elapsed = time.monotonic() - started
        return elapsed < 10, f"{type(exc).__name__} after {elapsed:.2f}s: {exc}"
    finally:
        adapter.close()


def run_adversarial_suite() -> dict:
    rows: list[dict] = []

    def add(sid, category, desc, detected, detail):
        rows.append({"id": sid, "category": category,
                     "description": desc, "detected": bool(detected),
                     "detail": str(detail)[:600]})

    # Missing capability / method
    d, detail = _case_detected(lambda: _MissingCapability(), "HELLO-01")
    add("ADV-CAPABILITY-HELLO", "missing_capability",
        "hello omits render_liveview_jpeg capability", d, detail)
    d, detail = _case_detected(lambda: _MissingMethod(), "HELLO-01")
    add("ADV-CAPABILITY-METHOD", "missing_capability",
        "adapter object has no render method", d, detail)

    # Success without executing (side-effect verification)
    d, detail = _case_detected(lambda: _SuccessNoExecute(), "LUT-VALID-17")
    add("ADV-NOEXEC-IMPORT", "success_no_execute",
        "import_lut ok but state unchanged", d, detail)
    d, detail = _case_detected(
        lambda: _SuccessNoExecute(), "LOOK-SWITCH-DURING-PROCESSING")
    add("ADV-NOEXEC-SWITCH", "success_no_execute",
        "switch_look ok but state unchanged (seeded via real import path "
        "is also faked, so detection may occur at import)", d, detail)
    # Isolate switch: real import, fake switch only.
    class _FakeSwitchOnly(_Wrapper):
        switch_look = _SuccessNoExecute.switch_look
    d, detail = _case_detected(
        lambda: _FakeSwitchOnly(), "LOOK-SWITCH-DURING-PROCESSING")
    add("ADV-NOEXEC-SWITCH-ONLY", "success_no_execute",
        "real imports, switch_look ok but does not execute", d, detail)

    # Metadata ok / data wrong
    d, detail = _case_detected(lambda: _MetadataOkDataWrong(),
                               "METADATA-MISMATCH")
    add("ADV-META-ALWAYS-OK", "metadata_ok_data_wrong",
        "validate_metadata always ok", d, detail)
    d, detail = _case_detected(lambda: _MetadataOkDataWrong(),
                               "SNAPSHOT-CONSISTENCY")
    add("ADV-META-SNAPSHOT-WRONG", "metadata_ok_data_wrong",
        "snapshot metadata firmware wrong despite ok", d, detail)
    d, detail = _case_detected(lambda: _MetadataOkDataWrong(),
                               "LIVEVIEW-JPEG-SYNC")
    add("ADV-DATA-RENDER-WRONG", "metadata_ok_data_wrong",
        "render ok with inverted pixels and self-consistent hash", d, detail)

    # Fixed-fixture returns
    d, detail = _case_detected(lambda: _FixedFixture(), "LUT-VALID-33")
    add("ADV-FIXED-IMPORT", "fixed_fixture_return",
        "import always returns identity_17 hash/grid", d, detail)
    d, detail = _case_detected(lambda: _FixedFixture(), "LIVEVIEW-JPEG-SYNC")
    add("ADV-FIXED-RENDER", "fixed_fixture_return",
        "render always returns canned EXAMPLE_PIXELS", d, detail)

    # Missing required fields
    for sid, method, field, case_id in [
            ("ADV-FIELD-SESSION-ID", "create_session", "session_id",
             "LUT-VALID-17"),
            ("ADV-FIELD-STATE-DIGEST", "get_state", "state_digest",
             "LUT-VALID-17"),
            ("ADV-FIELD-SNAPSHOT", "capture_snapshot", "snapshot",
             "SNAPSHOT-CONSISTENCY"),
            ("ADV-FIELD-PIXELS", "render", "pixels", "LIVEVIEW-JPEG-SYNC"),
            ("ADV-FIELD-ERROR-CODE", "switch_look", "error_code",
             "LOOK-SWITCH"),
            ("ADV-FIELD-CAPABILITIES", "hello", "capabilities", "HELLO-01")]:
        d, detail = _case_detected(_stripper(method, field), case_id)
        add(sid, "missing_required_fields",
            f"{method} response missing {field}", d, detail)

    # CLI timeout / crash / malformed JSON
    d, detail = _cli_detected("import time; time.sleep(30)", timeout_s=0.5)
    add("ADV-CLI-TIMEOUT", "cli_timeout",
        "CLI adapter hangs; per-call timeout must fire and kill it",
        d, detail)
    d, detail = _cli_detected("import sys; sys.exit(3)")
    add("ADV-CLI-CRASH", "process_crash",
        "CLI adapter exits immediately", d, detail)
    d, detail = _cli_detected(
        "import sys; sys.stdin.readline(); sys.exit(4)")
    add("ADV-CLI-CRASH-MIDCALL", "process_crash",
        "CLI adapter crashes after reading the request", d, detail)
    for sid, code, desc in [
            ("ADV-CLI-NOT-JSON", "print('not json at all')",
             "stdout is not JSON"),
            ("ADV-CLI-NAN", "print('{\"ok\": true, \"x\": NaN}')",
             "non-strict JSON NaN token"),
            ("ADV-CLI-ARRAY", "print('[1, 2, 3]')",
             "response is a JSON array, not object"),
            ("ADV-CLI-OK-STRING", "print('{\"ok\": \"yes\"}')",
             "ok is a string, not bool"),
            ("ADV-CLI-BAD-ERROR-CODE",
             "print('{\"ok\": false, \"error_code\": \"NOPE\", "
             "\"message\": \"x\"}')",
             "unknown error_code outside closed set"),
            ("ADV-CLI-EMPTY-LINE", "print()",
             "empty response line")]:
        d, detail = _cli_detected(code)
        add(sid, "malformed_json", desc, d, detail)

    # Not-run detection (executed count)
    gate = acceptance_gate([], ALL_CASE_IDS, "adversarial-empty")
    add("ADV-NOTRUN-EMPTY", "not_run_detection",
        "zero executed cases cannot PASS",
        gate["verdict"] != "PASS", gate)
    subset = run_cases(lambda: ReferenceMock(), case_ids=["HELLO-01"])
    gate = acceptance_gate(subset, ALL_CASE_IDS, "adversarial-subset")
    add("ADV-NOTRUN-SUBSET", "not_run_detection",
        "1/35 executed (all PASS) cannot PASS the full gate",
        gate["verdict"] != "PASS" and gate["executed_count"] == 1, gate)
    empty_sel = run_cases(lambda: ReferenceMock(), case_ids=[])
    gate = acceptance_gate(empty_sel, ALL_CASE_IDS, "adversarial-empty-sel")
    add("ADV-NOTRUN-EMPTY-SELECTION", "not_run_detection",
        "empty case selection executes 0 and cannot PASS",
        empty_sel == [] and gate["verdict"] != "PASS", gate)
    try:
        run_cases(lambda: ReferenceMock(),
                  case_ids=["HELLO-01", "HELLO-01"])
        add("ADV-NOTRUN-DUPLICATE", "not_run_detection",
            "duplicate case selection refused", False, "no error raised")
    except BlockedError as exc:
        add("ADV-NOTRUN-DUPLICATE", "not_run_detection",
            "duplicate case selection refused", True, exc)
    fabricated = [{"case_id": i, "status": "PASS", "executed": False}
                  for i in ALL_CASE_IDS]
    gate = acceptance_gate(fabricated, ALL_CASE_IDS, "adversarial-fabricated")
    add("ADV-NOTRUN-FABRICATED", "not_run_detection",
        "fabricated PASS rows with executed=False cannot PASS",
        gate["verdict"] != "PASS" and gate["executed_count"] == 0, gate)

    # Stale result (run-id / timestamp / hash)
    now = datetime.now(timezone.utc)
    env = make_envelope({"verdict": "PASS"}, started_at=now)
    try:
        verify_envelope(env, expected_run_id=env["run_id"])
        fresh_ok = True
    except BlockedError:
        fresh_ok = False
    add("ADV-STALE-FRESH-OK", "stale_result",
        "fresh envelope with matching run-id/hash verifies", fresh_ok,
        env["run_id"])
    for sid, desc, mutate, kwargs in [
            ("ADV-STALE-RUN-ID", "run_id from a previous run",
             lambda e: e, {"expected_run_id": "previous-run-id"}),
            ("ADV-STALE-SOURCE-HASH", "harness source hash mismatch",
             lambda e: {**e, "harness_source_sha256": "0" * 64}, {}),
            ("ADV-STALE-PAYLOAD-TAMPER", "payload tampered after writing",
             lambda e: {**e, "payload": {"verdict": "PASS", "extra": 1}},
             {}),
            ("ADV-STALE-MISSING-FIELD", "envelope missing run_id",
             lambda e: {k: v for k, v in e.items() if k != "run_id"}, {})]:
        try:
            verify_envelope(mutate(copy.deepcopy(env)), **kwargs)
            add(sid, "stale_result", desc, False, "verify accepted it")
        except BlockedError as exc:
            add(sid, "stale_result", desc, True, exc)
    old = make_envelope({"verdict": "PASS"},
                        started_at=now - timedelta(days=2),
                        finished_at=now - timedelta(days=2))
    try:
        verify_envelope(old, max_age_s=3600)
        add("ADV-STALE-TIMESTAMP", "stale_result",
            "result finished 2 days ago", False, "verify accepted it")
    except BlockedError as exc:
        add("ADV-STALE-TIMESTAMP", "stale_result",
            "result finished 2 days ago", True, exc)

    # Optimised interpreter: unit guard + real subprocesses
    for sid, desc, kwargs in [
            ("ADV-OPT-GUARD-DEBUG", "guard with __debug__ False",
             {"debug": False, "optimize": 1, "environ": {}}),
            ("ADV-OPT-GUARD-ENV", "guard with PYTHONOPTIMIZE=1",
             {"debug": True, "optimize": 0,
              "environ": {"PYTHONOPTIMIZE": "1"}})]:
        try:
            guard_optimized(**kwargs)
            add(sid, "optimized_mode", desc, False, "guard did not raise")
        except BlockedError as exc:
            add(sid, "optimized_mode", desc, True, exc)
    results_path = PACKAGE_DIR / "results.json"
    before = (hashlib.sha256(results_path.read_bytes()).hexdigest()
              if results_path.exists() else None)
    for sid, argv, extra_env in [
            ("ADV-OPT-SUBPROCESS-DASH-O",
             [sys.executable, "-O", "-m", "harness_v2.selftest"], {}),
            ("ADV-OPT-SUBPROCESS-ENV",
             [sys.executable, "-m", "harness_v2.selftest"],
             {"PYTHONOPTIMIZE": "1"})]:
        env_clean = {k: v for k, v in os.environ.items()
                     if k != "PYTHONOPTIMIZE"}
        env_clean.update(extra_env)
        proc = subprocess.run(argv, cwd=str(QA_ROOT), env=env_clean,
                              capture_output=True, text=True, timeout=120)
        after = (hashlib.sha256(results_path.read_bytes()).hexdigest()
                 if results_path.exists() else None)
        detected = (proc.returncode != 0
                    and "BLOCKED" in (proc.stdout + proc.stderr)
                    and after == before)
        add(sid, "optimized_mode",
            f"{' '.join(argv[1:])} must exit nonzero/BLOCKED and not "
            f"write/overwrite results.json", detected,
            f"rc={proc.returncode} out={proc.stdout.strip()[:200]} "
            f"err={proc.stderr.strip()[:200]} results_unchanged="
            f"{after == before}")

    # No optimisable check statements remain in harness_v2 source.
    assert_nodes = 0
    check_calls = 0
    for path in sorted(PACKAGE_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                assert_nodes += 1
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                    and node.func.id == "check":
                check_calls += 1
    add("ADV-NO-ASSERT-STATEMENTS", "optimized_mode",
        "AST scan: zero assert statements in harness_v2/*.py; oracle "
        "checks are explicit check() calls",
        assert_nodes == 0 and check_calls > 0,
        f"assert_nodes={assert_nodes} check_calls={check_calls} "
        f"source_sha256={harness_source_hash()}")

    detected = sum(1 for r in rows if r["detected"] is True)
    return {
        "kind": "adversarial_adapter_tests",
        "total": len(rows), "detected": detected,
        "undetected": [r["id"] for r in rows if r["detected"] is not True],
        "all_detected": detected == len(rows),
        "scenarios": rows,
    }
