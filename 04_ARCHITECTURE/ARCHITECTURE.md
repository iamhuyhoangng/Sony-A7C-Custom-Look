# Architecture Specification — Sony A7C Custom Look (`04_ARCHITECTURE/`)

> **GOVERNANCE LOCKS (ACTIVE):**
> `COLOR DESIGN FREEZE: ACTIVE` | `FIRMWARE ENGINEERING: FROZEN` | `REAL CAMERA DEPLOYMENT: NO-GO` | `isp_sync_gate = 0` | `BODY VERIFIED = 0/18` | `GATE-02 = NO-GO` | `YICHEN = HIBERNATED`

**Official Checkpoint:** `HEAD = 9e04ba939d95e088ecb92b30b2c2e1f4f41affa8` | `source_commit = e6f68dce2fab56e1c2a97ead294fe8a4e5070f6e` | `tag = checkpoint-dec29-rc2.1-hotfix`

---

## 0. Rendered High-Readability Architecture Diagrams

The following four PNG diagrams are pre-rendered for offline viewing and PDF embedding:

1. ![System Overview & Module Classification](diagrams/01_system_overview.png)
2. ![Color Engine, LUT Validation & Capture Pipeline](diagrams/02_color_and_capture_pipeline.png)
3. ![LCD State Machine & Touch/Event Dispatch](diagrams/03_lcd_state_machine.png)
4. ![Safety Architecture: B7 Lock, CAS Commit & A16 Patch Auth](diagrams/04_safety_lock_transaction.png)

---

## 1. Component Classification & Hardware Boundary

### 1.1 Active / Called Components (Offline PC Simulator)
- `03_SOURCE_CODE/rc2_preflight.py` — Standalone preflight verifier (runtime packages, S8 manifests, Option B frozen asset gate).
- `03_SOURCE_CODE/04_LCD_SIMULATOR/a7c_lcd_simulator.py` — Tkinter desktop host window rendering the 640×480 LCD canvas.
- `03_SOURCE_CODE/04_LCD_SIMULATOR/simulator_state.py` — Headless `SimulatorStateMachine`, immutable `CaptureSnapshot`, `CaptureEvent` queue, versioned state export/restore (`ID18`).
- `03_SOURCE_CODE/04_LCD_SIMULATOR/color_pipeline.py` — `SimulatorColorPipeline` (64-row strip-parallel 3D LUT + tone pipeline, Live vs Capture separation, Look history & rollback).
- `03_SOURCE_CODE/04_LCD_SIMULATOR/lut_importer.py` — Strict `.cube` parser/validator (`17/32/33/65` grids, NaN/Inf/malformed rejection, SHA-256 provenance).
- `03_SOURCE_CODE/04_LCD_SIMULATOR/session_storage.py` — Atomic JPEG+JSON pair persistence, quarantine of corrupt/orphan pairs, app-scoped temp cleanup, LRU preview cache (max 4).
- `03_SOURCE_CODE/04_LCD_SIMULATOR/lcd_renderer.py` — 640×480 4:3 English ASCII OSD renderer for all 9 approved screens (`01`..`08`).
- `03_SOURCE_CODE/04_LCD_SIMULATOR/input_dispatch.py` — `LCDCoordinateSystem`, `TouchPolicyGuard`, `TouchGestureRecognizer` with finite-math pinch sanitization and bounds clamping.
- `03_SOURCE_CODE/app/core.py` & `03_SOURCE_CODE/tools/hoang_dual_look_engine.py` — **Frozen / Read-Only** color math modules reused without modification.

### 1.2 Staging-Only Components (`03_SOURCE_CODE/s8_integration/`)
Verified by automated tests and reconciliation suites, **NOT** wired into the live Tkinter GUI loop and **NOT** deployed to camera hardware:
- `portable_lock.py` — Cross-platform OS file lock (`msvcrt.locking` + Win32 `GetFileInformationByHandle` / POSIX `fcntl.flock` + `fstat/lstat` inode identity) and CAS SHA-256 pre-commit verification.
- `patch_authorization.py` & `AUTHORIZED_PATCH_POLICY.json` — Independent 5-file allowlist preventing self-declared or tampered patch manifests.
- `applied_inventory.py` & `CANDIDATE_APPLIED_MANIFEST.json` & `staging_164_manifest.json` — Golden 164 reconciliation, LF-only enforcement (`crlf_hits=0`), rogue/symlink/traversal rejection, atomic apply/verify/rollback.
- `rollback_s8_staging.py` — Target-confined rollback CLI/helper.
- `adapters/app_core_s8_adapter.py` — Read-only provenance bridge from S8 staging to `app/core.py`.
- `intake_sandbox/intake_gate02_runner.py` & `verify_real_arw_jpg_pair.py` — Fail-closed GATE-02 intake evaluator (`NO-GO`) with 5-field owner sign-off validation.
- `staging_integrated/{shot_store.py, capture_candidate.py, integrated.py, playback.py, input_dispatch.py, strict_json.py, tetra_fast.py, tone_internal.py, fault_injection.py, recovery_drill.py, lcd_fuzz.py}` — Hardened S8 staging candidate modules and stress/fuzz/perf test suites.

### 1.3 Unintegrated / Excluded Components
- **13 Frozen Proprietary Assets** (`frozen/FREEZE_SHA256SUMS.txt` — `.cube` LUTs, `.xmp`, frozen BIONZ-X simulation tables, `FINAL_ACCEPTED_METRICS.json`): Excluded under Option B; supplied externally via `--frozen-dir` only with William's approval.
- **Sony ILCE-7C FW 2.03 Camera Firmware / Kernel / USB Deployer / ISP Hooks**: Strictly **FROZEN / OUT OF SCOPE** (`REAL CAMERA DEPLOYMENT = NO-GO`, `isp_sync_gate = 0`).
- **Yichen Track**: Strictly **HIBERNATED / EXCLUDED**.

### 1.4 PC Offline Simulator vs Real Sony `ILCE-7C FW 2.03` Hardware

| Dimension | Offline PC Simulator (Current State) | Real Sony `ILCE-7C FW 2.03` Hardware (Unverified / Future M3-M7) |
|---|---|---|
| **Runtime Host** | Windows 10/11 PC, Python 3.12.10, Tkinter, NumPy, Pillow | Embedded Linux / RTOS on Sony BIONZ X SoC (ARM), proprietary Sony UI/OS |
| **Color Processing** | 64-row strip-parallel CPU NumPy/Pillow float32/uint8 LUT + tone | Hardware ISP pipeline / 3D LUT registers (`isp_sync_gate = 0`, unproven) |
| **Live View Feed** | Static JPEG sample or synthetic test chart resized to 640×480 | Real-time sensor readout @ 30/60 fps through hardware scaler & EVF/LCD bus |
| **AF / Exposure / Battery / SD** | Synthetic / simulated telemetry explicitly labeled `SIM` | Live phase/contrast AF engine, metering, NP-FZ100 fuel gauge, SDXC controller |
| **Display Calibration** | `MONITOR-ONLY` software transform applied to PC preview canvas | Physical LCD backlight/panel LUT calibration (requires body hardware probe) |
| **Storage & Locking** | Local filesystem with Win32 File-ID / POSIX `fcntl` + CAS SHA-256 | Camera DCF/EXFAT SD card subsystem, Sony DB (`avindex`), power-loss constraints |
| **Recovery Scope** | `ID18`: Offline JSON state recovery + temp/quarantine cleanup | Hardware firmware/NVRAM brick recovery (NOT implemented; NO-GO) |
| **Verification Status** | **76/76 PASS** (worktree), **49/49 PASS** (clean ZIP), **35/35** Muse RC2 harness | **`BODY VERIFIED = 0/18`**, **`GATE-02 = NO-GO`** |

---

## 2. The 15 Required Architectural Views

### View 1 — Module Overview
```mermaid
flowchart TB
    PRE["rc2_preflight.py<br/>(Runtime + Option B Gate)"]
    subgraph SIM["Active Offline PC Simulator (04_LCD_SIMULATOR/)"]
        GUI["a7c_lcd_simulator.py<br/>(Tkinter 640x480 Host)"]
        INP["input_dispatch.py<br/>(TouchPolicyGuard + Gestures)"]
        SM["simulator_state.py<br/>(SimulatorStateMachine)"]
        CP["color_pipeline.py<br/>(64-row Strip LUT + Tone)"]
        LUT["lut_importer.py<br/>(Strict .cube Validator)"]
        SS["session_storage.py<br/>(Atomic Pair + LRU Cache)"]
        REND["lcd_renderer.py<br/>(640x480 ASCII OSD)"]
    end
    subgraph FROZEN["Frozen Read-Only Core"]
        CORE["app/core.py"]
        ENGINE["tools/hoang_dual_look_engine.py"]
    end
    subgraph S8["Staging-Only S8 Safety & Gate-02 (s8_integration/)"]
        PL["portable_lock.py (B7)"]
        PA["patch_authorization.py (A16)"]
        AI["applied_inventory.py"]
        STG["staging_integrated/<br/>(shot_store, capture_candidate, integrated)"]
        G2["intake_sandbox/intake_gate02_runner.py"]
        ADP["adapters/app_core_s8_adapter.py"]
    end

    PRE -.-> SIM
    PRE -.-> S8
    GUI --> INP --> SM
    SM --> CP --> REND --> GUI
    SM --> LUT --> CP
    SM --> SS
    CP --> CORE
    CP --> ENGINE
    PA --> AI --> STG
    PL --> STG
    AI --> G2
    ADP --> CORE
```

### View 2 — Color Engine Architecture
```mermaid
flowchart LR
    SRC["Input RGB Array<br/>(uint8, read-only)"] --> PREP["Normalize [0.0, 1.0]<br/>float32 Strip (64 rows)"]
    LUT_IN["Active LUT<br/>(STOCK / CLEAR / FL / Custom)"] --> INTERP["3D LUT Interpolation<br/>(app/core.py read-only)"]
    PREP --> INTERP
    INTERP --> BLEND["Strength Blend<br/>(0% .. 100%)"]
    BLEND --> TONE["Tone Adjustments<br/>(Contrast, Highlights, Shadows,<br/>Fade, Sharpness)"]
    TONE --> DUAL{"Target Path?"}
    DUAL -->|"Live Preview"| CAL["DisplayCalibration<br/>(MONITOR-ONLY)"] --> OUT_LIVE["640x480 Preview RGB"]
    DUAL -->|"Full-Res Capture"| OUT_CAP["Full-Res Graded RGB<br/>(Zero DisplayCal baked)"]
```

### View 3 — Image Pipeline (Live vs Capture)
```mermaid
flowchart TB
    FILE["Read-Only Source JPEG<br/>(Synthetic or User Sample)"] --> EXIF["EXIF Orientation Parser<br/>(1 / 6 / 8)"]
    EXIF --> VIEW["Shared Read-Only uint8 Buffer<br/>(Zero 72MB Duplicate Copy)"]
    VIEW --> LV_RESIZE["Downscale to 640x480 Rect<br/>(Inscribed Aspect: 3:2/16:9/4:5)"]
    LV_RESIZE --> LV_STRIP["64-Row Strip LUT + Tone"]
    LV_STRIP --> LV_CAL["Monitor-Only DisplayCal"]
    LV_CAL --> LV_HIST["Histogram + Highlight Clip %"]
    LV_HIST --> LV_OSD["lcd_renderer.py (640x480)"]

    VIEW --> SNAP["Immutable CaptureSnapshot"]
    SNAP --> CAP_STRIP["Background Worker:<br/>64-Row Strip LUT + Tone"]
    CAP_STRIP --> ENC["JPEG Encode (.tmp) + JSON Sidecar (.tmp)"]
    ENC --> COMMIT["fsync + os.replace() Atomic Commit"]
```

### View 4 — LUT Management & Validation (`ID03`)
```mermaid
flowchart TD
    PICK["User Selects .cube File"] --> READ["lut_importer.py: validate_cube_file()"]
    READ --> CHK_SIZE{"Grid Size in<br/>{17, 32, 33, 65}?"}
    CHK_SIZE -->|"No"| ERR["Raise CustomLutValidationError"]
    CHK_SIZE -->|"Yes"| CHK_VAL{"Row Count Exact &<br/>All Values Finite<br/>(No NaN / ±Inf)?"}
    CHK_VAL -->|"No"| ERR
    CHK_VAL -->|"Yes"| HASH["Compute Raw SHA-256<br/>Build CustomLutRecord"]
    HASH --> PUSH["Push Previous Look to History Stack<br/>Activate New Custom LUT"]
    ERR --> KEEP["Preserve Current Active Look<br/>Display Structured Error Toast"]
    PUSH --> RB["User Triggers Rollback<br/>-> rollback_look() Restores Previous"]
```

### View 5 — LCD State Machine (9 Approved Screens)
```mermaid
stateDiagram-v2
    [*] --> S01_LIVE_DISP1
    S01_LIVE_DISP1 --> S01b_LIVE_DISP2 : DISP key
    S01b_LIVE_DISP2 --> S01_LIVE_DISP1 : DISP key

    S01_LIVE_DISP1 --> S02_QUICK_LOOK : Fn / Look key
    S02_QUICK_LOOK --> S01_LIVE_DISP1 : OK / ESC
    S02_QUICK_LOOK --> S03_PARAMS_LUT : Params key
    S03_PARAMS_LUT --> S02_QUICK_LOOK : ESC
    S03_PARAMS_LUT --> S05_CAL_AFTER : Cal key
    S05_CAL_AFTER --> S05b_CAL_BEFORE : Before/After toggle
    S05b_CAL_BEFORE --> S05_CAL_AFTER : Before/After toggle
    S05_CAL_AFTER --> S01_LIVE_DISP1 : ESC

    S01_LIVE_DISP1 --> S04_TOUCH_CTRL : Touch menu / tap
    S04_TOUCH_CTRL --> S01_LIVE_DISP1 : ESC

    S01_LIVE_DISP1 --> S06_PLAYBACK_AF : PLAY key (AF present)
    S01_LIVE_DISP1 --> S06b_PLAYBACK_NOAF : PLAY key (AF absent/NaN)
    S06_PLAYBACK_AF --> S07_PROTECT_DEL : Trash key
    S06b_PLAYBACK_NOAF --> S07_PROTECT_DEL : Trash key
    S07_PROTECT_DEL --> S06_PLAYBACK_AF : Cancel (default) / Blocked
    S06_PLAYBACK_AF --> S01_LIVE_DISP1 : ESC / Shutter
    S06b_PLAYBACK_NOAF --> S01_LIVE_DISP1 : ESC / Shutter

    S01_LIVE_DISP1 --> S08_SETTINGS : MENU key
    S08_SETTINGS --> S01_LIVE_DISP1 : ESC
```

### View 6 — Capture Lifecycle
```mermaid
sequenceDiagram
    participant UI as Tkinter UI Thread
    participant SM as SimulatorStateMachine
    participant WK as Capture Worker Thread
    participant CP as SimulatorColorPipeline
    participant SS as SessionStorage

    UI->>SM: Shutter Press
    SM->>SM: Freeze CaptureSnapshot (read-only RGB view, look, params, AF)
    SM->>WK: Submit CaptureSnapshot
    WK->>CP: render_for_capture(snapshot) [64-row strips, cancel-checked]
    CP-->>WK: Graded full-res RGB
    WK->>SS: export_capture(rgb, metadata) [.tmp -> fsync -> os.replace]
    SS-->>WK: ShotRecord (JPEG + JSON pair)
    WK->>SM: Push CaptureEvent(completed/error/cancelled) to queue.Queue
    UI->>SM: Poll queue on UI tick
    SM-->>UI: Update OSD / optional auto-open Playback
```

### View 7 — Playback Subsystem (`ID15`)
```mermaid
flowchart LR
    REQ["Playback Request (shot_id)"] --> CACHE{"In LRU Preview Cache<br/>(max 4 frames)?"}
    CACHE -->|"Hit (Warm)"| META["Load Shot Metadata JSON"]
    CACHE -->|"Miss (Cold)"| DISK["Decode JPEG from Disk<br/>Apply EXIF 1/6/8 Orientation<br/>Insert into LRU Cache"]
    DISK --> META
    META --> AF_CHK{"AF Coords Present<br/>& Finite?"}
    AF_CHK -->|"Yes"| AF_SHOW["Overlay AF Frame (SIM)<br/>Aligned <= 1 px"]
    AF_CHK -->|"No"| AF_NONE["Display Honest Badge:<br/>NO AF DATA"]
    AF_SHOW --> VIEW["Pan / Zoom + Histogram + Protect/Trash Guard"]
    AF_NONE --> VIEW
```

### View 8 — Session Storage Architecture
```mermaid
flowchart TB
    OUT["Session Output Directory"] --> IDX["session_index.json<br/>(Shot Index + Protect Flags)"]
    OUT --> PAIRS["Captured Pairs<br/>SHOT_xxxx.jpg + SHOT_xxxx.json"]
    OUT --> TMP["App-Scoped Temp Staging<br/>(*.a7c_tmp)"]
    OUT --> QUAR["quarantine/<br/>(Orphan JPEG, Corrupt JSON, Aborted Commits)"]

    WRITE["export_capture()"] --> TMP
    TMP -->|"fsync + os.replace()"| PAIRS
    TMP -->|"Write/Validation Fault"| QUAR
    SCAN["Startup / Cleanup Scan"] -->|"Remove app-scoped .tmp ONLY"| TMP
    SCAN -->|"Move unmatched/corrupt pairs"| QUAR
```

### View 9 — Event & Touch Dispatcher (`input_dispatch.py`)
```mermaid
flowchart LR
    RAW["Pointer / Key Event<br/>(x, y, pointer_id, scale)"] --> GUARD["TouchPolicyGuard<br/>(1-press-1-release,<br/>active pointer ownership)"]
    GUARD -->|"2nd Pointer Hijack"| DROP["Ignore / Cancel Safely"]
    GUARD -->|"Valid Owner"| FINITE{"Pinch Scale Finite?<br/>(Reject NaN / ±Inf)"}
    FINITE -->|"No"| DROP
    FINITE -->|"Yes"| COORD["LCDCoordinateSystem<br/>map_norm_to_pixel()<br/>Clamp norm(1,1) inside [x, x+w-1]"]
    COORD --> REC["TouchGestureRecognizer<br/>(Tap / Drag / Pinch / HitRegion)"]
    REC --> INTENT["LogicalKey / GestureEvent<br/>-> SimulatorStateMachine"]
```

### View 10 — Snapshot Isolation (UI vs Capture Worker)
```mermaid
flowchart TB
    subgraph UI_T["UI Thread (Mutable State)"]
        M_STATE["Active Look / Params / Sliders"]
        M_BUF["LoadedSample.rgb (read-only ndarray)"]
    end
    subgraph SNAP_BOX["Immutable Boundary"]
        CS["@dataclass(frozen=True) CaptureSnapshot<br/>• capture_id, look_id, strength_pct, params<br/>• lut_provenance, af_frame, protected<br/>• source_rgb (read-only view, 0 extra 72MB copy)"]
    end
    subgraph WK_T["Background Capture Worker"]
        PROC["Strip-Parallel Render & Atomic Save"]
        Q["queue.Queue<CaptureEvent>"]
    end

    M_STATE -->|"Copy value fields on shutter"| CS
    M_BUF -->|"Share read-only view"| CS
    CS --> PROC --> Q -->|"UI polls safely"| M_STATE
```

### View 11 — Transaction & CAS Commit Protocol (`s8_integration/`)
```mermaid
sequenceDiagram
    participant W as Writer (ShotStore / SafeExporter)
    participant L as PortableFileLock
    participant FS as Target File on Disk
    participant Q as quarantine/

    W->>L: acquire(lock_path) [O_NOFOLLOW + OS lock]
    W->>L: verify_lock_held(lock_path, fd)
    W->>FS: Read current target -> expected_sha256
    W->>W: Write mutated content to sibling .tmp + fsync
    W->>L: assert_lock_and_digest(lock_path, fd, target, expected_sha256)
    alt Lock Held AND Target SHA-256 Matches
        W->>FS: os.replace(.tmp, target) [Atomic Commit]
        W->>L: release(fd)
    else LockLostError OR ConcurrentWriteError
        W->>Q: Move .tmp to quarantine/ (ZERO unlink)
        W->>L: release(fd)
        W-->>W: Abort & surface structured error
    end
```

### View 12 — Ownership & Multi-Process Locking (`B7`)
```mermaid
flowchart TD
    ACQ["acquire(lock_path)"] --> SYM{"Symlink or<br/>Reparse Point?"}
    SYM -->|"Yes"| FAIL_SYM["Reject (OSError / ELOOP)"]
    SYM -->|"No"| REG{"Local Registry<br/>Key Free?"}
    REG -->|"No (Same Process)"| RETRY["Deterministic Retry / Timeout"]
    REG -->|"Yes"| OSLOCK{"Platform Lock Backend"}
    OSLOCK -->|"Windows"| WIN["msvcrt.locking() +<br/>Win32 GetFileInformationByHandle<br/>(VolumeSerial + FileIndexHi/Lo)"]
    OSLOCK -->|"POSIX"| POS["fcntl.flock() +<br/>fstat vs lstat (st_dev, st_ino)"]
    WIN --> VER{"Inode/File-ID Matches<br/>Path on Disk?"}
    POS --> VER
    VER -->|"Yes"| HELD["Lock Verified & Registered"]
    VER -->|"No (Replaced/Split-Brain)"| LOST["Raise LockLostError<br/>Close fd without unlink"]
```

### View 13 — Offline State Recovery (`ID18` — App-Level Only)
```mermaid
flowchart TD
    LOAD["restore_state(blob)"] --> PARSE{"Valid Strict JSON?"}
    PARSE -->|"No"| CORRUPT["Return STATE_CORRUPT<br/>Log Reason + Keep Safe Defaults"]
    PARSE -->|"Yes"| VER{"Schema Version<br/>Supported?"}
    VER -->|"No"| CORRUPT
    VER -->|"Yes"| CHK{"SHA-256 Checksum<br/>Matches Payload?"}
    CHK -->|"No"| CORRUPT
    CHK -->|"Yes"| BOUNDS{"All Params & Look IDs<br/>Within Valid Bounds?"}
    BOUNDS -->|"No"| CORRUPT
    BOUNDS -->|"Yes"| APPLY["Restore SimulatorStateMachine<br/>Clean App-Scoped .tmp Files"]
```
> **Strict Boundary:** `ID18` is **offline PC simulator state recovery ONLY**. It is **NOT** Sony ILCE-7C hardware firmware or brick recovery.

### View 14 — Error Handling & Fail-Closed Strategy
```mermaid
flowchart LR
    subgraph ERRORS["Fault Classes"]
        E1["Missing Frozen Assets (Option B)"]
        E2["Bad / NaN / Truncated .cube LUT"]
        E3["Corrupt State JSON / Checksum"]
        E4["LockLost / ConcurrentWrite (B7)"]
        E5["Unauthorized 6th Patch / CRLF (A16)"]
        E6["Capture Render Exception"]
    end
    subgraph RESPONSES["Fail-Closed Responses (Zero Silent Data Loss)"]
        R1["rc2_preflight.py -> BLOCKED (exit 2), 0 traceback"]
        R2["CustomLutValidationError -> Active look preserved"]
        R3["STATE_CORRUPT -> Clean STOCK defaults"]
        R4["Abort commit -> Quarantine .tmp, 0 unlink"]
        R5["patch_authorization -> REJECT apply/verify"]
        R6["CaptureEvent(error) -> Optional STOCK fallback"]
    end
    E1 --> R1
    E2 --> R2
    E3 --> R3
    E4 --> R4
    E5 --> R5
    E6 --> R6
```

### View 15 — Dependency Relationships
```mermaid
flowchart TB
    subgraph PY["Python 3.10+ (Verified 3.12.10)"]
        STD["Python stdlib<br/>(tkinter, json, hashlib, ctypes, fcntl, msvcrt, threading, queue)"]
        NP["numpy == 2.5.4<br/>(BSD-3-Clause)"]
        PIL["Pillow == 13.0.0<br/>(MIT-CMU)"]
        PT["pytest == 9.2.0<br/>(MIT — test only)"]
        PS["psutil == 7.2.2<br/>(BSD-3-Clause — optional telemetry)"]
    end
    subgraph PROJ["Project Source Tree (03_SOURCE_CODE/)"]
        CORE["app/core.py & hoang_dual_look_engine.py (Frozen Read-Only)"]
        SIM["04_LCD_SIMULATOR/*"]
        S8["s8_integration/*"]
    end
    subgraph EXT["External / Excluded"]
        FRZ["13 Frozen Assets (Option B — --frozen-dir)"]
        SYN["fixtures/generate_synthetic_fixtures.py (Smoke Only)"]
    end

    NP --> CORE
    PIL --> CORE
    STD --> SIM
    NP --> SIM
    PIL --> SIM
    CORE --> SIM
    STD --> S8
    CORE -.->|"read-only adapter"| S8
    PT -.-> SIM
    PT -.-> S8
    PS -.-> SIM
    FRZ -.->|"Optional Owner-Supplied"| SIM
    SYN -.->|"Offline Smoke"| SIM
```
