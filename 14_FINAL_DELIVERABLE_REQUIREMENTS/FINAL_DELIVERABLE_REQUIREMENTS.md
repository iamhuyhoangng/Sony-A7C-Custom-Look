# Final Deliverable Requirements (`14_FINAL_DELIVERABLE_REQUIREMENTS/`)

> **GOVERNANCE LOCKS AT HANDOVER:**
> `COLOR DESIGN FREEZE: ACTIVE` | `FIRMWARE ENGINEERING: FROZEN` | `REAL CAMERA DEPLOYMENT: NO-GO` | `isp_sync_gate = 0` | `BODY VERIFIED = 0/18` | `GATE-02 = NO-GO` | `YICHEN = HIBERNATED`

Upon completion of Milestone **`M9` (Final Handover)** — or at an approved formal close-out checkpoint — the GitHub collaborator **MUST** return all **14 mandatory deliverables** below to **William** in a clean, reproducible, SHA-256-verified archive.

---

## 1. The 14 Mandatory Final Deliverables

| # | Deliverable | Required Format & Minimum Evidence Standard |
|---|---|---|
| **01** | **Clean Reproducible Source Code Repository** | Complete, sanitized source tree (zero `__pycache__`, zero `.pyc`, zero personal paths, zero secrets/tokens, zero private William assets bundled), pinned `requirements.lock.txt`, and exact LF line endings where required (`crlf_hits == 0` in `s8_integration/staging_integrated/`). |
| **02** | **Clean-Machine Build, Install & Run Guide** | Updated `BUILD_AND_RUN.md` verified end-to-end on a fresh workstation (Windows and POSIX/WSL), including preflight verification (`rc2_preflight.py`) and exact commands to reproduce every build/test artifact. |
| **03** | **Updated System Architecture & Diagrams** | Updated `ARCHITECTURE.md` reflecting the final implemented design (all 15 views updated to match actual code + rendered high-resolution PNG diagrams), clearly marking Active vs Hardware vs Deferred boundaries. |
| **04** | **Complete 18-Feature Acceptance Matrix** | Updated 10-column CSV + Markdown summary covering all 18 features (`ID01`–`ID18`), separating **Offline PC Verified** vs **Physical `ILCE-7C FW 2.03` Body Verified** (`X/18`) with zero overclaiming and direct links to evidence. |
| **05** | **Color Accuracy & Frozen-Asset Compliance Report** | Proof that `COLOR DESIGN FREEZE` was respected (exact SHA-256 verification of `app/core.py`, `tools/hoang_dual_look_engine.py`, and — when tested with owner-supplied assets — `13/13` `FREEZE_SHA256SUMS.txt` + ΔE00 / Live-vs-JPEG-vs-RAW parity evidence). |
| **06** | **Automated Test Suite & Raw Execution Logs** | Complete `pytest` suite covering all features, safety guards (`B7`, `A16`, `5-file patch auth`, `5-field sign-off`), and regressions, accompanied by raw, unedited `exit code = 0` logs from both Windows and POSIX/WSL runs. |
| **07** | **Performance, Memory Soak & Thermal/Battery Telemetry** | Updated 14-stage pipeline benchmark CSV, matrix benchmark CSV, worker/RAM comparison CSV, extended soak log, and (if `M5–M7` executed) physical `ILCE-7C` burst latency, battery drain, and thermal delta logs. |
| **08** | **Visual Evidence Pack (Multi-Scene, Zero GPS EXIF)** | Verified 640×480 screenshots and H.264 BT.709 walkthrough video covering all screens across diverse scenes (indoor, outdoor daylight/backlight, portrait orientation), verified `0` GPS/personal EXIF metadata. |
| **09** | **Independent QA Sign-Off & Discrepancy Closure Report** | Independent QA report verifying all open discrepancies from `02_MASTER_DOCUMENTATION/DISCREPANCIES.md` (including `RC2.1 Hotfix` independent verification and `M8` Release Candidate QA) with zero unverified claims. |
| **10** | **Safety, Governance, Recovery & Rollback Package** | Updated `SAFETY_AND_RECOVERY.md` detailing B7 locking, A16 patch authorization, `ID18` offline recovery, (if `M4–M7` executed) verified hardware uninstall/recovery drill, and tested step-by-step rollback instructions. |
| **11** | **Complete OSS License Ledger, Notices & Binary SBOM** | Updated `OSS_REFERENCE_MATRIX.csv`, `THIRD_PARTY_NOTICES.md`, `PERMISSION_STATUS.md`, and — if any binary/wheel bundle is produced — a full native-dependency SBOM (`numpy`/OpenBLAS, `Pillow` codecs, etc.) proving zero `PolyForm-Noncommercial` or unauthorized `GPL` contamination. |
| **12** | **GATE-02 Decision & 5-Field Owner Sign-Off Package** | Output of `intake_gate02_runner.py` with full evidence trail and the 5-field Owner Sign-off record prepared for William's explicit final signature (`GO` or honest `NO-GO` with rationale). |
| **13** | **Full Release Notes, Known Limitations & Change Ledger** | Chronological changelog from `checkpoint-dec29-rc2.1-hotfix` (`9e04ba93`) to Final tag, explicit list of known limitations/deferred items (`ID09`/`ID10` video if deferred), and git tag/commit provenance. |
| **14** | **Cryptographic Manifest & Clean-Hygiene Audit Proof** | Complete `SHA256SUMS` manifest of every file in the Final Handover archive, plus automated audit log proving: `0` personal paths, `0` personal emails/secrets/tokens, `0` Yichen files, `0` unauthorized private William assets, and `100%` clean-directory unpack verification. |

---

## 2. Confidentiality, Non-Redistribution & Non-Commercialization Clause

By accepting and working on this handover package (`A7C-MASTER-HANDOVER`), the collaborator agrees to the following binding terms:

1. **Strict Confidentiality:** All project specifications, architectural designs, source code, color science workflows, test results, and any separately shared frozen proprietary assets (`.cube`, `.xmp`, BIONZ-X simulation tables, metrics, or sample images) are **strictly confidential proprietary property of William (Project Owner)**.
2. **No Redistribution or Public Disclosure:** The collaborator shall **NOT** publish, upload to public repositories (GitHub, GitLab, Hugging Face, forums, etc.), share with third parties, or redistribute any portion of this handover package or derivative work without William's prior explicit written authorization.
3. **No Independent Commercialization:** The collaborator shall **NOT** commercialize, sell, license, bundle into paid products/services, or use any part of this codebase, color design, or derivative work for third-party commercial benefit outside the agreed engagement with William.
4. **Private Asset Hygiene & Return/Destruction:** Any separately provided private assets (`OWNER_PRIVATE/` or `--frozen-dir` files) must be stored securely offline, never committed to Git, and returned or permanently deleted upon William's request or upon completion of `M9` Final Handover.
5. **No Unlicensed Third-Party Contamination:** The collaborator warrants that all final deliverables returned to William are clean-room or properly licensed for William's intended commercial/paid-shoot use, free of undisclosed `GPL` or `PolyForm-Noncommercial` obligations.
