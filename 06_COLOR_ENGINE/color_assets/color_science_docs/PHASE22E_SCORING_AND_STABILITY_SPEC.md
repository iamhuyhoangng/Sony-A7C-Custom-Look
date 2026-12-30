# Phase 22E — Portrait Scoring & Stability Specification

**Evidence level:** LEVEL B OFFLINE SIMULATION CANDIDATE  
**Barriers:** `OFFLINE R&D: ACTIVE | COMMUNITY RESEARCH: ACTIVE | COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0`

## 1. Purpose and non-goals

This scorer locks an independent, portrait-first measurement ruler before conservative candidates are evaluated in 22E.2. It does not select a winner from full-frame ΔE00 alone, does not prove real-camera safety/quality, and does not tune on the old hold-out. Tuning and hold-out are always reported separately. The old hold-out is diagnostic only; continuing to tune against it is prohibited.

## 2. Fixed weights

| Component | Weight | ROI mapping |
|---|---:|---|
| Skin tone & facial reproduction | 35% | `face_skin` |
| Cross-scene color consistency | 20% | per-scene portrait-core error distribution |
| White clothing & highlight preservation | 15% | `white_dress`, `highlight`, highlight-clipping excess |
| Eyes, hair & shadow detail | 10% | `eyes_hair`, `shadow`, detail-gradient ratio, shadow-clipping excess |
| Foliage & pine forest | 10% | `greenery_pine_forest`, positive-chroma/neon penalty |
| Sky reproduction | 5% | `sky` |
| Natural atmosphere & sunlight | 5% | `backlight`, lightness-balance penalty |

Weights sum to exactly 100%.

## 3. Input contract

Primary input is the existing `color_qa_metrics.csv` schema. Required columns:

`scene_id, split, look, variant, evidence_level, region, status, delta_e00_median, delta_e00_p95, delta_l_median, delta_c_median, delta_h_deg_median, highlight_clip_ref_pct, highlight_clip_tested_pct, shadow_clip_ref_pct, shadow_clip_tested_pct, detail_gradient_ratio_tested_over_ref`.

A configuration is `(look, variant)`. In the 22C file this yields four real configurations: CLEAR baseline, CLEAR candidate, FL baseline, FL candidate. “Baseline William” therefore appears in two look-specific reference contexts and must not be pooled into one synthetic configuration.

Only rows with `status=MEASURED` and finite metrics contribute. Other rows are missing evidence, never imputed.

## 4. Normalization

For each measured ROI row, separate component error is

```text
component_error = sqrt((ΔL*/2)^2 + (ΔC*/3)^2 + (Δh°/6)^2)
row_error = 0.55*ΔE00_median + 0.25*ΔE00_p95 + 0.20*component_error
row_score = 100*exp(-row_error/4)
```

Thus every ROI is normalized to 0–100 before aggregation; lower error gives a higher score. ΔL*, ΔC*, and Δh° remain separately reported, so a good ΔE00 cannot hide a lightness, saturation, or hue failure.

Additional bounded penalties, subtracted after normalization:

- Highlight excess: `min(30, 2.0*max(0, tested-highlight% - reference-highlight%))`.
- Shadow excess: `min(30, 2.0*max(0, tested-shadow% - reference-shadow%))`.
- Detail-ratio distortion: `min(20, 20*abs(log(tested/reference)))` for eyes/hair/shadow.
- Foliage neon/oversaturation: if median ΔC* > 2, `min(15, 2*(ΔC*-2))`.
- Atmosphere flatness/lightness imbalance: `min(15, 1.5*abs(ΔL*_median))` on `backlight`.

Scores are clipped to 0–100.

## 5. Worst-case aggregation

For a component with scene scores `s_i`:

```text
component_score = 0.55*mean(s_i) + 0.25*median(s_i) + 0.20*min(s_i)
```

The explicit 20% minimum term is the worst-case penalty. A configuration with a good mean but one collapsed scene cannot hide that scene.

Cross-scene consistency uses per-scene portrait-core error, defined as the mean ΔE00 median across measured non-`full_frame` ROIs in that scene:

```text
consistency_error = mean(core_error) + 0.75*SD(core_error)
                    + 0.50*max(0, worst(core_error)-mean(core_error))
consistency_score = 100*exp(-consistency_error/4)
```

This penalizes both dispersion and worst-case distance from the mean.

## 6. Missing ROI and coverage

- If a component has no measured ROI in a split, status is `MISSING_ROI`, score is blank, its weight is removed, and remaining weights are renormalized proportionally.
- Coverage is reported as measured scene-ROI slots divided by expected scene-ROI slots for that component and split.
- Partial coverage does not create synthetic values. The score uses measured scenes only and the coverage percentage travels with the result.
- Skin is always relative to each scene's reference/target. There is no fixed Lab skin coordinate and no attempt to force different people/scenes to one skin color.

## 7. Stability audit

For every configuration, split, and evidence level, output:

1. Mean portrait-core ΔE00 median.
2. Median portrait-core ΔE00 median.
3. Standard deviation.
4. Worst-case portrait-core ΔE00 and worst scene name.
5. Mean full-frame shadow clipping %.
6. Mean full-frame highlight clipping %.
7. Skin hue drift: mean signed and mean absolute Δh° on measured `face_skin`.
8. Skin chroma drift: mean signed and mean absolute ΔC* on measured `face_skin`.

Automatic warnings:

- `WORST_CASE_COLLAPSE`: worst portrait-core ΔE00 > 6 or any critical component (skin, consistency, white/highlight) score < 35.
- `HIGH_DISPERSION`: core-error SD > 1.5.
- `SHADOW_CLIPPING`: mean full-frame shadow clipping > 2% or any scene > 5%.
- `HIGHLIGHT_CLIPPING_EXCESS`: any full-frame highlight excess over reference > 2 percentage points.
- `SKIN_HUE_DRIFT`: mean absolute face-skin Δh° > 8°.
- `SKIN_CHROMA_DRIFT`: mean absolute face-skin ΔC* > 5.
- `LOW_COVERAGE`: any weighted component coverage < 60% or `MISSING_ROI`.

Warnings are diagnostic gates, not proof of real-camera behavior. S05 sky, S06 backlight/shadow clipping, and S08 high-ISO/dark-region behavior must be inspected explicitly in every baseline/candidate report.

## 8. Anti-overfit rule

- `tuning` and `holdout` are separate rows; no pooled headline score.
- The old hold-out must not be used for further recipe tuning.
- A candidate may be compared on the old hold-out only as a locked diagnostic. Any new tuning requires a new, untouched hold-out for confirmation.
- Evidence remains Level B offline simulation candidate until independently measured at a higher evidence level. Real camera remains NO-GO.
