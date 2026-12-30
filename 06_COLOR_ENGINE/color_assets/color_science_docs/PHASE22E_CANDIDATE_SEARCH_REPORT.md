# Phase 22E — Branch 3: 10-Point WB Shift Matrix & Conservative Creative Style Search Report

**Status:** `CANDIDATE — LEVEL B OFFLINE SIMULATION`  
**Governance:** `OFFLINE R&D: ACTIVE | COMMUNITY RESEARCH: ACTIVE | COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0`  
**Freeze Integrity:** `13/13` verified read-only via `HOANGDualLookEngine`  
**Split Hygiene:** Strictly **Tuning-only** (`S01, S02, S03, S05, S06`) for sweep, scoring, ranking, sharpness selection, and candidate locking (`locked_at_utc = 2026-12-23T02:00:27.155056+00:00`). Hold-out (`S04, S07, S08`) was **NEVER opened, scored, or inspected** during optimization; **ZERO Hold-out metrics** are computed or reported in this document (left strictly clean for Muse's independent Beat 22E.2 audit).  
**OOC Integrity:** `8/8` source OOC JPEG SHA-256 identical pre/post; `0` sidecars created; `0` git writes; `0` edits to Phase 22A–22D, `tools/`, or `frozen/`.

---

## 1. Evidence Level Taxonomy (Explicit Level A / B / C)

| Level | Definition | Status in Phase 22E Branch 3 |
|---|---|---|
| **Level A** | Genuine Sony `ILCE-7C` FW 2.03 in-camera JPEG or Sony Imaging Edge Desktop Edit output matching real camera menu state. | **NOT AVAILABLE** (`REAL CAMERA DEPLOYMENT: NO-GO`; Imaging Edge Desktop Edit not installed). |
| **Level B** | Calibrated offline parametric simulation relative to embedded Sony MakerNote `0x2026` (`WBShiftAB_GM_Precise`) shot state using discrete legal `ILCE-7C` menu steps (`0.5` B/A, `0.25` G/M). | **ACTIVE — ALL candidates & metrics in this report are `CANDIDATE — LEVEL B`.** |
| **Level C** | Heuristic / subjective expectation, unmeasured cross-scene lighting behavior, or dynamic AWB response. | **`UNVERIFIED (REAL CAMERA REQUIRED)`** — never claimed as proven. |

---

## 2. Two Proposed Configurations — Standardized 12-Field Specification

> All values below are **Tuning-only** (`S01, S02, S03, S05, S06` at `900px` stride-1). Dynamic AWB stability across changing daylight/shade/tungsten scenes is **`UNVERIFIED (REAL CAMERA REQUIRED)`**.

### Configuration A: `HOANG CLEAR EVERYDAY` — Primary Pick `clear_22e_c1` (`CANDIDATE — LEVEL B`)

| # | Field | Value |
|---:|---|---|
| 1 | **Configuration Name** | `HOANG CLEAR EVERYDAY` (`clear_22e_c1`; alternates `c2`, `c3` below) |
| 2 | **Target Look Reference** | `HOANG CLEAR v5.1 / v5 Commercial` (`CLEAR_TARGET_STRENGTH = 0.75`, JPEG Engine default, zero double attenuation) |
| 3 | **Evidence Tier** | `CANDIDATE — LEVEL B OFFLINE SIMULATION` (NOT in-camera JPEG) |
| 4 | **Sony ILCE-7C FW 2.03 Menu Recipe** | Creative Style: **`Light`** \| Contrast: **`0`** \| Saturation: **`+2`** \| Sharpness: **`-2`** (see Sh-2 vs Sh-1/-0 note) \| WB Mode: **`AWB`** \| WB Shift: **`B2.5, M1.5`** (`ab=-2.5, gm=+1.5`) \| DRO: **`Lv3`** \| Picture Profile: **`Off`** \| Picture Effect: **`Off`** |
| 5 | **Legality & Compatibility** | Legal discrete `ILCE-7C` menu steps (`0.5` B/A, `0.25` G/M). Picture Profile & Picture Effect MUST stay `Off` to unlock Creative Style & DRO. |
| 6 | **Delta vs Inherited Baseline & 22B** | vs `Baseline William` (`Portrait -1/+1/-1 B2.0/M1.25 DRO:Auto`): Tuning `stability_obj` **`3.8682` vs `5.8055`** (`-1.937`), mean ΔE00 **`2.5739` vs `4.4227`**, worst-scene ΔE00 **`3.5452 (S05)` vs `5.6984 (S05)`**, skin ΔE00 **`3.5752` vs `5.4313`**. vs `CLEAR 22B` (`Light 0/+3/-1 B2.5/M1.5 DRO:Lv4`): drops Sat `+3→+2` and DRO `Lv4→Lv3`; `stability_obj` **`3.8682` vs `3.8637`** (`+0.0045` tie), **cuts max highlight clip excess `3.241% → 2.452%` (`-0.789 pp`)** and halves `S06` shadow lift vs stock (`+1.678 → +0.824 L*`). |
| 7 | **Tuning Stability Metrics (900px, n=5)** | `stability_obj = 3.8682` \| `p22b_obj = 2.5297` \| `ΔE00 mean = 2.5739`, `median = 2.7080`, `SD = 0.6766`, `p95 = 5.7485` \| `worst = 3.5452 (S05)` \| `MAE = 5.414/255` |
| 8 | **Region & Tone Safety (Tuning 900px)** | Skin ΔE00: **`3.5752`** (worst `3.8225`, `Δh° = +9.404°`, `|Δh°| = 9.407°`, `ΔC* = -0.864`) \| Highlights: **`1.2054`** \| Neutrals: **`1.2548`** \| Foliage: **`3.6167`** (`ΔC* = -3.573`, zero neon risk) \| Sky: **`2.1017`** (`S05 sky = 4.4045`) \| Shadows: **`1.2655`** (`grad_ratio = 0.8793`) |
| 9 | **Clipping & `S06` Backlight Check** | Highlight clip mean: `2.577%`, mean excess `+0.568 pp`, **max excess `+2.452 pp`** \| Shadow clip mean/max: **`0.000% / 0.000%`** \| `S06`: `ΔE00 = 1.7626`, `shadow ΔL* vs target = -0.206`, `vs stock = +0.824`, `grad_ratio = 0.8920`, `shadow_clip = 0.000%` |
| 10 | **Locked Alternates (Tuning Diversity)** | **`clear_22e_c2`**: `Clear (C-1 S+0 Sh-2) B2.5/M1.5 DRO:Lv3` (`stab=4.7474, dE=3.5191, worst=3.9558(S05), skin=4.9535, hi_exc_max=2.735%`) — alternate-style candidate.<br>**`clear_22e_c3`**: `Portrait (C+0 S+0 Sh-2) B3.0/M1.5 DRO:Lv3` (`stab=5.0977, dE=4.4985, worst=5.3463(S05), skin=5.2783, hi_exc_max=2.249%`) — Sony `Portrait` lineage candidate (lowest skin hue shift `|Δh°| = 6.342°`). |
| 11 | **Known Caveats & Failure Risks** | (a) Skin hue rotation `|Δh°| = 9.41°` mirrors `stock_as_shot` (`8.49°`), `baseline_william` (`9.34°`), and `clear_22b` (`9.49°`) — indicates a structural hue-matrix mismatch vs the `CLEAR v5` LUT that global WB Shift cannot eliminate in Level B. (b) `Sh-2` beat `Sh-1`/`Sh0` on `stability_obj` (`3.8682` vs `3.9398` vs `3.9624`), though `Sh-1`/`Sh0` slightly reduced `dE00` (`2.5559`/`2.5488`) and kept `sh_detail_grad_ratio` closer to `1.0` (`0.905`/`0.931` vs `0.879`). (c) `max_hi_excess = 2.452%` still exceeds Muse's 2 pp warning gate; verify bright highlights visually. (d) `S05` remains worst scene. |
| 12 | **Dynamic AWB & Real-Camera Gate** | **`UNVERIFIED (REAL CAMERA REQUIRED)`** — Tuning MakerNote `0x2026` already spanned `B1.5..B3.0` (`S03=B1.5/M1.5`, `S06=B3.0/M1.5`). Do NOT deploy to real camera workflows (`isp_sync_gate = 0`, `NO-GO`). Pending Muse Beat 22E.2 independent 7-weight audit on `renders_22e/`. |

### Configuration B: `HOANG FL STORYTELLING` — Primary Pick `fl_22e_c1` (`CANDIDATE — LEVEL B`)

| # | Field | Value |
|---:|---|---|
| 1 | **Configuration Name** | `HOANG FL STORYTELLING` (`fl_22e_c1`; alternates `c2`, `c3` below) |
| 2 | **Target Look Reference** | `HOANG FL-inspired v5 Soft Film` (`FL_TARGET_STRENGTH = 1.00`, JPEG Engine default, strict JPEG-only) |
| 3 | **Evidence Tier** | `CANDIDATE — LEVEL B OFFLINE SIMULATION` (NOT in-camera JPEG) |
| 4 | **Sony ILCE-7C FW 2.03 Menu Recipe** | Creative Style: **`Light`** \| Contrast: **`0`** \| Saturation: **`0`** \| Sharpness: **`-2`** (see Sh-2 vs Sh-1/-0 note) \| WB Mode: **`AWB`** \| WB Shift: **`B2.5, M1.25`** (`ab=-2.5, gm=+1.25`) \| DRO: **`Auto`** \| Picture Profile: **`Off`** \| Picture Effect: **`Off`** |
| 5 | **Legality & Compatibility** | Legal discrete `ILCE-7C` menu steps (`0.5` B/A, `0.25` G/M). Picture Profile & Picture Effect MUST stay `Off`. Strictly JPEG-only reference (no RAW XMP). |
| 6 | **Delta vs Inherited Baseline & 22B** | **Beats ALL 4 inherited configs AND beats `Lv4/Lv5` DRO ablation on `stability_obj`!** vs `Baseline William` (`5.6909 → 3.7156`, **`-1.975`**), vs `FL 22B` (`Clear -1/-1/-2 B2.5/M1.5 DRO:Lv5`: `4.4921 → 3.7156`, **`-0.777`**), vs `FL Aux 22B` (`Light 0/+1/-2 B2.5/M1.5 DRO:Auto`: `4.0686 → 3.7156`, **`-0.353`**), vs best `Lv4/Lv5` (`Light +1/0/-1 B2.5/M1 DRO:Lv4`: `4.059 → 3.7156`). Eliminates `DRO:Lv5`, backs off `M1.5 → M1.25` and `S+1 → S+0`, cuts foliage chroma excess from **`+5.216` (`fl_22b`) / `+3.904` (`fl_aux_22b`) → `+2.058`**, and cuts max highlight clip excess **`2.584% → 1.869%`** (under Muse's 2 pp gate!). |
| 7 | **Tuning Stability Metrics (900px, n=5)** | `stability_obj = 3.7156` \| `p22b_obj = 2.7048` \| `ΔE00 mean = 2.8020`, `median = 2.3061`, `SD = 1.4909`, `p95 = 5.4976` \| `worst = 5.7041 (S05)` \| `MAE = 5.861/255` |
| 8 | **Region & Tone Safety (Tuning 900px)** | Skin ΔE00: **`2.2730`** (worst `2.4169`, `Δh° = +3.396°`, `|Δh°| = 3.489°`, `ΔC* = -2.909`) \| Highlights: **`2.9240`** \| Neutrals: **`2.1558`** \| Foliage: **`2.4289`** (`ΔC* = +2.058`, near-zero neon penalty) \| Sky: **`4.0735`** (`S05 sky = 7.7245`) \| Shadows: **`1.2531`** (`grad_ratio = 0.9328`) |
| 9 | **Clipping & `S06` Backlight Check** | Highlight clip mean: `2.365%`, mean excess `+0.414 pp`, **max excess `+1.869 pp`** \| Shadow clip mean/max: **`0.000% / 0.000%`** \| `S06`: `ΔE00 = 1.9722`, `shadow ΔL* vs target = +0.744`, `vs stock = +0.541`, `grad_ratio = 0.9662`, `shadow_clip = 0.000%` |
| 10 | **Locked Alternates (Tuning Diversity)** | **`fl_22e_c2`**: `Portrait (C-1 S-1 Sh-2) B2.5/M1.0 DRO:Lv3` (`stab=4.3415, dE=3.4648, worst=6.8449(S05), skin=3.3962, hi_exc_max=1.384%, fol_dC=+1.844`) — Portrait-lineage candidate.<br>**`fl_22e_c3`**: `Neutral (C+0 S+1 Sh-2) B2.5/M1.0 DRO:Lv3` (`stab=4.4812, dE=3.5317, worst=6.8871(S05), skin=4.0892, hi_exc_max=1.260%, fol_dC=+1.282`) — lowest highlight excess & foliage chroma. |
| 11 | **Known Caveats & Failure Risks** | (a) `S05` remains the cross-scene outlier (`ΔE00 = 5.7041`, `S05 sky = 7.7245`; `SD = 1.4909`, right below Muse's `1.5` dispersion flag). (b) `Sh-2` lowered `stability_obj` (`3.7156` vs `3.8082` at `Sh-1` vs `3.8590` at `Sh0`), whereas `Sh-1`/`Sh0` kept `sh_detail_grad_ratio` closer to `1.0` (`0.960`/`0.988` vs `0.933`) and `skin_de00` slightly lower (`2.225`/`2.197` vs `2.273`). (c) `DRO:Auto` dynamically changes level by scene (`est. 1.64–2.61` across Tuning); real-camera `DRO:Auto` behavior differs from this offline model. |
| 12 | **Dynamic AWB & Real-Camera Gate** | **`UNVERIFIED (REAL CAMERA REQUIRED)`** — Real-camera dynamic AWB + `DRO:Auto` interaction across backlit/high-ISO/mixed-light scenes is unverified. `isp_sync_gate = 0`, `NO-GO`. Pending Muse Beat 22E.2 independent 7-weight audit on `renders_22e/`. |

---

## 3. Search Design & Anti-Leakage Controls

- **Read-Only Reuse:** Reused `native_recipe_optimizer.py` (Phase 22B) calibrated Level B differential simulator & Sony MakerNote `0x2026` anti-double-WB logic with `python -B` (`0` bytecode/cache written to read-only directories).
- **Simulator Sanity Checks (PASS):** `identity_max_abs_err = 0.0`, `non_monotonic_tone_luts = 0`, `wb_roundtrip_max_abs_err = 0.0`.
- **Stage 1 (Tuning `160px`, stride-2):** Exhaustive `10 WB × 5 Styles × 4 Sat {-1,0,+1,+2} × 7 DRO (5 conservative {Off,Auto,Lv1,Lv2,Lv3} + 2 aggressive ablation {Lv4,Lv5}) × 4 Ctr {-2,-1,0,+1}` = **5,600 unique recipes × 2 targets = 11,200 evaluations** (+ 4 inherited baselines + Stock As-Shot).
- **Stage 2 (Tuning `900px`, stride-1):** Confirmed deduplicated pool of **23 unique recipes** (top 4 conservative/look, best per Style, best low-DRO, best `Lv4/Lv5` ablation, 4 inherited baselines) across both targets.
- **Stage 2b (Tuning `900px`, stride-1):** Swept `Sharpness ∈ {-2, -1, 0}` on each locked candidate (`c1..c3` for CLEAR & FL).
- **Total CSV rows logged:** `11,276` rows in `wb_style_matrix_tuning.csv`.
- **Objective Function (`stability_obj`, lower = better, ΔE00-equivalent):**
  `0.50*mean_core + 0.25*worst_core + 0.15*mean_de + 0.10*worst_de + 0.35*sd_core + 0.25*mean_hi_exc + 0.15*max_hi_exc + 0.25*mean_sh_exc + 0.15*max_sh_exc + 0.25*max(0, foliage_dC_mean - 2.0) + 0.15*max(0, skin_abs_dh_mean - 6.0)`
  where `core_err` weights `skin=0.35, overall=0.25, highlights=0.15, shadows=0.10, foliage=0.10, sky=0.05`.
- **Tuning MakerNote `0x2026` Shot States:** `S01`: `B2/M1.5`, `S02`: `B2/M1.5`, `S03`: `B1.5/M1.5`, `S05`: `B2/M1.5`, `S06`: `B3/M1.5` (all `Portrait C-1 S+1 DRO:Auto`, `Sh+0` except `S06 Sh-1`; `auto_dro_est = 1.64–2.61`).

---

## 4. 10-Point Legal WB Shift Matrix Summary (Stage 1 Conservative, Tuning `160px`)

| WB Shift (Legal) | CLEAR Best `stab` | CLEAR `dE00` | CLEAR Worst | CLEAR Best Recipe | FL Best `stab` | FL `dE00` | FL Worst | FL Best Recipe |
|---|---:|---:|---:|---|---:|---:|---:|---|
| `B0 M0` | 7.1572 | 3.9815 | 4.6507 (`S05`) | `Light 0/+2/-1 Lv3` | 5.5867 | 3.9241 | 6.7082 (`S05`) | `Light 0/-1/-1 Lv1` |
| `B1.0 M0.75` | 5.6216 | 3.2136 | 4.1202 (`S05`) | `Light 0/+2/-1 Lv3` | 4.5931 | 3.2516 | 6.1507 (`S05`) | `Light 0/0/-1 Lv1` |
| `B1.5 M1.0` | 5.0489 | 2.9207 | 3.8868 (`S05`) | `Light 0/+2/-1 Lv3` | 4.1912 | 3.0427 | 5.9735 (`S05`) | `Light 0/0/-1 Auto` |
| `B2.0 M1.0` | 4.6236 | 2.7593 | 3.6610 (`S05`) | `Light 0/+2/-1 Lv3` | 4.0153 | 2.9137 | 5.7974 (`S05`) | `Light 0/0/-1 Auto` |
| `B2.0 M1.25` | 4.4243 | 2.6907 | 3.6821 (`S05`) | `Light 0/+2/-1 Lv3` | 3.9709 | 2.8640 | 5.8516 (`S05`) | `Light 0/0/-1 Auto` |
| `B2.0 M1.5` | 4.2771 | 2.6681 | 3.7247 (`S05`) | `Light 0/+2/-1 Lv3` | 3.9358 | 2.8531 | 5.9181 (`S05`) | `Light 0/0/-1 Auto` |
| `B2.5 M1.0` | 4.3444 | 2.6689 | 3.4654 (`S05`) | `Light 0/+2/-1 Lv3` | 3.7831 | 2.8203 | 5.6705 (`S05`) | `Light 0/0/-1 Lv1` |
| `B2.5 M1.25` | 4.1466 | 2.5913 | 3.4804 (`S05`) | `Light 0/+2/-1 Lv3` | **3.7497** | 2.7836 | 5.6990 (`S05`) | **`Light 0/0/-1 Auto`** |
| `B2.5 M1.5` | 3.9175 | 2.5631 | 3.5250 (`S05`) | `Light 0/+2/-1 Lv3` | 3.8196 | 2.7732 | 5.7672 (`S05`) | `Light 0/0/-1 Auto` |
| `B3.0 M1.5` | **3.9038** | 2.5350 | 3.3659 (`S05`) | `Light 0/+2/-1 Lv3` | 3.8008 | 2.7569 | 5.6374 (`S05`) | `Light 0/0/-1 Auto` |

> **Key Finding:** `B2.5 M1.5` is NOT the universal optimum — **`FL` peaks at `B2.5 M1.25`**, beating `B2.5 M1.5`, `B3.0 M1.5`, and `B2.5 M1.0` on Tuning stability. On `CLEAR`, `B3.0 M1.5` and `B2.5 M1.5` tie closely at `160px` (`Δ = 0.0137`), with `B2.5 M1.5` winning at full `900px` stride-1 (`3.8682`). All WB shift targets remain **`UNVERIFIED (REAL CAMERA REQUIRED)`** under dynamic AWB.

---

## 5. Conservative DRO (`Off..Lv3`) vs Aggressive DRO (`Lv4/Lv5`) Ablation (Stage 1, Tuning `160px`)

| DRO | Class | CLEAR Best `stab` | CLEAR `S06 ΔL*` vs Stock | CLEAR `S06 grad` | FL Best `stab` | FL `S06 ΔL*` vs Stock | FL `S06 grad` |
|---|---|---:|---:|---:|---:|---:|---:|
| `Off` | Conservative | 4.7195 | -0.039 | 0.9165 | 3.9282 | -0.027 | 0.9920 |
| **`Auto`** | **Conservative** | 4.1184 | +0.407 | 0.9264 | **3.7497** | **+0.494** | **1.0052** |
| `Lv1` | Conservative | 4.3651 | -1.097 | 0.9070 | 3.7626 | -1.010 | 0.9886 |
| `Lv2` | Conservative | 4.0745 | -0.164 | 0.9191 | 3.7604 | -0.077 | 0.9990 |
| **`Lv3`** | **Conservative** | **3.9038** | **+0.782** | **0.9311** | 3.9755 | +0.869 | 1.0092 |
| `Lv4` | Aggressive Ablation | 3.8669 | +1.740 | 0.9428 | 4.0273 | -0.196 | 1.0045 |
| `Lv5` | Aggressive Ablation | 3.9838 | +2.708 | 0.9542 | 4.1650 | +0.762 | 1.0144 |

- **CLEAR:** Stepping down from `Lv4` → `Lv3` costs only `+0.037` `stability_obj` at 160px (and just `+0.0045` vs `clear_22b` at 900px!) while cutting `S06` shadow lift vs stock by **> 50%** (`+1.74 → +0.78 L*`).
- **FL:** Aggressive `Lv4/Lv5` actually **degrades** Tuning stability relative to `Auto`, `Lv1`, and `Lv2`.

---

## 6. Final Tuning-Only Leaderboard (`900px` stride-1, `S01/S02/S03/S05/S06`)

### CLEAR Target (`clear_v5` 75%)

| Config | Recipe | `stab` | `dE00` | Worst (`S05`) | Skin `dE00` | Fol `ΔC*` | Max Hi Exc | `S06 ΔL*` vs Stock |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `stock_as_shot` | MakerNote `0x2026` | 5.7220 | 4.3490 | 5.7196 | 5.2841 | -3.879 | 3.568% | 0.000 |
| `baseline_william` | `Portrait -1/+1/-1 B2.0/M1.25 Auto` | 5.8055 | 4.4227 | 5.6984 | 5.4313 | -3.737 | 3.179% | +0.069 |
| `clear_22b` (ref) | `Light 0/+3/-1 B2.5/M1.5 Lv4` | 3.8637 | 2.4211 | 3.2978 | 3.3024 | -1.133 | 3.241% | +1.678 |
| `fl_22b` (ref) | `Clear -1/-1/-2 B2.5/M1.5 Lv5` | 4.1934 | 2.9875 | 3.5784 | 4.2459 | -4.491 | 2.328% | +0.967 |
| `fl_aux_22b` (ref) | `Light 0/+1/-2 B2.5/M1.5 Auto` | 4.2124 | 3.0243 | 4.0113 | 4.0449 | -5.803 | 1.994% | +0.531 |
| `ablat_best_lv45` | `Light 0/+2/-1 B3.0/M1.5 Lv4` | 3.947 | 2.446 | 3.394 | 3.3764 | — | 3.56% | — |
| **`clear_22e_c1`** | **`Light 0/+2/-2 B2.5/M1.5 Lv3`** | **3.8682** | **2.5739** | **3.5452** | **3.5752** | **-3.573** | **2.452%** | **+0.824** |
| **`clear_22e_c2`** | **`Clear -1/0/-2 B2.5/M1.5 Lv3`** | 4.7474 | 3.5191 | 3.9558 | 4.9535 | -2.461 | 2.735% | -0.943 |
| **`clear_22e_c3`** | **`Portrait 0/0/-2 B3.0/M1.5 Lv3`** | 5.0977 | 4.4985 | 5.3463 | 5.2783 | -6.718 | 2.249% | -1.577 |

### FL Target (`fl_v5` 100%)

| Config | Recipe | `stab` | `dE00` | Worst (`S05`) | Skin `dE00` | Fol `ΔC*` | Max Hi Exc | `S06 ΔL*` vs Stock |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `stock_as_shot` | MakerNote `0x2026` | 5.7223 | 3.5214 | 6.8494 | 2.7497 | +5.828 | 3.824% | 0.000 |
| `baseline_william` | `Portrait -1/+1/-1 B2.0/M1.25 Auto` | 5.6909 | 3.5948 | 6.7925 | 2.8120 | +5.971 | 3.435% | +0.069 |
| `clear_22b` (ref) | `Light 0/+3/-1 B2.5/M1.5 Lv4` | 6.0300 | 3.7141 | 5.7060 | 1.5261 | +8.574 | 3.498% | +1.678 |
| `fl_22b` (ref) | `Clear -1/-1/-2 B2.5/M1.5 Lv5` | 4.4921 | 2.8466 | 5.2750 | 1.7260 | +5.216 | 2.584% | +0.967 |
| `fl_aux_22b` (ref) | `Light 0/+1/-2 B2.5/M1.5 Auto` | 4.0686 | 2.7737 | 5.5797 | 1.5649 | +3.904 | 2.251% | +0.531 |
| `ablat_best_lv45` | `Light +1/0/-1 B2.5/M1.0 Lv4` | 4.059 | 3.246 | 5.626 | 2.3708 | — | 2.37% | — |
| **`fl_22e_c1`** | **`Light 0/0/-2 B2.5/M1.25 Auto`** | **3.7156** | **2.8020** | **5.7041** | **2.2730** | **+2.058** | **1.869%** | **+0.541** |
| **`fl_22e_c2`** | **`Portrait -1/-1/-2 B2.5/M1.0 Lv3`** | 4.3415 | 3.4648 | 6.8449 | 3.3962 | +1.844 | 1.384% | +0.447 |
| **`fl_22e_c3`** | **`Neutral 0/+1/-2 B2.5/M1.0 Lv3`** | 4.4812 | 3.5317 | 6.8871 | 4.0892 | +1.282 | 1.260% | -0.666 |

> Shadow clipping across all locked candidates and inherited configs on Tuning `900px` is `0.000%`. Note: `S08` (Hold-out, high-ISO) shadow/noise behavior is intentionally **NOT** scored here and must be evaluated by Muse in Beat 22E.2.

---

## 7. Clean High-Res Handoff Manifest for Muse Beat 22E.2

- **Directory:** `08_PHASE22_NATIVE_MATCHING/phase22e/antigravity/renders_22e/`
- **Total Files:** **`96` clean lossless RGB PNGs** (`8` scenes `S01–S08` × `12` roles)
- **Roles:** `stock_ooc`, `baseline_william`, `target_clear_v51`, `target_fl_100`, `clear_22b`, `fl_22b`, `clear_22e_c1`, `clear_22e_c2`, `clear_22e_c3`, `fl_22e_c1`, `fl_22e_c2`, `fl_22e_c3`
- **Resolutions:** `800×1200` (portrait: `S01–S06`) and `1200×800` (landscape: `S07–S08`), preserving exact aspect ratio (`long_edge = 1200px >= 900px`)
- **Color Profile:** Canonical **`sRGB IEC61966-2.1`** ICC profile (`3144` bytes) embedded and re-verified on **`96/96`** PNGs
- **Overlays / Watermarks:** **ZERO** text, labels, borders, or watermarks rendered into pixel buffers
- **Full Manifest & SHA-256:** Recorded in `phase22e_candidates.json` → `render_manifest.files`
- **Created Deliverables (all strictly inside `phase22e/antigravity/`):**
  1. `phase22e_matrix_search.py` (reproducible, `exit code 0`)
  2. `wb_style_matrix_tuning.csv` (`11,276` rows, Tuning-only)
  3. `phase22e_candidates.json` (locked specs, Tuning metrics, 96-file render manifest, OOC SHA-256 pre/post)
  4. `renders_22e/` (`96` clean `1200px` sRGB PNGs)
  5. `PHASE22E_CANDIDATE_SEARCH_REPORT.md` (this report)
