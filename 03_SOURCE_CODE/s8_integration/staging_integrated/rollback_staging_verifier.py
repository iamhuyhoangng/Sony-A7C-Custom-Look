#!/usr/bin/env python3
"""VM_STAGING_UNMERGED (S2 builder): deterministic rollback/staging
verifier. SIMULATOR_CONTRACT_PENDING_BODY_VERIFY; 0/18 body-verified;
REAL CAMERA NO-GO; isp_sync_gate=0. VM only.

Verifies that the staging tree can be rolled back / re-materialised
exactly from MANIFEST.sha256:
- every manifest entry exists under the root with a matching SHA-256;
- every file under the root (except MANIFEST.sha256 itself and
  __pycache__) is listed in the manifest -- no unlisted drift, so a
  rollback copy is complete;
- product modules parse and contain no unlink/remove/rmtree calls
  (zero-unlink contract, AST-checked);
- staging labels/locks are present (VM_STAGING_UNMERGED,
  SIMULATOR_CONTRACT_PENDING_BODY_VERIFY, 0/18, NO-GO, isp_sync_gate=0);
- optional --simulate-rollback-to DIR: copy manifest-listed files to a
  fresh directory and re-verify hashes there (the rollback rehearsal).

Deterministic JSON: sorted keys/lists, relative paths only, no
timestamps. Exit 0 iff verdict PASS. Read-only unless
--simulate-rollback-to is given (writes only inside that directory,
which must not already contain files).
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import shutil
import sys
from pathlib import Path

LABEL = "SIMULATOR_CONTRACT_PENDING_BODY_VERIFY"
PRODUCT_MODULES = ("shot_store.py", "capture_candidate.py",
                   "input_dispatch.py", "playback.py", "integrated.py",
                   "fault_injection.py", "lcd_fuzz.py",
                   "recovery_drill.py", "rollback_staging_verifier.py")
_FORBIDDEN_CALLS = {"unlink", "remove", "rmtree", "removedirs"}


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse_manifest(path: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        digest, _, rel = line.partition("  ")
        rel = rel.strip()
        if rel.startswith("./"):
            rel = rel[2:]
        entries[rel] = digest.strip()
    return entries


def _tree_files(root: Path) -> list[str]:
    out = []
    for path in sorted(root.rglob("*")):
        if path.is_dir() or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(root).as_posix()
        if rel == "MANIFEST.sha256":
            continue
        out.append(rel)
    return sorted(out)


def verify(root: Path, manifest_path: Path | None = None) -> dict:
    root = Path(root)
    manifest_path = manifest_path or (root / "MANIFEST.sha256")
    checks: dict[str, bool] = {}
    details: dict[str, list[str]] = {
        "missing": [], "hash_mismatch": [], "unlisted": [],
        "forbidden_calls": [], "label_missing": []}
    entries = _parse_manifest(manifest_path)
    for rel, digest in sorted(entries.items()):
        path = root / rel
        if not path.is_file() or path.is_symlink():
            details["missing"].append(rel)
        elif _sha(path) != digest:
            details["hash_mismatch"].append(rel)
    checks["manifest_entries_present"] = not details["missing"]
    checks["manifest_hashes_match"] = not details["hash_mismatch"]
    unlisted = sorted(set(_tree_files(root)) - set(entries))
    details["unlisted"] = unlisted
    checks["no_unlisted_files"] = not unlisted
    checks["manifest_covers_product_modules"] = all(
        m in entries for m in PRODUCT_MODULES)
    # Zero-unlink AST check on product modules.
    for module in PRODUCT_MODULES:
        path = root / module
        if not path.is_file():
            details["forbidden_calls"].append(f"{module}:missing")
            continue
        tree = ast.parse(path.read_text(), filename=module)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(
                    node.func, ast.Attribute) \
                    and node.func.attr in _FORBIDDEN_CALLS:
                details["forbidden_calls"].append(
                    f"{module}:{node.func.attr}@{node.lineno}")
    checks["zero_unlink"] = not details["forbidden_calls"]
    # Labels / locks.
    readme = (root / "README.md").read_text() \
        if (root / "README.md").is_file() else ""
    for token in ("VM_STAGING_UNMERGED", LABEL, "0/18", "NO-GO",
                  "isp_sync_gate=0"):
        if token not in readme:
            details["label_missing"].append(f"README:{token}")
    for module in PRODUCT_MODULES:
        path = root / module
        if path.is_file() and LABEL not in path.read_text():
            details["label_missing"].append(module)
    checks["labels_and_locks_present"] = not details["label_missing"]
    verdict = "PASS" if all(checks.values()) else "FAIL"
    return {"label": LABEL, "staging": "VM_STAGING_UNMERGED",
            "verifier": "rollback_staging_verifier",
            "manifest_entries": len(entries),
            "tree_files": len(_tree_files(root)),
            "checks": dict(sorted(checks.items())),
            "details": {k: sorted(v) for k, v in sorted(details.items())},
            "verdict": verdict}


def simulate_rollback(root: Path, dest: Path) -> dict:
    """Copy manifest-listed files to a fresh dest and re-verify."""
    root, dest = Path(root), Path(dest)
    if dest.exists() and any(dest.iterdir()):
        return {"simulated": False,
                "error": "destination exists and is not empty",
                "verdict": "FAIL"}
    entries = _parse_manifest(root / "MANIFEST.sha256")
    for rel in sorted(entries):
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / rel, target)
    shutil.copyfile(root / "MANIFEST.sha256", dest / "MANIFEST.sha256")
    report = verify(dest)
    return {"simulated": True, "files_copied": len(entries),
            "dest_verdict": report["verdict"],
            "dest_checks": report["checks"],
            "verdict": report["verdict"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path,
                    default=Path(__file__).resolve().parent)
    ap.add_argument("--manifest", type=Path, default=None)
    ap.add_argument("--simulate-rollback-to", type=Path, default=None)
    ap.add_argument("--output", type=Path, default=None)
    args = ap.parse_args(argv)
    report = verify(args.root, args.manifest)
    if args.simulate_rollback_to:
        report["rollback_simulation"] = simulate_rollback(
            args.root, args.simulate_rollback_to)
        if report["rollback_simulation"]["verdict"] != "PASS":
            report["verdict"] = "FAIL"
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(text)
    print(text, end="")
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
