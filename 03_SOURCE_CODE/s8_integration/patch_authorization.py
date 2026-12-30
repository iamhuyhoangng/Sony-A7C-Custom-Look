#!/usr/bin/env python3
"""Independent Patch Authorization Policy & Verifier (RC2.1 Final Hotfix).

Eliminates the self-declared patch governance gap in CANDIDATE_APPLIED_MANIFEST.json:
even if an attacker modifies a 6th file, adds it to CANDIDATE_APPLIED_MANIFEST.json,
and recomputes manifest_sha256, independent verification against
AUTHORIZED_PATCH_POLICY.json (plus the bounded 5-path allowlist) REJECTS it.

Golden S8 manifests (staging_164_manifest.json & staging_integrated/MANIFEST.sha256)
remain 100% immutable and read-only.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from pathlib import Path
from typing import Any

AUTHORIZED_POLICY_FILENAME = "AUTHORIZED_PATCH_POLICY.json"
EXPECTED_APPROVAL_SOURCE = "ASTRA_RC21_HOTFIX_BOUNDED_ALLOWLIST"
MAX_AUTHORIZED_FILES = 5

STRICT_ALLOWED_PATCH_PATHS = frozenset({
    "capture_candidate.py",
    "integrated.py",
    "shot_store.py",
    "tests/test_critic_s0_patch2.py",
    "tests/test_staging_new.py",
})

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


def _is_reparse_or_symlink(path: Path) -> bool:
    try:
        if os.path.islink(path) or path.is_symlink():
            return True
    except OSError:
        return True
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    if stat.S_ISLNK(st.st_mode):
        return True
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    return bool(getattr(st, "st_file_attributes", 0) & reparse_flag)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _canonical_json_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")


def compute_policy_sha256(policy: dict[str, Any]) -> str:
    body = {k: v for k, v in policy.items() if k != "policy_sha256"}
    return hashlib.sha256(_canonical_json_bytes(body)).hexdigest()


def _load_json_detect_duplicates(path: Path) -> tuple[Any, list[str]]:
    """Parse JSON file while recording any duplicate keys at any object depth."""
    duplicates: list[str] = []

    def _hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj: dict[str, Any] = {}
        for k, v in pairs:
            if k in obj:
                duplicates.append(str(k))
            obj[k] = v
        return obj

    text = path.read_text(encoding="utf-8")
    data = json.loads(text, object_pairs_hook=_hook)
    return data, sorted(set(duplicates))


def load_authorized_patch_policy(
    policy_path: Path,
    golden_entries: dict[str, str] | None = None,
    golden_manifest_sha256: str | None = None,
    golden_json_sha256: str | None = None,
) -> tuple[dict[str, dict[str, str]], dict[str, Any], list[str]]:
    """Load and strictly validate independent AUTHORIZED_PATCH_POLICY.json."""
    errors: list[str] = []
    ppath = Path(policy_path)
    if _is_reparse_or_symlink(ppath):
        return {}, {}, [f"patch policy is symlink/reparse: {ppath.name}"]
    if not ppath.is_file():
        return {}, {}, [f"independent patch policy missing: {ppath}"]
    try:
        data, dup_keys = _load_json_detect_duplicates(ppath)
    except Exception as exc:
        return {}, {}, [f"failed to parse patch policy {ppath.name}: {exc}"]
    if dup_keys:
        errors.append(f"duplicate keys in patch policy {ppath.name}: {dup_keys}")
    if not isinstance(data, dict):
        return {}, {}, [f"patch policy {ppath.name} is not a JSON object"]

    claimed_sha = str(data.get("policy_sha256", "")).strip().lower()
    computed_sha = compute_policy_sha256(data)
    if not _HEX64_RE.match(claimed_sha) or claimed_sha != computed_sha:
        errors.append(f"patch policy_sha256 tamper/mismatch in {ppath.name}")

    approval_source = str(data.get("approval_source", "")).strip()
    if approval_source != EXPECTED_APPROVAL_SOURCE:
        errors.append(
            f"invalid patch policy approval_source: {approval_source!r} "
            f"(expected {EXPECTED_APPROVAL_SOURCE!r})"
        )

    max_files = data.get("max_authorized_files")
    if type(max_files) is not int or max_files != MAX_AUTHORIZED_FILES:
        errors.append(
            f"invalid max_authorized_files: {max_files!r} (expected {MAX_AUTHORIZED_FILES})"
        )

    if golden_manifest_sha256 is not None:
        p_gsha = str(data.get("golden_manifest_sha256", "")).strip().lower()
        if p_gsha != golden_manifest_sha256:
            errors.append(
                f"patch policy golden_manifest_sha256 mismatch "
                f"(got {p_gsha[:12]}, expected {golden_manifest_sha256[:12]})"
            )
    if golden_json_sha256 is not None:
        p_gjsha = str(data.get("golden_manifest_json_sha256", "")).strip().lower()
        if p_gjsha != golden_json_sha256:
            errors.append(
                f"patch policy golden_manifest_json_sha256 mismatch "
                f"(got {p_gjsha[:12]}, expected {golden_json_sha256[:12]})"
            )

    raw_auth = data.get("authorized_patches")
    if not isinstance(raw_auth, dict):
        errors.append("patch policy missing authorized_patches dict")
        return {}, data, errors

    if len(raw_auth) > MAX_AUTHORIZED_FILES:
        errors.append(
            f"patch policy exceeds max_authorized_files ({len(raw_auth)} > {MAX_AUTHORIZED_FILES})"
        )

    auth_keys = set(raw_auth.keys())
    extra_in_policy = sorted(auth_keys - STRICT_ALLOWED_PATCH_PATHS)
    missing_in_policy = sorted(STRICT_ALLOWED_PATCH_PATHS - auth_keys)
    if extra_in_policy:
        errors.append(
            f"patch policy contains unauthorized path(s) outside strict 5-file allowlist: {extra_in_policy}"
        )
    if missing_in_policy:
        errors.append(
            f"patch policy missing required authorized path(s): {missing_in_policy}"
        )

    verified_auth: dict[str, dict[str, str]] = {}
    for rel, info in sorted(raw_auth.items()):
        if not isinstance(info, dict):
            errors.append(f"patch policy entry not dict: {rel}")
            continue
        g_sha = str(info.get("golden_sha256", "")).strip().lower()
        a_sha = str(info.get("authorized_sha256", "")).strip().lower()
        reason = str(info.get("scope_reason", "")).strip()
        if not _HEX64_RE.match(g_sha) or not _HEX64_RE.match(a_sha):
            errors.append(f"patch policy invalid sha256 for {rel}")
            continue
        if not reason:
            errors.append(f"patch policy missing scope_reason for {rel}")
            continue
        if golden_entries is not None:
            if rel not in golden_entries:
                errors.append(f"patch policy path not in golden manifest: {rel}")
                continue
            if g_sha != golden_entries[rel]:
                errors.append(f"patch policy golden_sha256 mismatch for {rel}")
                continue
        verified_auth[rel] = {
            "golden_sha256": g_sha,
            "authorized_sha256": a_sha,
            "scope_reason": reason,
        }

    return verified_auth, data, errors


def verify_candidate_against_policy(
    candidate_manifest_path: Path,
    policy_path: Path,
    golden_entries: dict[str, str],
    golden_manifest_sha256: str,
    golden_json_sha256: str | None = None,
    staging_root: Path | None = None,
) -> dict[str, Any]:
    """Independently verify CANDIDATE_APPLIED_MANIFEST.json (+ optional disk tree)
    against AUTHORIZED_PATCH_POLICY.json and the strict 5-file allowlist.

    Rejects:
      1. 6th self-declared file (any path outside strict 5-file allowlist)
      2. Authorized path with wrong hash (candidate_sha256 or disk != authorized_sha256)
      3. Extra file in candidate manifest or on-disk staging tree
      4. Missing authorized file (absent from intentional_patches, applied_files, or disk)
      5. Duplicate entries in candidate manifest or policy JSON
      6. Out-of-scope content change (unpatched file modified in manifest or on disk)
    """
    errors: list[str] = []
    auth_patches, policy_data, policy_errors = load_authorized_patch_policy(
        policy_path,
        golden_entries=golden_entries,
        golden_manifest_sha256=golden_manifest_sha256,
        golden_json_sha256=golden_json_sha256,
    )
    errors.extend(policy_errors)

    cpath = Path(candidate_manifest_path)
    if _is_reparse_or_symlink(cpath):
        errors.append(f"candidate manifest is symlink/reparse: {cpath.name}")
        return {
            "ok": False,
            "errors": errors,
            "policy_sha256": policy_data.get("policy_sha256"),
            "approval_source": policy_data.get("approval_source"),
            "authorized_count": len(auth_patches),
        }
    if not cpath.is_file():
        errors.append(f"candidate manifest missing: {cpath}")
        return {
            "ok": False,
            "errors": errors,
            "policy_sha256": policy_data.get("policy_sha256"),
            "approval_source": policy_data.get("approval_source"),
            "authorized_count": len(auth_patches),
        }

    try:
        cand_data, cand_dups = _load_json_detect_duplicates(cpath)
    except Exception as exc:
        errors.append(f"failed to parse candidate manifest {cpath.name}: {exc}")
        return {
            "ok": False,
            "errors": errors,
            "policy_sha256": policy_data.get("policy_sha256"),
            "approval_source": policy_data.get("approval_source"),
            "authorized_count": len(auth_patches),
        }

    if cand_dups:
        errors.append(f"duplicate entries in candidate manifest {cpath.name}: {cand_dups}")

    if not isinstance(cand_data, dict):
        errors.append("candidate manifest is not a JSON object")
        return {
            "ok": False,
            "errors": errors,
            "policy_sha256": policy_data.get("policy_sha256"),
            "approval_source": policy_data.get("approval_source"),
            "authorized_count": len(auth_patches),
        }

    cand_patches = cand_data.get("intentional_patches", {})
    cand_applied = cand_data.get("applied_files", {})
    if not isinstance(cand_patches, dict) or not isinstance(cand_applied, dict):
        errors.append("candidate manifest missing intentional_patches or applied_files dict")
        return {
            "ok": False,
            "errors": errors,
            "policy_sha256": policy_data.get("policy_sha256"),
            "approval_source": policy_data.get("approval_source"),
            "authorized_count": len(auth_patches),
        }

    # 1. Reject 6th / unauthorized self-declared patch paths & missing authorized paths
    cand_patch_keys = set(cand_patches.keys())
    auth_keys = set(auth_patches.keys())

    unauthorized_patches = sorted(cand_patch_keys - auth_keys)
    if unauthorized_patches:
        errors.append(
            f"unauthorized self-declared patch path(s) rejected by independent policy: {unauthorized_patches}"
        )
    if len(cand_patch_keys) > MAX_AUTHORIZED_FILES:
        errors.append(
            f"candidate intentional_patches count ({len(cand_patch_keys)}) exceeds max_authorized_files ({MAX_AUTHORIZED_FILES})"
        )
    missing_auth_patches = sorted(auth_keys - cand_patch_keys)
    if missing_auth_patches:
        errors.append(
            f"missing authorized patch entry(ies) in candidate manifest: {missing_auth_patches}"
        )

    # 2. Verify every authorized patch hash matches independent policy exactly
    for rel, auth_info in sorted(auth_patches.items()):
        c_info = cand_patches.get(rel)
        if not isinstance(c_info, dict):
            continue
        c_sha = str(c_info.get("candidate_sha256", "")).strip().lower()
        c_gsha = str(c_info.get("golden_sha256", "")).strip().lower()
        if c_sha != auth_info["authorized_sha256"]:
            errors.append(
                f"authorized patch hash mismatch for {rel}: "
                f"candidate={c_sha[:12]} != authorized={auth_info['authorized_sha256'][:12]}"
            )
        if c_gsha != auth_info["golden_sha256"]:
            errors.append(
                f"authorized patch golden_sha256 mismatch for {rel}"
            )
        if rel not in cand_applied:
            errors.append(f"authorized patch {rel} missing from candidate applied_files")
        elif str(cand_applied[rel]).strip().lower() != auth_info["authorized_sha256"]:
            errors.append(
                f"candidate applied_files hash mismatch for authorized patch {rel}"
            )

    # 3. Verify applied_files has no extra files and no out-of-scope modifications
    for rel, raw_sha in sorted(cand_applied.items()):
        digest = str(raw_sha).strip().lower()
        if rel == "MANIFEST.sha256":
            if digest != golden_manifest_sha256:
                errors.append("candidate applied_files MANIFEST.sha256 != golden_manifest_sha256")
            continue
        if rel not in golden_entries:
            errors.append(f"extra unauthorized file in candidate applied_files: {rel}")
            continue
        if rel in auth_patches:
            if digest != auth_patches[rel]["authorized_sha256"]:
                errors.append(
                    f"out-of-scope hash for authorized file {rel} in applied_files"
                )
        else:
            if digest != golden_entries[rel]:
                errors.append(
                    f"out-of-scope content change in unpatched file {rel} "
                    f"(got {digest[:12]}, golden {golden_entries[rel][:12]})"
                )

    # 4. Optional on-disk verification of staging_root against independent policy
    if staging_root is not None:
        sroot = Path(staging_root)
        if not sroot.is_dir() or _is_reparse_or_symlink(sroot):
            errors.append(f"invalid staging_root for policy check: {sroot}")
        else:
            for rel, auth_info in sorted(auth_patches.items()):
                fp = sroot / rel
                if not fp.is_file() or _is_reparse_or_symlink(fp):
                    errors.append(f"missing authorized file on disk: {rel}")
                else:
                    disk_sha = _sha256_file(fp)
                    if disk_sha != auth_info["authorized_sha256"]:
                        errors.append(
                            f"on-disk authorized file {rel} hash mismatch: "
                            f"disk={disk_sha[:12]} != authorized={auth_info['authorized_sha256'][:12]}"
                        )
            for rel in sorted(cand_applied.keys()):
                if rel in auth_patches or rel == "MANIFEST.sha256":
                    continue
                fp = sroot / rel
                if not fp.is_file() or _is_reparse_or_symlink(fp):
                    errors.append(f"missing applied file on disk: {rel}")
                else:
                    disk_sha = _sha256_file(fp)
                    if rel in golden_entries and disk_sha != golden_entries[rel]:
                        errors.append(
                            f"out-of-scope on-disk content change in unpatched file {rel}"
                        )

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "policy_sha256": policy_data.get("policy_sha256"),
        "approval_source": policy_data.get("approval_source"),
        "authorized_count": len(auth_patches),
    }


def verify_inventory_intentional_patches(
    inventory: dict[str, Any],
    policy_path: Path,
) -> tuple[bool, list[str]]:
    """Verify an applied inventory's intentional_patches against independent policy.

    Called by verify_applied_tree() so even a crafted/self-signed inventory JSON
    cannot legalize a 6th patched file or wrong hash.
    """
    errors: list[str] = []
    if not isinstance(inventory, dict):
        return False, ["inventory is not a dict"]
    inv_patches = inventory.get("intentional_patches", {})
    if not isinstance(inv_patches, dict):
        return False, ["inventory intentional_patches is not a dict"]
    if not inv_patches and not inventory.get("candidate_manifest"):
        return True, []

    auth_patches, _policy_data, policy_errors = load_authorized_patch_policy(
        policy_path,
        golden_manifest_sha256=str(inventory.get("golden_manifest_sha256", "")).strip().lower() or None,
    )
    errors.extend(policy_errors)

    if inventory.get("patch_authorization_verified") is not True:
        errors.append("inventory missing patch_authorization_verified=True")

    inv_keys = set(inv_patches.keys())
    auth_keys = set(auth_patches.keys())
    extra = sorted(inv_keys - auth_keys)
    missing = sorted(auth_keys - inv_keys)
    if extra:
        errors.append(f"inventory contains unauthorized patch path(s): {extra}")
    if missing:
        errors.append(f"inventory missing authorized patch path(s): {missing}")

    applied_files = inventory.get("applied_files", {})
    for rel, auth_info in sorted(auth_patches.items()):
        pinfo = inv_patches.get(rel)
        if not isinstance(pinfo, dict):
            continue
        c_sha = str(pinfo.get("candidate_sha256", "")).strip().lower()
        if c_sha != auth_info["authorized_sha256"]:
            errors.append(
                f"inventory patch hash mismatch for {rel}: "
                f"{c_sha[:12]} != {auth_info['authorized_sha256'][:12]}"
            )
        if isinstance(applied_files, dict) and rel in applied_files:
            if str(applied_files[rel]).strip().lower() != auth_info["authorized_sha256"]:
                errors.append(
                    f"inventory applied_files hash mismatch for {rel}"
                )

    return len(errors) == 0, errors


__all__ = [
    "AUTHORIZED_POLICY_FILENAME",
    "EXPECTED_APPROVAL_SOURCE",
    "MAX_AUTHORIZED_FILES",
    "STRICT_ALLOWED_PATCH_PATHS",
    "compute_policy_sha256",
    "load_authorized_patch_policy",
    "verify_candidate_against_policy",
    "verify_inventory_intentional_patches",
]
