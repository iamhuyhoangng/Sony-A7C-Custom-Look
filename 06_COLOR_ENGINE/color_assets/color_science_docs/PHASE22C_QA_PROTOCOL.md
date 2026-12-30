# Phase 22C — Independent Color Science QA Protocol

Status: ready for Phase 22B handover in Nhịp 22.2. Offline measurement only.
`COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0`.

## 1. Evidence levels — never mix

| Level | Meaning | Allowed conclusion |
|---|---|---|
| A | Render by Sony Imaging Edge Desktop Edit | Sony-software reference behaviour only |
| B | Render by an offline simulation engine | Offline model behaviour only |
| C | Original JPEG from ILCE-7C FW 2.03 | Real-camera JPEG evidence for that exact body/firmware/settings |

Every manifest scene, CSV row, summary row, chart and report table carries
`evidence_level`. Cross-scene variance is computed separately by evidence
level and split. A/B results must never be described as C, and no result in
this protocol authorises firmware deployment or changes `isp_sync_gate`.

## 2. Dataset lock S01–S08

The permitted Phase 21/22 material available in Nhịp 22.1 did not expose
verified S01–S08 file identities or ROI coordinates, and the Antigravity
workspace was out of bounds. Therefore no scene identity, split assignment or
ROI coordinate is invented here. Before tuning or measurement, create and
hash-lock `phase22c_manifest.json` with exactly `S01`–`S08`.

For each scene record:

- `split`: `tuning` or `holdout`;
- `evidence_level`: `A`, `B`, or `C`;
- reference/candidate relative paths and SHA-256;
- exact ICC profile name and, where available, ICC byte hash in the name field
  or accompanying locked record;
- declared colour space: `sRGB`, `Display P3`, or `Adobe RGB (1998)`;
- EXIF orientation, width and height;
- eight ROI entries listed in §4, each either normalized
  `[x0,y0,x1,y1]` coordinates or `null` with the report status
  `ROI_NOT_APPLICABLE_OR_UNLOCKED`.

The manifest itself is SHA-256 hashed and recorded before parameter tuning.
Changing a file, split, ICC, orientation, dimension or ROI creates a new
manifest version; old measurements remain tied to the old hash.

### Hold-out rule

At least one scene must be `holdout`; the template proposes S07–S08 only as a
placeholder, not as an approved assignment. Final assignment must be locked
before tuning, stratified by scene type where possible. Hold-out scenes are
never used for parameter fitting, threshold selection, ROI adjustment after
seeing candidate errors, or model selection. They are measured once per locked
candidate for generalisation reporting in Nhịp 22.2. If a hold-out scene is
inspected to fix a defect, it stops being hold-out and must be replaced or the
claim downgraded.

## 3. Preprocessing lock

The harness fails closed unless the manifest declares:

```json
"preprocessing": {
  "auto_exposure": false,
  "auto_wb": false,
  "histogram_stretch": false,
  "resize": false
}
```

Reference and candidate must already have identical dimensions, ICC identity,
declared colour space and EXIF orientation. The harness does not auto-orient,
resize, white-balance, exposure-match, histogram-stretch, denoise, sharpen or
otherwise beautify either image. Inputs are opened read-only and verified by
SHA-256 before measurement. Any required ICC conversion happens upstream as a
separately recorded render step with engine/version/profile/intent/hash; it is
not hidden inside QA.

Colour math in the harness converts declared RGB primaries/transfer function
to CIE XYZ (D65) and CIELAB. It is a measurement implementation, not a Sony
picture-profile model. Cross-check a fixed patch set against
`colour-science 0.4.7` before first production measurement.

## 4. ROI definitions

Coordinates are normalized to the oriented image: origin top-left,
`0 <= x0 < x1 <= 1`, `0 <= y0 < y1 <= 1`. Lock coordinates from the reference
image before candidate scoring. Use the smallest representative region that
contains the target and avoids mixed boundaries where possible.

| ROI key | Target | Locking guidance |
|---|---|---|
| `face_skin` | Face and skin | Cheek/forehead skin, avoiding eyes, lips, hair, jewellery and clipped speculars unless clipping is the subject. |
| `eyes_hair` | Eyes and hair | Include iris/sclera boundary and representative hair strands; record if too small for stable statistics. |
| `white_dress` | White dress | Dress fabric with folds; avoid background and skin. Highlight clipping is reported separately. |
| `greenery_pine_forest` | Greenery / pine forest | Representative foliage/pine area at similar depth and illumination. |
| `sky` | Sky | Clear sky gradient without clouds/buildings where possible. |
| `backlight` | Backlight region | Rim/halo/veiling-glare area around subject against bright background. |
| `highlight` | Highlight | Brightest meaningful non-specular or specified specular region. |
| `shadow` | Shadow | Dark meaningful region with expected detail, avoiding pure black borders. |

If a category is absent, set it to `null`; do not substitute a different
semantic region. The CSV preserves the missing/unlocked status.

## 5. Metrics

For full frame and every locked ROI, `color_qa_harness.py` reports:

1. CIEDE2000 `ΔE00`: median, P95 and maximum.
2. Lightness difference `ΔL*`: median and P95 absolute value.
3. Chroma difference `ΔC*` and hue difference `Δh°`: median and P95 absolute
   value. Hue is unstable at near-zero chroma; interpret with `ΔC*`.
4. Highlight clipping: percentage of pixels with any RGB channel at or above
   `254/255`, for reference and candidate.
5. Shadow clipping: percentage with any RGB channel at or below `1/255`, for
   reference and candidate.
6. Detail preservation: mean RGB gradient magnitude ratio
   `candidate / reference` inside the ROI. Values below 1 indicate smoother
   detail; above 1 indicate stronger gradients/noise/sharpening. This is a
   diagnostic, not a perceptual quality score.
7. Cross-scene stability: mean, population variance and standard deviation of
   scene-level median ΔE00, separated by `tuning`/`holdout`, evidence level
   and region.

No universal PASS threshold is asserted in 22.1. Thresholds, if any, must be
locked before candidate measurement and justified by evidence level and ROI;
skin, white dress and highlight clipping should not share a single blanket
threshold with sky or forest.

## 6. Outputs

`run` produces in the chosen output directory:

- `color_qa_metrics.csv` — one row per scene/region, including split,
  evidence, ICC, colour space, orientation, dimensions and input hashes;
- `cross_scene_summary.csv` — tuning/hold-out variance by evidence/region;
- `comparison_table.html` — visual table with evidence definitions;
- 1:1 crops for reference and candidate for `face_skin`, `eyes_hair`,
  `white_dress`, `sky`, and `greenery_pine_forest` when ROI is locked.

Crops are pixel crops only; no resizing or enhancement. PNG crop writing uses
Pillow when available; otherwise the harness writes PPM crops.

## 7. CLI

```bash
python3 color_qa_harness.py self-test
python3 color_qa_harness.py init-manifest phase22c_manifest.json
python3 color_qa_harness.py validate phase22c_manifest.json
python3 color_qa_harness.py run phase22c_manifest.json --out phase22c_results
```

`init-manifest` is a template with placeholder hashes/dimensions/ROIs and a
proposed split only; it must not be used for measurement until every field is
verified and locked. `validate` checks schema, S01–S08 order, split/evidence,
preprocessing lock, file hashes, matching ICC/space/orientation/dimensions and
ROI coverage/bounds. `run` repeats validation before measuring.

## 8. Nhịp 22.2 intake checklist

1. Receive 22B outputs without reading outside the authorised handover scope.
2. Identify S01–S08 reference/candidate pairs and evidence level per scene.
3. Verify metadata/ICC/orientation/dimensions read-only; hash every input.
4. Lock tuning/hold-out split and ROI coordinates before scoring.
5. Run `validate`, then `run`; archive manifest, CSVs, HTML table and crops
   with harness SHA-256 and dependency versions.
6. Report tuning and hold-out separately, and A/B/C evidence separately.
7. State explicitly what remains unverified; B-level success is not a
   real-camera claim.

## 9. Nhịp 22.2 implemented harness v2

- NumPy-vectorised `rgb_to_lab`, CIEDE2000, gradient/detail and direct ROI slicing; row-chunked Lab/ΔE00 temporaries for large frames. Sharma pair #1 self-test must remain `2.0425 ± 0.0002`.
- Byte-level input verification reads embedded ICC presence/hash (PNG `iCCP`, JPEG APP2), actual dimensions, EXIF orientation and bit depth; any manifest mismatch fails closed. Absent ICC is recorded explicitly, never silently invented.
- Manifest schema `phase22c-manifest-v2` locks Target/Reference, Baseline and Candidate per scene/look, split, evidence level, preprocessing lock and eight ROIs before scoring. Absent ROI categories are `null` / `ROI_NOT_APPLICABLE_OR_UNLOCKED`.
- `comparison_table.html` embeds 1:1 PNG crops as Target/Reference | Baseline | Candidate for `face_skin`, `eyes_hair`, `white_dress`, `sky`, `greenery_pine_forest`; the same crops are written under `crops_1to1/`.
- 22.2 measurement used the four-panel Level-B strips from Antigravity. Panels were extracted at the documented 460 px geometry and the bottom 30 px was excluded uniformly from every role to remove the Level-B watermark pill. No resize or colour correction was applied during QA; the strip itself is a 460 px Lanczos presentation render, so 22C numbers are panel-level Level-B evidence, not 900 px or full-resolution evidence.
