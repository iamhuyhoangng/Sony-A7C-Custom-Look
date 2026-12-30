#!/usr/bin/env python3
"""VM_STAGING_UNMERGED (S2 builder): deterministic recovery drill.
SIMULATOR_CONTRACT_PENDING_BODY_VERIFY; 0/18 body-verified; REAL
CAMERA NO-GO; isp_sync_gate=0. VM only, synthetic data only.

Builds a damaged integrated session (corrupt exporter index, torn
store staging, corrupt store capture, exporter-only protected orphan,
planted special-name/symlink entries), then runs the documented
recovery path -- ShotStore.recover(), SafeExporter.recover_index(),
adopt_exported(), playback refresh/render -- and verifies invariants:
RAW hash unchanged, committed protected shot accessible in both
stores with equal JPEG hash, orphan adopted with protect preserved,
corrupt/torn bytes quarantined (never unlinked), index valid and
idempotent on a second recovery pass.

Deterministic: JSON output has sorted keys, no timestamps, no temp
paths, no random quarantine names (counts/patterns only), and hash
*equality* booleans instead of environment-dependent digests. Two
runs produce byte-identical output. Exit 0 iff every check passes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from integrated import IntegratedSession  # noqa: E402

LABEL = "SIMULATOR_CONTRACT_PENDING_BODY_VERIFY"
A_ID = "SIM_000001_A"
B_ID = "SIM_000002_B"
D_ID = "SIM_000003_D"
RAW_BYTES = b"RAW-SYNTHETIC-READ-ONLY" * 64


def _pixels() -> np.ndarray:
    arr = np.zeros((12, 16, 3), dtype=np.uint8)
    arr[:, :, 0] = np.linspace(0, 255, 16, dtype=np.uint8)[None, :]
    arr[:, :, 1] = np.linspace(0, 255, 12, dtype=np.uint8)[:, None]
    arr[:, :, 2] = 99
    return arr


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run_drill(root: Path) -> dict:
    checks: dict[str, bool] = {}
    steps: list[str] = []
    root.mkdir(parents=True, exist_ok=True)
    raw = root / "RAW_SYNTH.ARW"
    raw.write_bytes(RAW_BYTES)
    raw_sha = _sha(raw)
    session = IntegratedSession(root / "exp", root / "store")
    px = _pixels()
    session.capture(source_rgb=px, shot_id=A_ID, display_name="A.JPG",
                    record={"look_id": "stock"})
    session.capture(source_rgb=px, shot_id=B_ID, display_name="B.JPG",
                    record={"look_id": "stock"})
    assert session._set_protect_both(A_ID, True)
    a_sha = _sha(root / "store" / "captures" / A_ID / "image.jpg")
    # Exporter-only protected orphan (store commit never landed).
    session.exporter.export(pixels_u8=px, shot_id=D_ID,
                            record={"look_id": "stock"})
    session.exporter.set_protected(D_ID, True)
    d_sha = _sha(root / "exp" / "protected" / f"{D_ID}.jpg")
    steps.append("setup: A protected, B plain, D exporter-only protected")

    # Damage: corrupt index, torn staging, corrupt capture, planted
    # symlink + special-name entries in exporter captures.
    session.exporter.index_path.write_bytes(b"{corrupt-index!!!")
    torn = root / "store" / "staging" / "torn1"
    torn.mkdir()
    (torn / "image.jpg").write_bytes(b"\xff\xd8partial")
    corrupt = root / "store" / "captures" / "corrupt1"
    corrupt.mkdir()
    (corrupt / "image.jpg").write_bytes(b"\xff\xd8x\xff\xd9")
    (corrupt / "manifest.json").write_bytes(b"not json")
    outside = root / "outside_sentinel.txt"
    outside.write_bytes(b"SENTINEL")
    os.symlink(outside, root / "exp" / "captures" / "SIM_000009_LINK.jpg")
    (root / "exp" / "captures" / "weird name (1).jpg").write_bytes(b"x")
    steps.append("damage: corrupt index, torn staging, corrupt capture, "
                 "symlink + special-name plants")

    # Recovery path (documented order).
    store_index = session.store.recover()
    steps.append("store.recover()")
    report = session.exporter.recover_index()
    steps.append(f"exporter.recover_index() action={report['action']}")
    checks["index_rebuilt"] = report["action"] in (
        "quarantine_and_rebuild", "rebuild_missing_index", "merge_orphans")
    checks["corrupt_index_quarantined"] = bool(list(
        (root / "exp" / "quarantine").glob("session_index.corrupt*")))
    checks["torn_quarantined"] = bool(list(
        (root / "store" / "quarantine").glob("torn1*"))) \
        and not torn.exists()
    checks["corrupt_capture_quarantined"] = bool(list(
        (root / "store" / "quarantine").glob("corrupt1*"))) \
        and "corrupt1" not in store_index
    checks["outside_sentinel_untouched"] = \
        outside.read_bytes() == b"SENTINEL"
    # S7 fail-safe: corrupt index => every disk shot protected
    # tombstone (incl. symlink plant), delete refused, target intact;
    # explicit adopt of complete protected pair D preserves protect.
    _shots = {r["shot_id"]: r for r in json.loads(
        session.exporter.index_path.read_bytes())["shots"]}
    checks["symlink_not_adopted"] = \
        _shots.get("SIM_000009_LINK", {}).get("protect") is True and \
        session.exporter.delete_exported("SIM_000009_LINK") is False
    checks["fail_safe_protected"] = set(
        report.get("fail_safe_protected", [])) >= {A_ID, B_ID, D_ID}
    checks["quarantine_events"] = bool(report.get("quarantine_events"))

    manifest = session.adopt_exported(D_ID, "D.JPG")
    steps.append("adopt_exported(D) with protect preserved")
    checks["orphan_adopted_protected"] = manifest["protect"] is True
    checks["orphan_hash_equal"] = manifest["sha256"] == d_sha

    session.playback.refresh()
    render = session.playback.render()
    steps.append("playback refresh/render")
    checks["playback_renders"] = render["label"] == LABEL \
        and render["shot_id"] is not None

    index = session.store.index()
    checks["A_accessible_both_stores"] = A_ID in index and \
        session.exporter.exported_record(A_ID) is not None
    checks["A_protect_on"] = index[A_ID]["protect"] is True and \
        session.exporter.exported_record(A_ID)["protect"] is True
    checks["A_hash_unchanged"] = index[A_ID]["sha256"] == a_sha and \
        _sha(root / "exp" / "protected" / f"{A_ID}.jpg") == a_sha
    checks["B_accessible"] = B_ID in index
    checks["RAW_hash_unchanged"] = _sha(raw) == raw_sha
    checks["A_not_in_trash"] = not (root / "store" / "trash" / A_ID).exists()

    # Idempotence: second recovery pass is a no-op for the index and
    # keeps every committed shot.
    report2 = session.exporter.recover_index()
    index2 = session.store.recover()
    steps.append(f"second recovery action={report2['action']}")
    checks["second_recovery_none"] = report2["action"] == "none"
    checks["second_recovery_keeps_shots"] = \
        sorted(index2) == sorted(index) == sorted([A_ID, B_ID, D_ID])
    checks["protected_delete_refused"] = \
        session._delete_both(A_ID) is False and A_ID in session.store.index()

    verdict = "PASS" if all(checks.values()) else "FAIL"
    return {"label": LABEL, "staging": "VM_STAGING_UNMERGED",
            "drill": "recovery_drill", "steps": steps,
            "checks": dict(sorted(checks.items())), "verdict": verdict}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workdir", type=Path, default=None,
                    help="drill directory (default: temp, removed after)")
    ap.add_argument("--output", type=Path, default=None)
    args = ap.parse_args(argv)
    if args.workdir:
        report = run_drill(args.workdir)
    else:
        with tempfile.TemporaryDirectory() as td:
            report = run_drill(Path(td) / "drill")
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(text)
    print(text, end="")
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
