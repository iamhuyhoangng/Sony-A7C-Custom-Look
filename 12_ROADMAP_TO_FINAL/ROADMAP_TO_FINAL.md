# Roadmap to Final (`M0` -> `M9`) — Sony A7C Custom Look (`12_ROADMAP_TO_FINAL/`)

> **GOVERNANCE LOCKS (ACTIVE AT HANDOVER):**
> `COLOR DESIGN FREEZE: ACTIVE` | `FIRMWARE ENGINEERING: FROZEN` | `REAL CAMERA DEPLOYMENT: NO-GO` | `isp_sync_gate = 0` | `BODY VERIFIED = 0/18` | `GATE-02 = NO-GO` | `YICHEN = HIBERNATED`

This roadmap defines a realistic, evidence-gated progression from offline PC handover (`checkpoint-dec29-rc2.1-hotfix`) to Final Handover (`M9`). It makes **zero unproven promises** about Sony `ILCE-7C FW 2.03` hardware capabilities. Progression into hardware milestones (`M5+`) is strictly gated on feasibility evidence (`M3`), hardware recovery appraisal (`M4`), and William's explicit written approval.

---

## M0 — Onboarding & Environment Reproduction
- **Objective:** Reproduce the clean Python 3.12 environment, verify package integrity (`MANIFEST.sha256` + `09_TEST_AND_ACCEPTANCE/muse_knowledge_transfer/`), pin external SHA-256 of `AUTHORIZED_PATCH_POLICY.json` (`H-4`), and confirm out-of-the-box `rc2_preflight.py` `READY` (`exit 0`) with the bundled 13 William-authorized frozen assets.
- **Entry Criteria:** Receipt of this handover package (`A7C-MASTER-HANDOVER`); Windows 10/11 (and optional WSL/Linux) workstation with Python `3.10+` (`3.12.10` recommended).
- **Dependencies:** `00_START_HERE/`, `03_SOURCE_CODE/BUILD_AND_RUN.md`, `03_SOURCE_CODE/requirements.lock.txt`, `03_SOURCE_CODE/frozen/`.
- **Deliverables:** Clean `.venv` log (`pip list` matching `requirements.lock.txt`), `python -B rc2_preflight.py` output log (`READY`, `exit 0`, `14/14` frozen + `5/5` distributable OK), external hash pin record (`H-4`), and GUI launch confirmation screenshot.
- **PASS/FAIL Criteria:** `PASS` if `pip install -r requirements.lock.txt` succeeds cleanly, `rc2_preflight.py` exits `0` (`READY`), and `a7c_lcd_simulator.py` renders 640×480 canvas cleanly with real `HOANG CLEAR`/`HOANG FL`. `FAIL` on any import error, crash, or modified source/frozen hash.
- **Blockers:** Missing Python/Tkinter runtime or corporate proxy blocking PyPI wheels.
- **Stop Conditions:** Do not proceed to `M1` if environment differs from pinned dependencies without documented reason.
- **Rollback:** Delete `.venv` and re-unpack clean handover archive.
- **Grounded Effort Estimate:** `0.5 – 1 day`.

---

## M1 — Source, Residual (`H-1..H-4`) & Baseline Verification
- **Objective:** Reproduce and cross-verify Muse's independent Linux `PASS OFFLINE` acceptance (`35/35` Harness v2, `17/17` Regression, `A16 54/54`, `B7` lock/CAS, `20/20` Hotfix/Sign-off/A16) on collaborator host and formally track Muse's 4 Low residuals (`H-1..H-4`):
  - **`H-1` (Low):** Standalone ZIP lacks `.git` (HEAD `9e04ba93...` verified via `PACKAGED_PROVENANCE.json` & `OWNER_PRIVATE` bundle).
  - **`H-2` (Low):** Stale distributable SHA-256s in candidate `08_DEPENDENCY_INVENTORY.json` (already reconciled in `BUILD/03_SOURCE_CODE/`).
  - **`H-3` (Low):** Narrow TOCTOU window between CAS/lock check and `os.replace()` under adversarial local writer (document risk boundary or harden in `M2`).
  - **`H-4` (Low):** `AUTHORIZED_PATCH_POLICY.json` self-digest requires external hash pin at handover.
- **Entry Criteria:** `M0` PASS.
- **Dependencies:** `03_SOURCE_CODE/`, `02_MASTER_DOCUMENTATION/DISCREPANCIES.md`, `09_TEST_AND_ACCEPTANCE/TEST_AND_ACCEPTANCE_SUMMARY.md`, `09_TEST_AND_ACCEPTANCE/muse_knowledge_transfer/01_FINAL_ACCEPTANCE/01_MUSE_FINAL_ACCEPTANCE.md`.
- **Deliverables:** Collaborator Baseline Verification Report (`M1_BASELINE_QA_REPORT.md`), raw `pytest` logs (`48/48` standalone + `76/76` full regression with bundled frozen assets), `rc2_regression_runner.py --self-test` (`SELFTEST PASS`, `exit 0`), and `H-1..H-4` disposition ledger.
- **PASS/FAIL Criteria:** `PASS` if standalone + full regression tests pass (`exit 0`), `B7` multi-process lock tests pass, `54/54` A16 staging reconciliation passes (`crlf_hits == 0`), and `H-1..H-4` are pinned/tracked. `FAIL` on any regression or hash mismatch.
- **Blockers:** Unavailable Linux/WSL environment (note: Muse already independently verified Linux `fcntl.flock` B7 & `35/35` Harness v2).
- **Stop Conditions:** Stop and report to William if any hash in `15_MANIFEST/DEPENDENCY_INVENTORY.json` or `MANIFEST.sha256` fails verification.
- **Rollback:** Revert any accidental local edits via clean archive or `git checkout checkpoint-dec29-rc2.1-hotfix`.
- **Grounded Effort Estimate:** `1 – 2 days`.

---

## M2 — Finalizing 16 Still-Photo Features Offline
- **Objective:** Close all remaining offline simulator feature gaps (`ID01`–`ID08`, `ID11`–`ID18`; keeping `ID09`/`ID10` video deferred unless William changes scope), expand visual evidence across diverse scenes (indoor, outdoor daylight/backlight, portrait orientation), and wire hardened `B7` lock/CAS safety into active simulator storage if approved.
- **Entry Criteria:** `M1` PASS; optional access to William's 13 frozen assets (`--frozen-dir`) if full proprietary look parity (`ID02`) is required during `M2`.
- **Dependencies:** `05_FEATURE_SPECIFICATIONS/`, `06_COLOR_ENGINE/`, `07_LCD_INTERFACE/`, `04_ARCHITECTURE/ARCHITECTURE.md`.
- **Deliverables:** Updated offline simulator codebase (zero mutation of frozen `app/core.py` & `hoang_dual_look_engine.py`), expanded test suite (`100% PASS`), multi-scene 640×480 visual evidence pack (indoor + outdoor + portrait, 0 GPS EXIF), updated `14-stage` benchmark & RAM soak logs.
- **PASS/FAIL Criteria:** `PASS` if all 16 still-photo features pass offline automated & visual acceptance criteria, peak RAM stays within soak envelope (`<= 160 MB` sustained), and zero frozen color assets are altered. `FAIL` on any color freeze violation, memory leak, or failing regression.
- **Blockers:** Lack of `--frozen-dir` limits `ID02` verification to synthetic LUTs (must stay labeled `UNVERIFIED_FROZEN` until owner supplies assets).
- **Stop Conditions:** Immediately stop if any proposed change requires editing `app/core.py` or `tools/hoang_dual_look_engine.py` (requires William's written Color Freeze waiver).
- **Rollback:** Roll back to `checkpoint-dec29-rc2.1-hotfix` tag.
- **Grounded Effort Estimate:** `5 – 10 days`.

---

## M3 — `ILCE-7C FW 2.03` Compatibility Evaluation & Hardware Readiness Gaps (Authorized Public Sources Only)
- **Objective:** Conduct a strictly read-only, legal, clean-room technical feasibility study of Sony `ILCE-7C FW 2.03` architecture, licensing boundaries, and constraints using authorized public sources only (zero unauthorized copying of PolyForm-Noncommercial or GPL-3.0 code; zero camera flashing), explicitly closing the **Muse Hardware Readiness Gaps** (`BODY VERIFIED = 0/18`, `isp_sync_gate = 0`, `GATE-02 = NO-GO`, BIONZ X RTOS RAM/ISP LUT quantization limits, `WB Shift` menu step granularity `UNVERIFIED`, and real hardware brick recovery vs offline `ID18`).
- **Entry Criteria:** `M2` PASS; `FIRMWARE ENGINEERING: FROZEN` still respected (research & documentation only).
- **Dependencies:** `08_RESEARCH_AND_OSS/{OSS_REFERENCE_MATRIX.csv,PERMISSION_STATUS.md}`, `09_TEST_AND_ACCEPTANCE/muse_knowledge_transfer/09_KNOWN_ISSUES/09_HARDWARE_READINESS_GAPS.md`, public Sony `ILCE-7C` specifications & MIT-licensed technical references.
- **Deliverables:** `M3_FW203_COMPATIBILITY_APPRAISAL.md` documenting: (a) what is technically feasible vs infeasible on `ILCE-7C FW 2.03`, (b) clean-room IP/license clearance path (zero PolyForm-NC/GPL contamination), (c) exact `isp_sync_gate` technical requirements, and (d) explicit `GO / CONDITIONAL / NO-GO` recommendation for William.
- **PASS/FAIL Criteria:** `PASS` if appraisal is evidence-backed, legally clean, honestly flags unverified assumptions, and makes zero unverified hardware claims. `FAIL` if it relies on excluded PolyForm-NC/GPL modules or unverified rumors.
- **Blockers:** Absence of clean-room, commercially permissible integration path for `FW 2.03` (a valid finding that may result in an honest `NO-GO` recommendation).
- **Stop Conditions:** **HARD STOP** if legal/license review shows commercial/paid-shoot deployment is blocked by upstream licenses or Sony hardware locks. Present options to William instead of forcing a workaround.
- **Rollback:** N/A (read-only research milestone).
- **Grounded Effort Estimate:** `4 – 7 days`.

---

## M4 — Integration Architecture & Hardware Recovery Appraisal
- **Objective:** Design the target hardware integration architecture, fault-containment boundaries, and real camera recovery/unbrick risk analysis **before** any code touches a physical camera.
- **Entry Criteria:** `M3` PASS and William's written approval to proceed to `M4` architecture design.
- **Dependencies:** `M3_FW203_COMPATIBILITY_APPRAISAL.md`, `10_SAFETY_AND_RECOVERY/SAFETY_AND_RECOVERY.md`.
- **Deliverables:** `M4_HARDWARE_INTEGRATION_SPEC.md`, `M4_BRICK_RISK_AND_RECOVERY_PLAN.md` (explicitly distinguishing real hardware recovery from offline `ID18`), test-harness plan, and formal Owner Sign-off Gate checklist.
- **PASS/FAIL Criteria:** `PASS` if every failure mode (boot hang, SD corruption, LCD freeze, power pull during write) has a documented containment and recovery mechanism verified on paper/emulator, and William signs off in writing. `FAIL` if brick risk is unmitigated or recovery path is unproven.
- **Blockers:** Known Sony `FW 2.03` ecosystem limitation that full brick recovery is not guaranteed on consumer bodies.
- **Stop Conditions:** **HARD STOP** if unrecoverable brick risk exceeds William's risk tolerance. Do NOT proceed to `M5` without William's explicit written authorization.
- **Rollback:** Keep `FIRMWARE ENGINEERING: FROZEN` and `REAL CAMERA DEPLOYMENT: NO-GO`.
- **Grounded Effort Estimate:** `5 – 8 days`.

---

## M5 — Dedicated Test-Device Trial (ONLY With William's Explicit Approval)
- **Objective:** Execute tightly scoped, incremental smoke tests on a **dedicated, non-production test Sony `ILCE-7C FW 2.03` body** (never a primary client-shoot camera) after William explicitly unlocks `M5`.
- **Entry Criteria:** `M4` PASS + William's written `M5` authorization + dedicated test body + full backup of camera state/SD card + verified rollback procedure.
- **Dependencies:** `M4` deliverables, dedicated `ILCE-7C FW 2.03` hardware, calibrated test charts.
- **Deliverables:** `M5_TEST_DEVICE_TRIAL_LOG.md`, raw boot/runtime telemetry, verified rollback test on hardware, and updated `BODY VERIFIED` counter (starting from `0/18`).
- **PASS/FAIL Criteria:** `PASS` if camera boots cleanly, core hook/UI loads without crashing or corrupting SD card, and clean uninstall/rollback returns body to 100% stock `FW 2.03` behavior. `FAIL` on any hang, bootloop, SD error, or failed rollback.
- **Blockers:** Hardware availability, `isp_sync_gate` hardware incompatibilities, or thermal/memory limits on BIONZ X.
- **Stop Conditions:** **IMMEDIATE ABORT & ROLLBACK** upon any unexpected reboot, card write error, abnormal heating, or unverified register state.
- **Rollback:** Execute `M4` hardware uninstall/restore procedure immediately and revert `REAL CAMERA DEPLOYMENT` to `NO-GO`.
- **Grounded Effort Estimate:** `5 – 10 days` (highly dependent on hardware behavior).

---

## M6 — Live View / JPEG / RAW / Color / LCD Acceptance
- **Objective:** Validate visual and colorimetric parity on the physical `ILCE-7C FW 2.03` body across Live View, in-camera JPEG, RAW-match workflow, custom `.cube` LUTs, and physical LCD readability (indoor + outdoor daylight + backlight).
- **Entry Criteria:** `M5` PASS.
- **Dependencies:** William's frozen reference assets (supplied under NDA/private transfer), calibrated ColorChecker & skin-tone test shots, `verify_real_arw_jpg_pair.py` & `check_liveview_playback_parity.py`.
- **Deliverables:** `M6_BODY_COLOR_AND_LCD_ACCEPTANCE.md`, real ARW+JPEG paired test evidence (with ΔE00 metrics), Live View vs Playback parity report, and outdoor/indoor LCD usability evidence.
- **PASS/FAIL Criteria:** `PASS` if Live View, JPEG output, and RAW-match stay within William's frozen colorimetric acceptance thresholds, AF/Playback/Protect/Trash work accurately on body, and `isp_sync_gate` is verified. `FAIL` on color drift, EXIF/AF corruption, or illegible outdoor OSD.
- **Blockers:** Hardware ISP quantization or LUT grid precision differences vs PC float32 simulator.
- **Stop Conditions:** Stop and escalate to William if hardware ISP cannot meet frozen color targets without altering color design (Color Design Freeze still active).
- **Rollback:** Revert to `M5` stable baseline or offline PC workflow.
- **Grounded Effort Estimate:** `7 – 12 days`.

---

## M7 — Stability, Performance, Battery, Thermal & Real Shooting Lifecycle
- **Objective:** Stress-test the integrated system under realistic full-day commercial shooting conditions (continuous bursts, rapid look switching, power cycling, low battery, card swaps, thermal soak, sleep/wake).
- **Entry Criteria:** `M6` PASS.
- **Dependencies:** Dedicated test body, fresh NP-FZ100 batteries, multiple UHS-II SD cards.
- **Deliverables:** `M7_STABILITY_THERMAL_BATTERY_REPORT.md` containing burst latency, battery drain delta vs stock `FW 2.03`, thermal delta, power-loss recovery drill results, and 1,000+ shot soak evidence.
- **PASS/FAIL Criteria:** `PASS` if zero crashes, zero corrupted JPEGs/ARWs, zero lost frames, acceptable battery/thermal overhead vs stock `FW 2.03`, and clean recovery from forced battery pull. `FAIL` on any data loss, freeze, or thermal shutdown.
- **Blockers:** Memory fragmentation or background thread contention on embedded camera OS.
- **Stop Conditions:** **HARD STOP** on any single corrupted photo or unrecoverable SD card index error.
- **Rollback:** Revert to `M6` baseline and isolate offending subsystem.
- **Grounded Effort Estimate:** `5 – 10 days`.

---

## M8 — Release Candidate & Independent QA Gate (`GATE-02`)
- **Objective:** Freeze code, run full independent QA acceptance (reproducible clean build, full regression, license/SBOM audit, 5-field Owner Sign-off validation), and evaluate `GATE-02`.
- **Entry Criteria:** `M7` PASS with zero open critical/high defects.
- **Dependencies:** All `M0–M7` evidence, `intake_gate02_runner.py`, `OSS_REFERENCE_MATRIX.csv` + SBOM.
- **Deliverables:** Release Candidate package, SHA-256 manifest, complete SBOM & third-party notices, Independent QA Sign-Off Report, and `GATE-02` decision package for William.
- **PASS/FAIL Criteria:** `PASS` if independent QA passes `100%` of acceptance criteria, `0` critical/high defects, `0` license violations, and William signs the 5-field `GATE-02` Owner Sign-off. `FAIL` on any unverified claim or missing sign-off.
- **Blockers:** Any unresolved licensing obligation (e.g., wheel SBOM or upstream waiver).
- **Stop Conditions:** Do not label as Final if `GATE-02` remains `NO-GO`.
- **Rollback:** Hold at `M7` and remediate QA findings.
- **Grounded Effort Estimate:** `3 – 5 days`.

---

## M9 — Final Handover to William
- **Objective:** Deliver the complete Final Handover Package satisfying all 14 mandatory requirements in `14_FINAL_DELIVERABLE_REQUIREMENTS/FINAL_DELIVERABLE_REQUIREMENTS.md`, complete knowledge transfer, and verify clean archive reproducibility.
- **Entry Criteria:** `M8` PASS + William's written `GATE-02` approval.
- **Dependencies:** `14_FINAL_DELIVERABLE_REQUIREMENTS/FINAL_DELIVERABLE_REQUIREMENTS.md`.
- **Deliverables:** All 14 mandatory Final Deliverables (source, build/run guide, architecture, feature matrix, test/QA reports, safety/recovery guide, OSS/SBOM, visual evidence, release notes, and confidentiality sign-off).
- **PASS/FAIL Criteria:** `PASS` when William confirms receipt, verifies SHA-256 manifests, and signs Final Acceptance. `FAIL` if any of the 14 deliverables is incomplete or unverified.
- **Blockers:** Missing documentation or uncleaned personal paths/secrets.
- **Stop Conditions:** Do not transmit final package until zero-secret / zero-personal-path scan passes `100%`.
- **Rollback:** Re-package from `M8` verified Release Candidate tag.
- **Grounded Effort Estimate:** `2 – 3 days`.

---

## Total Grounded Effort Summary
- **Offline Completion & Feasibility (`M0–M3`):** `~10.5 – 20 days` (high confidence).
- **Hardware Appraisal, Trial, Acceptance & Final (`M4–M9`, conditional on `M3` GO & William's approval):** `~27 – 48 days` (contingent on real `ILCE-7C FW 2.03` hardware findings).
