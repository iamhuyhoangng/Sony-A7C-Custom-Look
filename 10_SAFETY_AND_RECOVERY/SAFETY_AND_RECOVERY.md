# Safety, Governance & Recovery Guide (`10_SAFETY_AND_RECOVERY/`)

> **GOVERNANCE LOCKS (ACTIVE — NON-NEGOTIABLE):**
> - `COLOR DESIGN FREEZE: ACTIVE`
> - `FIRMWARE ENGINEERING: FROZEN`
> - `REAL CAMERA DEPLOYMENT: NO-GO`
> - `isp_sync_gate = 0`
> - `BODY VERIFIED = 0/18`
> - `GATE-02 = NO-GO`
> - `YICHEN = HIBERNATED`

---

## 1. Governance Locks & Enforcement Rules

| Lock | Meaning | Enforcement Mechanism | Unlock Condition |
|---|---|---|---|
| **Color Design Freeze** | `app/core.py`, `tools/hoang_dual_look_engine.py`, and all 13 frozen color assets (`FREEZE_SHA256SUMS.txt`) are strictly read-only. | `rc2_preflight.py` verifies `13/13` raw LF SHA-256 hashes when `--frozen-dir` is supplied; `app_core_s8_adapter.py` enforces read-only provenance. | Explicit written authorization from William. |
| **Firmware Engineering Frozen** | Zero camera firmware patching, kernel modules, USB/MTP deployers, or ISP RAM hooks may be written or executed. | Exclusion ledger in `08_RESEARCH_AND_OSS/PERMISSION_STATUS.md`; no deployer code in `03_SOURCE_CODE/`. | Completion of `M3` + `M4` and explicit written approval from William. |
| **Real Camera Deployment: NO-GO** | Software is an **offline PC simulator & S8 safety framework only**. Never flash, sideload, or attach to a live Sony A7C camera. | `BODY VERIFIED = 0/18`, `isp_sync_gate = 0`, `GATE-02 = NO-GO` hardcoded in `intake_gate02_runner.py` and UI Screen `08`. | Dedicated test body (`M5`) + full `M3–M4` recovery appraisal + William's signed approval. |
| **Option B Delivery Gate** | Zero private assets bundled in external handover ZIP. | `rc2_preflight.py` fails closed with exit code `2` (`BLOCKED`, zero traceback) when `--frozen-dir` is absent. | Supply private assets locally via `--frozen-dir <path>` with William's approval. |
| **Yichen Hibernated** | Separate project track; zero cross-contamination allowed. | Zero Yichen files, references, or assets in handover package. | Out of scope for this handover. |

---

## 2. B7 Multi-Process Write Safety (`03_SOURCE_CODE/s8_integration/portable_lock.py`)

### Threat Model Closed in RC2.1 Final Hotfix
Prior to RC2.1 Hotfix, POSIX-only `fcntl.flock` left Windows multi-process writers exposed to split-brain lock replacement and lost updates between locked reads and `os.replace()`.

### Implemented Defense-in-Depth Protocol
1. **Symlink & Reparse Point Rejection:** Every lock acquisition and target hash check rejects symlinks/reparse points (`O_NOFOLLOW` + `_is_symlink_or_reparse()`) to prevent path redirection attacks.
2. **Cross-Platform Exclusive Lock + In-Process Registry:**
   - **Windows (Verified via `subprocess.Popen`):** `msvcrt.locking()` + thread-safe `_ACTIVE_LOCK_PATHS` registry preventing same-process descriptor re-entry.
   - **POSIX (Implemented; WSL/Linux runtime re-verification pending):** `fcntl.flock()`.
3. **OS File-Identity Verification (`verify_lock_held()`):**
   - **Windows:** Win32 `GetFileInformationByHandle` compares `(dwVolumeSerialNumber, nFileIndexHigh, nFileIndexLow)` of the open lock handle against the live path on disk.
   - **POSIX:** `os.fstat(fd)` vs `os.lstat(lock_path)` compares `(st_dev, st_ino)` regular-file identity.
   - If the lock file was unlinked or replaced by another process (split-brain), raises **`LockLostError`**.
4. **Pre-Commit Compare-And-Swap (`assert_lock_and_digest()`):**
   - Before every `os.replace()` in `ShotStore` (`set_protect`, `capture`, `delete`, `restore_from_trash`, `import_cube`, `rollback_cube`), `SafeExporter` (`_persist_index`, `set_protected`, `delete_exported`), and `integrated.py` (`_integrated_lock`, `_set_protect_both`, `_delete_both`):
     1. Re-verify lock handle ownership (`verify_lock_held()`).
     2. Re-compute target file SHA-256 on disk and compare against `expected_sha256` captured during the locked read.
   - If the target changed concurrently, raises **`ConcurrentWriteError`**.
5. **Fail-Closed Quarantine (Zero Unlink):**
   - On `LockLostError` or `ConcurrentWriteError`, the staging `.tmp` file is moved to `quarantine/` rather than deleted (`0` destructive `unlink`/`rmtree` calls on abort), preserving forensic evidence and leaving the target untouched.

**Verification Evidence:** `test_rc21_b7_multiprocess.py` + `test_rc21_hotfix_b7_integrated.py` — **7/7 PASS** on Windows 10/11 (`exit code = 0`).

---

## 3. A16 Packaging Integrity & Independent 5-File Patch Authorization

### Mechanism (`03_SOURCE_CODE/s8_integration/patch_authorization.py` & `applied_inventory.py`)
To prevent silent CRLF drift, rogue files, or a candidate manifest from self-authorizing unauthorized edits to the Golden 164 staging baseline:
1. **Golden 164 Baseline (`staging_164_manifest.json` / `MANIFEST.sha256`):** Locks raw LF byte hashes (`crlf_hits == 0`) for the 164-entry staging reference.
2. **Independent 5-File Allowlist (`AUTHORIZED_PATCH_POLICY.json`, `policy_sha256 = b6ab3a917d56dc663f571d2128a3f2d939fedf9c340e11b1dc0fa68f66410a48`):**
   Only these **5 exact relative paths** with their exact authorized LF SHA-256 hashes are permitted to differ from the Golden baseline:
   1. `capture_candidate.py` (`3cc165bf...`)
   2. `integrated.py` (`86e9d076...`)
   3. `shot_store.py` (`6a82dafe...`)
   4. `tests/test_critic_s0_patch2.py` (`8b0b24d3...`)
   5. `tests/test_staging_new.py` (`45e28415...`)
3. **Fail-Closed Rejection Cases (7/7 PASS in `test_rc21_hotfix_patch_auth.py`):**
   - Self-declared 6th modified file -> **REJECTED**
   - Authorized file hash tamper -> **REJECTED**
   - Policy SHA-256 tamper -> **REJECTED**
   - Duplicate or path-traversal entries -> **REJECTED**
   - CRLF line-ending drift, `.pyc` artifacts, symlinks, or rogue files -> **REJECTED**
4. **Target-Confined Rollback (`rollback_s8_staging.py`):** Restores/removes only manifest-tracked files inside the target directory while preserving externally modified or unknown files.

---

## 4. ID18 Offline App Recovery vs Camera Hardware Brick Recovery

> **CRITICAL DISTINCTION:**
> - **ID18 (Implemented & Verified Offline):** Recovers the **PC Simulator's JSON state** (`SimulatorStateMachine.export_state()` / `restore_state()`) and cleans app-scoped temporary files / quarantines orphan capture pairs in `SessionStorage`. If a state blob is truncated, malformed, fails SHA-256 checksum, or contains out-of-bounds parameters, `restore_state()` returns `STATE_CORRUPT` cleanly without crashing and falls back to clean `STOCK` defaults.
> - **Camera Hardware Brick Recovery (NOT IMPLEMENTED — BLOCKED / NO-GO):** Sony ILCE-7C FW 2.03 hardware/NVRAM/firmware unbrick procedures do **NOT** exist in this codebase. Never claim `ID18` provides camera hardware protection.

---

## 5. Step-by-Step Rollback Guide

### 5.1 Verified Checkpoint Rollback Chain (Newest -> Oldest)
Full Git history is archived privately in William's `OWNER_PRIVATE/sony_a7c_full_git_history.bundle`. On a repository cloned from that bundle, the verified annotated checkpoint chain is:

| Priority | Annotated Tag | Tag / Commit Ref | Description |
|---|---|---|---|
| **Current** | `checkpoint-dec29-rc2.1-hotfix` | `HEAD 9e04ba93` (`src e6f68dce`, tag `e8836a0`) | RC2.1 Final Hotfix (B7 Win32+CAS, A16 5-file policy, 76/76 worktree, 49/49 clean ZIP) |
| **Step -1** | `checkpoint-dec29-rc2.1` | `5c0f132` | RC2.1 pre-hotfix (fixed A16 CRLF, ID18 CSV, 5 sign-off tests, AF SIM) |
| **Step -2** | `checkpoint-dec29-rc2` | `478f229` | RC2 audited by Muse (35/35 Harness v2 PASS; A16 & B7 open) |
| **Step -3** | `checkpoint-dec29-rc1` | `d078782` | RC1 initial product candidate (audited by Muse; 14 defect groups extracted) |
| **Step -4** | `checkpoint-dec29-pre-rc1-7b5cafdf` | `7b5cafd` | Pre-RC1 milestone (WP03 ID03, WP04/WP07 64-row strip RAM opt, WP05 ID14/15) |
| **Step -5** | `checkpoint-dec29-pre-s8-ee8c1db` | `90796f4` | Pre-S8 integration baseline (clean boundary before S8 staging integration) |

### 5.2 Safe Rollback Procedure (Zero Destructive Force-Push)
1. **Verify current working tree is clean (never discard uncommitted evidence without backup):**
   ```powershell
   git status
   ```
2. **Create a safety backup branch before rolling back:**
   ```powershell
   git branch backup-before-rollback
   ```
3. **Check out the target checkpoint into a detached HEAD or new rollback branch (never rewrite history on shared branches):**
   ```powershell
   git checkout -b rollback-to-rc2.1 checkpoint-dec29-rc2.1
   ```
   *(Replace `checkpoint-dec29-rc2.1` with `checkpoint-dec29-rc2`, `checkpoint-dec29-rc1`, or `checkpoint-dec29-pre-s8-ee8c1db` as needed.)*
4. **If rolling back an applied S8 staging tree on disk (without Git):**
   Run the target-confined rollback helper from `03_SOURCE_CODE/`:
   ```powershell
   python -c "from s8_integration.rollback_s8_staging import rollback_staging; print(rollback_staging('<TARGET_DIR>'))"
   ```
5. **Re-verify integrity after rollback:**
   ```powershell
   python rc2_preflight.py
   pytest -q s8_integration/test_rc21_hotfix_patch_auth.py s8_integration/test_rc21_hotfix_b7_integrated.py s8_integration/test_rc2_s8_safety.py
   ```
   *(Adjust test list to match the test files present at the chosen historical tag.)*
