# Phase20 synthetic smoke fixture (S8-B)

Self-contained synthetic fixture so the baseline Phase20
simulator smoke (`smoke_test_phase20.py`) is runnable in-package.
Replaces the old `NOT_RUNNABLE_SAMPLE_ABSENT` status. No baseline
file is edited; no real/client photo is used.

## Run

```sh
python3 staging_integrated/fixtures/phase20_synthetic/run_smoke_phase20.py
```

Assembles a temp tree (copy of the baseline sim repo + synthetic
overlay + 8 synthetic 1200x800 sample JPEGs at
`work/PHASE17B_RAW_ACCEPTANCE/ooc_jpegs`), runs the unmodified
baseline smoke, verifies sample SHA-256 unchanged, prints JSON.
Also run by `contracts/dry_run_merge_check.py` (step
`phase20_smoke`) and as suite step `phase20_smoke_fixture`.

## What is synthetic

- Sample JPEGs: deterministic gradient/checker, EXIF
  SONY/ILCE-7C orientation 1, sRGB ICC.
- CLEAR/FL 33^3 cubes: warm-lift / faded-cool formulas labelled
  `SYNTHETIC_FIXTURE_NOT_FROZEN_COLOUR`. **Not frozen colour, not
  Phase 22E, no colour claim.** The 13-entry
  `frozen/FREEZE_SHA256SUMS.txt` covers exactly these synthetic
  files (6 registry paths + 7 synthetic placeholders).
- A green smoke proves simulator mechanics only: 640x480/3:2
  geometry, look parity plumbing (no double attenuation),
  histogram, race guard, touch AF, monitor-only calibration
  isolation, capture/playback-from-disk/zoom-100%, protect
  blocks trash, error recovery, source integrity.
  Locks unchanged: **0/18 body-verified** ILCE-7C FW 2.03,
  REAL CAMERA NO-GO, `isp_sync_gate=0`.

## Baseline counterpart divergence (honest note)

The package carries two sim-repo counterparts. The smoke passes
on `baselines/a7c-master/capture_ram_jpeg/baseline_sim_repo`.
The `lcd_touch/sim_repo` counterpart differs in
`simulator_state.py`/`input_dispatch.py`: its stale-frame tap
guard makes its own smoke fail at the Screen-04 touch-AF step
(`go_to_screen("04")` does not `render_frame()`, so
`_hit_regions_screen` stays `"01b"` and the tap returns `""`).
The fixture does not patch either copy; the runner prefers the
capture_ram_jpeg copy and records which source it used.
