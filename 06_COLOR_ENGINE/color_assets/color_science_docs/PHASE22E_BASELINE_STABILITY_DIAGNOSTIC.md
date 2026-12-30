# Phase 22E Baseline Stability Diagnostic

**Evidence:** LEVEL B OFFLINE SIMULATION CANDIDATE. **Real camera: NO-GO.**

Source: `color_qa_metrics.csv`. Tuning and old hold-out are separate; the old hold-out is diagnostic only and must not be used for further tuning.

Configuration note: the CSV contains four real `(look, variant)` configurations. Baseline William appears in CLEAR and FL reference contexts; it is not pooled.

## Seven-weight scores

| Config | Split | Total | Skin 35 | Consistency 20 | White/HL 15 | Eyes/Hair/Shadow 10 | Foliage 10 | Sky 5 | Atmosphere 5 | Coverage note |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| Baseline William (CLEAR context) | holdout | 36.91 | 42.94 | 34.95 | 31.29 | 35.44 | 25.06 | 46.02 | MISSING_ROI | sky 33%, atmosphere 0% |
| Baseline William (CLEAR context) | tuning | 32.74 | 37.35 | 30.34 | 24.13 | 40.21 | 28.82 | 38.43 | 23.06 | OK |
| CLEAR Candidate 22B | holdout | 59.33 | 57.86 | 59.03 | 65.05 | 62.32 | 49.50 | 67.34 | MISSING_ROI | sky 33%, atmosphere 0% |
| CLEAR Candidate 22B | tuning | 50.35 | 49.75 | 53.27 | 45.82 | 56.93 | 45.81 | 53.17 | 49.52 | OK |
| Baseline William (FL context) | holdout | 54.13 | 63.48 | 51.39 | 51.94 | 56.33 | 23.49 | 63.13 | MISSING_ROI | sky 33%, atmosphere 0% |
| Baseline William (FL context) | tuning | 37.92 | 45.28 | 26.23 | 35.64 | 49.06 | 29.67 | 39.04 | 33.14 | OK |
| FL Candidate 22B | holdout | 60.91 | 68.05 | 57.51 | 60.79 | 64.60 | 35.65 | 68.10 | MISSING_ROI | sky 33%, atmosphere 0% |
| FL Candidate 22B | tuning | 42.41 | 47.09 | 33.37 | 43.00 | 50.48 | 35.37 | 44.22 | 40.12 | OK |

## Stability audit

| Config | Split | Mean | Median | SD | Worst (scene) | Shadow clip mean/worst % | Highlight clip mean/worst % | Skin Δh signed/abs° | Skin ΔC signed/abs | Skin ΔL | Warnings |
|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---|
| Baseline William (CLEAR context) | holdout | 3.907 | 4.006 | 0.241 | 4.141 (S04) | 0.292/0.529 | 0.063/0.175 | 3.28/3.28 | -0.43/0.43 | -2.29 | WORST_CASE_COLLAPSE;LOW_COVERAGE |
| Baseline William (CLEAR context) | tuning | 3.607 | 3.464 | 0.704 | 4.878 (S05) | 0.479/1.599 | 2.761/12.788 | -0.40/4.90 | -1.80/2.95 | -2.35 | WORST_CASE_COLLAPSE;HIGHLIGHT_CLIPPING_EXCESS |
| CLEAR Candidate 22B | holdout | 1.741 | 1.748 | 0.271 | 2.069 (S04) | 0.636/1.132 | 0.083/0.186 | 1.30/1.49 | 0.30/0.30 | 0.88 | LOW_COVERAGE |
| CLEAR Candidate 22B | tuning | 2.097 | 2.147 | 0.272 | 2.534 (S05) | 1.584/7.184 | 3.097/13.802 | -2.67/6.68 | -0.21/1.96 | 0.56 | SHADOW_CLIPPING;HIGHLIGHT_CLIPPING_EXCESS |
| Baseline William (FL context) | holdout | 2.409 | 2.556 | 0.225 | 2.580 (S04) | 0.292/0.529 | 0.063/0.175 | 1.15/1.15 | -0.03/0.03 | -0.85 | LOW_COVERAGE |
| Baseline William (FL context) | tuning | 3.018 | 2.417 | 1.354 | 5.658 (S05) | 0.479/1.599 | 2.761/12.788 | 0.98/8.81 | -0.11/0.61 | -0.90 | WORST_CASE_COLLAPSE;HIGHLIGHT_CLIPPING_EXCESS;SKIN_HUE_DRIFT |
| FL Candidate 22B | holdout | 1.934 | 2.088 | 0.245 | 2.125 (S04) | 0.182/0.545 | 0.061/0.170 | 0.27/0.32 | -0.66/0.66 | 1.14 | LOW_COVERAGE |
| FL Candidate 22B | tuning | 2.643 | 2.529 | 1.063 | 4.542 (S05) | 0.011/0.035 | 2.723/12.457 | -1.86/8.48 | -0.08/1.07 | 0.82 | WORST_CASE_COLLAPSE;HIGHLIGHT_CLIPPING_EXCESS;SKIN_HUE_DRIFT |

## S05 / S06 / S08 diagnostic detail

ΔL*, ΔC*, and Δh° are signed medians relative to each scene reference. Missing rows remain missing.

| Scene | Split | Config | ROI | Status | ΔE00 med | ΔL* | ΔC* | Δh° | Shadow clip % | Highlight clip % |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|
| S05 | tuning | Baseline William (CLEAR context) | backlight | MEASURED | 5.560 | -4.900 | -0.026 | 8.663 | 0.000 | 0.000 |
| S05 | tuning | Baseline William (CLEAR context) | face_skin | MEASURED | 7.902 | -4.476 | -10.690 | 5.719 | 0.000 | 0.000 |
| S05 | tuning | Baseline William (CLEAR context) | full_frame | MEASURED | 6.776 | -4.654 | -3.962 | 5.425 | 0.125 | 0.000 |
| S05 | tuning | Baseline William (CLEAR context) | highlight | MEASURED | 4.782 | -4.885 | -0.265 | 5.292 | 0.000 | 0.000 |
| S05 | tuning | Baseline William (CLEAR context) | shadow | MEASURED | 2.191 | -2.179 | -2.627 | 1.016 | 0.000 | 0.000 |
| S05 | tuning | Baseline William (CLEAR context) | sky | MEASURED | 8.257 | -4.649 | -12.744 | 4.962 | 0.000 | 0.000 |
| S05 | tuning | Baseline William (CLEAR context) | white_dress | MEASURED | 2.212 | -2.469 | -1.838 | 1.030 | 0.000 | 0.000 |
| S05 | tuning | CLEAR Candidate 22B | backlight | MEASURED | 2.889 | -0.030 | -1.231 | 5.673 | 0.000 | 0.000 |
| S05 | tuning | CLEAR Candidate 22B | face_skin | MEASURED | 4.430 | -0.490 | -4.998 | 4.697 | 0.000 | 0.000 |
| S05 | tuning | CLEAR Candidate 22B | full_frame | MEASURED | 3.743 | -0.183 | -2.970 | 4.333 | 0.080 | 0.001 |
| S05 | tuning | CLEAR Candidate 22B | highlight | MEASURED | 1.561 | -0.226 | -0.044 | 3.841 | 0.000 | 0.000 |
| S05 | tuning | CLEAR Candidate 22B | shadow | MEASURED | 1.562 | 1.069 | -0.359 | 0.984 | 0.000 | 0.000 |
| S05 | tuning | CLEAR Candidate 22B | sky | MEASURED | 4.748 | -0.499 | -6.837 | 4.258 | 0.000 | 0.000 |
| S05 | tuning | CLEAR Candidate 22B | white_dress | MEASURED | 1.052 | 0.713 | -0.099 | 0.865 | 0.000 | 0.000 |
| S05 | tuning | Baseline William (FL context) | backlight | MEASURED | 8.952 | -2.403 | -0.332 | 20.271 | 0.000 | 0.000 |
| S05 | tuning | Baseline William (FL context) | face_skin | MEASURED | 9.885 | -3.700 | -1.579 | 17.435 | 0.000 | 0.000 |
| S05 | tuning | Baseline William (FL context) | full_frame | MEASURED | 7.842 | -2.973 | -1.101 | 13.178 | 0.125 | 0.000 |
| S05 | tuning | Baseline William (FL context) | highlight | MEASURED | 5.432 | -2.464 | 0.061 | 13.385 | 0.000 | 0.000 |
| S05 | tuning | Baseline William (FL context) | shadow | MEASURED | 1.153 | -0.924 | -1.349 | 0.847 | 0.000 | 0.000 |
| S05 | tuning | Baseline William (FL context) | sky | MEASURED | 10.368 | -4.133 | -3.021 | 14.918 | 0.000 | 0.000 |
| S05 | tuning | Baseline William (FL context) | white_dress | MEASURED | 1.093 | -1.158 | -0.690 | 0.675 | 0.000 | 0.000 |
| S05 | tuning | FL Candidate 22B | backlight | MEASURED | 6.984 | 0.916 | -0.858 | 16.466 | 0.000 | 0.000 |
| S05 | tuning | FL Candidate 22B | face_skin | MEASURED | 7.316 | -1.604 | 1.957 | 15.177 | 0.000 | 0.000 |
| S05 | tuning | FL Candidate 22B | full_frame | MEASURED | 5.805 | -0.220 | 0.034 | 11.152 | 0.035 | 0.000 |
| S05 | tuning | FL Candidate 22B | highlight | MEASURED | 4.150 | 0.953 | 0.903 | 10.659 | 0.000 | 0.000 |
| S05 | tuning | FL Candidate 22B | shadow | MEASURED | 1.866 | 0.903 | -1.444 | 0.128 | 0.000 | 0.000 |
| S05 | tuning | FL Candidate 22B | sky | MEASURED | 7.671 | -1.720 | 0.806 | 12.982 | 0.000 | 0.000 |
| S05 | tuning | FL Candidate 22B | white_dress | MEASURED | 1.274 | 0.704 | -0.917 | -0.009 | 0.000 | 0.000 |
| S06 | tuning | Baseline William (CLEAR context) | backlight | MEASURED | 3.621 | -3.284 | 1.837 | 4.437 | 0.051 | 21.808 |
| S06 | tuning | Baseline William (CLEAR context) | face_skin | MEASURED | 3.469 | -2.941 | 2.631 | 1.467 | 0.000 | 34.325 |
| S06 | tuning | Baseline William (CLEAR context) | full_frame | MEASURED | 2.289 | -1.599 | -0.401 | 2.767 | 1.599 | 12.788 |
| S06 | tuning | Baseline William (CLEAR context) | highlight | MEASURED | 3.759 | -3.454 | 2.029 | 3.420 | 0.095 | 20.505 |
| S06 | tuning | Baseline William (CLEAR context) | shadow | MEASURED | 0.834 | -0.332 | -0.087 | 2.084 | 0.000 | 0.032 |
| S06 | tuning | Baseline William (CLEAR context) | sky | MEASURED | 2.072 | -0.301 | -0.029 | 18.685 | 0.000 | 30.522 |
| S06 | tuning | Baseline William (CLEAR context) | white_dress | MISSING_ROI |  |  |  |  |  |  |
| S06 | tuning | CLEAR Candidate 22B | backlight | MEASURED | 2.191 | -0.460 | 1.716 | 4.167 | 0.449 | 22.945 |
| S06 | tuning | CLEAR Candidate 22B | face_skin | MEASURED | 2.611 | -0.323 | 3.476 | 3.356 | 0.276 | 36.618 |
| S06 | tuning | CLEAR Candidate 22B | full_frame | MEASURED | 1.541 | -0.030 | 1.014 | 2.891 | 7.184 | 13.802 |
| S06 | tuning | CLEAR Candidate 22B | highlight | MEASURED | 2.435 | -0.684 | 2.273 | 3.703 | 0.607 | 21.614 |
| S06 | tuning | CLEAR Candidate 22B | shadow | MEASURED | 1.499 | 1.323 | 1.292 | 2.183 | 0.842 | 0.040 |
| S06 | tuning | CLEAR Candidate 22B | sky | MEASURED | 1.061 | 0.493 | 0.092 | 10.184 | 0.010 | 38.761 |
| S06 | tuning | CLEAR Candidate 22B | white_dress | MISSING_ROI |  |  |  |  |  |  |
| S06 | tuning | Baseline William (FL context) | backlight | MEASURED | 2.250 | -1.156 | 1.032 | 1.238 | 0.051 | 21.808 |
| S06 | tuning | Baseline William (FL context) | face_skin | MEASURED | 2.367 | -1.198 | 1.009 | 0.012 | 0.000 | 34.325 |
| S06 | tuning | Baseline William (FL context) | full_frame | MEASURED | 1.749 | -0.099 | 0.658 | 1.511 | 1.599 | 12.788 |
| S06 | tuning | Baseline William (FL context) | highlight | MEASURED | 2.289 | -1.350 | 1.200 | 0.665 | 0.095 | 20.505 |
| S06 | tuning | Baseline William (FL context) | shadow | MEASURED | 1.085 | 0.589 | 0.999 | 2.360 | 0.000 | 0.032 |
| S06 | tuning | Baseline William (FL context) | sky | MEASURED | 1.924 | 0.174 | 0.250 | 14.904 | 0.000 | 30.522 |
| S06 | tuning | Baseline William (FL context) | white_dress | MISSING_ROI |  |  |  |  |  |  |
| S06 | tuning | FL Candidate 22B | backlight | MEASURED | 1.556 | 0.000 | -0.330 | 1.279 | 0.000 | 20.169 |
| S06 | tuning | FL Candidate 22B | face_skin | MEASURED | 1.696 | -0.050 | -1.526 | 1.375 | 0.000 | 31.393 |
| S06 | tuning | FL Candidate 22B | full_frame | MEASURED | 1.577 | 0.670 | -0.463 | 1.508 | 0.000 | 12.457 |
| S06 | tuning | FL Candidate 22B | highlight | MEASURED | 1.527 | 0.000 | -0.349 | 0.930 | 0.000 | 19.204 |
| S06 | tuning | FL Candidate 22B | shadow | MEASURED | 1.633 | 1.636 | 0.152 | 2.955 | 0.000 | 0.008 |
| S06 | tuning | FL Candidate 22B | sky | MEASURED | 1.061 | 0.769 | 0.123 | 9.205 | 0.000 | 30.004 |
| S06 | tuning | FL Candidate 22B | white_dress | MISSING_ROI |  |  |  |  |  |  |
| S08 | holdout | Baseline William (CLEAR context) | backlight | MISSING_ROI |  |  |  |  |  |  |
| S08 | holdout | Baseline William (CLEAR context) | face_skin | MISSING_ROI |  |  |  |  |  |  |
| S08 | holdout | Baseline William (CLEAR context) | full_frame | MEASURED | 3.348 | -3.733 | 0.074 | -2.562 | 0.326 | 0.175 |
| S08 | holdout | Baseline William (CLEAR context) | highlight | MEASURED | 5.284 | -5.492 | -1.137 | -0.313 | 0.000 | 4.079 |
| S08 | holdout | Baseline William (CLEAR context) | shadow | MEASURED | 2.187 | -2.425 | -0.647 | 2.590 | 0.000 | 0.067 |
| S08 | holdout | Baseline William (CLEAR context) | sky | MEASURED | 3.048 | -3.470 | 0.229 | -4.190 | 0.000 | 0.000 |
| S08 | holdout | Baseline William (CLEAR context) | white_dress | MISSING_ROI |  |  |  |  |  |  |
| S08 | holdout | CLEAR Candidate 22B | backlight | MISSING_ROI |  |  |  |  |  |  |
| S08 | holdout | CLEAR Candidate 22B | face_skin | MISSING_ROI |  |  |  |  |  |  |
| S08 | holdout | CLEAR Candidate 22B | full_frame | MEASURED | 1.702 | 0.339 | 1.687 | -2.525 | 1.132 | 0.186 |
| S08 | holdout | CLEAR Candidate 22B | highlight | MEASURED | 1.753 | -1.006 | -0.975 | 0.445 | 0.000 | 4.219 |
| S08 | holdout | CLEAR Candidate 22B | shadow | MEASURED | 1.611 | 1.402 | 1.083 | 2.791 | 0.000 | 0.067 |
| S08 | holdout | CLEAR Candidate 22B | sky | MEASURED | 1.577 | 0.427 | 1.760 | -4.645 | 0.000 | 0.000 |
| S08 | holdout | CLEAR Candidate 22B | white_dress | MISSING_ROI |  |  |  |  |  |  |
| S08 | holdout | Baseline William (FL context) | backlight | MISSING_ROI |  |  |  |  |  |  |
| S08 | holdout | Baseline William (FL context) | face_skin | MISSING_ROI |  |  |  |  |  |  |
| S08 | holdout | Baseline William (FL context) | full_frame | MEASURED | 1.926 | -1.728 | 0.856 | -2.940 | 0.326 | 0.175 |
| S08 | holdout | Baseline William (FL context) | highlight | MEASURED | 2.607 | -2.431 | -0.395 | -0.085 | 0.000 | 4.079 |
| S08 | holdout | Baseline William (FL context) | shadow | MEASURED | 1.256 | -1.172 | 0.559 | 2.578 | 0.000 | 0.067 |
| S08 | holdout | Baseline William (FL context) | sky | MEASURED | 1.798 | -1.717 | 1.178 | -5.075 | 0.000 | 0.000 |
| S08 | holdout | Baseline William (FL context) | white_dress | MISSING_ROI |  |  |  |  |  |  |
| S08 | holdout | FL Candidate 22B | backlight | MISSING_ROI |  |  |  |  |  |  |
| S08 | holdout | FL Candidate 22B | face_skin | MISSING_ROI |  |  |  |  |  |  |
| S08 | holdout | FL Candidate 22B | full_frame | MEASURED | 1.580 | 0.433 | 1.181 | -3.319 | 0.000 | 0.170 |
| S08 | holdout | FL Candidate 22B | highlight | MEASURED | 1.798 | 0.029 | -1.115 | 0.484 | 0.000 | 3.882 |
| S08 | holdout | FL Candidate 22B | shadow | MEASURED | 1.343 | 1.320 | 0.511 | 1.513 | 0.000 | 0.067 |
| S08 | holdout | FL Candidate 22B | sky | MEASURED | 1.487 | 0.437 | 1.168 | -6.494 | 0.000 | 0.000 |
| S08 | holdout | FL Candidate 22B | white_dress | MISSING_ROI |  |  |  |  |  |  |

## Interpretation guardrails

- Scores compare offline simulation candidates against scene references; they are not real-camera measurements.
- Skin scoring is scene-relative. No fixed Lab skin target is used.
- A higher total does not override worst-case, clipping, coverage, or hold-out warnings.
- Scorer is locked for 22E.2 conservative-candidate intake; changing weights/formulas requires a new spec version and re-baselining.
