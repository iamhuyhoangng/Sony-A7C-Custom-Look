#!/usr/bin/env python3
"""S8-B event soak: 2000 shots + 5000 LCD/touch + mixed faults.

VM staging, synthetic only. Locks: 0/18 body-verified ILCE-7C
FW 2.03; REAL CAMERA NO-GO; isp_sync_gate=0; colour freeze (the
33^3 LUTs here are synthetic soak LUTs, NOT frozen colour).
NOT part of run_tests.sh (long); run explicitly:

  python3 tests/test_event_soak_2000.py            # full soak
  python3 tests/test_event_soak_2000.py --perf24   # 24MP + LCD1000
  A7C_SOAK_TOTAL=60 A7C_SOAK_BIG=2 A7C_SOAK_LCD=200 \
      python3 tests/test_event_soak_2000.py        # scaled self-check

Work dir: $A7C_SOAK_WORK or ~/workspace/.a7c_s8b_soak/<pid>
(/tmp is too small for 25x24MP x2 stores on this VM); removed on
success unless A7C_SOAK_KEEP=1. Footgun guard (Critic LOW): a
pre-existing non-empty $A7C_SOAK_WORK without our marker file
(.a7c_soak_work) is REFUSED, never rmtree'd; cleanup only ever
removes a marked soak work dir. Result JSON: $A7C_SOAK_OUT or
stdout only. Assertions: 0 lost bytes (final full SHA-256 verify
of every live exporter+store JPEG), 0 false-success, 0
protect-delete, 0 tmp leftover outside quarantine, peak RSS
hard <=512 MB (target <=480 MB recorded), VmHWM recorded.
Checkpoint prescan/index/recover latency at 500/1000/1500/2000
captured shots. Faults (EACCES transient on the main session;
ENOSPC/SIGKILL/2-subprocess contention on side sessions so main
counts stay exact) are interleaved at checkpoints.
"""
import errno
import hashlib
import json
import os
import shutil
import signal
import statistics
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageCms, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import capture_candidate as cap  # noqa: E402
from capture_candidate import SafeExporter  # noqa: E402
from integrated import IntegratedSession  # noqa: E402

TOTAL = int(os.environ.get("A7C_SOAK_TOTAL", "2000"))
BIG = int(os.environ.get("A7C_SOAK_BIG", "25"))
LCD_N = int(os.environ.get("A7C_SOAK_LCD", "5000"))
LOOKS = [("stock", 0.0), ("clear_v5", 0.75), ("fl_v5", 1.0)]


def rss_mb():
    for ln in Path("/proc/self/status").read_text().splitlines():
        if ln.startswith("VmRSS:"):
            return int(ln.split()[1]) / 1024.0
    return -1.0


def hwm_mb():
    for ln in Path("/proc/self/status").read_text().splitlines():
        if ln.startswith("VmHWM:"):
            return int(ln.split()[1]) / 1024.0
    return -1.0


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
        self.stop.set()
        self.t.join(timeout=2)
        self.peak = max(self.peak, rss_mb())
        return False


def synth_rgb(w, h, seed=7):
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
        noise = rng.integers(0, 9, size=(y1 - y0, w, 1),
                             dtype=np.uint8)
        arr[y0:y1] = np.clip(block + noise, 0, 255).astype(np.uint8)
    arr[h // 4:h // 2, w // 4:w // 2] = (220, 60, 90)
    arr[h // 2:3 * h // 4, w // 2:3 * w // 4] = (40, 180, 120)
    return arr


def synth_lut(kind):
    """Synthetic 33^3 soak LUT in engine grid order (B,G,R,3)."""
    ax = np.linspace(0, 1, 33, dtype=np.float32)
    b, g, r = np.meshgrid(ax, ax, ax, indexing="ij")
    if kind == "clear_v5":  # warm lift
        out = np.stack([np.clip(0.04 + 0.97 * r + 0.02 * g, 0, 1),
                        np.clip(0.03 + 0.96 * g, 0, 1),
                        np.clip(0.02 + 0.93 * b, 0, 1)], axis=-1)
    else:  # fl_v5: faded, cool shadows
        out = np.stack([np.clip(0.07 + 0.88 * r, 0, 1),
                        np.clip(0.08 + 0.87 * g + 0.02 * b, 0, 1),
                        np.clip(0.10 + 0.85 * b, 0, 1)], axis=-1)
    return np.ascontiguousarray(out, dtype=np.float32)


def exif_bytes(orientation, w, h):
    ex = Image.Exif()
    ex[274] = orientation
    ex[271] = "SONY"
    ex[272] = "ILCE-7C"
    ex[256] = h if orientation >= 5 else w
    ex[257] = w if orientation >= 5 else h
    return ex.tobytes()


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tmp_leftovers(root):
    out = []
    for p in Path(root).rglob("*"):
        rel = p.relative_to(root)
        if "quarantine" in rel.parts or "trash" in rel.parts:
            continue
        if p.is_file() and (".tmp" in p.name
                            or p.name.startswith((".cand", ".a7c"))):
            out.append(str(rel))
    return sorted(out)


def stats(vals):
    s = sorted(vals)
    if not s:
        return {"n": 0}
    return {"n": len(s), "min": round(s[0], 3),
            "median": round(statistics.median(s), 3),
            "p95": round(s[max(0, -(-95 * len(s) // 100) - 1)], 3),
            "max": round(s[-1], 3)}


class Soak:
    def __init__(self, work):
        self.work = Path(work)
        self.false_success = 0
        self.protect_delete = 0
        self.faults = {}
        self.checkpoints = []
        self.lcd_lat_ms = []
        self.big_times = []
        self.std_times = []

    def check(self, cond, label):
        if not cond:
            self.false_success += 1
            raise AssertionError(f"SOAK FAIL: {label}")

    # -- LCD/touch sequences (safe ops; modal only open+cancel) --
    def lcd_sequences(self, session, n, rng, raster=False):
        pb = session.playback
        for k in range(n):
            t0 = time.perf_counter()
            pb.render()
            op = int(rng.integers(0, 6))
            if op == 0:
                pb.tap_region("pb_next")
            elif op == 1:
                pb.tap_region("pb_prev")
            elif op == 2:
                pb.tap_region("pb_toggle_zoom")
                pb.key_back()
            elif op == 3:  # tap image area: no region, no mutation
                pb.tap(int(rng.integers(0, 640)),
                       int(rng.integers(0, 426)))
            elif op == 4:  # drag beyond threshold: swallowed
                x, y = int(rng.integers(50, 500)), 450
                pb.pointer_down(x, y, pointer_id=1)
                pb.pointer_up(x + 60, y, pointer_id=1)
            else:
                pb.key_zoom()
                pb.key_back()
            if pb.modal is not None:
                pb.key_back()
            if raster:
                # Headless 640x480 framebuffer compose + hash,
                # comparable to perf_s7 lcd mode.
                state = pb.render()
                img = Image.new("RGB", (640, 480), (24, 24, 28))
                d = ImageDraw.Draw(img)
                d.rectangle([0, 27, 639, 452],
                            outline=(200, 200, 200))
                for r in state["regions"]:
                    d.rectangle([r.x0, r.y0, r.x1, r.y1],
                                outline=(120, 180, 255))
                d.text((16, 8), f"{state['generation']} "
                                f"{state['shot_id']}",
                       fill=(230, 230, 230))
                hashlib.sha256(img.tobytes()).hexdigest()
            self.lcd_lat_ms.append(
                (time.perf_counter() - t0) * 1000.0)

    # -- faults ---------------------------------------------------
    def fault_eacces(self, session, sid):
        """Transient EACCES on protected meta: delete must refuse."""
        self.check(session._set_protect_both(sid, True),
                   "eacces protect")
        target = str(session.exporter.protected_dir / f"{sid}.json")
        real = os.lstat

        def fake(path, *a, **k):
            if str(path) == target:
                raise PermissionError(errno.EACCES, "injected",
                                      str(path))
            return real(path, *a, **k)

        with mock.patch.object(os, "lstat", fake):
            deleted = session._delete_both(sid)
        if deleted:
            self.protect_delete += 1
        self.check(not deleted, "eacces delete refused")
        self.check(session._set_protect_both(sid, False),
                   "eacces unprotect exit after clear")
        self.faults["eacces_transient"] = "delete False, intact, exit ok"

    def fault_enospc(self):
        outcomes = {}
        for stage in ("encode_done", "meta_write", "index_write",
                      "commit", "index_commit"):
            d = self.work / f"fault_enospc_{stage}"
            e = SafeExporter(d)
            px = np.full((48, 64, 3), 110, np.uint8)

            def hook(s, stage=stage):
                if s == stage:
                    raise OSError(errno.ENOSPC, f"injected {stage}")

            raised = False
            try:
                e.export(pixels_u8=px, shot_id="SIM_000001_F",
                         record={}, fault_hook=hook,
                         _test_only_fault_hook=True)
            except OSError as exc:
                raised = exc.errno == errno.ENOSPC
            self.check(raised, f"enospc {stage} raised (no false ok)")
            e.recover_index()
            rec = e.exported_record("SIM_000001_F")
            if rec is not None:  # committed before fault: must be valid
                _r, jpg, _m = e.validate_exported("SIM_000001_F")
                self.check(jpg.is_file(), f"enospc {stage} valid shot")
                outcomes[stage] = "committed-valid"
            else:  # absent: same id must retry cleanly
                e.export(pixels_u8=px, shot_id="SIM_000001_F",
                         record={})
                outcomes[stage] = "absent-retry-ok"
            self.check(not tmp_leftovers(d), f"enospc {stage} tmp")
        self.faults["enospc_stages"] = outcomes

    def fault_sigkill(self):
        outcomes = {}
        for stage in ("encode_done", "index_write"):
            d = self.work / f"fault_kill_{stage}"
            d.mkdir(parents=True, exist_ok=True)
            ready = d / "ready"
            worker = (
                "import sys, time\n"
                "sys.path.insert(0, sys.argv[1])\n"
                "import numpy as np\n"
                "from capture_candidate import SafeExporter\n"
                "px = np.full((600, 800, 3), 90, np.uint8)\n"
                "e = SafeExporter(sys.argv[2])\n"
                "def hook(s):\n"
                "    if s == sys.argv[3]:\n"
                "        open(sys.argv[4], 'w').write('x')\n"
                "        time.sleep(60)\n"
                "e.export(pixels_u8=px, shot_id='SIM_000001_K',\n"
                "         record={}, fault_hook=hook,\n"
                "         _test_only_fault_hook=True)\n")
            proc = subprocess.Popen(
                [sys.executable, "-c", worker, str(ROOT), str(d),
                 stage, str(ready)],
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            for _ in range(600):
                if ready.exists() or proc.poll() is not None:
                    break
                time.sleep(0.05)
            self.check(ready.exists(), f"kill {stage} reached stage")
            proc.send_signal(signal.SIGKILL)
            proc.wait(timeout=30)
            e = SafeExporter(d)
            e.recover_index()
            rec = e.exported_record("SIM_000001_K")
            if rec is not None:
                _r, jpg, _m = e.validate_exported("SIM_000001_K")
                self.check(jpg.is_file(), f"kill {stage} valid")
                outcomes[stage] = "committed-valid"
            else:
                px = np.full((48, 64, 3), 90, np.uint8)
                e.export(pixels_u8=px, shot_id="SIM_000001_K",
                         record={})
                outcomes[stage] = "absent-retry-ok"
            self.check(not tmp_leftovers(d), f"kill {stage} tmp")
        self.faults["sigkill_stages"] = outcomes

    def fault_contention(self):
        d = self.work / "fault_contention"
        worker = (
            "import sys;sys.path.insert(0,sys.argv[1]);"
            "import numpy as np;"
            "from integrated import IntegratedSession;"
            "from pathlib import Path;"
            "s=IntegratedSession(Path(sys.argv[2])/'exp',"
            "Path(sys.argv[2])/'store',lock_timeout_s=60);"
            "px=np.full((48,64,3),int(sys.argv[3])*40+30,np.uint8);"
            "[s.capture(source_rgb=px,"
            "shot_id=f\"SIM_{int(sys.argv[3])*100+i:06d}_C\","
            "display_name='x.jpg',record={'look_id':'stock'},"
            "lut=None,strength=0.0,params=None) for i in range(10)];"
            "print('ok')")
        procs = [subprocess.Popen(
            [sys.executable, "-c", worker, str(ROOT), str(d), str(w)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            for w in (1, 2)]
        for p in procs:
            out, err = p.communicate(timeout=600)
            self.check(p.returncode == 0 and "ok" in out,
                       f"contention worker: {err[-400:]}")
        s = IntegratedSession(d / "exp", d / "store")
        idx = s.store.index()
        self.check(len(idx) == 20, f"contention 20 shots, got {len(idx)}")
        for sid, m in idx.items():
            jpg = d / "store" / "captures" / sid / "image.jpg"
            self.check(sha_file(jpg) == m["sha256"],
                       f"contention hash {sid}")
        self.check(not tmp_leftovers(d), "contention tmp")
        self.faults["subprocess_contention"] = \
            "2 workers x10 integrated, 20/20 hashes ok"

    # -- checkpoint ------------------------------------------------
    def checkpoint(self, session, captured, expected):
        exp_dir = session.exporter.output_dir
        raw = (exp_dir / "session_index.json").read_bytes()
        t0 = time.perf_counter()
        prescan_ok = cap._prescan_index(raw)
        prescan_ms = (time.perf_counter() - t0) * 1000
        t0 = time.perf_counter()
        idx = session.store.index()
        index_ms = (time.perf_counter() - t0) * 1000
        t0 = time.perf_counter()
        rep = session.exporter.recover_index()
        recover_exp_ms = (time.perf_counter() - t0) * 1000
        t0 = time.perf_counter()
        session.store.recover()
        recover_store_ms = (time.perf_counter() - t0) * 1000
        live = {sid for sid, v in expected.items() if not v["deleted"]}
        self.check(prescan_ok, f"checkpoint {captured} prescan")
        self.check(set(idx) == live,
                   f"checkpoint {captured} index {len(idx)} vs {len(live)}")
        row = {"captured": captured, "live": len(live),
               "index_bytes": len(raw),
               "prescan_ms": round(prescan_ms, 2),
               "index_ms": round(index_ms, 2),
               "recover_exporter_ms": round(recover_exp_ms, 2),
               "recover_store_ms": round(recover_store_ms, 2),
               "rss_mb": round(rss_mb(), 1),
               "vmhwm_mb": round(hwm_mb(), 1),
               "scan_errors": rep.get("scan_errors", []),
               "stat_errors": rep.get("stat_errors", [])}
        self.checkpoints.append(row)
        print(f"CHECKPOINT {json.dumps(row)}", flush=True)
        return row

    def run(self):
        work = self.work
        work.mkdir(parents=True, exist_ok=True)
        free_gb = shutil.disk_usage(work).free / 1e9
        self.check(free_gb > 2, f"disk free {free_gb:.1f}GB")
        session = IntegratedSession(work / "exp", work / "store")
        luts = {"clear_v5": synth_lut("clear_v5"),
                "fl_v5": synth_lut("fl_v5")}
        icc = ImageCms.ImageCmsProfile(
            ImageCms.createProfile("sRGB")).tobytes()
        big_src = synth_rgb(6000, 4000, seed=7)
        std_srcs = [synth_rgb(w, h, seed=11 + i) for i, (w, h) in
                    enumerate([(96, 64), (64, 96), (80, 80),
                               (120, 80)])]
        expected = {}
        rng = np.random.default_rng(20261224)
        every_big = max(1, TOTAL // max(1, BIG))
        cps = sorted({TOTAL // 4, TOTAL // 2, 3 * TOTAL // 4, TOTAL})
        lcd_per_cp = LCD_N // len(cps)
        modal_deletes = 0
        t_start = time.perf_counter()
        with Sampler() as sampler:
            big_done = 0
            for i in range(TOTAL):
                is_big = BIG and big_done < BIG and \
                    (i % every_big == every_big - 1
                     or TOTAL - i == BIG - big_done)
                look, strength = LOOKS[i % 3]
                orient = i % 8 + 1
                sid = f"SIM_{i:06d}_{look[0].upper()}"
                if is_big:
                    src, w, h = big_src, 6000, 4000
                    big_done += 1
                else:
                    src = std_srcs[i % len(std_srcs)]
                    h, w = src.shape[0], src.shape[1]
                t0 = time.perf_counter()
                out = session.capture(
                    source_rgb=src, shot_id=sid,
                    display_name=f"IMG_{i:04d}.JPG",
                    record={"look_id": look, "orientation": orient,
                            "soak": "s8b_synthetic"},
                    lut=luts.get(look), strength=strength,
                    params={"contrast": 5} if i % 5 == 0 else None,
                    exif_bytes=exif_bytes(orient, w, h),
                    icc_bytes=icc)
                dt = time.perf_counter() - t0
                (self.big_times if is_big
                 else self.std_times).append(dt)
                expected[sid] = {"sha": out["export"].jpeg_sha256,
                                 "deleted": False, "big": bool(is_big),
                                 "look": look, "orientation": orient}
                # protect/unprotect/delete-2step on a rotating subset
                if not is_big and i % 10 == 5:
                    self.check(session._set_protect_both(sid, True),
                               f"protect {sid}")
                    if session._delete_both(sid):
                        self.protect_delete += 1
                    self.check(sid in session.store.index(),
                               f"protected kept {sid}")
                    self.check(session._set_protect_both(sid, False),
                               f"unprotect {sid}")
                    if i % 20 == 5:  # delete: modal 2-step sampled
                        if modal_deletes < 10:
                            pb = session.playback
                            pb.refresh()
                            pb._index = pb._shot_ids.index(sid)
                            self.check(pb.key_trash() == "pb_open_trash",
                                       f"modal open {sid}")
                            pb.key_trash()  # confirm (2nd step)
                            modal_deletes += 1
                        else:
                            self.check(session._delete_both(sid),
                                       f"delete {sid}")
                        expected[sid]["deleted"] = True
                        self.check(sid not in session.store.index(),
                                   f"deleted gone {sid}")
                if (i + 1) in cps:
                    self.checkpoint(session, i + 1, expected)
                    self.lcd_sequences(session, lcd_per_cp, rng)
                    if i + 1 == cps[0]:
                        live_sid = next(s for s, v in expected.items()
                                        if not v["deleted"]
                                        and not v["big"])
                        self.fault_eacces(session, live_sid)
                    elif i + 1 == cps[1]:
                        self.fault_enospc()
                    elif i + 1 == cps[2]:
                        self.fault_sigkill()
                    elif i + 1 == TOTAL:
                        self.fault_contention()
            # final full byte verification of every live shot
            live = {s: v for s, v in expected.items()
                    if not v["deleted"]}
            lost = 0
            for sid, v in live.items():
                exp_jpg = work / "exp" / "captures" / f"{sid}.jpg"
                if not exp_jpg.is_file():
                    exp_jpg = work / "exp" / "protected" / f"{sid}.jpg"
                store_jpg = work / "store" / "captures" / sid \
                    / "image.jpg"
                if not (exp_jpg.is_file() and store_jpg.is_file()
                        and sha_file(exp_jpg) == v["sha"]
                        and sha_file(store_jpg) == v["sha"]):
                    lost += 1
            deleted = {s: v for s, v in expected.items() if v["deleted"]}
            for sid, v in deleted.items():
                trash_jpg = work / "store" / "trash" / sid / "image.jpg"
                self.check(trash_jpg.is_file()
                           and sha_file(trash_jpg) == v["sha"],
                           f"deleted bytes in trash {sid}")
            leftovers = tmp_leftovers(work / "exp") + \
                tmp_leftovers(work / "store")
        result = {
            "soak": "s8b_event_soak", "total_captured": TOTAL,
            "big_24mp": big_done, "standard": TOTAL - big_done,
            "live": len(live), "deleted_2step": len(deleted),
            "modal_deletes": modal_deletes,
            "looks": {look: sum(1 for v in expected.values()
                                if v["look"] == look)
                      for look, _ in LOOKS},
            "orientations": {str(o): sum(
                1 for v in expected.values()
                if v["orientation"] == o) for o in range(1, 9)},
            "lcd_sequences": len(self.lcd_lat_ms),
            "lcd_latency_ms": stats(self.lcd_lat_ms),
            "std_capture_s": stats(self.std_times),
            "big24mp_capture_s": stats(self.big_times),
            "checkpoints": self.checkpoints,
            "faults": self.faults,
            "lost_bytes_shots": lost,
            "false_success": self.false_success,
            "protect_delete": self.protect_delete,
            "tmp_leftovers": leftovers,
            "peak_rss_mb": round(sampler.peak, 1),
            "vmhwm_mb": round(hwm_mb(), 1),
            "rss_target_480_met": sampler.peak <= 480,
            "rss_hard_512_met": sampler.peak <= 512,
            "wall_s": round(time.perf_counter() - t_start, 1),
            "loadavg_end": [round(x, 2) for x in os.getloadavg()],
            "locks": "0/18 body-verified; REAL CAMERA NO-GO; "
                     "isp_sync_gate=0; synthetic LUTs only",
        }
        self.check(lost == 0, f"lost {lost}")
        self.check(self.protect_delete == 0, "protect-delete")
        self.check(not leftovers, f"tmp leftovers {leftovers}")
        self.check(sampler.peak <= 512,
                   f"peak RSS {sampler.peak:.1f} > 512 hard")
        self.check(len(self.lcd_lat_ms) >= LCD_N - len(cps),
                   "lcd count")
        return result


def perf24(work):
    """24MP median/RSS/VmHWM (n=5, clear75 synthetic LUT) + LCD1000."""
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    session = IntegratedSession(work / "exp", work / "store")
    lut = synth_lut("clear_v5")
    warm = synth_rgb(640, 426, seed=3)
    session.capture(source_rgb=warm, shot_id="SIM_000000_W",
                    display_name="w.jpg", record={"look_id": "clear_v5"},
                    lut=lut, strength=0.75, params=None)
    src = synth_rgb(6000, 4000, seed=7)
    times, shas = [], []
    with Sampler() as sampler:
        for i in range(5):
            t0 = time.perf_counter()
            out = session.capture(
                source_rgb=src, shot_id=f"SIM_{i + 1:06d}_P",
                display_name="p.jpg", record={"look_id": "clear_v5"},
                lut=lut, strength=0.75, params=None,
                exif_bytes=exif_bytes(1, 6000, 4000))
            times.append(time.perf_counter() - t0)
            shas.append(out["export"].jpeg_sha256)
    soak = Soak(work)
    rng = np.random.default_rng(7)
    before = {sid: sha_file(work / "exp" / "captures" / f"{sid}.jpg")
              for sid in session.store.index()}
    soak.lcd_sequences(session, 1000, rng, raster=True)
    after = {sid: sha_file(work / "exp" / "captures" / f"{sid}.jpg")
             for sid in session.store.index()}
    return {"perf24": "s8b", "n": 5, "size": [6000, 4000],
            "look": "clear_v5 synthetic LUT strength 0.75",
            "capture_s": stats(times),
            "jpeg_sha_stable": len(set(shas)) == 1,
            "peak_rss_mb": round(sampler.peak, 1),
            "vmhwm_mb": round(hwm_mb(), 1),
            "lcd1000_latency_ms": stats(soak.lcd_lat_ms),
            "lcd_jpeg_hash_unchanged": before == after,
            "loadavg_end": [round(x, 2) for x in os.getloadavg()],
            "locks": "0/18; NO-GO; isp_sync_gate=0; synthetic only"}


SOAK_MARKER = ".a7c_soak_work"


def soak_base(mode):
    """Resolve + guard the soak work dir (never rmtree foreign dirs)."""
    base = Path(os.environ.get(
        "A7C_SOAK_WORK",
        str(Path.home() / "workspace" / ".a7c_s8b_soak"
            / f"{mode}_{os.getpid()}"))).resolve()
    if len(base.parts) < 3 or base in (
            Path.home().resolve(), Path("/").resolve()):
        raise SystemExit(f"A7C_SOAK_WORK refused (too shallow): {base}")
    if base.exists() and any(base.iterdir()) and \
            not (base / SOAK_MARKER).is_file():
        raise SystemExit(
            f"A7C_SOAK_WORK {base} exists, is non-empty and has no "
            f"{SOAK_MARKER} marker; refusing to use/delete a "
            f"directory the soak did not create")
    base.mkdir(parents=True, exist_ok=True)
    (base / SOAK_MARKER).write_text(
        "a7c soak work dir; safe for soak cleanup\n",
        encoding="utf-8")
    return base


def soak_cleanup(base):
    if os.environ.get("A7C_SOAK_KEEP") == "1":
        return
    if (Path(base) / SOAK_MARKER).is_file():
        shutil.rmtree(base, ignore_errors=True)


def main():
    mode = "perf24" if "--perf24" in sys.argv else "soak"
    base = soak_base(mode)
    try:
        result = perf24(base) if mode == "perf24" \
            else Soak(base).run()
    finally:
        soak_cleanup(base)
    text = json.dumps(result, indent=2, ensure_ascii=False)
    print(text)
    out = os.environ.get("A7C_SOAK_OUT")
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(text + "\n", encoding="utf-8")
    print(f"SOAK_{mode.upper()} PASS")
    return 0


class TestEventSoak2000(unittest.TestCase):
    def test_soak(self):
        # Full by default; scale via A7C_SOAK_* for a quick check.
        base = soak_base("unittest")
        try:
            result = Soak(base).run()
        finally:
            soak_cleanup(base)
        self.assertEqual(result["lost_bytes_shots"], 0)
        self.assertEqual(result["false_success"], 0)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    if "--perf24" in sys.argv or "--soak" in sys.argv:
        raise SystemExit(main())
    unittest.main(verbosity=2)
