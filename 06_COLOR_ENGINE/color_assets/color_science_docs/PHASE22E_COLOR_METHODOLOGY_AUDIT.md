# PHASE 22E — COLOR METHODOLOGY TECHNICAL AUDIT (P0-01 / P1)

> **Governance:** `COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0`
> **Evidence Tier:** `LEVEL B — OFFLINE SIMULATION CANDIDATE` *(no Level A Imaging Edge render, no Level C real-camera ILCE-7C FW 2.03 JPEG).*
> **Scope Constraint:** Read-only forensic audit + descriptive pixel checks on existing renders. **No new color optimization** was executed prior to fixing the ROI manifest.

---

## 1. P0-01 Impact Inventory — Faulty ROI Origin & Blast Radius

### 1.1 Exact Root Cause & Propagation Chain
- **Origin:** `08_PHASE22_NATIVE_MATCHING/muse/phase22c_manifest.json` locked unverified normalized ROI rectangles derived from 460 px downscaled presentation strips (`460x660` / `460x277`, Orientation 1) **without visual overlay verification**.
- **Verbatim Reuse:** Those exact 8-scene ROI dicts were copied byte-for-byte into:
  1. `08_PHASE22_NATIVE_MATCHING/phase22e/muse/phase22e_manifest.json` (`22c == 22e: True` for all 8/8 scenes)
  2. `08_PHASE22_NATIVE_MATCHING/phase22e/muse_22e3/phase22e3_manifest.json` (`22e == 22e3: True` for all 8/8 scenes)
- **Failure Pattern:** Not a single uniform flip or EXIF rotation bug — per-scene horizontal offsets vary arbitrarily (`S01`: `-0.12`, `S03`: `-0.25`, `S05`: `-0.24`, `S06`: `+0.23`), confirming manual/estimated box coordinates placed without rendered overlay inspection.

### 1.2 Verified Old `face_skin` Misplacements (on `renders_22e/S01..S08_stock_ooc.png`)
| Scene | Split | Old `face_skin` Box | Old Box Mean RGB | Actual Object Hit | V2 Verified `face_skin` Status / Box |
| --- | --- | --- | --- | --- | --- |
| `S01` | tuning | `[0.38, 0.25, 0.56, 0.44]` | `[113.2, 90.1, 83.0]` | Half pinecone, dark hair, fingers, half face | `[0.625, 0.348, 0.705, 0.394]` (`64x55px`, cheek) |
| `S02` | tuning | `[0.68, 0.40, 0.76, 0.50]` | `[49.4, 41.0, 38.7]` | **Black hair (back of head)** | **`INSUFFICIENT_DATA`** (~45px rim-lit side sliver) |
| `S03` | tuning | `[0.34, 0.42, 0.44, 0.52]` | `[219.7, 214.0, 219.2]` | **White dandelion umbrella prop** | `[0.672, 0.418, 0.725, 0.454]` (`43x43px`, cheek) |
| `S04` | holdout | `[0.62, 0.22, 0.72, 0.36]` | `[87.6, 68.8, 66.4]` | Mostly Girl 2 black hair & finger | `[0.415, 0.257, 0.484, 0.284]` (`55x32px`, Girl 1 cheek) |
| `S05` | tuning | `[0.25, 0.71, 0.30, 0.77]` | `[141.0, 150.3, 192.0]` | **Blue sky & white clouds** | **`INSUFFICIENT_DATA`** (~35-45px distant profile) |
| `S06` | tuning | `[0.66, 0.40, 0.80, 0.56]` | `[184.2, 144.6, 107.2]` | **Sunset sunflare & tree branches** (`34.3–36.6%` hi-clip!) | `[0.440, 0.430, 0.522, 0.492]` (`65x74px`, actual face) |
| `S07` | holdout | `[0.42, 0.42, 0.48, 0.58]` | `[132.9, 110.1, 105.6]` | Face edge + neck + dark hair + studio wall | `[0.418, 0.446, 0.460, 0.508]` (`51x50px`, cheek/jaw) |
| `S08` | holdout | `None` | — | Correctly absent (night landscape) | **`NOT_APPLICABLE`** (no human subject) |

Additional notable misplacements corrected in `ROI_MANIFEST_S01_S08_V2.json`: `S03 white_dress` (was dandelion handle + grass), `S05 white_dress` (was rocks), `S07 greenery_pine_forest` (`INSUFFICIENT_DATA`, was pink artificial flowers). Full proof overlays: `roi_overlays/S01_roi_overlay.png` .. `S08_roi_overlay.png`.

### 1.3 Affected vs Unaffected Artifacts
| Artifact / Metric | Status | Exact Reason |
| --- | :---: | --- |
| `native_recipe_optimizer.py` (22B), `recipes_candidate.json`, `PHASE22B_NATIVE_RECIPE_REPORT.md` | **`UNAFFECTED` by P0-01** *(hue-mask caveats remain)* | Uses OKLab pixel-hue masks (`_compute_region_masks()`, lines 570–582), NOT `phase22c_manifest.json` boxes. |
| `phase22e_matrix_search.py` (22E.1), `wb_style_matrix_tuning.csv`, `phase22e_candidates.json` | **`UNAFFECTED` by P0-01** *(hue-mask caveats remain)* | Imports `nro.load_scene_bundle()` / OKLab hue masks only; never reads Muse ROI manifests. |
| `phase22e3_gapfix_render.py` (22E.3), `renders_22e/`, `renders_22e3/` pixels | **`UNAFFECTED`** | Pixel renders depend only on `simulate_native_relative()` + MakerNote `0x2026`, not ROI boxes. |
| `muse/color_qa_metrics.csv`, `cross_scene_summary.csv`, `comparison_table.html`, `PHASE22C_QA_REPORT.md` | **`INVALIDATED` (regional metrics & rankings)** | Computed directly from faulty `phase22c_manifest.json` boxes (`full_frame` rows unaffected by ROI boxes). |
| `phase22e/muse/phase22e_color_qa_metrics.csv`, `phase22e_portrait_scores.csv`, `PHASE22E_INDEPENDENT_SCORING_REPORT.md` | **`INVALIDATED`** | All 7-weight scores (`52.60`, `52.56`, `56.97`, `57.55`, `44.82`, `45.16`, `61.96`, `59.23`), `SKIN_HUE_DRIFT` flags, and rankings used faulty boxes. |
| `phase22e/muse_22e3/PHASE22E3_GAPFIX_SCORING_REPORT.md` & `46.07` / `62.25` `fl_aux_m15` promotion | **`INVALIDATED`** | Reused faulty `phase22c_manifest.json` boxes identically. |
| `antigravity_field_kit_v2/` V2 recipe rationale citing old scores / `SKIN_HUE_DRIFT` | **`REQUIRES RE-SCORING`** | Must NOT cite invalidated 7-weight scores or `SKIN_HUE_DRIFT` until Muse re-runs scorer on `ROI_MANIFEST_S01_S08_V2.json`. |

### 1.4 Sanity Check — Real `face_skin` Hue Drift vs Old Faulty ROI
Direct measurement of `delta_h_deg_median` on the **5 verified `face_skin` scenes** (`S01, S03, S04, S06, S07`) exposes a severe direction reversal vs the old reports:
- **`FL 22E` (`fl_aux_m15`) vs Target FL:** `S01 +2.01°`, `S03 +0.15°`, `S04 +3.49°`, `S06 +2.08°`, `S07 -0.25°` (the old `+10.99°–11.99°` `SKIN_HUE_DRIFT` alarm was an artifact of **`S05` blue clouds / `S02` black hair**!).
- **`CLEAR 22E` (`clear_22e_c1`) vs Target CLEAR:** `S01 +9.89°`, `S03 +7.67°`, `S04 +11.11°`, `S06 +7.14°`, `S07 +5.96°` (worse than the old `5.61°` / `2.55°` mean; `Target CLEAR v5.1` pushes skin pinker at `20.7°–36.5°` vs native `30.0°–47.7°`).

---

## 2. FL Post-Hoc Selection & Hold-Out Contamination

**Stamp:** **`fl_aux_m15` = `POST-HOC CANDIDATE — HOLD-OUT CONTAMINATED FOR MODEL SELECTION`**

- **Timeline trace:**
  1. **Phase 22B (`recipes_candidate.json`):** Declared `FL` winner was `fl_22b` (`Clear -1/-1/-2 B2.5/M1.5 Lv5`), while `Light 0/+1/-2 B2.5/M1.5 Auto` (`fl_aux_22b`) was mentioned as a near-tie (`0.0039` gap) *after* viewing hold-out/sensitivity tables (explicitly flagged in `PHASE22C_QA_REPORT.md` §2).
  2. **Phase 22E.1 (`phase22e_candidates.json`, locked `2026-12-23T02:00:27+00:00`):** Exhaustive tuning-only search locked `fl_22e_c1` (`Light 0/0/-2 B2.5/M1.25 Auto`), **not** `fl_aux_m15`, and omitted `fl_aux` from `renders_22e/`.
  3. **Phase 22E.2 (`PHASE22E_INDEPENDENT_SCORING_REPORT.md`):** Scored both Tuning AND Hold-out (`S04/S07/S08`), exposing `SKIN_HUE_DRIFT` (`8.46°`) on `fl_22e_c1` and recording `FL Aux: MISSING_RENDER`.
  4. **Phase 22E.3 (`phase22e3_candidates.json`, locked `2026-12-23T02:38:47+00:00`):** Added `fl_aux_m15` (`Light 0/+1/-2 B2.5/M1.5 Auto`) and `fl_22e_c1_m15` explicitly to fix `MISSING_RENDER` and *"reduce `SKIN_HUE_DRIFT` while keeping DRO Auto"*, then promoted `fl_aux_m15` over `fl_22e_c1` using combined Tuning (`46.07`) and Hold-out (`62.25`) tables.
- **Consequence:** Although `phase22e3_gapfix_render.py` itself wrote `phase22e3_candidates.json` before rendering `S04/S07/S08`, the **hypothesis and human promotion** occurred *after* Hold-out `S04/S07/S08` had already been inspected in 22B/22E.2. Therefore **`S04/S07/S08` MUST NOT be reused as independent final proof for `fl_aux_m15`**. Fresh untouched Level C real-camera scenes are required.

---

## 3. Scoring Formula Dissection (`phase22e_portrait_scorer_v1_1.py`)

Read-only inspection of `08_PHASE22_NATIVE_MATCHING/phase22e/muse_22e3/phase22e_portrait_scorer_v1_1.py` (lines 22–207) and `PHASE22E_SCORING_AND_STABILITY_SPEC.md`:
- **Scale & Direction:** `0–100`, **higher = better** (exponential decay from error toward `0`).
- **Locked Weights (`sum = 100.0`):** `skin=35%` (`face_skin`), `consistency=20%` (mean non-`full_frame` ROI `ΔE00_median` per scene), `white_highlight=15%` (`white_dress`, `highlight`), `eyes_hair_shadow=10%` (`eyes_hair`, `shadow`), `foliage=10%` (`greenery_pine_forest`), `sky=5%` (`sky`), `atmosphere=5%` (`backlight`).
- **Normalization & Penalties:**
  - `component_error = sqrt((ΔL*/2.0)^2 + (ΔC*/3.0)^2 + (Δh°/6.0)^2)`
  - `row_error = 0.55*ΔE00_median + 0.25*ΔE00_p95 + 0.20*component_error`
  - `row_score = clip(100 * exp(-row_error / 4.0) - penalties, 0, 100)`
    - `white_highlight`: `-min(30, 2 * excess_hi_clip_pp)`
    - `eyes_hair_shadow`: `-min(30, 2 * excess_sh_clip_pp) - min(20, 20 * |ln(grad_ratio)|)`
    - `foliage`: if `ΔC* > 2.0`, `-min(15, 2 * (ΔC* - 2.0))`
    - `atmosphere`: `-min(15, 1.5 * |ΔL*|)`
  - Cross-scene aggregation (per component): `0.55*mean + 0.25*median + 0.20*min` (worst scene = `20%`).
  - `consistency`: `consistency_error = mean + 0.75*SD + 0.50*max(0, worst - mean)`; `100 * exp(-consistency_error / 4.0)`.
- **Missing-ROI Renormalization:** Absent components stay `MISSING_ROI` (not imputed); remaining weights renormalize to `100%`. On Hold-out (`atmosphere=5%` absent across `S04/S07/S08`), effective weights shift: `skin 35.0→36.84% (+1.84 pp)`, `consistency 20.0→21.05%`, `white_highlight 15.0→15.79%`, `eyes_hair_shadow 10.0→10.53%`, `foliage 10.0→10.53%`, `sky 5.0→5.26%`.
- **Origin of `8°` Skin Hue Threshold:** Hard-coded heuristic constant in `phase22e_portrait_scorer_v1_1.py:195` (`np.nanmean(np.abs(skin_dh)) > 8.0`) and `PHASE22E_SCORING_AND_STABILITY_SPEC.md` §7 — **not** derived from empirical observer JND/memory-color psychophysics or Sony BIONZ X tolerance data.
- **Why Cited Gaps Are NOT Statistically Meaningful:**
  - **Old `CLEAR` margin `0.0438` pts (`52.60` vs `52.56`):** Under single-weight `±10 pp` perturbation of the locked weights (keeping old scores fixed), **`7/14` perturbations flip the winner from `clear_22e_c1` to `clear_22b`**, and equal weights (`1/7` each) flip to `clear_22b` by **`-0.7433` pts**.
  - **Old `FL` gain `+0.91` pts (`46.07` vs `45.16`) & hold-out `62.25` vs `61.96` (`+0.29`):** Computed on contaminated ROIs (clouds/hair/dandelion/flare), `n=5` tuning / `n=3` hold-out Level B proxy renders with zero real-camera DSP variance. Neither `0.044` nor `0.91` exceeds ROI-placement or Level B simulator model error.

---

## 4. `S06` Shadow Clipping Reconciliation (`1.60%`, `7.18%`, `8.118%`, `0.920%`)

Direct verification against `muse/color_qa_harness.py:161-162`, `color_qa_harness_v2_1.py:167-168`, `phase22e_matrix_search.py:124`, and the actual PNGs corrects a factual misattribution in `PHASE22E_INDEPENDENT_SCORING_REPORT.md:13`:

| Number | Phase / Source | Variant (`S06`, `CLEAR`, `full_frame`) | Resolution | Clip Definition | Ref % |
| --- | --- | --- | --- | --- | ---: |
| **`1.60%`** (`1.599%`) | 22C `muse/color_qa_metrics.csv` | `baseline_william` | `460x660` Lanczos strip | **`min(R,G,B) <= 1`** | `0.279%` |
| **`7.18%`** (`7.184%`) | 22C `muse/color_qa_metrics.csv` | `clear_22b` (`Light 0/+3/-1 Lv4`) | `460x660` Lanczos strip | **`min(R,G,B) <= 1`** | `0.279%` |
| **`8.118%`** | 22E.2 `phase22e_color_qa_metrics.csv` | `clear_22b` (`Light 0/+3/-1 Lv4`) | `800x1200` lossless PNG | **`min(R,G,B) <= 1`** | `0.279%` |
| **`0.920%`** | 22E.2 `phase22e_color_qa_metrics.csv` | `clear_22e_c1` (`Light 0/+2/-2 Lv3`) | `800x1200` lossless PNG | **`min(R,G,B) <= 1`** | `0.279%` |
| *`0.000%`* | *22E.1 `phase22e_matrix_search.py`* | *All `S06` configs (optimizer log)* | *`900px` internal array* | ***`max(R,G,B) <= 1`*** | *`0.000%`* |

- **Factual Correction:** `7.184%` vs `8.118%` was **NOT** caused by `max<=1` vs `min<=1` — **both** Muse harnesses (`v1` in 22C and `v2.1` in 22E.2) use `min(R,G,B) <= 1`. The `+0.934 pp` shift comes from **resampling/resolution (`460x660` Lanczos strip vs `800x1200` lossless render)**. Antigravity's `phase22e_matrix_search.py` used `max(R,G,B) <= 1` and reported `0.000%` everywhere (`max<=1` is also `0.000%` on every `S06` 1200px PNG).
- **Rule:** **Never directly compare clipping percentages across different resolutions (`460px` vs `800x1200`) or different definitions (`min<=1` vs `max<=1`).** For reference on the same `800x1200` `min<=1` scale: `stock_ooc = 1.737%`, `baseline_william = 1.737%`, `clear_22e_c1_dro_lv2 = 1.625%`, `clear_22e_c1_dro_auto = 1.229%`, `fl_aux_m15 = 0.000%`.

---

## 5. `CLEAR 22E` vs `FL 22E` Actual Identity Analysis (8 Dimensions)

Comparing `CLEAR 22E` (`Light 0/+2/-2 B2.5/M1.5 DRO Lv3`, `renders_22e/*_clear_22e_c1.png`) vs `FL 22E` (`Light 0/+1/-2 B2.5/M1.5 DRO Auto`, `renders_22e3/*_fl_aux_m15.png`) directly on `800x1200` / `1200x800` pixels and verified V2 ROIs (`FL 22E minus CLEAR 22E`):

| # | Dimension | Empirical Measurement (`FL 22E − CLEAR 22E`) | Interpretation |
| --- | --- | --- | --- |
| 1 | **Skin tone** (`face_skin`, `n=5`) | `ΔE00_med=0.919`, `ΔL*=-0.614`, `ΔC*=-1.343`, **`Δh°=+0.06°`** (`C_ratio=0.955`) | Virtually identical hue; slightly darker & `-4.5%` less chroma. |
| 2 | **Foliage** (`greenery_pine_forest`, `n=7`) | `ΔE00_med=1.347`, `ΔL*=-0.919`, `ΔC*=-2.521`, `Δh°=+0.39°` (`C_ratio=0.925`) | Mildly muted greens (`-7.5%` chroma), zero hue shift. |
| 3 | **Sky** (`sky`, `n=4`) | `ΔE00_med=0.880`, `ΔL*=-0.701`, `ΔC*=-0.729`, `Δh°=-0.06°` (`C_ratio=0.938`) | Fails to replicate `Target FL` vs `Target CLEAR` sky rotation (`S05 Δh°=-7.83°`). |
| 4 | **Contrast** (full-frame `L*` SD, `n=8`) | `CLEAR` `13.50–32.31` vs `FL` `13.90–32.42` (`+0.11` to `+0.40 L*` SD) | Near-identical global contrast (`Contrast=0` in both). |
| 5 | **Shadow depth** (`shadow`, `n=8`) | `ΔE00_med=1.151`, `ΔL*=-1.167`, `grad=0.973`; `S06 shClip 0.920%→0.000%` | Driven by `DRO Lv3 → Auto` (scene-adaptive lift differs mainly on `S06`/`S08`). |
| 6 | **Highlight roll-off** (`highlight`, `n=8`) | `ΔE00_med=0.584`, `ΔL*=-0.297`, `S06 hiClip 12.531%→12.085%` | Almost indistinguishable (`<0.6 ΔE00`). |
| 7 | **Saturation** (full-frame, `n=8`) | `ΔC*=-0.813`, **`C_ratio=0.942` (`-5.8%`)** | Direct result of `Sat +2 → +1` single menu step. |
| 8 | **Color separation** (`skin`–`foliage` `Δab`) | `S01 31.10→29.47`, `S03 49.75→46.33`, `S04 31.59→29.80`, `S06 24.76→23.25` | Slight compression only (`-5%`); target LUTs differ starkly (`S03: 62.40 vs 42.12`). |

**Honest Verdict:** On full frame (`n=8`), **`FL 22E` vs `CLEAR 22E` averages just `ΔE00_med = 1.010` (`0.545`–`1.522`), `Δh° = +0.05°`** — **2.6× smaller** than the actual **`Target FL` vs `Target CLEAR`** separation (`ΔE00_med = 2.639`, `1.627`–`3.541`, including `S05` `-7.83°` sky hue rotation). **`FL 22E` does NOT possess a distinct hue/color-separation identity in Level B**; it behaves primarily as **`CLEAR 22E` minus 1 Saturation step (`-5.8%` chroma) and `DRO Lv3 → Auto` (`-0.86 L*`)**. Native `ILCE-7C` menu controls cannot manufacture separate `CLEAR` vs `FL` hue personalities without real-camera Level C verification.
