# Phase 19 — Adobe Camera Raw (ACR 19.0) Acceptance Report

- **Generated (UTC):** `2026-12-22T03:50:23.230092+00:00`
- **Status:** `PASS_WITH_SIDECAR_REQUIREMENT_NOTED`
- **Versions:** Photoshop `26.10.0` | ACR `19.0x2794` (64-bit) | Lightroom Classic `15.4.1 (202606201310-b9f148a4)` | ProcessVersion `15.4` | `4000×6000` | `sRGB IEC61966-2.1`
- **Governance:** `COLOR DESIGN FREEZE: ACTIVE` | `FIRMWARE ENGINEERING: FROZEN` | `REAL CAMERA DEPLOYMENT: NO-GO` | `isp_sync_gate = 0`

## 1. Profile Staging & ACR 19.0 Index Discovery

| Check | Result |
| :--- | :--- |
| `%APPDATA%\Adobe\CameraRaw\Settings\` | `18` XMPs (`1` `v5` + `1` `v5.1` + `1` `FL` + `11` `Khách` + `4` `khách`) |
| `ImportedSettings\` | `217` XMPs (unchanged) |
| Pre-existing `16/16` (`v5` + `15/15` `Khách`/`khách`) | SHA-256 **16/16 unchanged** |
| `HOANG` UUID uniqueness (across `18 + 217` XMPs) | **0 collisions** (`D55335C0...`, `7D7FBAEA...`, `B953DDD6...` unique; `48` pre-existing non-HOANG collisions untouched) |
| `FavoriteStyles.xmp` | SHA-256 unchanged (`8414c38c19ca6902...`) |
| `PROFILES_SHA256SUMS.txt` match | `v5.1`: `0eff7efe...` OK, `FL`: `c92c6078...` OK |
| ACR `Index_E496F02C066C18E2.dat` discovery | **6/6 tokens indexed** (all 3 names & UUIDs present after PS startup) |

## 2. Sidecar Resolution Finding (Critical Empirical Check)

| Sidecar Format Tested (Headless PS COM `SELECTEDIMAGE`) | Result |
| :--- | :--- |
| UUID-reference-only `<crs:Look>` (no `Parameters`, no `Table_` blob) | **Did NOT apply LUT** — `v5.1`, `FL`, `v5` fell back to `Camera Portrait` (`MAE=0.0000`, `max=0`); built-in `Adobe Color` fell back to `Adobe Standard` (`MAE=4.4635` vs LR) |
| `crs:Parameters` + `crs:RGBTable` hash (no `Table_` blob) | **Did NOT apply LUT** — `v5.1`, `FL`, `v5` fell back to `Camera Portrait` (`MAE=0.0000`, `max=0`) |
| LR-standard full sidecar (`crs:Look` + `crs:Parameters` + `crs:Table_<hash>` / `Adobe Color` `LookTable` + curve) | **PASS** — ACR 19.0 executed every profile with sub-JND parity (`meanΔE00 = 0.3911–0.4177`) vs LR 15.4.1 and honored `RGBTableAmount="0.75"` on `v5.1` |

> **Scope note:** Interactive ACR Profile Browser GUI clicking was not exercised in this headless COM run. Settings discovery is proven via `Index_E496F02C066C18E2.dat`, and full pixel execution is proven via LR-standard `.xmp` sidecars containing `crs:Table_<hash>` (identical to what LR Classic 15.4.1 itself writes when saving metadata).

## 3. ACR 19.0 vs Lightroom Classic 15.4.1 (`4000×6000`, `sRGB IEC61966-2.1`)

| Comparison | MAE (0–255) | Max | Mean ΔE00 | P95 ΔE00 | Pixels > 0 |
| :--- | ---: | ---: | ---: | ---: | ---: |
| S03 v5.1 ACR vs LR | 0.6968 | 8 | 0.4075 | 1.4017 | 64.61% |
| S06 v5.1 ACR vs LR | 0.6261 | 9 | 0.4143 | 1.5008 | 59.92% |
| S03 FL ACR vs LR | 0.6779 | 8 | 0.4142 | 1.4312 | 62.87% |
| S06 FL ACR vs LR | 0.6245 | 9 | 0.4177 | 1.5277 | 59.52% |
| S03 v5 compat ACR vs LR | 0.7027 | 9 | 0.4066 | 1.3982 | 65.09% |
| S03 Reset Adobe Color ACR vs LR | 0.6624 | 8 | 0.3911 | 1.4070 | 62.00% |
| S03 Camera Portrait ACR vs LR | 0.6834 | 8 | 0.4128 | 1.4177 | 63.59% |

*CIEDE2000 computed on stride-4 uniform grid (`1000×1500` px; Sharma 2005 pair #1 self-test = `2.0425`). Residual `MAE 0.62–0.70` matches the pure `Camera Portrait` baseline (`MAE 0.6834`, `meanΔE00 0.4128`).*

## 4. Internal ACR 19.0 Profile Distinctness (`S03`)

| Pair | MAE (0–255) | Max | Mean ΔE00 | P95 ΔE00 | Pixels > 0 |
| :--- | ---: | ---: | ---: | ---: | ---: |
| |v5.1 - Camera Portrait| | 6.7202 | 45 | 3.5792 | 9.5990 | 96.08% |
| |FL - Camera Portrait| | 5.9466 | 54 | 3.1202 | 6.8706 | 96.76% |
| |v5 - Camera Portrait| | 8.9152 | 57 | 4.5426 | 12.1317 | 97.61% |
| |v5 - v5.1| | 2.3663 | 20 | 1.1697 | 2.6312 | 85.97% |
| |Reset Adobe Color - v5.1| | 7.8114 | 63 | 4.8155 | 10.3075 | 99.97% |
| |Reset Adobe Color - Portrait| | 5.9174 | 43 | 2.8348 | 5.3292 | 99.96% |
| |v5.1 - FL| | 6.1189 | 47 | 3.3182 | 8.8108 | 97.27% |

## 5. Save/Reopen Parity & 16-bit TIFF (`S03`, `HOANG CLEAR v5.1`)

| Check | Result |
| :--- | :--- |
| ARW + `v5.1` sidecar reopen vs initial | `MAE = 0.0000`, `max = 0`, `meanΔE00 = 0.0000` |
| PSD (`acr_S03_v51_reopen.psd`) reopen vs initial | `MAE = 0.0000`, `max = 0`, `meanΔE00 = 0.0000` |
| `acr_S03_v51_16bit.tif` | `4000×6000`, `16/16/16` bps, uncompressed, `sRGB` ICC (`3144` B), `144042092` B |
| 16-bit unique tonal levels per channel | `R = 27,132`, `G = 26,731`, `B = 27,501` (all `> 256`) |

## 6. Integrity, Freeze, Git & Process Hygiene

| Check | Result |
| :--- | :--- |
| `ACR_S03_DSC00163.ARW` SHA-256 | `intact` (`0` bytes changed; `d8ffc434b9ecf024...`) |
| `ACR_S06_DSC04928.ARW` SHA-256 | `intact` (`0` bytes changed; `6086135db196f2ac...`) |
| `outputs/Sony-A7C-Custom-Look/frozen/FREEZE_SHA256SUMS.txt` | **13/13 intact** |
| Read-only `git diff --stat` / `--ignore-cr-at-eol --stat` | **0 content diffs** (CRLF stat-cache warnings only on 4 tracked files) |
| `Photoshop.exe` running after quit | **`0`** (clean exit, all docs closed `DONOTSAVECHANGES`) |
