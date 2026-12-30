# Cross-Check & Discrepancy Ledger (`02_MASTER_DOCUMENTATION/`)

> **GOVERNANCE LOCKS (ACTIVE):**
> `COLOR DESIGN FREEZE: ACTIVE` | `FIRMWARE ENGINEERING: FROZEN` | `REAL CAMERA DEPLOYMENT: NO-GO` | `isp_sync_gate = 0` | `BODY VERIFIED = 0/18` | `GATE-02 = NO-GO` | `YICHEN = HIBERNATED`

This document records an honest, unaltered cross-check between **Muse Independent Acceptance Reports (RC1 & RC2)** and **Antigravity (Astra) Engineering / Verification Reports (RC1 -> RC2 -> RC2.1 -> RC2.1 Final Hotfix)**, without altering any historical test results.

---

## 1. INBOX Artifact Status (`HOANG_A7C_MUSE_KNOWLEDGE_TRANSFER.zip`)
- **Target Artifact:** `INBOX/HOANG_A7C_MUSE_KNOWLEDGE_TRANSFER.zip`
- **Build-Time Verification Status:** **`MERGED_AND_VERIFIED`**
  - **Archive Size:** `397,901` bytes (`size_ok = true`)
  - **Archive SHA-256:** `41047d5f3547dcf4e231835ac41f8f8ac6085f2a653e59a99d252763cbdf0e81` (`sha_ok = true`)
  - **Integrated Path:** `09_TEST_AND_ACCEPTANCE/muse_knowledge_transfer/` (`102` files total: `100` extracted shareable files + `2` restored compatibility fixtures; `0` `OWNER_ONLY` private folders; `0` personal paths; `0` `__pycache__`/`.pyc`).
- **Complete Verified Muse Independent Acceptance Provenance (Unaltered Verdicts):**
  1. **Muse RC1 Independent Acceptance** (`HOANG_A7C_RC1_INDEPENDENT_ACCEPTANCE`): Verdict `CONDITIONAL FAIL / NOT READY` (`32/35` Harness v2 PASS, `2 FAIL`, `1 ERROR`; `68/85` probes PASS, `17 FAIL`; `14` defect groups `D-01`..`D-14`).
  2. **Muse RC2 Independent Acceptance** (`01_RC2_FINAL_INDEPENDENT_ACCEPTANCE_VI.md`, auditing `HOANG_A7C_DEC29_PRODUCT_RC2_AUDIT.zip`, SHA-256 `15e679bbe6d8cb930396c601ecff6ef0aa3e1550c748bdf8aeb9e9bb6f41ae03`): Verdict `CONDITIONAL FAIL (offline) / NOT READY for GATE-02` (`35/35` Harness v2 PASS; `16/17` RC1 regressions PASS; `22/25` additional probes PASS).
  3. **Muse RC2.1 Final Hotfix Independent Acceptance** (`09_TEST_AND_ACCEPTANCE/muse_knowledge_transfer/01_FINAL_ACCEPTANCE/01_MUSE_FINAL_ACCEPTANCE.md`, auditing `HOANG_A7C_RC21_HOTFIX_FINAL.zip`, SHA-256 `e80ef33386600bc21aece8aed89639adbad40c2045098c0b58f70ca98600d4ee`):
     - **Offline Acceptance:** **`PASS OFFLINE`** (`35/35` Harness v2, `17/17` Regression `VALID verdict=PASS`, `A16 54/54` apply/verify/rollback, `5/5` Authorized Patch Policy, Linux B7 multi-process lock/CAS `PASS`, `20/20` Hotfix/Sign-off/A16 tests).
     - **Developer Handover:** **`READY`** (with external hash pin).
     - **Hardware Readiness / Real Camera Deployment:** **`UNVERIFIED`** / **`NO-GO`** (`BODY VERIFIED = 0/18`, `GATE-02 = NO-GO`).
- **Packaging Compatibility Fixes Applied During Merge (Muse Verdicts & Provenance 100% Unaltered):**
  - **Fix 1 (`ModuleNotFoundError: synthetic_adapters`) & Fix 2 (`rc2_regression_17/MANIFEST.sha256` `6/8` → `8/8`):** Restored byte-identical copies of `fixtures_synthetic/README_SYNTHETIC_ONLY.md` (`86073c2e...`) and `fixtures_synthetic/synthetic_adapters.py` (`0dd52ddb...`) into `06_QA_TOOLS/tools/rc2_regression_17/fixtures_synthetic/` (leaving `07_TEST_FIXTURES/fixtures/rc2_synthetic/` untouched and `rc2_regression_runner.py` unmodified), updating `06_QA_TOOLS/tools/MANIFEST.sha256` (`47/47 OK`) and root `MANIFEST.sha256` (`101/101 OK`). Verified `rc2_regression_runner.py --self-test` → **`SELFTEST PASS`, `exit 0`** and `test_synthetic_qa.py` → **`15/15 OK`, `exit 0`**.

---

## 2. Discrepancy & Resolution Matrix (Muse vs Antigravity)

| ID | Topic | Muse Independent Finding (RC1 / RC2) | Antigravity / Astra Report & Action | Current Status (`rc2.1-hotfix`) |
|---|---|---|---|---|
| **DISC-01** | **RC1 Harness v2 Failures (`HELLO-01`, `STATE-RECOVERY`, `STATE-RECOVERY-CORRUPT`)** | RC1 failed `3/35` Harness v2 cases (`2 FAIL`, `1 ERROR`). | Fixed in RC2 (`simulator_state.py` versioned export/restore + strict `STATE_CORRUPT` guard). Muse RC2 independently verified **`35/35 PASS`, `0 FAIL`, `0 ERROR`**. | **RESOLVED & INDEPENDENTLY VERIFIED (Muse RC2)** |
| **DISC-02** | **A16 Packaged Staging Reconciliation (CRLF vs LF & 5 Modified Files)** | Muse RC2 flagged `A16` as **`FAIL`** (`16/17` regressions); Muse RC2.1 Hotfix independently verified **`54/54` apply/verify/rollback PASS** & **`5/5` Authorized Patch Policy** (6th file `REJECTED`). | Fixed in RC2.1 & RC2.1 Final Hotfix: restored exact LF raw bytes (`54/54 PASS`, `crlf_hits=0`), added `CANDIDATE_APPLIED_MANIFEST.json`, and enforced independent 5-file allowlist via `AUTHORIZED_PATCH_POLICY.json` (`7/7 PASS`). | **RESOLVED & INDEPENDENTLY VERIFIED (Muse Hotfix `PASS OFFLINE`; Residual `H-4`)** |
| **DISC-03** | **B7 Multi-Process Lock & Lost-Update Split-Brain** | Muse RC2 rated `B7` as **`PARTIAL`**; Muse RC2.1 Hotfix independently verified **Linux B7 lock/CAS `PASS`** (rotation `LockLostError`, CAS `ConcurrentWriteError`, concurrent serialized); Windows `76 passed` recorded as candidate-supplied. | Fixed in RC2.1 Final Hotfix: `portable_lock.py` implements Win32 `GetFileInformationByHandle` + POSIX `fcntl.flock` + `assert_lock_and_digest()` CAS SHA-256 before `os.replace()` + quarantine (`0` unlink). Verified **`7/7 PASS`** on Windows & Linux. | **RESOLVED & INDEPENDENTLY VERIFIED (Linux + Windows; Residual `H-3`)** |
| **DISC-04** | **Readiness CSV `ID18` Column Count Drift** | Muse RC2 detected unquoted comma in `ID18` row; verified clean in Muse RC2.1 Hotfix (`17/17` regression `PASS`). | Fixed in RC2.1 (`test_rc21_minor_fixes.py` asserts all `19` rows have exact `10` columns). | **RESOLVED & INDEPENDENTLY VERIFIED (Muse Hotfix)** |
| **DISC-05** | **AF Box Ground-Truth Alignment & `SIM` Labeling** | Muse RC2 noted AF frame accuracy needed verification; verified in Muse RC2.1 Hotfix (`17/17` regression `PASS`). | Fixed in RC2.1 (`test_rc21_minor_fixes.py` verifies `<= 1 px` alignment at `(0.35, 0.42)` and `(0.65, 0.28)` with explicit `SIM` OSD label). | **RESOLVED & INDEPENDENTLY VERIFIED (Muse Hotfix)** |
| **DISC-06** | **Owner Sign-Off Isolated Validation (`GATE-02`)** | Muse RC2 flagged need for isolated unit tests; verified in Muse RC2.1 Hotfix (`20/20` Hotfix/Sign-off/A16 `PASS`). | Fixed in RC2.1 (`test_rc21_signoff_isolated.py`: `5/5` isolated cases + `1` real-repo `NO-GO` = `6/6 PASS`). | **RESOLVED & INDEPENDENTLY VERIFIED (Muse Hotfix)** |
| **DISC-07** | **Frozen Assets & CLEAR v6 Candidate Availability (`ID02`)** | Muse RC2/Hotfix audited clean standalone ZIP where 13 frozen assets were excluded (Option B) and CLEAR v6 sandbox assets were separate. | **Updated under William's Owner Authorization:** All 13 frozen assets (`03_SOURCE_CODE/frozen/`) + 238 deduplicated project color assets (`06_COLOR_ENGINE/color_assets/`), including all **32 verified CLEAR v6 candidate files** (`7` XMP + `3` `.cube` + `6` tools + `16` docs/logs/tables; `3` duplicate `.cube` skipped) from `HOANG_A7C_CLEAR_V6_ACR_READY.zip` (`1fdc153b30c7f8f382f7179c9b805271b80de04dab3bc5e97f4c30f1f2606168`) & `HOANG_A7C_CLEAR_V6_LAB.zip` (`9978a1794cb1bee16726c891fe39337cfdc171e5bb378a760f98b205adc3c0e4`), are now bundled under `OWNER_AUTHORIZED_PROJECT_DEV_ONLY_NO_REDISTRIBUTION`; `rc2_preflight.py` runs **`READY` (`exit 0`)** out of the box. **CLEAR v6 is a candidate only — it has NOT replaced golden `v5 / v5.1` (`COLOR DESIGN FREEZE: ACTIVE`)**; on the accepted Adobe framework `v6B_75 Amount 100` corresponds to `v6B Amount 75`, and first-time Lightroom import requires direct Profile Browser selection to bypass XMP inheritance issues. | **RESOLVED BY OWNER AUTHORIZATION (Real Engine + CLEAR v6 Candidate Ready)** |
| **DISC-08** | **Visual Evidence Scene Diversity & Real Body Hardware** | Muse RC2 & Hotfix confirmed all 11 screenshots come from a single indoor test scene and **`BODY VERIFIED = 0/18`**, **`REAL CAMERA = NO-GO`**. | Fully acknowledged without overclaiming: single-scene indoor evidence is explicitly disclosed in `07_LCD_INTERFACE/LCD_INTERFACE_SPEC.md`, and `BODY VERIFIED = 0/18`, `GATE-02 = NO-GO`, `REAL CAMERA DEPLOYMENT = NO-GO` remain strictly locked. | **AGREED / OPEN UNTIL M2–M6** |

---

## 3. Residual Low Defects Recorded by Muse (`H-1..H-4`, Non-Blocking for Handover)

| Residual ID | Severity | Muse Independent Finding (`01_MUSE_FINAL_ACCEPTANCE.md`) | Handover Disposition |
| :---: | :---: | :--- | :--- |
| **`H-1`** | Low | Commit provenance `UNVERIFIED` from standalone ZIP (no `.git`, HEAD `9e04ba93...` absent inside ZIP). | Preserved in `OWNER_PRIVATE/sony_a7c_full_git_history.bundle` & `15_MANIFEST/PACKAGED_PROVENANCE.json`. |
| **`H-2`** | Low | `rc2_preflight.py` / `08_DEPENDENCY_INVENTORY.json` had 3 stale distributable SHA-256s vs hotfix LF tree. | **Resolved** in `03_SOURCE_CODE/HOANG_A7C_DEC29_PRODUCT_RC21/08_DEPENDENCY_INVENTORY.json` & verified `rc2_preflight.py` → `READY` (`exit 0`). |
| **`H-3`** | Low | Narrow TOCTOU window between CAS/lock check and `os.replace()` under adversarial local writer. | Accepted for offline PC handover; tracked for `M1/M2` hardening. |
| **`H-4`** | Low | `AUTHORIZED_PATCH_POLICY.json` uses self-digest; external hash pin required at handover. | External SHA-256 pinned in `MANIFEST.sha256` & `15_MANIFEST/DEPENDENCY_INVENTORY.json`; enforced in `M0/M1`. |

## 4. Historical Provenance Rule
- **Never Retroactively Edit Historical Reports:** Keep Muse RC1 (`32/35`), Muse RC2 (`35/35`, `16/17`, `CONDITIONAL FAIL`), and Muse RC2.1 Hotfix (`PASS OFFLINE`, `35/35`, `17/17`, `H-1..H-4`) metrics intact verbatim.
