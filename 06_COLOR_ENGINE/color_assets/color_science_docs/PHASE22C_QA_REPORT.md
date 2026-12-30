# Phase 22C — Independent Color Science QA Report (Nhịp 22.2)

> **Evidence level B only — Offline Simulation, CANDIDATE.** Sony Imaging Edge Desktop Edit is not installed; no Level A render and no Level C ILCE-7C FW 2.03 JPEG was measured. Nothing here is a real-camera acceptance claim.
>
> `OFFLINE R&D: ACTIVE | COMMUNITY RESEARCH: ACTIVE | COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0`

## 1. Inputs and measurement lock

- Audited sequentially from Antigravity: `PHASE22B_NATIVE_RECIPE_REPORT.md`, `PHASE22A_COLOR_SCIENCE_E0888.md`, `native_recipe_optimizer.py`, `recipes_candidate.json`, then 16 comparison PNG strips one at a time.
- Each strip contains Stock | Baseline | Candidate | Target panels. Muse extracted Baseline/Candidate/Target at the documented geometry (460 px panels, 10 px gaps, 102 px header+label) and excluded the bottom 30 px uniformly from all roles to remove the Level-B watermark pill. No QA resize, auto-exposure, auto-WB, histogram stretch or colour correction was applied.
- Important resolution caveat: Antigravity evaluated at 900 px long edge but rendered presentation panels at 460 px wide with Lanczos. Phase 22C therefore independently measures the delivered 460 px panels, not the internal 900 px arrays and not 6000×4000 camera JPEGs.
- PNG panels carry **no embedded ICC** (byte-verified), EXIF orientation 1, 8-bit. Declared colour space is sRGB from the optimizer RGB pipeline; absent ICC is recorded in the manifest rather than invented.
- `phase22c_manifest.json` was hash-locked before scoring: SHA-256 `e893a2e29372461ac5b9fa2414f31b6584a2f00c72366edb8b4ccec4ea751cc6`. Tuning = S01,S02,S03,S05,S06; hold-out = S04,S07,S08. Eight ROIs were locked from Reference panels; absent categories are `null` (`ROI_NOT_APPLICABLE_OR_UNLOCKED`), not substituted.
- Harness self-test: Sharma CIEDE2000 pair #1 = `2.042460` (required `2.0425 ± 0.0002`); identical-image max ΔE00 = 0; detail ratio = 1.
- Output: 288 metric rows (2 looks × 2 variants × 8 scenes × full-frame/8 ROI statuses), cross-scene summary separated by look/variant/split/region, HTML with embedded 1:1 Target|Baseline|Candidate crops, and 174 crop PNGs.

## 2. Audit of 22B optimizer and hold-out separation

### Hold-out leakage verdict: no parameter-search leakage found

- `TUNING_IDS=(S01,S02,S03,S05,S06)` and `HOLDOUT_IDS=(S04,S07,S08)` are hard-coded.
- Stage 1–3 search calls `fast_tuning_objective(tuning_scenes, ...)` only; `main()` loads 160 px optimization bundles for tuning scenes only before selecting CLEAR/FL winners.
- Hold-out scenes are loaded afterwards for 900 px evaluation, sensitivity reporting and comparison strips. That is legitimate locked-candidate evaluation.
- Residual human-selection risk: the report highlights a near-tie FL alternative (`Light C0 S+1 Sh-2, WB B2.5/M1.5, DRO Auto`) after seeing hold-out/sensitivity results. If that alternative is promoted because of hold-out behaviour, hold-out stops being untouched model-selection evidence and the claim must be downgraded or a new hold-out used. The declared winners themselves were selected on tuning only.

### Model/circularity risks (material)

1. **Same-model circularity:** `STYLE_PARAMS`, WB gains (`k_ab=0.030`, `k_gm=0.026`), DRO tone/local-envelope curves, saturation behaviour and hue-window skin/foliage/sky/flower shifts are hand-built approximations. The optimizer searches inside that model, renders Candidate panels with the same model, and 22C measures those panels. Independent ΔE00 arithmetic confirms internal consistency and tuning→hold-out generalisation *within the simulator*; it cannot validate Sony BIONZ X behaviour.
2. **Baked-JPEG differential inverse is ill-posed:** inputs are 8-bit OOC JPEGs already baked with Portrait style, WB shift, DRO Auto, NR/sharpening and clipping. Reading MakerNote `0x2026` prevents naive double WB shift, but clipped channels, JPEG chroma subsampling, local DRO/NR and highlight roll-off cannot be inverted exactly. The simulator's separable WB→tone→hue-window→saturation→sharpness differential is therefore an approximation, especially in backlight/highlight/shadow.
3. **DRO Auto is estimated, not read:** effective Auto level is inferred from image statistics. On a real A7C, DRO is scene-adaptive and interacts with metering/ISO/NR; a fixed Lv4/Lv5 substitution may not reproduce the modelled lift.
4. **Hue windows can imitate LUT locality that the menu may not have:** skin/foliage/sky hue/chroma deltas in `STYLE_PARAMS` give Creative Styles local behaviour beyond a proven global menu transform. This is the largest reason Level-B ΔE00 may look better than a real Style Box.
5. **No EV in search space:** optimizer uses DRO Lv4/Lv5 partly as exposure lift. Real shooting may reach the target brightness more cleanly with exposure compensation + DRO Auto, with different noise/highlight trade-offs.

### DRO Lv4/Lv5 + Light Saturation +3 real-camera risks

- CLEAR candidate (`Light C0 S+3 Sh-1, WB B2.5/M1.5, DRO Lv4`) stacks maximum saturation on an already bright style. Risks: skin chroma/hue overshoot under warm light, white-dress colour contamination, foliage/sky channel clipping, and reduced highlight headroom.
- DRO Lv4/Lv5 can lift shadow noise (notably S08 ISO 3200-type scenes), flatten backlight contrast, create local halos/veiling, and brighten skin/dress unevenly. Sony's own guidance warns high DRO may increase shadow noise.
- In 22C panels, CLEAR Candidate full-frame shadow clipping rises versus Baseline on tuning (mean scene rate 0.48% → 1.58%, driven by S06 1.60% → 7.18%) despite DRO lift, showing the model's tone/saturation stack can crush some dark regions while lifting others. FL Candidate shadow clipping falls (tuning 0.48% → 0.01%; hold-out 0.29% → 0.18%) but highlight/skin brightness bias rises.
- These are panel diagnostics, not noise measurements. Real A7C bracketing must inspect 100% shadow noise, hair/skin texture, white-dress folds and backlight halos before any recipe is trusted.

### 22A cross-check

22A correctly separates `1024×680` Live View E0888 evidence from `6000×4000` card JPEG: different ISP branches/parameter structs, binned readout, chroma subsampling, spatial DRO/NR/detail stages, asynchronous relaxation and unverified SD-write persistence. It also identifies the mathematical gap: native WB/Contrast/Saturation/DRO cannot reproduce local HSL/3D-LUT hue rotation, pink-white skin separation with neutral whites, or luminance-dependent split-toning. Phase 22C agrees; Level-B recipe scores do not close that gap.

## 3. Independent 22C results (Level B panels)

Values below are mean of scene-level ΔE00 **means** (comparable to Antigravity's mean ΔE00), with mean of scene medians in parentheses. Lower is closer to target.

| Look / split | Baseline ΔE00 mean (median) | Candidate ΔE00 mean (median) | Change in mean |
|---|---:|---:|---:|
| CLEAR tuning | 4.470 (4.652) | **2.473 (2.048)** | −44.7% |
| CLEAR hold-out | 3.907 (4.156) | **1.830 (1.624)** | −53.2% |
| FL tuning | 3.658 (3.528) | **2.915 (2.656)** | −20.3% |
| FL hold-out | 2.321 (2.312) | **1.926 (1.833)** | −17.0% |

These closely reproduce Antigravity's 900 px means (CLEAR 2.421/1.796; FL 2.847/1.908) after 460 px panel presentation, supporting arithmetic reproducibility while preserving the Level-B caveat.

### Regional ΔE00 mean (scene-mean average)

| Look / split / region | n | Baseline | Candidate | Reading |
|---|---:|---:|---:|---|
| CLEAR tuning face_skin | 5 | 3.505 | 2.453 | Improves, still material skin gap |
| CLEAR hold-out face_skin | 2 | 2.939 | 2.045 | Generalises in-model |
| CLEAR tuning white_dress | 2 | 3.772 | 1.775 | Strong improvement |
| CLEAR hold-out white_dress | 1 | 3.837 | 1.858 | Single-scene evidence |
| CLEAR tuning sky | 3 | 4.202 | 2.507 | S05 hue wall remains |
| CLEAR hold-out sky | 1 | 3.133 | 1.610 | Night sky only |
| CLEAR tuning greenery | 5 | 4.644 | 2.833 | Largest residual region |
| CLEAR hold-out greenery | 3 | 5.372 | 2.563 | Improves, still >2.5 |
| FL tuning face_skin | 5 | 3.333 | 3.017 | Weak skin gain; S05 tiny face/sky scene inflates |
| FL hold-out face_skin | 2 | 1.724 | 1.486 | Modest gain |
| FL tuning white_dress | 2 | 2.502 | 2.163 | Modest gain |
| FL hold-out white_dress | 1 | 2.124 | 1.600 | Single-scene evidence |
| FL tuning sky | 3 | 4.525 | 3.519 | Weakest FL region |
| FL hold-out sky | 1 | 1.818 | 1.479 | Night sky only |
| FL tuning greenery | 5 | 3.660 | 3.108 | Residual foliage chroma/hue gap |
| FL hold-out greenery | 3 | 3.852 | 2.969 | Still near 3 |

### Eight-region and seven-metric reading

- **Face/skin:** CLEAR improves clearly; FL improves only modestly. Candidate skin ΔL* median bias becomes positive (CLEAR tuning +0.56, hold-out +0.88; FL tuning +0.82, hold-out +1.14), so brightness is bought with DRO/saturation and may look washed or noisy on camera.
- **Eyes/hair:** CLEAR ΔE00 mean tuning 3.810→2.283, hold-out 3.684→2.082. FL tuning 3.166→2.727, hold-out 2.103→1.680. Detail gradient ratios stay near 0.93–0.99, but 460 px panels cannot prove hair/eye texture or NR behaviour.
- **White dress:** CLEAR is the strongest regional win; FL is modest. White-dress highlight clipping in locked ROIs is 0.00% for both variants, but ROI choice avoids the brightest specular folds and panel downscaling hides texture loss.
- **Greenery/pine:** residual ΔE00 remains high for both looks. FL foliage ΔC* median stays strongly positive (tuning +2.97, hold-out +4.10), i.e. too saturated versus FL target; CLEAR foliage ΔC* moves closer to zero.
- **Sky:** S05 is the failure case (CLEAR Candidate full-frame mean 3.36; FL 5.47). Native controls cannot reproduce the LUT's local cyan-teal sky rotation without disturbing skin/foliage. Hold-out sky is only S08 night sky, so sky generalisation is weak evidence.
- **Backlight:** tuning-only ROI set (S01,S02,S03,S05,S06). CLEAR mean 4.347→2.478; FL 4.021→3.309. No hold-out backlight ROI exists, so backlight generalisation is unverified.
- **Highlight:** CLEAR mean tuning 5.069→2.743, hold-out 3.874→1.558. FL tuning 3.985→3.203, hold-out 2.188→1.981. FL highlight ΔL* median bias is positive (+1.14 tuning, +1.07 hold-out), consistent with DRO Lv5 over-lift.
- **Shadow:** CLEAR mean tuning 2.575→1.829, hold-out 3.714→1.603; FL tuning worsens 1.954→2.111 while hold-out improves 2.130→1.647. Shadow detail ratios are below 1, and panel metrics do not measure shadow noise.
- **ΔL*/ΔC*/Δh°:** Baseline CLEAR is systematically dark (full-frame ΔL* median ≈ −3.90 tuning, −4.61 hold-out); Candidate centres it (−0.42/−0.33). FL Candidate overshoots bright (+0.87/+0.93). Hue medians are small full-frame but regional hue errors persist in sky/foliage/white dress.
- **Clipping/detail:** full-frame highlight clipping is dominated by S06 sun; CLEAR Candidate tuning 3.10% vs Baseline 2.76%, FL 2.72% vs 2.76%. Detail gradient ratio improves toward 1 for CLEAR (0.915→0.972 tuning; 0.929→0.974 hold-out) and FL (0.963→0.975; 0.980→0.980), but this is gradient magnitude on downscaled panels, not proof of real detail/NR.
- **Cross-scene stability:** Candidate full-frame median-ΔE00 SD falls versus Baseline (CLEAR tuning 1.436→0.862, hold-out 0.660→0.187; FL tuning 2.188→1.593, hold-out 0.310→0.193). S05 remains an outlier, especially FL.

## 4. Verdicts

### CLEAR Native Candidate — Level B promising, not camera-accepted

`Light C0 S+3 Sh-1, WB B2.5/M1.5, DRO Lv4` is the stronger Level-B candidate: large tuning and hold-out gains, centred ΔL*, strong white-dress/highlight improvement. Remaining gaps are greenery/sky hue, skin ΔE00 around 2.0–2.5, S05 sky, S06 shadow clipping, and unmeasured DRO/saturation noise/texture risk. Verdict: **CANDIDATE for Level A/real-camera bracketing only**.

### FL Native Candidate — Level B modest, DRO Lv5 questionable

`Clear C-1 S-1 Sh-2, WB B2.5/M1.5, DRO Lv5` improves full-frame ΔE00 but much less than CLEAR, overshoots brightness, leaves foliage over-saturated and sky/skin gaps, and worsens tuning shadow ΔE00. The near-tie `Light C0 S+1 Sh-2, DRO Auto` alternative is technically attractive for noise risk, but promoting it now would be post-hold-out model selection. Verdict: **CANDIDATE with reservations; do not prefer DRO Lv5 without Level A/camera evidence**.

### Distance to HOANG Creative Look target

Native Sony menu controls approximate global brightness/WB/saturation but cannot reproduce local LUT behaviour: cyan-teal sky rotation, foliage desaturation/hue control independent of skin, pink skin with neutral white dress, split-toning/fade, and highlight roll-off. Best Level-B candidates still sit around ΔE00 mean 1.83–2.92 full-frame and higher in sky/greenery/skin regions. That is a useful in-camera starting recipe, not equivalence to HOANG CLEAR/FL.

## 5. Required next evidence

1. Level A: install Sony Imaging Edge Desktop Edit only by William's manual decision, render ARW copies with Baseline/Candidate/near-tie recipes, repeat 22C without changing ROIs/split.
2. Level C: bracket on ILCE-7C FW 2.03 with fixed exposure/WB/ISO scenes including skin, white dress, sky/foliage, backlight, high-ISO shadow; inspect 100% noise/texture/clipping and card JPEGs.
3. Keep Picture Profile/Picture Effect Off and non-iAuto mode for Creative Style/DRO validity.
4. Do not tune further on S04/S07/S08 if hold-out claims are to remain valid.
