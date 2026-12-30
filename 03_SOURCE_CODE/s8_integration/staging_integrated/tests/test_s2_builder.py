#!/usr/bin/env python3
"""S2 builder tests: ENOSPC fault injection at every integrated write
boundary, LCD fuzz >=2000 sequences, corrupt/orientation/EXIF,
symlink/special names, recovery drill, rollback verifier, labelled
simulation screenshots. SIMULATOR_CONTRACT_PENDING_BODY_VERIFY.
Run from staging_integrated/: PYTHONDONTWRITEBYTECODE=1 python3 -m
unittest discover -s tests -p 'test_s2_builder.py' -v
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import capture_candidate as cap  # noqa: E402
import fault_injection  # noqa: E402
import lcd_fuzz  # noqa: E402
import recovery_drill  # noqa: E402
import rollback_staging_verifier as verifier  # noqa: E402
import shot_store as g1  # noqa: E402
from integrated import IntegratedSession  # noqa: E402

PX = np.zeros((12, 16, 3), dtype=np.uint8)
PX[:, :, 0] = 200
PX[:, :, 1] = 100


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class TestFaultInjection(unittest.TestCase):
    def test_every_write_boundary_enospc_invariants(self):
        report = fault_injection.run_matrix()
        self.assertEqual(report["violations"], [])
        self.assertEqual(report["verdict"], "PASS")
        # Every integrated op class is covered with real boundaries.
        for op in ("capture", "index_recover", "protect", "unprotect",
                   "trash", "delete_protected", "adopt_protected",
                   "store_recover"):
            self.assertGreater(report["ops"][op]["boundaries"], 0, op)
        self.assertGreaterEqual(report["total_boundaries"], 130)
        # Boundary kinds actually exercised.
        kinds = {c["boundary"]["op"]
                 for o in report["ops"].values() for c in o["cases"]}
        self.assertTrue({"open", "write", "fsync", "rename", "replace",
                         "link", "mkdir", "tmp_write"} <= kinds, kinds)

    def test_fault_matrix_deterministic(self):
        a = json.dumps(fault_injection.run_matrix(
            ("capture", "protect", "trash")), sort_keys=True)
        b = json.dumps(fault_injection.run_matrix(
            ("capture", "protect", "trash")), sort_keys=True)
        self.assertEqual(a, b)


class TestLcdFuzz(unittest.TestCase):
    def test_lcd_fuzz_2200_sequences_invariants(self):
        report = lcd_fuzz.run_fuzz(sequences=2200)
        self.assertEqual(report["violations"], [])
        self.assertEqual(report["verdict"], "PASS")
        self.assertGreaterEqual(report["stats"]["sequences"], 2000)
        self.assertGreater(report["stats"]["deletes"], 0)
        self.assertGreater(report["stats"]["modal_opens"], 0)
        self.assertGreater(report["stats"]["calibration_checks"], 0)

    def test_screenshots_labelled_simulation_deterministic(self):
        with tempfile.TemporaryDirectory() as td:
            d1, d2 = Path(td) / "a", Path(td) / "b"
            names = lcd_fuzz.make_screenshots(d1)
            lcd_fuzz.make_screenshots(d2)
            self.assertEqual(len(names), 5)
            for name in names:
                self.assertIn("simulation", name)
                p = d1 / name
                self.assertEqual(p.read_bytes()[:8],
                                 b"\x89PNG\r\n\x1a\n")
                with Image.open(p) as img:
                    self.assertEqual(img.size, (640, 480))
                self.assertEqual(sha(p), sha(d2 / name), name)


def _oriented_jpeg(path, orientation, w=40, h=24):
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    arr[:h // 2, :w // 2] = (255, 0, 0)      # TL red
    arr[:h // 2, w // 2:] = (0, 255, 0)      # TR green
    arr[h // 2:, :w // 2] = (0, 0, 255)      # BL blue
    arr[h // 2:, w // 2:] = (255, 255, 0)    # BR yellow
    exif = Image.Exif()
    exif[274] = orientation
    exif[256] = w
    exif[257] = h
    Image.fromarray(arr).save(path, format="JPEG", quality=95,
                              subsampling=0, exif=exif.tobytes())


class TestCorruptOrientationExif(unittest.TestCase):
    def test_orientations_1_to_8_dims_and_source_untouched(self):
        with tempfile.TemporaryDirectory() as td:
            for orientation in range(1, 9):
                p = Path(td) / f"o{orientation}.jpg"
                _oriented_jpeg(p, orientation)
                before = sha(p)
                sample = cap.load_oriented_rgb(p)
                self.assertEqual(sha(p), before)
                self.assertEqual(sample.source_sha256, before)
                if orientation <= 4:
                    self.assertEqual((sample.width, sample.height),
                                     (40, 24), orientation)
                else:
                    self.assertEqual((sample.width, sample.height),
                                     (24, 40), orientation)
                # Exported EXIF reset: orientation 1, corrected dims.
                exif = Image.Exif()
                exif.load(sample.exif_bytes_reset)
                self.assertEqual(exif[274], 1)
                self.assertEqual(exif[256], sample.width)
                self.assertEqual(exif[257], sample.height)
                self.assertFalse(sample.full_rgb_u8.flags.writeable)

    def test_orientation_corner_mapping(self):
        # Orientation 6: stored TL (red) displays at TR.
        # Orientation 8: stored TL displays at BL. 3: TL -> BR.
        with tempfile.TemporaryDirectory() as td:
            def corner(sample, y, x):
                px = sample.full_rgb_u8[y, x].astype(int)
                return px
            p = Path(td) / "o6.jpg"; _oriented_jpeg(p, 6)
            s = cap.load_oriented_rgb(p)
            tr = corner(s, 2, s.width - 3)
            self.assertGreater(tr[0], 150); self.assertLess(tr[1], 100)
            p = Path(td) / "o8.jpg"; _oriented_jpeg(p, 8)
            s = cap.load_oriented_rgb(p)
            bl = corner(s, s.height - 3, 2)
            self.assertGreater(bl[0], 150); self.assertLess(bl[1], 100)
            p = Path(td) / "o3.jpg"; _oriented_jpeg(p, 3)
            s = cap.load_oriented_rgb(p)
            br = corner(s, s.height - 3, s.width - 3)
            self.assertGreater(br[0], 150); self.assertLess(br[1], 100)

    def test_invalid_orientation_and_corrupt_exif_no_crash(self):
        with tempfile.TemporaryDirectory() as td:
            for orientation in (0, 9, 255):
                p = Path(td) / f"bad{orientation}.jpg"
                _oriented_jpeg(p, orientation)
                before = sha(p)
                sample = cap.load_oriented_rgb(p)  # must not crash
                self.assertEqual(sha(p), before)
                self.assertGreater(sample.width, 0)
            self.assertIsNone(cap.sanitize_exif(b"not exif at all", 10, 10))
            self.assertIsNone(cap.sanitize_exif(b"", 10, 10))
            self.assertIsNone(cap.sanitize_exif(None, 10, 10))
            self.assertIsNone(cap.sanitize_exif(b"\xff\xd8\xff", 10, 10))

    def test_corrupt_and_truncated_jpeg_typed_refusal(self):
        with tempfile.TemporaryDirectory() as td:
            for name, data in (("garbage.jpg", b"not a jpeg" * 20),
                               ("empty.jpg", b""),
                               ("trunc.jpg", None)):
                p = Path(td) / name
                if data is None:
                    _oriented_jpeg(p, 1)
                    data = p.read_bytes()[:40]
                    p.write_bytes(data)
                else:
                    p.write_bytes(data)
                before = sha(p)
                with self.assertRaises(Exception, msg=name):
                    cap.load_oriented_rgb(p)
                self.assertEqual(sha(p), before)

    def test_integrated_capture_corrupt_exif_and_orientation_reset(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = IntegratedSession(root / "exp", root / "store")
            exif = Image.Exif()
            exif[274] = 6; exif[256] = 999; exif[257] = 888
            out = s.capture(source_rgb=PX, shot_id="SIM_000001_E",
                            display_name="E.JPG",
                            record={"look_id": "stock"},
                            exif_bytes=exif.tobytes())
            with Image.open(out["export"].jpeg_path) as img:
                self.assertEqual(img.size, (16, 12))
                got = img.getexif()
                self.assertEqual(got[274], 1)
                self.assertEqual(got[256], 16)
                self.assertEqual(got[257], 12)
            # Corrupt EXIF bytes: capture still succeeds, no wrong tag.
            out = s.capture(source_rgb=PX, shot_id="SIM_000002_E",
                            display_name="E2.JPG",
                            record={"look_id": "stock"},
                            exif_bytes=b"\x00garbage-exif")
            with Image.open(out["export"].jpeg_path) as img:
                self.assertIn(img.getexif().get(274), (None, 1))

    def test_corrupt_manifest_index_meta_recovery_no_crash(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = IntegratedSession(root / "exp", root / "store")
            s.capture(source_rgb=PX, shot_id="SIM_000001_A",
                      display_name="A.JPG", record={"look_id": "stock"})
            assert s._set_protect_both("SIM_000001_A", True)
            # Corrupt exporter meta + index + store manifest of a
            # second planted shot; recovery must keep A, never crash.
            (root / "exp/protected/SIM_000001_A.json").write_bytes(b"{bad")
            report = s.exporter.recover_index()
            self.assertIn(report["action"],
                          ("quarantine_and_rebuild", "merge_orphans",
                           "report_corrupt_meta", "rebuild_missing_index"))
            s.store.recover()
            self.assertIn("SIM_000001_A", s.store.index())
            self.assertTrue(s.store.index()["SIM_000001_A"]["protect"])
            s.playback.refresh(); s.playback.render()


class TestSymlinkSpecialNames(unittest.TestCase):
    def test_sample_symlink_fifo_dir_raw_refused(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            real = root / "real.jpg"
            _oriented_jpeg(real, 1)
            raw = root / "RAW.ARW"
            raw.write_bytes(b"RAW" * 100)
            raw_sha = sha(raw)
            link = root / "link.jpg"
            os.symlink(real, link)
            raw_link = root / "alias.jpg"
            os.symlink(raw, raw_link)
            fifo = root / "fifo.jpg"
            os.mkfifo(fifo)
            for p in (link, raw_link, fifo, root, raw,
                      root / "missing.jpg"):
                with self.assertRaises(ValueError, msg=str(p)):
                    cap.load_oriented_rgb(p)
            self.assertEqual(sha(raw), raw_sha)

    def test_store_and_exporter_symlink_dirs_refused(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            outside = root / "outside"
            outside.mkdir()
            store_root = root / "store"
            store_root.mkdir()
            os.symlink(outside, store_root / "captures")
            with self.assertRaises(g1.Conflict):
                g1.ShotStore(store_root)
            exp_root = root / "exp"
            exp_root.mkdir()
            os.symlink(outside, exp_root / "captures")
            with self.assertRaises(cap.CorruptIndex):
                cap.SafeExporter(exp_root)
            self.assertEqual(list(outside.iterdir()), [])

    def test_index_symlink_quarantined_outside_untouched(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = IntegratedSession(root / "exp", root / "store")
            s.capture(source_rgb=PX, shot_id="SIM_000001_A",
                      display_name="A.JPG", record={"look_id": "stock"})
            outside = root / "outside.json"
            outside.write_bytes(b'{"sentinel": true}')
            s.exporter.index_path.rename(root / "exp" / "index.bak")
            os.symlink(outside, s.exporter.index_path)
            report = s.exporter.recover_index()
            self.assertEqual(outside.read_bytes(), b'{"sentinel": true}')
            self.assertFalse(s.exporter.index_path.is_symlink())
            recs = json.loads(s.exporter.index_path.read_bytes())["shots"]
            self.assertEqual([r["shot_id"] for r in recs],
                             ["SIM_000001_A"])
            self.assertIn(report["action"],
                          ("quarantine_and_rebuild", "merge_orphans",
                           "rebuild_missing_index"))

    def test_special_shot_ids_rejected_no_escape(self):
        bad_ids = ["../escape", "a/b", "a\\b", "has space", "uniçode",
                   "emoji😀", ".hidden", "-dash", "CON", "con.jpg",
                   "trailing.", "x" * 65, "", "new\nline", "nul\x00id",
                   "..", ".", "SIM_000001_A.jpg"]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = IntegratedSession(root / "exp", root / "store")
            for sid in bad_ids:
                with self.assertRaises(Exception, msg=repr(sid)):
                    s.capture(source_rgb=PX, shot_id=sid,
                              display_name="X.JPG",
                              record={"look_id": "stock"})
            # Nothing escaped the two store roots.
            stray = [p for p in root.iterdir()
                     if p.name not in ("exp", "store")]
            self.assertEqual(stray, [])
            self.assertEqual(s.store.index(), {})

    def test_special_display_names_are_metadata_only(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = IntegratedSession(root / "exp", root / "store")
            out = s.capture(source_rgb=PX, shot_id="SIM_000001_A",
                            display_name="../../etc/passwd.JPG",
                            record={"look_id": "stock"})
            self.assertEqual(out["manifest"]["display_name"],
                             "../../etc/passwd.JPG")
            self.assertFalse((root / "etc").exists())
            out = s.capture(source_rgb=PX, shot_id="SIM_000002_A",
                            display_name="Ảnh đẹp 😀.JPG",
                            record={"look_id": "stock"})
            self.assertIn("Ảnh", out["manifest"]["display_name"])
            for bad in ("x" * 256, "", "surrogate\ud800.JPG", None, 42):
                with self.assertRaises(Exception, msg=repr(bad)):
                    s.capture(source_rgb=PX, shot_id="SIM_000003_A",
                              display_name=bad,
                              record={"look_id": "stock"})
            self.assertNotIn("SIM_000003_A", s.store.index())

    def test_planted_special_files_recover_no_crash(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = IntegratedSession(root / "exp", root / "store")
            s.capture(source_rgb=PX, shot_id="SIM_000001_A",
                      display_name="A.JPG", record={"look_id": "stock"})
            cap_dir = root / "exp" / "captures"
            (cap_dir / "weird name (1).jpg").write_bytes(b"x")
            (cap_dir / "UPPER.JPG").write_bytes(b"x")
            (cap_dir / "double.jpg.json").write_bytes(b"{}")
            (cap_dir / ".hidden.jpg").write_bytes(b"x")
            os.symlink(root / "store", cap_dir / "SIM_000009_LINK.jpg")
            report = s.exporter.recover_index()  # never crashes
            self.assertIn("SIM_000001_A", report["recovered_shots"])
            s.store.recover()
            self.assertIn("SIM_000001_A", s.store.index())


class TestDrillAndVerifier(unittest.TestCase):
    def test_recovery_drill_deterministic_pass(self):
        with tempfile.TemporaryDirectory() as td:
            a = recovery_drill.run_drill(Path(td) / "a")
            b = recovery_drill.run_drill(Path(td) / "b")
            self.assertEqual(a, b)
            self.assertEqual(a["verdict"], "PASS")
            self.assertTrue(all(a["checks"].values()))

    def test_rollback_verifier_synthetic_tree_and_simulation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "staging"
            root.mkdir()
            for module in verifier.PRODUCT_MODULES:
                (root / module).write_text(
                    (ROOT / module).read_text())
            (root / "README.md").write_text(
                "VM_STAGING_UNMERGED SIMULATOR_CONTRACT_PENDING_BODY_"
                "VERIFY 0/18 NO-GO isp_sync_gate=0\n")
            lines = []
            for p in sorted(root.iterdir()):
                lines.append(f"{sha(p)}  ./{p.name}")
            (root / "MANIFEST.sha256").write_text("\n".join(lines) + "\n")
            report = verifier.verify(root)
            self.assertEqual(report["verdict"], "PASS", report)
            dest = Path(td) / "rollback"
            sim = verifier.simulate_rollback(root, dest)
            self.assertEqual(sim["verdict"], "PASS", sim)
            # Drift is detected: unlisted file + tampered file.
            (root / "stray.txt").write_text("stray")
            self.assertEqual(verifier.verify(root)["verdict"], "FAIL")
            (root / "stray.txt").rename(root / "stray.bak")
            (root / "README.md").write_text("tampered")
            report = verifier.verify(root)
            self.assertEqual(report["verdict"], "FAIL")
            self.assertIn("README.md", report["details"]["hash_mismatch"])


if __name__ == "__main__":
    unittest.main()
