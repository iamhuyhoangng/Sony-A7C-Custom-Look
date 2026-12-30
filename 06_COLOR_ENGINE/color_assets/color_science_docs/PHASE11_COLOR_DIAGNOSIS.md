# Phase 11 Color Engine Diagnosis & Revision Report

> **Safety Status:** `FIRMWARE ENGINEERING: FROZEN` · `REAL CAMERA DEPLOYMENT: NO-GO`  
> **Scope:** Desktop offline color science & Adobe Camera Raw / Lightroom Classic Enhanced Profiles (`.xmp`) + Photoshop `33³` `.cube` LUTs.  
> **Honest Boundary:** Offline mathematical, binary, and real-scene pixel metrics verified below; live Lightroom Classic render & final candidate preference (`Subtle` / `Balanced` / `Signature`) remain **PENDING USER VERIFICATION**.

---

## 1. Root-Cause Separation (Issues A, B, and C)

| Issue | Observed Symptom | Verified Root Cause | Phase 11 Clean-Room Fix |
| :--- | :--- | :--- | :--- |
| **Issue A — Color-Wall Cliff & Clipping** | Pure blue shifted toward muddy cyan-teal, pure green washed to cyan-mint, and harsh-sun sky (`S07`) clipped `+266,900` (RAW) / `+58,334` (JPEG) `B=255` pixels (`HOANG_DIAGNOSTIC_TEST.xmp` proved ACR loaded the table properly; the color defect was inside the Phase 9 LUT math). | `tools/phase9_color_science.py:128-160` (`oklab_to_linear_srgb_gamut_safe`) held OKLab `L` fixed and binary-searched chroma straight into the sRGB wall -> `14.55%` of CLEAR 03 and `7.61%` of FL 02 nodes hit C0 cliffs (`7.79x` / `9.01x` step jumps, `dB/dB = -3.153` channel reversals). Combined with `dng_rgb_table` footer `gamut=0 (clip)`, wide-gamut pixels slammed directly onto those broken walls. | Replaced binary search in `tools/phase11_color_engine.py` with perceptual-opponent space (`_srgb_to_poklab`, constant bounded Jacobian, eliminating the `12.92x` linear-to-sRGB black-wall slope explosion) + broad rational chroma gates `C²/(C²+c0²)` + C2 one-sided hyperbolic gamut barrier `f(v,d) = v + (top-v)*tanh(d/(top-v))` + `gamut_mode=1 (extend)`. |
| **Issue B — RAW vs OOC JPEG Pipeline Gap** | Applying the same Phase 10 `.xmp` (with no `crs:CameraProfile`) on Sony ILCE-7C `.ARW` caused RAW to look flatter/duller than OOC JPEG. | Omitting `crs:CameraProfile` in ACR/Lightroom drops `Adobe Color` (`LookTable + 7-pt S-curve`) back to flat `Adobe Standard` (`hasToneCurve=False`). Decoding 10 real Sony ILCE-7C `.ARW` scenes via `rawpy` (`tools/phase11_raw_pipeline.py`) measured `linear_neutral` vs paired OOC JPEG at `mean ΔE00 = 7.436`, `ΔC* = -4.772` (while `camera_portrait` / `camera_standard` / `adobe_color` base simulations reduced chroma deficit and eliminated linear highlight clips). | Separated 12 dual-pipeline profiles under `HOANG_CREATIVE_LOOKS/Phase11_Candidates/`: **6 RAW** (`crs:CameraModelRestriction="Sony ILCE-7C"`, `crs:SupportsSceneReferred="True"`, `crs:SupportsOutputReferred="False"`, `crs:SupportsMonochrome="False"`, referencing Lightroom's installed `Camera Portrait` for CLEAR 04 & `Camera Standard` for FL-Inspired 03 with zero proprietary binary copying) vs **6 JPEG** (`SupportsSceneReferred="False"`, `SupportsOutputReferred="True"`, `SupportsMonochrome="True"`, no `CameraProfile`), both `gamut=1 (extend)`. |
| **Issue C — Hardware-Throttled Subtlety** | Phase 9 CLEAR 03 & FL 02 looked nearly invisible (`CLEAR 03` `mean ΔE00 = 1.64 / 1.76`, contrast actually `-0.89 / -0.72` flatter; `FL 02` sky chroma barely moved). | Phase 9 throttled tonal dynamics and locked the neutral axis to satisfy BIONZ X `5x9x9` RefAdr hardware fitting limits (`<= 0.75 ΔE00`), preventing real Lightroom Creative Profile character (`neutral_max_shift = 0.046–0.099`, `mean_abs_rgb = 0.027–0.062`). | Decoupled desktop color engine completely from BIONZ X RefAdr; delivered 3 calibrated intensity candidates (`Subtle`, `Balanced`, `Signature`) per look for direct user selection. |

---

## 2. Smoothness & Artifact Proof (Phase 9 vs Phase 11)

Audited across all `33³ = 35,937` `.cube` nodes and `32³ = 32,768` XMP `dng_rgb_table` nodes:

| LUT / Candidate | 33³ `min(dR,dG,dB)` | 33³ `max_step` | 32³ XMP `min_d` / `max_step` | Pure Green `(0,1,0)` | Pure Blue `(0,0,1)` | `S07` `B=255` Clips (RAW / JPEG) | Gate |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| *Old Ph9 CLEAR 03* | `-3.1532` | `7.791x` | — | `[0.092, 1.000, 0.303]` | `[0.000, 0.275, 0.838]` | `266,900` / `58,334` | **FAIL** |
| *Old Ph9 FL 02* | `-2.8513` | `9.010x` | — | `[0.203, 0.989, 0.342]` | `[0.000, 0.264, 0.718]` | `70,297` / `0` | **FAIL** |
| `CLEAR 04 Subtle` | `+0.0086` | `1.417x` | `+0.0169` / `1.414x` | `[0.000, 0.981, 0.038]` | `[0.002, 0.002, 0.981]` | **`0` / `0`** | **PASS** |
| `CLEAR 04 Balanced` | `+0.0001` | `1.724x` | `+0.0011` / `1.709x` | `[0.000, 0.981, 0.060]` | `[0.003, 0.003, 0.981]` | **`0` / `0`** | **PASS** |
| `CLEAR 04 Signature` | `+0.0000` | `2.060x` | `+0.0001` / `2.048x` | `[0.000, 0.981, 0.083]` | `[0.004, 0.004, 0.981]` | **`0` / `0`** | **PASS** |
| `FL-Inspired 03 Subtle` | `+0.0280` | `1.614x` | `+0.0402` / `1.604x` | `[0.000, 0.979, 0.067]` | `[0.000, 0.003, 0.975]` | **`0` / `0`** | **PASS** |
| `FL-Inspired 03 Balanced` | `+0.0024` | `1.949x` | `+0.0064` / `1.931x` | `[0.000, 0.976, 0.102]` | `[0.000, 0.005, 0.969]` | **`0` / `0`** | **PASS** |
| `FL-Inspired 03 Signature` | `+0.0005` | `2.185x` | `+0.0025` / `2.163x` | `[0.000, 0.974, 0.123]` | `[0.000, 0.006, 0.965]` | **`0` / `0`** | **PASS** |

---

## 3. Tetrahedral Resampling Accuracy (`33³ -> 32³` on `25³ = 15,625` RGB Lattice)

| Candidate LUT (`33³ -> 32³ XMP`) | `mean ΔE00` | `P95 ΔE00` | `max ΔE00` | `max_abs_rgb` | Bound (`mean<0.05`, `max<0.5`) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `HOANG_CLEAR_study_04_Subtle_sRGB_33.cube` | `0.01524` | `0.04284` | `0.12001` | `0.002502` | **PASS** |
| `HOANG_CLEAR_study_04_Balanced_sRGB_33.cube` | `0.02279` | `0.06416` | `0.16256` | `0.003490` | **PASS** |
| `HOANG_CLEAR_study_04_Signature_sRGB_33.cube` | `0.02989` | `0.08514` | `0.23299` | `0.004313` | **PASS** |
| `HOANG_FL_inspired_study_03_Subtle_sRGB_33.cube` | `0.01554` | `0.04661` | `0.15768` | `0.002343` | **PASS** |
| `HOANG_FL_inspired_study_03_Balanced_sRGB_33.cube` | `0.02417` | `0.07266` | `0.24137` | `0.003919` | **PASS** |
| `HOANG_FL_inspired_study_03_Signature_sRGB_33.cube` | `0.02968` | `0.08936` | `0.29732` | `0.004854` | **PASS** |

---

## 4. 10-Scene Real Sony ILCE-7C Aggregate Shifts (`S01..S10`, RAW & OOC JPEG)

- **CLEAR 04 (`mean ΔE00` RAW / JPEG | `ΔContrast` RAW / JPEG | `skin dL` RAW / JPEG | `S04 sky dC%` RAW / JPEG):**
  - *Old Ph9 CLEAR 03:* `1.64 / 1.76` | `-0.89 / -0.72` | `+0.014 / +0.015` | `+7.3% / +6.8%`
  - **Subtle:** `2.65 / 2.84` | `+0.26 / +0.88` | `+0.028 / +0.029` | `+7.8% / +7.9%`
  - **Balanced:** `4.02 / 4.33` | `+0.42 / +1.33` | `+0.044 / +0.045` | `+11.5% / +11.8%`
  - **Signature:** `5.37 / 5.81` | `+0.54 / +1.74` | `+0.059 / +0.061` | `+14.6% / +14.9%`
- **FL-Inspired 03 (`mean ΔE00` RAW / JPEG | `ΔContrast` RAW / JPEG | `foliage dL` RAW / JPEG | `S04 sky dC%` RAW / JPEG):**
  - *Old Ph9 FL 02:* `1.74 / 1.92` | `+2.21 / +2.54` | `-0.017 / -0.021` | `+4.6% / +4.3%`
  - **Subtle:** `3.22 / 3.36` | `+1.36 / +1.32` | `-0.032 / -0.034` | `+8.2% / +8.9%`
  - **Balanced:** `4.91 / 5.12` | `+2.08 / +1.97` | `-0.049 / -0.050` | `+12.4% / +13.0%`
  - **Signature:** `5.95 / 6.20` | `+2.49 / +2.35` | `-0.059 / -0.060` | `+14.8% / +15.3%`

---

## 5. Section 8 — Separated Acceptance Criteria

| Dimension | Status | Evidence / Notes |
| :--- | :--- | :--- |
| **1. Technical correctness** | **PASS (Offline)** | `0` channel reversals (`min_d >= 0.0`), `max_step <= 2.185x`, `33³ -> 32³` `mean ΔE00 <= 0.030`, non-diagonal 3×3 affine tetrahedral exactness `< 1e-12`, all unit tests & `verify_inventory.py` exit `0`. |
| **2. Adobe render compatibility** | **SCHEMA/BINARY PASS · LIVE RENDER PENDING USER VERIFICATION** | All 12 `.xmp` match `dng_rgb_table` (`size=32`, `primaries=0`, `gamma=1`, `gamut=1 [extend]`, MD5/Z85/zlib verified, 12 unique UUIDs, RAW `CameraProfile` + `SupportsOutputReferred=False`). Actual Lightroom Classic / ACR render must be confirmed by the user on host. |
| **3. Visual impact** | **PASS (Offline 10-Scene Eval)** | Unmistakable progression across `Subtle` -> `Balanced` -> `Signature` (`ΔE00 = 2.65–6.20`, positive contrast on CLEAR 04, deep pine/cobalt film character on FL-Inspired 03). |
| **4. Skin tone quality** | **PASS (Offline 1:1 Crops)** | Verified on `S01`, `S02`, `S06`, `S08`, `S09` 1:1 crops: bright rosy-clean luminous skin on CLEAR 04, warm-authentic protected skin on FL-Inspired 03, zero banding or blotchy transitions. |
| **5. Color consistency (RAW vs JPEG)** | **PASS (Offline Pipeline Parity)** | Consistent look intent across both RAW-developed (`rawpy` + clean-room `Camera Portrait` / `Camera Standard`) and paired OOC JPEG pipelines with `0` `S07` `B=255` clips and `0` added black crush. |
| **6. User preference** | **PENDING USER VERIFICATION** | User selects preferred tier (`Subtle` / `Balanced` / `Signature`) per look via `work/REVIEW_PHASE11/index.html` and live Lightroom Classic test before promoting 1 final CLEAR 04 + 1 final FL-Inspired 03. |
