#!/usr/bin/env python3
"""S5 patch1 evidence harness (staging only): HIGH2 chunk128/256
scratch/RSS at 24MP + MED LCD trash-modal latency at 8/16 MB JPEG.

VM_STAGING_UNMERGED; 0/18 body-verified; REAL CAMERA NO-GO;
isp_sync_gate=0. Synthetic fixtures only; modal JPEGs are a real
capture padded to 8/16 MB with the store manifest sha updated, so
index()/open/confirm full validation passes exactly as in product.
Modes: chunks | lcd_modal. Results: perf_s5/results_s5patch1_<mode>.json
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402

import perf_s1 as p1  # noqa: E402
import perf_s5 as p5  # noqa: E402
import tetra_fast  # noqa: E402
from capture_candidate import render_chunked  # noqa: E402
from integrated import IntegratedSession  # noqa: E402
from tetra_fast import apply_cube_tetrahedral_fast as cube_fast  # noqa: E402

OUT = HERE / "perf_s5"
p1.OUT = OUT
p5.OUT = OUT


def _chunk_child(chunk: int) -> dict:
    """One chunk size in a fresh process: clean RSS/HWM per chunk."""
    src = p1.synthetic_rgb(6000, 4000)
    src.flags.writeable = False
    lut = p1.luts()["clear_v5"]
    out_buf = np.empty_like(src)
    params = p1.LookParams(strength_pct=75)
    rows = []
    for _ in range(3):
        with p1.Sampler() as s:
            t0 = time.perf_counter()
            out = render_chunked(
                src, lut=lut, strength=0.75, params=params,
                apply_cube_fn=cube_fast,
                tone_fn=p1.cp.apply_tone_deltas_u8, chunk_rows=chunk,
                out_buffer=out_buf)
            wall = time.perf_counter() - t0
        rows.append({"wall_s": round(wall, 3),
                     "rss_peak_mb": round(s.peak, 1),
                     "sha256": hashlib.sha256(out.tobytes()).hexdigest()})
    stats = tetra_fast._scratch_stats()  # S5 patch2 idle pool
    scratch_mb = stats["idle_bytes"] / 1e6
    hwm = int(Path("/proc/self/status").read_text()
              .split("VmHWM:")[1].split()[0]) / 1024
    return {"chunk_rows": chunk, "reps": rows,
            "wall_median_s": p1.stats([r["wall_s"] for r in rows])["median"],
            "rss_peak_max_mb": max(r["rss_peak_mb"] for r in rows),
            "vmhwm_mb": round(hwm, 1),
            "scratch_n": stats["idle_n"],
            "scratch_mb": round(scratch_mb, 1),
            "scratch_allocations": stats["allocations"],
            "sha256": rows[0]["sha256"],
            "sha_stable": len({r["sha256"] for r in rows}) == 1}


def mode_chunks() -> dict:
    results = {}
    for chunk in (32, 128, 256):
        proc = subprocess.run(
            [sys.executable, str(HERE / "perf_s5_patch1.py"),
             "chunk_child", str(chunk)],
            capture_output=True, text=True, check=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        results[str(chunk)] = json.loads(proc.stdout.strip().splitlines()[-1])
        print(json.dumps(results[str(chunk)]), flush=True)
    return {"mode": "chunks", "size": [6000, 4000], "look": "clear_v5",
            "strength_pct": 75, "tile_pixels_cap": tetra_fast._TILE_PIXELS,
            "chunks": results,
            "all_sha_equal": len({r["sha256"]
                                  for r in results.values()}) == 1,
            "loadavg_end": p1.loadavg()}


def _pad_session(root: Path, mb: int):
    session = IntegratedSession(root / "exp", root / "store")
    arr = p1.synthetic_rgb(640, 426, seed=11)
    arr.flags.writeable = False
    p5.capture(session, arr, "SIM_0001_LCD", "clear_v5", 75, cube_fast)
    for p in (root / "store/captures/SIM_0001_LCD/image.jpg",
              root / "exp/captures/SIM_0001_LCD.jpg"):
        with open(p, "ab") as f:
            f.write(b"\0" * (mb * 1024 * 1024 - p.stat().st_size))
    mp = root / "store/captures/SIM_0001_LCD/manifest.json"
    m = json.loads(mp.read_text())
    m["sha256"] = hashlib.sha256(
        (root / "store/captures/SIM_0001_LCD/image.jpg")
        .read_bytes()).hexdigest()
    mp.write_text(json.dumps(m))
    session.playback.refresh()
    return session


def mode_lcd_modal() -> dict:
    out = {}
    for mb in (8, 16):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            session = _pad_session(root, mb)
            pb = session.playback
            t0 = time.perf_counter()
            assert pb.key_trash() == "pb_open_trash"
            open_ms = (time.perf_counter() - t0) * 1000
            renders, contexts, cancels = [], [], []
            for _ in range(50):
                t0 = time.perf_counter(); pb.render()
                renders.append((time.perf_counter() - t0) * 1000)
                t0 = time.perf_counter(); pb._context()
                contexts.append((time.perf_counter() - t0) * 1000)
            for _ in range(20):
                if not pb.modal:
                    pb.key_trash()
                pb.render()
                x, y = pb.region_center("trash_cancel")
                t0 = time.perf_counter()
                assert pb.tap(x, y) == "trash_cancel"
                cancels.append((time.perf_counter() - t0) * 1000)
            # ABA gate at this size: swap exporter bytes same-size,
            # restore mtime; render must banner, confirm must refuse.
            pb.key_trash()
            exp_jpg = root / "exp/captures/SIM_0001_LCD.jpg"
            st = exp_jpg.stat()
            data = exp_jpg.read_bytes()
            exp_jpg.write_bytes(b"\x5a" * len(data))
            os.utime(exp_jpg, ns=(st.st_atime_ns, st.st_mtime_ns))
            pb.render()
            banner = pb.banner
            t0 = time.perf_counter()
            refused = pb.key_trash() == ""
            confirm_refuse_ms = (time.perf_counter() - t0) * 1000
            intact = exp_jpg.exists() and (
                root / "store/captures/SIM_0001_LCD/image.jpg").exists()
            out[str(mb)] = {
                "jpeg_mb": mb,
                "open_full_hash_ms": round(open_ms, 2),
                "render_ms": p1.stats(renders),
                "context_ms": p1.stats(contexts),
                "cancel_tap_ms": p1.stats(cancels),
                "aba_banner": banner,
                "aba_first_confirm_refused": refused,
                "aba_confirm_refuse_ms": round(confirm_refuse_ms, 2),
                "aba_shot_intact": intact}
            print(json.dumps({str(mb): out[str(mb)]}), flush=True)
    return {"mode": "lcd_modal", "sizes": out, "loadavg_end": p1.loadavg()}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    mode = sys.argv[1]
    if mode == "chunk_child":
        print(json.dumps(_chunk_child(int(sys.argv[2]))))
        return 0
    result = {"chunks": mode_chunks, "lcd_modal": mode_lcd_modal}[mode]()
    path = OUT / f"results_s5patch1_{mode}.json"
    path.write_text(json.dumps(result, indent=2))
    print(f"WROTE {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
