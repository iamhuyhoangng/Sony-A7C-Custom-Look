# HANDOFF TO MUSE — PHASE 22E CRITICAL CORRECTIONS (P0-01, P0-02, P0-03, P1)

**Final Status:** **`READY_FOR_INDEPENDENT_QA`**
**Guardrails:** `COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0`

## 1. Git Checkpoint & Scope

- **Base Checkpoint (untouched):** `84ed74fd3b09ae105535f40b1f18e47d07bf7685` (`phase20/lcd-interactive-sim`)
- **Branch:** `phase22e/final-correction-b5-b2b3`
- **Prior Branch Commits (preserved):** `5cd7eed3b5877a31d0a5ec22621a4b0f1cbd7a38`, `105806bacb533b7c2769ce44e6663344b2fc6b7c`, `f4e313fda13154e56906b8141ddc2d9a4f9d60bb`
- **P0-01/P0-02/P1 Correction Commit SHA:** `e785d89cbd00eb31bd0cf0fbedc7674d33eaf216` *(this handoff document is committed in the immediately following commit on the same branch)*
- **Modified Scope:** ONLY `08_PHASE22_NATIVE_MATCHING/phase22e/antigravity_field_kit_v2/` (plus rebuilt ZIP packages in `08_PHASE22_NATIVE_MATCHING/packages/`).
- **Untouched Directories:** `frozen/`, `tools/`, `tests/`, `muse/`, `muse_22e3/`, `muse_22e4/`, `08_PHASE22_NATIVE_MATCHING/muse/`, `08_PHASE22_NATIVE_MATCHING/antigravity/`, `renders_22e/`, `renders_22e3/`, `05_PHASE20_QA/`, `06_PHASE20_PC_CLOSURE/`, `07_PHASE21_FEASIBILITY/`.

## 2. Files in `08_PHASE22_NATIVE_MATCHING/phase22e/antigravity_field_kit_v2/`

| File | Bytes | SHA-256 | Role |
| --- | ---: | --- | --- |
| `phase22e_level_c_intake_v2.py` | 45967 | `fa5c85c39cafd9853f57909c72642e15cf378c09a4e72a9a274dae0f6be0342c` | Updated (P0-02 strict provenance, placeholder/duplicate ban, 3-state `INVALID`/`INCONCLUSIVE`/`NOT_APPLICABLE`, emits `roi_validation_report.json`) |
| `phase22e_level_c_analyzer_v2.py` | 16803 | `32eae479dee37f3cc593f50d89e7a7bd8659df71e87765aad80e5c5647285cd7` | Unchanged from `5cd7eed` |
| `run_level_c_dec29_v2.py` | 46045 | `0ec942ce10dc9c852b367aa25beb386d7993629df6f5bfbdd0b5933bf2db3db4` | Updated (registers `roi_validation_report.json` + P0-02 structured `--self-test`) |
| `test_phase22e_b5_b2b3_regression.py` | 44929 | `43049ce0192fba0fc2c9bd9093de2d2c0e034682283e90d9061506444e3c508a` | Updated (8/8 B5 + 9/9 P0-02 Astra bypasses + valid `NOT_APPLICABLE`/`INSUFFICIENT_DATA` + 8-layer B2/B3 + tamper + C1/C2 isolation + Muse E2E) |
| `regression_results_before_after.json` | 12170 | `48ea69f72259ede59580eab55d9332587f45a03e1ae43bd50db4a63e8bdba89c` | Updated (schema `phase22e-b5-b2b3-regression-v2` before/after empirical proof) |
| `b5_b2b3_source.diff` | 84749 | `d7f96cbf988fc2856690fe3e3787950e6ea28f42e1eeaa15d3181f10f7e20541` | Updated (full unified diff vs exact pre-patch SHA-256 baseline) |
| `ROI_MANIFEST_S01_S08_V2.json` | 13976 | `2b68bac53de806ef81d78fcf5c73fe7966615e38f8954fadaac27669b62b945b` | Added (P0-01 human-visual-verified V2 ROI manifest, `APPROVED_HUMAN_VERIFIED`) |
| `roi_overlays/S01_roi_overlay.png` .. `S08_roi_overlay.png` | 8 PNGs | Per-file hashes in `MANIFEST_SHA256.txt` & `ROI_MANIFEST_S01_S08_V2.json` | Added (labeled V2 overlays, sRGB IEC61966-2.1 ICC preserved) |
| `PHASE22E_COLOR_METHODOLOGY_AUDIT.md` | 15018 | `7d61e83f19e7f64cace95fe73d97ebc38ac890c0891acef08773fdfc6686d86f` | Added (P1 5-section technical audit) |
| `A7C_FIELD_TEST_KIT_DEC24_28_V2.md` | 5805 | `03e4734993049b3e79b0b9e8eabd30f71b82ee261053f798dfd567df3147c9a6` | Preserved unchanged |
| `A7C_MOBILE_QUICKCARD_V2.html` | 11172 | `bc3654daa5fef1012e1a24c3488a4f6c3c223fcb2fbfd0035fd64095117f1f0c` | Preserved unchanged |
| `NW_VIETNAM_AWB_SCENARIO_MATRIX_V2.md` | 5897 | `0e59123691350539e00ad3311ebbaad2b98f943296f086a96b752ce1411c5b28` | Preserved unchanged |
| `TUNING_DRO_SAT_TRADEOFF_MAP_V2.md` | 5011 | `14be96c1f18caebde018bd295bee346f50f5baeb0e9f9d466b22a69162e311de` | Preserved unchanged |
| `ZIP_HASH_VERIFICATION_REDACTED.txt` | 479 | `d28f7696ce8ec94bf3058f6d5bbc62bb5aba6fc50e3887d8a81e757a568ef655` | Preserved unchanged |

## 3. Impacted Conclusions List (P0-01 & P1)

- **`UNAFFECTED` by faulty `phase22c_manifest.json` ROIs:** `native_recipe_optimizer.py` (22B), `phase22e_matrix_search.py` (22E.1), `wb_style_matrix_tuning.csv`, `phase22e_candidates.json`, `phase22e3_gapfix_render.py` (22E.3), `renders_22e/`, `renders_22e3/` pixels (all use OKLab hue masks / MakerNote `0x2026`, not Muse ROI boxes).
- **`INVALIDATED` (must be re-scored by Muse on `ROI_MANIFEST_S01_S08_V2.json`):**
  - All regional metrics & rankings in `muse/color_qa_metrics.csv`, `PHASE22C_QA_REPORT.md`, `phase22e/muse/phase22e_color_qa_metrics.csv`, `phase22e_portrait_scores.csv`, `PHASE22E_INDEPENDENT_SCORING_REPORT.md`, `PHASE22E3_GAPFIX_SCORING_REPORT.md` (including `52.60`, `52.56`, `56.97`, `57.55`, `46.07`, `45.16`, `44.82`, `62.25`, `61.96`, and `SKIN_HUE_DRIFT` flags).
  - Faulty `face_skin` boxes hit: `S02` black hair, `S03` white dandelion umbrella, `S05` blue clouds, `S06` sunset sunflare/branches (`34.3–36.6%` hi-clip). Re-authored V2 marks `S02` & `S05` `INSUFFICIENT_DATA`, `S08` `NOT_APPLICABLE`, and places clean cheek/face boxes on `S01`, `S03`, `S04`, `S06`, `S07`.
- **Reconciled `S06` Clipping Correction:** `7.184%` (22C `460x660`) vs `8.118%` (22E.2 `800x1200`) **both** used `min(R,G,B) <= 1` (resampling delta, not `max<=1`); only Antigravity's `phase22e_matrix_search.py` used `max(R,G,B) <= 1` (`0.000%`). Do not compare across resolutions/thresholds.
- **Hold-Out Contamination:** `FL 22E` (`fl_aux_m15`) = **`POST-HOC CANDIDATE — HOLD-OUT CONTAMINATED FOR MODEL SELECTION`**; `S04/S07/S08` MUST NOT be reused as independent final proof.
- **Recipe Distinctness:** Direct pixel delta `FL 22E − CLEAR 22E` averages `ΔE00_med = 1.010`, `Δh° = +0.05°`, `C_ratio = 0.942` (`-5.8%`), `ΔL* = -0.863` — **2.6× smaller** than `Target FL − Target CLEAR` (`ΔE00_med = 2.639`, `S05 Δh° = -7.83°`). `FL 22E` behaves primarily as `CLEAR 22E` minus 1 Saturation step and `DRO Lv3 → Auto`.
- **Automated ROI Limitation:** Coordinate/provenance validation **cannot** prove semantic object identity on its own; human visual overlay verification is mandatory.

## 4. Exact Regression Commands & Observed Results

```powershell
python -B 08_PHASE22_NATIVE_MATCHING/phase22e/antigravity_field_kit_v2/test_phase22e_b5_b2b3_regression.py --write-json 08_PHASE22_NATIVE_MATCHING/phase22e/antigravity_field_kit_v2/regression_results_before_after.json
pytest -q -p no:cacheprovider 08_PHASE22_NATIVE_MATCHING/phase22e/antigravity_field_kit_v2/test_phase22e_b5_b2b3_regression.py
python -B 08_PHASE22_NATIVE_MATCHING/phase22e/antigravity_field_kit_v2/run_level_c_dec29_v2.py --self-test
```

- `test_phase22e_b5_b2b3_regression.py` (`Exit Code: 0`):
  - B5 fail-closed: `1/8` → **`8/8`**
  - P0-02 Astra bypasses rejected (`INVALID`/`INCONCLUSIVE`): `0/9` → **`9/9`** (including serialized `_demo_only_placeholder_rois()`, identical `[0.1,0.1,0.9,0.9]`, oversized `>=0.60`, duplicate boxes across categories, sky-only + null → `INCONCLUSIVE`, missing tonal anchors → `INCONCLUSIVE`, bare dict, forbidden source / unapproved / `semantic_verified != True`, wrong `reference_sha256`)
  - Valid `NOT_APPLICABLE` + `INSUFFICIENT_DATA` + provenanced ROIs: **`PASS`** (manifest converts to `null`, `roi_validation_report.json` preserves full status + reasons)
  - B2/B3 8-layer propagation: `0/10` → **`8/8`** | Tamper fail-closed: **`4/4`** | C1/C2 isolation: **`3/3`** | Muse E2E C1 & C2: **`Exit Code: 0`**
- `pytest -q -p no:cacheprovider` (`Exit Code: 0`): `1 passed in 4.42s`
- `run_level_c_dec29_v2.py --self-test` (`Exit Code: 0`): `SELF_TEST_VERDICT: PASS (C1 + C2 E2E + Demo + 5/5 Fail-Closed)`
- Real `ROI_MANIFEST_S01_S08_V2.json` validated against `renders_22e/S01..S08_stock_ooc.png` (`Exit Code: 0`): `REAL_MANIFEST_VALID: PASS scenes: 8`

## 5. Package Artifacts

1. **Updated Visual Review V2 ZIP (P0-03):**
   - Path: `08_PHASE22_NATIVE_MATCHING/packages/HOANG_PHASE22E_VISUAL_REVIEW_V2.zip`
   - Size: `43067283` bytes
   - SHA-256: `c0d05e4b25f3b10e054cdf544798274b536727a2e9fe9c6fa0ebdc1a38207075`
   - Entries: `19` (`8` 6-panel PNGs + `8` ROI overlay PNGs + `ROI_MANIFEST_S01_S08_V2.json` + `README_VISUAL_REVIEW_V2.md` + `MANIFEST_SHA256.txt`)
   - `testzip()`: `None` (`0` `.arw`/`.cube`/`.xmp`/PII/`__pycache__`)
2. **Rebuilt Astra Audit ZIP:**
   - Path: `08_PHASE22_NATIVE_MATCHING/packages/HOANG_PHASE22E_ASTRA_AUDIT.zip`
   - Includes: updated `b5_b2b3_source.diff`, `test_phase22e_b5_b2b3_regression.py`, `regression_results_before_after.json`, `ROI_MANIFEST_S01_S08_V2.json`, `roi_overlays/`, `PHASE22E_COLOR_METHODOLOGY_AUDIT.md`, `scoring/SCORING_CONFIGURATION_SPEC.md`, Field Kit V2, `recipes/` (path-redacted), `HANDOFF_TO_MUSE_PHASE22E.md`, `MANIFEST_SHA256.txt`.
   - Outer byte size, outer SHA-256, and `testzip() is None` are reported in the release handoff payload (cannot be self-embedded inside the ZIP it hashes).

---

**READY_FOR_INDEPENDENT_QA**
