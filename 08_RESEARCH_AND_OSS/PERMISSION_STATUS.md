# Permission & Licensing Boundary Status (`08_RESEARCH_AND_OSS/`)

> **GOVERNANCE RULE:** Never treat a personal discussion with one repository author as a license grant for third-party dependencies bundled inside that repository. Never copy, redistribute, or build commercial/paid-shoot deliverables on top of `PolyForm-Noncommercial-1.0.0`, `GPL-2.0/3.0`, or unverifiable (HTTP 404) code without an explicit written license waiver from the actual copyright holder(s).

---

## 1. Strict Separation: Thiện (`tinthien7918/ABayCine`) Discussion Scope vs Third-Party Dependencies

### A. Thiện-Owned Original Code in `tinthien7918/ABayCine` (Commit `7524ae9a28c21a503bce9acc5da51d9813d05190`)
- **Status:** `SCOPED_PERSONAL_DISCUSSION` — William has had direct personal discussion with Thiện regarding his original work within an agreed scope.
- **Current Action Applied:** **ZERO code copied** into `03_SOURCE_CODE/`. Only general 640×480 UX layout proportions were observed for clean-room design reference.
- **Mandatory Requirement Before Any Code Reuse:**
  1. Treat Thiện's repository root license (`GPL-3.0`) as binding until a **written scope record** (explicitly naming allowed files, license terms, and commercial/paid-shoot rights) is signed/recorded by Thiện.
  2. Note residual header conflict inside `menu_a7c2.c` (line 2 cites MIT while root `LICENSE` is `GPL-3.0`); do not rely on the conflicting comment without written confirmation.
  3. All firmware deployer, kernel (`cine_venc.c`), and `cine_rlcd60.c` files remain **EXCLUDED** under `FIRMWARE ENGINEERING: FROZEN` and `REAL CAMERA DEPLOYMENT: NO-GO`.

### B. Third-Party Dependencies Bundled Inside `tinthien7918/ABayCine` (NOT Covered by Thiện)
Thiện's personal discussion **CANNOT AND DOES NOT** grant rights to any third-party module bundled inside `ABayCine`. All of the following are **STRICTLY EXCLUDED**:

| Bundled Component in `ABayCine` | True Upstream Author / Repo | License | Why Excluded |
|---|---|---|---|
| `payload/{ScreenCal,ShutterSound,AspectCrop,MenuTouchFull,SoftSkinMenu}.mod`, `core.bin`, `mlv2*`, `a7c_*` | `waisiwei17/sony-a7c-open-plugin` & `yyffqq261020-yu/sony-a7c-fw203-adapter` | `PolyForm-Noncommercial-1.0.0` | Strictly noncommercial + Required Notice; incompatible with paid-shoot/commercial use. |
| `firmware_src/src/cine_falsecolor.c` | `abetllacer/a7iii-mods-private` (`b7ace77d`) | `GPL-3.0` | Third-party copyleft derivative + hardware VPH register writes (`0xF3445000`). |
| `lut_packs_56/*.BIN`, `cine_looks_56_data.h`, `builtin_18_looks.py` | `nolan2628/ZVE10-Plugin` (`d7ae429f`) | `GPL-3.0` | Third-party copyleft + `COLOR DESIGN FREEZE: ACTIVE`. |
| Cited Playback Trash flag (`libObj`) | `chanhf/sony-a7c-menu-touch-2.03` | `UNKNOWN (HTTP 404)` | Dead repository; license unverifiable. Only clean-room UX invariant kept (never override Trash in Playback). |
| `vendor/pmca/` | `ma1co/Sony-PMCA-RE` (`a82f5baa`) | `MIT` | Out of scope under `FIRMWARE ENGINEERING: FROZEN`. |

---

## 2. Complete List of Excluded / Insufficient-Rights Repositories

| Repository | License | Exclusion Category | Collaborator Rule |
|---|---|---|---|
| `waisiwei17/sony-a7c-open-plugin` (`88136fe8`, `v1.2.0`) | `PolyForm-Noncommercial-1.0.0` | `EXCLUDED_THIRD_PARTY_NC` | Do NOT copy or depend on without explicit upstream commercial waiver. Targets FW 2.00, not 2.03. |
| `yyffqq261020-yu/sony-a7c-fw203-adapter` (`864b3dc2`, `v1.1.0`) | `PolyForm-Noncommercial-1.0.0` | `EXCLUDED_THIRD_PARTY_NC` | Risk-signal reference only (`KNOWN_ISSUES.md` confirms no brick recovery). Do NOT copy code. |
| `harrisonzhenghanyu-web/a7c-look-picker` (`536f6fc9`, `v5.2`) | `PolyForm-Noncommercial-1.0.0` | `EXCLUDED_THIRD_PARTY_NC` | Targets FW 2.00; noncommercial. Do NOT copy code. |
| `AlphaPrism-dev/prism-research` (`sony_fbview.c`) | `GPL-2.0-or-later` | `EXCLUDED_COPYLEFT` | Originated from `a5000-emulator`. Do NOT copy code. |
| `abetllacer/a7iii-mods-private` (`b7ace77d`) | `GPL-3.0` | `EXCLUDED_COPYLEFT` | Wrong camera body (`ILCE-7M3`) + copyleft + frozen firmware scope. |
| `nolan2628/ZVE10-Plugin` (`d7ae429f`) | `GPL-3.0` | `EXCLUDED_COPYLEFT` | Wrong camera body (`ZV-E10`) + copyleft + color freeze. |
| `dino2048/ZV-E10-Custom-LUT` (`80c00a61`) | `GPL-3.0` | `EXCLUDED_COPYLEFT` | Wrong camera body (`ZV-E10`) + copyleft + color freeze. |
| `chanhf/sony-a7c-menu-touch-2.03` | `UNKNOWN (HTTP 404)` | `EXCLUDED_UNVERIFIABLE_404` | Unverifiable provenance. Do NOT copy code. |
| `AlphaPrism-dev/prism-loader`, `dino2048/zv-e10-toolkit`, `ma1co/OpenMemories-Framework`, `ma1co/Sony-PMCA-RE` | `MIT` | `EXCLUDED_FROZEN_SCOPE` | Permissive MIT, but USB/camera-deployment tooling is strictly out of scope while `FIRMWARE ENGINEERING: FROZEN`. |
| `rawpy` / `LibRaw` (optional PyPI shelf) | `MIT` + `LGPL-2.1-only OR CDDL-1.0` | `HOLD_PENDING_OWNER_DECISION` | Do NOT add as a dependency without William's explicit license-route approval. |

---

## 3. Clean-Room & Binary Distribution Checklist for Future Milestones
1. Before adding any new Python package, verify its license (MIT/BSD/Apache-2.0 preferred) and record it in `OSS_REFERENCE_MATRIX.csv`.
2. Before shipping any packaged binary (e.g., PyInstaller `.exe` or wheel bundle), generate a full native-library SBOM covering `numpy` (OpenBLAS) and `Pillow` bundled codecs.
3. Never commit or redistribute William's 13 frozen proprietary `.cube`/`.xmp`/table assets in any public or external repository.
