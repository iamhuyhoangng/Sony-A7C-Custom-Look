# SONY A7C CUSTOM LOOK (`ILCE-7C`) — MASTER DEVELOPMENT HANDOVER HANDBOOK

> **GOVERNANCE LOCKS (ACTIVE — NON-NEGOTIABLE)**
> `COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0 | BODY VERIFIED = 0/18 | GATE-02 = NO-GO | YICHEN = HIBERNATED`

| Document Metadata | Value |
| :--- | :--- |
| **Project** | Sony A7C Custom Look (`ILCE-7C`) — Offline PC Simulator, Color Engine & S8 Safety Framework |
| **Project Owner** | Nguyễn Huy Hoàng (William) |
| **Official Checkpoint Tag** | `checkpoint-dec29-rc2.1-hotfix` (`tag object: e8836a05bc3f959bb7b8c6e296ad16fab295fd49`) |
| **Doc Commit (`HEAD`)** | `9e04ba939d95e088ecb92b30b2c2e1f4f41affa8` |
| **Source Commit** | `e6f68dce2fab56e1c2a97ead294fe8a4e5070f6e` |
| **Delivery Model** | **Owner-Authorized Full Development Handover** — Pure-Python Source + **13 Frozen Assets** (`03_SOURCE_CODE/frozen/`) + **238 Deduplicated Color Assets** (`06_COLOR_ENGINE/color_assets/`, incl. **32 CLEAR v6 candidate assets**) + **102-File Merged Muse Knowledge Transfer** (`OWNER_AUTHORIZED_PROJECT_DEV_ONLY_NO_REDISTRIBUTION`) |
| **Standalone Print Edition** | [MASTER_HANDOVER.pdf](MASTER_HANDOVER.pdf) |

---

## Table of Contents

1. [Executive Summary & Quickstart](#1-executive-summary--quickstart)
2. [Product Vision & Photographer Workflow](#2-product-vision--photographer-workflow)
3. [Discrepancy Ledger & Provenance Audit](#3-discrepancy-ledger--provenance-audit)
4. [Source Code Map & Clean-Machine Build Guide](#4-source-code-map--clean-machine-build-guide)
5. [System Architecture & Visual Diagrams](#5-system-architecture--visual-diagrams)
6. [18-Feature Product Specification (`ID01..ID18`)](#6-18-feature-product-specification-id01id18)
7. [Color Engine & Color Science Handover](#7-color-engine--color-science-handover)
8. [Sony A7C 640×480 LCD Interface & Visual Evidence](#8-sony-a7c-640x480-lcd-interface--visual-evidence)
9. [Research, Open-Source Licensing & Permission Boundaries](#9-research-open-source-licensing--permission-boundaries)
10. [Test, Benchmark & Independent Acceptance Evidence](#10-test-benchmark--independent-acceptance-evidence)
11. [Safety Architecture, Governance Locks & Rollback Guide](#11-safety-architecture-governance-locks--rollback-guide)
12. [Development History & 9 Mandatory Lessons Learned](#12-development-history--9-mandatory-lessons-learned)
13. [Evidence-Gated Roadmap to Final (`M0` → `M9`)](#13-evidence-gated-roadmap-to-final-m0--m9)
14. [Gemini Ultra Autonomous Continuation Handover](#14-gemini-ultra-autonomous-continuation-handover)
15. [Final Deliverable Requirements, Manifest & Confidentiality](#15-final-deliverable-requirements-manifest--confidentiality)

---

## 1. Executive Summary & Quickstart

*Full source documents: [START_HERE.md](START_HERE.md), [CURRENT_STATUS.md](CURRENT_STATUS.md), [00_START_HERE/QUICKSTART_10MIN.md](00_START_HERE/QUICKSTART_10MIN.md).*

### 1.1 Scope & Honest Boundaries
The **Sony A7C Custom Look** project aims to bring two signature, commercially frozen looks — **`HOANG CLEAR`** (`HOANG CLEAR v5 Commercial`) and **`HOANG FL`** (`HOANG FL-inspired v5 Soft Film`, strict `JPEG-ONLY`) — to William's field photography workflow on a **Sony `ILCE-7C`**.

**Current Handover Reality (`checkpoint-dec29-rc2.1-hotfix`):**
- Everything in `03_SOURCE_CODE/` is a verified **Offline PC 640×480 LCD Simulator + Pure-Python Color Engine + Hardened S8 Storage/Safety/Reconciliation Framework**.
- **Verified Offline on Windows 10/11 (`Python 3.12.10`, `pytest 9.2.0`):**
  - Full Worktree Regression (with 13 owner frozen assets): **`76 / 76 PASS`** (`exit code 0`).
  - Clean Standalone Suite (Option B, zero private assets): **`48 / 48 PASS`** directly inside `03_SOURCE_CODE/` (`49 / 49 PASS` when the full RC2.1 readiness CSV is present).
  - `A16` Packaged Staging Reconciliation: **`54 / 54 PASS`** (`crlf_hits == 0` raw LF bytes).
  - `B7` Multi-Process OS Lock & CAS SHA-256 Write Safety: **`7 / 7 PASS`** via real `subprocess.Popen` on Windows.
  - Independent 5-File Patch Authorization (`AUTHORIZED_PATCH_POLICY.json`): **`7 / 7 PASS`**.
  - Owner Sign-Off Isolated Validation: **`5 / 5`** isolated cases + `1` real-repo `NO-GO` = **`6 / 6 PASS`**.
  - **Muse Independent Acceptance (`RC2.1 Final Hotfix`, Linux QA Host):** **`PASS OFFLINE`** (`35/35` Harness v2, `17/17` Regression `VALID verdict=PASS`, `A16 54/54` apply/verify/rollback, `5/5` Authorized Patch Policy, Linux B7 multi-process lock/CAS `PASS`, `20/20` Hotfix/Sign-off/A16; Low residuals `H-1..H-4`, non-blocking).
  - **Out-of-the-Box Preflight (`python -B rc2_preflight.py`):** **`READY` (`exit code 0`)** with William-authorized `13` frozen assets (`14/14` incl. `FREEZE_SHA256SUMS.txt`) + `5/5` distributable files verified.
- **Strictly Unverified / Blocked Hardware Scope:**
  - **`BODY VERIFIED = 0 / 18`** on physical Sony `ILCE-7C FW 2.03` hardware.
  - **`FIRMWARE ENGINEERING: FROZEN`** | **`REAL CAMERA DEPLOYMENT: NO-GO`** | **`isp_sync_gate = 0`** | **`GATE-02 = NO-GO`**.
  - **`YICHEN = HIBERNATED`** (zero cross-project files or data).

### 1.2 5-Command Clean-Machine Quickstart
Run from `03_SOURCE_CODE/`:
```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.lock.txt
python rc2_preflight.py
python fixtures/generate_synthetic_fixtures.py
pytest -q s8_integration/test_rc21_hotfix_b7_integrated.py s8_integration/test_rc21_hotfix_patch_auth.py s8_integration/test_rc21_b7_multiprocess.py s8_integration/test_rc21_signoff_isolated.py s8_integration/test_rc2_s8_safety.py s8_integration/test_rc1_s8_reconciliation.py 04_LCD_SIMULATOR/test_rc21_minor_fixes.py
python 04_LCD_SIMULATOR/a7c_lcd_simulator.py
```

---

## 2. Product Vision & Photographer Workflow

*Full source document: [01_PRODUCT_VISION/PRODUCT_VISION_BY_HOANG.md](01_PRODUCT_VISION/PRODUCT_VISION_BY_HOANG.md).*

- **User & Gear:** Nguyễn Huy Hoàng (William), outdoor commercial portrait & storytelling photographer operating **one sole primary Sony `ILCE-7C` body** (with Tamron 28-75mm F2.8 G2 & portrait primes such as 85mm) across Northwest Vietnam pine hills, tea hills, streams, sunset, áo dài, uniforms, couples, and bridal/female makeup scenes.
- **5 Non-Negotiable Field Habits:**
  1. Always shoots **`RAW + JPEG`** (JPEG for instant client preview on LCD; `.ARW` RAW preserved 100% intact as insurance).
  2. Relies heavily on **`Auto White Balance (AWB)`** while moving rapidly across changing light.
  3. Transitions continuously from harsh sunlight to deep shade and golden hour within minutes.
  4. Needs drastically reduced post-processing turnaround without sacrificing commercial skin & makeup fidelity.
  5. Clients inspect and select shots **directly on the camera LCD** on location.
- **Two Core Creative Looks (Design Frozen):**
  - **`HOANG CLEAR`** (`v5 Commercial`, JPEG engine default `75%`): Clean, neutral, subtly cool clarity with rock-solid tint stability (zero purple/magenta drift), bright natural skin, and faithful preservation of female makeup (lipstick, blush, foundation). Aesthetic anchor: `Sony Camera Matching Light`.
  - **`HOANG FL`** (`FL-inspired v5 Soft Film`, **`Strict JPEG-ONLY`**): Cinematic filmic depth for storytelling with controlled greens/blues and zero cliché teal-orange push. Always labeled `FL-inspired` (never claimed 1:1 with BIONZ XR native `FL`).
- **Hardware Safety First:** Because William relies on **one single livelihood camera body**, zero experimental firmware/kernel/NVRAM flashing is permitted on his primary camera. Any future hardware trial (`M5+`) requires a dedicated non-production test body and verified recovery.

---

## 3. Discrepancy Ledger & Provenance Audit

*Full source document: [02_MASTER_DOCUMENTATION/DISCREPANCIES.md](02_MASTER_DOCUMENTATION/DISCREPANCIES.md).*

- **Muse Knowledge Transfer Artifact (`INBOX/HOANG_A7C_MUSE_KNOWLEDGE_TRANSFER.zip`):** **`MERGED_AND_VERIFIED`** (`397,901` bytes, SHA-256 `41047d5f3547dcf4e231835ac41f8f8ac6085f2a653e59a99d252763cbdf0e81`), integrated into [09_TEST_AND_ACCEPTANCE/muse_knowledge_transfer/START_HERE.md](09_TEST_AND_ACCEPTANCE/muse_knowledge_transfer/START_HERE.md) (`102` files total; `0` `OWNER_ONLY` private folders). Full unaltered verdicts: [01_MUSE_FINAL_ACCEPTANCE.md](09_TEST_AND_ACCEPTANCE/muse_knowledge_transfer/01_FINAL_ACCEPTANCE/01_MUSE_FINAL_ACCEPTANCE.md) (`PASS OFFLINE`, `35/35` Harness v2, `17/17` Regression, `A16 54/54`, Linux B7 `PASS`, Low residuals `H-1..H-4`). Packaging compatibility fixes (`synthetic_adapters` restored & `rc2_regression_17/MANIFEST.sha256` `6/8 → 8/8`) verified `SELFTEST PASS` (`exit 0`) without altering Muse's verdicts.
- **Key Discrepancy Closures (`DISC-01` .. `DISC-08`) & Residuals (`H-1..H-4`):**
  - `DISC-01`..`DISC-06`: Resolved & independently verified by Muse Hotfix (`PASS OFFLINE`: `35/35`, `17/17`, `A16 54/54`, `5/5` patch policy, Linux + Windows B7 lock/CAS, `20/20` Hotfix/Sign-off/A16).
  - `DISC-07`: All `13` frozen assets (`03_SOURCE_CODE/frozen/`) + `238` deduplicated project color assets (`06_COLOR_ENGINE/color_assets/`, including `32` verified `CLEAR v6` candidate files) now bundled under William's Owner Authorization (`rc2_preflight.py` → `READY`, `exit 0`).
  - `DISC-08` & Hardware Gaps: Single-scene indoor evidence & `BODY VERIFIED = 0/18`, `GATE-02 = NO-GO` honestly preserved; see [09_HARDWARE_READINESS_GAPS.md](09_TEST_AND_ACCEPTANCE/muse_knowledge_transfer/09_KNOWN_ISSUES/09_HARDWARE_READINESS_GAPS.md).
  - Low Residuals (`H-1..H-4`): `H-1` standalone ZIP no `.git`, `H-2` stale SHA-256s resolved in `08_DEPENDENCY_INVENTORY.json`, `H-3` narrow local TOCTOU window before `os.replace()`, `H-4` external hash pin for `AUTHORIZED_PATCH_POLICY.json`.

---

## 4. Source Code Map & Clean-Machine Build Guide

*Full source documents: [03_SOURCE_CODE/SOURCE_MAP.md](03_SOURCE_CODE/SOURCE_MAP.md), [03_SOURCE_CODE/BUILD_AND_RUN.md](03_SOURCE_CODE/BUILD_AND_RUN.md), [03_SOURCE_CODE/requirements.lock.txt](03_SOURCE_CODE/requirements.lock.txt), [03_SOURCE_CODE/GIT_HISTORY_SELECTIVE.txt](03_SOURCE_CODE/GIT_HISTORY_SELECTIVE.txt).*

- **Pinned Dependencies (`requirements.lock.txt`):** `numpy==2.5.4`, `Pillow==13.0.0`, `pytest==9.2.0`, `psutil==7.2.2` (verified on `Python 3.12.10`).
- **Module Groups inside `03_SOURCE_CODE/`:**
  1. **Active Offline LCD Simulator (`04_LCD_SIMULATOR/`):** `a7c_lcd_simulator.py`, `simulator_state.py`, `color_pipeline.py`, `lut_importer.py`, `session_storage.py`, `lcd_renderer.py`, `input_dispatch.py`, plus benchmark/soak/test scripts.
  2. **Frozen Read-Only Color Core:** `app/core.py` and `tools/hoang_dual_look_engine.py` (**strictly read-only under `COLOR DESIGN FREEZE: ACTIVE`**).
  3. **S8 Safety, Locking, Reconciliation & GATE-02 Staging (`s8_integration/`):** `portable_lock.py`, `patch_authorization.py`, `AUTHORIZED_PATCH_POLICY.json`, `applied_inventory.py`, `CANDIDATE_APPLIED_MANIFEST.json`, `staging_164_manifest.json`, `rollback_s8_staging.py`, `adapters/app_core_s8_adapter.py`, `intake_sandbox/`, and `staging_integrated/` (exact raw LF bytes).
  4. **Preflight & Synthetic Fixtures:** `rc2_preflight.py` (fail-closed Option B gate) and `fixtures/generate_synthetic_fixtures.py`.

---

## 5. System Architecture & Visual Diagrams

*Full source document (15 architectural views): [04_ARCHITECTURE/ARCHITECTURE.md](04_ARCHITECTURE/ARCHITECTURE.md).*

### 5.1 System Overview & Module Classification
![System Overview & Module Classification](04_ARCHITECTURE/diagrams/01_system_overview.png)

### 5.2 Color Engine, LUT Validation & Capture Pipeline
![Color Engine, LUT Validation & Capture Pipeline](04_ARCHITECTURE/diagrams/02_color_and_capture_pipeline.png)

### 5.3 LCD State Machine & Touch/Event Dispatch
![LCD State Machine & Touch/Event Dispatch](04_ARCHITECTURE/diagrams/03_lcd_state_machine.png)

### 5.4 Safety Architecture: B7 Lock, CAS Commit & A16 Patch Auth
![Safety Architecture: B7 Lock, CAS Commit & A16 Patch Auth](04_ARCHITECTURE/diagrams/04_safety_lock_transaction.png)

### 5.5 Strict Boundary: Offline PC Simulator vs Real `ILCE-7C FW 2.03` Hardware
- **Active PC Layer:** Python 3.12 + Tkinter 640×480 canvas + NumPy/Pillow strip-parallel CPU LUT + local filesystem locking (`Win32 File-ID` / `POSIX fcntl`) + simulated telemetry (`SIM`).
- **Real Camera Hardware (Unverified / Frozen):** ARM BIONZ X RTOS, hardware ISP 3D LUT registers (`isp_sync_gate = 0`), live sensor readout, physical LCD backlight calibration, and DCF/exFAT `avindex` power-loss constraints.

---

## 6. 18-Feature Product Specification (`ID01..ID18`)

*Full 14-field specification: [05_FEATURE_SPECIFICATIONS/18_FEATURES_SPECIFICATION.md](05_FEATURE_SPECIFICATIONS/18_FEATURES_SPECIFICATION.md) and machine-readable CSV [05_FEATURE_SPECIFICATIONS/18_FEATURES_SPECIFICATION.csv](05_FEATURE_SPECIFICATIONS/18_FEATURES_SPECIFICATION.csv).*

| Group | Feature IDs | Priority & Scope | Offline PC Status | Real Body Status |
| :--- | :--- | :--- | :--- | :--- |
| **Core Looks & Custom LUT** | `ID01` (Selector), `ID02` (Film Sim), `ID03` (Custom `.cube`) | P0/P1 Stills-First | `ID01, ID03`: `PASS_OFFLINE`; `ID02`: `UNVERIFIED_IN_STANDALONE_ZIP` (Option B; PASS in worktree) | `0/3` (`UNVERIFIED`) |
| **Live View, Capture & Exposure** | `ID04` (Live View), `ID05` (24MP JPEG), `ID06` (RAW+JPEG), `ID07` (WB/Exp), `ID08` (Params) | P0/P1 Stills-First | `ID04, ID07, ID08`: `PASS_OFFLINE`; `ID05, ID06`: `PARTIAL` | `0/5` (`UNVERIFIED`) |
| **Movie Modes (Deferred)** | `ID09` (Movie PP Off), `ID10` (Movie PP8 S-Log3) | Deferred | `DEFERRED` (out of stills-first scope) | `0/2` (`UNVERIFIED`) |
| **Touch, Calibration & Playback** | `ID11` (Touch Control), `ID12` (Display Cal Monitor-Only), `ID13` (Playback/AF), `ID14` (Protect/Delete), `ID15` (Settings/Governance) | P0/P1 Stills-First | `ID14, ID15`: `PASS_OFFLINE`; `ID11, ID12, ID13`: `PARTIAL` | `0/5` (`UNVERIFIED`) |
| **Storage, Perf & Recovery** | `ID16` (Burst/RAM), `ID17` (Session Storage/Lock), `ID18` (Offline State Recovery) | P0/P1 Safety | `ID16, ID17`: `PARTIAL`; `ID18`: `BLOCKED` (offline JSON recovery works; hardware brick recovery NOT implemented) | `0/3` (`UNVERIFIED`) |

---

## 7. Color Engine & Color Science Handover

*Full source document: [06_COLOR_ENGINE/COLOR_ENGINE_HANDOVER.md](06_COLOR_ENGINE/COLOR_ENGINE_HANDOVER.md) and excluded SHA-256 ledger [15_MANIFEST/EXCLUDED_PRIVATE_ASSETS.md](15_MANIFEST/EXCLUDED_PRIVATE_ASSETS.md).*

- **Part A (Shareable Science & Code):**
  - **Tetrahedral 3D LUT Interpolation:** Implemented in read-only `app/core.py`, `tools/hoang_dual_look_engine.py`, and `s8_integration/staging_integrated/tetra_fast.py`. Supports `17³ / 32³ / 33³ / 65³` grids (`lut_importer.py` enforces immutable single-snapshot read against TOCTOU + NaN/Inf rejection).
  - **Color Space Lock:** `sRGB IEC61966-2-1` (`primaries=0`, `gamma=1`, domain `[0.0, 1.0]`). Never apply sRGB LUTs directly to linear RAW or ProPhoto RGB.
  - **Accuracy Evidence (50,000 off-grid RGB points):** `32³ tetrahedral` vs `33³ tetrahedral` achieves mean `ΔE00 = 0.02901` (nearly 2× tighter than `32³ trilinear` at `0.04862`).
  - **Adobe Enhanced `.xmp`, Zero Double Attenuation & Lightroom XMP Inheritance:** `kMaxDivisions3D = 32` (Z85-encoded `dng_rgb_table`, 16-bit delta quantization). `CLEAR` JPEG `75%` equals `CLEAR v5.1` at LR `Amount 100%`, and on the accepted Adobe framework **`v6B_75 Amount 100` corresponds to `v6B Amount 75`** (pixel-identical on measured ACR frame — never double-attenuate to `~56.25%`). Due to the **first-time Lightroom XMP inheritance issue** (where import-inherited XMP disables the `Amount` slider and drops the Look), always select the profile directly from the **Profile Browser**.
  - **Sandbox `CLEAR v6` (`v6A`, `v6B`, `v6B_75`, `v6C`) Status:** Strictly isolated experimental candidates addressing `CLEAR v5` off-axis chroma; **CLEAR v6 is a candidate — it has NOT replaced golden `v5 / v5.1` (`COLOR DESIGN FREEZE: ACTIVE`)** pending blind human review by William.
- **Part B (William Owner-Authorized Full Color Asset Handover — `OWNER_AUTHORIZED_PROJECT_DEV_ONLY_NO_REDISTRIBUTION`):**
  - **13 Frozen Proprietary Assets Included (`03_SOURCE_CODE/frozen/` + `FREEZE_SHA256SUMS.txt`):** `.cube` LUTs, `.xmp` RAW-match profile, BIONZ-X simulation tables, and `FINAL_ACCEPTED_METRICS.json` are bundled so `python -B rc2_preflight.py` passes **`READY` (`exit 0`)** out of the box.
  - **238 Deduplicated Project Color Assets Included (`06_COLOR_ENGINE/color_assets/`):** Full SHA-256 inventory at [COLOR_ASSETS_INVENTORY.csv](06_COLOR_ENGINE/color_assets/COLOR_ASSETS_INVENTORY.csv) (`134` docs/tables/logs, `39` `.xmp`, `32` `.cube`, `31` color tools, `2` `.bzlook`). Includes all **32 verified `CLEAR v6` candidate files** (`7` `.xmp`, `3` `.cube`, `6` tools, `16` docs/logs/tables; `3` duplicate `.cube` skipped) integrated from `HOANG_A7C_CLEAR_V6_ACR_READY.zip` (SHA-256 `1fdc153b30c7f8f382f7179c9b805271b80de04dab3bc5e97f4c30f1f2606168`) and `HOANG_A7C_CLEAR_V6_LAB.zip` (SHA-256 `9978a1794cb1bee16726c891fe39337cfdc171e5bb378a760f98b205adc3c0e4`).
  - **Strict License Boundary:** Authorized **solely for Sony A7C Custom Look project development** — zero public upload, zero redistribution, zero resale/commercial reuse outside this project.

---

## 8. Sony A7C 640×480 LCD Interface & Visual Evidence

*Full source document: [07_LCD_INTERFACE/LCD_INTERFACE_SPEC.md](07_LCD_INTERFACE/LCD_INTERFACE_SPEC.md) | Video walkthrough: [07_LCD_INTERFACE/media/rc2_live_lcd_walkthrough.mp4](07_LCD_INTERFACE/media/rc2_live_lcd_walkthrough.mp4).*

All 11 screenshots are verified at exact **640×480** resolution with **0 EXIF / 0 GPS metadata** (offline PC Tkinter simulator; single indoor test scene honestly disclosed):

| Live View (`DISP1`) | Quick Look Selector |
| :---: | :---: |
| ![DISP1 Live View](07_LCD_INTERFACE/screenshots/01_disp1_live.png) | ![Quick Look Selector](07_LCD_INTERFACE/screenshots/02_quick_look_selector.png) |

| Params & Custom `.cube` LUT | Playback with `SIM AF` Frame |
| :---: | :---: |
| ![Params & Custom LUT](07_LCD_INTERFACE/screenshots/03_params_custom_lut.png) | ![Playback AF Frame](07_LCD_INTERFACE/screenshots/06_playback_af_frame.png) |

| Protect & Delete Guard (`Cancel` Default) | Settings & Governance Locks |
| :---: | :---: |
| ![Protect Delete Guard](07_LCD_INTERFACE/screenshots/07_protect_delete_guard.png) | ![Settings Governance](07_LCD_INTERFACE/screenshots/08_settings_governance.png) |

Additional verified screens in `07_LCD_INTERFACE/screenshots/`: [01b_disp2_hist_level.png](07_LCD_INTERFACE/screenshots/01b_disp2_hist_level.png), [04_touch_control.png](07_LCD_INTERFACE/screenshots/04_touch_control.png), [05_display_cal_after.png](07_LCD_INTERFACE/screenshots/05_display_cal_after.png), [05b_display_cal_before.png](07_LCD_INTERFACE/screenshots/05b_display_cal_before.png), [06b_playback_no_af_data.png](07_LCD_INTERFACE/screenshots/06b_playback_no_af_data.png).

---

## 9. Research, Open-Source Licensing & Permission Boundaries

*Full source documents: [08_RESEARCH_AND_OSS/PERMISSION_STATUS.md](08_RESEARCH_AND_OSS/PERMISSION_STATUS.md), [08_RESEARCH_AND_OSS/OSS_REFERENCE_MATRIX.csv](08_RESEARCH_AND_OSS/OSS_REFERENCE_MATRIX.csv), [08_RESEARCH_AND_OSS/THIRD_PARTY_NOTICES.md](08_RESEARCH_AND_OSS/THIRD_PARTY_NOTICES.md).*

- **Zero Copied Noncommercial/Copyleft Code:** `03_SOURCE_CODE/` is 100% clean-room Python depending only on permissive PyPI libraries (`numpy`, `Pillow`, `pytest`, `psutil`).
- **Strict Separation (`tinthien7918/ABayCine`):** William's personal discussion with Thiện covers ONLY Thiện's original code (pending written scope record) and **NEVER** grants rights to third-party modules bundled inside `ABayCine`:
  - `waisiwei17/sony-a7c-open-plugin`, `yyffqq261020-yu/sony-a7c-fw203-adapter`, `harrisonzhenghanyu-web/a7c-look-picker`: **`PolyForm-Noncommercial-1.0.0`** — strictly excluded for paid-shoot/commercial use.
  - `abetllacer/a7iii-mods-private`, `nolan2628/ZVE10-Plugin`, `dino2048/ZV-E10-Custom-LUT`, `AlphaPrism-dev/prism-research`: **`GPL-2.0/3.0`** — strictly excluded.
  - `chanhf/sony-a7c-menu-touch-2.03`: **`HTTP 404` / Unverifiable** — strictly excluded.
  - `rawpy / LibRaw`: **`HOLD_PENDING_OWNER_DECISION`** (`LGPL-2.1 / CDDL-1.0`).

---

## 10. Test, Benchmark & Independent Acceptance Evidence

*Full source document: [09_TEST_AND_ACCEPTANCE/TEST_AND_ACCEPTANCE_SUMMARY.md](09_TEST_AND_ACCEPTANCE/TEST_AND_ACCEPTANCE_SUMMARY.md).*

- **Sanitized Telemetry CSVs (zero personal paths):**
  - [09_TEST_AND_ACCEPTANCE/rc2_benchmark_14stages.csv](09_TEST_AND_ACCEPTANCE/rc2_benchmark_14stages.csv) — 14-stage pipeline breakdown (read, decode, resize, LUT, tone, encode, playback, OSD).
  - [09_TEST_AND_ACCEPTANCE/rc2_benchmark_matrix.csv](09_TEST_AND_ACCEPTANCE/rc2_benchmark_matrix.csv) — `24/24` image/look/tone combinations verified `MAE = 0.0` (`4 workers × 32 rows` vs `1 worker`).
  - [09_TEST_AND_ACCEPTANCE/rc2_ram_worker_comparison.csv](09_TEST_AND_ACCEPTANCE/rc2_ram_worker_comparison.csv) — `4w × 32r` lowers Windows Peak Working Set from `634.96 MB` (`4w × 64r`) to `504.75 MB` and improves render time (`3510.75 ms` vs `4069.70 ms`).
  - [09_TEST_AND_ACCEPTANCE/rc1_stress_soak_ram_log.csv](09_TEST_AND_ACCEPTANCE/rc1_stress_soak_ram_log.csv) — Extended soak stability (`~37.5 MB` start → `~145–152 MB` sustained → `~50 MB` post-GC).
- **Important Telemetry Disclaimer:** All RSS/Peak Working Set values are **Windows PC process measurements only** (`!= BIONZ X embedded RAM`).

---

## 11. Safety Architecture, Governance Locks & Rollback Guide

*Full source document: [10_SAFETY_AND_RECOVERY/SAFETY_AND_RECOVERY.md](10_SAFETY_AND_RECOVERY/SAFETY_AND_RECOVERY.md).*

- **B7 Multi-Process Write Safety (`portable_lock.py`):** Rejects symlinks/reparse points (`O_NOFOLLOW`), enforces OS-level file identity (`Win32 GetFileInformationByHandle` / `POSIX fstat/lstat` → `LockLostError`), and performs pre-commit **CAS SHA-256** verification (`assert_lock_and_digest()` → `ConcurrentWriteError`) before every `os.replace()` across `ShotStore`, `SafeExporter`, and `integrated.py`. Aborts quarantine `.tmp` files (**zero destructive unlink**).
- **A16 Independent 5-File Patch Authorization (`patch_authorization.py` + `AUTHORIZED_PATCH_POLICY.json`):** Locks Golden 164 LF bytes (`crlf_hits == 0`) and permits **only 5 exact relative paths** (`capture_candidate.py`, `integrated.py`, `shot_store.py`, `tests/test_critic_s0_patch2.py`, `tests/test_staging_new.py`) with exact SHA-256 hashes; rejects any 6th file, tamper, duplicate, or symlink (`7/7 PASS`).
- **ID18 Offline Recovery vs Hardware Brick Recovery:** `ID18` recovers ONLY the offline PC simulator's JSON state (`STATE_CORRUPT` fallback to clean `STOCK`) and app-scoped temp/quarantine files. Real Sony `ILCE-7C` firmware/NVRAM unbrick recovery **does not exist** in this codebase.
- **Verified Rollback Chain:** `checkpoint-dec29-rc2.1-hotfix` (`9e04ba93`) → `checkpoint-dec29-rc2.1` (`5c0f132`) → `checkpoint-dec29-rc2` (`478f229`) → `checkpoint-dec29-rc1` (`d078782`) → `checkpoint-dec29-pre-rc1-7b5cafdf` (`7b5cafd`) → `checkpoint-dec29-pre-s8-ee8c1db` (`90796f4`).

---

## 12. Development History & 9 Mandatory Lessons Learned

*Full source document: [11_DEVELOPMENT_HISTORY/DEVELOPMENT_HISTORY.md](11_DEVELOPMENT_HISTORY/DEVELOPMENT_HISTORY.md).*

Key architectural pivots from `7aa138a` to `9e04ba93`:
1. **Phase 1–8:** Offline audit & firmware feasibility → froze firmware (`isp_sync_gate = 0`, `Issue #1310`, single livelihood camera safety).
2. **Phase 9–16:** Color science, Adobe Enhanced `.xmp` (`32³` tetrahedral hotfix `ada0179`), and `DUAL-LOOK MASTER COLOR DESIGN FREEZE` (`13/13` SHA-256).
3. **Phase 17–22E:** 640×480 PC LCD Simulator & Phase 22E forensic retraction of unverified ROI scores.
4. **Dec 29 RC1 → RC2 → RC2.1 → RC2.1 Final Hotfix:** Hardened strip-parallel RAM (`4w × 32r`), Option B preflight, `A16` LF + 5-file policy, `B7` Win32 File-ID + CAS SHA-256, and `5/5` isolated sign-off validation.

**The 9 Mandatory Lessons Learned (Summary):**
1. **Semantic ROI Overlay Rule (Phase 22E):** Always visually overlay ROI boxes before scoring.
2. **Off-Axis Chroma Discipline (`CLEAR v5`):** Neutral gray axis (`max C* = 0.0001`) does not guarantee commercial makeup/skin fidelity.
3. **Lightroom XMP Inheritance & Zero Double Attenuation:** Re-select profile directly if `Amount` is disabled on import; `CLEAR` JPEG `75%` = LR `100%`.
4. **LUT Snapshot TOCTOU Defense:** Read `.cube` once into an immutable byte snapshot before validation.
5. **B7 Integrated Write Protection:** Lock acquisition alone is insufficient; enforce OS file-ID + CAS SHA-256 immediately before `os.replace()`.
6. **A16 Clean-ZIP LF Discipline:** Normalize staging trees to `100% LF` (`crlf_hits == 0`) and always self-test from an unpacked clean directory.
7. **Independent Patch Policy:** Never allow a candidate manifest to self-authorize new modified files; pin external policy & ZIP hashes.
8. **Engine RAM vs Windows Peak Working Set:** Measure 14 stages separately and never extrapolate Windows RSS to BIONZ X RTOS RAM.
9. **Honest Hardware Boundary:** Never conflate `PASS_OFFLINE` on PC with `BODY VERIFIED` on a physical Sony A7C (`0/18`).

---

## 13. Evidence-Gated Roadmap to Final (`M0` → `M9`)

*Full source documents: [ROADMAP_TO_FINAL.md](ROADMAP_TO_FINAL.md), [12_ROADMAP_TO_FINAL/ROADMAP_TO_FINAL.md](12_ROADMAP_TO_FINAL/ROADMAP_TO_FINAL.md).*

- **Offline Completion & Clean-Room Feasibility (`M0–M3`, `~10.5 – 20 days`):**
  - `M0` Clean env reproduction → `M1` Independent QA of `RC2.1 Hotfix` (Windows + POSIX/WSL) → `M2` Polish 16 still-photo features offline + multi-scene evidence → `M3` Clean-room `ILCE-7C FW 2.03` compatibility & legal appraisal (hard stop if blocked).
- **Hardware Appraisal, Trial, Acceptance & Final (`M4–M9`, `~27 – 48 days`, strictly conditional on `M3` GO & William's written sign-off):**
  - `M4` Hardware architecture & brick-recovery appraisal → `M5` Dedicated test-body trial → `M6` Live View/JPEG/RAW/LCD parity → `M7` Thermal/battery/1,000-shot soak → `M8` Independent QA & `GATE-02` → `M9` Final Handover (14 mandatory deliverables).

---

## 14. Gemini Ultra Autonomous Continuation Handover

*Full ready-to-paste Master Kickoff Prompt: [13_GEMINI_ULTRA_HANDOVER/GEMINI_ULTRA_MASTER_PROMPT.md](13_GEMINI_ULTRA_HANDOVER/GEMINI_ULTRA_MASTER_PROMPT.md).*

Equips Gemini Ultra with strict role definition, first-read file order, autonomy scope, anti-duplicate-research rules (25+ OSS repos already audited), 2-tier empirical verification standard, and all non-negotiable governance locks so the collaborator can continue autonomously without daily micromanagement.

---

## 15. Final Deliverable Requirements, Manifest & Confidentiality

*Full source documents: [14_FINAL_DELIVERABLE_REQUIREMENTS/FINAL_DELIVERABLE_REQUIREMENTS.md](14_FINAL_DELIVERABLE_REQUIREMENTS/FINAL_DELIVERABLE_REQUIREMENTS.md), [15_MANIFEST/EXCLUDED_PRIVATE_ASSETS.md](15_MANIFEST/EXCLUDED_PRIVATE_ASSETS.md), [15_MANIFEST/DEPENDENCY_INVENTORY.json](15_MANIFEST/DEPENDENCY_INVENTORY.json), [15_MANIFEST/PACKAGED_PROVENANCE.json](15_MANIFEST/PACKAGED_PROVENANCE.json), [15_MANIFEST/SECURITY_SCAN_REPORT.md](15_MANIFEST/SECURITY_SCAN_REPORT.md), [MANIFEST.sha256](MANIFEST.sha256).*

- **14 Mandatory M9 Deliverables:** Clean reproducible source, clean-machine build guide, updated architecture & diagrams, 18-feature acceptance matrix, color freeze compliance report, raw Windows + POSIX `pytest` logs, 14-stage/thermal/battery telemetry, multi-scene 0-GPS visual evidence, independent QA sign-off, safety/recovery/rollback guide, OSS/binary SBOM, `GATE-02` 5-field sign-off package, full release notes, and cryptographic SHA-256 + clean-hygiene audit proof.
- **Binding Confidentiality:** All specifications, source code, color science workflows, and any separately shared frozen assets are strictly confidential proprietary property of **William** — **no public upload, no redistribution, no independent commercialization, and no unlicensed GPL/PolyForm-NC contamination**.
- **Cryptographic Integrity:** Every packaged file (excluding `MANIFEST.sha256` itself) is verified by SHA-256 in [MANIFEST.sha256](MANIFEST.sha256) and passed the 23-point security & hygiene audit documented in [15_MANIFEST/SECURITY_SCAN_REPORT.md](15_MANIFEST/SECURITY_SCAN_REPORT.md).
