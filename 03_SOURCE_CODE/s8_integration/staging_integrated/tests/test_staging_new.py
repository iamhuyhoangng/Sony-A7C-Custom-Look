#!/usr/bin/env python3
"""S0 staging HIGH-closure + integrated-flow tests (builder tests).
Run from staging_integrated/: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest
discover -s tests -p 'test_staging_new.py' -v
"""
import ast
import sys
from pathlib import Path as _P
_pl_dir = str(_P(__file__).resolve().parents[2])
if _pl_dir not in sys.path:
    sys.path.append(_pl_dir)
from portable_lock import lock_exclusive_blocking as _lock_ex, release_lock_fd as _release_fd
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import capture_candidate as cap  # noqa: E402
import input_dispatch as lcd  # noqa: E402
import shot_store as g1  # noqa: E402
from integrated import LABEL, IntegratedSession  # noqa: E402

JPEG = b"\xff\xd8SYNTH\xff\xd9"
PX = np.zeros((8, 8, 3), dtype=np.uint8)


def synth(w=1200, h=800, seed=7):
    rng = np.random.default_rng(seed)
    x = np.linspace(0, 255, w, dtype=np.float32)[None, :, None]
    y = np.linspace(0, 255, h, dtype=np.float32)[:, None, None]
    arr = np.concatenate([np.broadcast_to(x, (h, w, 1)),
                          np.broadcast_to(y, (h, w, 1)),
                          np.broadcast_to((x + y) / 2, (h, w, 1))], axis=2)
    arr = arr.astype(np.uint8)
    arr[h // 4:h // 2, w // 4:w // 2] = (220, 60, 90)
    noise = rng.integers(0, 9, size=(h, w, 1), dtype=np.uint8)
    return np.clip(arr.astype(np.int16) + noise, 0, 255).astype(np.uint8)


class TestG1Caps(unittest.TestCase):
    def test_caps_constants(self):
        self.assertEqual(g1._MAX_JSON, 2 * 1024 * 1024)
        self.assertEqual(g1._MAX_META_DEPTH, 64)
        self.assertEqual(g1._MAX_META_BREADTH, 10000)

    def test_exact_2mib_ok_plus1_rejected_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = g1.ShotStore(Path(tmp) / "st")
            manifest = {"shot_id": "b1", "display_name": "I.JPG",
                        "sha256": hashlib.sha256(JPEG).hexdigest(),
                        "look": "x", "protect": False,
                        "protect_epoch": 0,
                        "meta": {"look_id": "x", "blob": ""}}
            overhead = len(json.dumps(manifest, sort_keys=True).encode())
            blob = "A" * (g1._MAX_JSON - overhead)
            s.capture("b1", "I.JPG", JPEG, {"look_id": "x", "blob": blob})
            size = (Path(tmp) / "st/captures/b1/manifest.json").stat().st_size
            self.assertEqual(size, g1._MAX_JSON)
            self.assertIn("b1", s.index())
            with self.assertRaises(g1.Conflict) as ctx:
                s.capture("b2", "I.JPG", JPEG,
                          {"look_id": "x", "blob": blob + "A"})
            self.assertEqual(ctx.exception.code, "META_TOO_LARGE")
            self.assertFalse((Path(tmp) / "st/staging/b2").exists())
            s.capture("b2", "I.JPG", JPEG, {"look_id": "x"})
            self.assertIn("b2", s.index())

    def test_depth_64_ok_65_rejected(self):
        def nested(n):
            cur = {"leaf": 1}
            for _ in range(n):
                cur = {"a": cur}
            return cur
        with tempfile.TemporaryDirectory() as tmp:
            s = g1.ShotStore(Path(tmp) / "st")
            s.capture("d1", "I.JPG", JPEG, nested(62))  # deepest dict depth 64
            with self.assertRaises(g1.Conflict) as ctx:
                s.capture("d2", "I.JPG", JPEG, nested(63))
            self.assertEqual(ctx.exception.code, "META_TOO_DEEP")

    def test_breadth_boundary_and_dag_early_stop(self):
        g1._validate_meta({"a": [0] * 9998})  # exactly 10000 expanded nodes
        with self.assertRaises(g1.Conflict) as ctx:
            g1._validate_meta({"a": [0] * 9999})
        self.assertEqual(ctx.exception.code, "META_TOO_BROAD")
        with self.assertRaises(g1.Conflict):
            g1._validate_meta({"a": [0] * 10001})
        # DAG doubling: expanded 2^41 leaves must early-stop, not traverse
        cur = {"leaf": 1}
        for _ in range(41):
            cur = {"a": cur, "b": cur}
        t0 = time.monotonic()
        with self.assertRaises(g1.Conflict) as ctx:
            g1._validate_meta(cur)
        self.assertEqual(ctx.exception.code, "META_TOO_BROAD")
        self.assertLess(time.monotonic() - t0, 2.0)

    def test_breadth_max_dict_manifest_readable_back(self):
        # 9999 keys + root = 10000 expanded nodes; prescan token counting
        # must not reject the manifest the writer accepted.
        with tempfile.TemporaryDirectory() as tmp:
            s = g1.ShotStore(Path(tmp) / "st")
            meta = {f"k{i}": 0 for i in range(9999)}
            s.capture("w1", "I.JPG", JPEG, meta)
            self.assertEqual(len(s.index()["w1"]["meta"]), 9999)

    def test_json_only_meta_variants(self):
        bad = [{1: "x"}, {True: "x"}, {None: "x"}, {1.5: "x"},
               {"t": (1, 2)}, {"n": float("inf")}, {"n": float("-inf")},
               {"s": {1, 2}}, {"b": b"bytes"}, {"o": object()}]
        with tempfile.TemporaryDirectory() as tmp:
            s = g1.ShotStore(Path(tmp) / "st")
            for meta in bad:
                with self.assertRaises(g1.Conflict, msg=repr(meta)):
                    s.capture("m1", "I.JPG", JPEG, meta)
            s.capture("m1", "I.JPG", JPEG, {"ok": [1, "x", True, None, 1.5]})
            self.assertEqual(s.index()["m1"]["meta"],
                             {"ok": [1, "x", True, None, 1.5]})

    def test_planted_manifest_caps_before_parse(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "st"
            s = g1.ShotStore(root)
            s.capture("good", "I.JPG", JPEG, {"look_id": "x"})
            for sid, raw in [
                    ("big", b" " * (g1._MAX_JSON + 1)),
                    ("deep", b'{"a":' * 200 + b"1" + b"}" * 200),
                    ("wide", json.dumps({"a": [0] * 20000}).encode()),
                    ("nanm", b'{"a": NaN}'),
                    ("infm", b'{"a": 1e999}')]:
                d = root / "captures" / sid
                d.mkdir()
                (d / "image.jpg").write_bytes(JPEG)
                (d / "manifest.json").write_bytes(raw)
            idx = s.recover()
            self.assertEqual(sorted(idx), ["good"])
            for sid in ("big", "deep", "wide", "nanm", "infm"):
                self.assertTrue(list((root / "quarantine").glob(sid + "*")), sid)

    def test_versions_precheck_variants_nothing_staged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "st"
            s = g1.ShotStore(root)
            for i, kind in enumerate(["file", "link_dir", "dangling", "fifo"]):
                cid = f"cube{i}"
                cdir = root / "cubes" / cid
                cdir.mkdir(parents=True)
                v = cdir / "versions"
                outside = root / f"out{i}"
                outside.mkdir()
                if kind == "file":
                    v.write_bytes(b"plant")
                elif kind == "link_dir":
                    os.symlink(outside, v)
                elif kind == "dangling":
                    os.symlink(root / "nope", v)
                else:
                    os.mkfifo(v)
                with self.assertRaises(g1.Conflict) as ctx:
                    s.import_cube(cid, "v1", b"cube", {})
                self.assertEqual(ctx.exception.code, "VERSIONS_NOT_DIR")
                self.assertEqual(list((root / "staging_cubes").iterdir()), [])
                self.assertEqual(list(outside.iterdir()), [])
                v.unlink()  # test removes its own plant
                s.import_cube(cid, "v1", b"cube", {})
                self.assertEqual(s.current_cube(cid)["version"], "v1")

    def test_invalid_pointer_untouched_on_versions_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "st"
            s = g1.ShotStore(root)
            s.import_cube("clear", "v1", b"cube1", {})
            ptr = root / "cubes/clear/current.json"
            ptr.write_bytes(b"{invalid pointer")
            before = ptr.read_bytes()

            def hook(step):
                if step == "cube_manifest_fsynced":
                    v = root / "cubes/clear/versions"
                    v.rename(root / "versions_saved")
                    v.write_text("planted")

            with self.assertRaises(g1.Conflict) as ctx:
                g1.ShotStore(root, hook=hook).import_cube("clear", "v2", b"c2", {})
            self.assertEqual(ctx.exception.code, "VERSIONS_NOT_DIR")
            self.assertEqual(ptr.read_bytes(), before)  # pointer not moved
            (root / "cubes/clear/versions").unlink()
            (root / "versions_saved").rename(root / "cubes/clear/versions")
            g1.ShotStore(root).recover()
            g1.ShotStore(root).import_cube("clear", "v2", b"c2", {})
            self.assertEqual(g1.ShotStore(root).current_cube("clear")["version"], "v2")

    def test_set_protect_strict_bool(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = g1.ShotStore(Path(tmp) / "st")
            s.capture("p1", "I.JPG", JPEG, {})
            with self.assertRaises(g1.Conflict) as ctx:
                s.set_protect("p1", "false")
            self.assertEqual(ctx.exception.code, "PROTECT_NOT_BOOL")
            self.assertFalse(s.index()["p1"]["protect"])


class TestG2Exporter(unittest.TestCase):
    def test_flock_timeout_fail_closed_typed_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            ex = cap.SafeExporter(tmp, lock_timeout_s=0.3)
            fd = os.open(Path(tmp) / ".session_index.lock",
                         os.O_RDWR | os.O_CREAT, 0o644)
            _lock_ex(fd)
            try:
                with self.assertRaises(cap.ExportLockTimeout) as ctx:
                    ex.export(pixels_u8=PX, shot_id="SIM_0001_X", record={})
                self.assertEqual(ctx.exception.code, "EXPORT_LOCK_TIMEOUT")
                self.assertEqual(list(Path(tmp, "captures").iterdir()), [])
                self.assertFalse(Path(tmp, "session_index.json").exists())
            finally:
                _release_fd(fd)
            r = ex.export(pixels_u8=PX, shot_id="SIM_0001_X", record={})
            self.assertTrue(r.jpeg_path.is_file())

    def test_corrupt_index_variants_recovery_no_loss_no_overwrite(self):
        variants = {
            "truncated": b'{"schema_version":1,"next_seq":3,"shots":[{"shot_id":"SIM_0001_X"',
            "garbage": b"\x00\xff not json",
            "dup_keys": b'{"schema_version":1,"schema_version":1,"next_seq":2,"shots":[]}',
            "nan_literal": b'{"schema_version":1,"next_seq":2,"shots":[{"shot_id":"SIM_0001_X","v":NaN}]}',
            "bool_seq": json.dumps({"schema_version": 1, "next_seq": True,
                                    "shots": []}).encode(),
            "extra_key": json.dumps({"schema_version": 1, "next_seq": 2,
                                     "shots": [], "evil": 1}).encode(),
            "dup_shots": json.dumps({"schema_version": 1, "next_seq": 3, "shots": [
                {"shot_id": "SIM_0001_X"}, {"shot_id": "SIM_0001_X"}]}).encode(),
        }
        for name, raw in variants.items():
            with tempfile.TemporaryDirectory() as tmp:
                ex = cap.SafeExporter(tmp)
                first = ex.export(pixels_u8=PX, shot_id="SIM_0001_X",
                                  record={"look_id": "stock"})
                before = hashlib.sha256(first.jpeg_path.read_bytes()).hexdigest()
                Path(tmp, "session_index.json").write_bytes(raw)
                r = ex.export(pixels_u8=PX, shot_id="SIM_0002_X", record={})
                self.assertEqual(r.recovery["action"], "quarantine_and_rebuild", name)
                self.assertTrue(Path(r.recovery["quarantined_to"]).exists(), name)
                idx = json.loads(Path(tmp, "session_index.json").read_text())
                self.assertEqual(sorted(s["shot_id"] for s in idx["shots"]),
                                 ["SIM_0001_X", "SIM_0002_X"], name)  # 0 lost
                self.assertGreaterEqual(idx["next_seq"], 3, name)
                # S7 fail-safe: first shot protected in protected/,
                # bytes identical, delete refused (0 lost/harm).
                prot = Path(tmp, "protected/SIM_0001_X.jpg")
                self.assertEqual(
                    hashlib.sha256(prot.read_bytes()).hexdigest(),
                    before, name)
                self.assertIn("SIM_0001_X",
                              r.recovery["fail_safe_protected"], name)
                self.assertFalse(ex.delete_exported("SIM_0001_X"), name)

    def test_missing_index_rebuild_and_orphans(self):
        with tempfile.TemporaryDirectory() as tmp:
            ex = cap.SafeExporter(tmp)
            ex.export(pixels_u8=PX, shot_id="SIM_0007_X", record={})
            # orphan jpeg + orphan meta plants
            Path(tmp, "captures/SIM_0009_X.jpg").write_bytes(b"orphan-jpeg")
            Path(tmp, "captures/SIM_0010_X.json").write_text(
                json.dumps({"shot_id": "SIM_0010_X"}))
            Path(tmp, "session_index.json").rename(Path(tmp, "index_saved.json"))
            report = ex.recover_index()
            self.assertEqual(report["action"], "rebuild_missing_index")
            self.assertIn("SIM_0009_X", report["orphan_jpegs"])
            self.assertIn("SIM_0010_X", report["orphan_metas"])
            # S2 patch1: incomplete orphans are never indexed (no
            # dangling record); they are quarantined unique, bytes
            # preserved, and the ids stay retryable.
            self.assertEqual(sorted(report["recovered_shots"]),
                             ["SIM_0007_X"])
            self.assertEqual(sorted(report["quarantined_orphans"]),
                             ["SIM_0009_X", "SIM_0010_X"])
            self.assertGreaterEqual(report["next_seq"], 11)
            idx = json.loads(Path(tmp, "session_index.json").read_text())
            self.assertEqual(len(idx["shots"]), 1)
            self.assertTrue(list(Path(tmp, "quarantine").glob(
                "*SIM_0009_X.jpg")))
            ex.export(pixels_u8=PX, shot_id="SIM_0009_X", record={})
            ex.export(pixels_u8=PX, shot_id="SIM_0010_X", record={})

    def test_index_symlink_quarantined_target_intact(self):
        with tempfile.TemporaryDirectory() as tmp:
            ex = cap.SafeExporter(tmp)
            ex.export(pixels_u8=PX, shot_id="SIM_0001_X", record={})
            outside = Path(tmp) / "outside.json"
            outside.write_text('{"sentinel": true}')
            Path(tmp, "session_index.json").rename(Path(tmp, "saved.json"))
            os.symlink(outside, Path(tmp, "session_index.json"))
            r = ex.export(pixels_u8=PX, shot_id="SIM_0002_X", record={})
            self.assertEqual(r.recovery["action"], "quarantine_and_rebuild")
            self.assertEqual(outside.read_text(), '{"sentinel": true}')
            idx = json.loads(Path(tmp, "session_index.json").read_text())
            self.assertEqual(sorted(s["shot_id"] for s in idx["shots"]),
                             ["SIM_0001_X", "SIM_0002_X"])

    def test_valid_index_orphan_merged_not_lost(self):
        # S2 patch1: an orphan JPEG without meta is never merged
        # into the index as a dangling recovered_orphan record. A
        # direct export of that id still refuses DuplicateShot
        # (preexisting file untouched); explicit recover_index()
        # quarantines it unique (bytes preserved) and the id then
        # retries. A complete pair still merges (patch1 tests).
        with tempfile.TemporaryDirectory() as tmp:
            ex = cap.SafeExporter(tmp)
            ex.export(pixels_u8=PX, shot_id="SIM_0001_X", record={})
            Path(tmp, "captures/SIM_0005_X.jpg").write_bytes(b"orphan")
            with self.assertRaises(cap.DuplicateShot):
                ex.export(pixels_u8=PX, shot_id="SIM_0005_X", record={})
            self.assertEqual(
                Path(tmp, "captures/SIM_0005_X.jpg").read_bytes(),
                b"orphan")
            r = ex.export(pixels_u8=PX, shot_id="SIM_0002_X", record={})
            idx = json.loads(Path(tmp, "session_index.json").read_text())
            self.assertEqual(sorted(s["shot_id"] for s in idx["shots"]),
                             ["SIM_0001_X", "SIM_0002_X"])
            report = ex.recover_index()
            self.assertEqual(report["action"], "reconcile_files")
            self.assertEqual(report["quarantined_orphans"],
                             ["SIM_0005_X"])
            idx = json.loads(Path(tmp, "session_index.json").read_text())
            self.assertGreaterEqual(idx["next_seq"], 6)
            self.assertTrue(list(Path(tmp, "quarantine").glob(
                "*SIM_0005_X.jpg")))
            ex.export(pixels_u8=PX, shot_id="SIM_0005_X", record={})

    def test_record_reject_variants(self):
        for rec in ({"v": float("inf")}, {1: "x"}, {True: "x"},
                    {"t": (1, 2)}, {"o": object()}, {"a": [0] * 20000}):
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(cap.InvalidRecord, msg=repr(rec)[:40]):
                    cap.SafeExporter(tmp).export(
                        pixels_u8=PX, shot_id="SIM_0001_X", record=rec)
                self.assertEqual(list(Path(tmp, "captures").iterdir()), [])

    def test_subprocess_concurrency_same_store(self):
        """Real >=2 subprocesses, same store: 0 lost / 0 harm / 0 overwrite."""
        worker = (
            "import sys; sys.path.insert(0, sys.argv[1]);"
            "import numpy as np; from capture_candidate import SafeExporter;"
            "px=np.zeros((16,16,3),dtype=np.uint8);"
            "ex=SafeExporter(sys.argv[2], lock_timeout_s=30);"
            "[ex.export(pixels_u8=px, shot_id=f'SIM_{int(sys.argv[3])*10+i:04d}_X',"
            " record={'worker': int(sys.argv[3])}) for i in range(3)];"
            "print('ok')")
        with tempfile.TemporaryDirectory() as tmp:
            procs = [subprocess.Popen(
                [sys.executable, "-c", worker, str(ROOT), tmp, str(w)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
                for w in range(4)]
            for p in procs:
                out, err = p.communicate(timeout=120)
                self.assertEqual(p.returncode, 0, err)
                self.assertIn("ok", out)
            idx = json.loads(Path(tmp, "session_index.json").read_text())
            ids = [s["shot_id"] for s in idx["shots"]]
            self.assertEqual(len(ids), 12)
            self.assertEqual(len(set(ids)), 12)  # 0 lost, 0 duplicate
            jpgs = sorted(p.name for p in Path(tmp, "captures").glob("*.jpg"))
            self.assertEqual(len(jpgs), 12)
            for s in idx["shots"]:
                meta = json.loads(
                    Path(tmp, "captures", s["shot_id"] + ".json").read_text())
                self.assertEqual(meta["shot_id"], s["shot_id"])

    def test_subprocess_same_shot_race_one_wins_no_overwrite(self):
        worker = (
            "import sys; sys.path.insert(0, sys.argv[1]);"
            "import numpy as np; from capture_candidate import SafeExporter, DuplicateShot;"
            "px=np.full((16,16,3), int(sys.argv[3]), dtype=np.uint8);"
            "ex=SafeExporter(sys.argv[2], lock_timeout_s=30);"
            "\ntry:\n ex.export(pixels_u8=px, shot_id='SIM_0001_X', record={}); print('won')"
            "\nexcept DuplicateShot:\n print('duplicate')")
        with tempfile.TemporaryDirectory() as tmp:
            procs = [subprocess.Popen(
                [sys.executable, "-c", worker, str(ROOT), tmp, str(v)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
                for v in (40, 200)]
            results = []
            for p in procs:
                out, err = p.communicate(timeout=120)
                self.assertEqual(p.returncode, 0, err)
                results.append(out.strip())
            self.assertEqual(sorted(results), ["duplicate", "won"])
            idx = json.loads(Path(tmp, "session_index.json").read_text())
            self.assertEqual(len(idx["shots"]), 1)


class TestG4Playback(unittest.TestCase):
    def make_session(self, tmp, n=2):
        s = IntegratedSession(Path(tmp) / "exp", Path(tmp) / "store")
        src = synth()
        for i in range(1, n + 1):
            s.capture(source_rgb=src, shot_id=f"SIM_{i:04d}_X",
                      display_name=f"IMG_{i:04d}.JPG",
                      record={"look_id": "stock"})
        return s

    def test_playback_zoom_protect_delete_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = self.make_session(tmp)
            pb = s.playback
            self.assertEqual(pb.current_shot_id(), "SIM_0001_X")
            self.assertEqual(pb.tap_region("pb_next"), "pb_next")
            self.assertEqual(pb.current_shot_id(), "SIM_0002_X")
            self.assertEqual(pb.tap_region("pb_prev"), "pb_prev")
            self.assertEqual(pb.tap_region("pb_toggle_zoom"), "pb_toggle_zoom")
            self.assertTrue(pb.zoom_100)
            self.assertEqual(pb.zoom_crop_box(), (280, 187, 920, 613))
            self.assertEqual(pb.tap_region("pb_toggle_protect"),
                             "pb_toggle_protect")
            self.assertTrue(pb.current_manifest()["protect"])
            self.assertEqual(pb.tap_region("pb_open_trash"), "pb_open_trash")
            self.assertEqual(pb.tap_region("trash_confirm_delete"), "")
            self.assertEqual(pb.current_shot_id(), "SIM_0001_X")  # protected
            self.assertEqual(pb.tap_region("trash_cancel"), "trash_cancel")
            pb.tap_region("pb_toggle_protect")
            pb.tap_region("pb_open_trash")
            self.assertEqual(pb.tap_region("trash_confirm_delete"),
                             "trash_confirm_delete")
            self.assertEqual(pb.current_shot_id(), "SIM_0002_X")
            self.assertTrue((Path(tmp) / "store/trash/SIM_0001_X").is_dir())

    def test_modal_flip_variants_swallowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = self.make_session(tmp, n=1)
            pb = s.playback
            # down before flip, up after flip
            pb.render()
            x, y = pb.region_center("pb_open_trash")
            pb.pointer_down(x, y, pointer_id=1)
            pb.key_trash()
            self.assertEqual(pb.pointer_up(x, y, pointer_id=1), "")
            self.assertEqual(pb.current_shot_id(), "SIM_0001_X")
            # render in modal, key cancels, tap confirm coords swallowed
            pb.render()
            cx, cy = pb.region_center("trash_confirm_delete")
            pb.key_back()
            self.assertEqual(pb.tap(cx, cy, pointer_id=1), "")
            self.assertEqual(pb.current_shot_id(), "SIM_0001_X")
            # protect flip by key between render and tap: swallowed
            pb.render()
            px_, py_ = pb.region_center("pb_toggle_protect")
            pb.key_protect()
            self.assertTrue(pb.current_manifest()["protect"])
            self.assertEqual(pb.tap(px_, py_, pointer_id=1), "")
            self.assertTrue(pb.current_manifest()["protect"])  # not toggled back
            # fresh render + fresh down-up works
            self.assertEqual(pb.tap_region("pb_toggle_protect"),
                             "pb_toggle_protect")
            self.assertFalse(pb.current_manifest()["protect"])

    def test_touch_playback_off_blocks_cancel_escapes(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = self.make_session(tmp, n=1)
            pb = s.playback
            pb.touch_enabled["touch_playback"] = False
            self.assertEqual(pb.tap_region("pb_toggle_zoom"), "")
            self.assertFalse(pb.zoom_100)
            self.assertEqual(pb.tap_region("pb_open_trash"), "")
            self.assertIsNone(pb.modal)
            pb.key_trash()  # physical key ungated
            self.assertEqual(pb.modal, "trash")
            self.assertEqual(pb.tap_region("trash_confirm_delete"), "")
            self.assertEqual(pb.current_shot_id(), "SIM_0001_X")
            self.assertEqual(pb.tap_region("trash_cancel"), "trash_cancel")
            self.assertIsNone(pb.modal)

    def test_unknown_and_invalid_suffix_region_injected(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = self.make_session(tmp, n=1)
            pb = s.playback
            pb.render()
            pb._rendered_regions.append(
                lcd.TouchHitRegion("select_look:../../x", 300, 200, 340, 240))
            self.assertEqual(pb.tap(320, 220, pointer_id=1), "")
            pb.render()
            pb._rendered_regions.append(
                lcd.TouchHitRegion("bogus_region", 300, 200, 340, 240))
            self.assertEqual(pb.tap(320, 220, pointer_id=1), "")

    def test_palm_during_playback_tap_no_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = self.make_session(tmp, n=1)
            pb = s.playback
            pb.render()
            x, y = pb.region_center("pb_open_trash")
            pb.pointer_down(x, y, pointer_id=1)
            pb.pointer_down(100, 100, pointer_id=2)  # palm
            self.assertEqual(pb.pointer_up(x, y, pointer_id=1), "")
            self.assertEqual(pb.pointer_up(100, 100, pointer_id=2), "")
            self.assertIsNone(pb.modal)
            self.assertEqual(pb.tap_region("pb_open_trash"), "pb_open_trash")


class TestIntegrated(unittest.TestCase):
    def test_default_chunk_bitexact_and_flow(self):
        src = synth()
        src.flags.writeable = False
        lut = np.zeros((2, 2, 2, 3), dtype=np.float32)


        params = None
        out64 = cap.render_chunked(src, lut=lut, strength=0.75, params=params, chunk_rows=64)
        out_big = cap.render_chunked(src, lut=lut, strength=0.75, params=params, chunk_rows=16)
        self.assertTrue(np.array_equal(out64, out_big))  # bit-exact chunking
        with tempfile.TemporaryDirectory() as tmp:
            s = IntegratedSession(Path(tmp) / "exp", Path(tmp) / "store")
            out = s.capture(source_rgb=src, shot_id="SIM_0001_X",
                            display_name="IMG_0001.JPG",
                            record={"look_id": "clear_v5"},
                            lut=lut, strength=0.75, params=params)
            self.assertEqual(out["label"], LABEL)
            self.assertEqual(out["manifest"]["meta"]["chunk_rows"],
                             cap.DEFAULT_CHUNK_ROWS)
            self.assertEqual(out["manifest"]["sha256"],
                             out["export"].jpeg_sha256)
            stored = (Path(tmp) / "store/captures/SIM_0001_X/image.jpg").read_bytes()
            exported = out["export"].jpeg_path.read_bytes()
            self.assertEqual(stored, exported)
            idx = json.loads((Path(tmp) / "exp/session_index.json").read_text())
            self.assertEqual([x["shot_id"] for x in idx["shots"]], ["SIM_0001_X"])
            self.assertEqual(s.playback.current_shot_id(), "SIM_0001_X")

    def test_zero_unlink_ast_all_staging_modules(self):
        for name in ("shot_store.py", "capture_candidate.py",
                     "input_dispatch.py", "playback.py", "integrated.py",
                     "tetra_fast.py", "tone_internal.py",
                     "strict_json.py"):
            tree = ast.parse((ROOT / name).read_text())
            calls = [n.func.attr for n in ast.walk(tree)
                     if isinstance(n, ast.Call)
                     and isinstance(n.func, ast.Attribute)]
            bad = [c for c in calls
                   if c in ("unlink", "remove", "rmtree", "removedirs")]
            self.assertEqual(bad, [], name)

    def test_labels_present(self):
        for name in ("shot_store.py", "capture_candidate.py",
                     "input_dispatch.py", "playback.py", "integrated.py",
                     "tetra_fast.py", "tone_internal.py",
                     "strict_json.py"):
            text = (ROOT / name).read_text()
            self.assertIn("VM_STAGING_UNMERGED", text, name)
            self.assertIn("SIMULATOR_CONTRACT_PENDING_BODY_VERIFY", text, name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
