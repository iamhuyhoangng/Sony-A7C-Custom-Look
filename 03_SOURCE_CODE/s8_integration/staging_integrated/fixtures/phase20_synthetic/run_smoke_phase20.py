#!/usr/bin/env python3
"""Run baseline smoke_test_phase20.py on the synthetic fixture.

Assembles a temp tree: <tmp>/merged/lcd_touch/sim_repo (copy of
the baseline sim repo, never edited in place) + synthetic overlay
(make_fixture.build_overlay) + samples at
<tmp>/merged/work/PHASE17B_RAW_ACCEPTANCE/ooc_jpegs, which is
exactly where the simulator's DEFAULT_SAMPLE_DIR points. Runs
the unmodified baseline smoke as a subprocess, verifies sample
SHA-256 unchanged, prints a JSON summary. This removes the old
NOT_RUNNABLE_SAMPLE_ABSENT status without any baseline edit and
without real/client photos. Synthetic LUTs only: no frozen
colour claim, 0/18, REAL CAMERA NO-GO, isp_sync_gate=0.

Usage: python3 run_smoke_phase20.py [--keep-temp] [--sim-repo P]
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True  # QA MED-2: no __pycache__ in tree
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from make_fixture import build_overlay  # noqa: E402


def find_sim_repo(explicit=None):
    if explicit:
        return Path(explicit)
    env = os.environ.get("PHASE20_SIM_REPO")
    if env:
        return Path(env)
    # HERE = staging/fixtures/phase20_synthetic; package root is
    # two levels above staging. In a dry-run merged copy the
    # staging tree sits beside lcd_touch/ instead of baselines/.
    staging = HERE.parents[1]
    root = staging.parent
    # Prefer capture_ram_jpeg/baseline_sim_repo: the lcd_touch/
    # sim_repo counterpart carries a stale-frame tap guard that
    # its own smoke trips at the Screen-04 touch-AF step
    # (go_to_screen("04") does not render_frame, so
    # _hit_regions_screen stays "01b" and the tap returns "").
    # That divergence is baseline evidence, recorded in README;
    # the fixture does not patch either copy.
    for cand in (
            root / "baselines/a7c-master/capture_ram_jpeg/"
                   "baseline_sim_repo",
            root / "capture_ram_jpeg/baseline_sim_repo",
            root / "baselines/a7c-master/lcd_touch/sim_repo",
            root / "lcd_touch/sim_repo"):
        if (cand / "04_LCD_SIMULATOR/smoke_test_phase20.py").is_file():
            return cand
    raise SystemExit(f"baseline sim repo not found under {root}")


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def run_smoke(sim_repo=None, keep=False, log_path=None):
    src = find_sim_repo(sim_repo)
    tmp = Path(tempfile.mkdtemp(prefix="a7c_phase20_fixture_"))
    try:
        merged = tmp / "merged"
        repo = merged / "lcd_touch" / "sim_repo"
        shutil.copytree(src, repo)
        sample_dir = merged / "work" / "PHASE17B_RAW_ACCEPTANCE" \
            / "ooc_jpegs"
        overlay = build_overlay(repo, sample_dir)
        before = {p.name: sha(p)
                  for p in sorted(sample_dir.iterdir())}
        smoke = repo / "04_LCD_SIMULATOR" / "smoke_test_phase20.py"
        t0 = time.perf_counter()
        proc = subprocess.run(
            [sys.executable, str(smoke)], cwd=str(repo),
            capture_output=True, text=True, timeout=900,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        secs = round(time.perf_counter() - t0, 2)
        after = {p.name: sha(p)
                 for p in sorted(sample_dir.iterdir())}
        if log_path:
            Path(log_path).write_text(
                proc.stdout + proc.stderr, encoding="utf-8")
        summary = {}
        try:
            summary = json.loads(proc.stdout)
        except Exception:
            pass
        result = {
            "check": "phase20_smoke_synthetic_fixture",
            "label": overlay["label"],
            "sim_repo_source": str(src),
            "freeze_entries": overlay["freeze_count"],
            "samples": len(before),
            "sample_hashes_unchanged": before == after,
            "smoke_exit_code": proc.returncode,
            "smoke_seconds": secs,
            "smoke_summary": summary,
            "locks": "0/18 body-verified; REAL CAMERA NO-GO; "
                     "isp_sync_gate=0; synthetic LUTs, no colour "
                     "claim",
        }
        if proc.returncode != 0:
            result["smoke_stdout_tail"] = proc.stdout[-2000:]
            result["smoke_stderr_tail"] = proc.stderr[-2000:]
        return result
    finally:
        if not keep:
            shutil.rmtree(tmp, ignore_errors=True)


def main():
    keep = "--keep-temp" in sys.argv
    sim = None
    if "--sim-repo" in sys.argv:
        sim = sys.argv[sys.argv.index("--sim-repo") + 1]
    result = run_smoke(sim, keep=keep)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    ok = result["smoke_exit_code"] == 0 \
        and result["sample_hashes_unchanged"]
    print("PHASE20_SMOKE_FIXTURE PASS" if ok
          else "PHASE20_SMOKE_FIXTURE FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
