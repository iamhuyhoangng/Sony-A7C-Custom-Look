#!/usr/bin/env python3
"""S7 builder perf harness (staging copy only).

VM_STAGING_UNMERGED - SIMULATOR_CONTRACT_PENDING_BODY_VERIFY - 0/18
body-verified - REAL CAMERA NO-GO - isp_sync_gate=0.
S7 rearchitecture: tetra_fast + tone internal (no caller callback/
buffer/override), owned private copies, local lifecycle scratch,
chunk rows {16,32,48,64} default 32. Reference bit-exactness is
computed harness-side from the frozen baseline cube/tone (never
injected into the product path).
Paths are dynamic/relative: baseline sim repo from the package
baselines/ tree; frozen LUT repo via S7_FROZEN_REPO env.
Modes: chunks | matrix | triples | pipeline | soak | lcd
Results: perf_s7/results_<label>_<mode>.json
"""
from __future__ import annotations

import hashlib
import json
import os
import statistics
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PKG = HERE.parent
os.environ.setdefault(
    "S1_SIM_REPO",
    str(PKG / "baselines/a7c-master/capture_ram_jpeg/baseline_sim_repo"))
if os.environ.get("S7_FROZEN_REPO"):
    os.environ["S1_FROZEN_REPO"] = os.environ["S7_FROZEN_REPO"]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

import capture_candidate as cap  # noqa: E402
import perf_s1 as p1  # noqa: E402
from capture_candidate import load_oriented_rgb, render_chunked  # noqa: E402
from input_dispatch import resolve_aspect_rect  # noqa: E402
from integrated import IntegratedSession  # noqa: E402
from tetra_fast import apply_cube_tetrahedral_fast as cube_fast  # noqa: E402

OUT = HERE / "perf_s7"
p1.OUT = OUT
BASE_CUBE = p1.engine.apply_cube_tetrahedral
VARIANTS = {"s7_internal": None}


def stats(vals):
    return p1.stats([float(v) for v in vals])


def tone_dict(tone):
    if not tone:
        return None
    return {"exposure_ev": 0.25, "contrast": 10, "highlights": -10,
            "shadows": 10, "saturation": 10}


def capture(session, src, shot_id, look, strength_pct, cube_fn=None,
            tone=False, chunk_rows=None):
    kw = {"chunk_rows": chunk_rows} if chunk_rows is not None else {}
    return session.capture(
        source_rgb=src, shot_id=shot_id, display_name=f"{shot_id}.JPG",
        record={"look_id": look, "strength_pct": strength_pct,
                "label": "S7_PERF_SYNTHETIC"},
        lut=None if look == "stock" else p1.luts()[look],
        strength=strength_pct / 100.0, params=tone_dict(tone),
        exif_bytes=p1.exif_bytes(), icc_bytes=p1.ss.get_srgb_icc_bytes(),
        **kw)


def reference_render(src, lut, strength, tone):
    """Harness-side frozen-baseline reference (not product injection):
    baseline cube + baseline tone, same glue order as render_chunked."""
    params = p1.LookParams(
        strength_pct=int(strength * 100),
        exposure_ev=0.25 if tone else 0.0,
        contrast=10 if tone else 0, highlights=-10 if tone else 0,
        shadows=10 if tone else 0, saturation=10 if tone else 0)
    out = np.empty_like(src)
    for y0 in range(0, src.shape[0], 64):
        chunk = src[y0:y0 + 64]
        if lut is None:
            u8 = np.array(chunk)
        else:
            xf = np.divide(chunk, np.float32(255.0), dtype=np.float32)
            graded = BASE_CUBE(xf, lut, strength=strength)
            graded = np.array(graded, dtype=np.float32)
            graded *= np.float32(255.0)
            np.rint(graded, out=graded)
            np.clip(graded, 0.0, 255.0, out=graded)
            u8 = graded.astype(np.uint8)
        if tone:
            u8 = p1.cp.apply_tone_deltas_u8(u8, params)
        out[y0:y0 + 64] = u8
    return out


def timed(fn):
    load0 = p1.loadavg()
    cpu0 = time.process_time()
    with p1.Sampler() as s:
        t0 = time.perf_counter()
        out = fn()
        wall = time.perf_counter() - t0
    return out, {
        "wall_s": round(wall, 3),
        "cpu_s": round(time.process_time() - cpu0, 3),
        "loadavg_before": load0, "loadavg_after": p1.loadavg(),
        "rss_peak_mb": round(s.peak, 1),
        "rss_post_trimmed_mb": p1.trimmed_rss(),
    }


def warm(session):
    w = p1.synthetic_rgb(640, 426)
    w.flags.writeable = False
    capture(session, w, "SIM_0001_WARM", "clear_v5", 75)


# ---------------------------------------------------------------- chunks
def mode_chunks(label):
    src = p1.synthetic_rgb(6000, 4000)
    src.flags.writeable = False
    lut = p1.luts()["clear_v5"]
    rows = []
    for rep in range(3):
        for chunk in cap.ALLOWED_CHUNK_ROWS:
            out, m = timed(lambda: render_chunked(
                src, lut=lut, strength=0.75, params=None,
                chunk_rows=chunk))
            m.update({"chunk_rows": chunk, "rep": rep,
                      "output_sha256": hashlib.sha256(
                          out.tobytes()).hexdigest()})
            rows.append(m)
            print(json.dumps({"chunk": chunk, "rep": rep,
                              "wall_s": m["wall_s"],
                              "rss_peak_mb": m["rss_peak_mb"]}),
                  flush=True)
            del out
    summary = {}
    for chunk in cap.ALLOWED_CHUNK_ROWS:
        sel = [r for r in rows if r["chunk_rows"] == chunk]
        summary[f"chunk{chunk}"] = {
            "wall": stats([r["wall_s"] for r in sel]),
            "rss_peak_max_mb": max(r["rss_peak_mb"] for r in sel)}
    return {"mode": "chunks", "label": label, "size": [6000, 4000],
            "look": "clear_v5", "strength_pct": 75, "reps_each": 3,
            "all_hashes_equal": len({r["output_sha256"]
                                     for r in rows}) == 1,
            "output_sha256": rows[0]["output_sha256"],
            "vmhwm_mb": round(p1.hwm_mb(), 1),
            "summary": summary, "rows": rows}


# ---------------------------------------------------------------- matrix72
def mode_matrix(label):
    """72 cases: orient 1-8 x look stock/clear/fl x strength 0/50/100,
    tone deltas on. Ref = full-frame baseline cube; out = default chunk
    tetra_fast. Bit-exact iff maxdiff 0 and hashes equal, every case."""
    root = p1.fresh_dir("matrix")
    stored = p1.synthetic_rgb(640, 426)
    cases, worst = [], 0
    for orient in range(1, 9):
        path = root / f"o{orient}.jpg"
        Image.fromarray(stored).save(
            path, quality=95, exif=p1.exif_bytes(orient, 640, 426),
            icc_profile=p1.ss.get_srgb_icc_bytes())
        sample = load_oriented_rgb(path)
        src = sample.full_rgb_u8
        for look in ("stock", "clear_v5", "fl_v5"):
            for strength_pct in (0, 50, 100):
                lut = None if look == "stock" else p1.luts()[look]
                ref = reference_render(src, lut, strength_pct / 100.0,
                                       tone=True)
                out = render_chunked(
                    src, lut=lut, strength=strength_pct / 100.0,
                    params=tone_dict(True),
                    chunk_rows=cap.DEFAULT_CHUNK_ROWS)
                maxdiff = int(np.abs(ref.astype(np.int16)
                                     - out.astype(np.int16)).max())
                worst = max(worst, maxdiff)
                cases.append({
                    "orientation": orient, "look": look,
                    "strength_pct": strength_pct,
                    "size": [sample.width, sample.height],
                    "maxdiff": maxdiff,
                    "sha256": hashlib.sha256(out.tobytes()).hexdigest(),
                    "ref_sha256": hashlib.sha256(
                        ref.tobytes()).hexdigest()})
                del ref, out
        del sample, src
    return {"mode": "matrix", "label": label, "n_cases": len(cases),
            "worst_maxdiff": worst,
            "all_bit_exact": worst == 0 and all(
                c["sha256"] == c["ref_sha256"] for c in cases),
            "default_chunk_rows": cap.DEFAULT_CHUNK_ROWS,
            "cases": cases, "work_dir": str(root)}


# ---------------------------------------------------------------- triples
def mode_triples(label):
    """Every u8 RGB triple (16,777,216) through baseline vs tetra_fast,
    float32 bitwise, both LUTs at strength 0.75 and clear at 1.0/0.5.
    Inputs are u8/255 float32 exactly as render_chunked feeds them."""
    combos = [("clear_v5", 0.75), ("fl_v5", 0.75),
              ("clear_v5", 1.0), ("clear_v5", 0.5)]
    results = []
    gg, bb = np.meshgrid(np.arange(256), np.arange(256), indexing="ij")
    for look, strength in combos:
        lut = p1.luts()[look]
        mismatches = 0
        first = None
        t0 = time.perf_counter()
        for r in range(256):
            x = np.empty((256, 256, 3), dtype=np.uint8)
            x[:, :, 0] = r
            x[:, :, 1] = gg
            x[:, :, 2] = bb
            xf = np.divide(x, np.float32(255.0), dtype=np.float32)
            a = BASE_CUBE(xf, lut, strength=strength)
            b = cube_fast(xf, lut, strength=strength)
            neq = a.view(np.int32) != b.view(np.int32)
            cnt = int(neq.sum())
            if cnt and first is None:
                idx = np.argwhere(neq)[0]
                first = {"r": r, "idx": [int(v) for v in idx],
                         "base": float(a[tuple(idx)]),
                         "fast": float(b[tuple(idx)])}
            mismatches += cnt
        results.append({"look": look, "strength": strength,
                        "triples": 256 ** 3, "channel_mismatches":
                        mismatches, "first_mismatch": first,
                        "wall_s": round(time.perf_counter() - t0, 2)})
        print(json.dumps(results[-1]), flush=True)
    return {"mode": "triples", "label": label, "results": results,
            "all_bit_exact": all(r["channel_mismatches"] == 0
                                 for r in results)}


# ---------------------------------------------------------------- pipeline
def mode_pipeline(label):
    """n=5 full captures per variant, interleaved, 24MP clear75."""
    root = p1.fresh_dir("pipeline")
    src = p1.synthetic_rgb(6000, 4000)
    src.flags.writeable = False
    session = IntegratedSession(root / "exp", root / "store")
    warm(session)
    baseline_rss = p1.trimmed_rss(0.5)
    cycles = {name: [] for name in VARIANTS}
    for i in range(5):
        order = list(VARIANTS.items())
        if i % 2:
            order.reverse()
        for name, cube_fn in order:
            shot = f"SIM_{i + 3:04d}_{name[:6]}".upper()
            out, m = timed(lambda: capture(session, src, shot,
                                           "clear_v5", 75, cube_fn))
            v = p1.verify_jpeg(out["export"].jpeg_path, decode=True)
            m.update({"cycle": i + 1, "shot_id": shot, "jpeg": v})
            cycles[name].append(m)
            print(json.dumps({"cycle": i + 1, "variant": name,
                              "wall_s": m["wall_s"],
                              "rss_peak_mb": m["rss_peak_mb"]}),
                  flush=True)
    summary = {}
    for name in VARIANTS:
        sel = cycles[name]
        summary[name] = {
            "wall": stats([c["wall_s"] for c in sel]),
            "cpu": stats([c["cpu_s"] for c in sel]),
            "rss_peak_max_mb": max(c["rss_peak_mb"] for c in sel),
            "rss_trimmed_growth_mb": round(
                sel[-1]["rss_post_trimmed_mb"]
                - sel[0]["rss_post_trimmed_mb"], 1),
            "jpeg_sha_stable": len({c["jpeg"]["sha256"]
                                    for c in sel}) == 1,
            "pixel_sha_stable": len({c["jpeg"]["pixel_sha256"]
                                     for c in sel}) == 1,
            "jpeg_sha256": sel[0]["jpeg"]["sha256"],
            "icc_len": sel[0]["jpeg"]["icc_len"],
            "sampling_factors": sel[0]["jpeg"]["sampling_factors"]}
    return {"mode": "pipeline", "label": label, "size": [6000, 4000],
            "look": "clear_v5", "strength_pct": 75, "n_each": 5,
            "interleaved": True,
            "prior_s5_median_s": 3.469,
            "rss_baseline_trimmed_mb": baseline_rss,
            "summary": summary,
            "vmhwm_mb": round(p1.hwm_mb(), 1),
            "cycles": cycles, "tmp_leftovers": p1.tmp_leftovers(root),
            "work_dir": str(root)}


# ---------------------------------------------------------------- soak
def mode_soak(label):
    """Soak 20x24MP internal captures, VmHWM + trimmed RSS growth."""
    root = p1.fresh_dir("soak")
    src = p1.synthetic_rgb(6000, 4000)
    src.flags.writeable = False
    session = IntegratedSession(root / "exp", root / "store")
    warm(session)
    baseline_rss = p1.trimmed_rss(0.5)
    cycles = []
    for i in range(20):
        out, m = timed(lambda: capture(
            session, src, f"SIM_{i + 3:04d}_SOAK", "clear_v5", 75))
        m.update({"cycle": i + 1,
                  "jpeg_sha256": out["export"].jpeg_sha256})
        cycles.append(m)
        print(json.dumps({"cycle": i + 1, "wall_s": m["wall_s"],
                          "rss_peak_mb": m["rss_peak_mb"]}), flush=True)
    return {"mode": "soak", "label": label, "size": [6000, 4000],
            "look": "clear_v5", "strength_pct": 75, "n": 20,
            "wall": stats([c["wall_s"] for c in cycles]),
            "rss_peak_max_mb": max(c["rss_peak_mb"] for c in cycles),
            "rss_baseline_trimmed_mb": baseline_rss,
            "rss_trimmed_growth_mb": round(
                cycles[-1]["rss_post_trimmed_mb"]
                - cycles[0]["rss_post_trimmed_mb"], 1),
            "vmhwm_mb": round(p1.hwm_mb(), 1),
            "jpeg_sha_stable": len({c["jpeg_sha256"]
                                    for c in cycles}) == 1,
            "cycles": cycles, "tmp_leftovers": p1.tmp_leftovers(root),
            "work_dir": str(root)}


# ---------------------------------------------------------------- lcd
def mode_lcd(label):
    """Headless LCD: 1000 frames over 8 screens, 125 each, rotating.

    Screens: playback, zoom100, trash_modal_unprotected,
    trash_modal_protected, calibration, af_hitmap, touch_gated, empty.
    Frame = controller render() + hitmap lookup (AF point + region
    centres) + calibration rect + 640x480 raster compose (PIL) + frame
    hash. JPEG hashes of stored shots verified unchanged at the end.
    """
    root = p1.fresh_dir("lcd")
    session = IntegratedSession(root / "exp", root / "store")
    rng = np.random.default_rng(7)
    hashes_before = {}
    for i in range(4):
        arr = p1.synthetic_rgb(640, 426, seed=11 + i)
        arr.flags.writeable = False
        out = capture(session, arr, f"SIM_{i + 1:04d}_LCD",
                      "clear_v5", 75)
        hashes_before[out["shot_id"]] = out["export"].jpeg_sha256
    pb = session.playback
    pb_empty = IntegratedSession(root / "exp_empty",
                                 root / "store_empty").playback
    # Protect shot 1 for the protected-modal screen.
    session._set_protect_both("SIM_0001_LCD", True)
    pb.refresh()
    screens = ["playback", "zoom100", "trash_modal_unprotected",
               "trash_modal_protected", "calibration", "af_hitmap",
               "touch_gated", "empty"]
    lat = {s: [] for s in screens}
    checks = {"calibration": 0, "calibration_fail": 0,
              "hitmap_points": 0, "hitmap_fail": 0,
              "af_points": 0, "af_fail": 0, "region_centres": 0,
              "region_centre_fail": 0, "zoom_crop": 0,
              "zoom_crop_fail": 0}
    frame_hashes = {s: set() for s in screens}
    rss0 = p1.trimmed_rss(0.3)
    load0 = p1.loadavg()
    with p1.Sampler() as sampler:
        for frame in range(1000):
            screen = screens[frame % 8]
            t0 = time.perf_counter()
            # Drive controller into the screen state (cheap state flips;
            # modal open/cancel via physical keys, never confirm).
            if screen.startswith("trash_modal"):
                if pb.modal:
                    pb.key_back()
                pb._index = 1 if screen.endswith("unprotected") else 0
                pb.key_trash()
            else:
                if pb.modal:
                    pb.key_back()
                if screen == "playback":
                    pb.zoom_100 = False
                elif screen == "zoom100":
                    pb.zoom_100 = True
                    pb.zoom_center = (
                        0.25 + 0.5 * ((frame // 8) % 5) / 4, 0.5)
                elif screen == "touch_gated":
                    pb.touch_enabled["touch_af"] = False
                    pb.touch_enabled["touch_playback"] = False
            state = (pb_empty.render() if screen == "empty"
                     else pb.render())
            regions = state["regions"]
            # Hitmap: AF point (rotating grid) + every region centre.
            ax = int((frame * 37) % 640)
            ay = int((frame * 53) % 480)
            hits = [r.region_id for r in regions if r.contains(ax, ay)]
            checks["af_points"] += 1
            if len(hits) > 1:
                checks["af_fail"] += 1
            for r in regions:
                cx, cy = pb.region_center(r.region_id)
                checks["region_centres"] += 1
                if not r.contains(cx, cy):
                    checks["region_centre_fail"] += 1
            # Calibration: aspect rect centred within 1px, inside box.
            rx, ry, rw, rh = resolve_aspect_rect(640, 426, 6000, 4000)
            rect = (rx, ry, rx + rw, ry + rh)
            checks["calibration"] += 1
            if not (0 <= rx and rx + rw <= 640 and 0 <= ry
                    and ry + rh <= 426 and abs(2 * rx + rw - 640) <= 2
                    and abs(2 * ry + rh - 426) <= 2):
                checks["calibration_fail"] += 1
            if screen == "zoom100":
                box = pb.zoom_crop_box()
                checks["zoom_crop"] += 1
                if box is None or not (0 <= box[0] < box[2] <= 640
                                       and 0 <= box[1] < box[3] <= 426):
                    checks["zoom_crop_fail"] += 1
            if screen == "af_hitmap":
                # Full hitmap sweep row: 64 points across the bar.
                for gx in range(0, 640, 10):
                    checks["hitmap_points"] += 1
                    n_hits = sum(1 for r in regions
                                 if r.contains(gx, 450))
                    if n_hits > 1:
                        checks["hitmap_fail"] += 1
            # Raster compose 640x480 (headless framebuffer).
            img = Image.new("RGB", (640, 480),
                            (24, 24, 28) if screen != "empty"
                            else (8, 8, 8))
            d = ImageDraw.Draw(img)
            d.rectangle(rect, outline=(200, 200, 200))
            if screen != "empty":
                d.ellipse([ax - 12, ay - 12, ax + 12, ay + 12],
                          outline=(255, 210, 60))
            for r in regions:
                d.rectangle([r.x0, r.y0, r.x1, r.y1],
                            outline=(120, 180, 255))
            if state["modal"]:
                d.rectangle([150, 280, 490, 360], fill=(40, 40, 48),
                            outline=(255, 120, 120))
            if screen == "calibration":
                for gx in range(0, 641, 80):
                    d.line([gx, 0, gx, 426], fill=(70, 70, 70))
                for gy in range(0, 427, 71):
                    d.line([0, gy, 640, gy], fill=(70, 70, 70))
            d.text((16, 8), f"{screen} gen={state['generation']} "
                            f"{state['shot_id']}", fill=(230, 230, 230))
            fh = hashlib.sha256(img.tobytes()).hexdigest()
            frame_hashes[screen].add(fh)
            lat[screen].append((time.perf_counter() - t0) * 1000.0)
            if screen == "touch_gated":
                pb.touch_enabled["touch_af"] = True
                pb.touch_enabled["touch_playback"] = True
    hashes_after = {}
    for sid in hashes_before:
        # Protected shots live in protected/, others in captures/.
        path = root / "exp" / "captures" / f"{sid}.jpg"
        if not path.exists():
            path = root / "exp" / "protected" / f"{sid}.jpg"
        data = path.read_bytes()
        hashes_after[sid] = hashlib.sha256(data).hexdigest()
    return {
        "mode": "lcd", "label": label, "frames": 1000,
        "screens": screens, "frames_per_screen": 125,
        "latency_ms": {s: stats(v) for s, v in lat.items()},
        "latency_ms_all": stats([v for vals in lat.values()
                                 for v in vals]),
        "rss_baseline_trimmed_mb": rss0,
        "rss_peak_mb": round(sampler.peak, 1),
        "rss_post_trimmed_mb": p1.trimmed_rss(),
        "loadavg_before": load0, "loadavg_after": p1.loadavg(),
        "checks": checks,
        "distinct_frame_hashes": {s: len(h)
                                  for s, h in frame_hashes.items()},
        "jpeg_hashes_before": hashes_before,
        "jpeg_hashes_after": hashes_after,
        "jpeg_hash_unchanged": hashes_before == hashes_after,
        "errors": sum(v for k, v in checks.items()
                      if k.endswith("_fail")),
        "tmp_leftovers": p1.tmp_leftovers(root),
        "work_dir": str(root),
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    mode = sys.argv[1]
    label = sys.argv[2] if len(sys.argv) > 2 else "s7"
    fn = {"chunks": mode_chunks,
          "matrix": mode_matrix, "triples": mode_triples,
          "pipeline": mode_pipeline, "soak": mode_soak,
          "lcd": mode_lcd}[mode]
    result = fn(label)
    result["env"] = {"python": sys.version.split()[0],
                     "numpy": np.__version__,
                     "default_chunk_rows": cap.DEFAULT_CHUNK_ROWS,
                     "allowed_chunk_rows": list(cap.ALLOWED_CHUNK_ROWS),
                     "loadavg_end": p1.loadavg(),
                     "mem_available_end_mb":
                         round(p1.mem_available_mb(), 1)}
    path = OUT / f"results_{label}_{mode}.json"
    path.write_text(json.dumps(result, indent=2))
    print(json.dumps({k: v for k, v in result.items()
                      if k not in ("cycles", "cases", "rows", "reps",
                                   "render_reps")}, indent=2))
    print(f"WROTE {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
