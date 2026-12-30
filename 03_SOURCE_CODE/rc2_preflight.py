#!/usr/bin/env python3
"""RC2 P0 Reproducible Delivery Preflight Checker (Option B).

Verifies:
  1. Python runtime & required packages (numpy, PIL, pytest).
  2. Distributable pure-Python source & golden S8 manifests bundled in the ZIP.
  3. External frozen assets referenced by FREEZE_SHA256SUMS.txt via --frozen-dir
     (never bundled inside the public audit ZIP).

Fail-closed contract:
  - Always prints structured JSON to stdout.
  - Returns exit code 0 with status="READY" when all checks pass.
  - Returns exit code 2 with status="BLOCKED" and exact missing/mismatched
    paths + expected SHA-256s when external frozen assets or dependencies are
    absent or invalid. NEVER emits an unhandled Python traceback.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import sys
from pathlib import Path
from typing import Any


INVENTORY_CANDIDATES = (
    Path("HOANG_A7C_DEC29_PRODUCT_RC21") / "08_DEPENDENCY_INVENTORY.json",
    Path("HOANG_A7C_DEC29_PRODUCT_RC2") / "08_DEPENDENCY_INVENTORY.json",
)
INVENTORY_REL = INVENTORY_CANDIDATES[0]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _resolve_external_asset(frozen_dir: Path, rel_path: str) -> Path:
    """Resolve an entry from FREEZE_SHA256SUMS.txt relative to --frozen-dir.

    Entries prefixed with 'frozen/' live directly under frozen_dir; sibling
    repo trees ('lut/', 'HOANG_CREATIVE_LOOKS/') resolve under frozen_dir.parent
    with fallback to frozen_dir/<rel_path>.
    """
    norm = rel_path.replace("\\", "/").lstrip("/")
    if norm.startswith("frozen/"):
        sub = norm[len("frozen/") :]
        return frozen_dir / sub
    sibling = frozen_dir.parent / norm
    if sibling.is_file():
        return sibling
    alt = frozen_dir / norm
    if alt.is_file():
        return alt
    return sibling


def _check_packages(spec: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    required_results: list[dict[str, Any]] = []
    optional_results: list[dict[str, Any]] = []

    for pkg in spec.get("required_packages", []):
        mod_name = pkg["import_name"]
        try:
            mod = importlib.import_module(mod_name)
            ver = getattr(mod, "__version__", "unknown")
            required_results.append(
                {"package": pkg["pip_name"], "import_name": mod_name, "ok": True, "version": str(ver)}
            )
        except Exception as exc:
            required_results.append(
                {"package": pkg["pip_name"], "import_name": mod_name, "ok": False, "error": str(exc)}
            )

    for pkg in spec.get("optional_packages", []):
        mod_name = pkg["import_name"]
        try:
            mod = importlib.import_module(mod_name)
            ver = getattr(mod, "__version__", "unknown")
            optional_results.append(
                {"package": pkg["pip_name"], "import_name": mod_name, "ok": True, "version": str(ver)}
            )
        except Exception as exc:
            optional_results.append(
                {"package": pkg["pip_name"], "import_name": mod_name, "ok": False, "error": str(exc)}
            )

    return required_results, optional_results


def run_preflight(root_dir: Path, frozen_dir: Path) -> dict[str, Any]:
    inv_path = next((root_dir / rel for rel in INVENTORY_CANDIDATES if (root_dir / rel).is_file()), None)
    if inv_path is None:
        return {
            "status": "BLOCKED",
            "exit_code": 2,
            "reason": "missing_dependency_inventory",
            "root_dir": str(root_dir),
            "frozen_dir": str(frozen_dir),
            "missing": [{"rel_path": str(INVENTORY_REL).replace("\\", "/"), "expected_sha256": None}],
            "mismatched": [],
        }

    inventory = json.loads(inv_path.read_text(encoding="utf-8"))
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    py_ok = sys.version_info >= (3, 10)
    req_pkgs, opt_pkgs = _check_packages(inventory.get("python_runtime", {}))

    dist_checked: list[dict[str, Any]] = []
    missing_dist: list[dict[str, Any]] = []
    mismatched_dist: list[dict[str, Any]] = []

    for item in inventory.get("distributable_files", []):
        rel = item["rel_path"]
        exp = item["sha256"]
        target = root_dir / rel
        if not target.is_file():
            entry = {"rel_path": rel, "expected_sha256": exp, "actual_sha256": None, "ok": False, "reason": "missing"}
            dist_checked.append(entry)
            missing_dist.append(entry)
        else:
            got = _sha256_file(target)
            ok = got == exp
            entry = {
                "rel_path": rel,
                "expected_sha256": exp,
                "actual_sha256": got,
                "ok": ok,
                "reason": "ok" if ok else "sha256_mismatch",
            }
            dist_checked.append(entry)
            if not ok:
                mismatched_dist.append(entry)

    frozen_checked: list[dict[str, Any]] = []
    missing_frozen: list[dict[str, Any]] = []
    mismatched_frozen: list[dict[str, Any]] = []

    # Check FREEZE_SHA256SUMS.txt itself
    fm = inventory.get("external_frozen_manifest", {})
    if fm:
        fm_rel = fm["rel_path"]
        fm_exp = fm["sha256"]
        fm_path = _resolve_external_asset(frozen_dir, fm_rel)
        if not fm_path.is_file():
            entry = {
                "rel_path": fm_rel,
                "resolved_path": str(fm_path),
                "expected_sha256": fm_exp,
                "actual_sha256": None,
                "ok": False,
                "reason": "missing",
            }
            frozen_checked.append(entry)
            missing_frozen.append(entry)
        else:
            got = _sha256_file(fm_path)
            ok = got == fm_exp
            entry = {
                "rel_path": fm_rel,
                "resolved_path": str(fm_path),
                "expected_sha256": fm_exp,
                "actual_sha256": got,
                "ok": ok,
                "reason": "ok" if ok else "sha256_mismatch",
            }
            frozen_checked.append(entry)
            if not ok:
                mismatched_frozen.append(entry)

    for item in inventory.get("external_frozen_assets", []):
        rel = item["rel_path"]
        exp = item["sha256"]
        target = _resolve_external_asset(frozen_dir, rel)
        if not target.is_file():
            entry = {
                "rel_path": rel,
                "resolved_path": str(target),
                "expected_sha256": exp,
                "actual_sha256": None,
                "ok": False,
                "reason": "missing",
            }
            frozen_checked.append(entry)
            missing_frozen.append(entry)
        else:
            got = _sha256_file(target)
            ok = got == exp
            entry = {
                "rel_path": rel,
                "resolved_path": str(target),
                "expected_sha256": exp,
                "actual_sha256": got,
                "ok": ok,
                "reason": "ok" if ok else "sha256_mismatch",
            }
            frozen_checked.append(entry)
            if not ok:
                mismatched_frozen.append(entry)

    missing_pkgs = [p for p in req_pkgs if not p["ok"]]
    all_ok = (
        py_ok
        and not missing_pkgs
        and not missing_dist
        and not mismatched_dist
        and not missing_frozen
        and not mismatched_frozen
    )

    blockers: list[str] = []
    if not py_ok:
        blockers.append(f"python_version<{inventory['python_runtime']['min_version']} (got {py_ver})")
    if missing_pkgs:
        blockers.append(f"missing_required_packages={len(missing_pkgs)}")
    if missing_dist or mismatched_dist:
        blockers.append(f"distributable_files_invalid={len(missing_dist) + len(mismatched_dist)}")
    if missing_frozen or mismatched_frozen:
        blockers.append(
            f"external_frozen_assets_invalid={len(missing_frozen) + len(mismatched_frozen)} "
            "(supply valid --frozen-dir pointing to local frozen/ tree)"
        )

    return {
        "status": "READY" if all_ok else "BLOCKED",
        "exit_code": 0 if all_ok else 2,
        "root_dir": str(root_dir),
        "frozen_dir": str(frozen_dir),
        "governance_locks": inventory.get("governance_locks", {}),
        "python": {"version": py_ver, "ok": py_ok},
        "packages": {"required": req_pkgs, "optional": opt_pkgs},
        "distributable_files": {
            "total": len(dist_checked),
            "passed": sum(1 for x in dist_checked if x["ok"]),
            "missing": missing_dist,
            "mismatched": mismatched_dist,
        },
        "external_frozen_assets": {
            "total": len(frozen_checked),
            "passed": sum(1 for x in frozen_checked if x["ok"]),
            "missing": missing_frozen,
            "mismatched": mismatched_frozen,
        },
        "blockers": blockers,
    }


def main(argv: list[str] | None = None) -> int:
    try:
        parser = argparse.ArgumentParser(
            description="RC2 P0 Reproducible Delivery Preflight Checker"
        )
        parser.add_argument(
            "--root",
            type=Path,
            default=Path(__file__).resolve().parent,
            help="Package/worktree root directory (default: directory of rc2_preflight.py)",
        )
        parser.add_argument(
            "--frozen-dir",
            type=Path,
            default=None,
            help="Path to external frozen/ directory (default: <root>/frozen)",
        )
        parser.add_argument(
            "--json-out",
            type=Path,
            default=None,
            help="Optional path to save JSON report",
        )
        args = parser.parse_args(argv)
        root_dir = args.root.resolve()
        frozen_dir = (args.frozen_dir or (root_dir / "frozen")).resolve()
        report = run_preflight(root_dir, frozen_dir)
        text = json.dumps(report, indent=2)
        if args.json_out is not None:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(text + "\n", encoding="utf-8")
        print(text)
        return int(report["exit_code"])
    except BaseException as exc:
        if isinstance(exc, SystemExit):
            code = exc.code if isinstance(exc.code, int) else 2
            return code
        err_report = {
            "status": "BLOCKED",
            "exit_code": 2,
            "reason": "preflight_internal_error",
            "error_type": type(exc).__name__,
            "error": str(exc),
        }
        print(json.dumps(err_report, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
