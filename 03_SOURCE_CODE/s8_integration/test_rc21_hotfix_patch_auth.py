#!/usr/bin/env python3
"""RC2.1 Final Hotfix — Section II (Independent Patch Authorization) tests.

Verifies all 6 required negative cases + positive case against independent
AUTHORIZED_PATCH_POLICY.json (strict 5-file allowlist):
  1. 6th self-declared file added to CANDIDATE_APPLIED_MANIFEST.json -> REJECTED
  2. Authorized path with wrong hash -> REJECTED
  3. Extra file in candidate manifest / on-disk tree -> REJECTED
  4. Missing authorized file -> REJECTED
  5. Duplicate entry in candidate manifest JSON -> REJECTED
  6. Out-of-scope content change (unauthorized modification to unpatched file) -> REJECTED
  7. Valid 5-file tree matching independent policy -> PASS
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
S8_DIR = REPO_ROOT / "s8_integration"
STAGING_DIR = S8_DIR / "staging_integrated"
if str(S8_DIR) not in sys.path:
    sys.path.insert(0, str(S8_DIR))

import applied_inventory as ai
import patch_authorization as pa


def _clone_candidate_env(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Create an isolated copy of staging_integrated/, golden json, candidate manifest, and policy."""
    work = tmp_path / "s8_env"
    work.mkdir()
    staging_copy = work / "staging_integrated"
    shutil.copytree(
        STAGING_DIR,
        staging_copy,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    shutil.copy2(S8_DIR / "staging_164_manifest.json", work / "staging_164_manifest.json")
    cand_copy = work / "CANDIDATE_APPLIED_MANIFEST.json"
    shutil.copy2(S8_DIR / "CANDIDATE_APPLIED_MANIFEST.json", cand_copy)
    pol_copy = work / "AUTHORIZED_PATCH_POLICY.json"
    shutil.copy2(S8_DIR / "AUTHORIZED_PATCH_POLICY.json", pol_copy)
    return staging_copy, cand_copy, pol_copy


def _resign_candidate(cand_path: Path, data: dict) -> None:
    data["manifest_sha256"] = ai.compute_candidate_manifest_sha256(data)
    cand_path.write_bytes(
        (json.dumps(data, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("utf-8")
    )


def test_patch_auth_case1_sixth_self_declared_file_rejected(tmp_path: Path):
    """Case 1: Attacker modifies a 6th file (strict_json.py), self-declares it in
    CANDIDATE_APPLIED_MANIFEST.json, and recomputes manifest_sha256 -> MUST BE REJECTED."""
    staging, cand_path, pol_path = _clone_candidate_env(tmp_path)
    sixth = staging / "strict_json.py"
    orig_sha = ai.sha256_file(sixth)
    sixth.write_bytes(sixth.read_bytes() + b"\n# unauthorized 6th patch\n")
    new_sha = ai.sha256_file(sixth)

    cand = json.loads(cand_path.read_text(encoding="utf-8"))
    cand["applied_files"]["strict_json.py"] = new_sha
    cand["intentional_patches"]["strict_json.py"] = {
        "golden_sha256": orig_sha,
        "candidate_sha256": new_sha,
        "commit": "deadbeef" * 5,
        "golden_commit": "7b5cafdfef9f9f46cbc042ce85d6dc97b31ae451",
        "reason": "Self-declared 6th file attempt",
    }
    _resign_candidate(cand_path, cand)

    inv = ai.build_applied_inventory(
        staging, candidate_manifest_path=cand_path, patch_policy_path=pol_path
    )
    assert inv["reconciled"] is False
    assert inv["patch_authorization_verified"] is False
    assert any("unauthorized self-declared patch" in e for e in inv["anomalies"]["unknown_provenance"])

    ver = ai.verify_applied_tree(staging, inv, patch_policy_path=pol_path)
    assert ver["ok"] is False


def test_patch_auth_case2_authorized_path_wrong_hash_rejected(tmp_path: Path):
    """Case 2: Authorized path (shot_store.py) modified to a hash not matching
    AUTHORIZED_PATCH_POLICY.json (even if candidate manifest is re-signed) -> REJECTED."""
    staging, cand_path, pol_path = _clone_candidate_env(tmp_path)
    target = staging / "shot_store.py"
    target.write_bytes(target.read_bytes() + b"\n# unauthorized extra edit\n")
    wrong_sha = ai.sha256_file(target)

    cand = json.loads(cand_path.read_text(encoding="utf-8"))
    cand["applied_files"]["shot_store.py"] = wrong_sha
    cand["intentional_patches"]["shot_store.py"]["candidate_sha256"] = wrong_sha
    _resign_candidate(cand_path, cand)

    inv = ai.build_applied_inventory(
        staging, candidate_manifest_path=cand_path, patch_policy_path=pol_path
    )
    assert inv["reconciled"] is False
    assert inv["patch_authorization_verified"] is False
    assert any("hash mismatch" in e for e in inv["anomalies"]["unknown_provenance"])


def test_patch_auth_case3_extra_file_in_candidate_or_tree_rejected(tmp_path: Path):
    """Case 3: Extra rogue file in candidate manifest AND/OR on-disk tree -> REJECTED."""
    staging, cand_path, pol_path = _clone_candidate_env(tmp_path)
    rogue = staging / "rogue_extra.py"
    rogue.write_bytes(b"# rogue file\n")
    rogue_sha = ai.sha256_file(rogue)

    cand = json.loads(cand_path.read_text(encoding="utf-8"))
    cand["applied_files"]["rogue_extra.py"] = rogue_sha
    _resign_candidate(cand_path, cand)

    inv = ai.build_applied_inventory(
        staging, candidate_manifest_path=cand_path, patch_policy_path=pol_path
    )
    assert inv["reconciled"] is False
    assert inv["patch_authorization_verified"] is False
    assert "rogue_extra.py" in inv["anomalies"]["unexpected"]
    assert any("extra unauthorized file" in e for e in inv["anomalies"]["unknown_provenance"])


def test_patch_auth_case4_missing_authorized_file_rejected(tmp_path: Path):
    """Case 4: One of the 5 authorized files is missing from intentional_patches / disk -> REJECTED."""
    staging, cand_path, pol_path = _clone_candidate_env(tmp_path)
    cand = json.loads(cand_path.read_text(encoding="utf-8"))
    del cand["intentional_patches"]["integrated.py"]
    _resign_candidate(cand_path, cand)

    inv = ai.build_applied_inventory(
        staging, candidate_manifest_path=cand_path, patch_policy_path=pol_path
    )
    assert inv["reconciled"] is False
    assert inv["patch_authorization_verified"] is False
    assert any("missing authorized patch" in e for e in inv["anomalies"]["unknown_provenance"])


def test_patch_auth_case5_duplicate_entry_rejected(tmp_path: Path):
    """Case 5: Duplicate JSON key inside CANDIDATE_APPLIED_MANIFEST.json -> REJECTED."""
    staging, cand_path, pol_path = _clone_candidate_env(tmp_path)
    raw_text = cand_path.read_text(encoding="utf-8")
    # Inject a duplicate key for "shot_store.py" inside applied_files
    needle = '"shot_store.py": "'
    idx = raw_text.index(needle)
    line_end = raw_text.index("\n", idx)
    line = raw_text[idx:line_end]
    dup_text = raw_text[:line_end + 1] + "    " + line + "\n" + raw_text[line_end + 1:]
    cand_path.write_text(dup_text, encoding="utf-8")

    inv = ai.build_applied_inventory(
        staging, candidate_manifest_path=cand_path, patch_policy_path=pol_path
    )
    assert inv["reconciled"] is False
    assert inv["patch_authorization_verified"] is False
    assert any("duplicate" in e.lower() for e in inv["anomalies"]["duplicate"])


def test_patch_auth_case6_out_of_scope_content_change_rejected(tmp_path: Path):
    """Case 6: Unauthorized out-of-scope modification to an unpatched file on disk -> REJECTED."""
    staging, cand_path, pol_path = _clone_candidate_env(tmp_path)
    unpatched = staging / "playback.py"
    unpatched.write_bytes(unpatched.read_bytes() + b"\n# out-of-scope edit\n")

    inv = ai.build_applied_inventory(
        staging, candidate_manifest_path=cand_path, patch_policy_path=pol_path
    )
    assert inv["reconciled"] is False
    assert inv["patch_authorization_verified"] is False
    assert "playback.py" in inv["anomalies"]["modified"]
    assert any("out-of-scope" in e for e in inv["anomalies"]["unknown_provenance"])


def test_patch_auth_case7_valid_5_file_tree_passes(tmp_path: Path):
    """Case 7 (Positive): Real 5-file tree matches independent AUTHORIZED_PATCH_POLICY.json -> PASS."""
    inv = ai.build_applied_inventory(STAGING_DIR)
    assert inv["reconciled"] is True, f"Expected reconciled=True, got anomalies={inv['anomalies']}"
    assert inv["patch_authorization_verified"] is True
    assert inv["counts"]["intentional_patches_count"] == 5
    assert inv["counts"]["applied_total"] == 54
    assert inv["counts"]["anomaly_total"] == 0
    assert set(inv["intentional_patches"].keys()) == set(pa.STRICT_ALLOWED_PATCH_PATHS)

    dest = tmp_path / "applied_dest"
    applied_inv = ai.apply_staging_tree(STAGING_DIR, dest)
    ver = ai.verify_applied_tree(dest, applied_inv)
    assert ver["ok"] is True
    assert ver["anomaly_total"] == 0
    rb = ai.rollback_applied_tree(tmp_path, applied_inv, staging_dir_name="applied_dest")
    assert rb["ok"] is True
    assert rb["removed"] == 54
