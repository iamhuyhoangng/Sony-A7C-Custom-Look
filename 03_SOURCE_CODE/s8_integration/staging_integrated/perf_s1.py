#!/usr/bin/env python3
"""S1 builder perf harness (staging_integrated only).

VM_STAGING_UNMERGED · SIMULATOR_CONTRACT_PENDING_BODY_VERIFY · 0/18
body-verified · REAL CAMERA NO-GO · isp_sync_gate=0.

Read-only inputs: frozen LUTs + injected baseline apply_cube/tone callables
from the P1 baseline_sim_repo copy / Phase20 frozen repo (never edited).
Synthetic 6000x4000 fixture identical in construction to the P1 harness
that produced prior candidate median 12.518 s / P95 17.427 s (n=5).
All writes stay under perf_s1/ in this tree. No color/LUT change: this
harness only measures; optimization lives in capture_candidate/integrated.

Modes: profile | sweep | pipeline | matrix | soak | contention
       sweep-one <chunk> <reps> | contention-one <dir> <shot> <look> <go>
Results: perf_s1/results_<label>_<mode>.json  (label from argv, default run)
"""
from __future__ import annotations

import ctypes
import gc
import hashlib
import importlib
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
OUT = HERE / "perf_s1"
SIM_REPO = Path(os.environ.get(
    "S1_SIM_REPO",
    str(Path.home() / "workspace/a7c-master/capture_ram_jpeg/baseline_sim_repo")))
FROZEN_REPO = Path(os.environ.get(
    "S1_FROZEN_REPO",
    str(Path.home() / "workspace/phase20-final-verify/repo")))
for p in (str(HERE), str(SIM_REPO)):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

cp = importlib.import_module("04_LCD_SIMULATOR.color_pipeline")
ss = importlib.import_module("04_LCD_SIMULATOR.session_storage")
engine = importlib.import_module("tools.hoang_dual_look_engine")

import capture_candidate as cap  # noqa: E402
import integrated as integ  # noqa: E402
from capture_candidate import (  # noqa: E402
    CaptureCancelled, chunked_histogram_stats, load_oriented_rgb,
    render_chunked,
)
from integrated import IntegratedSession  # noqa: E402

LookParams = cp.LookParams
try:
    _libc = ctypes.CDLL("libc.so.6")
except Exception:
    _libc = None


def malloc_trim() -> None:
    if _libc is not None:
        try:
            _libc.malloc_trim(0)
        except Exception:
            pass


def rss_mb() -> float:
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1]) / 1024.0
    return -1.0


def hwm_mb() -> float:
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmHWM:"):
            return int(line.split()[1]) / 1024.0
    return -1.0


def mem_available_mb() -> float:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) / 1024.0
    return -1.0


def loadavg() -> list[float]:
    return [round(x, 3) for x in os.getloadavg()]


def trimmed_rss(seconds: float = 0.3) -> float:
    gc.collect(); gc.collect(); malloc_trim()
    vals = []
    end = time.time() + seconds
    while time.time() < end:
        vals.append(rss_mb()); time.sleep(0.02)
    return round(min(vals), 1)


class Sampler:
    def __enter__(self):
        self.peak = rss_mb()
        self.stop = threading.Event()

        def run():
            while not self.stop.is_set():
                self.peak = max(self.peak, rss_mb())
                time.sleep(0.01)

        self.t = threading.Thread(target=run, daemon=True)
        self.t.start()
        return self

    def __exit__(self, *exc):
        self.stop.set(); self.t.join(timeout=2)
        self.peak = max(self.peak, rss_mb())
        return False


def stats(vals: list[float]) -> dict:
    s = sorted(vals)
    p95 = s[max(0, -(-95 * len(s) // 100) - 1)] if s else None
    return {"n": len(s), "min": round(s[0], 3) if s else None,
            "median": round(statistics.median(s), 3) if s else None,
            "p95_nearest_rank": round(p95, 3) if p95 is not None else None,
            "max": round(s[-1], 3) if s else None,
            "values": [round(v, 3) for v in vals]}


def synthetic_rgb(w: int, h: int, seed: int = 7) -> np.ndarray:
    """Same construction as P1 harness.synthetic_rgb (row-chunked build)."""
    rng = np.random.default_rng(seed)
    arr = np.empty((h, w, 3), dtype=np.uint8)
    xs = np.linspace(0, 255, w, dtype=np.float32)
    cs = max(8, w // 40)
    for y0 in range(0, h, 256):
        y1 = min(h, y0 + 256)
        ys = np.linspace(0, 255, h, dtype=np.float32)[y0:y1]
        block = np.empty((y1 - y0, w, 3), dtype=np.float32)
        block[:, :, 0] = xs[None, :]
        block[:, :, 1] = ys[:, None]
        block[:, :, 2] = (xs[None, :] + ys[:, None]) / 2.0
        yy, xx = np.mgrid[y0:y1, 0:w]
        checker = ((xx // cs + yy // cs) % 2).astype(bool)
        block[checker] = 255.0 - block[checker]
        noise = rng.integers(0, 9, size=(y1 - y0, w, 1), dtype=np.uint8)
        arr[y0:y1] = np.clip(block + noise, 0, 255).astype(np.uint8)
    arr[h // 4:h // 2, w // 4:w // 2] = (220, 60, 90)
    arr[h // 2:3 * h // 4, w // 2:3 * w // 4] = (40, 180, 120)
    return arr


_SESSION = None


def luts() -> dict:
    global _SESSION
    if _SESSION is None:
        _SESSION = engine.DualLookSession(
            repo_root=FROZEN_REPO, work_root=OUT / "lut_work")
    return _SESSION._jpeg_luts


def exif_bytes(orientation: int = 6, w: int = 4000, h: int = 6000) -> bytes:
    exif = Image.Exif()
    exif[274] = orientation
    exif[271] = "SONY"
    exif[272] = "ILCE-7C"
    exif[256] = w
    exif[257] = h
    return exif.tobytes()


def tmp_leftovers(root: Path) -> list[str]:
    """Tmp files outside quarantine/ (quarantine hardlinks are the
    zero-unlink design, counted separately by quarantine_count)."""
    out = []
    for p in Path(root).rglob("*"):
        rel = p.relative_to(root)
        if "quarantine" in rel.parts:
            continue
        if ".tmp" in p.name or p.name.startswith((".cand", ".a7c")):
            out.append(str(rel))
    return sorted(out)


def quarantine_count(root: Path) -> int:
    return sum(1 for p in Path(root).rglob("*")
               if "quarantine" in p.relative_to(root).parts and p.is_file())


def verify_jpeg(path: Path, *, decode: bool = False) -> dict:
    data_head = path.read_bytes()[:65536]
    factors = None
    i = 2
    full = path.read_bytes()
    while i < len(full) - 9:
        if full[i] == 0xFF and full[i + 1] in (0xC0, 0xC2):
            factors = [full[i + 11 + 3 * k] for k in range(full[i + 9])]
            break
        if full[i] != 0xFF:
            break
        i += 2 + int.from_bytes(full[i + 2:i + 4], "big")
    with Image.open(path) as im:
        fmt, size = im.format, im.size
        exif = im.getexif()
        icc = im.info.get("icc_profile")
        pixel_sha = None
        if decode:
            arr = np.array(im.convert("RGB"))
            pixel_sha = hashlib.sha256(arr.tobytes()).hexdigest()
            del arr
    return {
        "format": fmt, "size": list(size), "bytes": len(full),
        "sha256": hashlib.sha256(full).hexdigest(),
        "sampling_factors": factors,
        "exif_orientation": exif.get(274), "exif_256": exif.get(256),
        "exif_257": exif.get(257), "exif_make": exif.get(271),
        "icc_len": len(icc) if icc else 0,
        "icc_sha256": hashlib.sha256(icc).hexdigest() if icc else None,
        "pixel_sha256": pixel_sha,
        "_head_len": len(data_head),
    }


def capture_once(session: IntegratedSession, src, shot_id: str, look: str,
                 strength_pct: int, *, tone: bool = False,
                 chunk_rows: int | None = None) -> dict:
    params = LookParams(
        strength_pct=strength_pct,
        exposure_ev=0.25 if tone else 0.0,
        contrast=10 if tone else 0,
        highlights=-10 if tone else 0,
        shadows=10 if tone else 0,
        saturation=10 if tone else 0)
    kw = {}
    if chunk_rows is not None:
        kw["chunk_rows"] = chunk_rows
    return session.capture(
        source_rgb=src, shot_id=shot_id,
        display_name=f"{shot_id}.JPG",
        record={"look_id": look, "strength_pct": strength_pct,
                "label": "S1_PERF_SYNTHETIC"},
        lut=None if look == "stock" else luts()[look],
        strength=strength_pct / 100.0, params=params,
        apply_cube_fn=engine.apply_cube_tetrahedral,
        tone_fn=cp.apply_tone_deltas_u8,
        exif_bytes=exif_bytes(), icc_bytes=ss.get_srgb_icc_bytes(), **kw)


def timed_capture(session, src, shot_id, look, strength_pct, **kw) -> dict:
    pre = round(rss_mb(), 1)
    load0 = loadavg()
    cpu0 = time.process_time()
    with Sampler() as s:
        t0 = time.perf_counter()
        out = capture_once(session, src, shot_id, look, strength_pct, **kw)
        wall = time.perf_counter() - t0
    cpu = time.process_time() - cpu0
    raw = round(rss_mb(), 1)
    trim = trimmed_rss()
    jpg = out["export"].jpeg_path
    return {
        "shot_id": shot_id, "look": look, "strength_pct": strength_pct,
        "wall_s": round(wall, 3), "cpu_s": round(cpu, 3),
        "cpu_pct_of_wall": round(cpu / wall * 100, 1) if wall else None,
        "loadavg_before": load0, "loadavg_after": loadavg(),
        "rss_pre_mb": pre, "rss_peak_mb": round(s.peak, 1),
        "rss_post_raw_mb": raw, "rss_post_trimmed_mb": trim,
        "chunk_rows_meta": out["manifest"]["meta"].get("chunk_rows"),
        "jpeg": verify_jpeg(jpg, decode=False),
    }


def fresh_dir(name: str) -> Path:
    d = OUT / name
    d.mkdir(parents=True, exist_ok=True)
    # Unique subdir per invocation so reruns never collide with old shots.
    sub = d / f"run_{int(time.time() * 1000)}_{os.getpid()}"
    sub.mkdir(parents=True)
    return sub


def mode_profile(label: str) -> dict:
    root = fresh_dir("profile")
    src = synthetic_rgb(6000, 4000)
    src.flags.writeable = False
    session = IntegratedSession(root / "exp", root / "store")
    stages: dict[str, float] = {}
    orig_render = integ.render_chunked
    orig_export = session.exporter.export
    orig_store = session.store.capture
    orig_refresh = session.playback.refresh

    def wrap(name, fn):
        def inner(*a, **k):
            t0 = time.perf_counter()
            r = fn(*a, **k)
            stages[name] = stages.get(name, 0.0) + time.perf_counter() - t0
            return r
        return inner

    integ.render_chunked = wrap("render_chunked", orig_render)
    session.exporter.export = wrap("exporter_export_jpeg_commit", orig_export)
    session.store.capture = wrap("shot_store_capture", orig_store)
    session.playback.refresh = wrap("playback_refresh", orig_refresh)
    try:
        # Warmup small (code/LUT/JPEG paths), then one 24MP profile capture.
        warm = synthetic_rgb(640, 426)
        warm.flags.writeable = False
        capture_once(session, warm, "SIM_0001_WARM", "clear_v5", 75)
        stages.clear()
        baseline = trimmed_rss(0.5)
        avail = round(mem_available_mb(), 1)
        load0 = loadavg()
        cpu0 = time.process_time()
        with Sampler() as s:
            t0 = time.perf_counter()
            out = capture_once(session, src, "SIM_0002_CLEAR75",
                               "clear_v5", 75)
            wall = time.perf_counter() - t0
        cpu = time.process_time() - cpu0
        raw = round(rss_mb(), 1)
        # Histogram stage (state-machine pipeline computes it post-render;
        # integrated capture itself does not) measured on the source as a
        # same-size proxy, plus JPEG decode verify cost.
        t0 = time.perf_counter()
        hist = chunked_histogram_stats(src)
        hist_s = time.perf_counter() - t0
        t0 = time.perf_counter()
        v = verify_jpeg(out["export"].jpeg_path, decode=True)
        decode_s = time.perf_counter() - t0
        trim = trimmed_rss()
    finally:
        integ.render_chunked = orig_render
    accounted = sum(stages.values())
    return {
        "mode": "profile", "label": label, "size": [6000, 4000],
        "look": "clear_v5", "strength_pct": 75,
        "default_chunk_rows": cap.DEFAULT_CHUNK_ROWS,
        "wall_s": round(wall, 3), "cpu_s": round(cpu, 3),
        "cpu_pct_of_wall": round(cpu / wall * 100, 1),
        "loadavg_before": load0, "loadavg_after": loadavg(),
        "nproc": os.cpu_count(), "mem_available_before_mb": avail,
        "rss_baseline_trimmed_mb": baseline,
        "rss_peak_mb": round(s.peak, 1),
        "rss_peak_delta_mb": round(s.peak - baseline, 1),
        "rss_post_raw_mb": raw, "rss_post_trimmed_mb": trim,
        "vmhwm_mb": round(hwm_mb(), 1),
        "stages_s": {k: round(v, 3) for k, v in stages.items()},
        "stages_accounted_s": round(accounted, 3),
        "other_s": round(wall - accounted, 3),
        "histogram_24mp_s": round(hist_s, 3),
        "histogram_subsampled_pixels": hist["subsampled_pixels"],
        "jpeg_decode_verify_s": round(decode_s, 3),
        "jpeg": v, "tmp_leftovers": tmp_leftovers(root),
        "quarantine_files": quarantine_count(root),
        "work_dir": str(root),
    }


def sweep_one(chunk: int, reps: int) -> dict:
    src = synthetic_rgb(6000, 4000)
    src.flags.writeable = False
    lut = luts()["clear_v5"]
    params = LookParams(strength_pct=75)
    render_chunked(src[:256], lut=lut, strength=0.75, params=params,
                   apply_cube_fn=engine.apply_cube_tetrahedral,
                   tone_fn=cp.apply_tone_deltas_u8, chunk_rows=chunk)
    baseline = trimmed_rss(0.5)
    avail = round(mem_available_mb(), 1)
    out_buf = None
    rows = []
    for rep in range(reps):
        load0 = loadavg(); cpu0 = time.process_time()
        with Sampler() as s:
            t0 = time.perf_counter()
            out = render_chunked(
                src, lut=lut, strength=0.75, params=params,
                apply_cube_fn=engine.apply_cube_tetrahedral,
                tone_fn=cp.apply_tone_deltas_u8, chunk_rows=chunk,
                out_buffer=out_buf)
            wall = time.perf_counter() - t0
        cpu = time.process_time() - cpu0
        rows.append({
            "rep": rep + 1, "wall_s": round(wall, 3),
            "cpu_s": round(cpu, 3),
            "cpu_pct_of_wall": round(cpu / wall * 100, 1),
            "loadavg_before": load0, "loadavg_after": loadavg(),
            "rss_peak_mb": round(s.peak, 1),
            "rss_post_raw_mb": round(rss_mb(), 1),
            "sha256": hashlib.sha256(out.tobytes()).hexdigest(),
        })
        out_buf = out
        rows[-1]["rss_post_trimmed_mb"] = trimmed_rss()
    return {
        "chunk_rows": chunk, "reps": reps,
        "rss_baseline_trimmed_mb": baseline,
        "mem_available_before_mb": avail,
        "wall": stats([r["wall_s"] for r in rows]),
        "rss_peak_mb": max(r["rss_peak_mb"] for r in rows),
        "rss_peak_delta_mb": round(
            max(r["rss_peak_mb"] for r in rows) - baseline, 1),
        "vmhwm_mb": round(hwm_mb(), 1),
        "hash_stable": len({r["sha256"] for r in rows}) == 1,
        "output_sha256": rows[0]["sha256"], "rows": rows,
    }


def mode_sweep(label: str, reps: int = 2) -> dict:
    rows = []
    for chunk in (32, 64, 128, 256):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        r = subprocess.run(
            [sys.executable, str(HERE / "perf_s1.py"), "sweep-one",
             str(chunk), str(reps)],
            capture_output=True, text=True, timeout=900, env=env)
        if r.returncode != 0:
            rows.append({"chunk_rows": chunk, "error": r.stderr[-2000:]})
        else:
            rows.append(json.loads(r.stdout.strip().splitlines()[-1]))
        print(json.dumps(rows[-1]), flush=True)
    hashes = {r.get("output_sha256") for r in rows}
    return {"mode": "sweep", "label": label, "size": [6000, 4000],
            "look": "clear_v5", "strength_pct": 75, "reps_per_chunk": reps,
            "all_hashes_equal": len(hashes) == 1, "rows": rows}


def mode_pipeline(label: str, n: int = 5) -> dict:
    root = fresh_dir("pipeline")
    src = synthetic_rgb(6000, 4000)
    src.flags.writeable = False
    session = IntegratedSession(root / "exp", root / "store")
    warm = synthetic_rgb(640, 426)
    warm.flags.writeable = False
    capture_once(session, warm, "SIM_0001_WARM", "clear_v5", 75)
    baseline = trimmed_rss(0.5)
    avail = round(mem_available_mb(), 1)
    cycles = []
    for i in range(n):
        c = timed_capture(session, src, f"SIM_{i + 2:04d}_CLEAR75",
                          "clear_v5", 75)
        c["cycle"] = i + 1
        c["jpeg_pixel"] = verify_jpeg(
            root / "exp" / "captures" / f"SIM_{i + 2:04d}_CLEAR75.jpg",
            decode=True)["pixel_sha256"]
        cycles.append(c)
        print(json.dumps({"cycle": i + 1, "wall_s": c["wall_s"],
                          "rss_peak_mb": c["rss_peak_mb"]}), flush=True)
    walls = [c["wall_s"] for c in cycles]
    return {
        "mode": "pipeline", "label": label, "size": [6000, 4000],
        "look": "clear_v5", "strength_pct": 75, "n": n,
        "default_chunk_rows": cap.DEFAULT_CHUNK_ROWS,
        "prior_baseline": {"median_s": 12.518, "p95_s": 17.427, "n": 5,
                           "peak_rss_mb": 357.8, "chunk_rows": 64,
                           "source": "a7c-master candidate_24mp_clear64"},
        "mem_available_before_mb": avail, "nproc": os.cpu_count(),
        "rss_baseline_trimmed_mb": baseline,
        "rss_peak_mb": max(c["rss_peak_mb"] for c in cycles),
        "rss_peak_delta_mb": round(
            max(c["rss_peak_mb"] for c in cycles) - baseline, 1),
        "rss_post_raw_last_mb": cycles[-1]["rss_post_raw_mb"],
        "rss_post_trimmed_last_mb": cycles[-1]["rss_post_trimmed_mb"],
        "rss_trimmed_growth_mb": round(
            cycles[-1]["rss_post_trimmed_mb"]
            - cycles[0]["rss_post_trimmed_mb"], 1),
        "vmhwm_mb": round(hwm_mb(), 1),
        "wall": stats(walls),
        "cpu_s": stats([c["cpu_s"] for c in cycles]),
        "jpeg_sha_stable": len({c["jpeg"]["sha256"] for c in cycles}) == 1,
        "pixel_sha_stable": len({c["jpeg_pixel"] for c in cycles}) == 1,
        "tmp_leftovers": tmp_leftovers(root),
        "quarantine_files": quarantine_count(root),
        "cycles": cycles, "work_dir": str(root),
    }


def mode_matrix(label: str) -> dict:
    root = fresh_dir("matrix")
    stored = synthetic_rgb(640, 426)
    cases = []
    worst = 0
    for orient in range(1, 9):
        path = root / f"o{orient}.jpg"
        img = Image.fromarray(stored)
        img.save(path, quality=95, exif=exif_bytes(orient, 640, 426),
                 icc_profile=ss.get_srgb_icc_bytes())
        del img
        sample = load_oriented_rgb(path)
        src = sample.full_rgb_u8
        exp_size = [426, 640] if orient in (5, 6, 7, 8) else [640, 426]
        assert [sample.width, sample.height] == exp_size, (orient, sample)
        for look in ("stock", "clear_v5", "fl_v5"):
            for strength_pct in (0, 50, 100):
                params = LookParams(strength_pct=strength_pct,
                                    exposure_ev=0.25, contrast=10,
                                    highlights=-10, shadows=10,
                                    saturation=10)
                lut = None if look == "stock" else luts()[look]
                kw = dict(lut=lut, strength=strength_pct / 100.0,
                          params=params,
                          apply_cube_fn=engine.apply_cube_tetrahedral,
                          tone_fn=cp.apply_tone_deltas_u8)
                ref = render_chunked(src, chunk_rows=100000, **kw)
                out = render_chunked(
                    src, chunk_rows=cap.DEFAULT_CHUNK_ROWS, **kw)
                maxdiff = int(np.abs(
                    ref.astype(np.int16) - out.astype(np.int16)).max())
                worst = max(worst, maxdiff)
                cases.append({
                    "orientation": orient, "look": look,
                    "strength_pct": strength_pct,
                    "size": [sample.width, sample.height],
                    "maxdiff": maxdiff,
                    "sha256": hashlib.sha256(out.tobytes()).hexdigest(),
                    "ref_sha256": hashlib.sha256(ref.tobytes()).hexdigest(),
                })
                del ref, out
        del sample, src
    return {"mode": "matrix", "label": label, "stored_size": [640, 426],
            "tone_deltas": True,
            "default_chunk_rows": cap.DEFAULT_CHUNK_ROWS,
            "n_cases": len(cases), "worst_maxdiff": worst,
            "all_bit_exact": worst == 0
            and all(c["sha256"] == c["ref_sha256"] for c in cases),
            "cases": cases, "work_dir": str(root)}


def mode_soak(label: str, n: int = 20) -> dict:
    root = fresh_dir("soak")
    src = synthetic_rgb(6000, 4000)
    src.flags.writeable = False
    session = IntegratedSession(root / "exp", root / "store")
    warm = synthetic_rgb(640, 426)
    warm.flags.writeable = False
    capture_once(session, warm, "SIM_0001_WARM", "clear_v5", 75)
    baseline = trimmed_rss(0.5)
    avail = round(mem_available_mb(), 1)
    plan = [("stock", 0), ("clear_v5", 50), ("fl_v5", 100),
            ("clear_v5", 100), ("fl_v5", 50)]
    cycles = []
    cancel = None
    for i in range(n):
        look, strength = plan[i % len(plan)]
        c = timed_capture(session, src, f"SIM_{i + 2:04d}_SOAK",
                          look, strength, tone=(i % 5 == 4))
        c["cycle"] = i + 1
        c["tone"] = (i % 5 == 4)
        cycles.append(c)
        print(json.dumps({"cycle": i + 1, "look": look,
                          "strength": strength, "wall_s": c["wall_s"],
                          "rss_peak_mb": c["rss_peak_mb"],
                          "trimmed": c["rss_post_trimmed_mb"]}), flush=True)
        if i == 9:
            # Cancel a 24MP render mid-flight; nothing may be exported.
            ev = threading.Event()
            before = sorted(str(p.relative_to(root))
                            for p in root.rglob("*.jpg"))
            try:
                render_chunked(
                    src, lut=luts()["clear_v5"], strength=0.75,
                    params=LookParams(strength_pct=75),
                    apply_cube_fn=engine.apply_cube_tetrahedral,
                    tone_fn=cp.apply_tone_deltas_u8,
                    chunk_rows=cap.DEFAULT_CHUNK_ROWS, cancel_event=ev,
                    progress_cb=lambda d, t: ev.set() if d > t // 3 else None)
                cancel = {"raised": False}
            except CaptureCancelled as e:
                cancel = {"raised": True, "where": str(e)}
            after = sorted(str(p.relative_to(root))
                           for p in root.rglob("*.jpg"))
            cancel["new_jpegs"] = sorted(set(after) - set(before))
            cancel["tmp_leftovers"] = tmp_leftovers(root)
            cancel["quarantine_files"] = quarantine_count(root)
    # Pixel decode verify every soak JPEG (outside timed cycles).
    for c in cycles:
        jpg = root / "exp" / "captures" / f"{c['shot_id']}.jpg"
        v = verify_jpeg(jpg, decode=True)
        c["jpeg_pixel_sha256"] = v["pixel_sha256"]
        assert v["size"] == [6000, 4000] and v["exif_orientation"] == 1
        assert v["exif_256"] == 6000 and v["exif_257"] == 4000
        assert v["icc_len"] > 0 and v["sampling_factors"] == [0x11] * 3
    idx = json.loads((root / "exp" / "session_index.json").read_text())
    store_ids = sorted(session.store.index().keys())
    walls = [c["wall_s"] for c in cycles]
    return {
        "mode": "soak", "label": label, "size": [6000, 4000], "n": n,
        "default_chunk_rows": cap.DEFAULT_CHUNK_ROWS,
        "mem_available_before_mb": avail, "nproc": os.cpu_count(),
        "rss_baseline_trimmed_mb": baseline,
        "rss_peak_mb": max(c["rss_peak_mb"] for c in cycles),
        "rss_trimmed_first_mb": cycles[0]["rss_post_trimmed_mb"],
        "rss_trimmed_last_mb": cycles[-1]["rss_post_trimmed_mb"],
        "rss_trimmed_growth_mb": round(
            cycles[-1]["rss_post_trimmed_mb"]
            - cycles[0]["rss_post_trimmed_mb"], 1),
        "rss_raw_last_mb": cycles[-1]["rss_post_raw_mb"],
        "vmhwm_mb": round(hwm_mb(), 1),
        "wall": stats(walls),
        "wall_by_look": {
            look: stats([c["wall_s"] for c in cycles if c["look"] == look])
            for look in ("stock", "clear_v5", "fl_v5")},
        "cancel_mid_render": cancel,
        "exporter_index_count": len(idx["shots"]),
        "store_count": len(store_ids),
        "tmp_leftovers": tmp_leftovers(root),
        "quarantine_files": quarantine_count(root),
        "cycles": cycles, "work_dir": str(root),
    }


def contention_one(root: str, shot: str, look: str, go: str) -> dict:
    root_p = Path(root)
    src = synthetic_rgb(2000, 1333)
    src.flags.writeable = False
    session = IntegratedSession(root_p / "exp", root_p / "store")
    deadline = time.time() + 120
    while not Path(go).exists():
        if time.time() > deadline:
            raise TimeoutError("go file never appeared")
        time.sleep(0.005)
    t0 = time.perf_counter()
    try:
        out = capture_once(session, src, shot, look, 75)
        return {"shot_id": shot, "ok": True,
                "wall_s": round(time.perf_counter() - t0, 3),
                "jpeg_sha256": out["export"].jpeg_sha256,
                "rss_peak_mb": round(rss_mb(), 1)}
    except Exception as e:  # typed loser in same-shot race
        return {"shot_id": shot, "ok": False,
                "wall_s": round(time.perf_counter() - t0, 3),
                "error_type": type(e).__name__, "error": str(e)[:300]}


def mode_contention(label: str) -> dict:
    root = fresh_dir("contention")
    IntegratedSession(root / "exp", root / "store")  # pre-create dirs
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")

    def race(shots_looks, tag):
        go = root / f"go_{tag}"
        procs = [subprocess.Popen(
            [sys.executable, str(HERE / "perf_s1.py"), "contention-one",
             str(root), shot, look, str(go)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env=env) for shot, look in shots_looks]
        time.sleep(2.0)  # both loaded LUT/source, waiting on go
        load0 = loadavg()
        t0 = time.perf_counter()
        go.write_text("go")
        results = []
        for p in procs:
            out, err = p.communicate(timeout=600)
            if p.returncode != 0:
                results.append({"ok": False, "rc": p.returncode,
                                "stderr": err[-1000:]})
            else:
                results.append(json.loads(out.strip().splitlines()[-1]))
        return {"wall_s": round(time.perf_counter() - t0, 3),
                "loadavg_before": load0, "loadavg_after": loadavg(),
                "results": results}

    distinct = race([("SIM_0001_A", "clear_v5"),
                     ("SIM_0002_B", "fl_v5")], "distinct")
    same = race([("SIM_0003_SAME", "clear_v5"),
                 ("SIM_0003_SAME", "fl_v5")], "same")
    idx = json.loads((root / "exp" / "session_index.json").read_text())
    session = IntegratedSession(root / "exp", root / "store")
    return {
        "mode": "contention", "label": label, "size": [2000, 1333],
        "distinct_shots": distinct, "same_shot_race": same,
        "exporter_index_ids": sorted(s["shot_id"] for s in idx["shots"]),
        "store_ids": sorted(session.store.index().keys()),
        "tmp_leftovers": tmp_leftovers(root),
        "quarantine_files": quarantine_count(root), "work_dir": str(root),
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    mode = sys.argv[1]
    if mode == "sweep-one":
        print(json.dumps(sweep_one(int(sys.argv[2]), int(sys.argv[3]))))
        return 0
    if mode == "contention-one":
        print(json.dumps(contention_one(*sys.argv[2:6])))
        return 0
    label = sys.argv[2] if len(sys.argv) > 2 else "run"
    fn = {"profile": mode_profile, "sweep": mode_sweep,
          "pipeline": mode_pipeline, "matrix": mode_matrix,
          "soak": mode_soak, "contention": mode_contention}[mode]
    result = fn(label)
    result["env"] = {
        "python": sys.version.split()[0], "numpy": np.__version__,
        "default_chunk_rows": cap.DEFAULT_CHUNK_ROWS,
        "loadavg_end": loadavg(),
        "mem_available_end_mb": round(mem_available_mb(), 1),
    }
    path = OUT / f"results_{label}_{mode}.json"
    path.write_text(json.dumps(result, indent=2))
    print(json.dumps({k: v for k, v in result.items()
                      if k not in ("cycles", "cases", "rows")}, indent=2))
    print(f"WROTE {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
