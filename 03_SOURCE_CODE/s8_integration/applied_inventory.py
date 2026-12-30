#!/usr/bin/env python3
"""Deterministic Applied Inventory reconciliation for S8 staging integration.

Dynamically partitions the golden S8 manifest (read-only; never modified) into
policy-included and policy-excluded sets, computes the exact applied file set
and SHA-256 digests, and produces a self-verifying canonical JSON inventory
plus its SHA-256 digest. Shared by apply, verify, and rollback.

RC2 P0 Safety & Integrity Guarantees:
- Strict path confinement inside target_root (rejects `..`, drive/UNC, absolute).
- Refuses symlinks and Windows junctions/reparse points everywhere.
- Ownership & SHA-256 content integrity enforced before any rollback unlink.
- Explicitly detects and reports ALL 7 anomaly categories:
  missing, unexpected, modified, duplicate, invalid_path, unexpected_link,
  unknown_provenance.
- NEVER sets reconciled=True when any anomaly exists or disk diverges.
- Never hardcodes file counts (e.g. 54 or 164) to force PASS.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import sys
from pathlib import Path
from typing import Any

from patch_authorization import (
    AUTHORIZED_POLICY_FILENAME,
    verify_candidate_against_policy,
    verify_inventory_intentional_patches,
)

SCHEMA_VERSION = 3
CANDIDATE_MANIFEST_FILENAME = "CANDIDATE_APPLIED_MANIFEST.json"

EXCLUDED_DIR_NAMES = frozenset({
    "__pycache__",
    "perf_s1",
    "perf_s5",
    "perf_s7",
    "s2",
})
EXCLUDED_DIR_PREFIXES = ("logs_",)
EXCLUDED_SUFFIXES = frozenset({".pyc"})
EXTRA_APPLIED_FILES = ("MANIFEST.sha256",)

ANOMALY_CATEGORIES = (
    "missing",
    "unexpected",
    "modified",
    "duplicate",
    "invalid_path",
    "unexpected_link",
    "unknown_provenance",
)

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:")


def _empty_anomalies() -> dict[str, list[str]]:
    return {cat: [] for cat in ANOMALY_CATEGORIES}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_json_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")


def compute_inventory_sha256(inventory: dict[str, Any]) -> str:
    body = {k: v for k, v in inventory.items() if k != "inventory_sha256"}
    return hashlib.sha256(canonical_json_bytes(body)).hexdigest()


def compute_candidate_manifest_sha256(manifest: dict[str, Any]) -> str:
    body = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    return hashlib.sha256(canonical_json_bytes(body)).hexdigest()


def load_candidate_applied_manifest(
    candidate_manifest_path: Path,
    golden_entries: dict[str, str],
    golden_manifest_sha256: str,
    golden_json_sha256: str | None = None,
) -> tuple[dict[str, str], dict[str, dict[str, str]], str, list[str]]:
    """Load and strictly verify a Candidate Applied Manifest linked to golden S8.

    Verifies:
    - Not a symlink/reparse point.
    - Self-digest ``manifest_sha256`` matches canonical JSON body.
    - ``golden_manifest_sha256`` (and ``golden_manifest_json_sha256`` if present)
      matches the immutable golden manifest on disk.
    - Every ``intentional_patches`` entry matches its ``golden_sha256`` in
      ``golden_entries`` and has a valid 64-hex ``candidate_sha256``, ``reason``,
      and ``commit``.
    - Every non-patched entry in ``applied_files`` matches ``golden_entries``
      byte-for-byte.
    NEVER skips raw byte verification or legalizes unexpected mismatches.
    """
    errors: list[str] = []
    cpath = Path(candidate_manifest_path)
    if is_reparse_or_symlink(cpath):
        return {}, {}, "", [f"candidate manifest is symlink/reparse: {cpath.name}"]
    try:
        data = json.loads(cpath.read_text(encoding="utf-8"))
    except Exception as exc:
        return {}, {}, "", [f"failed to parse candidate manifest {cpath.name}: {exc}"]
    if not isinstance(data, dict):
        return {}, {}, "", [f"candidate manifest {cpath.name} is not a JSON object"]

    claimed_sha = str(data.get("manifest_sha256", "")).strip().lower()
    computed_sha = compute_candidate_manifest_sha256(data)
    if not _HEX64_RE.match(claimed_sha) or claimed_sha != computed_sha:
        errors.append(
            f"candidate manifest_sha256 tamper/mismatch in {cpath.name}"
        )

    c_golden_sha = str(data.get("golden_manifest_sha256", "")).strip().lower()
    if c_golden_sha != golden_manifest_sha256:
        errors.append(
            f"candidate golden_manifest_sha256 mismatch "
            f"(got {c_golden_sha[:12]}, expected {golden_manifest_sha256[:12]})"
        )
    if golden_json_sha256 is not None and "golden_manifest_json_sha256" in data:
        c_gjson = str(data.get("golden_manifest_json_sha256", "")).strip().lower()
        if c_gjson != golden_json_sha256:
            errors.append(
                f"candidate golden_manifest_json_sha256 mismatch "
                f"(got {c_gjson[:12]}, expected {golden_json_sha256[:12]})"
            )

    raw_patches = data.get("intentional_patches", {})
    raw_applied = data.get("applied_files", {})
    if not isinstance(raw_patches, dict) or not isinstance(raw_applied, dict):
        errors.append("candidate manifest missing intentional_patches/applied_files dicts")
        return {}, {}, claimed_sha, errors

    verified_patches: dict[str, dict[str, str]] = {}
    for raw_rel, info in sorted(raw_patches.items()):
        norm_rel, err = validate_rel_path(raw_rel)
        if norm_rel is None:
            errors.append(f"invalid intentional_patches path {raw_rel!r}: {err}")
            continue
        if norm_rel not in golden_entries:
            errors.append(f"intentional_patches path not in golden manifest: {norm_rel}")
            continue
        if not isinstance(info, dict):
            errors.append(f"intentional_patches entry not dict: {norm_rel}")
            continue
        g_sha = str(info.get("golden_sha256", "")).strip().lower()
        c_sha = str(info.get("candidate_sha256", "")).strip().lower()
        reason = str(info.get("reason", "")).strip()
        commit = str(info.get("commit", "")).strip()
        if g_sha != golden_entries[norm_rel]:
            errors.append(
                f"intentional_patches golden_sha256 mismatch for {norm_rel}"
            )
            continue
        if not _HEX64_RE.match(c_sha):
            errors.append(
                f"intentional_patches invalid candidate_sha256 for {norm_rel}"
            )
            continue
        if not reason or not commit:
            errors.append(
                f"intentional_patches missing reason/commit for {norm_rel}"
            )
            continue
        verified_patches[norm_rel] = {
            "golden_sha256": g_sha,
            "candidate_sha256": c_sha,
            "reason": reason,
            "commit": commit,
        }

    expected_applied: dict[str, str] = {}
    for raw_rel, raw_sha in sorted(raw_applied.items()):
        norm_rel, err = validate_rel_path(raw_rel)
        if norm_rel is None:
            errors.append(f"invalid candidate applied_files path {raw_rel!r}: {err}")
            continue
        digest = str(raw_sha).strip().lower()
        if not _HEX64_RE.match(digest):
            errors.append(f"invalid candidate applied_files sha256 for {norm_rel}")
            continue
        if norm_rel == "MANIFEST.sha256":
            if digest != golden_manifest_sha256:
                errors.append("candidate applied_files MANIFEST.sha256 != golden_manifest_sha256")
            expected_applied[norm_rel] = digest
            continue
        if norm_rel not in golden_entries:
            errors.append(f"candidate applied_files entry not in golden: {norm_rel}")
            continue
        if norm_rel in verified_patches:
            if digest != verified_patches[norm_rel]["candidate_sha256"]:
                errors.append(
                    f"candidate applied_files sha256 != intentional_patches for {norm_rel}"
                )
        else:
            if digest != golden_entries[norm_rel]:
                errors.append(
                    f"undeclared candidate modification for {norm_rel} "
                    "(not listed in intentional_patches)"
                )
        expected_applied[norm_rel] = digest

    return expected_applied, verified_patches, claimed_sha, errors


def is_reparse_or_symlink(path: Path) -> bool:
    """Return True if path is a symlink or Windows junction/reparse point."""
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
    if getattr(st, "st_file_attributes", 0) & reparse_flag:
        return True
    return False


def _has_link_component(path: Path, stop_at: Path) -> bool:
    """Check path and all ancestors up to and including stop_at for links/junctions."""
    cur = path
    stop_norm = os.path.normcase(os.path.abspath(str(stop_at)))
    while True:
        if is_reparse_or_symlink(cur):
            return True
        if os.path.normcase(os.path.abspath(str(cur))) == stop_norm:
            break
        parent = cur.parent
        if parent == cur:
            break
        cur = parent
    return False


def validate_rel_path(raw_rel: Any) -> tuple[str | None, str | None]:
    """Validate and normalize a manifest/inventory relative path strictly.

    Preserves leading dots in filenames/dirs (e.g. `.hidden/b.py`).
    Strips only explicit `./` prefix segments. Rejects `..`, absolute paths,
    Windows drive letters, UNC paths, NUL bytes, empty segments, and ADS colons.
    """
    if not isinstance(raw_rel, str):
        return None, "non_string_path"
    if not raw_rel or "\x00" in raw_rel:
        return None, "empty_or_nul"
    if raw_rel.startswith("\\\\") or raw_rel.startswith("//"):
        return None, "unc_path"
    norm = raw_rel.replace("\\", "/")
    if norm.startswith("/") or _DRIVE_PREFIX_RE.match(norm):
        return None, "absolute_or_drive_path"
    while norm.startswith("./"):
        norm = norm[2:]
    if not norm or norm in (".", ".."):
        return None, "trivial_or_parent_path"
    if norm.endswith("/"):
        return None, "trailing_slash"
    parts = norm.split("/")
    for part in parts:
        if part in ("", ".", ".."):
            return None, f"unsafe_segment:{part!r}"
        if ":" in part:
            return None, f"drive_or_ads_segment:{part!r}"
    return "/".join(parts), None


def _validate_staging_dir_name(staging_dir_name: Any, target_root: Path) -> Path:
    """Validate staging_dir_name stays strictly inside target_root with no links."""
    norm, err = validate_rel_path(staging_dir_name)
    if norm is None:
        raise ValueError(
            f"unsafe staging_dir_name {staging_dir_name!r}: {err}"
        )
    if is_reparse_or_symlink(target_root):
        raise ValueError(f"target_root is a symlink/reparse point: {target_root}")
    resolved_root = target_root.resolve()
    raw_staging = target_root / norm
    if _has_link_component(raw_staging, target_root):
        raise ValueError(
            f"refusing symlink/reparse staging_dir_name: {staging_dir_name!r}"
        )
    resolved_staging = raw_staging.resolve()
    if resolved_staging == resolved_root or not resolved_staging.is_relative_to(
        resolved_root
    ):
        raise ValueError(
            f"staging_dir_name escapes target_root: {staging_dir_name!r}"
        )
    return raw_staging


def is_excluded_rel(rel_posix: str) -> tuple[bool, str | None]:
    parts = Path(rel_posix).parts
    for part in parts[:-1]:
        if part in EXCLUDED_DIR_NAMES:
            return True, f"excluded_dir:{part}"
        for prefix in EXCLUDED_DIR_PREFIXES:
            if part.startswith(prefix):
                return True, f"excluded_prefix:{prefix}"
    if parts and parts[-1] in EXCLUDED_DIR_NAMES:
        return True, f"excluded_name:{parts[-1]}"
    suffix = Path(rel_posix).suffix
    if suffix in EXCLUDED_SUFFIXES:
        return True, f"excluded_suffix:{suffix}"
    return False, None


def _parse_json_manifest_pairs(
    text: str, manifest_path: Path
) -> tuple[dict[str, str], list[str], list[str], list[str]]:
    """Parse JSON golden manifest capturing duplicates, invalid paths, bad digests."""
    raw_dups: list[str] = []

    def _hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj: dict[str, Any] = {}
        for k, v in pairs:
            if k in obj:
                raw_dups.append(k)
            obj[k] = v
        return obj

    data = json.loads(text, object_pairs_hook=_hook)
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        raise ValueError(f"golden JSON manifest missing 'files' dict: {manifest_path}")

    entries: dict[str, str] = {}
    duplicates: list[str] = list(raw_dups)
    invalid_paths: list[str] = []
    bad_digests: list[str] = []

    for raw_rel, raw_digest in data["files"].items():
        norm_rel, err = validate_rel_path(raw_rel)
        if norm_rel is None:
            invalid_paths.append(f"{raw_rel!r} ({err})")
            continue
        digest = str(raw_digest).strip().lower()
        if not _HEX64_RE.match(digest):
            bad_digests.append(f"{norm_rel}: invalid sha256 {raw_digest!r}")
            continue
        if norm_rel in entries:
            duplicates.append(norm_rel)
            continue
        entries[norm_rel] = digest
    return dict(sorted(entries.items())), sorted(set(duplicates)), sorted(set(invalid_paths)), sorted(set(bad_digests))


def _parse_text_manifest(
    text: str, manifest_path: Path
) -> tuple[dict[str, str], list[str], list[str], list[str]]:
    entries: dict[str, str] = {}
    duplicates: list[str] = []
    invalid_paths: list[str] = []
    bad_digests: list[str] = []

    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        digest_raw, sep, rel_raw = line.partition("  ")
        if not sep:
            raise ValueError(
                f"malformed MANIFEST.sha256 line {lineno} in {manifest_path}: {line!r}"
            )
        norm_rel, err = validate_rel_path(rel_raw.strip())
        if norm_rel is None:
            invalid_paths.append(f"{rel_raw.strip()!r} ({err})")
            continue
        digest = digest_raw.strip().lower()
        if not _HEX64_RE.match(digest):
            bad_digests.append(f"{norm_rel}: invalid sha256 {digest_raw!r}")
            continue
        if norm_rel in entries:
            duplicates.append(norm_rel)
            continue
        entries[norm_rel] = digest
    return dict(sorted(entries.items())), sorted(set(duplicates)), sorted(set(invalid_paths)), sorted(set(bad_digests))


def load_golden_manifest(manifest_path: Path) -> dict[str, str]:
    """Load golden S8 manifest (MANIFEST.sha256 or staging_164_manifest.json).

    Strictly read-only. Preserves dotfiles (e.g. `.hidden/b.py`), rejects path
    traversal (`..`), absolute/drive/UNC paths, duplicate keys, and bad hashes.
    Returns sorted ``{rel_posix: sha256}``.
    """
    manifest_path = Path(manifest_path)
    text = manifest_path.read_text(encoding="utf-8")
    if manifest_path.suffix.lower() == ".json":
        entries, duplicates, invalid_paths, bad_digests = _parse_json_manifest_pairs(
            text, manifest_path
        )
    else:
        entries, duplicates, invalid_paths, bad_digests = _parse_text_manifest(
            text, manifest_path
        )
    if invalid_paths:
        raise ValueError(
            f"invalid paths in golden manifest {manifest_path}: {invalid_paths}"
        )
    if duplicates:
        raise ValueError(
            f"duplicate keys in golden manifest {manifest_path}: {duplicates}"
        )
    if bad_digests:
        raise ValueError(
            f"invalid sha256 digests in golden manifest {manifest_path}: {bad_digests}"
        )
    return entries


def _parse_golden_manifest_nonfatal(
    manifest_path: Path,
) -> tuple[dict[str, str], list[str], list[str], list[str]]:
    text = manifest_path.read_text(encoding="utf-8")
    if manifest_path.suffix.lower() == ".json":
        return _parse_json_manifest_pairs(text, manifest_path)
    return _parse_text_manifest(text, manifest_path)


def build_applied_inventory(
    staging_root: Path,
    golden_manifest_path: Path | None = None,
    candidate_manifest_path: Path | None = None,
    use_candidate_manifest: bool = True,
    patch_policy_path: Path | None = None,
) -> dict[str, Any]:
    """Dynamically reconcile golden manifest + policy rules against staging_root.

    When a Candidate Applied Manifest (``CANDIDATE_APPLIED_MANIFEST.json``) is
    provided or auto-discovered beside ``staging_root`` and
    ``use_candidate_manifest=True``, verifies BOTH immutable golden provenance
    AND exact raw byte SHA-256 of every file (golden SHA for untouched files,
    declared ``candidate_sha256`` for ``intentional_patches``). NEVER skips raw
    byte verification or ignores unexpected mismatches.

    Detects and reports all 7 anomaly categories:
    missing, unexpected, modified, duplicate, invalid_path, unexpected_link,
    unknown_provenance. NEVER sets reconciled=True if any anomaly exists.
    """
    staging_root = Path(staging_root)
    anomalies = _empty_anomalies()

    if is_reparse_or_symlink(staging_root):
        anomalies["unexpected_link"].append(str(staging_root))
    staging_root_resolved = staging_root.resolve()

    if golden_manifest_path is None:
        candidate = staging_root_resolved / "MANIFEST.sha256"
        if candidate.is_file() and not is_reparse_or_symlink(candidate):
            golden_manifest_path = candidate
        else:
            golden_manifest_path = (
                staging_root_resolved.parent / "staging_164_manifest.json"
            )
    else:
        golden_manifest_path = Path(golden_manifest_path)

    if is_reparse_or_symlink(golden_manifest_path):
        anomalies["unexpected_link"].append(str(golden_manifest_path))
        anomalies["unknown_provenance"].append(
            f"golden manifest is symlink/reparse: {golden_manifest_path.name}"
        )
        golden_manifest_resolved = golden_manifest_path
    else:
        golden_manifest_resolved = golden_manifest_path.resolve()

    golden_entries, dup_keys, inv_paths, bad_digests = _parse_golden_manifest_nonfatal(
        golden_manifest_resolved
    )
    golden_manifest_sha = sha256_file(golden_manifest_resolved)

    anomalies["duplicate"].extend(dup_keys)
    anomalies["invalid_path"].extend(inv_paths)
    anomalies["unknown_provenance"].extend(bad_digests)

    # Optional Candidate Applied Manifest discovery & provenance verification
    active_candidate_path: Path | None = None
    if use_candidate_manifest:
        if candidate_manifest_path is not None:
            active_candidate_path = Path(candidate_manifest_path)
        else:
            sibling_cand = staging_root_resolved.parent / CANDIDATE_MANIFEST_FILENAME
            if sibling_cand.is_file() and not is_reparse_or_symlink(sibling_cand):
                try:
                    peek = json.loads(sibling_cand.read_text(encoding="utf-8"))
                    if (
                        isinstance(peek, dict)
                        and str(peek.get("golden_manifest_sha256", "")).strip().lower()
                        == golden_manifest_sha
                    ):
                        active_candidate_path = sibling_cand
                except Exception:
                    # Tampered sibling candidate manifest must fail closed
                    active_candidate_path = sibling_cand

    candidate_expected: dict[str, str] = {}
    intentional_patches: dict[str, dict[str, str]] = {}
    candidate_manifest_sha: str | None = None
    patch_policy_name: str | None = None
    patch_policy_sha: str | None = None
    patch_auth_verified: bool = False
    if active_candidate_path is not None:
        sibling_json = staging_root_resolved.parent / "staging_164_manifest.json"
        golden_json_sha = (
            sha256_file(sibling_json)
            if sibling_json.is_file() and not is_reparse_or_symlink(sibling_json)
            else None
        )
        (
            candidate_expected,
            intentional_patches,
            candidate_manifest_sha,
            cand_errors,
        ) = load_candidate_applied_manifest(
            active_candidate_path,
            golden_entries,
            golden_manifest_sha,
            golden_json_sha256=golden_json_sha,
        )
        if cand_errors:
            anomalies["unknown_provenance"].extend(cand_errors)

        # RC2.1 Final Hotfix: ALWAYS enforce independent Patch Authorization Policy
        resolved_policy_path = (
            Path(patch_policy_path)
            if patch_policy_path is not None
            else (active_candidate_path.parent / AUTHORIZED_POLICY_FILENAME)
        )
        if not resolved_policy_path.is_file() and patch_policy_path is None:
            resolved_policy_path = Path(__file__).resolve().parent / AUTHORIZED_POLICY_FILENAME
        patch_policy_name = resolved_policy_path.name
        auth_res = verify_candidate_against_policy(
            active_candidate_path,
            resolved_policy_path,
            golden_entries,
            golden_manifest_sha,
            golden_json_sha256=golden_json_sha,
            staging_root=staging_root_resolved,
        )
        patch_policy_sha = auth_res.get("policy_sha256")
        patch_auth_verified = bool(auth_res.get("ok"))
        if not patch_auth_verified:
            for err in auth_res.get("errors", []):
                if "duplicate" in err.lower():
                    anomalies["duplicate"].append(err)
                else:
                    anomalies["unknown_provenance"].append(err)

    included_golden: dict[str, str] = {}
    excluded_by_policy: dict[str, dict[str, str]] = {}
    for rel, g_sha in golden_entries.items():
        excluded, reason = is_excluded_rel(rel)
        if excluded:
            excluded_by_policy[rel] = {
                "golden_sha256": g_sha,
                "reason": reason or "policy_excluded",
            }
        else:
            included_golden[rel] = g_sha

    # Walk staging_root without following symlinks to catch rogue files and links
    disk_files: set[str] = set()
    if staging_root_resolved.is_dir() and not is_reparse_or_symlink(staging_root):
        for dirpath, dirnames, filenames in os.walk(
            staging_root_resolved, followlinks=False
        ):
            base = Path(dirpath)
            keep_dirs: list[str] = []
            for dname in sorted(dirnames):
                dp = base / dname
                rel_d = dp.relative_to(staging_root_resolved).as_posix()
                if is_reparse_or_symlink(dp):
                    anomalies["unexpected_link"].append(rel_d)
                else:
                    keep_dirs.append(dname)
            dirnames[:] = keep_dirs

            for fname in sorted(filenames):
                fp = base / fname
                rel_f = fp.relative_to(staging_root_resolved).as_posix()
                if is_reparse_or_symlink(fp):
                    anomalies["unexpected_link"].append(rel_f)
                    continue
                if fp.is_file():
                    disk_files.add(rel_f)

    applied_files: dict[str, str] = {}
    modified_from_golden: dict[str, dict[str, str]] = {}
    missing_from_staging: list[str] = []

    for rel, g_sha in included_golden.items():
        p = staging_root_resolved / rel
        if is_reparse_or_symlink(p) or _has_link_component(p, staging_root_resolved):
            if rel not in anomalies["unexpected_link"]:
                anomalies["unexpected_link"].append(rel)
            missing_from_staging.append(rel)
            continue
        if not p.is_file():
            missing_from_staging.append(rel)
            continue
        actual_sha = sha256_file(p)
        applied_files[rel] = actual_sha
        expected_sha = (
            intentional_patches[rel]["candidate_sha256"]
            if (active_candidate_path is not None and rel in intentional_patches)
            else g_sha
        )
        if active_candidate_path is not None and rel in candidate_expected:
            if candidate_expected[rel] != expected_sha:
                anomalies["unknown_provenance"].append(
                    f"candidate expected sha mismatch for {rel}"
                )
        if actual_sha != expected_sha:
            modified_from_golden[rel] = {
                "golden_sha256": g_sha,
                "expected_sha256": expected_sha,
                "applied_sha256": actual_sha,
            }
            anomalies["modified"].append(rel)

    extra_applied: list[str] = []
    for extra_rel in EXTRA_APPLIED_FILES:
        p = staging_root_resolved / extra_rel
        if is_reparse_or_symlink(p):
            if extra_rel not in anomalies["unexpected_link"]:
                anomalies["unexpected_link"].append(extra_rel)
            continue
        if p.is_file() and extra_rel not in applied_files:
            extra_sha = sha256_file(p)
            # Provenance check for extra applied MANIFEST.sha256
            if extra_rel == "MANIFEST.sha256":
                if golden_manifest_resolved == p.resolve():
                    provenance_ok = extra_sha == golden_manifest_sha
                else:
                    try:
                        extra_entries = load_golden_manifest(p)
                        provenance_ok = extra_entries == golden_entries
                    except Exception:
                        provenance_ok = False
                if not provenance_ok:
                    anomalies["unknown_provenance"].append(
                        f"extra_applied {extra_rel} does not match golden manifest"
                    )
            applied_files[extra_rel] = extra_sha
            extra_applied.append(extra_rel)

    # Detect unexpected/rogue files on disk in staging_root
    known_staging = (
        set(included_golden.keys())
        | set(excluded_by_policy.keys())
        | set(EXTRA_APPLIED_FILES)
    )
    for rel_f in sorted(disk_files - known_staging):
        parts = Path(rel_f).parts
        # Runtime Python bytecode inside __pycache__ in source tree is ignored
        # during source inventory build (but NEVER ignored in verify_applied_tree).
        if "__pycache__" in parts and Path(rel_f).suffix == ".pyc":
            continue
        anomalies["unexpected"].append(rel_f)

    anomalies["missing"].extend(sorted(missing_from_staging))
    for cat in ANOMALY_CATEGORIES:
        anomalies[cat] = sorted(set(anomalies[cat]))

    applied_files = dict(sorted(applied_files.items()))
    extra_applied.sort()
    missing_from_staging.sort()

    golden_total = len(golden_entries)
    excluded_count = len(excluded_by_policy)
    included_golden_count = len(included_golden)
    extra_applied_count = len(extra_applied)
    applied_total = len(applied_files)
    anomaly_total = sum(len(v) for v in anomalies.values())

    reconciled = (
        anomaly_total == 0
        and not missing_from_staging
        and not modified_from_golden
        and (included_golden_count + excluded_count == golden_total)
        and (applied_total == included_golden_count + extra_applied_count)
    )

    inventory: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "golden_manifest": golden_manifest_resolved.name,
        "golden_manifest_sha256": golden_manifest_sha,
        "candidate_manifest": (
            active_candidate_path.name if active_candidate_path is not None else None
        ),
        "candidate_manifest_sha256": candidate_manifest_sha,
        "patch_authorization_policy": patch_policy_name,
        "patch_authorization_policy_sha256": patch_policy_sha,
        "patch_authorization_verified": patch_auth_verified,
        "intentional_patches": intentional_patches,
        "policy": {
            "excluded_dir_names": sorted(EXCLUDED_DIR_NAMES),
            "excluded_dir_prefixes": list(EXCLUDED_DIR_PREFIXES),
            "excluded_suffixes": sorted(EXCLUDED_SUFFIXES),
            "extra_applied_files": list(EXTRA_APPLIED_FILES),
        },
        "counts": {
            "golden_total": golden_total,
            "excluded_count": excluded_count,
            "included_golden_count": included_golden_count,
            "extra_applied_count": extra_applied_count,
            "applied_total": applied_total,
            "intentional_patches_count": len(intentional_patches),
            "modified_from_golden_count": len(modified_from_golden),
            "missing_from_staging_count": len(missing_from_staging),
            "anomaly_total": anomaly_total,
        },
        "reconciled": reconciled,
        "anomalies": anomalies,
        "applied_files": applied_files,
        "extra_applied": extra_applied,
        "excluded_by_policy": excluded_by_policy,
        "modified_from_golden": modified_from_golden,
        "missing_from_staging": missing_from_staging,
    }
    inventory["inventory_sha256"] = compute_inventory_sha256(inventory)
    return inventory


def verify_inventory_digest(inventory: dict[str, Any]) -> bool:
    if not isinstance(inventory, dict):
        return False
    claimed = inventory.get("inventory_sha256")
    if not isinstance(claimed, str) or not _HEX64_RE.match(claimed):
        return False
    return compute_inventory_sha256(inventory) == claimed


def write_applied_inventory(
    inventory: dict[str, Any], out_path: Path
) -> tuple[Path, Path]:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not verify_inventory_digest(inventory):
        raise ValueError("refusing to write inventory with invalid inventory_sha256")
    out_path.write_text(
        json.dumps(inventory, indent=2, sort_keys=True, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    sha_path = out_path.with_suffix(out_path.suffix + ".sha256")
    file_sha = sha256_file(out_path)
    sha_path.write_text(
        f"{inventory['inventory_sha256']}  inventory_canonical\n"
        f"{file_sha}  {out_path.name}\n",
        encoding="utf-8",
    )
    return out_path, sha_path


def load_and_verify_applied_inventory(
    inventory_path: Path, expected_inventory_sha256: str | None = None
) -> dict[str, Any]:
    inventory_path = Path(inventory_path)
    if is_reparse_or_symlink(inventory_path):
        raise ValueError(
            f"refusing symlink/reparse applied inventory: {inventory_path}"
        )
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    if not isinstance(inventory, dict) or not isinstance(
        inventory.get("applied_files"), dict
    ):
        raise ValueError(f"invalid applied inventory structure: {inventory_path}")
    if not verify_inventory_digest(inventory):
        raise ValueError(
            f"applied inventory tamper detected (inventory_sha256 mismatch): {inventory_path}"
        )
    if (
        expected_inventory_sha256 is not None
        and inventory["inventory_sha256"] != expected_inventory_sha256
    ):
        raise ValueError(
            "applied inventory digest does not match expected_inventory_sha256"
        )
    sha_sidecar = inventory_path.with_suffix(inventory_path.suffix + ".sha256")
    if sha_sidecar.is_file():
        actual_file_sha = sha256_file(inventory_path)
        for line in sha_sidecar.read_text(encoding="utf-8").splitlines():
            digest, _, label = line.partition("  ")
            label = label.strip()
            digest = digest.strip().lower()
            if label == "inventory_canonical" and digest != inventory["inventory_sha256"]:
                raise ValueError("sidecar inventory_canonical digest mismatch")
            if label == inventory_path.name and digest != actual_file_sha:
                raise ValueError("sidecar file sha256 mismatch (tampered JSON)")
    return inventory


def apply_staging_tree(
    staging_root: Path,
    dest_dir: Path,
    golden_manifest_path: Path | None = None,
    candidate_manifest_path: Path | None = None,
    use_candidate_manifest: bool = True,
) -> dict[str, Any]:
    """Copy policy-included staging files to dest_dir and return applied inventory."""
    staging_root = Path(staging_root)
    dest_dir = Path(dest_dir)
    if is_reparse_or_symlink(dest_dir):
        raise ValueError(f"refusing symlink/reparse dest_dir: {dest_dir}")
    inventory = build_applied_inventory(
        staging_root,
        golden_manifest_path=golden_manifest_path,
        candidate_manifest_path=candidate_manifest_path,
        use_candidate_manifest=use_candidate_manifest,
    )
    if not inventory["reconciled"]:
        raise ValueError(
            f"staging tree not reconciled with golden manifest: "
            f"anomalies={inventory['anomalies']}"
        )
    staging_resolved = staging_root.resolve()
    dest_resolved = dest_dir.resolve()
    for rel, expected_sha in inventory["applied_files"].items():
        norm_rel, err = validate_rel_path(rel)
        if norm_rel is None:
            raise ValueError(f"unsafe applied path {rel!r}: {err}")
        src = staging_resolved / norm_rel
        dst = dest_resolved / norm_rel
        if is_reparse_or_symlink(src) or _has_link_component(src, staging_resolved):
            raise ValueError(f"refusing symlink/reparse source: {norm_rel}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        if is_reparse_or_symlink(dst) or _has_link_component(dst, dest_resolved):
            raise ValueError(f"refusing symlink/reparse destination: {norm_rel}")
        shutil.copy2(src, dst)
        if sha256_file(dst) != expected_sha:
            raise ValueError(f"post-copy hash mismatch for {norm_rel}")
    return inventory


def verify_applied_tree(
    dest_dir: Path,
    inventory: dict[str, Any],
    patch_policy_path: Path | None = None,
) -> dict[str, Any]:
    """Verify dest_dir matches the applied inventory exactly.

    Flags ALL 7 anomaly categories including extra `.pyc`, `__pycache__`,
    symlinks, Windows junctions/reparse points, missing/modified files,
    invalid paths, and unknown provenance. Enforces independent patch
    authorization whenever candidate patches are present.
    """
    dest_path = Path(dest_dir)
    anomalies = _empty_anomalies()
    digest_ok = verify_inventory_digest(inventory)
    if not digest_ok:
        anomalies["unknown_provenance"].append("invalid_inventory_sha256")
    if not isinstance(inventory, dict) or not _HEX64_RE.match(
        str(inventory.get("golden_manifest_sha256", ""))
    ):
        anomalies["unknown_provenance"].append("missing_or_invalid_golden_manifest_sha256")

    if isinstance(inventory, dict) and (
        inventory.get("candidate_manifest") or inventory.get("intentional_patches")
    ):
        policy_file = (
            Path(patch_policy_path)
            if patch_policy_path is not None
            else (Path(__file__).resolve().parent / AUTHORIZED_POLICY_FILENAME)
        )
        auth_ok, auth_errs = verify_inventory_intentional_patches(inventory, policy_file)
        if not auth_ok:
            anomalies["unknown_provenance"].extend(auth_errs)

    raw_expected = inventory.get("applied_files", {}) if isinstance(inventory, dict) else {}
    if not isinstance(raw_expected, dict):
        anomalies["unknown_provenance"].append("invalid_applied_files_mapping")
        raw_expected = {}

    # Carry forward any manifest-level anomalies from inventory
    inv_anomalies = inventory.get("anomalies", {}) if isinstance(inventory, dict) else {}
    if isinstance(inv_anomalies, dict):
        for cat in ("duplicate", "invalid_path", "unknown_provenance"):
            vals = inv_anomalies.get(cat, [])
            if isinstance(vals, list):
                anomalies[cat].extend(str(v) for v in vals)

    expected: dict[str, str] = {}
    for raw_rel, raw_sha in sorted(raw_expected.items()):
        norm_rel, err = validate_rel_path(raw_rel)
        if norm_rel is None:
            anomalies["invalid_path"].append(f"{raw_rel!r} ({err})")
            continue
        if norm_rel in expected:
            anomalies["duplicate"].append(norm_rel)
            continue
        digest = str(raw_sha).strip().lower()
        if not _HEX64_RE.match(digest):
            anomalies["unknown_provenance"].append(f"invalid_digest:{norm_rel}")
            continue
        expected[norm_rel] = digest

    present: set[str] = set()
    if is_reparse_or_symlink(dest_path):
        anomalies["unexpected_link"].append(str(dest_path))
    elif dest_path.is_dir():
        dest_resolved = dest_path.resolve()
        for dirpath, dirnames, filenames in os.walk(dest_resolved, followlinks=False):
            base = Path(dirpath)
            keep_dirs: list[str] = []
            for dname in sorted(dirnames):
                dp = base / dname
                rel_d = dp.relative_to(dest_resolved).as_posix()
                if is_reparse_or_symlink(dp):
                    anomalies["unexpected_link"].append(rel_d)
                else:
                    keep_dirs.append(dname)
            dirnames[:] = keep_dirs

            for fname in sorted(filenames):
                fp = base / fname
                rel_f = fp.relative_to(dest_resolved).as_posix()
                if is_reparse_or_symlink(fp):
                    anomalies["unexpected_link"].append(rel_f)
                    continue
                if fp.is_file():
                    present.add(rel_f)

    dest_resolved = dest_path.resolve() if dest_path.exists() else dest_path
    for rel, digest in sorted(expected.items()):
        p = dest_resolved / rel
        if is_reparse_or_symlink(p) or (
            dest_path.exists() and _has_link_component(p, dest_resolved)
        ):
            anomalies["unexpected_link"].append(rel)
            anomalies["missing"].append(rel)
        elif not p.is_file():
            anomalies["missing"].append(rel)
        elif sha256_file(p) != digest:
            anomalies["modified"].append(rel)

    for rel in sorted(present - set(expected.keys())):
        anomalies["unexpected"].append(rel)

    for cat in ANOMALY_CATEGORIES:
        anomalies[cat] = sorted(set(anomalies[cat]))

    missing = anomalies["missing"]
    mismatch = anomalies["modified"]
    unexpected = anomalies["unexpected"]
    unexpected_links = anomalies["unexpected_link"]
    anomaly_total = sum(len(v) for v in anomalies.values())

    ok = (
        digest_ok
        and bool(inventory.get("reconciled"))
        and anomaly_total == 0
    )
    return {
        "ok": ok,
        "digest_ok": digest_ok,
        "inventory_sha256": inventory.get("inventory_sha256") if isinstance(inventory, dict) else None,
        "expected_count": len(expected),
        "present_count": len(present),
        "missing": missing,
        "mismatch": mismatch,
        "unexpected": unexpected,
        "unexpected_links": unexpected_links,
        "anomalies": anomalies,
        "anomaly_total": anomaly_total,
    }


def rollback_applied_tree(
    target_root: Path,
    inventory: dict[str, Any],
    staging_dir_name: str = "staging_integrated",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Remove ONLY inventory['applied_files'] from target_root/staging_dir_name.

    P0 Data Safety guarantees:
    - Enforces strict path confinement inside target_root (rejects `..`, drive/UNC,
      absolute paths, and any resolved path outside target_root/staging_dir_name).
    - Refuses symlinks and Windows junctions/reparse points; never follows or
      deletes targets outside scope.
    - Enforces ownership & SHA-256 content integrity: ONLY unlinks files listed
      in the verified inventory whose on-disk SHA-256 matches the applied record.
      Never deletes externally modified files or unknown/untracked files.
    """
    if not verify_inventory_digest(inventory):
        raise ValueError("refusing rollback: invalid applied inventory_sha256")
    applied_map = inventory.get("applied_files")
    if not isinstance(applied_map, dict):
        raise ValueError("refusing rollback: missing applied_files dict")

    target_root_path = Path(target_root)
    raw_staging_dir = _validate_staging_dir_name(staging_dir_name, target_root_path)
    resolved_root = target_root_path.resolve()
    resolved_staging = raw_staging_dir.resolve()

    removed: list[str] = []
    missing: list[str] = []
    mismatch: list[str] = []

    for raw_rel, raw_digest in sorted(applied_map.items()):
        norm_rel, err = validate_rel_path(raw_rel)
        if norm_rel is None:
            raise ValueError(f"unsafe rollback path {raw_rel!r}: {err}")
        digest = str(raw_digest).strip().lower()
        if not _HEX64_RE.match(digest):
            raise ValueError(f"invalid rollback digest for {norm_rel!r}")

        raw_file = raw_staging_dir / norm_rel
        if _has_link_component(raw_file, target_root_path):
            raise ValueError(
                f"refusing symlink/reparse rollback path: {norm_rel!r}"
            )
        resolved_file = raw_file.resolve()
        if (
            resolved_file == resolved_staging
            or resolved_file == resolved_root
            or not resolved_file.is_relative_to(resolved_staging)
            or not resolved_file.is_relative_to(resolved_root)
        ):
            raise ValueError(
                f"unsafe rollback path escapes target_root: {norm_rel!r}"
            )
        if not resolved_file.is_file():
            missing.append(norm_rel)
            continue
        if sha256_file(resolved_file) != digest:
            mismatch.append(norm_rel)
            continue
        removed.append(norm_rel)
        if not dry_run:
            resolved_file.unlink()

    if (
        not dry_run
        and raw_staging_dir.is_dir()
        and not is_reparse_or_symlink(raw_staging_dir)
    ):
        for dirpath, _dirnames, _filenames in os.walk(
            resolved_staging, topdown=False, followlinks=False
        ):
            d = Path(dirpath)
            if is_reparse_or_symlink(d):
                continue
            if not d.resolve().is_relative_to(resolved_staging):
                continue
            try:
                d.rmdir()
            except OSError:
                pass
        try:
            if not is_reparse_or_symlink(raw_staging_dir):
                raw_staging_dir.rmdir()
        except OSError:
            pass

    counts = inventory.get("counts", {})
    return {
        "dry_run": dry_run,
        "staging_dir": staging_dir_name,
        "inventory_sha256": inventory["inventory_sha256"],
        "golden_total": counts.get("golden_total"),
        "excluded_count": counts.get("excluded_count"),
        "applied_total": counts.get("applied_total"),
        "removed": len(removed),
        "would_remove": removed if dry_run else [],
        "missing": missing,
        "mismatch": mismatch,
        "ok": not missing and not mismatch,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--staging-root",
        type=Path,
        default=Path(__file__).resolve().parent / "staging_integrated",
    )
    ap.add_argument("--golden-manifest", type=Path, default=None)
    ap.add_argument("--candidate-manifest", type=Path, default=None)
    ap.add_argument("--no-candidate-manifest", action="store_true")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--verify-dir", type=Path, default=None)
    args = ap.parse_args(argv)

    inv = build_applied_inventory(
        args.staging_root,
        golden_manifest_path=args.golden_manifest,
        candidate_manifest_path=args.candidate_manifest,
        use_candidate_manifest=not args.no_candidate_manifest,
    )
    if args.out is not None:
        write_applied_inventory(inv, args.out)
    if args.verify_dir is not None:
        ver = verify_applied_tree(args.verify_dir, inv)
        print(json.dumps(ver, indent=2, sort_keys=True))
        return 0 if ver["ok"] else 2
    print(
        json.dumps(
            {
                "reconciled": inv["reconciled"],
                "counts": inv["counts"],
                "anomalies": inv["anomalies"],
                "inventory_sha256": inv["inventory_sha256"],
                "modified_from_golden": sorted(inv["modified_from_golden"].keys()),
                "missing_from_staging": inv["missing_from_staging"],
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0 if inv["reconciled"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
