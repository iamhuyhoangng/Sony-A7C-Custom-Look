"""RC2.1 Section III — Isolated Single-Variable Owner Sign-Off Negative Tests.

Uses a test-only valid fixture signer ("TEST_FIXTURE_SIGNER") in memory/temp
ONLY — NEVER creates a real approval, NEVER signs for William, and confirms
GATE-02 on real repo state remains NO-GO.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

S8_ROOT = Path(__file__).resolve().parent
REPO_ROOT = S8_ROOT.parent
STAGING_ROOT = S8_ROOT / "staging_integrated"

for _p in (S8_ROOT, S8_ROOT / "intake_sandbox", STAGING_ROOT, REPO_ROOT):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import intake_gate02_runner as gate02

_FIXTURE_SIGNER = "TEST_FIXTURE_SIGNER"
_FIXTURE_CKPT = "478f229aeed2ca1bf697bd5e7727730a13b6466b"
_FIXTURE_MSHA = "01a91a934b83d61a444f3319c828e521d6f073acc8d3cd76dc0b3a852f4e173b"
_FIXTURE_SCOPE = "GATE-02-INTAKE"

_COLS = [
    "id",
    "function",
    "status",
    "owner_sign_off",
    "sign_off_signer",
    "sign_off_checkpoint_sha",
    "sign_off_manifest_sha256",
    "sign_off_scope",
]


def _make_fixture_rows(**overrides) -> list[dict[str, str]]:
    row = {
        "id": "ID01",
        "function": "Creative Look selector",
        "status": "ready",
        "owner_sign_off": "OWNER_SIGNED_OFF",
        "sign_off_signer": _FIXTURE_SIGNER,
        "sign_off_checkpoint_sha": _FIXTURE_CKPT,
        "sign_off_manifest_sha256": _FIXTURE_MSHA,
        "sign_off_scope": _FIXTURE_SCOPE,
    }
    row.update(overrides)
    return [row]


def test_signoff_isolated_1_wrong_checkpoint_reaches_checkpoint_validation():
    """Valid fixture signer + wrong checkpoint -> rejected specifically for checkpoint mismatch."""
    rows = _make_fixture_rows(sign_off_checkpoint_sha="a" * 40)
    ok, msg = gate02.verify_owner_sign_off(
        rows,
        _COLS,
        expected_checkpoint_sha=_FIXTURE_CKPT,
        expected_manifest_sha256=_FIXTURE_MSHA,
        expected_scope=_FIXTURE_SCOPE,
    )
    assert ok is False
    assert "checkpoint_sha mismatch" in msg
    assert "signer" not in msg.lower()


def test_signoff_isolated_2_wrong_scope_reaches_scope_validation():
    """Valid fixture signer + wrong scope -> rejected specifically for scope mismatch."""
    rows = _make_fixture_rows(sign_off_scope="WRONG-SCOPE-RC21")
    ok, msg = gate02.verify_owner_sign_off(
        rows,
        _COLS,
        expected_checkpoint_sha=_FIXTURE_CKPT,
        expected_manifest_sha256=_FIXTURE_MSHA,
        expected_scope=_FIXTURE_SCOPE,
    )
    assert ok is False
    assert "scope mismatch" in msg
    assert "signer" not in msg.lower()


def test_signoff_isolated_3_wrong_manifest_sha256_reaches_manifest_validation():
    """Valid fixture signer + wrong manifest SHA-256 -> rejected specifically for manifest mismatch."""
    rows = _make_fixture_rows(sign_off_manifest_sha256="b" * 64)
    ok, msg = gate02.verify_owner_sign_off(
        rows,
        _COLS,
        expected_checkpoint_sha=_FIXTURE_CKPT,
        expected_manifest_sha256=_FIXTURE_MSHA,
        expected_scope=_FIXTURE_SCOPE,
    )
    assert ok is False
    assert "manifest_sha256 mismatch" in msg
    assert "signer" not in msg.lower()


def test_signoff_isolated_4_missing_required_field_rejected_specifically():
    """Valid fixture signer + missing required field -> rejected specifically for missing field."""
    # Case 4a: empty scope cell in column mode
    rows_empty = _make_fixture_rows(sign_off_scope="")
    ok, msg = gate02.verify_owner_sign_off(
        rows_empty,
        _COLS,
        expected_checkpoint_sha=_FIXTURE_CKPT,
        expected_manifest_sha256=_FIXTURE_MSHA,
        expected_scope=_FIXTURE_SCOPE,
    )
    assert ok is False
    assert "missing required field" in msg.lower()
    assert "sign_off_scope" in msg

    # Case 4b: missing required key in JSON payload mode
    json_payload = json.dumps(
        {
            "approval": "OWNER_SIGNED_OFF",
            "signer": _FIXTURE_SIGNER,
            "checkpoint_sha": _FIXTURE_CKPT,
            "manifest_sha256": _FIXTURE_MSHA,
            # "scope" intentionally omitted
        }
    )
    rows_json = [{"id": "ID01", "function": "x", "status": "ready", "owner_sign_off": json_payload}]
    ok2, msg2 = gate02.verify_owner_sign_off(
        rows_json,
        ["id", "function", "status", "owner_sign_off"],
        expected_checkpoint_sha=_FIXTURE_CKPT,
        expected_manifest_sha256=_FIXTURE_MSHA,
        expected_scope=_FIXTURE_SCOPE,
    )
    assert ok2 is False
    assert "missing required field" in msg2.lower()
    assert "scope" in msg2


def test_signoff_isolated_5_malformed_format_rejected_specifically():
    """Valid fixture signer + malformed format -> rejected specifically for malformed data."""
    # Case 5a: malformed JSON
    rows_bad_json = [
        {"id": "ID01", "function": "x", "status": "ready", "owner_sign_off": "{not-valid-json"}
    ]
    ok, msg = gate02.verify_owner_sign_off(
        rows_bad_json,
        ["id", "function", "status", "owner_sign_off"],
        expected_checkpoint_sha=_FIXTURE_CKPT,
        expected_manifest_sha256=_FIXTURE_MSHA,
        expected_scope=_FIXTURE_SCOPE,
    )
    assert ok is False
    assert "malformed" in msg.lower()

    # Case 5b: malformed non-40-hex checkpoint SHA
    rows_bad_ckpt = _make_fixture_rows(sign_off_checkpoint_sha="NOT-A-HEX-SHA")
    ok2, msg2 = gate02.verify_owner_sign_off(
        rows_bad_ckpt,
        _COLS,
        expected_checkpoint_sha=_FIXTURE_CKPT,
        expected_manifest_sha256=_FIXTURE_MSHA,
        expected_scope=_FIXTURE_SCOPE,
    )
    assert ok2 is False
    assert "malformed checkpoint_sha" in msg2.lower()

    # Case 5c: malformed non-64-hex manifest SHA-256
    rows_bad_msha = _make_fixture_rows(sign_off_manifest_sha256="short_bad_hash")
    ok3, msg3 = gate02.verify_owner_sign_off(
        rows_bad_msha,
        _COLS,
        expected_checkpoint_sha=_FIXTURE_CKPT,
        expected_manifest_sha256=_FIXTURE_MSHA,
        expected_scope=_FIXTURE_SCOPE,
    )
    assert ok3 is False
    assert "malformed manifest_sha256" in msg3.lower()


def test_gate02_real_repo_state_remains_nogo(tmp_path: Path):
    """Confirm GATE-02 on real repo state remains NO-GO (no forged William sign-off)."""
    snap = gate02.make_synthetic_snapshot(tmp_path / "snap_nogo", variant="go")
    report = gate02.intake(
        snap,
        do_import=True,
        full_dry_run=False,
        staging_root=STAGING_ROOT,
        expected_checkpoint_sha=_FIXTURE_CKPT,
    )
    by = {c["check"]: c for c in report["checks"]}
    assert report["verdict"] == "NO-GO"
    assert by["owner_sign_off"]["ok"] is False
    assert by["dry_run_merge_apply"]["ok"] is True
    assert by["rollback_dry_run_temp"]["ok"] is True
