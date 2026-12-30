#!/usr/bin/env python3
"""S5 patch2 evidence harness (staging only).

Modes: widths | modal_symlink | threads
- widths: chunk32 direct tetra_fast calls at width 6000/6720/7008
  (remainder tiles 0/23040/32256 px) -- scratch allocations after
  warm-up must be 0 per repeated call, idle stays at the 192000 cap;
  plus ~24MP render_chunked at 6720/7008 chunk32 (wall/RSS/SHA).
- modal_symlink: 8/16 MB exporter JPEG behind a symlink; modal
  render/context/cancel latency (stat target identity, no hash) and
  target-swap banner + first-confirm refusal (bounded target hash).
- threads: 8 threads x 3 calls at width 6720; one idle scratch set
  retained afterwards, outputs identical.

VM_STAGING_UNMERGED; 0/18 body-verified; REAL CAMERA NO-GO;
isp_sync_gate=0. Synthetic fixtures only.
Results: perf_s5/results_s5patch2_<mode>.json
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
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


def _rss():
    s = Path("/proc/self/status").read_text()
    return {k.lower() + "_mb": round(
        int(s.split(k + ":")[1].split()[0]) / 1024, 1)
        for k in ("VmRSS", "VmHWM")}


def _width_child(width: int) -> dict:
    lut = p1.luts()["clear_v5"]
    x = np.random.default_rng(width).random((32, width, 3),
                                            dtype=np.float32)
    cube_fast(x, lut, strength=0.75)  # warm to cap
    allocs0 = tetra_fast._scratch_stats()["allocations"]
    rows = []
    for _ in range(5):
        with p1.Sampler() as s:
            t0 = time.perf_counter()
            out = cube_fast(x, lut, strength=0.75)
            wall = time.perf_counter() - t0
        rows.append({"wall_s": round(wall, 4),
                     "rss_peak_mb": round(s.peak, 1),
                     "sha256": hashlib.sha256(
                         out.tobytes()).hexdigest()})
    stats = tetra_fast._scratch_stats()
    return {"width": width, "chunk_rows": 32,
            "call_pixels": 32 * width,
            "remainder_pixels": (32 * width) % tetra_fast._TILE_PIXELS,
            "reps": rows,
            "wall_median_s": p1.stats([r["wall_s"] for r in rows])["median"],
            "allocations_after_warm_5_calls":
                stats["allocations"] - allocs0,
            "idle_n": stats["idle_n"],
            "idle_mb": round(stats["idle_bytes"] / 1e6, 1),
            "sha_stable": len({r["sha256"] for r in rows}) == 1,
            **_rss()}


def _render_child(width: int, height: int) -> dict:
    src = p1.synthetic_rgb(width, height)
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
                tone_fn=p1.cp.apply_tone_deltas_u8, chunk_rows=32,
                out_buffer=out_buf)
            wall = time.perf_counter() - t0
        rows.append({"wall_s": round(wall, 3),
                     "rss_peak_mb": round(s.peak, 1),
                     "sha256": hashlib.sha256(out.tobytes()).hexdigest()})
    stats = tetra_fast._scratch_stats()
    return {"width": width, "height": height, "chunk_rows": 32,
            "reps": rows,
            "wall_median_s": p1.stats([r["wall_s"] for r in rows])["median"],
            "rss_peak_max_mb": max(r["rss_peak_mb"] for r in rows),
            "idle_n": stats["idle_n"],
            "idle_mb": round(stats["idle_bytes"] / 1e6, 1),
            "allocations_total": stats["allocations"],
            "sha_stable": len({r["sha256"] for r in rows}) == 1,
            **_rss()}


def _child(args):
    proc = subprocess.run(
        [sys.executable, str(HERE / "perf_s5_patch2.py"), *args],
        capture_output=True, text=True, check=True,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    return json.loads(proc.stdout.strip().splitlines()[-1])


def mode_widths() -> dict:
    direct = {str(w): _child(["width_child", str(w)])
              for w in (6000, 6720, 7008)}
    for v in direct.values():
        print(json.dumps(v), flush=True)
    renders = {}
    for w, h in ((6720, 3571), (7008, 3429)):
        renders[str(w)] = _child(["render_child", str(w), str(h)])
        print(json.dumps(renders[str(w)]), flush=True)
    return {"mode": "widths", "direct_chunk32": direct,
            "render_24mp_chunk32": renders,
            "no_remainder_realloc": all(
                v["allocations_after_warm_5_calls"] == 0
                for v in direct.values()),
            "loadavg_end": p1.loadavg()}


def _pad_symlink_session(root: Path, mb: int):
    session = IntegratedSession(root / "exp", root / "store")
    arr = p1.synthetic_rgb(640, 426, seed=11)
    arr.flags.writeable = False
    p5.capture(session, arr, "SIM_0001_LCD", "clear_v5", 75, cube_fast)
    store_jpg = root / "store/captures/SIM_0001_LCD/image.jpg"
    with open(store_jpg, "ab") as f:
        f.write(b"\0" * (mb * 1024 * 1024 - store_jpg.stat().st_size))
    mp = root / "store/captures/SIM_0001_LCD/manifest.json"
    m = json.loads(mp.read_text())
    m["sha256"] = hashlib.sha256(store_jpg.read_bytes()).hexdigest()
    mp.write_text(json.dumps(m))
    # Exporter JPEG becomes a symlink to a padded target file.
    exp_jpg = root / "exp/captures/SIM_0001_LCD.jpg"
    target = root / "exporter_target.jpg"
    target.write_bytes(exp_jpg.read_bytes())
    with open(target, "ab") as f:
        f.write(b"\0" * (mb * 1024 * 1024 - target.stat().st_size))
    exp_jpg.unlink()
    exp_jpg.symlink_to(target)
    session.playback.refresh()
    return session, exp_jpg, target


def mode_modal_symlink() -> dict:
    out = {}
    for mb in (8, 16):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            session, exp_jpg, target = _pad_symlink_session(root, mb)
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
            # Target swap behind unchanged link, mtime restored.
            pb.key_trash()
            st = target.stat()
            target.write_bytes(b"\x5a" * st.st_size)
            os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns))
            pb.render()
            banner = pb.banner
            t0 = time.perf_counter()
            refused = pb.key_trash() == ""
            confirm_ms = (time.perf_counter() - t0) * 1000
            intact = exp_jpg.is_symlink() and target.exists() and (
                root / "store/captures/SIM_0001_LCD/image.jpg").exists()
            out[str(mb)] = {
                "jpeg_mb": mb, "open_full_hash_ms": round(open_ms, 2),
                "render_ms": p1.stats(renders),
                "context_ms": p1.stats(contexts),
                "cancel_tap_ms": p1.stats(cancels),
                "target_swap_banner": banner,
                "target_swap_first_confirm_refused": refused,
                "confirm_refuse_ms": round(confirm_ms, 2),
                "shot_intact": intact}
            print(json.dumps({str(mb): out[str(mb)]}), flush=True)
    return {"mode": "modal_symlink", "sizes": out,
            "loadavg_end": p1.loadavg()}


def mode_threads() -> dict:
    lut = p1.luts()["clear_v5"]
    x = np.random.default_rng(6720).random((32, 6720, 3),
                                            dtype=np.float32)
    expected = hashlib.sha256(
        cube_fast(x, lut, strength=0.75).tobytes()).hexdigest()
    allocs0 = tetra_fast._scratch_stats()["allocations"]
    shas, errors = [], []

    def worker():
        try:
            for _ in range(3):
                out = cube_fast(x, lut, strength=0.75)
                shas.append(hashlib.sha256(out.tobytes()).hexdigest())
        except Exception as e:  # noqa: BLE001
            errors.append(repr(e))

    with p1.Sampler() as s:
        t0 = time.perf_counter()
        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        wall = time.perf_counter() - t0
    stats = tetra_fast._scratch_stats()
    result = {"mode": "threads", "threads": 8, "calls_per_thread": 3,
              "width": 6720, "wall_s": round(wall, 3),
              "rss_peak_mb": round(s.peak, 1),
              "errors": errors,
              "all_sha_equal_expected":
                  len(shas) == 24 and set(shas) == {expected},
              "allocations_during": stats["allocations"] - allocs0,
              "idle_sets_retained": 1 if stats["idle_n"] else 0,
              "idle_n": stats["idle_n"],
              "idle_mb": round(stats["idle_bytes"] / 1e6, 1),
              **_rss(), "loadavg_end": p1.loadavg()}
    print(json.dumps(result), flush=True)
    return result


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    mode = sys.argv[1]
    if mode == "width_child":
        print(json.dumps(_width_child(int(sys.argv[2]))))
        return 0
    if mode == "render_child":
        print(json.dumps(_render_child(int(sys.argv[2]),
                                       int(sys.argv[3]))))
        return 0
    result = {"widths": mode_widths,
              "modal_symlink": mode_modal_symlink,
              "threads": mode_threads}[mode]()
    path = OUT / f"results_s5patch2_{mode}.json"
    path.write_text(json.dumps(result, indent=2))
    print(f"WROTE {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
