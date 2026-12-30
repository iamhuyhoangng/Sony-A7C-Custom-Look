# Phase 19 — Visual Review Package (`HOANG_PHASE19_VISUAL_REVIEW.zip`)

**Offline review bundle** reusing the already-validated Phase 19 visual artifacts with zero re-rendering.

## Baseline & Governance
- **PC App commit:** `af1e98d8` (`52/52` pytest pass; `BUG-P19-01..05` fixed)
- **Color Design Freeze:** `ACTIVE` (no new color research)
- **Firmware Engineering:** `FROZEN`
- **Real Camera Deployment:** `NO-GO` (`isp_sync_gate = 0`)
- **ACR Live Host Gate:** `BLOCKED / DEFERRED` (live host session active; `0` interaction)

## Package Contents (`20` entries)
- `01_scenes_5way_AE/` — `8` full-frame `3+2` comparison boards (`S01..S08_5way_AE.jpg`, JPEG Q94 `4:4:4`, `#1C1C1E` matte, embedded `3,144 B` sRGB ICC)
- `02_crops_1to1/` — `6` lossless `1:1` PNG crop sheets (`crop_01..06_*.png`, `95` tiles total, `480×480 px/tile`, integer radial shift only, `max_abs_diff = 0`, embedded `3,144 B` sRGB ICC)
- `03_app_gui/` — `2` verbatim PC app GUI screenshots (`app_gui_screenshot_split.png`, `app_gui_screenshot_fl.png`, `1440×860`, no embedded ICC)
- `04_metrics/` — `phase19_5way_metrics.csv` (`74` data rows) and `phase19_5way_summary.json` (verbatim color measurements & provenance)
- `README_PHASE19_VISUAL_REVIEW.md` — this index
- `VISUAL_REVIEW_PHASE19_MANIFEST.json` — SHA-256, byte size, pixel dimensions, and ICC bytes for packaged files

## Five-Way Comparison Columns (`A–E`)
| Col | Definition |
| :---: | :--- |
| **A** | Original Sony OOC JPEG (EXIF-transposed) |
| **B** | `HOANG CLEAR v5.1` from RAW Lightroom (`100%`, `MAE = 0.0` vs final `v5.1 @ 100%`) |
| **C** | `HOANG CLEAR` JPEG Engine (`75%`) |
| **D** | `FL-inspired Soft Film` from RAW Lightroom (`100%`, XMP) *(not official Sony FL)* |
| **E** | `FL-inspired Soft Film` JPEG Engine (`100%`, `HOANGDualLookEngine` `fl_v5 @ 100%`) |

## Pixel, Tone & Color-Management Guarantees
- **Zero auto-normalization:** `auto_brightness = false`, `auto_contrast = false`, `color_normalization = false`.
- **1:1 native pixel guarantee:** all `6` crop sheets extract native `480×480` tiles using integer-pixel radial registration shift only (no resampling); verified `95/95` tiles with `max_abs_diff = 0`.
- **Color management:** `sRGB IEC61966-2.1` (`3,144 B`, SHA-256 `2b3aa1645779a9e634744faf9b01e9102b0c9b88fd6deced7934df86b949af7e`) is embedded verbatim in all `8` A–E scene boards and all `6` lossless `1:1` PNG crop sheets. The `2` verbatim app GUI screenshots are untouched captures (`0 B` ICC).

## Headline Metrics (`phase19_5way_summary.json`)
- **B vs C (CLEAR RAW `100%` vs CLEAR JPEG `75%`):** 8-scene whole mean `ΔE00 = 4.1165`, `eqL = 2.4444`, `|ΔL*| = 3.5397`, `12` skin ROIs mean `ΔE00 = 4.7593` (`eqL = 3.4900`).
- **D vs E (FL RAW `100%` vs FL JPEG `100%`):** 8-scene whole mean `ΔE00 = 3.3881`, `eqL = 2.2576`, `|ΔL*| = 2.6322`, `12` skin ROIs mean `ΔE00 = 3.3111` (`eqL = 2.2443`).

*Primary cause of RAW-vs-JPEG delta:* `ACR Camera Portrait` (ignores `DRO=Auto`) vs `Sony BIONZ X OOC` (`DRO=Auto`, `Creative Style Portrait -1/+1/0`), Auto WB divergence, and Tamron `28-75mm F2.8 A063` optical distortion handling (`S03–S08`).
