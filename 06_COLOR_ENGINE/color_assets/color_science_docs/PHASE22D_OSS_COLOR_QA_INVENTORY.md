# Phase 22D — OSS Color Science & Offline QA Inventory

Date locked: 2026-12-23. Scope: offline R&D and measurement only.
`COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0`.

This is a selective inventory, not an installation or integration approval.
No listed code was run in Phase 22.1. Before any later use, pin the exact
artifact hash, audit transitive/native dependencies and retain licence notices.
Any component marked `LICENSE_CONFLICT_HOLD` in project records is excluded,
even if it also appears in public research. Versions below are stable releases
verified against official project/package pages on the lock date; commit SHAs
are not asserted where the release page did not expose one unambiguously.

## Selected permissive components

| # | Group | Package / pinned version | SPDX licence | Provenance | Technical value | Valid Phase 22 scope |
|---|---|---|---|---|---|---|
| 1 | RAW / TIFF container | `tifffile 2026.12.12` | `BSD-3-Clause` | PyPI `tifffile`; GitHub `cgohlke/tifffile` | Reads TIFF-like containers, tags, ICC-related metadata and image arrays without rewriting source when opened read-only. Useful for rendered TIFF QA and ARW container inspection where TIFF structure is exposed. | Offline metadata/array inspection only; optional codecs require separate licence audit. |
| 2 | Color science | `colour-science 0.4.7` | `BSD-3-Clause` | PyPI `colour-science`; GitHub `colour-science/colour` | Reference conversions among RGB/XYZ/Lab/OKLab, chromatic adaptation, colour-difference formulae including ΔE00, LUT-related transforms. | Independent cross-check of harness math; do not silently replace locked formulae mid-run. |
| 3 | Numerical core | `NumPy 2.5.5` | `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0` for package metadata; wheels bundle separately licensed native libraries | PyPI `numpy`; `numpy.org` licence page | Vectorised pixel statistics, percentiles, ROI masks and regression fixtures. | Offline QA. Audit the exact wheel's bundled OpenBLAS/runtime notices before redistribution. |
| 4 | Matching / optimisation | `SciPy 1.18.1` | `BSD-3-Clause` (plus bundled-component notices) | PyPI `scipy`; `docs.scipy.org` | Bounded least-squares, robust loss, interpolation and statistics for parameter fitting without brute-force grids. | Tuning split only; never fit on hold-out scenes. Record bounds, loss, seed and convergence. |
| 5 | ICC transformation | `Little CMS 2.20` core | `MIT` | `littlecms.com`; GitHub `mm2/Little-CMS` | Mature ICC v2/v4 transform engine for sRGB, Display P3 and Adobe RGB profile conversion and proofing checks. | Core only. Exclude GPL `fast_float`/`threaded` plug-ins unless separately approved. |
| 6 | ICC / image IO | `Pillow 13.0.0` | `MIT-CMU` | PyPI `Pillow`; GitHub `python-pillow/Pillow` | JPEG/PNG/TIFF decode, embedded ICC extraction and ImageCms bridge to Little CMS. | Decode/crop/report only in QA; no auto-orientation or colour correction unless manifest explicitly locks it. Audit bundled native libraries. |
| 7 | IQA / detail | `scikit-image 0.26.0` | Mainly `BSD-3-Clause`, with `BSD-2-Clause`/`MIT` files | PyPI `scikit-image`; `scikit-image.org` licence page | SSIM/PSNR primitives, filters, morphology, registration diagnostics and detail/edge measurements. | Secondary diagnostics only; ΔE/ROI metrics remain primary. Preserve per-file notices. |
| 8 | IQA / geometry | `OpenCV 5.1.0` source | `Apache-2.0` | `opencv.org`; GitHub `opencv/opencv` | Fast gradients, masks, alignment checks and image statistics. | Prefer audited source/headless build. Python wheels can bundle LGPL FFmpeg/Qt components, so wheel use needs separate notice/compliance review. |
| 9 | Metadata validation | `ExifRead 3.5.1` | `BSD-3-Clause` | PyPI `ExifRead`; GitHub `ianare/exif-py` | Pure-Python, read-only EXIF/GPS/MakerNote extraction for JPEG/TIFF/RAW-like files, including orientation and white-balance tags when present. | Validation only; never write metadata. Sony MakerNote coverage must be verified per tag against a known fixture. |
| 10 | LUT evaluation | `OpenColorIO 2.6.0` | `BSD-3-Clause` core | `opencolorio.org`; GitHub `AcademySoftwareFoundation/OpenColorIO` | Deterministic colour transforms and 1D/3D LUT evaluation, including `.cube` workflows through OCIO configs/tools. | Offline LUT QA with locked config/hash and interpolation mode. Audit bundled dependencies/config data separately. |
| 11 | Testing / regression | `pytest 9.2.0` | `MIT` | PyPI `pytest`; GitHub `pytest-dev/pytest` | Parametrised metric fixtures, manifest-lock tests, golden CSV regression and failure reporting. | Test runner only; test images and expected values still need provenance/hash locks. |

## Copyleft / warning shelf — not in the permissive selected set

| Component | Pinned version | Licence | Why it is separated | Permitted handling in 22.1 |
|---|---|---|---|---|
| `rawpy` wrapper | `0.28.0` | Wrapper `MIT`; bundled/loaded LibRaw is not MIT | Convenient ARW decode API, but the effective stack includes LibRaw and native libraries. GPL demosaic packs are excluded from official wheels. | Inventory only. Any later ARW decode requires explicit LibRaw licence-route decision and artifact audit. |
| `LibRaw` | `0.22.3` | `LGPL-2.1-only OR CDDL-1.0` | Strong ARW reader/demosaic/metadata support, but not permissive under the Phase 22D selection rule. | Do not copy/integrate in 22.1. If later approved, choose and document LGPL or CDDL obligations, dynamic-link/relinking and notices. |
| `ExifTool` | `13.68` production release | `Artistic-1.0-Perl OR GPL-1.0-or-later` | Best-in-class Sony MakerNote/WB/orientation validation, but copyleft/Artistic terms are outside the permissive set. | Reference comparator only in inventory; do not bundle or copy code. External-tool use needs separate approval and read-only invocation. |
| Little CMS optional plug-ins | with `2.20` | `GPL-3.0` for `fast_float`/`threaded` plug-ins | Performance plug-ins are not covered by the MIT core selection. | Exclude. |
| OpenCV Python wheel extras | depends on wheel | Includes LGPL components such as FFmpeg/Qt in some wheels | Core Apache-2.0 status does not automatically clear every wheel bundle. | Exclude until exact wheel SBOM/notices are audited. |

## Deliberate exclusions

- No RAW editor, camera firmware component, Sony proprietary profile/LUT, or
  community camera mod is selected.
- No dependency is selected merely to increase coverage. The minimal future
  QA stack is Pillow/NumPy for IO/statistics, colour-science for cross-checks,
  Little CMS for ICC transforms, ExifRead for read-only metadata, SciPy only
  if bounded optimisation is authorised, and pytest for regression.
- ARW pixel decoding remains a licence decision, not a solved permissive
  dependency: `rawpy`'s MIT wrapper does not relicense LibRaw.
- LUT interpolation must record LUT size, domain, tetrahedral/trilinear mode,
  input/output colour spaces and file SHA-256; OpenColorIO selection does not
  validate any particular `.cube` file.

## Verification notes

Official/package sources checked 2026-12-23 included PyPI project pages for
`tifffile`, `colour-science`, `NumPy`, `SciPy`, `Pillow`, `scikit-image`,
`ExifRead`, `pytest`, and `rawpy`; project pages for Little CMS, OpenColorIO,
OpenCV, LibRaw and ExifTool. Release existence and licence labels were
cross-checked against project documentation where available. This inventory
is engineering provenance, not legal advice.
