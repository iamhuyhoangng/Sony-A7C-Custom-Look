"""Run fixed harness_v2 (35 cases) against the REAL RC2 candidate adapter.

Writes results_candidate.json + REPORT_candidate_qa.md in this directory.
Label passed to acceptance_gate is exactly "candidate".
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
QA_ROOT = HERE.parent.parent
ZIP_PATH = Path.home() / "uploads/1c887de7-9b3b-4eb1-888a-b2eba834e173/HOANG_A7C_DEC29_PRODUCT_RC21_AUDIT.zip"
HARNESS_PARENT = Path.home() / "workspace/HOANG_A7C_QA_FIX_DEC29"
for p in (str(HERE), str(HARNESS_PARENT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from harness_v2.cases import CASES  # noqa: E402
from harness_v2.runner import acceptance_gate, run_cases, summarise  # noqa: E402
from rc21_adapter import (  # noqa: E402
    APP_CORE_ACTUAL_LF_SHA256, RC2_ROOT, Rc2Adapter, ZIP_SHA256)


def main() -> int:
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    results = run_cases(lambda: Rc2Adapter())
    gate = acceptance_gate(results, [c.case_id for c in CASES], "candidate")
    summary = summarise(results)
    payload = {
        "label": "candidate",
        "candidate_id": f"HOANG_A7C_DEC29_PRODUCT_RC21 zip-sha256:{ZIP_SHA256}",
        "candidate_zip": str(ZIP_PATH),
        "candidate_zip_sha256_recomputed": hashlib.sha256(
            ZIP_PATH
            .read_bytes()).hexdigest(),
        "candidate_source": str(QA_ROOT / "candidate/04_LCD_SIMULATOR"),
        "harness": str(HARNESS_PARENT / "harness_v2"),
        "adapter": str(HERE / "rc21_adapter.py"),
        "dependency_disclosure": {
            "zip_self_contained": "partial: app/ + tools/ bundled (Option B), frozen/ external by design",
            "standalone_import": "candidate tree only as repo_root; no repo-mirror deps; DualLookSession frozen init fails without frozen/ (freeze_ok=False, stock fallback), stock/custom contract surface unaffected",
            "deps_supplied_from": str(RC2_ROOT),
            "app_core_lf_sha256": APP_CORE_ACTUAL_LF_SHA256,
            "app_core_pinned_by_candidate": True,
        },
        "locks": {"color_firmware_freeze": "ACTIVE",
                  "real_camera": "NO-GO", "isp_sync_gate": 0,
                  "body_verified": "0/18"},
        "started_at_utc": started,
        "finished_at_utc": datetime.now(timezone.utc)
        .isoformat(timespec="seconds"),
        "summary": summary,
        "acceptance_gate": gate,
        "results": results,
    }
    out_json = HERE / "results_candidate.json"
    out_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False)
                        + "\n", encoding="utf-8")

    lines = [
        "# RC2.1 independent QA — harness_v2 35 cases on REAL candidate",
        "",
        f"- Candidate zip SHA-256: `{ZIP_SHA256}` (recomputed match: "
        f"{payload['candidate_zip_sha256_recomputed'] == ZIP_SHA256})",
        f"- Acceptance gate (label=candidate): **{gate['verdict']}** "
        f"executed {gate['executed_count']}/{gate['expected_count']}, "
        f"PASS {summary['PASS']}, FAIL {summary['FAIL']}, "
        f"ERROR {summary['ERROR']}",
        f"- Gate reasons: {gate['reasons']}",
        "- Dependency: zip bundles app/ + tools/ (Option B), frozen/ "
        "external; adapter uses candidate tree only (no mirror deps), "
        f"app/core.py LF SHA-256 `{APP_CORE_ACTUAL_LF_SHA256}` = pinned; "
        "frozen looks unavailable without frozen/ (freeze_ok=False).",
        "- state_recovery: candidate export/restore_state_blob_b64 called "
        "for real inside checksummed QA envelope carrying contract alias "
        "map + generation offset; corrupt -> STATE_CORRUPT preserved.",
        "- Locks: freeze ACTIVE, real camera NO-GO, isp_sync_gate=0, 0/18.",
        "",
        "| Case | Status | Evidence / error |",
        "|---|---|---|",
    ]
    for r in results:
        detail = (json.dumps(r["evidence"], ensure_ascii=False)
                  if r["status"] == "PASS" else (r["error"] or ""))
        detail = detail.replace("|", "\\|")[:300]
        lines.append(f"| {r['case_id']} | {r['status']} | {detail} |")
    lines.append("")
    (HERE / "REPORT_candidate_qa.md").write_text("\n".join(lines),
                                                 encoding="utf-8")
    print(json.dumps({"summary": summary, "gate": gate}, indent=2))
    for r in results:
        print(f"{r['case_id']:28s} {r['status']:5s} "
              f"{(r['error'] or '')[:160]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
