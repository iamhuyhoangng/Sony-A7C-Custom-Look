# START HERE — Sony A7C Custom Look Master Handover

> **GOVERNANCE LOCKS (ACTIVE — NON-NEGOTIABLE)**
> `COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0 | BODY VERIFIED = 0/18 | GATE-02 = NO-GO | YICHEN = HIBERNATED`

Welcome to the official **Master Development Handover Package** for the **Sony A7C Custom Look (`ILCE-7C`)** project, anchored at official checkpoint **`checkpoint-dec29-rc2.1-hotfix`** (`Doc HEAD: 9e04ba93` | `Source Commit: e6f68dce`).

This package is structured under **William's Owner-Authorized Full Development Handover** (pure-Python source + cryptographic manifests + **13 frozen color assets** in `03_SOURCE_CODE/frozen/` & canonical `03_SOURCE_CODE/lut/` + `HOANG_CREATIVE_LOOKS/` paths + **238 deduplicated project color assets** in `06_COLOR_ENGINE/color_assets/`, including all **32 verified CLEAR v6 candidate assets**: `7` `.xmp`, `3` `.cube`, `6` tools, `16` docs/logs/tables from `HOANG_A7C_CLEAR_V6_ACR_READY.zip` [`1fdc153b...`] & `HOANG_A7C_CLEAR_V6_LAB.zip` [`9978a179...`] + **102-file merged Muse Independent Knowledge Transfer** in `09_TEST_AND_ACCEPTANCE/muse_knowledge_transfer/`). `rc2_preflight.py` runs **`READY` (`exit 0`)** and `verify_freeze_integrity()` passes **`13/13`** out of the box! **CLEAR v6 (`v6A`, `v6B`, `v6B_75`, `v6C`) is a candidate only — it has NOT replaced golden `v5 / v5.1` (`COLOR DESIGN FREEZE: ACTIVE`)**; on the accepted Adobe framework, `v6B_75 Amount 100` corresponds to `v6B Amount 75` (never double-attenuate), and on first-time Lightroom import use direct **Profile Browser** selection to avoid XMP inheritance issues. **Muse Independent Acceptance (`RC2.1 Final Hotfix`):** **`Hotfix PASS OFFLINE`**, `35/35` harness, `17/17` regression, `A16 54/54`, Low residuals `H-1..H-4` (`BODY VERIFIED = 0/18`, `REAL CAMERA = NO-GO`). **Zero** client/personal photos, `.arw`, `.lrcat`, accounts/secrets, Yichen files, or `.git/` history are bundled.

> **STRICT PROJECT-DEV-ONLY LICENSE BOUNDARY (`OWNER_AUTHORIZED_PROJECT_DEV_ONLY_NO_REDISTRIBUTION`):** All bundled source code, 13 frozen assets, and 238 project color assets (`.cube`, `.xmp`, `.bzlook`, tables, scripts, docs, incl. CLEAR v6 candidates) are strictly proprietary to Nguyễn Huy Hoàng (William) and authorized **solely for Sony A7C Custom Look development**. **Zero public upload, zero redistribution, zero resale/commercial reuse outside this project.**

---

## Primary Entry Points (Click to Open)

| Priority | Document | Purpose |
| :---: | :--- | :--- |
| **1** | **[00_START_HERE/QUICKSTART_10MIN.md](00_START_HERE/QUICKSTART_10MIN.md)** | 10-minute onboarding: project scope, 5 setup commands, and reading order. |
| **2** | **[CURRENT_STATUS.md](CURRENT_STATUS.md)** | Executive status dashboard: checkpoint hashes, test pass counts, open gates, and Muse INBOX status. |
| **3** | **[MASTER_HANDOVER.md](MASTER_HANDOVER.md)** | Complete Master Technical Handbook uniting all 15 sections with verified relative links. |
| **4** | **[MASTER_HANDOVER.pdf](MASTER_HANDOVER.pdf)** | Standalone print-ready engineering manual (TOC, architecture diagrams, LCD screenshots, full reference). |
| **5** | **[ROADMAP_TO_FINAL.md](ROADMAP_TO_FINAL.md)** | Evidence-gated milestone roadmap (`M0` → `M9`) to Final Handover. |
| **6** | **[13_GEMINI_ULTRA_HANDOVER/GEMINI_ULTRA_MASTER_PROMPT.md](13_GEMINI_ULTRA_HANDOVER/GEMINI_ULTRA_MASTER_PROMPT.md)** | Ready-to-paste Master Kickoff Prompt for autonomous AI continuation (Gemini Ultra). |
| **7** | **[03_SOURCE_CODE/BUILD_AND_RUN.md](03_SOURCE_CODE/BUILD_AND_RUN.md)** | Clean-machine Python 3.12 setup, preflight check, `pytest` suites, and 640×480 GUI launch. |

---

## 5-Command Offline Verification (from `03_SOURCE_CODE/`)

```powershell
# 1. Create clean Python venv and install pinned dependencies
python -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.lock.txt

# 2. Verify preflight with bundled 13 frozen assets + manifest (expected: JSON status="READY", exit code 0)
python -B rc2_preflight.py

# 3. Optional: generate deterministic synthetic test fixtures (for isolated pipeline smoke tests)
python -B fixtures/generate_synthetic_fixtures.py

# 4. Run standalone S8 & AF ground-truth verification suite (48/48 PASS; 76/76 full regression with bundled frozen assets)
pytest -q s8_integration/test_rc21_hotfix_b7_integrated.py s8_integration/test_rc21_hotfix_patch_auth.py s8_integration/test_rc21_b7_multiprocess.py s8_integration/test_rc21_signoff_isolated.py s8_integration/test_rc2_s8_safety.py s8_integration/test_rc1_s8_reconciliation.py 04_LCD_SIMULATOR/test_rc21_minor_fixes.py

# 5. Launch the 640x480 Sony A7C Offline LCD Simulator (real HOANG CLEAR / HOANG FL engine ready out of the box)
python -B 04_LCD_SIMULATOR/a7c_lcd_simulator.py
```

---

## Package Directory Map (`16` Structured Folders + `6` Root Artifacts)

- **[00_START_HERE/QUICKSTART_10MIN.md](00_START_HERE/QUICKSTART_10MIN.md)** — 10-minute quickstart
- **[01_PRODUCT_VISION/PRODUCT_VISION_BY_HOANG.md](01_PRODUCT_VISION/PRODUCT_VISION_BY_HOANG.md)** — Product North Star & photography workflow
- **[02_MASTER_DOCUMENTATION/DISCREPANCIES.md](02_MASTER_DOCUMENTATION/DISCREPANCIES.md)** — Honest Muse vs Antigravity discrepancy ledger
- **[03_SOURCE_CODE/SOURCE_MAP.md](03_SOURCE_CODE/SOURCE_MAP.md)** — Complete source code map & build guide
- **[04_ARCHITECTURE/ARCHITECTURE.md](04_ARCHITECTURE/ARCHITECTURE.md)** — 15 architectural views + 4 rendered PNG diagrams
- **[05_FEATURE_SPECIFICATIONS/18_FEATURES_SPECIFICATION.md](05_FEATURE_SPECIFICATIONS/18_FEATURES_SPECIFICATION.md)** — 14-field specs for `ID01..ID18` (+ [CSV](05_FEATURE_SPECIFICATIONS/18_FEATURES_SPECIFICATION.csv))
- **[06_COLOR_ENGINE/COLOR_ENGINE_HANDOVER.md](06_COLOR_ENGINE/COLOR_ENGINE_HANDOVER.md)** — Color science, 13 frozen assets (`03_SOURCE_CODE/frozen/`) + 238 deduplicated project color assets incl. CLEAR v6 candidates ([COLOR_ASSETS_INVENTORY.csv](06_COLOR_ENGINE/color_assets/COLOR_ASSETS_INVENTORY.csv))
- **[07_LCD_INTERFACE/LCD_INTERFACE_SPEC.md](07_LCD_INTERFACE/LCD_INTERFACE_SPEC.md)** — 640×480 UI spec, 11 screenshots & H.264 walkthrough
- **[08_RESEARCH_AND_OSS/PERMISSION_STATUS.md](08_RESEARCH_AND_OSS/PERMISSION_STATUS.md)** — OSS license ledger, exclusions & third-party notices
- **[09_TEST_AND_ACCEPTANCE/TEST_AND_ACCEPTANCE_SUMMARY.md](09_TEST_AND_ACCEPTANCE/TEST_AND_ACCEPTANCE_SUMMARY.md)** — Acceptance matrix, 14-stage CSVs & **102-file Merged Muse Knowledge Transfer** ([muse_knowledge_transfer/START_HERE.md](09_TEST_AND_ACCEPTANCE/muse_knowledge_transfer/START_HERE.md))
- **[10_SAFETY_AND_RECOVERY/SAFETY_AND_RECOVERY.md](10_SAFETY_AND_RECOVERY/SAFETY_AND_RECOVERY.md)** — B7 locking, A16 patch auth, ID18 recovery & rollback
- **[11_DEVELOPMENT_HISTORY/DEVELOPMENT_HISTORY.md](11_DEVELOPMENT_HISTORY/DEVELOPMENT_HISTORY.md)** — Git evolution & 9 mandatory lessons learned
- **[12_ROADMAP_TO_FINAL/ROADMAP_TO_FINAL.md](12_ROADMAP_TO_FINAL/ROADMAP_TO_FINAL.md)** — Detailed `M0` → `M9` execution roadmap
- **[13_GEMINI_ULTRA_HANDOVER/GEMINI_ULTRA_MASTER_PROMPT.md](13_GEMINI_ULTRA_HANDOVER/GEMINI_ULTRA_MASTER_PROMPT.md)** — Gemini Ultra kickoff prompt
- **[14_FINAL_DELIVERABLE_REQUIREMENTS/FINAL_DELIVERABLE_REQUIREMENTS.md](14_FINAL_DELIVERABLE_REQUIREMENTS/FINAL_DELIVERABLE_REQUIREMENTS.md)** — 14 mandatory M9 deliverables & confidentiality clause
- **[15_MANIFEST/EXCLUDED_PRIVATE_ASSETS.md](15_MANIFEST/EXCLUDED_PRIVATE_ASSETS.md)** — Option B exclusions, provenance & [Security Scan Report](15_MANIFEST/SECURITY_SCAN_REPORT.md)
- **[MANIFEST.sha256](MANIFEST.sha256)** — Complete cryptographic SHA-256 verification manifest (self-excluded)
