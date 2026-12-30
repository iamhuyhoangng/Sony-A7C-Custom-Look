# Build and Run Guide — Sony A7C Custom Look (Offline PC Simulator & S8 Integration)

> **GOVERNANCE LOCKS:** `COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0 | BODY VERIFIED = 0/18 | GATE-02 = NO-GO | YICHEN = HIBERNATED`

## 1. Environment Requirements (Clean Machine)
- **OS:** Windows 10/11 (primary verified platform for Win32 `GetFileInformationByHandle` lock tests and Tkinter LCD Simulator); POSIX supported for core Python logic (`fcntl` lock fallback).
- **Python:** `3.10+` (verified on `Python 3.12.10`).
- **Dependencies:** Install exact pinned versions from `requirements.lock.txt`:
  ```powershell
  python -m venv .venv
  .\.venv\Scripts\Activate.ps1
  pip install -r requirements.lock.txt
  ```
  Core packages: `numpy==2.5.4`, `Pillow==13.0.0`, `pytest==9.2.0`, `psutil==7.2.2`.

## 2. Option B Delivery Model (No Private Frozen Assets Bundled)
This shareable source tree follows **Option B**:
- Pure-Python runtime, S8 integration safety suite, manifests, and LCD simulator are self-contained.
- Proprietary frozen `.cube` / `.xmp` / simulation tables (`frozen/FREEZE_SHA256SUMS.txt`, 13 assets) are **intentionally excluded** and stored separately in `OWNER_PRIVATE/`.
- For functional smoke testing without private assets, generate deterministic synthetic fixtures:
  ```powershell
  python fixtures/generate_synthetic_fixtures.py
  ```
  *(Synthetic fixtures are for pipeline smoke testing ONLY and never claim proprietary color verification.)*

## 3. Preflight Verification
Run the standalone preflight check from inside `03_SOURCE_CODE/`:
```powershell
python rc2_preflight.py
```
- **Without `--frozen-dir`:** Expected honest fail-closed result (`BLOCKED` / exit code `2` for missing private frozen assets, zero traceback).
- **With owner-supplied `--frozen-dir <path>`:** Verifies `13/13` raw LF SHA-256 hashes against `FREEZE_SHA256SUMS.txt` and exits `0`.

## 4. Running Automated Tests (`pytest`)
From inside `03_SOURCE_CODE/`:

### Clean-ZIP / Standalone Suite (No Private Assets Required)
```powershell
pytest -q s8_integration/test_rc21_hotfix_b7_integrated.py `
          s8_integration/test_rc21_hotfix_patch_auth.py `
          s8_integration/test_rc21_b7_multiprocess.py `
          s8_integration/test_rc21_signoff_isolated.py `
          s8_integration/test_rc2_s8_safety.py `
          s8_integration/test_rc1_s8_reconciliation.py `
          04_LCD_SIMULATOR/test_rc21_minor_fixes.py
```
*(Note: `test_readiness_csv_rc21_all_19_rows_exact_10_columns` validates `HOANG_A7C_DEC29_PRODUCT_RC21/04_18_FEATURE_READINESS.csv` when run inside the full checkpoint bundle; all `45` S8 safety/B7/patch-auth/sign-off/reconciliation tests + `3` AF ground-truth tests run standalone directly inside `03_SOURCE_CODE/`.)*

### Full Simulator & Core Tests (When Frozen Assets Are Supplied Separately)
```powershell
pytest -q 04_LCD_SIMULATOR/test_dec29_product_core.py `
          04_LCD_SIMULATOR/test_rc1_ux_touch_recovery.py `
          04_LCD_SIMULATOR/test_rc2_safety_state_ux.py
```

## 5. Launching the A7C LCD Simulator (Offline PC GUI)
```powershell
python 04_LCD_SIMULATOR/a7c_lcd_simulator.py
```
- Opens the 640×480 simulated Sony A7C LCD interface (`Tkinter`).
- Load a synthetic JPEG (`fixtures/generated/synthetic_test_chart_1200x800.jpg`) or custom `.cube` LUT via the UI importer.
- All telemetry (`SD`, battery, exposure, simulated AF) is explicitly labeled `SIM` / `MONITOR-ONLY`.

## 6. Benchmarks & Stress Soak (Optional)
```powershell
python 04_LCD_SIMULATOR/benchmark_rc2_matrix.py --help
python 04_LCD_SIMULATOR/stress_soak_rc1.py --help
```
