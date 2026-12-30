# PHASE 17D — COLOR PIPELINE REPORT

- Generated (UTC): `2026-12-21T15:30:00Z`
- Executor: Agent B — Color Pipeline & Single Lightroom Classic Executor (`Lightroom Classic 15.4.1`)
- Safety State: `frozen/` **13/13** intact · `Lightroom Catalog.lrcat` unchanged · `Startup Preferences.agprefs` restored bit-exact · `15/15` personal presets untouched · `Photoshop` & `Muse` untouched · Temporary runner plugin removed.
- **Section IX — Adobe Camera Raw (ACR):** **`DEFERRED`** (`Photoshop PID 28560` holding unsaved `<UNRELATED_SESSION.psd>`, `Muse.Root PID 13488` actively busy on <UNRELATED_SESSION>).

---

## 1. Section IV — `HOANG CLEAR v5.1` Default Calibration

### Empirical Check of Adobe-Native Default Amount (`1,810` Shipping Looks + LR `15.4.1` Live Probes)
Scanning `1,810` shipping Adobe Look profiles revealed **no** `crs:DefaultAmount` or `crs:Amount` override, **but** found Adobe's own native attribute **`crs:RGBTableAmount`** in shipping Creative Profiles (e.g. `Modern 02.xmp` uses `0.75`; `Artistic` profiles use `0.25`/`0.5`).

Live Lightroom Classic `15.4.1` isolated tests on `S01`:
- `crs:Amount="0.75"` on profile XML -> ignored (`Look_Amount = 1`).
- `crs:DefaultAmount="0.75"` on profile XML -> ignored (`Look_Amount = 1`).
- **`crs:RGBTableAmount="0.75"`** (with original frozen `v5` binary table preserved intact, slider at `100%`) -> **bit-exact match to `v5 @ Amount 75%`**.

### Comparison Across All 8 Phase 17C Scenes (`S01–S08`) vs `v5 @ Amount 75%`

| Variant | `mean MAE` (u8) | `max MAE` (u8) | `mean ΔE00` | `mean P95 ΔE00` | `max ΔE00` | `S01 @ 133%` vs `v5 @ 100%` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Pre-baked `0.75` blend (`32³` re-encoded) | `0.1039` | `0.1202` | `0.0703` | `0.4927` | `4.3255` | `MAE 0.3970` / `ΔE00 0.3115` |
| **Adobe-native `crs:RGBTableAmount="0.75"`** *(selected)* | **`0.0000`** | **`0.0000`** | **`0.0000`** | **`0.0000`** | **`0.0000`** | **`MAE 0.0000` / `ΔE00 0.0000`** |

- **`v5.1` (`HOANG CLEAR v5.1`, Group `HOANG Creative Look`, brand-new UUID)** `Amount` sweep on `S01`:
  - `0%` vs `Camera Portrait`: `MAE = 0.0000`, `ΔE00 = 0.0000`
  - `100%` vs `v5 @ 75%`: `MAE = 0.0000`, `ΔE00 = 0.0000`
  - `133%` (and `133.33%` rounded by LR to `1.33`) vs `v5 @ 100%`: `MAE = 0.0000`, `ΔE00 = 0.0000`
  - `200%`: smooth extension (`MAE = 5.5919` vs `v5 @ 75%`, `3.8023` vs `v5 @ 100%`), zero breakage.
- **Workflow & Portability Checks (PASS):**
  - Copy/Paste (`S01 -> S03`), Batch Sync (`S03 -> S04, S05`), Reset to `Adobe Color` (`Look_UUID = None`), Catalog Reopen Persistence (`MAE = 0.0000`).
  - Final `v5.1` (`crs:RGBTableAmount="0.75"`) `Save Metadata to File`: wrote `232,364 B` sidecar XMP preserving UUID, `RGBTableAmount="0.75"`, and embedded binary table. Fresh `catalog:addPhoto()` reimport reproduced **`MAE = 0.0000`, `max = 0`, `100.0%` identical pixels** vs `P17C v5 @ 75%` (`S03`).
- **Backward Compatibility for Existing `v5` Catalog Photos:**
  - `v5` profile file and UUID untouched (`SHA-256` identical).
  - Read-only SQLite check identified **4 catalog photos** referencing `v5` (`DSC09705.ARW` at `1.04`, `DSC00341.ARW`, `DSC00788.ARW`, `DSC00412.ARW` at `1.00`) without embedded binary tables in the SQLite text blob.
  - On this machine (even with `v5` temporarily moved aside during Launch 2), `WF_V5_REF` still exported **`MAE = 0.0000`** via local Adobe index/cache. However, for strict safety on new PCs or rebuilt caches, `INSTALL_PROFILES.ps1` keeps `v5` in place by default (archiving only via opt-in `-ArchiveV5`).

---

## 2. Section V — JPEG Engine Color Target Sync (vs `CLEAR RAW v5 @ Amount 75%`)

Inputs: Phase 17C OOC JPEGs (`S01–S08`), processed with the frozen `HOANG CLEAR v5 Commercial` JPEG LUT via `tools/hoang_dual_look_engine.py`, aligned onto RAW geometry using Phase 17C's exact 4-parameter radial lens registration before measurement. **Zero** auto-brightness, **zero** auto-contrast, **zero** color normalization.

### Aggregate Across All 8 Scenes & All Clean ROIs

| JPEG Intensity | Full 8-Scene `ΔE00` | Full `ΔE00_ch_eqL` | Full `\|ΔL*\|` | Skin (`12` ROIs) `ΔE00` / `eqL` | White Dress (`5` ROIs) `ΔE00` | Foliage (`5` ROIs) `ΔE00` | Sky/Cloud/Night (`3` ROIs) `ΔE00` | Composite `ΔE00` |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`75%`** *(winner)* | **`4.094`** | **`2.424`** | **`3.535`** | **`4.745` / `3.477`** | **`3.317`** | **`4.673`** | **`2.506`** | **`4.072`** |
| `85%` | `4.372` | `2.449` | `3.947` | `5.176` / `3.623` | `3.463` | `5.172` | `2.869` | `4.407` |
| `90%` | `4.540` | `2.485` | `4.170` | `5.419` / `3.704` | `3.564` | `5.462` | `3.076` | `4.603` |
| `100%` | `4.903` | `2.579` | `4.637` | `5.941` / `3.885` | `3.755` | `6.089` | `3.533` | `5.024` |

*(Unanimous winner across all 4 composite/category metrics and every single scene `S01–S08` = **`75%`** / `strength = 0.75`. Note: JSON key `white_dress_4rois` contains all `5` white dress ROIs: `S03` sleeve/skirt/bodice + `S07` lit/shaded.)*

### All 12 Skin ROIs Explicitly Reported (`JPEG @ 75%` vs `RAW v5 @ 75%`)

| Skin ROI | `n` | `ΔL*` (JPEG−RAW) | `ΔC*` | `Δh_ab°` | `ΔoH°` | `ΔE00` | `ΔE00_ch_eqL` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `S01.skin_forehead_clean` | `83,750` | `+1.92` | `-5.66` | `-4.1` | `-3.5` | `4.083` | `3.479` |
| `S01.skin_cheek_right_clean` | `43,435` | `+1.96` | `-5.11` | `-4.2` | `-3.5` | `3.628` | `2.934` |
| `S01.skin_cheek_left_clean` | `33,839` | `+0.48` | `-3.77` | `-3.2` | `-2.7` | `2.567` | `2.337` |
| `S02.skin_chin_jaw_clean` | `5,472` | `+0.04` | `-1.52` | `-3.4` | `-2.9` | `1.507` | `1.431` |
| `S03.skin_cheek_right_clean` | `24,087` | `+7.81` | `-6.48` | `-3.3` | `-2.7` | `7.800` | `3.744` |
| `S03.skin_cheek_left_clean` | `5,152` | `+8.64` | `-5.61` | `-2.8` | `-2.3` | `8.424` | `3.074` |
| `S04.skin_left_girl_cheek` | `21,171` | `+0.14` | `-6.47` | `-8.3` | `-7.8` | `4.467` | `4.328` |
| `S04.skin_right_girl_forehead` | `20,646` | `+0.98` | `-5.95` | `-8.2` | `-7.3` | `4.423` | `4.035` |
| `S04.skin_right_girl_cheek` | `12,763` | `+0.30` | `-5.56` | `-7.3` | `-6.7` | `3.841` | `3.697` |
| `S06.skin_cheek_backlit_clean` | `10,405` | `+2.92` | `-6.98` | `-7.2` | `-6.4` | `5.916` | `5.079` |
| `S07.skin_cheek_profile_clean` | `8,280` | `+4.30` | `-4.91` | `-5.4` | `-4.6` | `4.845` | `3.531` |
| `S07.skin_jaw_clean` | `9,600` | `+4.74` | `-5.79` | `-5.7` | `-5.2` | `5.442` | `4.050` |

### Highlight Clipping Separation (Unmasked Full Box vs Clean Non-Clipped Sub-ROI)

| Highlight ROI (`S06`, `@ 75%`) | Clean Masked Clip (`src` / `tgt`) | Full Unmasked Box Clip (`src` / `tgt`) | Unmasked `R/G/B` Clip (`src`) |
| :--- | :---: | :---: | :---: |
| `highlight_sunstar_core_clip_probe` | `82.20%` / `81.20%` | `82.20%` / `81.20%` | `82.18% / 82.15% / 80.28%` |
| `highlight_halo_unclipped` | `13.68%` / `7.63%` | `52.37%` / `51.62%` | `52.33% / 52.28% / 49.89%` |
| `sky_upper_highlight_clean` | `18.11%` / `0.09%` | `18.59%` / `0.70%` | `17.35% / 18.26% / 18.31%` |

*(No zero-clipping claim is ever drawn from a clip-excluded mask; both metrics are reported separately. Scientific note: Sony `DRO=Auto` lifts OOC JPEG luminance relative to ACR `Shadows=0`, which is why `S03` shaded skin shows `+7.81..+8.64 ΔL*` while chroma-separated `ΔE00_ch_eqL` remains `3.07–3.74`.)*

---

## 3. Section VI — `HOANG FL-inspired Soft Film` Completion

- **Asset inventory:** saved to `work/PHASE17D_COLOR_PIPELINE/fl_asset_inventory.json`.
- **Profile built directly from frozen Phase 14 cube** (zero color redesign, NOT branded as official Sony FL): `HOANG_FL_v5_SoftFilm_RAW.xmp`, Display Name `HOANG FL-inspired Soft Film`, Group `HOANG Creative Look`, `Camera Portrait` base, `Amount 0–200%`, brand-new UUID.
- **Note for Agent C / Phase 18 app:** `tools/hoang_dual_look_engine.py` still flags `fl_v5.supports_raw_xmp = False` (not modified here due to strict write-scope isolation).
- **Lightroom Classic `15.4.1` 8-scene verification (`@ 100%` vs `Camera Portrait`):**
  - Distinct real LUT output across all 8/8 scenes (`ΔE00 vs Camera Portrait`: `1.560` to `6.911`; `MAE vs v5.1`: `1.866` to `6.788`).
  - Bright, clean skin across all `12` skin ROIs (`ΔL* = +2.25..+3.76`, `0.00%` clip on 11/12 ROIs; `S01` left cheek unmasked clip lowered `0.41% -> 0.23%`).
  - Signature cyan-aqua sky (`S05.sky_blue_clean`: `ΔL* = +3.73, Δa* = -9.46, Δb* = -4.82`, `0.00%` clip), calm olive-sage foliage, clean white dress.
  - `S06` unmasked sunstar core clipping reduced `97.80% -> 78.64%`; black crush `0.000%` on 5/8 scenes (max `0.0052%` on `S01`).
  - `S01` Amount sweep `0/50/75/100/200%` smooth and monotonic (`ΔE00 = 0.00 -> 1.54 -> 2.14 -> 2.75 -> 5.22`).
  - Copy/Paste (`S02`), `Save Metadata to File` (`227,584 B` sidecar with full embedded binary table after dirty toggle), and Reopen Persistence (`MAE = 0.0000`) all passed.

---

## 4. Section IX — Adobe Camera Raw (ACR)

- **Status:** **`DEFERRED`** (`work/PHASE17D_COLOR_PIPELINE/acr_status_17d.json`).
- Live evidence: `Photoshop` active with unsaved `<UNRELATED_SESSION.psd>` and `Muse.Root` active on <UNRELATED_SESSION>; zero interaction performed.
