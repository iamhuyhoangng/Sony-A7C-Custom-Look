"""Explicit fail-closed checks for harness_v2.

Every oracle check goes through :func:`check` / :func:`require_fields`,
which raise :class:`CheckFailure` unconditionally.  Nothing here relies
on the interpreter's optimisable statement form, so ``python -O`` cannot
strip a check (the runner additionally refuses to run at all under
``-O``/``PYTHONOPTIMIZE`` -- see runner.guard_optimized).
Stdlib only.
"""

from __future__ import annotations


class CheckFailure(Exception):
    """A contract/oracle check failed. Runner maps this to FAIL."""


class BlockedError(Exception):
    """The run must not produce a PASS verdict (optimised mode, stale
    result, not-run, missing candidate, ...). Runner/selftest map this
    to BLOCKED with a nonzero exit."""


def check(condition, message="check failed") -> None:
    if not condition:
        raise CheckFailure(str(message))


def require_fields(resp, fields, where: str) -> dict:
    """resp must be a dict containing every field; missing != assumed."""
    if not isinstance(resp, dict):
        raise CheckFailure(
            f"{where}: response is not a dict: {type(resp).__name__} {resp!r:.300}")
    missing = [f for f in fields if f not in resp]
    if missing:
        raise CheckFailure(
            f"{where}: missing required field(s) {missing} in {resp!r:.400}")
    return resp


def require_ok(resp, where: str, fields=()) -> dict:
    require_fields(resp, ("ok",) + tuple(fields), where)
    if type(resp["ok"]) is not bool:
        raise CheckFailure(f"{where}: 'ok' is not a bool: {resp!r:.300}")
    if not resp["ok"]:
        raise CheckFailure(f"{where}: expected ok, got failure {resp!r:.400}")
    return resp


def require_fail(resp, where: str, code: str | None = None) -> dict:
    require_fields(resp, ("ok", "error_code", "message"), where)
    if type(resp["ok"]) is not bool:
        raise CheckFailure(f"{where}: 'ok' is not a bool: {resp!r:.300}")
    if resp["ok"]:
        raise CheckFailure(
            f"{where}: expected failure {code}, got success {resp!r:.400}")
    if not isinstance(resp["error_code"], str) or not resp["error_code"]:
        raise CheckFailure(f"{where}: bad error_code in {resp!r:.300}")
    if not isinstance(resp["message"], str):
        raise CheckFailure(f"{where}: 'message' is not a str in {resp!r:.300}")
    if code is not None and resp["error_code"] != code:
        raise CheckFailure(
            f"{where}: expected error_code {code}, got {resp!r:.400}")
    return resp
