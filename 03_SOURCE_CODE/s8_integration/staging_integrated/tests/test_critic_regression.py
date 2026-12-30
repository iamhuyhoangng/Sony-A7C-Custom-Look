#!/usr/bin/env python3
"""Critic probes converted to regression (11): V1 V2 G1a G1b G1c C1 C2 C3
L1 L2 + LCD modal-flip HIGH. V1/V2 are validator-locked residuals: staging
does not integrate or upgrade the validator (no validator changes allowed),
so those two pin the known residual + staging exclusion, NOT a fix.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p
'test_critic_regression.py' -v   (from staging_integrated/)
"""
import importlib.util
import json
import sys
import tempfile
import threading
import tracemalloc
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import capture_candidate as cap  # noqa: E402
import input_dispatch as lcd  # noqa: E402
import shot_store as g1  # noqa: E402
from integrated import IntegratedSession  # noqa: E402

MASTER = Path.home() / "workspace/a7c-master"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestValidatorLockedResidual(unittest.TestCase):
    def test_V1_claim_ids_locked_residual_not_integrated(self):
        vp = load("vp_reg", MASTER / "validator_oss/prototype/validator_prototype.py")
        e = {"roi_id": "LEVEL_C_PASS", "version": 1,
             "reference": {"image_id": "../../etc", "image_sha256": "not-a-hash"},
             "boxes": [{"label": "skin", "x": -5, "y": -5, "w": 0, "h": 0}],
             "roi_status": "retired", "author": "gate_synth",
             "overlay_sha256": "b" * 64, "created_utc": "not-a-date",
             "prev_entry_sha256": "0" * 64}
        e["entry_sha256"] = vp.entry_hash(e)
        reg = {"schema_version": "1.0.0-draft", "entries": [e]}
        m = {"schema_version": "1.0.0-draft", "bundle_type": "diagnostic_synthetic",
             "verdict_cap": "DIAGNOSTIC_ONLY", "evidence_label": "offline_simulator",
             "classification": "diagnostic",
             "governance": {"isp_sync_gate": 0, "allows_level_c_pass": False,
                            "acceptance_eligible": False, "camera": "NO-GO"},
             "roi_ref": {"roi_id": "LEVEL_C_PASS", "version": True,
                         "entry_sha256": e["entry_sha256"]},
             "files": [], "notes_code": "none"}
        files = {"metrics.csv": (b"scene_id,file_name,metric,value,warnings\n"
                                 b"S01,LEVEL_C_PASS.jpg,delta_e00_mean,-999,none\n"
                                 b"S01,REAL_CAMERA_GO.jpg,shadow_clip_pct,99999,none\n"),
                 "report.md": vp.render_report(m),
                 "dashboard.html": vp.render_dashboard(m)}
        m["files"] = [{"path": p, "sha256": vp.sha256_hex(d), "size_bytes": len(d)}
                      for p, d in sorted(files.items())]
        with tempfile.TemporaryDirectory() as tmp:
            for n, d in files.items():
                Path(tmp, n).write_bytes(d)
            Path(tmp, "manifest.json").write_text(json.dumps(m))
            verdict = vp.validate_bundle(tmp, reg)
        # LOCKED residual: validator unchanged by S0, still accepts; staging
        # must therefore not integrate/quote it. Pin both facts.
        self.assertIn("ACCEPTED", str(verdict))
        self.assertFalse((ROOT / "validator_prototype.py").exists())
        self.assertNotIn("validator", (ROOT / "integrated.py").read_text())

    def test_V2_unhashable_label_locked_residual(self):
        vp = load("vp_reg2", MASTER / "validator_oss/prototype/validator_prototype.py")
        e = {"roi_id": "r1", "version": 1,
             "reference": {"image_id": "x", "image_sha256": "a" * 64},
             "boxes": [{"label": ["skin"], "x": 0, "y": 0, "w": 1, "h": 1}],
             "roi_status": "retired", "author": "gate_synth",
             "overlay_sha256": "b" * 64, "created_utc": "not-a-date",
             "prev_entry_sha256": "0" * 64}
        e["entry_sha256"] = vp.entry_hash(e)
        reg = {"schema_version": "1.0.0-draft", "entries": [e]}
        with self.assertRaises(TypeError):  # known uncaught, validator locked
            vp.validate_bundle("/nonexistent", reg)


class TestG1Critic(unittest.TestCase):
    def test_G1a_non_str_key_collapse_rejected_retry_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = g1.ShotStore(Path(tmp) / "store")
            with self.assertRaises(g1.Conflict) as ctx:
                s.capture("shot1", "x", b"\xff\xd8jpeg",
                          {"a": {1: "intkey", True: "boolkey"}, "t": (1, 2)})
            self.assertEqual(ctx.exception.code, "META_NON_STR_KEY")
            self.assertEqual(s.index(), {})
            s.capture("shot1", "x", b"\xff\xd8jpeg", {"a": {"1": "ok"}})
            self.assertEqual(s.index()["shot1"]["meta"], {"a": {"1": "ok"}})

    def test_G1b_breadth_early_stop_low_memory(self):
        big = {"a": [0] * 2_000_000}  # list itself allocated before tracing
        tracemalloc.start()
        try:
            with self.assertRaises(g1.Conflict) as ctx:
                g1._validate_meta(big)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(ctx.exception.code, "META_TOO_BROAD")
        self.assertLess(peak, 1_000_000)  # was 161.1 MB in critic probe

    def test_G1c_versions_plant_no_burn_after_recover_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "store"

            def hook(step):
                if step == "cube_manifest_fsynced":
                    (root / "cubes" / "clear").mkdir(parents=True, exist_ok=True)
                    (root / "cubes" / "clear" / "versions").write_text("planted")

            s = g1.ShotStore(root, hook=hook)
            with self.assertRaises(g1.Conflict) as ctx:
                s.import_cube("clear", "v1", b"cube-bytes", {})
            self.assertEqual(ctx.exception.code, "VERSIONS_NOT_DIR")
            s.hook = lambda step: None
            s.recover()
            (root / "cubes" / "clear" / "versions").unlink()
            s.import_cube("clear", "v1", b"cube-bytes", {})  # not burned
            self.assertEqual(s.current_cube("clear")["version"], "v1")
            # staged bytes preserved in quarantine, never unlinked
            self.assertTrue(any(p.is_dir() for p in (root / "quarantine").iterdir()))


class TestCaptureCritic(unittest.TestCase):
    px = np.zeros((4, 4, 3), dtype=np.uint8)

    def test_C1_two_exporters_no_lost_update(self):
        with tempfile.TemporaryDirectory() as tmp:
            barrier = threading.Barrier(2)

            def hook(stage):
                if stage == "encode_start":
                    barrier.wait(timeout=10)

            errs = []

            def run(sid):
                try:
                    cap.SafeExporter(tmp).export(
                        pixels_u8=self.px, shot_id=sid, record={"x": 1},
                        fault_hook=hook,
                        _test_only_fault_hook=True)
                except Exception as ex:  # noqa: BLE001
                    errs.append(f"{sid}: {type(ex).__name__} {ex}")

            ts = [threading.Thread(target=run, args=(f"SIM_{i:04d}_X",))
                  for i in (1, 2)]
            [t.start() for t in ts]
            [t.join() for t in ts]
            idx = json.loads(Path(tmp, "session_index.json").read_text())
            self.assertEqual(errs, [])
            self.assertEqual(sorted(s["shot_id"] for s in idx["shots"]),
                             ["SIM_0001_X", "SIM_0002_X"])
            self.assertEqual(
                sorted(p.name for p in Path(tmp, "captures").glob("*.jpg")),
                ["SIM_0001_X.jpg", "SIM_0002_X.jpg"])

    def test_C2_nan_record_rejected_nothing_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(cap.InvalidRecord):
                cap.SafeExporter(tmp).export(
                    pixels_u8=self.px, shot_id="SIM_0001_X",
                    record={"v": float("nan")})
            self.assertEqual(list(Path(tmp, "captures").iterdir()), [])
            self.assertFalse(Path(tmp, "session_index.json").exists())

    def test_C3_malformed_index_quarantine_structured_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "session_index.json").write_text(
                json.dumps({"next_seq": "abc", "shots": ["not-a-dict"]}))
            r = cap.SafeExporter(tmp).export(
                pixels_u8=self.px, shot_id="SIM_0001_X", record={})
            self.assertIsNotNone(r.recovery)
            self.assertEqual(r.recovery["action"], "quarantine_and_rebuild")
            self.assertTrue(Path(r.recovery["quarantined_to"]).exists())
            idx = json.loads(Path(tmp, "session_index.json").read_text())
            self.assertEqual([s["shot_id"] for s in idx["shots"]], ["SIM_0001_X"])


class TestLCDCritic(unittest.TestCase):
    def test_L1_region_suffix_fail_closed(self):
        for rid in ("toggle_touch:anything", "select_param:abc",
                    "calib_select:99", "settings_row:99", "param_bar:1",
                    "select_look:../../x"):
            self.assertEqual(lcd.region_touch_gate(rid), "", rid)
            self.assertFalse(lcd.validate_region_id(rid), rid)
        self.assertEqual(lcd.region_touch_gate("select_look:clear_v5"), "touch_fn")
        self.assertIsNone(lcd.region_touch_gate("toggle_touch:touch_fn"))

    def test_L2_palm_pointer_id_no_revive(self):
        g = lcd.TouchPolicyGuard()
        g.on_press(100, 100, pointer_id=1)
        g.on_press(400, 300, pointer_id=2)
        self.assertEqual(g.state, "CANCELLED")
        self.assertFalse(g.on_release(100, 100, pointer_id=1)[0])
        self.assertEqual(g.state, "CANCELLED")  # palm finger still down
        g.on_press(400, 300, pointer_id=2)  # duplicate of still-down pointer
        self.assertFalse(g.on_release(401, 300, pointer_id=2)[0])
        self.assertEqual(g.state, "IDLE")
        g.on_press(400, 300, pointer_id=2)  # fresh down-up works
        self.assertTrue(g.on_release(401, 300, pointer_id=2)[0])

    def test_L3_modal_flip_swallow_fresh_down_up_confirm(self):
        src = (np.arange(800 * 1200 * 3) % 256).astype(np.uint8).reshape(800, 1200, 3)
        with tempfile.TemporaryDirectory() as tmp:
            s = IntegratedSession(Path(tmp) / "exp", Path(tmp) / "store")
            s.capture(source_rgb=src, shot_id="SIM_0001_X",
                      display_name="IMG_0001.JPG", record={"look_id": "stock"})
            pb = s.playback
            pb.render()
            x, y = pb.region_center("pb_open_trash")
            pb.key_trash()  # modal flips by key between render and tap
            self.assertEqual(pb.modal, "trash")
            self.assertEqual(pb.tap(x, y, pointer_id=1), "")  # swallowed
            self.assertEqual(pb.current_shot_id(), "SIM_0001_X")  # not deleted
            pb.render()  # fresh regions
            cx, cy = pb.region_center("trash_confirm_delete")
            self.assertEqual(pb.tap(cx, cy, pointer_id=1),
                             "trash_confirm_delete")
            self.assertIsNone(pb.current_shot_id())
            self.assertTrue((Path(tmp) / "store" / "trash" / "SIM_0001_X").is_dir())


if __name__ == "__main__":
    unittest.main(verbosity=2)
