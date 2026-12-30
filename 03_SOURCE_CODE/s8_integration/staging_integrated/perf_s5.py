#!/usr/bin/env python3
"""S5 builder perf harness (staging copy only).

VM_STAGING_UNMERGED · SIMULATOR_CONTRACT_PENDING_BODY_VERIFY · 0/18
body-verified · REAL CAMERA NO-GO · isp_sync_gate=0. S4 BLOCKED (3 HIGH
recorded by parent) is NOT patched here. No color/LUT change: the
"after" path injects tetra_fast.apply_cube_tetrahedral_fast, proven
bit-exact vs the injected baseline callable (matrix72 + all-u8-triples
+ tie/order grid); before/after run interleaved in one process on the
same VM so load drift is shared and reported per rep.

Modes: breakdown | sweep | matrix | triples | pipeline | soak | lcd
Results: perf_s5/results_<label>_<mode>.json
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import statistics
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
from PIL import Image, ImageCms, ImageDraw  # noqa: E402

import capture_candidate as cap  # noqa: E402
import integrated as integ  # noqa: E402
import perf_s1 as p1  # noqa: E402
from capture_candidate import (  # noqa: E402
    chunked_histogram_stats, load_oriented_rgb, render_chunked)
from input_dispatch import resolve_aspect_rect  # noqa: E402
from integrated import IntegratedSession  # noqa: E402
from tetra_fast import apply_cube_tetrahedral_fast as cube_fast  # noqa: E402

OUT = HERE / "perf_s5"
p1.OUT = OUT  # fresh_dir()/soak work dirs land under perf_s5/
BASE_CUBE = p1.engine.apply_cube_tetrahedral
VARIANTS = {"before_baseline_cube": BASE_CUBE, "after_tetra_fast": cube_fast}


def stats(vals):
    return p1.stats([float(v) for v in vals])


def capture(session, src, shot_id, look, strength_pct, cube_fn,
            tone=False, chunk_rows=None):
    params = p1.LookParams(
        strength_pct=strength_pct,
        exposure_ev=0.25 if tone else 0.0,
        contrast=10 if tone else 0,
        highlights=-10 if tone else 0,
        shadows=10 if tone else 0,
        saturation=10 if tone else 0)
    kw = {"chunk_rows": chunk_rows} if chunk_rows is not None else {}
    return session.capture(
        source_rgb=src, shot_id=shot_id, display_name=f"{shot_id}.JPG",
        record={"look_id": look, "strength_pct": strength_pct,
                "label": "S5_PERF_SYNTHETIC"},
        lut=None if look == "stock" else p1.luts()[look],
        strength=strength_pct / 100.0, params=params,
        apply_cube_fn=cube_fn, tone_fn=p1.cp.apply_tone_deltas_u8,
        exif_bytes=p1.exif_bytes(), icc_bytes=p1.ss.get_srgb_icc_bytes(),
        **kw)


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
    for i, fn in enumerate(VARIANTS.values()):
        capture(session, w, f"SIM_000{i + 1}_WARM", "clear_v5", 75, fn)


# ---------------------------------------------------------------- breakdown
def mode_breakdown(label):
    root = p1.fresh_dir("breakdown")
    src = p1.synthetic_rgb(6000, 4000)
    src.flags.writeable = False
    session = IntegratedSession(root / "exp", root / "store")
    warm(session)
    baseline_rss = p1.trimmed_rss(0.5)
    reps = {name: [] for name in VARIANTS}
    jpeg_path = {}
    # Interleave before/after x3 so VM load drift is shared.
    for rep in range(3):
        order = list(VARIANTS.items())
        if rep % 2:
            order.reverse()
        for name, cube_fn in order:
            stages = {}
            def wrap(stage, fn):
                def inner(*a, **k):
                    t0 = time.perf_counter()
                    r = fn(*a, **k)
                    stages[stage] = stages.get(stage, 0.0) \
                        + time.perf_counter() - t0
                    return r
                return inner
            orig_render = integ.render_chunked
            orig_export = session.exporter.export
            orig_store = session.store.capture
            orig_refresh = session.playback.refresh
            integ.render_chunked = wrap("render_chunked", orig_render)
            session.exporter.export = wrap("exporter_encode_commit",
                                           orig_export)
            session.store.capture = wrap("shot_store_capture", orig_store)
            session.playback.refresh = wrap("playback_refresh",
                                            orig_refresh)
            try:
                out, m = timed(lambda: capture(
                    session, src, f"SIM_{rep}_{name[:6]}".upper(),
                    "clear_v5", 75, cube_fn))
            finally:
                integ.render_chunked = orig_render
                session.exporter.export = orig_export
                session.store.capture = orig_store
                session.playback.refresh = orig_refresh
            # Cube/tone inside render: re-measure by wrapped render on a
            # second identical render-only pass is load-sensitive; instead
            # cube time was accumulated via a counting wrapper below.
            m["stages_s"] = {k: round(v, 3) for k, v in stages.items()}
            m["other_freeze_lock_readback_s"] = round(
                m["wall_s"] - sum(stages.values()), 3)
            m["jpeg"] = p1.verify_jpeg(out["export"].jpeg_path)
            jpeg_path[name] = out["export"].jpeg_path
            reps[name].append(m)
            print(json.dumps({"rep": rep, "variant": name,
                              "wall_s": m["wall_s"],
                              "stages": m["stages_s"]}), flush=True)
    # Cube vs tone vs chunk-glue: render-only, wrapped callables, x3 each
    # interleaved, chunk = default 32. Glue = render - cube - tone
    # (divide/255, finite-validate, *255/rint/clip/copyto, loop).
    lut = p1.luts()["clear_v5"]
    params = p1.LookParams(strength_pct=75)
    render_reps = {name: [] for name in VARIANTS}
    out_buf = None
    for rep in range(3):
        order = list(VARIANTS.items())
        if rep % 2:
            order.reverse()
        for name, cube_fn in order:
            acc = {"cube": 0.0, "tone": 0.0, "cube_calls": 0}
            def cube_wrap(a, l, strength=1.0, _fn=cube_fn, _acc=acc):
                t0 = time.perf_counter()
                r = _fn(a, l, strength=strength)
                _acc["cube"] += time.perf_counter() - t0
                _acc["cube_calls"] += 1
                return r
            def tone_wrap(a, p, _acc=acc):
                t0 = time.perf_counter()
                r = p1.cp.apply_tone_deltas_u8(a, p)
                _acc["tone"] += time.perf_counter() - t0
                return r
            out_buf, m = timed(lambda: render_chunked(
                src, lut=lut, strength=0.75, params=params,
                apply_cube_fn=cube_wrap, tone_fn=tone_wrap,
                chunk_rows=cap.DEFAULT_CHUNK_ROWS, out_buffer=out_buf))
            m["cube_lut_s"] = round(acc["cube"], 3)
            m["tone_color_s"] = round(acc["tone"], 3)
            m["chunk_glue_s"] = round(
                m["wall_s"] - acc["cube"] - acc["tone"], 3)
            m["cube_calls"] = acc["cube_calls"]
            m["output_sha256"] = hashlib.sha256(
                out_buf.tobytes()).hexdigest()
            render_reps[name].append(m)
            print(json.dumps({"render_rep": rep, "variant": name,
                              "wall_s": m["wall_s"],
                              "cube": m["cube_lut_s"],
                              "glue": m["chunk_glue_s"]}), flush=True)
    # Decode (load_oriented_rgb: hash + PIL decode + orient + copy) and
    # encode/ICC microbenches on the exported 24MP JPEG / source pixels.
    jpg = jpeg_path["after_tetra_fast"]
    decode_vals, pil_vals = [], []
    for _ in range(3):
        t0 = time.perf_counter()
        sample = load_oriented_rgb(jpg)
        decode_vals.append(time.perf_counter() - t0)
        del sample
        t0 = time.perf_counter()
        with Image.open(jpg) as im:
            arr = np.array(im.convert("RGB"))
        pil_vals.append(time.perf_counter() - t0)
        del arr
    icc = p1.ss.get_srgb_icc_bytes()
    exif = p1.exif_bytes(1, 6000, 4000)
    encode = {"jpeg_q95_444_no_icc_exif": [], "jpeg_q95_444_icc": [],
              "jpeg_q95_444_icc_exif": []}
    for _ in range(3):
        for key, kw in (("jpeg_q95_444_no_icc_exif", {}),
                        ("jpeg_q95_444_icc", {"icc_profile": icc}),
                        ("jpeg_q95_444_icc_exif",
                         {"icc_profile": icc, "exif": exif})):
            buf = io.BytesIO()
            t0 = time.perf_counter()
            Image.fromarray(src, mode="RGB").save(
                buf, format="JPEG", quality=95, subsampling=0, **kw)
            encode[key].append(time.perf_counter() - t0)
    icc_create, icc_cached = [], []
    for _ in range(5):
        t0 = time.perf_counter()
        ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        icc_create.append(time.perf_counter() - t0)
        t0 = time.perf_counter()
        p1.ss.get_srgb_icc_bytes()
        icc_cached.append(time.perf_counter() - t0)
    t0 = time.perf_counter()
    hist = chunked_histogram_stats(src)
    hist_s = time.perf_counter() - t0

    def med(rows, key):
        return round(statistics.median([r[key] for r in rows]), 3)
    summary = {}
    for name in VARIANTS:
        summary[name] = {
            "capture_wall_median_s": med(reps[name], "wall_s"),
            "render_median_s": med(reps[name], "stages_s") if False else
                round(statistics.median(
                    [r["stages_s"]["render_chunked"]
                     for r in reps[name]]), 3),
            "exporter_median_s": round(statistics.median(
                [r["stages_s"]["exporter_encode_commit"]
                 for r in reps[name]]), 3),
            "store_median_s": round(statistics.median(
                [r["stages_s"]["shot_store_capture"]
                 for r in reps[name]]), 3),
            "playback_median_s": round(statistics.median(
                [r["stages_s"]["playback_refresh"]
                 for r in reps[name]]), 3),
            "other_median_s": med(reps[name],
                                  "other_freeze_lock_readback_s"),
            "render_only_wall_median_s": med(render_reps[name], "wall_s"),
            "cube_lut_median_s": med(render_reps[name], "cube_lut_s"),
            "tone_color_median_s": med(render_reps[name], "tone_color_s"),
            "chunk_glue_median_s": med(render_reps[name], "chunk_glue_s"),
            "rss_peak_max_mb": max(r["rss_peak_mb"] for r in reps[name]),
            "jpeg_sha256": reps[name][0]["jpeg"]["sha256"],
            "jpeg_hash_stable": len(
                {r["jpeg"]["sha256"] for r in reps[name]}) == 1,
            "render_output_sha256":
                render_reps[name][0]["output_sha256"],
        }
    return {
        "mode": "breakdown", "label": label, "size": [6000, 4000],
        "look": "clear_v5", "strength_pct": 75,
        "chunk_rows": cap.DEFAULT_CHUNK_ROWS, "reps_each": 3,
        "interleaved": True, "nproc": os.cpu_count(),
        "rss_baseline_trimmed_mb": baseline_rss,
        "mem_available_end_mb": round(p1.mem_available_mb(), 1),
        "summary": summary,
        "jpeg_hash_before_eq_after":
            summary["before_baseline_cube"]["jpeg_sha256"]
            == summary["after_tetra_fast"]["jpeg_sha256"],
        "render_hash_before_eq_after":
            summary["before_baseline_cube"]["render_output_sha256"]
            == summary["after_tetra_fast"]["render_output_sha256"],
        "decode_load_oriented_s": stats(decode_vals),
        "decode_pil_only_s": stats(pil_vals),
        "encode_s": {k: stats(v) for k, v in encode.items()},
        "icc_bytes_len": len(icc),
        "icc_create_fresh_s": stats(icc_create),
        "icc_cached_s": stats(icc_cached),
        "histogram_24mp_s": round(hist_s, 3),
        "histogram_subsampled_pixels": hist["subsampled_pixels"],
        "reps": reps, "render_reps": render_reps,
        "tmp_leftovers": p1.tmp_leftovers(root),
        "work_dir": str(root),
    }


# ---------------------------------------------------------------- sweep
def mode_sweep(label):
    src = p1.synthetic_rgb(6000, 4000)
    src.flags.writeable = False
    lut = p1.luts()["clear_v5"]
    params = p1.LookParams(strength_pct=75)
    rows = []
    out_buf = None
    # Round-robin chunk x variant, order rotated per rep (load sharing).
    combos = [(c, name) for c in (16, 32, 48, 64) for name in VARIANTS]
    for rep in range(3):
        order = combos[rep * 3:] + combos[:rep * 3]
        for chunk, name in order:
            out_buf, m = timed(lambda: render_chunked(
                src, lut=lut, strength=0.75, params=params,
                apply_cube_fn=VARIANTS[name],
                tone_fn=p1.cp.apply_tone_deltas_u8, chunk_rows=chunk,
                out_buffer=out_buf))
            m.update({"chunk_rows": chunk, "variant": name, "rep": rep,
                      "output_sha256": hashlib.sha256(
                          out_buf.tobytes()).hexdigest()})
            rows.append(m)
            print(json.dumps({"chunk": chunk, "variant": name,
                              "rep": rep, "wall_s": m["wall_s"],
                              "rss_peak_mb": m["rss_peak_mb"]}),
                  flush=True)
    summary = {}
    for chunk in (16, 32, 48, 64):
        for name in VARIANTS:
            sel = [r for r in rows if r["chunk_rows"] == chunk
                   and r["variant"] == name]
            summary[f"{name}_chunk{chunk}"] = {
                "wall": stats([r["wall_s"] for r in sel]),
                "rss_peak_max_mb": max(r["rss_peak_mb"] for r in sel),
                "hash_stable": len({r["output_sha256"]
                                    for r in sel}) == 1}
    return {"mode": "sweep", "label": label, "size": [6000, 4000],
            "look": "clear_v5", "strength_pct": 75, "reps_each": 3,
            "all_hashes_equal": len({r["output_sha256"]
                                     for r in rows}) == 1,
            "output_sha256": rows[0]["output_sha256"],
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
                params = p1.LookParams(
                    strength_pct=strength_pct, exposure_ev=0.25,
                    contrast=10, highlights=-10, shadows=10,
                    saturation=10)
                lut = None if look == "stock" else p1.luts()[look]
                common = dict(lut=lut, strength=strength_pct / 100.0,
                              params=params,
                              tone_fn=p1.cp.apply_tone_deltas_u8)
                ref = render_chunked(src, chunk_rows=100000,
                                     apply_cube_fn=BASE_CUBE, **common)
                out = render_chunked(
                    src, chunk_rows=cap.DEFAULT_CHUNK_ROWS,
                    apply_cube_fn=cube_fast, **common)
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
            "prior_s1_median_s": 12.195,
            "rss_baseline_trimmed_mb": baseline_rss,
            "summary": summary,
            "jpeg_hash_before_eq_after":
                summary["before_baseline_cube"]["jpeg_sha256"]
                == summary["after_tetra_fast"]["jpeg_sha256"],
            "cycles": cycles, "tmp_leftovers": p1.tmp_leftovers(root),
            "work_dir": str(root)}


# ---------------------------------------------------------------- soak
def mode_soak(label):
    """Soak 20 after-path captures (p1 plan), tetra_fast injected."""
    orig = p1.engine.apply_cube_tetrahedral
    p1.engine.apply_cube_tetrahedral = cube_fast
    try:
        result = p1.mode_soak(label, n=20)
    finally:
        p1.engine.apply_cube_tetrahedral = orig
    result["cube"] = "tetra_fast"
    return result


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
                      "clear_v5", 75, cube_fast)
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
        "tmp_leftovers": p1.tmp_leftovers(root),
        "work_dir": str(root),
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    mode = sys.argv[1]
    label = sys.argv[2] if len(sys.argv) > 2 else "s5"
    fn = {"breakdown": mode_breakdown, "sweep": mode_sweep,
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
