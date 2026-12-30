#!/usr/bin/env python3
"""Remove reconciled applied staging_integrated files from a target directory.

Reconciles dynamically against the shared Applied Inventory (golden manifest
plus policy exclusion rules, verified by inventory_sha256). Refuses paths
outside target/staging_integrated and verifies SHA-256 before unlink.
Never hardcodes file counts (54 or 164).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

# rollback-targets: staging_integrated

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

try:
    from applied_inventory import (
        build_applied_inventory,
        load_and_verify_applied_inventory,
        load_golden_manifest,
        rollback_applied_tree,
        sha256_file,
    )
except ImportError:
    build_applied_inventory = None  # type: ignore[assignment]
    load_and_verify_applied_inventory = None  # type: ignore[assignment]
    load_golden_manifest = None  # type: ignore[assignment]
    rollback_applied_tree = None  # type: ignore[assignment]

    def sha256_file(path: Path) -> str:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()


def _is_reparse_or_symlink(path: Path) -> bool:
    import stat
    try:
        if os.path.islink(path) or path.is_symlink():
            return True
        st = os.lstat(path)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    if stat.S_ISLNK(st.st_mode):
        return True
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    return bool(getattr(st, "st_file_attributes", 0) & reparse_flag)


def _fallback_rollback_files(
    root: Path, staging_dir_name: str, files_map: dict[str, str], dry_run: bool
) -> dict:
    if (
        not isinstance(staging_dir_name, str)
        or not staging_dir_name
        or "\x00" in staging_dir_name
        or staging_dir_name.startswith(("/", "\\"))
        or ".." in Path(staging_dir_name.replace("\\", "/")).parts
        or ":" in staging_dir_name
    ):
        raise SystemExit(f"unsafe staging_dir_name {staging_dir_name!r}")
    if _is_reparse_or_symlink(root):
        raise SystemExit(f"unsafe symlink/reparse root {root}")
    resolved_root = root.resolve()
    raw_staging = root / staging_dir_name
    if _is_reparse_or_symlink(raw_staging):
        raise SystemExit(f"unsafe symlink/reparse staging_dir {staging_dir_name!r}")
    staging_root = raw_staging.resolve()
    if staging_root == resolved_root or not staging_root.is_relative_to(resolved_root):
        raise SystemExit(f"unsafe staging_dir_name escapes root: {staging_dir_name!r}")
    removed: list[str] = []
    missing: list[str] = []
    mismatch: list[str] = []
    for rel, digest in sorted(files_map.items()):
        norm = str(rel).replace("\\", "/")
        if (
            not norm
            or "\x00" in norm
            or norm.startswith("/")
            or ":" in norm
            or any(part in ("", ".", "..") for part in norm.split("/"))
        ):
            raise SystemExit(f"unsafe {rel}")
        raw = raw_staging / norm
        cur = raw
        while True:
            if _is_reparse_or_symlink(cur):
                raise SystemExit(f"unsafe symlink/reparse {rel}")
            if cur == root or cur.parent == cur:
                break
            cur = cur.parent
        p = raw.resolve()
        if (
            p == staging_root
            or not p.is_relative_to(staging_root)
            or not p.is_relative_to(resolved_root)
        ):
            raise SystemExit(f"unsafe {rel}")
        if not p.is_file():
            missing.append(rel)
            continue
        if sha256_file(p) != digest:
            mismatch.append(rel)
            continue
        removed.append(rel)
        if not dry_run:
            p.unlink()
    if not dry_run and raw_staging.is_dir() and not _is_reparse_or_symlink(raw_staging):
        for dirpath, _dirnames, _filenames in os.walk(
            staging_root, topdown=False, followlinks=False
        ):
            d = Path(dirpath)
            if _is_reparse_or_symlink(d):
                continue
            if not d.resolve().is_relative_to(staging_root):
                continue
            try:
                d.rmdir()
            except OSError:
                pass
        try:
            if not _is_reparse_or_symlink(raw_staging):
                raw_staging.rmdir()
        except OSError:
            pass
    return {
        "dry_run": dry_run,
        "staging_dir": staging_dir_name,
        "removed": len(removed),
        "would_remove": removed if dry_run else [],
        "missing": missing,
        "mismatch": mismatch,
        "ok": not missing and not mismatch,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("target", nargs="?", default=".")
    ap.add_argument(
        "--applied-inventory",
        default=os.environ.get("GATE02_APPLIED_INVENTORY"),
        help="Path to verified applied inventory JSON (shared with apply/verify).",
    )
    ap.add_argument(
        "--manifest",
        default=None,
        help="Optional golden manifest (MANIFEST.sha256 or staging_164_manifest.json) "
        "or applied inventory JSON.",
    )
    ap.add_argument(
        "--candidate-manifest",
        default=None,
        help="Optional Candidate Applied Manifest JSON linked to golden S8.",
    )
    ap.add_argument(
        "--staging-dir",
        default="staging_integrated",
        help="Target staging directory name under target (default: staging_integrated).",
    )
    ap.add_argument(
        "--full-golden",
        action="store_true",
        help="Explicitly target every golden manifest entry without policy filtering.",
    )
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.target).resolve()
    staging_dir_name = args.staging_dir
    staging_path = root / staging_dir_name

    # 1. Explicit verified Applied Inventory (CLI or GATE02_APPLIED_INVENTORY env)
    if args.applied_inventory:
        inv_path = Path(args.applied_inventory)
        if load_and_verify_applied_inventory is None:
            data = json.loads(inv_path.read_text(encoding="utf-8"))
            res = _fallback_rollback_files(
                root, staging_dir_name, data["applied_files"], args.dry_run
            )
        else:
            inv = load_and_verify_applied_inventory(inv_path)
            res = rollback_applied_tree(
                root, inv, staging_dir_name=staging_dir_name, dry_run=args.dry_run
            )
        print(json.dumps(res, sort_keys=True))
        return 0 if res["ok"] else 2

    # 2. Explicit --manifest
    if args.manifest:
        mpath = Path(args.manifest)
        if mpath.suffix.lower() == ".json":
            raw_json = json.loads(mpath.read_text(encoding="utf-8"))
            if "applied_files" in raw_json and load_and_verify_applied_inventory is not None:
                inv = load_and_verify_applied_inventory(mpath)
                res = rollback_applied_tree(
                    root, inv, staging_dir_name=staging_dir_name, dry_run=args.dry_run
                )
                print(json.dumps(res, sort_keys=True))
                return 0 if res["ok"] else 2
            if args.full_golden:
                files_map = raw_json["files"]
                res = _fallback_rollback_files(
                    root, staging_dir_name, files_map, args.dry_run
                )
                print(json.dumps(res, sort_keys=True))
                return 0 if res["ok"] else 2
        if build_applied_inventory is not None and not args.full_golden:
            inv = build_applied_inventory(staging_path, mpath)
            res = rollback_applied_tree(
                root, inv, staging_dir_name=staging_dir_name, dry_run=args.dry_run
            )
            print(json.dumps(res, sort_keys=True))
            return 0 if res["ok"] else 2
        if load_golden_manifest is not None:
            files_map = load_golden_manifest(mpath)
            res = _fallback_rollback_files(
                root, staging_dir_name, files_map, args.dry_run
            )
            print(json.dumps(res, sort_keys=True))
            return 0 if res["ok"] else 2

    # 3. Default reconciled mode: dynamically build applied inventory from
    # golden manifest (staging_integrated/MANIFEST.sha256 or sibling
    # staging_164_manifest.json) + policy rules.
    golden_candidates = [
        staging_path / "MANIFEST.sha256",
        _HERE / "staging_164_manifest.json",
        root / "s8_integration" / "staging_164_manifest.json",
    ]
    golden_path = next((p for p in golden_candidates if p.is_file()), None)
    if golden_path is None:
        raise SystemExit("no applied inventory or golden manifest found")

    if build_applied_inventory is not None and not args.full_golden:
        cand_path = Path(args.candidate_manifest) if args.candidate_manifest else None
        inv = build_applied_inventory(
            staging_path,
            golden_manifest_path=golden_path,
            candidate_manifest_path=cand_path,
        )
        res = rollback_applied_tree(
            root, inv, staging_dir_name=staging_dir_name, dry_run=args.dry_run
        )
    else:
        files_map = (
            load_golden_manifest(golden_path)
            if load_golden_manifest is not None
            else json.loads(golden_path.read_text(encoding="utf-8"))["files"]
        )
        res = _fallback_rollback_files(
            root, staging_dir_name, files_map, args.dry_run
        )
    print(json.dumps(res, sort_keys=True))
    return 0 if res["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
