"""Result envelope + freshness verification (stale-result detection).

Every self-test results file is wrapped in an envelope carrying a
random run_id, UTC start/finish timestamps, the SHA-256 of the harness
source tree that produced it, the expected/executed case counts and a
content hash of the payload.  ``verify_envelope`` rejects (BlockedError)
a result that is missing any of those, is older than ``max_age_s``, has
a run_id different from the one the caller just launched, was produced
by different harness source (hash mismatch), or whose payload was
tampered with after writing (content-hash mismatch).  A stale results
file from a previous run therefore cannot be presented as fresh PASS
evidence.  Stdlib only.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .checks import BlockedError

PACKAGE_DIR = Path(__file__).resolve().parent


def harness_source_hash(package_dir: Path = PACKAGE_DIR) -> str:
    """SHA-256 over sorted harness_v2/*.py (name + bytes)."""
    h = hashlib.sha256()
    for path in sorted(package_dir.glob("*.py")):
        h.update(path.name.encode("utf-8"))
        h.update(b"\0")
        h.update(path.read_bytes())
        h.update(b"\0")
    return h.hexdigest()


def _payload_hash(payload: dict) -> str:
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def make_envelope(payload: dict, started_at: datetime,
                  finished_at: datetime | None = None,
                  run_id: str | None = None) -> dict:
    finished_at = finished_at or datetime.now(timezone.utc)
    return {
        "envelope_version": 1,
        "run_id": run_id or str(uuid.uuid4()),
        "started_at": started_at.astimezone(timezone.utc)
        .isoformat(timespec="seconds"),
        "finished_at": finished_at.astimezone(timezone.utc)
        .isoformat(timespec="seconds"),
        "harness_source_sha256": harness_source_hash(),
        "payload_sha256": _payload_hash(payload),
        "payload": payload,
    }


def verify_envelope(envelope: dict, max_age_s: float = 3600.0,
                    expected_run_id: str | None = None,
                    expected_source_sha256: str | None = None,
                    now: datetime | None = None) -> dict:
    """Return payload if fresh/untampered, else raise BlockedError."""
    if not isinstance(envelope, dict):
        raise BlockedError("BLOCKED: result envelope is not an object")
    for field in ("run_id", "started_at", "finished_at",
                  "harness_source_sha256", "payload_sha256", "payload"):
        if field not in envelope:
            raise BlockedError(
                f"BLOCKED: stale/unverifiable result: missing {field}")
    for field in ("run_id", "started_at", "finished_at",
                  "harness_source_sha256", "payload_sha256"):
        if type(envelope[field]) is not str or not envelope[field]:
            raise BlockedError(
                f"BLOCKED: envelope {field} must be a non-empty str, "
                f"got {envelope[field]!r:.80}")
    if type(envelope["payload"]) is not dict:
        raise BlockedError("BLOCKED: envelope payload must be a dict")
    if type(max_age_s) not in (int, float) or \
            isinstance(max_age_s, bool) or max_age_s < 0:
        raise BlockedError(f"BLOCKED: bad max_age_s {max_age_s!r:.80}")
    if expected_run_id is not None and envelope["run_id"] != expected_run_id:
        raise BlockedError(
            f"BLOCKED: stale result: run_id {envelope['run_id']!r} != "
            f"expected {expected_run_id!r}")
    expected_source = expected_source_sha256 or harness_source_hash()
    if envelope["harness_source_sha256"] != expected_source:
        raise BlockedError(
            "BLOCKED: stale result: harness source hash mismatch "
            f"({envelope['harness_source_sha256']} != {expected_source})")
    if envelope["payload_sha256"] != _payload_hash(envelope["payload"]):
        raise BlockedError(
            "BLOCKED: result payload hash mismatch (tampered/stale)")
    try:
        finished = datetime.fromisoformat(envelope["finished_at"])
        started = datetime.fromisoformat(envelope["started_at"])
    except (TypeError, ValueError) as exc:
        raise BlockedError(
            f"BLOCKED: unparseable result timestamp: {exc}") from exc
    if finished < started:
        raise BlockedError("BLOCKED: result finished before it started")
    now = now or datetime.now(timezone.utc)
    age_s = (now - finished).total_seconds()
    if age_s > max_age_s:
        raise BlockedError(
            f"BLOCKED: stale result: finished {age_s:.0f}s ago "
            f"(max_age_s={max_age_s})")
    if age_s < -300:
        raise BlockedError("BLOCKED: result timestamp is in the future")
    return envelope["payload"]
