# Roadmap to Final (`M0` -> `M9`) — Sony A7C Custom Look

> **GOVERNANCE LOCKS (ACTIVE AT HANDOVER):**
> `COLOR DESIGN FREEZE: ACTIVE` | `FIRMWARE ENGINEERING: FROZEN` | `REAL CAMERA DEPLOYMENT: NO-GO` | `isp_sync_gate = 0` | `BODY VERIFIED = 0/18` | `GATE-02 = NO-GO` | `YICHEN = HIBERNATED`

*Root bridge copy of [12_ROADMAP_TO_FINAL/ROADMAP_TO_FINAL.md](12_ROADMAP_TO_FINAL/ROADMAP_TO_FINAL.md) with verified root-relative links.*

This roadmap defines a realistic, evidence-gated progression from offline PC handover (`checkpoint-dec29-rc2.1-hotfix`) to Final Handover (`M9`). It makes **zero unproven promises** about Sony `ILCE-7C FW 2.03` hardware capabilities. Progression into hardware milestones (`M5+`) is strictly gated on feasibility evidence (`M3`), hardware recovery appraisal (`M4`), and William's explicit written approval.

---

## Executive Milestone Matrix (`M0` → `M9`)

| Milestone | Scope | Primary Gate / Dependencies | Grounded Effort |
| :---: | :--- | :--- | :---: |
| **M0** | Onboarding & Clean Environment Reproduction | [00_START_HERE/QUICKSTART_10MIN.md](00_START_HERE/QUICKSTART_10MIN.md), [03_SOURCE_CODE/BUILD_AND_RUN.md](03_SOURCE_CODE/BUILD_AND_RUN.md) | `0.5 – 1 day` |
| **M1** | Independent QA Verification of `RC2.1 Final Hotfix` (Windows + POSIX/WSL) | [02_MASTER_DOCUMENTATION/DISCREPANCIES.md](02_MASTER_DOCUMENTATION/DISCREPANCIES.md), [09_TEST_AND_ACCEPTANCE/TEST_AND_ACCEPTANCE_SUMMARY.md](09_TEST_AND_ACCEPTANCE/TEST_AND_ACCEPTANCE_SUMMARY.md) | `1 – 2 days` |
| **M2** | Finalizing 16 Still-Photo Features Offline & Multi-Scene Evidence | [05_FEATURE_SPECIFICATIONS/18_FEATURES_SPECIFICATION.md](05_FEATURE_SPECIFICATIONS/18_FEATURES_SPECIFICATION.md), [07_LCD_INTERFACE/LCD_INTERFACE_SPEC.md](07_LCD_INTERFACE/LCD_INTERFACE_SPEC.md) | `5 – 10 days` |
| **M3** | `ILCE-7C FW 2.03` Clean-Room Compatibility & Legal Appraisal | [08_RESEARCH_AND_OSS/OSS_REFERENCE_MATRIX.csv](08_RESEARCH_AND_OSS/OSS_REFERENCE_MATRIX.csv), [08_RESEARCH_AND_OSS/PERMISSION_STATUS.md](08_RESEARCH_AND_OSS/PERMISSION_STATUS.md) | `4 – 7 days` |
| **M4** | Hardware Integration Architecture & Brick-Recovery Appraisal | `M3` PASS + William written sign-off; [10_SAFETY_AND_RECOVERY/SAFETY_AND_RECOVERY.md](10_SAFETY_AND_RECOVERY/SAFETY_AND_RECOVERY.md) | `5 – 8 days` |
| **M5** | Dedicated Test-Device Trial (ONLY With William's Written Approval) | `M4` PASS + dedicated non-production test `ILCE-7C FW 2.03` body + verified rollback | `5 – 10 days` |
| **M6** | Live View / JPEG / RAW / Color / Physical LCD Acceptance | `M5` PASS + owner-supplied frozen assets (NDA) + calibrated charts | `7 – 12 days` |
| **M7** | Stability, Burst Latency, Battery, Thermal & 1,000+ Shot Soak | `M6` PASS + dedicated test body + UHS-II SD cards | `5 – 10 days` |
| **M8** | Release Candidate & Independent QA Gate (`GATE-02`) | `M7` PASS + `0` critical/high defects + 5-field Owner Sign-off | `3 – 5 days` |
| **M9** | Final Handover to William (All 14 Mandatory Deliverables) | [14_FINAL_DELIVERABLE_REQUIREMENTS/FINAL_DELIVERABLE_REQUIREMENTS.md](14_FINAL_DELIVERABLE_REQUIREMENTS/FINAL_DELIVERABLE_REQUIREMENTS.md) | `2 – 3 days` |

---

## Detailed Milestone Gates

### M0 — Onboarding & Environment Reproduction (`0.5 – 1 day`)
- **Objective:** Reproduce the clean Python 3.12 environment, verify package integrity (`MANIFEST.sha256` + `09_TEST_AND_ACCEPTANCE/muse_knowledge_transfer/`), pin external hash of `AUTHORIZED_PATCH_POLICY.json` (`H-4`), and confirm out-of-the-box `rc2_preflight.py` `READY` (`exit 0`) with bundled 13 frozen assets.
- **Dependencies:** [00_START_HERE/QUICKSTART_10MIN.md](00_START_HERE/QUICKSTART_10MIN.md), [03_SOURCE_CODE/BUILD_AND_RUN.md](03_SOURCE_CODE/BUILD_AND_RUN.md), [03_SOURCE_CODE/requirements.lock.txt](03_SOURCE_CODE/requirements.lock.txt).
- **PASS/FAIL:** `pip install -r requirements.lock.txt` clean, `python -B rc2_preflight.py` exits `0` (`READY`, `14/14` frozen + `5/5` distributable OK), `a7c_lcd_simulator.py` renders 640×480 cleanly with real `HOANG CLEAR`/`HOANG FL`.

### M1 — Source, Residual (`H-1..H-4`) & Baseline Verification (`1 – 2 days`)
- **Objective:** Cross-verify Muse's `PASS OFFLINE` acceptance (`35/35` Harness v2, `17/17` Regression, `A16 54/54`, Linux B7 lock/CAS) on collaborator host and track Low residuals **`H-1..H-4`**: (`H-1`) Git provenance pinned via `PACKAGED_PROVENANCE.json` / `OWNER_PRIVATE` bundle; (`H-2`) verify updated `08_DEPENDENCY_INVENTORY.json` SHA-256s; (`H-3`) document/harden narrow TOCTOU window between CAS/lock check and `os.replace()`; (`H-4`) enforce external hash pin for `AUTHORIZED_PATCH_POLICY.json`.
- **Dependencies:** [02_MASTER_DOCUMENTATION/DISCREPANCIES.md](02_MASTER_DOCUMENTATION/DISCREPANCIES.md), [09_TEST_AND_ACCEPTANCE/TEST_AND_ACCEPTANCE_SUMMARY.md](09_TEST_AND_ACCEPTANCE/TEST_AND_ACCEPTANCE_SUMMARY.md), [09_TEST_AND_ACCEPTANCE/muse_knowledge_transfer/01_FINAL_ACCEPTANCE/01_MUSE_FINAL_ACCEPTANCE.md](09_TEST_AND_ACCEPTANCE/muse_knowledge_transfer/01_FINAL_ACCEPTANCE/01_MUSE_FINAL_ACCEPTANCE.md), [15_MANIFEST/DEPENDENCY_INVENTORY.json](15_MANIFEST/DEPENDENCY_INVENTORY.json).
- **PASS/FAIL:** `48/48` standalone (`76/76` full regression with bundled frozen assets) PASS, `rc2_regression_runner.py --self-test` (`SELFTEST PASS`, `exit 0`), `B7` lock tests PASS, `54/54` A16 staging reconciliation PASS (`crlf_hits == 0`), and `H-1..H-4` ledger acknowledged.

### M2 — Finalizing 16 Still-Photo Features Offline (`5 – 10 days`)
- **Objective:** Close remaining offline simulator gaps (`ID01`–`ID08`, `ID11`–`ID18`; keeping `ID09`/`ID10` video deferred), expand 640×480 visual evidence across indoor, outdoor daylight/backlight, and portrait scenes (0 GPS EXIF), without mutating frozen `app/core.py` or `tools/hoang_dual_look_engine.py`.
- **Dependencies:** [04_ARCHITECTURE/ARCHITECTURE.md](04_ARCHITECTURE/ARCHITECTURE.md), [05_FEATURE_SPECIFICATIONS/18_FEATURES_SPECIFICATION.md](05_FEATURE_SPECIFICATIONS/18_FEATURES_SPECIFICATION.md), [06_COLOR_ENGINE/COLOR_ENGINE_HANDOVER.md](06_COLOR_ENGINE/COLOR_ENGINE_HANDOVER.md), [07_LCD_INTERFACE/LCD_INTERFACE_SPEC.md](07_LCD_INTERFACE/LCD_INTERFACE_SPEC.md).

### M3 — `ILCE-7C FW 2.03` Compatibility Evaluation & Hardware Readiness Gaps (`4 – 7 days`)
- **Objective:** Strictly read-only, legal, clean-room technical feasibility study of Sony `ILCE-7C FW 2.03` using authorized public sources only (zero PolyForm-NC/GPL copying; zero camera flashing), explicitly addressing **Muse Hardware Readiness Gaps** (`BODY VERIFIED = 0/18`, `isp_sync_gate = 0`, `GATE-02 = NO-GO`, BIONZ X RTOS RAM/ISP LUT limits, `WB Shift` menu granularity `UNVERIFIED`, and real brick-recovery gap vs offline `ID18`).
- **Dependencies:** [08_RESEARCH_AND_OSS/OSS_REFERENCE_MATRIX.csv](08_RESEARCH_AND_OSS/OSS_REFERENCE_MATRIX.csv), [08_RESEARCH_AND_OSS/PERMISSION_STATUS.md](08_RESEARCH_AND_OSS/PERMISSION_STATUS.md), [09_TEST_AND_ACCEPTANCE/muse_knowledge_transfer/09_KNOWN_ISSUES/09_HARDWARE_READINESS_GAPS.md](09_TEST_AND_ACCEPTANCE/muse_knowledge_transfer/09_KNOWN_ISSUES/09_HARDWARE_READINESS_GAPS.md).
- **HARD STOP:** If commercial/paid-shoot deployment is blocked by upstream licenses or Sony hardware locks, present an honest `NO-GO` recommendation to William.

### M4 — Integration Architecture & Hardware Recovery Appraisal (`5 – 8 days`)
- **Objective:** Design hardware integration boundaries and real brick-risk/recovery analysis **before** touching physical hardware.
- **Dependencies:** `M3` PASS + William's written approval; [10_SAFETY_AND_RECOVERY/SAFETY_AND_RECOVERY.md](10_SAFETY_AND_RECOVERY/SAFETY_AND_RECOVERY.md).
- **HARD STOP:** Do NOT proceed to `M5` if unrecoverable brick risk exceeds William's risk tolerance or without William's written authorization.

### M5 — Dedicated Test-Device Trial (`5 – 10 days`, Conditional)
- **Objective:** Tightly scoped smoke tests on a **dedicated, non-production test `ILCE-7C FW 2.03` body** (never William's primary client camera) with verified rollback to 100% stock `FW 2.03`.
- **IMMEDIATE ABORT & ROLLBACK:** On any unexpected reboot, card write error, abnormal heating, or unverified register state.

### M6 — Live View / JPEG / RAW / Color / LCD Acceptance (`7 – 12 days`, Conditional)
- **Objective:** Validate colorimetric parity (ΔE00, Live View vs JPEG vs RAW-match) and outdoor/indoor LCD usability on the physical test body using William's NDA-supplied frozen references.

### M7 — Stability, Performance, Battery, Thermal & Real Shooting Lifecycle (`5 – 10 days`, Conditional)
- **Objective:** 1,000+ shot soak, burst latency, battery drain & thermal delta vs stock `FW 2.03`, and forced battery-pull recovery drill (`0` corrupted JPEGs/ARWs).

### M8 — Release Candidate & Independent QA Gate (`GATE-02`, `3 – 5 days`, Conditional)
- **Objective:** Freeze code, execute full independent QA, complete OSS/binary SBOM audit, and submit the 5-field `GATE-02` Owner Sign-off package to William.

### M9 — Final Handover to William (`2 – 3 days`)
- **Objective:** Deliver all 14 mandatory deliverables defined in [14_FINAL_DELIVERABLE_REQUIREMENTS/FINAL_DELIVERABLE_REQUIREMENTS.md](14_FINAL_DELIVERABLE_REQUIREMENTS/FINAL_DELIVERABLE_REQUIREMENTS.md) in a clean, SHA-256-verified archive passing 100% zero-secret / zero-personal-path audit.

---

## Total Grounded Effort Summary
- **Offline Completion & Feasibility (`M0–M3`):** `~10.5 – 20 days` (high confidence).
- **Hardware Appraisal, Trial, Acceptance & Final (`M4–M9`, conditional on `M3` GO & William's approval):** `~27 – 48 days`.

*For complete per-milestone Entry Criteria, Blockers, Stop Conditions, and Rollback tables, see [12_ROADMAP_TO_FINAL/ROADMAP_TO_FINAL.md](12_ROADMAP_TO_FINAL/ROADMAP_TO_FINAL.md).*
