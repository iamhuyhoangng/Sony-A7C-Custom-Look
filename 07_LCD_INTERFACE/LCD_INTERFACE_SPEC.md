# Sony A7C LCD Interface Specification (`07_LCD_INTERFACE/`)

> **GOVERNANCE LOCKS:** `COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0 | BODY VERIFIED = 0/18 | GATE-02 = NO-GO | YICHEN = HIBERNATED`

## 1. Viewport & Visual Evidence Inventory
All visual evidence assets in this folder are copied from the verified RC2 product checkpoint (`work/dec29_rc2_wt/HOANG_A7C_DEC29_PRODUCT_RC2/`), verified at exact **640×480** resolution with **0 EXIF / 0 GPS metadata**.

### Screenshots (`screenshots/` — 11 PNGs, 640×480, 0 GPS EXIF)
| # | Filename | Screen / Mode | Key UI Elements & Honest Labeling |
|---|---|---|---|
| 1 | `01_disp1_live.png` | Live View — DISP1 | Active Look badge, simulated exposure/SD/battery telemetry (`SIM`), simulated AF box (`SIM`) |
| 2 | `01b_disp2_hist_level.png` | Live View — DISP2 | Live luminance histogram (`M` / highlight clip `%`), digital level gauge, Fn pill |
| 3 | `02_quick_look_selector.png` | Quick Look Selector | Rapid switching between `STOCK`, `CLEAR`, `FL`, and custom `.cube` LUT slots |
| 4 | `03_params_custom_lut.png` | Look Parameters & Custom LUT | Look strength slider (`0–100%`), contrast/highlights/shadows/fade/sharpness controls |
| 5 | `04_touch_control.png` | Touch Control & Gestures | Touch AF/Tracking/Shutter/Fn corner controls, gesture feedback ripple |
| 6 | `05_display_cal_after.png` | Display Calibration (After) | Monitor-only display calibration adjustments (explicit `MONITOR-ONLY` disclaimer) |
| 7 | `05b_display_cal_before.png` | Display Calibration (Before) | Baseline uncalibrated monitor preview for before/after comparison |
| 8 | `06_playback_af_frame.png` | Playback — With AF Data | Captured JPEG review, histogram, Protect/Delete actions, simulated AF frame overlay |
| 9 | `06b_playback_no_af_data.png` | Playback — Missing AF Data | Honest `NO AF DATA` badge when AF metadata is absent or non-finite |
| 10 | `07_protect_delete_guard.png` | Protect & Delete Guard | Confirmation modal defaulting safely to `Cancel`; protected shots blocked from deletion |
| 11 | `08_settings_governance.png` | Settings & Governance | Governance lock status, Protect defaults, synthetic telemetry disclosure |

### Video Walkthrough (`media/`)
- **`rc2_live_lcd_walkthrough.mp4`**: 640×480 H.264 BT.709-tagged walkthrough demonstrating live LCD switching, overlays, playback, and guard modals (offline PC simulation).

## 2. RC2.1 & Hotfix Ground-Truth Refinements
- **AF Ground-Truth Alignment (`test_rc21_minor_fixes.py`):** Verified normalized-to-pixel AF box alignment within `<= 1 px` across test coordinates `(0.35, 0.42)` and `(0.65, 0.28)` with explicit `SIM` labeling on OSD.
- **Coordinate & Gesture Safety (`input_dispatch.py`):** Clamps `norm(1, 1)` strictly inside valid image rectangle pixels `[x, x+w-1]`, sanitizes `NaN` and `±Inf` pinch scales, and prevents second-pointer gesture hijacking.
- **Known Visual Limitations (Documented Honestly):**
  - All 11 RC2 screenshots originate from a single indoor test scene; outdoor sunlight/backlight, portrait orientation, and real Sony A7C body LCD hardware (`BODY VERIFIED = 0/18`) remain unverified.
  - This interface is an **offline PC Tkinter simulator** (`04_LCD_SIMULATOR/a7c_lcd_simulator.py`), NOT Sony A7C camera firmware.
