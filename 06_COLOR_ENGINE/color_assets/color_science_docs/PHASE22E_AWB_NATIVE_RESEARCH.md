# PHASE 22E — BRANCH 2: `ILCE-7C FW 2.03` NATIVE AWB & MEMORY RECALL RESEARCH

> [!IMPORTANT]
> **GOVERNANCE, HONESTY & SCOPE BOUNDARIES**
> - `OFFLINE R&D: ACTIVE | COMMUNITY RESEARCH: ACTIVE | COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0`
> - **Hardware Target Strictly Locked:** **`Sony ILCE-7C` (Alpha 7C, `FW 2.03`, released `2026-04-15`)** — operational-stability firmware update only. **ZERO extrapolation** from `A7C II (ILCE-7CM2)`, `A7CR (ILCE-7CR)`, `A7 IV (ILCE-7M4)`, or `A7 III (ILCE-7M3)`.
> - **Primary Official Manual Verified (`HTTP 200`, `2026-12-23`):** Official Sony `ILCE-7C` Help Guide — `https://helpguide.sony.net/ilc/2020/v1/en/print.html` (`1,704,182` chars, single-page manual with exact section IDs `#TP1000...`).
> - **Dynamic AWB Disclaimer:** **Sony Imaging Edge Desktop (`Edit`) does NOT reproduce real-time in-camera AWB metering, scene recognition, face/skin weighting, or `Shutter AWB Lock` / `AWB Lock` transitions.** Every unmeasured dynamic AWB behavior below is explicitly tagged **`UNVERIFIED (REAL CAMERA REQUIRED)`**.
> - **Lens Warmth Disclaimer:** **William's perception that the Tamron 28-75mm F/2.8 Di III VXD G2 renders slightly warm is treated strictly as an UNVERIFIED SUBJECTIVE HYPOTHESIS**, **NOT** a measured optical or spectral transmission property. Confirming it requires a matched gray-card / ColorChecker test under identical light, manual WB, and camera body vs a reference lens (e.g., Viltrox 85mm).

---

## 1. Key Corrections Caught Against Common Cross-Model Assumptions

Before detailing mechanics, **three hardware/manual facts** verified directly from `helpguide.sony.net/ilc/2020/v1/en/print.html` correct common mix-ups with sibling Sony bodies (`A7 III`, `A7 IV`, `A7C II`):

| Topic | Common Assumption / Cross-Model Mix-up | Verified `ILCE-7C` Official Fact (`print.html`) | Evidence Anchor |
| :--- | :--- | :--- | :--- |
| **Mode Dial Memory Recall Positions** | `"MR 1/2"` (as on `A7 III` / `ILCE-7M3`) | **`ILCE-7C` has `3` internal slots on the mode dial: `1 / 2 / 3 (Memory recall)`** — **plus `M1–M4` (4 slots) on the inserted SD card.** | `#TP1000154207 [96]`, `#TP1000116132 [104]`, `#TP1000115515 [207]` |
| **Physical Custom Keys (`AEL` / `C1`)** | `"AF-ON / C1 / AEL"` (as on `A7 III`/`A7 IV`/`A7C II`) | **`ILCE-7C` has NO `AEL` button (`0` mentions in Help Guide) and NO `C1/C2/C3/C4` numbering (`0` mentions).** Official assignable keys: **`MOVIE Button`, `AF-ON Button`, `Fn/ Button`, `Center / Left / Right / Down Button`, `C Button`** *(plus lens focus-hold button if equipped).* | `#TP1000153434 [9]` |
| **Style System Name** | `Creative Look` (`FL`, `IN`, `SH` on `A7C II`/`A7 IV`) | **`ILCE-7C` uses `Creative Style` (13 presets + `Style Box 1–6`, `Contrast/Saturation/Sharpness` `-3..+3`)** — it does **NOT** have `Creative Look` (`FL`/`IN`/`SH`). | `#TP1000139964 [134]` |

---

## 2. Verified Mechanics & Constraints on `ILCE-7C FW 2.03`

### 2.1 `Priority Set in AWB` (`[131]`, `#TP1000147696`)

- **Menu Path:** `MENU → (Camera Settings1) → [Priority Set in AWB]`
- **Applies Only When:** `[White Balance]` is set to **`[Auto]`** (`AWB`). Displays `(Ambience)` or `(White)` icon when active (`#TP1000139961`).
- **Official Options (verbatim Help Guide summary):**
  - **`Standard`:** Standard auto white balance; camera automatically adjusts color tones.
  - **`Ambience`:** Prioritizes the color tone of the light source — suited for retaining a warm atmosphere (e.g., incandescent/tungsten light).
  - **`White`:** Prioritizes reproducing white as neutral when the light source color temperature is low (aggressively neutralizes warm/orange casts).
- **Important Interaction with `WB Shift B2.5, M1.5`:** The `B/A` (`0.5` step) × `G/M` (`0.25` step) fine-adjustment offset stacks *on top of* AWB's chosen white point. If `Priority Set in AWB = White` is used with a cool shift like `B2.5, M1.5` under warm indoor tungsten, the combined result could push skin/walls overly cool/magenta; conversely, `Ambience` + `B2.5, M1.5` may preserve warm ambiance while offsetting some yellow cast. Exact combined magnitude is **`UNVERIFIED (REAL CAMERA REQUIRED)`**.

### 2.2 `Shutter AWB Lock` (`[133]`, `#TP1000154342`, still images only)

- **Menu Path:** `MENU → (Camera Settings1) → [Shutter AWB Lock]`
- **Applies Only When:** `[White Balance]` is set to **`[Auto]`** or **`[Underwater Auto]`**.
- **Official Options (verbatim):**
  - **`Shut. Halfway Down`:** Locks WB while the shutter button is pressed halfway down, even in AWB. WB also remains locked during continuous shooting.
  - **`Cont. Shooting`:** Locks WB to the setting determined in the **first shot** during continuous shooting, even in AWB (free to re-evaluate between separate shutter releases / bursts).
  - **`Off`:** Normal continuous auto white balance with no shutter-triggered lock.
- **Interaction with `AF-C`, Back-Button Focus (`AF-ON`) & Continuous Burst Shooting:**
  1. **`AF-C` + half-press shutter + recompose:** With `Shut. Halfway Down`, WB locks at initial half-press and holds while recomposing under constant light — good for framing consistency, **bad** if tracking a moving subject from sun into shade while keeping half-press held (WB stays stuck on the starting light source!).
  2. **`AF-C` + burst (`Hi+`/`Hi`/`Mid`):** With `Cont. Shooting`, Frame 1 sets the WB for the entire burst — prevents mid-burst color jumping across frames of the same pose/sequence. If the subject crosses a shadow boundary mid-burst, later frames remain locked to Frame 1 WB (deliberate consistency-over-adaptation trade-off).
  3. **Back-Button Focus (`AF-ON`, `AF w/ Shutter = Off`):** Pressing `AF-ON` focuses independently of the shutter half-press; `Shutter AWB Lock` is tied to the **shutter button**, NOT `AF-ON` — exact timing relative to live-view metering refresh when using `AF-ON` + quick full-press is **`UNVERIFIED (REAL CAMERA REQUIRED)`**.
  4. **Burst Aperture Caveat (`AF-C` context):** Sony bodies restrict continuous AF updates past `F11` (first-frame AF lock behavior), and heavy RAW bursts can pressure buffer/CPU; exact AWB lock latency/flicker interaction during `Hi+` electronic/mechanical bursts is **`UNVERIFIED (REAL CAMERA REQUIRED)`**.
  5. **Flash Warning (verbatim `#TP1000154342`):** Locking AWB before flash fires causes unnatural tones because WB was computed without flash light. Set `[Shutter AWB Lock]` to **`Off`** or **`Cont. Shooting`** (and avoid `AWB Lock Hold/Toggle`), or use **`[Flash]`** preset.

### 2.3 `AWB Lock Hold` & `AWB Lock Toggle` (`#TP1000154342` & `#TP1000153434`)

- **Menu Path:** `MENU → (Camera Settings2) → [Custom Key]` (available separately for **still image** and **movie** modes).
- **Applies Only When:** `[White Balance]` is set to **`[Auto]`** or **`[Underwater Auto]`**.
- **Mechanics (verbatim `#TP1000154342`):**
  - **`AWB Lock Hold`:** Suspends automatic white balance adjustment *only while* the assigned custom key is pressed and held down.
  - **`AWB Lock Toggle`:** Locks AWB with one press; remains locked until pressed a second time to release.
- **Verified `ILCE-7C` Assignable Keys (`#TP1000153434`):**
  - `MOVIE Button`, `AF-ON Button`, `Fn/ Button`, `Center / Left / Right / Down Button`, `C Button` *(plus lens focus-hold button if equipped)*.
  - **NO `AEL` button and NO `C1/C2` labels on `ILCE-7C`.**
  - **Ergonomic suggestion (subject to William's preference):** `C Button` or `MOVIE Button` (in Still mode) for `AWB Lock Toggle` avoids displacing `AF-ON` (back-button focus) or `Fn` (quick menu). Verify button ergonomics & visual lock indicator icon on-body (**`UNVERIFIED (REAL CAMERA REQUIRED)`**).
- **Flash Warning:** Do **not** leave `AWB Lock Toggle` engaged when shooting flash (`#TP1000154342`).

### 2.4 `Creative Style` & `Style Box 1–6` (`[134]`, `#TP1000139964`)

- **Verified: `ILCE-7C` DOES HAVE `Style Box 1–6`!**
  - Verbatim `#TP1000139964`: *"Registering preferred settings (Style Box): Select the six style box (the boxes with numbers on the left side) to register preferred settings. Then select the desired settings using the right button. You can call up the same style with slightly different settings."*
- **13 Preset Styles:** `Standard`, `Vivid`, `Neutral`, `Clear`, `Deep`, `Light`, `Portrait`, `Landscape`, `Sunset`, `Night Scene`, `Autumn leaves`, `Black & White`, `Sepia`.
- **Per-Style & Per-Style-Box Persistence:** `Contrast` (`-3..+3`), `Saturation` (`-3..+3`, disabled on `B&W`/`Sepia`), and `Sharpness` (`-3..+3`) are stored per preset *and* independently inside each of the 6 `Style Box` slots. So William can keep `Portrait` untouched AND store e.g. `Light (0/+3/-1)` in `Style Box 1`, `Clear (-1/-1/-2)` in `Style Box 2`, and `Light (0/+1/-2)` in `Style Box 3` simultaneously.
- **Hard Conflicts (`Creative Style` forced to `Standard`):** `Intelligent Auto`, `Picture Effect != Off`, or `Picture Profile != Off`.
- **Related `DRO` & `Color Space` Anchors:**
  - `D-Range Optimizer` (`#TP1000139959 [120]`): `Off / Auto / Lv1–Lv5`; forced to **`Off`** if `Picture Effect != Off` or `Picture Profile != Off`; Sony warns higher levels may increase image noise.
  - `Color Space (still image)` (`#TP1000115537 [136]`): `sRGB` (default) / `AdobeRGB` (filename prefixed with `_`).

### 2.5 `Memory Recall` (`1 / 2 / 3` Dial & `M1–M4` SD Card) & Parameter Persistence Matrix

- **Official `ILCE-7C` Slots (`#TP1000154207`, `#TP1000116132`, `#TP1000115515`):**
  - **Mode Dial (internal camera body):** **`1`, `2`, `3`** (3 sets — **NOT** just `1/2`!).
  - **SD Memory Card:** **`M1`, `M2`, `M3`, `M4`** (4 additional sets; visible only when card is inserted; erased when card is formatted; portable only across same-model `ILCE-7C` bodies).
  - **Recall path:** Turn mode dial to `1`, `2`, or `3` (press left/right on wheel to select `M1–M4`), or `MENU → (Camera Settings1) → [Recall]`.
  - **Explicit Exclusion in Official Help Guide:** `"Program Shift cannot be registered."`
- **Strict Honesty Disclosure on Parameter Persistence:** Official `ILCE-7C` HTML Help Guide **`#TP1000115515` does NOT publish an exhaustive itemized list!** It states verbatim only: *"You can register various functions for shooting. The items that can actually be registered are displayed on the menu of the camera. Aperture (F number) / Shutter speed."* Meanwhile, community reports **conflict** specifically on whether `Shutter AWB Lock` is stored per Memory Recall slot vs held globally!

| Parameter | Stored in `MR 1/2/3` & `M1–M4`? | Official `ILCE-7C` Help Guide (`#TP1000115515`) | Community / Cross-Body Reports | Required Verification Status |
| :--- | :---: | :--- | :--- | :--- |
| **`Creative Style` (+ C/S/Sh or `Style Box` selection)** | **Likely YES** *(verify)* | Not itemized verbatim in `#TP1000115515` | Widely reported as saved per MR slot on Sony Alpha bodies (caveat: live changes while in MR do not persist unless re-registered) | **`UNVERIFIED (REAL CAMERA REQUIRED)`** |
| **`White Balance` mode + `WB Shift` (`A–B` / `G–M`)** | **Likely YES** *(verify)* | Not itemized verbatim in `#TP1000115515` | Widely reported as saved per MR slot; *caveat:* capturing a **new Custom WB** reading is reportedly locked out while dial is on `1/2/3` (must switch to `P/A/S/M`) | **`UNVERIFIED (REAL CAMERA REQUIRED)`** |
| **`Priority Set in AWB` (`Standard`/`Ambience`/`White`)** | **Likely YES** *(verify)* | Not itemized verbatim in `#TP1000115515` | Reported as saved per MR slot by some Sony guides; **not** officially enumerated for `ILCE-7C FW 2.03` | **`UNVERIFIED (REAL CAMERA REQUIRED)`** |
| **`DRO` (`Off`/`Auto`/`Lv1–Lv5`)** | **Likely YES** *(verify)* | Not itemized verbatim in `#TP1000115515` | Widely reported as saved per MR slot on Sony Alpha bodies | **`UNVERIFIED (REAL CAMERA REQUIRED)`** |
| **`Shutter AWB Lock` (`Off`/`Shut. Halfway Down`/`Cont. Shooting`)** | **CONFLICTING REPORTS** | Not itemized verbatim in `#TP1000115515` | **Contradiction found:** some Sony references claim saved per MR slot; DPReview/community threads report it behaves as a **global camera setting** (not overwritten independently per MR slot) | **`UNVERIFIED (REAL CAMERA REQUIRED)`** |
| **`Custom Key` assignments (e.g., `AWB Lock Toggle`)** | **Likely GLOBAL** *(verify)* | Not itemized verbatim in `#TP1000115515` | Widely reported as **global** body-level settings across MR slots | **`UNVERIFIED (REAL CAMERA REQUIRED)`** |

- **Also note `Reg. Custom Shoot Set` (`[208]`, `#TP1000153242`):** Temporarily recalls `Recall Custom hold 1–3` while holding a custom button in **`P/A/S/M`**. Official Help Guide lists *"Exposure / Focus setting / Drive mode (other than self-timer)"* — does **NOT** document `Creative Style`, `WB`, `DRO`, or `Shutter AWB Lock` as recallable items (confirm on-body checkbox menu: **`UNVERIFIED (REAL CAMERA REQUIRED)`**).
- **30-Second On-Body Verification Protocol (safe native menu, zero firmware risk):** Set slot `1` to `{Portrait, AWB B2/M1, Ambience, DRO Lv1, Shutter AWB Lock: Off}` and slot `2` to `{Light, Daylight A1/G1, White, DRO Lv4, Shutter AWB Lock: Cont. Shooting}`; register both; switch dial `1 ↔ 2` and inspect which parameters switch vs remain unchanged. Record exact FW `2.03` behavior.

---

## 3. Color-Stability Analysis Across 8 Real-World Portrait / Travel Scenarios

> [!WARNING]
> **DUAL REMINDER**
> 1. **Tamron 28-75mm F/2.8 G2 slight warmth:** **unverified subjective hypothesis** (NOT measured spectral transmission). Do **not** compensate `WB Shift` solely based on an assumed Tamron warmth tint until verified via matched gray-card/ColorChecker shooting on identical body & lighting vs another lens (e.g., Viltrox 85mm).
> 2. **Imaging Edge Edit cannot simulate dynamic AWB.** All dynamic AWB behavior ratings across scenarios `(a)–(h)` below are **`UNVERIFIED (REAL CAMERA REQUIRED)`**.

| # | Scenario | Core AWB Color-Stability Risk (under `AWB` + `B2.5, M1.5`) | Interaction w/ `Creative Style` & `DRO` | Recommended Native Mitigation (`ILCE-7C FW 2.03`) | Verification Status |
| :-: | :--- | :--- | :--- | :--- | :---: |
| **(a)** | **Recomposing under same light** | Shifting background hue/luminance ratios (sky vs wall vs foliage) during recompose causes AWB to drift frame-to-frame even though incident light on the subject did not change. | Low on `DRO` unless shadow/highlight area ratio shifts strongly; `Light + S+3` amplifies even small AWB drifts into visible tint shifts. | **`Shutter AWB Lock = Shut. Halfway Down`** *(if shutter half-press held during recompose)*, **OR `AWB Lock Toggle`** assigned to `C Button` / `MOVIE Button` to lock WB once on the subject. | **`UNVERIFIED (REAL CAMERA REQUIRED)`** |
| **(b)** | **Full-body → close-up face** | Wide frame includes sky/ground/clothing; tight frame is dominated by skin + hair. AWB can shift warmer or cooler/greener as non-skin reference neutrals disappear from metering. | `DRO Auto` may also raise/lower brightness between wide vs tight framing (changing perceived skin chroma), compounding perceived WB shift. | Use **`AWB Lock Toggle`** (lock on medium shot before punching in) OR fixed **`Daylight`/`Shade`/`Kelvin`** under steady outdoor light; test `DRO Lv4` vs `Auto` stability. | **`UNVERIFIED (REAL CAMERA REQUIRED)`** |
| **(c)** | **Heavy green foliage in frame** | Dense sunlit green leaves reflect yellow-green light onto skin *and* dominate frame average; AWB may over-correct **toward magenta**, pushing foliage muddy or skin overly pink (compounded by `M1.5` shift!). | `Portrait` vs `Light (S+3)`: elevated saturation magnifies green-yellow foliage cast or magenta skin rebound. *(Ref: Phase 22B `S01/S02` pine forest scenes!)* | Use **`AWB Lock Toggle`** on neutral reference / patch before framing deep foliage, or **dial back `M` shift** (`M0.5–M1.0`) if testing `Light + S+3`; consider `Custom WB` on gray card in shaded forest. | **`UNVERIFIED (REAL CAMERA REQUIRED)`** |
| **(d)** | **Large white dress / áo dài filling frame** | Large reflective white fabric can serve as a near-neutral anchor — *or* trick AWB/exposure if tinted by sky/ground bounce (blue shade bounce turns dress cyan; grass bounce turns dress green; AWB over-corrects opposite!). | **`DRO Lv4/Lv5`** may flatten highlight texture or shift white-fabric chroma slightly; risk of highlight clipping if paired with `+EV` (Phase 22E warns checking `white_dress` ROI). | Meter/lock exposure + **`AWB Lock Hold/Toggle`** or **`Priority Set in AWB = White`** (only if neutral white desired under warm light; watch skin warmth!); keep `AWB` cautious outdoors — test **`Daylight`/`Shade`** or **`Custom WB`** + `-0.3 EV` guard. | **`UNVERIFIED (REAL CAMERA REQUIRED)`** |
| **(e)** | **Sunlight → shade transition** | Sudden ~`5200–5600 K` → `6500–7500 K` jump. **If `Shut. Halfway Down` or `AWB Lock Toggle` is accidentally left engaged**, shaded portraits turn strongly **blue/cyan** (worse with `B2.5`!). If `AWB Off` lock, AWB adapts *but* transition frames vary. | `DRO Auto` jumps dramatically from sun to open shade; high `DRO` lifts shadows while AWB swings temperature. | **`Shutter AWB Lock = Cont. Shooting`** *(NOT `Shut. Halfway Down` while moving across light zones!)*; **avoid leaving `AWB Lock Toggle` ON** when walking between sun and shade; bracket **`Standard` vs `Ambience`** in `Priority Set in AWB`. | **`UNVERIFIED (REAL CAMERA REQUIRED)`** |
| **(f)** | **Strong backlight** | Bright sun/sky behind subject dominates luminance metering & introduces flare/veiling haze; AWB may cool shadows excessively or swing erratically between golden rim light vs sky blue. *(Ref: Phase 22B/22E `S06` severe highlight clipping `12–13.8%` & shadow clipping `7.18%` on `CLEAR 22B`!)* | **`DRO Lv4/Lv5`** lifts deep backlit shadows strongly (helpful dynamically but raises shadow noise and can alter dark-zone color/crush blacks in `S06`). Lower `Contrast` (`-1`) softens flare edges differently than `Light (C0, S+3)`. | Lock WB **before** aiming directly into the sun (`AWB Lock Hold/Toggle` or fixed **`Daylight`/`Cloudy`**), set **`Shutter AWB Lock = Cont. Shooting`** for backlit bursts, and test **`DRO Auto` / `Lv2–Lv3`** vs `Lv4/Lv5` to check clipping & color stability. | **`UNVERIFIED (REAL CAMERA REQUIRED)`** |
| **(g)** | **Continuous burst shooting** | Unconstrained `AWB` (`Off`) shifts WB frame-by-frame across a burst as subject pose, passing foliage, flickering lamps, or flare angle changes — painful color matching in post. | `DRO Auto` may also shift per-frame exposure/tone curve across frames during a burst; fixed `DRO Lv` eliminates `Auto` decision variance *(unverified on FW 2.03)*. | Set **`Shutter AWB Lock = Cont. Shooting`** (locks all frames in burst to Frame 1 WB while letting each new burst re-meter). If light is flickering artificial LED/fluorescent, combine with `[Anti-flicker Shoot.]` (`#TP1000147691`) and test `AF-C` burst consistency. | **`UNVERIFIED (REAL CAMERA REQUIRED)`** |
| **(h)** | **Mixed indoor stilt-house / homestay lighting** | Warm tungsten/amber LEDs (`~2700–3200 K`), cool daylight windows (`~6000–7500 K`), and possibly spiked fluorescent/cheap LEDs (green/magenta tint!) collide inside the same room. Small camera pan shifts AWB wildly between orange, neutral, and blue-green. | **`DRO Lv4/Lv5`** aggressively lifts dark wooden stilt-house interiors (`ISO 1600–3200+`, ref. `S08` ISO 3200) — **triggers Sony's explicit `#TP1000139959` noise warning** (chroma speckle exacerbates AWB instability). `B2.5, M1.5` stacks *on top of* `White` priority → risk of sickly cool/magenta skin near windows! | Test **`Priority Set in AWB = Ambience` vs `Standard` vs `White`** side-by-side (`RAW+JPEG`). For consistent multi-shot series in one room, **switch off AWB** → use **fixed Kelvin** (compromise `~4000–4800 K` toward dominant face light) or **`Custom WB`** measured near the subject's face (`P/A/S/M` mode!). Prefer **`DRO Auto`/`Off`/`Lv1–Lv2`** at high ISO. | **`UNVERIFIED (REAL CAMERA REQUIRED)`** |

---

## 4. Recommended Minimal `LEVEL C` Real-Camera Verification Matrix (Future — Requires Explicit Go-Ahead)

*(Safe native-menu `RAW+JPEG` test only — zero firmware changes; **DO NOT execute yet** while `REAL CAMERA DEPLOYMENT: NO-GO` remains active for deployment workflows.)*

1. **Lens Warmth Falsification Test:** Same `ILCE-7C FW 2.03`, fixed manual WB `5500 K / A0 G0`, locked manual exposure, gray card + ColorChecker under steady diffused daylight — shoot **Tamron 28-75mm G2** vs **Viltrox 85mm** back-to-back to measure Δa*/Δb* objectively (confirm or refute William's warmth hypothesis).
2. **`Memory Recall` Persistence Check (30 s):** Test `1 ↔ 2` dial switching on FW `2.03` for all 5 parameters (`Creative Style`, `WB + WB Shift`, `Priority Set in AWB`, `DRO`, **`Shutter AWB Lock`**) + `M1–M4` card recall + whether `Custom WB` capture is locked out inside `1/2/3`.
3. **Dynamic AWB Stress Loop:** Test scenarios `(a)–(h)` comparing `AWB Off` vs `Cont. Shooting` vs `Shut. Halfway Down` vs `AWB Lock Toggle (C Button)` and `Priority Set in AWB` (`Standard`/`Ambience`/`White`), shooting `RAW+JPEG` so both static color and real-time frame-to-frame AWB ΔE00 / Δh° variance are measured directly.

---

## 5. Source Register (All Read-Only, `2026-12-23`)

1. Official Sony `ILCE-7C` Help Guide (`HTTP 200`, `1.7 MB`): `https://helpguide.sony.net/ilc/2020/v1/en/print.html`
   - `#TP1000153434` `[9]` — Custom Key (exact `ILCE-7C` button roster)
   - `#TP1000154207` `[96]` — List of mode dial function (`1 / 2 / 3`)
   - `#TP1000116132` `[104]` — Recall (`1, 2, 3`, `M1–M4`)
   - `#TP1000139959` `[120]` — D-Range Optimizer (`DRO`: `Off/Auto/Lv1–Lv5`, noise warning, `PP/PE` lock)
   - `#TP1000139961` `[130]` — White Balance (AWB icons, fine adjust hint, mercury/sodium lamp warning)
   - `#TP1000147696` `[131]` — Priority Set in AWB (`Standard`/`Ambience`/`White`)
   - `#TP1000154342` `[133]` — Shutter AWB Lock (`Shut. Halfway Down`/`Cont. Shooting`/`Off`), `AWB Lock Hold`, `AWB Lock Toggle`, flash caveat
   - `#TP1000139964` `[134]` — Creative Style (13 presets, `Style Box 1–6`, `C/S/Sh -3..+3`, `PP/PE/iAuto` lock)
   - `#TP1000115537` `[136]` — Color Space (`sRGB`/`AdobeRGB`)
   - `#TP1000115515` `[207]` — Memory (`1/2/3` internal + `M1–M4` SD card; non-exhaustive item note)
   - `#TP1000153242` `[208]` — Reg. Custom Shoot Set (`Recall Custom hold 1–3`)
2. Sony `ILCE-7C` Firmware Ver. `2.03` (`2026-04-15`, operational stability only): Sony regional support (`Update_ILCE7CV203.exe` / `dmg`)
3. Internal Context (read-only): `PHASE22B_NATIVE_RECIPE_REPORT.md` & `phase22e/muse/PHASE22E_BASELINE_STABILITY_DIAGNOSTIC.md`
4. Community cross-checks noted strictly as **non-official / conflicting where flagged**: DPReview & Alpha Shooters discussions on `ILCE-7C` `MR` persistence and Custom WB lockout.
