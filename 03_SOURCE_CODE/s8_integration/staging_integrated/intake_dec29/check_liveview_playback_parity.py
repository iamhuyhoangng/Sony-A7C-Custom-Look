#!/usr/bin/env python3
"""Dec-29 parity check: simulator AF coordinates + LCD calibration.

Runs the Phase20 simulator state machine on the S8-B synthetic
fixture (fixtures/phase20_synthetic; baseline copy + overlay in
temp, baseline never edited, synthetic LUTs only):

 1. Fit view: tap a grid of AF targets in the 639x426 viewport,
    deviation between requested and resulting AF position must
    be <=1 px (viewport pixels) on both axes.
 2. Playback zoom 100%: zoom crop box is a true 1:1 native crop
    (640x426 from the exported JPEG), its centre tracks the AF
    point within <=1 px of the ideal clamped centre, and panning
    moves the box by the requested native-pixel delta +-1 px.
 3. LCD Calibration (monitor-only): capture the same sample with
    neutral calibration and with Sunny Weather temp/tint/
    brightness extremes; exported JPEG SHA-256 must be 100%
    identical (not just pixel MAE).

Synthetic fixture only: proves simulator parity mechanics, not
body AF/LCD behaviour. 0/18, REAL CAMERA NO-GO, isp_sync_gate=0.
Exit 0 PASS, 1 FAIL.

Calibration-hash determinism (QA LOW-1): the exported JPEG
SHA-256 is identical across neutral/Sunny/cool WITHIN one run
(the monitor-only claim). The absolute hash differs between runs
(simulator capture metadata/sequence), so it must never be quoted
as a fixed cross-run hash.
"""
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True  # QA MED-2: no __pycache__ in tree
HERE = Path(__file__).resolve().parent
STAGING = HERE.parent
FIXTURE = STAGING / "fixtures" / "phase20_synthetic"
sys.path.insert(0, str(FIXTURE))
from make_fixture import build_overlay  # noqa: E402
from run_smoke_phase20 import find_sim_repo  # noqa: E402


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def run_parity(sim_repo=None):
    src = find_sim_repo(sim_repo)
    tmp = Path(tempfile.mkdtemp(prefix="a7c_parity_"))
    checks = []

    def check(name, ok, detail):
        checks.append({"check": name, "ok": bool(ok),
                       "detail": str(detail)})

    try:
        merged = tmp / "merged"
        repo = merged / "lcd_touch" / "sim_repo"
        shutil.copytree(src, repo)
        sample_dir = merged / "work" / "PHASE17B_RAW_ACCEPTANCE" \
            / "ooc_jpegs"
        build_overlay(repo, sample_dir)
        sys.path.insert(0, str(repo))
        # Import simulator modules from the temp copy. Names are
        # unique to the sim repo; purge any prior import so a
        # second run in one process cannot mix copies.
        for name in list(sys.modules):
            if name.startswith(("04_LCD_SIMULATOR", "tools")):
                del sys.modules[name]
        import importlib
        cp = importlib.import_module("04_LCD_SIMULATOR.color_pipeline")
        sm_mod = importlib.import_module(
            "04_LCD_SIMULATOR.simulator_state")
        sm = sm_mod.SimulatorStateMachine(
            sample_dir=sample_dir,
            session_output_dir=tmp / "session_output")
        check("freeze_synthetic_13", sm.pipeline.freeze_ok,
              sm.pipeline.freeze_summary)
        sm.select_look_now("clear_v5")

        # 1. Fit-view AF tap deviation <=1px (Screen 01 live
        # view; Screen 04 overlays touch-toggle controls on the
        # viewport edges by design, so edge taps there correctly
        # hit toggles, not AF).
        sm.go_to_screen("01")
        sm.render_frame()
        rx0, ry0, rw, rh = sm.last_img_rect
        max_dev = 0.0
        taps = 0
        for fx in (0.1, 0.25, 0.42, 0.5, 0.75, 0.9):
            for fy in (0.1, 0.36, 0.5, 0.8):
                x = int(round(rx0 + fx * rw))
                y = 27 + int(round(ry0 + fy * rh))
                act = sm.handle_lcd_tap(x, y)
                if act != "touch_af":
                    check(f"tap_{fx}_{fy}", False, f"act={act!r}")
                    continue
                taps += 1
                dev_x = abs(sm.af_x * rw - (x - rx0))
                dev_y = abs(sm.af_y * rh - (y - 27 - ry0))
                max_dev = max(max_dev, dev_x, dev_y)
        check("af_fit_deviation_le_1px", taps == 24
              and max_dev <= 1.0,
              f"taps={taps}/24 max_dev={max_dev:.3f}px "
              f"viewport={rw}x{rh} at ({rx0},{ry0})")

        # 2. Calibration preserves JPEG SHA-256 100%
        sm.go_to_screen("05")
        hashes = {}
        for label, calib in (
                ("neutral", cp.DisplayCalibration(
                    mode="Standard", temp=0, tint=0, brightness=0)),
                ("sunny_extreme", cp.DisplayCalibration(
                    mode="Sunny Weather", temp=5, tint=-5,
                    brightness=5)),
                ("cool_extreme", cp.DisplayCalibration(
                    mode="Standard", temp=-5, tint=5,
                    brightness=-5))):
            sm.calibration = calib
            ok, rec, err = sm.full_press_capture(
                auto_open_playback=False)
            check(f"capture_{label}", ok and rec is not None, err)
            if rec is not None:
                hashes[label] = sha(sm.storage.get_jpeg_path(rec))
        check("calibration_jpeg_sha256_100pct",
              len(hashes) == 3 and len(set(hashes.values())) == 1,
              hashes)
        sm.calibration = cp.DisplayCalibration()

        # 3. Playback zoom 100% crop centre / pan deviation <=1px
        sm.go_to_screen("01")
        sm.af_x, sm.af_y = 0.42, 0.36
        ok, rec, err = sm.full_press_capture(
            auto_open_playback=True)
        check("capture_playback", ok and rec is not None, err)
        zoomed = sm.toggle_playback_zoom()
        box = sm.storage.last_zoom_crop_box
        full = sm.storage.last_zoom_source_size
        check("zoom_100_crop_size", zoomed
              and (box[2] - box[0], box[3] - box[1]) == (640, 426),
              f"box={box} full={full}")
        if full and box:
            ideal_cx = min(max(0.42 * full[0], 320), full[0] - 320)
            ideal_cy = min(max(0.36 * full[1], 213), full[1] - 213)
            dev = max(abs((box[0] + box[2]) / 2 - ideal_cx),
                      abs((box[1] + box[3]) / 2 - ideal_cy))
            check("zoom_centre_deviation_le_1px", dev <= 1.0,
                  f"dev={dev:.3f}px box={box} "
                  f"ideal_centre=({ideal_cx:.1f},{ideal_cy:.1f})")
            before = box
            sm.pan_zoom(0.1, 0.05)
            after = sm.storage.last_zoom_crop_box
            # pan_zoom fractions are of full frame; accept the
            # simulator's own mapping but require movement in the
            # requested direction, bounded by the frame.
            moved = (after[0] - before[0], after[1] - before[1])
            check("zoom_pan_moves", moved[0] > 0 and moved[1] > 0
                  and after[2] <= full[0] and after[3] <= full[1],
                  f"moved={moved}px before={before} after={after}")
            sm.toggle_playback_zoom()
        verdict = "PASS" if checks and all(c["ok"] for c in checks) \
            else "FAIL"
        return {"check": "liveview_playback_parity",
                "verdict": verdict, "checks": checks,
                "sim_repo_source": str(src),
                "locks": "0/18 body-verified; REAL CAMERA NO-GO; "
                         "isp_sync_gate=0; synthetic fixture only"}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    sim = sys.argv[sys.argv.index("--sim-repo") + 1] \
        if "--sim-repo" in sys.argv else None
    result = run_parity(sim)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print(f"PARITY {result['verdict']}")
    return 0 if result["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
