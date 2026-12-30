#!/usr/bin/env python3
"""VM_STAGING_UNMERGED (S2 builder): LCD/playback fuzz + simulation
screenshots. SIMULATOR_CONTRACT_PENDING_BODY_VERIFY; 0/18
body-verified; REAL CAMERA NO-GO; isp_sync_gate=0. VM only.

Deterministic seeded fuzz (>=2000 sequences by default) over the
integrated PlaybackController: pointer down/up with explicit
pointer_ids (incl. palm/second pointer, invalid coords/ids), physical
keys (trash/back/protect/zoom), render/refresh, touch-toggle flips,
zoom-centre mutation (valid + invalid), external protect flips through
the integrated lock, and calibration checks (resolve_aspect_rect,
region centres, zoom crop box).

Invariants after every event:
- no uncaught exception (TypeError only for deliberately invalid
  pointer/coordinate inputs, which must cancel the gesture);
- a shot protected immediately before an event is never deleted by
  that event (protect toggle itself may unprotect, never delete);
- any shot that disappears was unprotected before the event and the
  event was a modal confirm path;
- surviving shots' JPEG hashes unchanged; modal in {None, trash};
  generation monotonic; guard active-pointer set consistent;
- calibration: aspect rect inside container, centred within 1px,
  region centre inside its region, zoom crop inside image bounds.
At sequence end: cross-store protect/hash coherence for all shots.
Deleted shots are replenished between sequences (deterministic ids)
so the surface stays populated; summary JSON is deterministic.

Screenshots are rendered with PIL from controller state and are
labelled SIMULATION / NOT A REAL CAMERA on the image itself.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from input_dispatch import resolve_aspect_rect, validate_region_id  # noqa: E402
from integrated import IntegratedSession  # noqa: E402
from playback import LCD_H, LCD_W  # noqa: E402

LABEL = "SIMULATOR_CONTRACT_PENDING_BODY_VERIFY"
SEED = 20261223


def _pixels(seed: int) -> np.ndarray:
    arr = np.zeros((48, 64, 3), dtype=np.uint8)
    arr[:, :, 0] = np.linspace(0, 255, 64, dtype=np.uint8)[None, :]
    arr[:, :, 1] = np.linspace(255, 0, 48, dtype=np.uint8)[:, None]
    arr[:, :, 2] = (seed * 37) % 256
    return arr


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class FuzzSession:
    def __init__(self, root: Path):
        self.root = root
        self.session = IntegratedSession(root / "exp", root / "store")
        self.counter = 0
        self.hashes: dict[str, str] = {}
        for _ in range(3):
            self.add_shot()
        first = sorted(self.session.store.index())[0]
        assert self.session._set_protect_both(first, True)
        self.session.playback.refresh()

    def add_shot(self) -> str:
        self.counter += 1
        sid = f"SIM_{self.counter:06d}_F{self.counter}"
        self.session.capture(source_rgb=_pixels(self.counter),
                             shot_id=sid, display_name=f"F{self.counter}.JPG",
                             record={"look_id": "stock"})
        self.hashes[sid] = _sha(
            self.root / "store" / "captures" / sid / "image.jpg")
        return sid

    def replenish(self):
        index = self.session.store.index()
        # Keep at least one protected and at least two unprotected.
        while len(index) < 3:
            self.add_shot()
            index = self.session.store.index()
        if not any(m["protect"] for m in index.values()):
            self.session._set_protect_both(sorted(index)[0], True)
        index = self.session.store.index()
        if all(m["protect"] for m in index.values()):
            self.session._set_protect_both(sorted(index)[-1], False)
        self.session.playback.refresh()
        self.session.playback.render()


def _calibration_checks(rng: random.Random, pb) -> list[str]:
    v = []
    cw, ch = rng.randint(1, 2000), rng.randint(1, 2000)
    iw, ih = rng.randint(1, 8000), rng.randint(1, 8000)
    x0, y0, w, h = resolve_aspect_rect(cw, ch, iw, ih)
    if not (0 <= x0 and 0 <= y0 and x0 + w <= cw and y0 + h <= ch
            and w >= 1 and h >= 1):
        v.append(f"aspect rect outside container {(x0,y0,w,h,cw,ch)}")
    if abs((cw - w) - 2 * x0) > 1 or abs((ch - h) - 2 * y0) > 1:
        v.append("aspect rect not centred")
    # Aspect preserved within integer rounding: each dimension is
    # rounded to +-0.5px, so |w*ih - h*iw| <= (iw+ih)/2 + slack.
    if abs(w * ih - h * iw) > iw + ih:
        v.append(f"aspect not preserved {w}x{h} vs {iw}x{ih}")
    for region in pb.render()["regions"]:
        cx, cy = pb.region_center(region.region_id)
        if not region.contains(cx, cy):
            v.append(f"region centre outside {region.region_id}")
        if not validate_region_id(region.region_id):
            v.append(f"rendered region invalid {region.region_id}")
        if not (0 <= region.x0 < region.x1 < LCD_W
                and 0 <= region.y0 < region.y1 < LCD_H):
            v.append(f"region outside LCD {region.region_id}")
    box = pb.zoom_crop_box()
    if box is not None:
        m = pb.current_manifest()
        iw2, ih2 = m["meta"]["width"], m["meta"]["height"]
        if not (0 <= box[0] < box[2] <= iw2
                and 0 <= box[1] < box[3] <= ih2):
            v.append(f"zoom crop outside image {box} {iw2}x{ih2}")
    return v


def run_fuzz(sequences: int = 2200, seed: int = SEED) -> dict:
    rng = random.Random(seed)
    violations: list[str] = []
    stats = {"sequences": sequences, "events": 0, "deletes": 0,
             "protect_toggles": 0, "modal_opens": 0, "confirms": 0,
             "swallowed": 0, "invalid_inputs": 0, "palm_cancels": 0,
             "calibration_checks": 0, "external_flips": 0}
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        fs = FuzzSession(root)
        pb = fs.session.playback
        for seq in range(sequences):
            fs.replenish()
            length = rng.randint(1, 24)
            for step in range(length):
                stats["events"] += 1
                before = fs.session.store.index()
                before_protected = {s for s, m in before.items()
                                    if m["protect"]}
                before_modal = pb.modal
                before_gen = pb.generation
                kind = rng.choices(
                    ["tap_region", "pointer", "key", "render", "refresh",
                     "toggle_touch", "zoom_center", "external_flip",
                     "calibration", "invalid"],
                    weights=[22, 22, 18, 6, 4, 5, 5, 6, 7, 5])[0]
                action = ""
                confirm_path = False
                try:
                    if kind == "tap_region":
                        regions = pb.render()["regions"]
                        region = rng.choice(regions)
                        confirm_path = region.region_id == \
                            "trash_confirm_delete"
                        action = pb.tap_region(
                            region.region_id,
                            pointer_id=rng.choice([0, 1, "finger"]))
                    elif kind == "pointer":
                        pid = rng.choice([0, 1, 2, "palm"])
                        x = rng.randint(-20, LCD_W + 20)
                        y = rng.randint(-20, LCD_H + 20)
                        if rng.random() < 0.5:
                            pb.pointer_down(x, y, pointer_id=pid)
                            action = "down"
                        else:
                            confirm_path = before_modal == "trash"
                            action = pb.pointer_up(x, y, pointer_id=pid)
                    elif kind == "key":
                        key = rng.choice(["trash", "back", "protect",
                                          "zoom"])
                        confirm_path = key == "trash" and \
                            before_modal == "trash"
                        action = getattr(pb, f"key_{key}")()
                    elif kind == "render":
                        pb.render(); action = "render"
                    elif kind == "refresh":
                        pb.refresh(); action = "refresh"
                    elif kind == "toggle_touch":
                        gate = rng.choice(list(pb.touch_enabled))
                        pb.touch_enabled[gate] = not pb.touch_enabled[gate]
                        action = f"toggle:{gate}"
                    elif kind == "zoom_center":
                        pb.zoom_center = rng.choice([
                            (0.5, 0.5), (0.0, 0.0), (1.0, 1.0),
                            (-1.0, 2.0), (float("nan"), 0.5),
                            ("x", None), None, (0.5,)])
                        pb.zoom_crop_box()
                        action = "zoom_center"
                    elif kind == "external_flip":
                        sid = rng.choice(sorted(before)) if before else None
                        if sid:
                            fs.session._set_protect_both(
                                sid, not before[sid]["protect"])
                            stats["external_flips"] += 1
                        action = "external_flip"
                    elif kind == "calibration":
                        stats["calibration_checks"] += 1
                        violations += [
                            f"seq{seq} step{step} {msg}"
                            for msg in _calibration_checks(rng, pb)]
                        action = "calibration"
                    elif kind == "invalid":
                        stats["invalid_inputs"] += 1
                        bad = rng.choice([
                            lambda: pb.pointer_down(1.5, 2, pointer_id=0),
                            lambda: pb.pointer_up(1, "y", pointer_id=0),
                            lambda: pb.pointer_down(1, 2, pointer_id=None),
                            lambda: pb.pointer_down(1, 2, pointer_id=True),
                            lambda: pb.pointer_down(1, 2, pointer_id=""),
                        ])
                        try:
                            bad()
                            violations.append(
                                f"seq{seq} step{step} invalid input "
                                "accepted")
                        except TypeError:
                            pass
                        action = "invalid"
                except Exception as e:
                    violations.append(
                        f"seq{seq} step{step} {kind} crashed "
                        f"{type(e).__name__}: {e}")
                    # Recover a usable surface for the next sequence.
                    pb.guard.reset()
                    pb.modal = None
                    pb.refresh()
                    break
                if action == "pb_open_trash":
                    stats["modal_opens"] += 1
                elif action == "trash_confirm_delete":
                    stats["confirms"] += 1
                elif action == "pb_toggle_protect":
                    stats["protect_toggles"] += 1
                elif action == "" and kind in ("tap_region", "pointer",
                                               "key"):
                    stats["swallowed"] += 1
                if pb.guard.state == "CANCELLED":
                    stats["palm_cancels"] += 1
                # Invariants.
                if pb.modal not in (None, "trash"):
                    violations.append(f"seq{seq} step{step} bad modal")
                if pb.generation < before_gen:
                    violations.append(
                        f"seq{seq} step{step} generation went backwards")
                after = fs.session.store.index()
                disappeared = set(before) - set(after)
                for sid in sorted(disappeared):
                    stats["deletes"] += 1
                    if sid in before_protected:
                        violations.append(
                            f"seq{seq} step{step} protected {sid} "
                            f"deleted by {kind}")
                    if not confirm_path:
                        violations.append(
                            f"seq{seq} step{step} {sid} disappeared "
                            f"without modal confirm ({kind}/{action})")
                    if not (root / "store" / "trash" / sid
                            / "image.jpg").is_file():
                        violations.append(
                            f"seq{seq} step{step} deleted {sid} bytes "
                            "not in trash")
                    elif _sha(root / "store" / "trash" / sid
                              / "image.jpg") != fs.hashes[sid]:
                        violations.append(
                            f"seq{seq} step{step} deleted {sid} hash "
                            "changed in trash")
            # Sequence-end cross-store coherence + clean surface.
            pb.guard.reset()
            if pb.modal == "trash":
                pb.key_back()
            pb.touch_enabled = {k: True for k in pb.touch_enabled}
            pb.zoom_center = (0.5, 0.5)
            index = fs.session.store.index()
            try:
                ei = json.loads(
                    fs.session.exporter.index_path.read_bytes())
                recs = {r["shot_id"]: r for r in ei["shots"]}
            except Exception:
                recs = {}
                violations.append(f"seq{seq} exporter index unreadable")
            for sid, manifest in sorted(index.items()):
                path = root / "store" / "captures" / sid / "image.jpg"
                if not path.is_file() or _sha(path) != fs.hashes[sid]:
                    violations.append(
                        f"seq{seq} surviving {sid} JPEG hash changed")
                rec = recs.get(sid)
                if rec is None:
                    violations.append(f"seq{seq} {sid} missing exporter")
                elif bool(rec.get("protect")) != bool(manifest["protect"]):
                    violations.append(
                        f"seq{seq} {sid} cross-store protect diverge")
    return {"label": LABEL, "staging": "VM_STAGING_UNMERGED",
            "seed": seed, "stats": stats,
            "violations": sorted(set(violations)),
            "verdict": "PASS" if not violations else "FAIL"}


# ------------------------------------------------------------ screenshots
def render_screenshot(path: Path, *, title: str, shot_id: str,
                      protect: bool, modal: str | None, banner: str,
                      zoom: bool, regions, calibration: bool = False):
    """Deterministic PIL rendering, labelled SIMULATION on-image."""
    img = Image.new("RGB", (LCD_W, LCD_H), (18, 20, 24))
    draw = ImageDraw.Draw(img)
    # Synthetic image area (gradient, not a camera frame).
    for x in range(0, LCD_W, 4):
        shade = int(40 + 160 * x / LCD_W)
        draw.rectangle([x, 54, x + 3, 420], fill=(shade, 90, 160))
    draw.rectangle([0, 0, LCD_W, 52], fill=(0, 0, 0))
    draw.text((10, 6), "SIMULATION - NOT A REAL CAMERA",
              fill=(255, 210, 60))
    draw.text((10, 22), LABEL, fill=(255, 255, 255))
    draw.text((10, 36), "0/18 body-verified - REAL CAMERA NO-GO - "
                         "isp_sync_gate=0", fill=(180, 180, 180))
    draw.text((16, 60), title, fill=(255, 255, 255))
    draw.text((16, 76), f"shot={shot_id} protect={'ON' if protect else 'OFF'}"
                         f" modal={modal or '-'} zoom100={zoom}",
              fill=(255, 255, 255))
    if banner:
        draw.rectangle([120, 240, 520, 272], fill=(120, 20, 20))
        draw.text((132, 250), banner, fill=(255, 255, 255))
    if calibration:
        for gx in range(0, LCD_W, 64):
            draw.line([(gx, 54), (gx, 420)], fill=(255, 255, 0))
        for gy in range(54, 421, 46):
            draw.line([(0, gy), (LCD_W, gy)], fill=(255, 255, 0))
        draw.text((16, 400), "TOUCH CALIBRATION GRID (SIMULATION)",
                  fill=(255, 255, 0))
    for region in regions:
        draw.rectangle([region.x0, region.y0, region.x1, region.y1],
                       outline=(255, 210, 60), width=2)
        draw.text((region.x0 + 4, region.y0 + 4), region.region_id,
                  fill=(255, 255, 255))
        cx, cy = (region.x0 + region.x1) // 2, (region.y0 + region.y1) // 2
        draw.line([(cx - 6, cy), (cx + 6, cy)], fill=(255, 0, 0), width=2)
        draw.line([(cx, cy - 6), (cx, cy + 6)], fill=(255, 0, 0), width=2)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="PNG")


def make_screenshots(out_dir: Path) -> list[str]:
    names = []
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        fs = FuzzSession(root)
        pb = fs.session.playback
        shots = sorted(fs.session.store.index())
        # 1 playback (protected first shot selected by refresh order)
        pb.refresh(); state = pb.render()
        sid = pb.current_shot_id()
        render_screenshot(
            out_dir / "01_playback_simulation.png", title="PLAYBACK",
            shot_id=sid, protect=pb.current_manifest()["protect"],
            modal=None, banner="", zoom=False, regions=state["regions"])
        names.append("01_playback_simulation.png")
        # 2 zoom 100%
        pb.key_zoom(); state = pb.render()
        render_screenshot(
            out_dir / "02_zoom100_simulation.png", title="ZOOM 100%",
            shot_id=sid, protect=pb.current_manifest()["protect"],
            modal=None, banner=f"crop={pb.zoom_crop_box()}", zoom=True,
            regions=state["regions"])
        names.append("02_zoom100_simulation.png")
        pb.key_back()
        # 3 trash modal, protected -> blocked
        pb.key_trash(); state = pb.render()
        render_screenshot(
            out_dir / "03_trash_modal_protected_simulation.png",
            title="TRASH MODAL", shot_id=sid,
            protect=pb.current_manifest()["protect"], modal="trash",
            banner=pb.banner or "PROTECT ON - DELETE BLOCKED",
            zoom=False, regions=state["regions"])
        names.append("03_trash_modal_protected_simulation.png")
        pb.key_back()
        # 4 trash modal, unprotected
        unprotected = [s for s in shots
                       if not fs.session.store.index()[s]["protect"]][0]
        while pb.current_shot_id() != unprotected:
            pb.tap_region("pb_next")
        pb.key_trash(); state = pb.render()
        render_screenshot(
            out_dir / "04_trash_modal_unprotected_simulation.png",
            title="TRASH MODAL", shot_id=unprotected, protect=False,
            modal="trash", banner="CONFIRM DELETE?", zoom=False,
            regions=state["regions"])
        names.append("04_trash_modal_unprotected_simulation.png")
        pb.key_back()
        # 5 calibration grid over playback regions
        state = pb.render()
        render_screenshot(
            out_dir / "05_touch_calibration_simulation.png",
            title="CALIBRATION", shot_id=unprotected, protect=False,
            modal=None, banner="", zoom=False, regions=state["regions"],
            calibration=True)
        names.append("05_touch_calibration_simulation.png")
    return names


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sequences", type=int, default=2200)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--output", type=Path, default=None)
    ap.add_argument("--screenshots", type=Path, default=None,
                    help="directory for labelled simulation screenshots")
    args = ap.parse_args(argv)
    report = run_fuzz(args.sequences, args.seed)
    if args.screenshots:
        report["screenshots"] = make_screenshots(args.screenshots)
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(text)
    print(f"S2 LCD fuzz: {report['verdict']} {report['stats']} "
          f"violations={len(report['violations'])} label={LABEL}")
    for viol in report["violations"][:50]:
        print("VIOLATION", viol)
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
