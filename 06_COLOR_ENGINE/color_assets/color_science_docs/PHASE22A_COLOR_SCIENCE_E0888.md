# Phase 22A — BIONZ X Color Science, `AlphaPrism E0888` Audit & Permissive OSS Evaluation Assets (`ILCE-7C FW 2.03`)

> [!CAUTION]
> **GOVERNANCE LOCK (UNCHANGED):**
> `OFFLINE R&D: ACTIVE | COMMUNITY RESEARCH: ACTIVE | COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0`
>
> - This document is **pure offline color-science & OSS-evidence research**. Zero camera connections, zero `.mod` downloads, zero installs, zero Git writes, zero code copied from non-permissive or conflicted repositories.
> - `FL-inspired` remains an independent research label (**0% claim** of matching Sony BIONZ XR `FL` on α7C II / α6700 / α7 V).
> - Target distinction: local frozen BIONZ X simulation tables (`frozen/bionz_x_a7c203_sim/`) target **`a7c_203` hardware-limit simulation only** and are **NOT** compatible with FW `2.00`.

## Primary Source Provenance (Pinned Read-Only)

| Repository / Local Artifact | Commit SHA / Digest | License | Role in Phase 22A |
| --- | --- | --- | --- |
| `AlphaPrism-dev/prism-research` | `c9acb6dba70f9a00f52b0cf6ec4bd41a276883f4` | **MIT** (© 2026 ivica00) | Primary evidence `E0888` (`21,440` chars, SHA-256 `48413642791d73ba5c59651e381519e7d3711c5a222eb9192093774048a80582`), `ISP_TRANSFORM_CATALOG.md`, `bionz_cc_shm.h`, `2026-12-08-multibody-liro-cc-and-zerotouch-learnings.md`, `E0822`, `E0835` |
| `AlphaPrism-dev/look-lab` | `bcf2698ecdce1bf48ee854095ffafd8e548d8da4` | **MIT** (© 2026 ivica00) | Rust offline ISP simulation, decomposition & `CIEDE2000` comparison crates (`apps/isp-studio/crates/*`) |
| `751K/sony-look-bridge` | `02cec23dd48efeb5f9c7a951fd8aca90331dd423` | **MIT** (© 2026 contributors) | Sony Imaging Edge Edit / Creative Look stage decomposition (`sonylook/*`), `DRO` / `SSCS` / `ChromaSuppress` & WLS tetrahedral fitting (`camera_raw/*`) |
| `tinthien7918/ABayCine` | `7a555d9c8ab7438336767859a2e4a5042da3f9d5` | **`LICENSE_CONFLICT_HOLD`** (`LICENSE` = GPL-3.0; `README.md`/`NOTICE` claim MIT + bundle PolyForm-NC 1.0.0 `.mod` files + GPL kernel module) | Conceptual observations ONLY (`VPH 0xF3445000` LCD LUT separation; 8-bit ISP YUV ceiling) — **zero code copy** |
| `waisiwei17/sony-a7c-open-plugin` | `8f047b5bfb2af993fd7cd8fb346b893506a02f91` | **PolyForm Noncommercial 1.0.0** (FW `2.00` only) | Conceptual observation ONLY (`docs/COLOR_OPTIMIZATION.md` cross-body saturation gap & pipeline ordering) — **zero code copy** |
| Local frozen specs (`outputs/Sony-A7C-Custom-Look/`) | `CLEAR v5 Commercial` cube `66272f58…f0a1bf`; `FL v5 Soft Film` cube `9b953a3b…f2395` | Internal project artifacts | Ground-truth parameters for `CLEAR v5.1` (`75%` JPEG engine) and `FL-inspired v5 Soft Film` (`100%`) |

---

## 1. BIONZ X Color Reproduction Science & Live View – JPEG – RAW Relationship

### 1.1 Hardware ISP Pipeline vs Sony Imaging Edge / Creative Look Reference Model

Two distinct layers of evidence must never be conflated:
1. **BIONZ X (`CXD90045`, `ILCE-7C` / `ILCE-6400` / `ILCE-7M3`) hardware pipeline** observed in `AlphaPrism-dev/prism-research` (`ISP_TRANSFORM_CATALOG.md`, `bionz_cc_shm.h`, `2026-12-08-multibody-liro-cc-and-zerotouch-learnings.md`).
2. **Sony Imaging Edge Edit 4.0/4.1 & α7 V (`BIONZ XR` / Creative Look `0x780f`) software model** reverse-engineered in `751K/sony-look-bridge` (`docs/pipeline.md`). While newer Creative Look tables (`0x780f`, `0x7842..0x7848`) are calibrated on newer bodies (α7 V and 17 others; `ILCE-7C` Gen-1 predates Creative Look), the **canonical processing stage order and mathematical primitives** explain Sony's color architecture precisely.

| Stage | BIONZ X (`CXD90045` / `a7c_203` Observations) | Sony Imaging Edge Edit / `sony-look-bridge` Mathematical Form | Neutral-Axis & Scope Notes |
| --- | --- | --- | --- |
| **1. Front-End Linear** | Optical black subtraction, sensor gains, white balance precede color matrix/EC tables. Exact Movie gain/linear-RGB boundary remains open in `ISP_TRANSFORM_CATALOG.md`. | `v = (SR2[0x7311]·2⁻¹⁵ · gain[cfa]) · 0.0625 · (raw − black[cfa])` clamped to 14-bit `[0, 16383]`, followed by `RawNR`, `ITP` adaptive demosaic, `GeoCorr` (distortion + lateral CA; no lens shading in Edit). | `gain[cfa]` encodes WB preset/K/tint + `EV`. Note: `waisiwei17` (`COLOR_OPTIMIZATION.md`, study only) observes ZV-E10-calibrated tables yield `0.66–0.69×` under-saturation on `ILCE-7C` due to sensor/front-end spectral differences. |
| **2. Local Dynamic Range (`DRO`)** | Active in stills/standard video (`PP Off`); **disabled under Picture Profile / S-Log**. | `ZcTaskVatr`: log-luminance histogram over `8×6` spatial blocks (`28` half-stop bins, Gaussian `σ=2.3` stops in camera model vs Edit's `14` 1-stop bins). Per-pixel gain: `gain = exp2(((L − local)·strength − L) + curve(local))` applied equally to `(R, G, B)`. | Preserves hue ratio (achromatic gain), shifts midtones/shadows non-linearly as a function of **spatial neighborhood**. Camera writes curves in `0x781b/0x781c`. |
| **3. Highlight Roll-Off (`SSCS` / `ChromaSuppress`)** | Not exposed as user controls in Creative Style; separate hardware path before/after YCC. | Edit runs `SSCS` (desaturates saturated clipped highlights) and `ChromaSuppress` (above YGamma `15356`). **`751K` §10.3 proves α7 V camera OOC HEIF/JPEG skips both** (removing them drops `+2 EV` chart `dE00` from `1.93` → `0.43`!). | Highlights why software decoders (Edit) can diverge from OOC JPEG on clipped yellows/skin. Must be tested independently on `ILCE-7C` rather than assumed. |
| **4. `3×3` Color Matrix (`mat3x3`)** | Signed Q10 `int16[9]` (`COLOR_A0_PA` in Movie backup-persisted table — **hazard `H01`**, `COLOR_B8` in `PP8`). Post-CC matrix filler `0x63af9f38` also supports optional gain `g = clamp(0xFFF00 / (4095 − L), 256, 511)` (Q8). | `LinearMatrix16` (`0x780f`): `1024×18` hue-indexed table combining linear `B·(r,g,b)` + quadratic `N·(r²,g²,b²)/16384`, **linearly blended across Warm / Daylight / Fluorescent tables** using `0x7848` WB mired weights (`4100K–5400K` transition on α7 V; `4100K–5200K` + `1348/1024` daylight ramp on α7 IV/A7C II/etc.). | When each row sums to `1024` (as in `CLEAR`/`FL` `mat3x3`), neutrals (`R=G=B`) remain strictly neutral. A pure `3×3` matrix cannot bend one hue without rotating complementary/adjacent hues. |
| **5. 1D Tone Curve (`EC` / `FC` / `MainGamma`)** | `EC_DIR` (`0x64620A10` on `a7c_203`): **96-knot** non-uniform spline (`u32[96]` + 9 pair-swapped subdivision exponents on `a6400_8257`/`a7c_203` vs `u16[109]` on `a7m3_404`). Segments `[0,32,64,128,256,512,1024,2048,4096]`, max input `8191`; mode-0 stores 10-bit code `<< 6` (`S-Log3` record 31 rises `84→803`). | `MainGamma` (`0x7805/0x7806`, 128 knots) composed with 37-curve family for `Contrast` / `Highlight` / `Shadow` (`18 + 0.2·(contrast ± hi/sh)`), plus `YGamma` (highlight knee `0x780c/0x780d` and `Fade` offset/gain `0x780b/0x780e`). | Single shared curve on `R=G=B` or `Y` preserves gray neutrality; cannot inject split-toning (cool shadows + warm highlights) by itself. |
| **6. 8-Axis Chroma Vector (`coef8`) & `RGB2YCC`** | `int16[8]` Q10 vector in `bionz_cc_shm.h` (`photo_coef8[8]` / `live_coef8[8]`), fitted via closed-form 8-sector Q10 solver (`fit_coef8` in `bionz-fit`). Acts on chrominance in YCC domain (`4` quadrant shears + `4` quadrant gains). | `RGB2YCC` (`0x7842..0x7845`): `p0..p3` = 9-bit signed **shear** (`hue rotation`) per chroma quadrant (`rg≷0, bg≷0`); `p4..p7` = 8-bit unsigned **gain** (`saturation`) per `Cr/Cb` half-plane, scaled by `0x7848` WB weights and `Saturation` factor. `YCC2RGB` uses fixed BT.601 inverse (`1.4020`, `−0.7141/−0.3441`, `1.7720`). | Far richer than global `Saturation`, but still **quadrant-piecewise linear** in `(rg, bg)` — lacks smooth luminance-dependent (`Y`) chroma bends and narrow skin-sector isolation. |
| **7. 3D Residual LUT (`lut3d_hw` / `RefAdr`)** | **`5 × 9 × 9` YCbCr residual grid** (`405` packed `uint32_t` words = **`1,215` signed `i8` deltas**, clamped `[-64, 63]`). `Y ∈ {0, 64, 128, 192, 256}`; `Cb/Cr` grid spacing `= 32/256 = 12.5%`! Direct `coord_out` writes bypass `RefAdr[0]`/`Create3DLUT` packing gates. | `3DLut` stage (`0x10013db80`): **disabled by default (`0x8026 = 0`)** in Edit RAW path; applies 1D shaper on `Cr/Cb` then 8-corner integer trilinear interpolation (`weight sum = 512`). | Primary source of non-linear hue-vs-hue / hue-vs-sat / split-tone accuracy (cuts `a7c_203` sim error by **71.6%–73.7%**, Section 3). Coarse `±32` `Cb/Cr` step creates skin interpolation gap. |
| **8. Spatial Detail & Display Output** | `SPICA` / `CCNR` sharpening/NR; Rear LCD hardware VPH `0xF3445000` (monitor-only 3×33 LUT, `ABayCine` observation only — separate from ISP encode). **ISP YUV output stays 8-bit** on BIONZ X even if video encoder wraps `yuv422p10le`. | `Sharpness` (7-tap binomial `Y`), `Spica` (RAISR-like 25-tap `Y` detail), `Marble` (multi-scale `8×8`/`4×4` chroma NR + clarity, halves chroma horizontally & quantizes `Y` to 10-bit when active). | Spatial stages operate in `Y`/`YCC` after color shaping; excluded from 3D LUT color tables. |

### 1.2 Creative Style vs Picture Profile (`PP Off` vs `PP8` / `Still`)

| Dimension | Creative Style (`PP Off`, Stills & Movie Standard) | Picture Profile (`PP1–PP10`, e.g., `PP8` / `Still` / `Pro`) |
| --- | --- | --- |
| **Active BIONZ X Branch (`E0888` / `multibody`)** | Standard photo/movie CC slot (`cc idx 4`, `A[4]`, `cc_out` Copy 0, `COLOR_A0_PA` backup-persisted table). | Movie/still pro branch; **`PP8` selects `S-Log3` (EC record 31, `84→803`) + `S-Gamut3.Cine`**, routing through `COLOR_B8` + `cc_out` double-buffer (`B6` slot). **`PP7` = `S-Log2`**, **`PP9` = `S-Log3`/`S-Gamut3`**. |
| **Exposed User Controls (`ILCE-7C`)** | Preset (`Standard`, `Vivid`, `Neutral`, `Clear`, `Deep`, `Light`, `Portrait`, `Landscape`, `Sunset`, `Night`, `Autumn`, `B&W`, `Sepia`) + **`Contrast`, `Saturation`, `Sharpness` ∈ `[-3, +3]`**. | `Black Level`, `Gamma` (`Still`, `Cine1–4`, `S-Log2/3`, `HLG`), `Black Gamma`, `Knee` (`Point`/`Slope`), `Color Mode` (`Pro`, `Still`, `Cinema`, `ITU709 Matrix`, `S-Gamut*`), `Saturation`, `Color Phase`, **`Color Depth` (`R,G,B,C,M,Y` ∈ `[-7, +7]`)**, `Detail`. |
| **Interaction with `DRO` & `RAW`** | `DRO` (`Off/Auto/Lv1–5`) allowed on JPEG. Does **not** alter 14-bit Bayer values in `.ARW`. | **`DRO` is disabled** (dynamic range managed by gamma/knee). **Metering/histogram & base ISO** shift with PP gamma (e.g., `S-Log3` raises minimum base ISO; `Still`/`Cine2` allow ISO `100`). |
| **Native `ILCE-7C` Limitation** | Gen-1 `ILCE-7C` has **NO Creative Look (`FL`, `FL2`, `FL3`, `IN`, `SH`, `VV2`)**, NO `Fade` slider, NO `S-Cinetone`, NO user 3D LUT import. | Still lacks 2D/3D hue-vs-hue twist, luminance-dependent chroma/split-tone, and skin-preserving selective hue separation. |

### 1.3 Sensor RAW (14-Bit Linear) → Live View / SD-Card JPEG / `.ARW` Branching

```mermaid
flowchart TD
    S["IMX410 Sensor: 14-bit Linear Bayer CFA + Optical Black"] --> FE["Front-End: Black Sub, Analog/ISO Gain, WB Gain"]
    FE --> ARW_CFA["SD Card .ARW: 14-bit CFA Data + SR2/MakerNote Metadata\n(WB, DRO curve 0x781b/0x781c, Black/White, Contrast/Sat)"]
    FE --> LV_READ["Live View Readout (line-skipped / binned)\nCC_MonLV VTable B (a7c_203 PA 0x0461B66C)"]
    FE --> CAP_READ["Full-Res Capture Readout (6000x4000, 24 MP)\nCC_Cap VTable A (a7c_203 PA 0x0461B64C)"]

    LV_READ --> LV_ISP["LV ISP Chain (live_mat3x3, live_coef8, EC, lut3d_hw)\nSeparate timing, relaxed/limited DRO & NR"]
    LV_ISP --> VPH51["VPH ch51 Clean Stream -> PTP 0xFFFFC002\n1024x680 (Stills) / 1024x576 (Movie) JPEG"]
    LV_ISP --> VPH_LCD["Rear LCD VPH 0xF3445000 (Monitor-Only LUT)\n+ VPH ch53 OSD Plane (640x480 RGBA4444, separate)"]
    LV_ISP --> AE_HIST["Exposure Metering / Zebra / Live Histogram\n(Dependent on active Gamma/PP preview!)"]

    CAP_READ --> CAP_ISP["Capture Develop Path: SetPreReviewDevelopParam\n+ Grouped CamCore 0x63dd8f60 (photo_mat3x3, photo_coef8)\nFull DRO, RawNR, GeoCorr, Spica, Marble"]
    CAP_ISP --> CARD_JPG["SD Card Full-Res JPEG (6000x4000, 8-bit 4:2:0/4:2:2)\n(or RAM 0xFFFFC001 under PC Remote)"]
    CAP_ISP --> EMB_JPG[".ARW Embedded Preview JPEG\n(e.g. 1616x1080 on a6400; ISP-rendered)"]
    EMB_JPG -.-> ARW_CFA
```

**Key metering & metadata dependencies:**
- **Metering / histogram coupling:** Camera AE metering and LCD/EVF histogram reflect the active tone/gamma branch (`PP` / `EC`), so preview-only LUT overrides that deviate from the capture curve mislead operator exposure judgment.
- **`.ARW` metadata coupling:** Even though Bayer pixels are upstream of Creative Style/LUT shaping, Sony embeds `SR2` MakerNote tags (As-Shot `WB`, `WB Shift`, `DRO` curve, `Contrast/Sat`, and preview JPEG). **AlphaPrism Discussion `#1508` (cited in Phase 21 audit) leaves `ARW` As-Shot WB/WB-Shift preservation under `FilmSimulations.mod` unverified**, and `E0888` did **not** run a Bayer/MakerNote invariance test comparing Stock vs Mod `.ARW` files.

---

## 2. Detailed Audit of 6/6 Stills Live View Tests in `AlphaPrism E0888` (`ILCE-7C FW 2.03`)

### 2.1 Test Identity & Artifact Version Drift

- **Source:** `AlphaPrism-dev/prism-research/docs/evidence/0888-ilce-7c-203-automated-filmsims-verification.md` (dated `2026-12-07` + addenda `2026-12-07`/`2026-12-08`; SHA-256 `48413642…a80582`).
- **Target:** Physical Sony `ILCE-7C` FW `2.03` (`a7c_203`, `oril_b8 = 0x64588400`). **RAM-only** under `/tmp_bt`.
- **Important build-identity warning:** Three distinct `FilmSimulations.mod` sizes appear across `prism-research`:
  1. `E0888` initial timed-sweep receipt (§1–§3): `96,280 B`, SHA-256 `454e0c8a1787fdf9570d54b06dc1237cc89b34f9e63b32b6d1dd2797c5cb34ad`.
  2. `E0888` §5.1 lockstep rebuild (`SMOD_V2_FLAG_AUTO_ON`, `0x40 → 0x48`): `97,856 B`, SHA-256 `eea8854b1c446d3d1c956b644a5fb470f7acf5e203cd3dd81cbd1752a65ef0b9`.
  3. Later `LCC1` 4-stage LIRO CC note (`2026-12-08-multibody-liro-cc-and-zerotouch-learnings.md`): `102,112 B` (single-target `a7c_203`). **Results from one build do NOT validate the others.**
- **Stills sweep execution conditions (§2 & §3.1):** `M` mode, `PC Remote` PTP (`054C:0D2B`, `libusbK`), `1024×680` live-view JPEG (`0xFFFFC002`), initial timed `SYS_clone` worker (`2000 ms` step, `18000 ms` startup delay, CPUs `0–1`, `14/14` register `drift_ok` readbacks). Scene was **very dark** (`mean_L* = 19.46–20.89`, Stock `C* = 10.36`, `R/B = 1.2510`). Offline Unicorn Level-1 passed `45/45` (initial) and `49/49` (addendum, `skipped=2`).

### 2.2 Complete Audit Table — All 6/6 Stills Photo Live View Checks (`E0888` §3.1)

| # | Check ID | Look(s) Tested (Slot) | Exact Observed Metrics (`1024×680` LV JPEG) | Pass Limit | Verdict | Technical Limitations of Check |
| :-: | --- | --- | --- | --- | :-: | --- |
| **1** | `acros_neutrality` | `Acros` (Slot `1`) | `mean_chroma = 0.709` (`L=20.16`, `R/B=1.0031`, `dE76=10.05` vs Stock `C=10.36, R/B=1.2510`) | `<= 2.0` | **PASS** | Frame-averaged chroma cancels opposite red/cyan tints spatially; does **not** prove per-pixel neutrality or shadow/highlight cast freedom (see §5.5: at `ISO 32000`, `acros_neutrality` rose to `2.353` -> FAIL!). |
| **2** | `stock_restore` | `Stock` (Slot `0`) vs `Stock_Restore` (Slot `14`) | `dE76 = 1.55` (`L: 20.36→20.38`, `C: 10.36→10.35`, `R/B: 1.2510→1.2495`) | `<= 2.2 dE76` | **PASS** | Uses Euclidean `dE76` (not `CIEDE2000`), vulnerable to `ISO Auto` / ambient drift (failed at `7.679` in §3.2 Movie PP Off and `4.652` in §5.5 `ISO 32000`), and verifies only **LV register return**, NOT `Backup.*` / `KEY_POWER_OFF` persistence (`H01` ID unverified on `a7c_203`). |
| **3** | `velvia_gt_classic_chrome` | `Velvia` (Slot `12`) vs `Classic Chrome` (Slot `3`) | `11.805 > 7.88` (`Velvia L=20.46, R/B=1.2775, dE76=2.47`; `CC L=20.43, R/B=1.1803, dE76=3.44`) | `Velvia C > CC C` | **PASS** | Pure **ordinal** inequality (`a > b`). Cannot detect `0.66×` global under-saturation, wrong hue angle, or clipped channels. |
| **4** | `velvia_gt_eterna` | `Velvia` (Slot `12`) vs `ETERNA` (Slot `6`) | `11.805 > 7.579` (`ETERNA L=20.12, R/B=1.1839, dE76=3.50`) | `Velvia C > ETERNA C` | **PASS** | Same ordinal-only limitation; fails to test `ETERNA`'s highlight roll-off, contrast slope, or shadow desaturation. |
| **5** | `warm_gt_cool_rb` | `Gold 200` (Slot `7`) vs `Vision3 800T` (Slot `13`) | `R/B: 1.3071 > 1.0915` (`Gold L=20.07, C=9.69, dE76=2.49`; `800T L=20.88, C=7.54, dE76=4.33`) | `Gold R/B > 800T R/B` | **PASS** | Global R/B ratio only; cannot distinguish white-balance shift from film-like selective warm-highlight / cool-shadow split. Also failed in §3.2 (`1.1001 < 1.1233`) under luma drift. |
| **6** | `all_looks_distinct_from_stock` | All 13 looks (Slots `1–13`) vs `Stock` (Slot `0`) | `min dE76 = 2.113` (minimum slot = Slot `2` `Astia`, `L=20.89, C=10.32, R/B=1.2529`) | `>= 1.5 dE76` | **PASS** | Only checks "changed relative to Stock"; **does NOT check correctness** — a broken/over-shifted LUT passes easily, and `Astia` differs partly via `+0.53 L*` luminance drift. |

**Companion `E0888` Runs (Context for Stills Limit Audit):**
- **§3.2 Movie PP Off (`1024×576`):** **`4/6 PASS`** — `L*` drifted `22.61 → 18.50 → 21.20` (`ISO Auto` / ambient), breaking `stock_restore` (`7.679`) and `warm_gt_cool_rb` (`1.1001` vs `1.1233`).
- **§3.3 Movie PP8 (`S-Log3`, `1024×576`, `1.0 s` settle):** **`6/6 PASS`** (`Acros = 1.638`, `stock_restore = 2.165`, `min dE76 = 2.235`). Earlier `0.4 s` settle caught `cc_out` mid-relaxation (`Acros C = 2.15`)!
- **§5.3 Lockstep Stills (`focus-awbl`, `26 s`):** **`6/6 PASS`** (single-cable, zero popups, touchless `0x9205`/`0xD23F` `PP 0↔8` suite `30/30` frames in `52–54 s`).
- **§5.4 Stage 2 `.ARW` + `.JPG` (`DSC06607..DSC06620`, 28 files, `~197 MB` via `0xFFFFC001`):** `14/14` scored against WSL `bionz-cli render` (`984×656`, **`a6400` sensor table fallback!**): `avg mean dE00 = 4.261`, `max = 5.750` — **baseline `Stock` itself was `4.990 dE00`** (higher error than 11 of 13 looks!). LV checks dropped to `5/6 PASS` (`stock_restore = 4.313` under `ISO Auto`).
- **§5.5 Sentinel Stage 2 (`ISO=32000`, `WB=4`):** `avg mean dE00 = 7.987`, `Acros full.jpg = 2.884`, LV checks **`4/6 PASS`** (`acros_neutrality = 2.353`, `stock_restore = 4.652`).
- **Zero-test coverage gaps in `E0888`:** No ColorChecker chart, no multi-illuminant WB sweep (`2600K/4200K/6500K`), no skin-tone patch error, no `DRO` test, no highlight clipping / black crush test, no burst/buffer/SD-card write durability test, no `KEY_POWER_OFF` `H01` verification on `a7c_203`.

### 2.3 Engineering Proof: Why `1024×680` PTP Live View JPEG ≠ `6000×4000` SD-Card Full-Res JPEG

Equating `E0888`'s `6/6` Live View PASS with full-resolution card-JPEG correctness is **mathematically and architecturally invalid** for six independent reasons:

1. **Separate ISP Execution Branches & Parameter Structs:** In `CXD90045` (`bionz_cc_shm.h` & `2026-12-08-multibody-liro-cc-and-zerotouch-learnings.md`), Live View executes through **`CC_MonLV` VTable B (`PA 0x0461B66C` on `a7c_203`)**, whereas full-res still capture executes through **`CC_Cap` VTable A (`PA 0x0461B64C`)** and `SetPreReviewDevelopParam` / grouped CamCore publication (`0x63dd8f60`). The hook SHM explicitly keeps **separate** `live_mat3x3` / `live_coef8` vs `photo_mat3x3` / `photo_coef8` fields. A table active on `CC_MonLV` is NOT proven identical on `CC_Cap`.
2. **Resolution, Readout Mode & Chroma Subsampling (`34.4×` pixel mismatch):** `1024×680` (`0.696 MP`) represents **2.9%** of the `6000×4000` (`24.0 MP`) sensor output, produced via binned/line-skipped readout for live-view framerate, downscaled with different JPEG quantization tables and chroma subsampling. Aliasing, highlight bloom, banding, and fine skin/fabric color noise are smoothed away in `1024×680` averages.
3. **Capture-Time Spatial & Tonal Processing Divergence:** Full-res capture engages full-resolution `DRO` (local 2D zone histogram gain), `RawNR`, `GeoCorr` distortion/lateral CA, `Spica` detail, and `Marble` multi-scale NR/clarity. Live View runs lightweight display-budget approximations; `E0888` did not lock or compare `DRO`/NR across the two branches.
4. **Asynchronous State Relaxation & Exposure/Noise Drift:** `E0888` proved timing sensitivity directly: `PP8` `cc_out` took `>0.4 s` (`C=2.15`) to settle to `1.0 s` (`C=1.64`); `ISO Auto` broke Movie PP Off (`7.679 dE76`) and Stage 2 `stock_restore` (`4.313`); `ISO 32000` broke `acros_neutrality` (`0.709 → 2.353`) and `Acros full.jpg` (`2.884 dE00`).
5. **Unverified Persistence Across Shutter Actuation & SD-Card Write Path:** In `E0888` §5.4–5.5, full-res captures were pulled from **camera RAM (`0xFFFFC001`)** under `PC Remote` — NOT audited from SD card across sustained shooting, burst buffering, power cycling, or `Backup.*` flush. Persistence of `coef8` / `lut3d_hw` across capture-to-LV-to-capture transitions and `H01` `KEY_POWER_OFF` recovery on `a7c_203` remain unverified.
6. **Direct Empirical Evidence Against Parity in `E0888` §5.4–5.5:** Stage 2 never compared `1024×680` LV JPEG directly to `6000×4000` SD JPEG on a calibrated chart. Instead, it Lanczos-downscaled full-res JPEGs to `984×656` and scored them against `a6400`-table `bionz-cli` renders — producing **`Stock` baseline error `4.990 dE00`** (`~5×` worse than the `~1 dE00` fit ceiling needed for commercial portrait matching).

---

## 3. Mathematical Compatibility & Gap: Native BIONZ X Creative Style vs `CLEAR v5.1` & `FL`

### 3.1 Exact Parameterizations of Our Frozen Looks (Local Evidence)

| Look | Source File & SHA-256 | Frozen `a7c_203` Sim Tables (`frozen/bionz_x_a7c203_sim/`) | `9³` / `33³` Fit `ΔE00` (mean / P95 / max) | `10`-Scene `Ideal vs Sim` `ΔE00` | Key Regional Shifts (Ideal / BIONZ X Sim) |
| --- | --- | --- | --- | --- | --- |
| **`CLEAR v5.1`** (`CLEAR v5 Commercial` @ **75% JPEG Engine** = LR `100%`) | `HOANG_CLEAR_v5_Commercial_JPEG_33.cube` (`66272f58…f0a1bf`) | `mat3x3 = [1112,-82,-6; -69,1108,-15; 21,21,982]` (row-sum `1024`); `gamma[96]` (`0..4095`); `delta[1215]` (`617` non-zero, `[-41, 27]`, `0/0` rails) | `9³`: `0.979 / 2.271 / 4.554`<br>`33³`: `0.974 / 2.28 / 6.19` *(at 100%)* | `1.41` *(at 100%)* | **Skin:** `dL* +6.10, da* +3.10, db* −1.93` (Sim `db* −0.24`)<br>**Sky:** `+5.68 L*, +17.7% C*, dH −7.5°` (Sim `−8.9°`)<br>**Foliage:** `+4.96 L*, +18.4% C*, dH +9.5°` (Sim `+12.1°`)<br>**White:** `ΔC 0.84` (Sim `1.37`) |
| **`FL-inspired v5 Soft Film`** (`100%`, JPEG-ONLY) | `HOANG_FL_v5_SoftFilm_JPEG_33.cube` (`9b953a3b…f2395`) | `mat3x3 = [1063,33,-72; -36,1001,59; -14,124,914]` (row-sum `1024`); `gamma[96]` (`0..4095`); `delta[1215]` (`580` non-zero, `[-33, 27]`, `0/0` rails) | `9³`: `0.762 / 2.025 / 3.498`<br>`33³`: `0.793` | `—` (`ΔE00 vs Orig 3.55 / 3.97`) | **Skin:** `dL* +2.58, da* +0.32, db* −0.26` (Sim `+2.21, +0.11, −0.10`)<br>**Sky:** `+2.11 L*, +4.5% C*, dH −13.0°` (Sim `−14.9°`)<br>**Foliage:** `+0.07 L*, −17.1% C*, dH +7.5°` (Sim `+10.0°`)<br>**White:** `ΔC 0.65` (Sim `1.43`), `Fade = 0`, `neut_shd db* ≈ −0.33..−0.69` |
| *Contrast Ref: `FL v4 Balanced` (rejected in Phase 14)* | `FL_v4_Balanced_tables.json` | `mat3x3 = [1020,-10,14; 8,1011,5; 49,122,853]`; `delta[1215]` (`593` non-zero, `0/0` rails) | `9³`: `0.936 / 2.33 / 5.28`<br>`33³`: `0.946` | `1.63` | Illustrates **shadow/highlight split-tone** (`Shadow b* −5.84 → −4.86`, `Highlight b* +3.79 → +3.26`, `neut_shd db* = −7.77`, `White ΔC 4.18`), skin darkened `−5.03 / −6.57 L*`. |

**Critical hardware-ablation proof (`docs/PHASE13_CAMERA_PLUGIN_ASSESSMENT.md`):** Across the full `33³` (`35,937`-node) lattice:
- **`gamma` 1D alone:** `ΔE00 = 3.35` (`CLEAR v5`), `3.60` (`FL v4 Bal`), `3.64` (`FL v4 Sig`)
- **`gamma` + `3×3 CCM`:** `ΔE00 = 3.69` (`CLEAR v5`), `3.60` (`FL v4 Bal`), `3.36` (`FL v4 Sig`) — **a 3×3 matrix alone DOES NOT solve the error (even worsens `CLEAR v5` from `3.35 → 3.69`)!**
- **`gamma` + `3×3 CCM` + `5×9×9` `RefAdr` 3D LUT:** `ΔE00 = 0.97` (`CLEAR v5`), `0.95` (`FL v4 Bal`), `0.95` (`FL v4 Sig`) — **71.6%–73.7% of total color-shaping error resides exclusively in the non-linear 3D LUT!**

### 3.2 What Native `ILCE-7C` Menu Controls CAN Approximate

1. **Global WB & tint (`K`, `A–B`, `G–M`):** Linear diagonal gain `diag(k_R, k_G, k_B)` pre-tone-curve; shifts overall warmth/magenta balance uniformly across **all** luminance levels and neutrals.
2. **Global contrast / gamma slope (`Contrast ∈ [-3..+3]` in Creative Style; `Gamma`, `Black Level`, `Black Gamma`, `Knee` in Picture Profile):** Approximates monotonic 1D luminance curve (`S`-curve density, highlight shoulder, lifted black floor).
3. **Global saturation scaling (`Saturation ∈ [-3..+3]`):** Uniform radial scalar `s·(Cb, Cr)`.
4. **Mild highlight/shadow roll-off (`DRO Auto / Lv1–5` under `PP Off`):** Scene-adaptive achromatic shadow lift & highlight protection (unavailable when `Picture Profile` is active).
5. **Partial 6-axis chroma gain (`Picture Profile` `Color Depth R/G/B/C/M/Y ∈ [-7..+7]` + `Color Phase`):** Shifts chroma magnitude roughly per primary/secondary sector and rotates all hues uniformly — strictly richer than Creative Style, yet still **cannot** perform `PP` + `DRO` together or non-linear hue twists.

### 3.3 What Native `ILCE-7C` Creative Style Is Mathematically Incapable of Reproducing

Write Creative Style's color operator as a separable transform in `(Y, Cb, Cr)`:

$$T_{\text{CS}}(Y, C_b, C_r) = \bigl(\, g_{1\text{D}}(Y),\; s \cdot C_b,\; s \cdot C_r \,\bigr)$$

(plus a fixed preset LUT baked into Sony's `Clear`/`Portrait`/`Standard` firmware, and optional achromatic DRO gain $d(Y, \text{local})$). Its Jacobian with respect to hue angle $H = \operatorname{atan2}(C_r, C_b)$, chroma $C = \sqrt{C_b^2 + C_r^2}$, and luminance $Y$ satisfies:

$$\frac{\partial H_{\text{out}}}{\partial H_{\text{in}}} = 1, \qquad \frac{\partial H_{\text{out}}}{\partial Y} = 0, \qquad \frac{\partial C_{\text{out}}}{\partial H_{\text{in}}} = 0, \qquad \frac{\partial (C_b, C_r)_{\text{out}}}{\partial Y}\bigg|_{C=0} = (0, 0)$$

Every signature feature of `CLEAR v5.1` and `FL` violates at least one of those four hard invariants:

| Target Optical Property | Required Jacobian / Field Term | Why Native Creative Style Fails (and Even `PP` / Hardware Limits) |
| --- | --- | --- |
| **Opposite-sign Hue-vs-Hue twists** (`CLEAR v5`: sky `−7.5°` cyan **while** foliage `+9.5°` emerald; `FL v5 Soft Film`: sky `−13.0°` aqua **while** foliage `+7.5°` sage/olive) | Non-constant $\partial H_{\text{out}} / \partial H_{\text{in}}$ (changes sign by sector!) | Creative Style has $\Delta H \equiv 0$. Even `PP` `Color Phase` rotates **every** hue in the same direction. |
| **Selective Hue-vs-Sat separation** (`FL v5 Soft Film`: sky `+4.5% C*`, **foliage `−17.1% C*`**, skin neutral `+0.32 a* / −0.26 b*`, white `ΔC = 0.65`) | Large $\partial C_{\text{out}} / \partial H_{\text{in}}$ with near-zero neutral displacement | Global `Saturation` scales sky, foliage, and skin identically; raising blue/cyan pops foliage or pushes whites cyan. |
| **Pink-white skin separation with clean neutrals** (`CLEAR v5`: skin `dL* +6.10, da* +3.10, db* −1.93` **while** white dresses stay `ΔC = 0.84`) | Localized $\partial L_{\text{out}} / \partial H_{\text{in}} > 0$ and $(a^*, b^*)$ warp in `oC ∈ [0.025, 0.14]` with zero shift at `C = 0` | Global WB shift to remove yellow (`−db*`) shifts **white dresses blue**. Even BIONZ X's `5×9×9` `RefAdr` (`ΔC = 32/256 = 12.5%`) straddles skin between neutral node `0` and node `±32`, causing `Skin ΔE00 = 1.94–2.39` (`db*` shifts `−1.93 → −0.24` on `CLEAR`). |
| **Luminance-dependent split-toning & shadow fade** (film-like cool shadow / warm highlight, e.g., `FL v4` `Shadow b* −5.84`, `Highlight b* +3.79`) | Non-zero $\partial (C_b, C_r)_{\text{out}} / \partial Y\big|_{C=0}$ (violates neutral-axis invariance!) | **Mathematically impossible** with `WB` + `Contrast` + `Saturation` + any row-sum-`1024` `3×3 CCM` + 1D `gamma`. Even on `a7c_203` hardware `5×9×9` `RefAdr`, split-tone compresses into just 5 quantized `Y` knots (`0, 64, 128, 192, 256`, `i8`), retaining `~75–85%` of split-tone amplitude. |

**Degrees-of-Freedom (DOF) Summary:**

| Pipeline Class | Effective Color DOF | Non-Linear `3D` Coupling? | Gap vs `CLEAR v5.1` / `FL v5 Soft Film` |
| --- | :---: | :---: | --- |
| Native `ILCE-7C` Creative Style (`Contrast/Sat/Sharp` + WB Shift) | `~4–5` scalar knobs (+ fixed preset) | **NO** | **Irreducible:** `~3.35–3.64 ΔE00` residual before 3D terms (`PHASE13` ablation), wrong hue angles, no selective skin/foliage/sky decoupling |
| Native `ILCE-7C` Picture Profile (`Pro`/`Still` + `Color Depth/Phase` + `Knee/Gamma`) | `~12–14` 1D / 6-axis knobs | **NO** (no hue-vs-hue, no `Y`-split, `DRO` off) | **Partial improvement only** (`Color Depth` helps chroma magnitude; `Color Phase` cannot bend sky & foliage in opposite signs) |
| BIONZ X `CXD90045` Hardware Chain (`mat3x3` + `EC[96]` + `coef8` + `RefAdr 5×9×9`) | `1,328` parameters (`9 + 96 + 8 + 1,215`) | **YES** (coarse `5×9×9` `i8`) | **Sim-level gap `0.76–0.98 ΔE00` (`9³`/`33³`), `0/0` rails** — skin interpolates across `ΔC=12.5%` gap (`1.94–2.39 ΔE00` on `CLEAR`/`FL v4`); firmware path remains **FROZEN / NO-GO** |
| Offline PC `33³` Tetrahedral `.cube` LUT (`HOANG` Reference) | `107,811` float32 entries (`35,937 × 3`) | **YES** (high-res `33³`) | **0.00 ΔE00 reference** (PC / Lightroom / ACR / post-export workflow) |

---

## 4. Permissive OSS (`MIT/BSD/Apache`) Color-Evaluation Assets (`Look Lab` & `751K/sony-look-bridge`)

### 4.1 Validated MIT Assets (Offline Evaluation Only — Zero Firmware Writes)

#### A. `AlphaPrism-dev/look-lab` @ `bcf2698ecdce1bf48ee854095ffafd8e548d8da4` (**MIT**)

| Module / Path | Size | Offline Color-Evaluation Utility |
| --- | ---: | --- |
| `apps/isp-studio/Cargo.toml` | `791 B` | Rust workspace manifest (MIT, `image 0.25`, `serde`, `toml`, `crc32fast`). |
| `apps/isp-studio/crates/bionz-core/src/lib.rs` (+ crate) | `4,202 B` | Canonical BIONZ X stage catalog (`stage_catalog` badges `V`/`M`/`A`), `apply_ycc`, `ycc_to_rgb`, `matrix_codes`, `OraclePreset`, `Profile`. |
| `apps/isp-studio/crates/bionz-fit/src/lib.rs` | `71,668 B` | Decomposes `.cube` LUT or parametric `Recipe` onto BIONZ X hardware constraints (`mat3x3`, `EC[96]`, `coef8` closed-form 8-sector Q10 solver `fit_coef8`, `5×9×9` `RefAdr`); outputs `FitReport` (`clamped_nodes`, `at_rail_nodes`, `mean/p95/max ΔE00`). |
| `apps/isp-studio/crates/bionz-preset/src/lib.rs` | `105,009 B` | `.bzlook` / `.cube` / `.a6lt` loader, `fit_coef8_from_refadr`, `derive_target_table`. *(Note: **EXCLUDE** `smod_v2` `.mod` binary emitter under `FIRMWARE ENGINEERING: FROZEN`!)* |
| `apps/isp-studio/crates/bionz-compare/src/lib.rs` | `31,878 B` | **Ready-to-use evaluation harness:** exact `delta_e2000` (`CIEDE2000`), phase-correlation + 1-px SAD image alignment, SHA-256-pinned JSON `Receipt`, and explicit `promotes_badge: bool` guard preventing synthetic pairs from masquerading as camera observations. |
| `apps/isp-studio/crates/bionz-cli/src/main.rs` | `94,940 B` | Headless offline `render` / `compare` / `cube-smod` CLI (used in Phase 13 with bit-exact `0.0000000` Rust↔Python oracle parity). |
| `apps/lut-converter/README.md` | `12,121 B` | LUT conversion utilities documentation. |

- **Critical caveat:** Built-in `.bzlook` presets currently carry **`a6400` sensor tables** (not calibrated `ILCE-7C` sensor tables — see `E0888` §5.4 baseline `Stock dE00 = 4.990`). Use `look-lab` strictly for **relative hardware-constraint simulation and `CIEDE2000` / alignment auditing**, NOT as an absolute `ILCE-7C` sensor ground truth.

#### B. `751K/sony-look-bridge` @ `02cec23dd48efeb5f9c7a951fd8aca90331dd423` (**MIT**)

| Module / Path | Size | Offline Color-Evaluation Utility |
| --- | ---: | --- |
| `sonylook/sony_decode.py` | `16,409 B` | Full end-to-end reference Python ARW decode orchestrator (`highlights="camera"` vs `"edit"` toggle). |
| `sonylook/sony_frontend.py` | `15,717 B` | Black-level subtraction, 14-bit scaling, WB mode interpolation (`K`/tint/preset/`EV`). |
| `sonylook/sony_look.py` | `12,108 B` | `LinearMatrix16` (`0x780f` hue-indexed linear + quadratic matrix w/ WB blending) and `MainGamma` (`0x7805/0x7806` + 37-curve family). |
| `sonylook/sony_ycc.py` & `sonylook/sony_ycc_stages.py` | `5,018 B` / `26,982 B` | Exact `RGB2YCC` 4-quadrant shear/gain (`p0..p7`), `AreaComp`, `ChromaSuppress`, `YGamma` (knee + `Fade`), `HueSaturation`, `3DLut` trilinear apply, BT.601 `YCC2RGB`. |
| `sonylook/sony_dro.py` | `17,908 B` | Decoupled `dro_model="camera"` (28 half-stop bins, `σ=2.3`) vs `"edit"` local luminance operator — essential for separating DRO gain from look color in test photos. |
| `sonylook/sony_sscs.py`, `sony_effect.py`, `sony_tonecurve.py`, `sony_export.py` | `4,820`–`7,290 B` | Highlight desaturation control (`SSCS`), B&W/Sepia effect, tone curve, ICC export. |
| `sonylook/warm_780f.json`, `fluor_780f.json` | `3,909 B` ea. | Reference α7 V Warm/Fluorescent `LinearMatrix16` tables demonstrating illuminant-dependent look drift (`1.7–2.3 ΔE00` between `2600K` Warm & Daylight!). |
| `camera_raw/acr_look.py` | `7,934 B` | **Weighted least-squares (WLS) tetrahedral `RGBTable` fitting** (300k log-luma / low-sat weighted samples; cuts `FL2` p99 error from `1.49 → 1.09` 8-bit levels). |
| `camera_raw/acr_auto.py` & `camera_raw/acr_input.py` | `12,855 B` / `11,316 B` | Multi-illuminant WB-adaptive `HueSatMap` DNG fitting (`4150K`/`5500K` + DNG 1.6 triple-illuminant) & soft-clip curve inversion (`gu / (1+(gu)^p)^(1/p)`). |
| `capture_one/c1_encoding.py` & `dxo/dxo_model.py` | `5,350 B` / `5,042 B` | Capture One `49³` ICC / DxO PhotoLab highlight-recovery models for cross-app offline parity verification. |

- **Critical caveat:** Reverse-engineered on **Imaging Edge Edit 4.0/4.1 + α7 V** (Creative Look `0x780f`). **Do NOT plug α7 V tables directly onto `ILCE-7C` `.ARW`** (different sensor CFA & pre-Creative Look format). Reuse its **mathematical methods** (WLS tetrahedral fitting, `camera` vs `edit` DRO model check, `SSCS`/`ChromaSuppress` highlight ablation, WB-mired transition audit).

### 4.2 Quarantined / Excluded Repositories (Zero Code Reuse)

| Repository | Commit SHA | Status / License | Exclusion Reason |
| --- | --- | --- | --- |
| `tinthien7918/ABayCine` | `7a555d9c…` | **`LICENSE_CONFLICT_HOLD`** | `LICENSE` contains **GPL-3.0**, whereas `README.md`/`NOTICE` assert MIT and bundle **PolyForm Noncommercial 1.0.0** `.mod` binaries (`waisiwei17`/`yyffqq261020-yu`) plus a GPL kernel module (`kernel/cine_venc.c`). Observations only; **zero code copy**. |
| `waisiwei17/sony-a7c-open-plugin` | `8f047b5b…` | **PolyForm Noncommercial 1.0.0** | Explicitly forbids commercial use (studio photography tooling is commercial) and targets FW `2.00` only. Observations only; **zero code copy**. |
| `AlphaPrism-dev/prism-research` firmware/mod emitter code | `c9acb6db…` | MIT (research docs allowed) | Mod-loader / `/dev/mem` / `smod_v2` emitters excluded under `FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0`. |

### 4.3 Concrete Offline Next-Step Method (Zero Camera Risk)

Using **only MIT assets above + stock `ILCE-7C` `RAW + OOC JPEG` captures** (zero USB, zero mods):
1. Shoot a **ColorChecker** with **stock `ILCE-7C`** at **fixed `ISO 100`**, `DRO Off` vs `DRO Auto`, `2600K / 4200K / 6500K` custom WB, comparing **best-effort native Creative Style vs `PP` (`Pro`/`Still` + `Color Depth`)** directly against our frozen PC renders (`CLEAR v5.1` `75%` and `FL-inspired v5 Soft Film` `100%`).
2. Score patches with **`bionz-compare::delta_e2000`** (SHA-256-bound `Receipt`, separate skin / sky / foliage / white-neutral / shadow-neutral buckets — never single frame-averaged chroma!).
3. Quantify empirically on `ILCE-7C` whether OOC JPEG suppresses highlights via `SSCS`/`ChromaSuppress` (`751K` §10.3 protocol at `−2..+2 EV`) and whether `DRO Auto` curve inversion improves match error for backlit portrait delivery.
4. For PC RAW-match profiles (`CLEAR v5.1`), apply **`751K/camera_raw/acr_look.py`** WLS tetrahedral fitting and mired-interpolated multi-illuminant `HueSatMap` evaluation to reduce residual `FL`/`CLEAR` interpolation error without breaking `COLOR DESIGN FREEZE`.
