# Test, Benchmark & Independent Acceptance Summary (`09_TEST_AND_ACCEPTANCE/`)

> **GOVERNANCE LOCKS:** `COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0 | BODY VERIFIED = 0/18 | GATE-02 = NO-GO | YICHEN = HIBERNATED`

## 1. Official Checkpoint Test Matrix (`checkpoint-dec29-rc2.1-hotfix`)
- **Doc HEAD:** `9e04ba939d95e088ecb92b30b2c2e1f4f41affa8`
- **Source Commit:** `e6f68dce2fab56e1c2a97ead294fe8a4e5070f6e`
- **Delivered Archive:** `HOANG_A7C_RC21_HOTFIX_FINAL.zip` (`4,133,794` bytes, `126` entries, SHA-256 `e80ef33386600bc21aece8aed89639adbad40c2045098c0b58f70ca98600d4ee`)
- **Verification Platform:** Windows 10/11 PC (`Python 3.12.10`, `pytest 9.2.0`); WSL/Linux runtime unavailable during Hotfix verification.

| Verification Suite | Scope / Target | Result | Exit Code | Notes |
|---|---|---|---|---|
| **RC2.1 Hotfix Full Worktree Regression** | 11 test modules (with frozen assets in worktree) | **76 / 76 PASS** | `0` | `hotfix_full_regression.txt` |
| **Clean-ZIP Standalone Verification** | Unpacked `HOANG_A7C_RC21_HOTFIX_FINAL.zip` (Option B, zero frozen assets) | **49 / 49 PASS** | `0` | `125/125` manifest OK, `90/90` source bytes identical, `0` CRLF |
| **A16 Packaged Staging Reconciliation** | `s8_integration/staging_integrated/` vs Golden 164 + Candidate Manifest | **54 / 54 PASS** | `0` | Exact LF raw bytes (`crlf_hits=0`), apply/verify/rollback verified |
| **B7 Multi-Process Lock & Integrated Write** | `test_rc21_b7_multiprocess.py` + `test_rc21_hotfix_b7_integrated.py` | **7 / 7 PASS** | `0` | Real `subprocess.Popen` on Windows; Win32 `GetFileInformationByHandle` + CAS SHA-256 prevents split-brain & lost updates |
| **Independent 5-File Patch Authorization** | `test_rc21_hotfix_patch_auth.py` (`AUTHORIZED_PATCH_POLICY.json`) | **7 / 7 PASS** | `0` | All 6 negative tamper/6th-file/hash/duplicate cases REJECTED; valid 5-file tree PASS |
| **Owner Sign-off Isolated Validation** | `test_rc21_signoff_isolated.py` | **5 / 5 isolated + 1 NO-GO = 6 / 6 PASS** | `0` | Tests checkpoint, scope, manifest SHA-256, missing field, malformed format, and real repo `NO-GO` |
| **Muse RC2 Independent Acceptance** | Audited `HOANG_A7C_DEC29_PRODUCT_RC2_AUDIT.zip` (`work/muse_rc2_acceptance/`) | **35 / 35 Harness v2 PASS** | `0` | `16/17` RC1 regressions PASS (`A16` failed in RC2 -> fixed in RC2.1 Hotfix); `GATE-02 = NO-GO`; `BODY VERIFIED = 0/18` |

## 2. Included Sanitized Telemetry & Benchmark CSVs
All absolute personal paths (`C:\Users\<USER>\...`) have been sanitized to `<REPO_ROOT>`:
1. `rc2_benchmark_14stages.csv` — 14-stage pipeline timing breakdown (read, decode, resize, LUT, tone, encode, playback cold/cached, OSD/UI).
2. `rc2_benchmark_matrix.csv` — Multi-configuration matrix across looks, grids (`17/32/33/65`), and resolutions.
3. `rc2_ram_worker_comparison.csv` — Strip-parallel worker count vs Peak Working Set / RSS telemetry.
4. `rc1_stress_soak_ram_log.csv` — Extended soak memory stability log (starts `~37.5 MB`, sustains `~145–152 MB`, releases to `~50 MB` post-GC).

## 3. Open Gates & Non-Claims
- **Independent QA Re-Verification of RC2.1 Final Hotfix:** Pending (Muse verified RC2; RC2.1 + Hotfix closures are verified by Astra on Windows PC and ready for independent QA).
- **WSL/Linux Locking Verification:** Unverified in Hotfix cycle (POSIX `fcntl` path implemented; Windows `GetFileInformationByHandle` verified via real multi-process OS tests).
- **Real Sony A7C Body Verification:** `0 / 18` features verified on physical camera hardware; `isp_sync_gate = 0`; `GATE-02 = NO-GO`.
