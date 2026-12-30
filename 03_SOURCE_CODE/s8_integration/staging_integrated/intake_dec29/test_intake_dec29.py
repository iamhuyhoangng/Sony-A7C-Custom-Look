#!/usr/bin/env python3
"""S8-B intake_dec29 self-checks (synthetic only).

- verify_real_arw_jpg_pair: synthetic ARW-like+JPEG pairs at all
  8 orientations PASS; missing/fabricated MakerNote, corrupt
  JPEG, expected-SHA mismatch FAIL. Synthetic != real ARW.
- intake_gate02_runner: synthetic GO snapshot => GO; missing
  core / ABayCine token / bad CSV / failing rollback => NO-GO.
- check_liveview_playback_parity: AF deviation <=1px fit/zoom,
  LCD calibration JPEG SHA-256 100% identical.
- S8-B patch regressions mirroring QA/Critic probes: CLI-level
  --expected-sha256 / --out (QA MED-1), gate02 false-GO shapes
  (UTF-16/filename/>8MiB/concat ABayCine, stub/nested core,
  all-BLOCKED/duplicate-ID CSV, no-op rollback, planted
  staging_integrated, dangerous rollback; Critic HIGH-1/MED-4),
  pair false-PASS shapes (wrong-name manifest, orientation 0,
  no strips, garbage ICC, Model/DateTime mismatch, short SOF;
  Critic MED-2).
- S8-B re-judge regressions (Critic BLOCKED 0H/3MED): rollback
  proof gaming (self-target, integrated.py-only delete, added
  file, trivial target; MED-1), readiness CSV semantics
  (TODO/not-ready/no-cube/no-exif, negated function with ready
  status, status whitelist; MED-2), pair identity/absence
  (ILCE-7CR, CANON make, Make/Model/DateTimeOriginal absent in
  both, ARW dims absent, strip offset 0/count 1, 0-tag ICC;
  MED-3).
Locks: 0/18, REAL CAMERA NO-GO, isp_sync_gate=0.
"""
import sys

# Standalone `python3 -m unittest test_intake_dec29` inside
# intake_dec29/ must leave no __pycache__ (re-judge LOW-5):
# dont_write_bytecode covers sibling imports; this module's own
# .pyc is written before its code runs, so drop it at exit.
sys.dont_write_bytecode = True
import atexit as _atexit  # noqa: E402


def _drop_own_pyc():
    try:
        import os as _os
        _os.unlink(__cached__)
        _os.rmdir(_os.path.dirname(__cached__))
    except (OSError, NameError):
        pass


_atexit.register(_drop_own_pyc)

import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import struct  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from pathlib import Path  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import check_liveview_playback_parity as parity  # noqa: E402
import intake_gate02_runner as gate02  # noqa: E402
import verify_real_arw_jpg_pair as pair  # noqa: E402


class TestPairVerifier(unittest.TestCase):
    def test_all_8_orientations_pass(self):
        with tempfile.TemporaryDirectory() as td:
            for orient in range(1, 9):
                arw, jpg = pair.make_synthetic_pair(
                    Path(td) / f"o{orient}", orientation=orient)
                result = pair.verify_pair(arw, jpg)
                self.assertEqual(result["verdict"], "PASS",
                                 f"orient {orient}: "
                                 f"{[c for c in result['checks'] if c['status'] != 'PASS']}")
                self.assertEqual(
                    result["meta"]["arw_orientation"], orient)

    def test_missing_makernote_fails(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = pair.make_synthetic_pair(
                td, orientation=1, makernote="missing")
            self.assertEqual(pair.verify_pair(arw, jpg)["verdict"],
                             "FAIL")

    def test_fabricated_makernote_fails(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = pair.make_synthetic_pair(
                td, orientation=1, makernote="fabricated")
            result = pair.verify_pair(arw, jpg)
            self.assertEqual(result["verdict"], "FAIL")
            self.assertEqual(result["meta"]["arw_makernote"],
                             "fabricated_suspect")

    def test_corrupt_jpeg_fails(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = pair.make_synthetic_pair(td, orientation=1)
            data = jpg.read_bytes()
            jpg.write_bytes(data[:len(data) // 3])  # truncate
            self.assertEqual(pair.verify_pair(arw, jpg)["verdict"],
                             "FAIL")

    def test_expected_sha_mismatch_fails_and_immutable(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = pair.make_synthetic_pair(td, orientation=3)
            before = (pair.sha256_file(arw), pair.sha256_file(jpg))
            result = pair.verify_pair(
                arw, jpg, expected_sha={arw.name: "0" * 64})
            self.assertEqual(result["verdict"], "FAIL")
            self.assertEqual(
                before, (pair.sha256_file(arw),
                         pair.sha256_file(jpg)))


class TestGate02Runner(unittest.TestCase):
    def run_variant(self, variant):
        with tempfile.TemporaryDirectory() as td:
            snap = gate02.make_synthetic_snapshot(
                Path(td) / "snap", variant)
            return gate02.intake(snap)

    def test_go_snapshot(self):
        result = self.run_variant("go")
        self.assertEqual(result["verdict"], "GO",
                         [c for c in result["checks"] if not c["ok"]])

    def test_nogo_variants(self):
        for variant in ("missing_core", "abaycine", "bad_csv",
                        "rollback_fails"):
            result = self.run_variant(variant)
            self.assertEqual(result["verdict"], "NO-GO", variant)


class TestParity(unittest.TestCase):
    def test_parity_pass(self):
        result = parity.run_parity()
        self.assertEqual(result["verdict"], "PASS",
                         [c for c in result["checks"] if not c["ok"]])


def _cli(script, *args):
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.run(
        [sys.executable, str(HERE / script), *map(str, args)],
        capture_output=True, text=True, env=env, timeout=600)
    return proc.returncode, proc.stdout, proc.stderr


class TestPairNegativesS8BPatch(unittest.TestCase):
    """Critic MED-2 false-PASS shapes must FAIL."""

    def test_expected_sha_wrong_name_fails(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = pair.make_synthetic_pair(td, orientation=1)
            result = pair.verify_pair(
                arw, jpg, expected_sha={"OTHER.ARW": "0" * 64,
                                        "OTHER.JPG": "0" * 64})
            self.assertEqual(result["verdict"], "FAIL")
            names = [c["check"] for c in result["checks"]
                     if "expected" in c["check"]
                     and c["status"] == "FAIL"]
            self.assertEqual(len(names), 2)

    def test_orientation_zero_fails(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = pair.make_synthetic_pair(
                Path(td) / "o0", orientation=0)
            result = pair.verify_pair(arw, jpg)
            self.assertEqual(result["verdict"], "FAIL")
            self.assertEqual(result["meta"]["arw_orientation"], 0)

    def test_no_strips_fails(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = pair.make_synthetic_pair(td, orientation=1)
            data = bytearray(arw.read_bytes())
            cnt = struct.unpack_from("<H", data, 8)[0]
            for i in range(cnt):
                e = 10 + i * 12
                if struct.unpack_from("<H", data, e)[0] in (273, 279):
                    struct.pack_into("<H", data, e, 65000 + i)
            arw.write_bytes(bytes(data))
            result = pair.verify_pair(arw, jpg)
            self.assertEqual(result["verdict"], "FAIL")
            self.assertTrue(any(
                c["check"] == "arw_strip_bounds"
                and c["status"] == "FAIL" for c in result["checks"]))

    def test_garbage_icc_only_fails(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = pair.make_synthetic_pair(td, orientation=1)
            from PIL import Image
            import numpy as np
            buf = io.BytesIO()
            Image.fromarray(np.zeros((800, 1200, 3), np.uint8)).save(
                buf, "JPEG", quality=90)
            plain = buf.getvalue()
            data = jpg.read_bytes()
            ln = struct.unpack_from(">H", data, 4)[0]
            app1 = data[2:2 + 2 + ln]
            icc = b"GARBAGEICC" * 20
            app2 = (b"\xff\xe2" + struct.pack(">H", len(icc) + 16)
                    + b"ICC_PROFILE\x00\x01\x01" + icc)
            jpg.write_bytes(plain[:2] + app1 + app2 + plain[2:])
            result = pair.verify_pair(arw, jpg)
            self.assertEqual(result["verdict"], "FAIL")
            self.assertTrue(any(
                c["check"] == "jpg_icc_present"
                and c["status"] == "FAIL" for c in result["checks"]))

    def test_model_and_datetime_mismatch_fail(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = pair.make_synthetic_pair(
                Path(td) / "m", orientation=1)
            jpg.write_bytes(jpg.read_bytes().replace(
                b"ILCE-7C\x00", b"ILCE-9M\x00"))
            self.assertEqual(pair.verify_pair(arw, jpg)["verdict"],
                             "FAIL")
            arw, jpg = pair.make_synthetic_pair(
                Path(td) / "d", orientation=1)
            jpg.write_bytes(jpg.read_bytes().replace(
                b"2026:12:29 10:00:00", b"2020:01:01 00:00:00"))
            self.assertEqual(pair.verify_pair(arw, jpg)["verdict"],
                             "FAIL")

    def test_short_sof_and_icc_segment_graceful_fail(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = pair.make_synthetic_pair(
                Path(td) / "sof", orientation=1)
            data = jpg.read_bytes()
            seg = b"\xff\xc0" + struct.pack(">H", 4) + b"\x08\x00"
            jpg.write_bytes(data[:2] + seg + data[2:])
            result = pair.verify_pair(arw, jpg)  # must not raise
            self.assertEqual(result["verdict"], "FAIL")
            arw, jpg = pair.make_synthetic_pair(
                Path(td) / "icc", orientation=1)
            data = jpg.read_bytes()
            seg = (b"\xff\xe2" + struct.pack(">H", 16)
                   + b"ICC_PROFILE\x00\x01")
            jpg.write_bytes(data[:2] + seg + data[2:])
            result = pair.verify_pair(arw, jpg)  # must not raise
            self.assertEqual(result["verdict"], "FAIL")


class TestGate02FalseGoS8BPatch(unittest.TestCase):
    """Critic HIGH-1/MED-4 false-GO shapes must be NO-GO."""

    def run_variant(self, variant):
        with tempfile.TemporaryDirectory() as td:
            snap = gate02.make_synthetic_snapshot(
                Path(td) / "snap", variant)
            return gate02.intake(snap)

    def test_nogo_variants_patch(self):
        for variant in ("abaycine_utf16", "abaycine_filename",
                        "abaycine_big", "abaycine_concat",
                        "core_stubs", "core_nested",
                        "csv_all_blocked", "csv_dup_ids",
                        "rollback_noop", "planted_staging",
                        "rollback_dangerous"):
            result = self.run_variant(variant)
            self.assertEqual(result["verdict"], "NO-GO", variant)

    def test_combined_false_go_snapshot(self):
        # The exact Critic combined shape: stub core + all-BLOCKED
        # CSV + no-op rollback + UTF-16/>8MiB/filename ABayCine +
        # planted staging_integrated.
        with tempfile.TemporaryDirectory() as td:
            snap = Path(td) / "snap"
            (snap / "app").mkdir(parents=True)
            (snap / "app" / "core.py").write_text(
                "def cube(): pass\ndef exif(): pass\n")
            rows = ["id,function,status"] + [
                f"ID{i:02d},feature {i},BLOCKED"
                for i in range(1, 19)]
            (snap / "phase19_18_features_readiness.csv").write_text(
                "\n".join(rows) + "\n")
            (snap / "rollback.py").write_text("pass\n")
            (snap / "notes.txt").write_bytes(
                "ABayCine copied".encode("utf-16-le"))
            (snap / "big.txt").write_bytes(
                b"a" * (8 * 1024 * 1024 + 10) + b"ABayCine")
            (snap / "abaycine_module.py").write_text("x = 1\n")
            (snap / "staging_integrated").mkdir()
            (snap / "staging_integrated" / "integrated.py").write_text(
                "# planted\n")
            result = gate02.intake(snap)
            self.assertEqual(result["verdict"], "NO-GO")
            failed = {c["check"] for c in result["checks"]
                      if not c["ok"]}
            self.assertIn("clean_room_zero_abaycine", failed)
            self.assertIn("core_id03_surface", failed)
            self.assertIn("readiness_status_values", failed)
            self.assertIn("rollback_dry_run_temp", failed)
            self.assertIn("no_planted_staging_integrated", failed)

    def test_dangerous_patterns_cover_critic_shapes(self):
        for text in ("rm -rf /home/hatch/workspace",
                     "import shutil; shutil.rmtree('/')",
                     "import os; os.system('rm -rf /')",
                     "Path('/etc/passwd').unlink()",
                     "os.unlink('/etc/passwd')"):
            hit = [p for p in gate02.DANGEROUS
                   if re.search(p, text, re.I)]
            self.assertTrue(hit, text)

    def test_no_import_cannot_go(self):
        with tempfile.TemporaryDirectory() as td:
            snap = gate02.make_synthetic_snapshot(
                Path(td) / "snap", "go")
            self.assertEqual(
                gate02.intake(snap, do_import=False)["verdict"],
                "NO-GO")


class TestIntakeCliS8BPatch(unittest.TestCase):
    """QA MED-1: documented value-options via the real CLI."""

    def test_pair_expected_sha256_cli(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = pair.make_synthetic_pair(td, orientation=3)
            man = Path(td) / "expected.sha256"
            man.write_text("0" * 64 + f"  {arw.name}\n"
                           + pair.sha256_file(jpg)
                           + f"  {jpg.name}\n")
            rc, out, err = _cli("verify_real_arw_jpg_pair.py",
                                arw, jpg,
                                "--expected-sha256", man)
            self.assertEqual(rc, 1, err)
            self.assertEqual(json.loads(out)["verdict"], "FAIL")
            man.write_text(pair.sha256_file(arw) + f"  {arw.name}\n"
                           + pair.sha256_file(jpg)
                           + f"  {jpg.name}\n")
            rc, out, err = _cli("verify_real_arw_jpg_pair.py",
                                arw, jpg,
                                "--expected-sha256", man)
            self.assertEqual(rc, 0, err)
            self.assertEqual(json.loads(out)["verdict"], "PASS")

    def test_gate02_out_cli(self):
        with tempfile.TemporaryDirectory() as td:
            snap = gate02.make_synthetic_snapshot(
                Path(td) / "snap", "go")
            report = Path(td) / "reports" / "gate02.json"
            rc, out, err = _cli("intake_gate02_runner.py", snap,
                                "--out", report)
            self.assertEqual(rc, 0, err)
            self.assertEqual(json.loads(out)["verdict"], "GO")
            self.assertTrue(report.is_file())
            self.assertEqual(
                json.loads(report.read_text())["verdict"], "GO")


class TestGate02RejudgeS8B(unittest.TestCase):
    """Critic re-judge MED-1/MED-2 variant shapes must NO-GO."""

    def run_variant(self, variant):
        with tempfile.TemporaryDirectory() as td:
            snap = gate02.make_synthetic_snapshot(
                Path(td) / "snap", variant)
            return gate02.intake(snap)

    def test_rollback_proof_gaming_nogo(self):
        for variant in ("rollback_self_target",
                        "rollback_partial_staging",
                        "rollback_adds_file",
                        "rollback_trivial_target"):
            result = self.run_variant(variant)
            self.assertEqual(result["verdict"], "NO-GO", variant)
            failed = {c["check"] for c in result["checks"]
                      if not c["ok"]}
            self.assertIn("rollback_dry_run_temp", failed, variant)

    def test_csv_not_ready_nogo(self):
        result = self.run_variant("csv_not_ready")
        self.assertEqual(result["verdict"], "NO-GO")
        failed = {c["check"] for c in result["checks"]
                  if not c["ok"]}
        self.assertIn("readiness_status_values", failed)
        self.assertIn("readiness_id03_id07", failed)

    def test_csv_negated_function_ready_status_nogo(self):
        # Negation alone (statuses all ready) must still NO-GO.
        with tempfile.TemporaryDirectory() as td:
            snap = gate02.make_synthetic_snapshot(
                Path(td) / "snap", "go")
            csv_path = snap / "phase19_18_features_readiness.csv"
            text = csv_path.read_text()
            text = text.replace("Custom Look cube", "no cube yet")
            text = text.replace("EXIF MakerNote", "no exif yet")
            csv_path.write_text(text)
            result = gate02.intake(snap)
            self.assertEqual(result["verdict"], "NO-GO")
            failed = {c["check"] for c in result["checks"]
                      if not c["ok"]}
            self.assertIn("readiness_id03_id07", failed)
            self.assertNotIn("readiness_status_values", failed)

    def test_status_whitelist(self):
        for bad in ("TODO", "not-ready", "not_ready", "pending",
                    "WIP", "in progress", "no", "BLOCKED", "",
                    "ready pending", "3 7 exif"):
            self.assertFalse(gate02._status_ready(bad), bad)
        for good in ("ready", "intake-ready", "intake_ready",
                     "synthetic", "offline_verified", "PASS"):
            self.assertTrue(gate02._status_ready(good), good)


def _rename_tiff_tags(data, base, tags):
    """Rename TIFF tags (IFD0 + ExifIFD) to unknown ids."""
    data = bytearray(data)
    ifd0 = struct.unpack_from("<I", data, base + 4)[0]
    offsets = [ifd0]
    nxt = 65000
    for off in offsets:
        cnt = struct.unpack_from("<H", data, base + off)[0]
        for i in range(cnt):
            e = base + off + 2 + i * 12
            tag, typ = struct.unpack_from("<HH", data, e)
            if tag == 34665:  # ExifIFD pointer
                val = struct.unpack_from(
                    "<H" if typ == 3 else "<I", data, e + 8)[0]
                offsets.append(val)
            if tag in tags:
                struct.pack_into("<H", data, e, nxt)
                nxt += 1
    return bytes(data)


class TestPairRejudgeS8B(unittest.TestCase):
    """Critic re-judge MED-3 identity/absence shapes must FAIL."""

    def _pair(self, td, name):
        return pair.make_synthetic_pair(Path(td) / name,
                                        orientation=1)

    def _failed(self, result):
        return {c["check"] for c in result["checks"]
                if c["status"] == "FAIL"}

    def test_model_7cr_both_fails(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = self._pair(td, "7cr")
            for p in (arw, jpg):
                p.write_bytes(p.read_bytes().replace(
                    b"ILCE-7C\x00", b"ILCE-7CR"))
            result = pair.verify_pair(arw, jpg)
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("model_a7c", self._failed(result))

    def test_make_canon_both_fails(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = self._pair(td, "canon")
            for p in (arw, jpg):
                p.write_bytes(p.read_bytes().replace(
                    b"SONY\x00", b"CANON"))
            result = pair.verify_pair(arw, jpg)
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("make_sony", self._failed(result))

    def test_identity_absent_both_fails(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = self._pair(td, "noid")
            tags = {271, 272, 36867}  # Make/Model/DateTimeOriginal
            arw.write_bytes(_rename_tiff_tags(
                arw.read_bytes(), 0, tags))
            data = jpg.read_bytes()
            base = data.index(b"Exif\x00\x00") + 6
            jpg.write_bytes(_rename_tiff_tags(data, base, tags))
            result = pair.verify_pair(arw, jpg)
            self.assertEqual(result["verdict"], "FAIL")
            failed = self._failed(result)
            for name in ("core_Make", "core_Model",
                         "core_DateTimeOriginal",
                         "model_a7c", "make_sony"):
                self.assertIn(name, failed)

    def test_arw_dims_absent_fails(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = self._pair(td, "nodims")
            arw.write_bytes(_rename_tiff_tags(
                arw.read_bytes(), 0, {256, 257, 40962, 40963}))
            result = pair.verify_pair(arw, jpg)
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("arw_dims_present", self._failed(result))
            self.assertEqual(result["meta"]["arw_dims"],
                             [None, None])

    def test_strip_offset0_count1_fails(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = self._pair(td, "strip")
            data = bytearray(arw.read_bytes())
            cnt = struct.unpack_from("<H", data, 8)[0]
            for i in range(cnt):
                e = 10 + i * 12
                tag = struct.unpack_from("<H", data, e)[0]
                if tag == 273:
                    struct.pack_into("<HHI", data, e, 273, 3, 1)
                    struct.pack_into("<I", data, e + 8, 0)
                if tag == 279:
                    struct.pack_into("<HHI", data, e, 279, 4, 1)
                    struct.pack_into("<I", data, e + 8, 1)
            arw.write_bytes(bytes(data))
            result = pair.verify_pair(arw, jpg)
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("arw_strip_bounds", self._failed(result))

    def test_icc_zero_tag_fails(self):
        icc = bytearray(132)
        struct.pack_into(">I", icc, 0, 132)
        icc[12:16] = b"mntr"
        icc[36:40] = b"acsp"
        ok, detail = pair.icc_validate(bytes(icc))
        self.assertFalse(ok, detail)
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = self._pair(td, "icc0")
            from PIL import Image
            import numpy as np
            buf = io.BytesIO()
            Image.fromarray(np.zeros((800, 1200, 3), np.uint8)).save(
                buf, "JPEG", quality=90)
            plain = buf.getvalue()
            data = jpg.read_bytes()
            ln = struct.unpack_from(">H", data, 4)[0]
            app1 = data[2:2 + 2 + ln]
            app2 = (b"\xff\xe2"
                    + struct.pack(">H", len(icc) + 16)
                    + b"ICC_PROFILE\x00\x01\x01" + bytes(icc))
            jpg.write_bytes(plain[:2] + app1 + app2 + plain[2:])
            result = pair.verify_pair(arw, jpg)
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("jpg_icc_present", self._failed(result))


if __name__ == "__main__":
    unittest.main(verbosity=2)
