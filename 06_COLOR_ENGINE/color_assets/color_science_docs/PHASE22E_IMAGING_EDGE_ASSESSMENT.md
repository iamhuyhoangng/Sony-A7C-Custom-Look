# PHASE 22E — BRANCH 1: SONY IMAGING EDGE DESKTOP (EDIT) ASSESSMENT

> [!IMPORTANT]
> **GOVERNANCE & EVIDENCE STATUS**
> - `OFFLINE R&D: ACTIVE | COMMUNITY RESEARCH: ACTIVE | COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0`
> - **Software Action Taken:** **NONE.** Sony Imaging Edge Desktop was **NOT** downloaded or installed. All findings come from read-only inspection of official Sony web documentation (`HTTP 200`, verified `2026-12-23`) and existing Phase 22B local audit records.
> - **Current Host Status (`LaptopHuyHoang` per `PHASE22B_NATIVE_RECIPE_REPORT.md`):** **NOT INSTALLED** (`0` Sony folders in `Program Files` / `Program Files (x86)` / `ProgramData`; `0` Sony entries in Uninstall Registry).
> - **Hardware Target:** `Sony ILCE-7C` (`FW 2.03`, released `2026-04-15`) — **NO extrapolation** from `ILCE-7CM2` / `ILCE-7CR` / `ILCE-7M4` / `ILCE-7RM6`.
> - **Key Limitation:** Imaging Edge Desktop (`Edit`) upgrades RAW rendering from `LEVEL B` offline simulation to `LEVEL A` genuine Sony RAW demosaic/Creative Style/DRO software processing, **but does NOT reproduce real-time in-camera AWB metering** (nor replace `LEVEL C` real-camera verification).

---

## 1. Official Sony URLs, Current Versions, OS Compatibility & `ILCE-7C` Support

| Item | Verified Official Value | Official Source URL | Verification Method |
| :--- | :--- | :--- | :--- |
| **Main Product / Support Portal** | Imaging Edge Desktop (`Remote` / `Viewer` / `Edit`) | `https://support.d-imaging.sony.co.jp/app/imagingedge/en/` | `HTTP 200` (read-only GET, `2026-12-23`) |
| **Official Download Redirect** | Redirects to Sony Creators' Cloud catalog installer page | `https://support.d-imaging.sony.co.jp/app/imagingedge/en/download/` → `https://creatorscloud.sony.net/catalog/ie-desktop/index.html?s_tc_caqr=from_web_help` | `HTTP 200` (redirect target verified; installer **NOT** downloaded) |
| **Current Launcher Version** | **`Imaging Edge Desktop 1.2.03`** (released **`2026-12-16`** — changed update notification location) | `https://support.d-imaging.sony.co.jp/app/imagingedge/en/` | Verbatim `Updates` log |
| **Current Apps Version (Windows)** | **`Remote / Viewer / Edit 4.1.01 (Win)`** (released **`2026-06-18`** — bug fixes; follows `4.1.00` on `2026-05-14`) | `https://support.d-imaging.sony.co.jp/app/imagingedge/en/` | Verbatim `Updates` log |
| **Prior Notable Release** | `4.1.00` (`2026-05-14`): added `ILCE-7RM6`, 32-image HDR, **`DRO Lv6–8`** *(newer bodies only — NOT `ILCE-7C`)*, Extended RAW (`ILCE-9M3`/`ILCE-7RM6`) | `https://support.d-imaging.sony.co.jp/app/imagingedge/en/` | Verbatim `Updates` log |
| **Sony Account Requirement** | **NOT required** for local use (`"If you are only using Imaging Edge Desktop, you do not need to register or sign in."`) | `https://support.d-imaging.sony.co.jp/app/imagingedge/en/faqs/` | Verbatim FAQ |
| **Recommended OS (Windows)** | **`Windows 11`** (Intel or AMD x64 CPU; **ARM-based Windows PCs NOT supported**); Display **≥ `1,280 × 720` dots** | `https://support.d-imaging.sony.co.jp/app/imagingedge/en/` | Verbatim system requirements |
| **Windows 10 Status** | **Dropped from official recommended list / End of Sony support.** Microsoft ended Windows 10 support on `2025-10-14`; Sony states no ongoing validation/support on Windows 10. Current installer *may* still run on Windows 10 x64, but compatibility is **not guaranteed**. | `https://support.d-imaging.sony.co.jp/app/imagingedge/en/` + Sony Win10 EOS notices | Verified via official portal & search |
| **Disk Space (Program)** | Exact MB/GB figure **not published** on the main Sony portal page. Third-party mirrors/guides estimate **~`100 MB–1 GB`** for installation. **UNVERIFIED (check download page/installer prompt if William approves).** | Portal omits numeric disk spec; SSD recommended for heavy composite features | Honest disclosure |
| **Supported RAW Formats** | `.ARW` (`.ARQ`/`.AXR` composite), JPEG, TIFF, HEIF (HEIF requires first-time activation via camera serial) | `https://support.d-imaging.sony.co.jp/app/imagingedge/en/instruction/1_3_support_img.php` | `HTTP 200` verbatim |

### 1.1 Explicit `ILCE-7C` Matrix Verification (`devices/` table, `HTTP 200`)

Direct row extraction from `https://support.d-imaging.sony.co.jp/app/imagingedge/en/devices/`:

| Feature Column | `ILCE-7C` | Notes |
| :--- | :---: | :--- |
| **RAW Development (`.ARW`)** | **✓** | Supported in `Edit` & batch `Viewer` export |
| **Remote Shooting — USB** | **✓** | Tethered PC Remote mode |
| **Remote Shooting — Wi-Fi** | **✓** | Supported |
| **Remote Shooting — Wired LAN** | — | Not supported on `ILCE-7C` |
| **Live View Display** | **✓** | Supported |
| **AF/MF toggle** | **✓** | Supported |
| **Custom white balance** | **✓** | Supported via Remote |
| **Priority setting of the mode dial** | **✓** | Supported |
| **Pixel Shift Multi Shooting** | — | Not supported on `ILCE-7C` |
| **Noise Reduction Shooting** | — | Not supported on `ILCE-7C` |
| **Shooting for HDR (Composite RAW)** | — | Not supported on `ILCE-7C` |
| **Extended RAW Processing** | — | Not supported on `ILCE-7C` |
| **Focus Frame Display in Viewer** | — | Not supported on `ILCE-7C` |

---

## 2. `Edit` Module Capabilities for Raw `.ARW` Processing

All capabilities verified against official Sony documentation (`instruction/3_3_retouching.php`, `5_2_development.php`, `5_3_save_adjustment.php`, `6_2_color_management.php`, `1_3_support_img.php`):

> [!WARNING]
> **RAW-only requirement:** Sony's `3_3_retouching.php` explicitly warns that when opening **JPEG, TIFF, or HEIF**, `Edit` restricts tools to tone curve, shading compensation, rotation, Display Control, cropping, and inclination correction. **`Creative Style`, `White Balance`, and `D-Range Optimizer` require raw `.ARW` files.** Also, `Edit` edits `.ARW` non-destructively via a setting file — original `.ARW` pixel data is never modified. Note that `Picture Profile` is **not** editable/accurately reflected in `Viewer`/`Edit` (acceptable here since native `Creative Style` requires `Picture Profile = Off`).

| Capability | Official Sony `Edit` Support | Exact Controls & Constraints | Parity / Verification Note vs `ILCE-7C FW 2.03` |
| :--- | :---: | :--- | :--- |
| **`Creative Style`** (`Standard` / `Portrait` / `Neutral` / `Clear` / `Light`, etc.) | **✓** | `"The Creative Style / Creative Look name and setting details are the same as those of the camera you are using."` Plus **`Contrast`**, **`Saturation`**, **`Sharpness`** palettes. | **Do NOT use** extra `Edit`-only tonal sliders (`Highlights`, `Shadows`, `Whites`, `Blacks`, `Fade`) during Level A native parity tests — leave them at `0` so only hardware-valid `ILCE-7C` parameters are evaluated. |
| **`White Balance` & WB Fine Adjustment (`B/A`, `G/M`)** | **✓** *(with UI caveat)* | `3_3_retouching.php` documents 5 controls: **(A) Camera setting** (as-shot WB), **(B) Preset** (+ fine-tune slider), **(C) Color temperature** (Amber–Blue slider / numeric value), **(D) Specify gray point** (Pick Color / Area Selection), **(E) Color correction** (Green–Magenta cast correction). | **UI Step Grid Caveat:** Sony's web doc describes sliders rather than explicitly printing the camera's `B7–A7 (0.5 step)` × `G7–M7 (0.25 step)` numeric grid. Exact mapping between `Edit` sliders and `ILCE-7C` `0x2026` (`WBShiftAB_GM_Precise`) grid steps is **`UNVERIFIED UNTIL UI INSPECTED`**. Keep `(A) Camera setting` to preserve embedded `0x2026` shift on initial baseline parity checks. |
| **`D-Range Optimizer` (`DRO`)** | **✓** *(with label caveat)* | `3_3_retouching.php` documents **`Off` / `Auto` / `Manual`** with **`[Amount]` slider** (for non-composite images; `HDR effect` only appears on composite HDR). | `ILCE-7C` hardware exposes `Off / Auto / Lv1–Lv5`. Note `4.1.00` added `Lv6–8` for newer bodies (e.g., `ILCE-7RM6`) — **must stay ≤ `Lv5` for `ILCE-7C`!** Confirm exact discrete `Lv1–Lv5` vs `[Amount]` tick mapping in UI once installed. |
| **Full-Resolution Export: `TIFF 16-bit` / `JPEG` & `ICC` Profile** | **✓** *(exact bit-depth label to verify on install)* | `5_2_development.php` specifies Output dialog fields: `File name`, `File type` (**JPEG** or **TIFF**), `Compression`, **`Color space`** (`sRGB` / `Adobe RGB`, or camera-shot space), and **`image size (pixels)`** (full-res supported). Windows monitor color management: `Viewer → Tools → Settings → Color Management` (`[sRGB]` or `[Other monitor profile]`, `6_2_color_management.php`). | Official `5_2_development.php` is concise and does **not** literally print `"16-bit"` or `"Embed ICC profile"` on that page; Sony references 16-bit TIFF preservation in HEIF/TIFF conversion docs and community reports confirm `TIFF (16bit)` / `TIFF (8bit)` options in `Edit`. **Verify actual output TIFF bit depth & embedded ICC tag with `exiftool`/header inspection on the first test export once installed.** |
| **Batch Processing & Recipe Save/Load** | **✓ (GUI-only)** | `5_3_save_adjustment.php`: (1) `Edit → Image Processing Settings → Copy` / `Paste`; (2) `Edit → Image Processing Settings → Save...` & `Load and Apply Settings...` (saves reusable settings file; exact extension **not** published on Sony's page — do not assume `.ied`); (3) **`Viewer` Batch:** select multiple `.ARW` → `Output`/`Export...` → **`[Apply the selected image processing settings to each RAW file]`** → `Browse...` → `Continue` (opens **Batch Processing** dialog). | **No CLI / Headless Mode:** Sony documents **GUI-only** operation — no official command-line flags, SDK, or scripting API exists. Automating `S01–S08` requires manual GUI execution by William (fast for 8 files × 4–5 recipes ≈ 5–10 minutes). |
| **Coexistence with Lightroom / Photoshop** | **✓** | Standalone app (`Remote`/`Viewer`/`Edit`). Official FAQ even documents optional `Auto Import` / hot-folder integration with **Lightroom Classic**, **Photoshop**, **Bridge**, and **Capture One**. | **Zero conflict** with Lightroom catalogs or Photoshop settings. Never point `Viewer` directly at active client catalogs; run strictly against isolated `arw_copies/` folder. |

### 2.1 What `Imaging Edge Edit` Can vs Cannot Validate

- **CAN validate (`LEVEL A`):** Genuine Sony desktop RAW demosaic, `Creative Style` (`Portrait`/`Light`/`Clear`/`Neutral`/`Standard`) color matrix & tone curves, `Contrast`/`Saturation`/`Sharpness` response, `DRO` local tone mapping (`Off`/`Auto`/`Lv1–Lv5`), highlight/shadow roll-off, and full-res `TIFF`/`JPEG` ICC output — eliminating the circularity of Phase 22B's mathematical `LEVEL B` approximation.
- **CANNOT validate:**
  1. **Real-time in-camera AWB metering** (`Priority Set in AWB`, `Shutter AWB Lock`, `AWB Lock Hold/Toggle`, framing-dependent AWB drift across the 8 real-world scenes — `Edit` only reads static per-frame WB metadata or manual overrides).
  2. **100% bit-exact equivalence to `ILCE-7C FW 2.03` embedded BIONZ X hardware ISP** (desktop software demosaic/DRO can show minor differences vs in-camera JPEG engine; final confirmation always requires `LEVEL C` real-camera `RAW+JPEG` shots).
  3. **Custom LUT / HSL features** (`ILCE-7C` native menu has neither).

---

## 3. Standalone Approval Proposal for William (Manual Install Decision)

| Decision Criterion | Details for William's Approval |
| :--- | :--- |
| **Proposed Action** | William **manually downloads & installs** official **Sony Imaging Edge Desktop (`1.2.03` launcher + `Remote/Viewer/Edit 4.1.01 Win`)** from `https://support.d-imaging.sony.co.jp/app/imagingedge/en/` (no Sony account login required; Antigravity will **NOT** download or install it). |
| **Primary Benefit (`LEVEL B` → `LEVEL A`)** | Eliminates offline simulator circularity by rendering authorized `.ARW` copies through Sony's **genuine RAW demosaic + Creative Style + DRO engine** at full 24 MP resolution (`6000 × 4000`), verifying whether `Light (0/+3/-1) DRO Lv4` (CLEAR) and `Clear (-1/-1/-2) DRO Lv5` / `Light (0/+1/-2) DRO Auto` (FL) behave cleanly on skin, sky (`S05`), backlight (`S06`), and high-ISO shadows (`S08`) *before* any real-camera field test. |
| **OS & System Requirements** | **Windows 11** (Intel/AMD x64, ≥ `1280×720`, ARM unsupported). **Caveat:** If `LaptopHuyHoang` runs **Windows 10**, Sony no longer lists Windows 10 as officially supported post-`2025-10-14` EOS — verify OS version before installing. |
| **Disk Space Budget** | App install: **~`100 MB–1 GB`** *(estimate — unverified against official Sony page; confirm during install)*. Working output for 8 full-res `16-bit TIFF` × 4 recipes = `32` uncompressed ~`144 MB` TIFFs ≈ **`4.6 GB`** (+ temporary cache). Recommend **≥ `10 GB` free SSD space** (`20+ GB` comfortable headroom). |
| **Impact on Existing Tools & Data** | **Zero impact** on Adobe Lightroom / Photoshop / catalogs / plugins. **Zero** firmware changes (`NO-GO` preserved; `isp_sync_gate = 0`). **Zero** modifications to `frozen/`, Phase 22A–22D files, or original client photos/cards. |
| **Key Limitations to Accept** | GUI-only (no CLI automation); **no** real-time AWB metering simulation; minor possible delta vs BIONZ X hardware JPEG (`LEVEL C` still required for final sign-off); `Edit` WB/DRO slider-to-camera-step equivalence must be confirmed visually on first launch. |
| **Authorized `.ARW` Batch Plan (`S01–S08`)** | **Pre-check:** confirm William has provided isolated, SHA-256-logged copies of the 8 authorized `.ARW` files in an isolated staging folder (`arw_copies/`, **NOT** original cards or Lightroom library).<br>**Step 1 (Parity):** Export `1` test frame (`S01`) with `Camera Setting` (as-shot WB + `Portrait C-1/S+1/Sh0` + `DRO:Auto`) as **full-res `16-bit TIFF` (`sRGB`)**; verify bit depth, pixel dims, embedded ICC tag, and compare ΔE00 vs `P17B_S01_ooc.jpg` (confirm desktop-vs-body gap). Also record `Adobe RGB` option availability.<br>**Step 2 (Recipes — save 1 recipe file per config in `Edit`, batch-export all 8 `.ARW` via `Viewer`):**<br>  • `R0_BASELINE`: `Portrait (C-1, S+1, Sh-1)`, `DRO:Auto`, `Camera Setting WB` *(note: check `0x2026` as-shot vs `B2.0/M1.25` parity)*<br>  • `R1_CLEAR_22B`: `Light (C0, S+3, Sh-1)`, `DRO:Lv4`, WB aligned to `B2.5/M1.5` *(once slider mapping verified)*<br>  • `R2_FL_22B`: `Clear (C-1, S-1, Sh-2)`, `DRO:Lv5`, WB aligned to `B2.5/M1.5`<br>  • `R3_FL_LIGHT_TIE`: `Light (C0, S+1, Sh-2)`, `DRO:Auto`, WB aligned to `B2.5/M1.5`<br>  • *(Optional)* `R4_*`: locked conservative 22E.2 candidates *(keeping Tuning `S01, S02, S03, S05, S06` separate from Hold-out diagnostic `S04, S07, S08` — NO tuning on old Hold-out!)*.<br>**Step 3 (Handoff):** Re-hash all `.ARW` copies (`SHA-256` unchanged), save exports in a **new** isolated folder (e.g., `level_a_ied_exports/`), then score with `phase22e_portrait_scorer.py` (`sRGB` parity) keeping `evidence_level = LEVEL_A_IMAGING_EDGE`. |
| **William's Decision** | **`[ ] YES — I will manually install Imaging Edge Desktop on Windows 11/x64 and stage S01–S08 .ARW copies`** &nbsp;&nbsp; **`[ ] NO — Stay on LEVEL B until direct LEVEL C native menu test`** |

---

## 4. Source Register (All Read-Only, `2026-12-23`)

1. Sony Imaging Edge Desktop Portal (`HTTP 200`): `https://support.d-imaging.sony.co.jp/app/imagingedge/en/`
2. Sony Download Redirect (`HTTP 200`): `https://support.d-imaging.sony.co.jp/app/imagingedge/en/download/` → `https://creatorscloud.sony.net/catalog/ie-desktop/index.html?s_tc_caqr=from_web_help`
3. Sony Supported Devices (`HTTP 200`, `ILCE-7C` row): `https://support.d-imaging.sony.co.jp/app/imagingedge/en/devices/`
4. Sony Supported Images (`HTTP 200`): `https://support.d-imaging.sony.co.jp/app/imagingedge/en/instruction/1_3_support_img.php`
5. Sony Edit Adjustments (`HTTP 200`): `https://support.d-imaging.sony.co.jp/app/imagingedge/en/instruction/3_3_retouching.php`
6. Sony Export JPEG/TIFF (`HTTP 200`): `https://support.d-imaging.sony.co.jp/app/imagingedge/en/instruction/5_2_development.php`
7. Sony Save/Apply/Batch Processing (`HTTP 200`): `https://support.d-imaging.sony.co.jp/app/imagingedge/en/instruction/5_3_save_adjustment.php`
8. Sony Color Management (`HTTP 200`): `https://support.d-imaging.sony.co.jp/app/imagingedge/en/instruction/6_2_color_management.php`
9. Sony FAQs (`HTTP 200`): `https://support.d-imaging.sony.co.jp/app/imagingedge/en/faqs/`
10. Internal Context (read-only): `08_PHASE22_NATIVE_MATCHING/antigravity/PHASE22B_NATIVE_RECIPE_REPORT.md` & `phase22e/muse/PHASE22E_SCORING_AND_STABILITY_SPEC.md`
