#!/usr/bin/env python3
"""S8-B tests: Critic re-judge MED-1 residual + LOW trash collision.
S8-B patch: enumeration dilution union-of-transcodings (Critic
MED-1), stale-tmp huge-pid guard (Critic MED-3).

MED-1 residual hardened: record-only shot_id enumeration from a
strict-invalid (quarantined) index now reads the bounded scan
whole (no chunk-boundary / whitespace-gap miss) and transcodes
UTF-16/UTF-32 (BOM and BOM-less) before matching. LOW: integrated
delete with a pre-existing trash/<id> collision returns typed
False, nothing touched, instead of raising Conflict.
VM staging synthetic only. Locks: 0/18 body-verified ILCE-7C
FW 2.03; REAL CAMERA NO-GO; isp_sync_gate=0; colour freeze.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from capture_candidate import SafeExporter  # noqa: E402
from integrated import IntegratedSession  # noqa: E402

X = "SIM_000009_X"
PX = np.full((16, 16, 3), 120, np.uint8)
BODY = '{"shots":[{"shot_id":"%s","protect":true}],"broken":' % X


def enum(data: bytes):
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "index.json"
        p.write_bytes(data)
        return SafeExporter._enumerate_index_shot_ids(p)


class TestEnumerationEncodings(unittest.TestCase):
    def test_utf8_plain_and_bom(self):
        self.assertEqual(enum(BODY.encode()), [X])
        self.assertEqual(enum(b"\xef\xbb\xbf" + BODY.encode()), [X])

    def test_utf16_bom_le_be(self):
        self.assertEqual(enum(BODY.encode("utf-16")), [X])  # LE+BOM
        self.assertEqual(
            enum(b"\xfe\xff" + BODY.encode("utf-16-be")), [X])

    def test_utf32_bom_le_be(self):
        self.assertEqual(enum(BODY.encode("utf-32")), [X])  # LE+BOM
        self.assertEqual(
            enum(b"\x00\x00\xfe\xff" + BODY.encode("utf-32-be")), [X])

    def test_utf16_32_bomless(self):
        self.assertEqual(enum(BODY.encode("utf-16-le")), [X])
        self.assertEqual(enum(BODY.encode("utf-16-be")), [X])
        self.assertEqual(enum(BODY.encode("utf-32-le")), [X])
        self.assertEqual(enum(BODY.encode("utf-32-be")), [X])

    def test_whitespace_gap_and_chunk_split(self):
        # >1 KiB whitespace between key/colon/value, token placed
        # so the key straddles the old 1 MiB read-chunk boundary.
        gap = " " * 5000
        body = ('{"shot_id"' + gap + ":" + gap + '"' + X + '",bad')
        self.assertEqual(enum(body.encode()), [X])
        pad = " " * ((1 << 20) - 10)
        body2 = pad + '{"shot_id"' + gap + ':"' + X + '",bad'
        self.assertEqual(enum(body2.encode()), [X])
        # Same gap inside a UTF-16 transcoded index.
        self.assertEqual(enum(body.encode("utf-16")), [X])

    def test_pattern_inside_string_no_false_positive(self):
        body = '{"note":"\\"shot_id\\":\\"%s\\"","broken":' % X
        self.assertEqual(enum(body.encode()), [])
        self.assertEqual(enum(body.encode("utf-16")), [])

    def test_casefold_dedupe_kept(self):
        body = ('{"shot_id":"%s"}{"shot_id":"sim_000009_x"}' % X)
        self.assertEqual(enum(body.encode("utf-32")), [X])


class TestRecordOnlyTranscodedEndToEnd(unittest.TestCase):
    def test_utf16_corrupt_index_tombstones(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = SafeExporter(root / "exp")
            e.export(pixels_u8=PX, shot_id="SIM_000001_A", record={})
            idx = root / "exp" / "session_index.json"
            # Plant a strict-invalid UTF-16 index naming only X
            # (record-only, protected in the planted bytes).
            idx.write_bytes(BODY.encode("utf-16"))
            e.recover_index()
            self.assertFalse(e.delete_exported(X))
            with self.assertRaises(Exception):
                e.export(pixels_u8=PX, shot_id=X, record={})
            # Explicit unprotect is the exit, then delete converges.
            e.set_protected(X, False)
            self.assertTrue(e.delete_exported(X))


class TestTrashCollisionFalse(unittest.TestCase):
    def test_integrated_delete_trash_collision_false(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = IntegratedSession(root / "exp", root / "store")
            out = s.capture(
                source_rgb=PX, shot_id=X, display_name="x.jpg",
                record={"look_id": "stock"}, lut=None, strength=0.0,
                params=None)
            jpeg = Path(out["export"].jpeg_path)
            before = jpeg.read_bytes()
            # Plant a trash collision (empty dir is enough).
            (root / "store" / "trash" / X).mkdir(parents=True)
            self.assertFalse(s._delete_both(X))  # False, not raise
            self.assertEqual(s.last_delete_error["code"],
                             "TRASH_COLLISION")
            # Nothing touched in either store.
            self.assertEqual(jpeg.read_bytes(), before)
            self.assertIn(X, s.store.index())
            self.assertTrue(
                (root / "store" / "captures" / X / "image.jpg")
                .is_file())
            # Playback modal confirm also keeps the shot, no crash.
            s.playback.refresh()
            s.playback.key_trash()
            s.playback.key_trash()
            self.assertIn(X, s.store.index())


class TestStaleTmpSweep(unittest.TestCase):
    def test_dead_pid_tmp_quarantined_live_kept(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = SafeExporter(root / "exp")
            e.export(pixels_u8=PX, shot_id="SIM_000001_A", record={})
            cap_dir = root / "exp" / "captures"
            # A pid that cannot be alive: spawn+reap a child.
            pid = os.fork()
            if pid == 0:
                os._exit(0)
            os.waitpid(pid, 0)
            stale = cap_dir / f".cand_jpg_{pid}_1_0_abcd1234.jpg.tmp"
            stale.write_bytes(b"partial")
            live = cap_dir / \
                f".cand_jpg_{os.getpid()}_1_0_abcd1234.jpg.tmp"
            live.write_bytes(b"in-flight")
            rep = e.recover_index()
            self.assertFalse(stale.exists())
            self.assertTrue(live.exists())  # own pid: never swept
            self.assertEqual(len(rep["stale_tmps_quarantined"]), 1)
            q = list((root / "exp" / "quarantine").iterdir())
            self.assertTrue(any("stale-tmp" in x.name for x in q))
            # Idempotent: second recover sweeps nothing new.
            rep2 = e.recover_index()
            self.assertEqual(rep2["stale_tmps_quarantined"], [])


class TestEnumerationDilutionS8BPatch(unittest.TestCase):
    """Critic MED-1: diluted/mixed encodings must not enumerate []."""

    def test_cjk_dilution_utf16_32_le_be(self):
        self.assertEqual(
            enum(("漢" * 3000 + BODY).encode("utf-16-le")), [X])
        self.assertEqual(
            enum(("漢" * 3000 + BODY).encode("utf-16-be")), [X])
        self.assertEqual(
            enum(("漢" * 2000 + BODY).encode("utf-32-le")), [X])
        self.assertEqual(
            enum(("漢" * 2000 + BODY).encode("utf-32-be")), [X])

    def test_mixed_prefix_any_alignment(self):
        mixed = b'{"note":"' + b"a" * 5000 + b'",' \
            + BODY[1:].encode("utf-16-le")
        self.assertEqual(enum(mixed), [X])
        mixed_odd = b'{"note":"' + b"a" * 5001 + b'",' \
            + BODY[1:].encode("utf-16-le")
        self.assertEqual(enum(mixed_odd), [X])
        self.assertEqual(enum(b"xyz" + BODY.encode("utf-32-le")),
                         [X])
        self.assertEqual(enum(b"xy" + BODY.encode("utf-32-be")),
                         [X])

    def test_diluted_index_tombstone_e2e(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = SafeExporter(root / "exp")
            e.export(pixels_u8=PX, shot_id="SIM_000001_A",
                     record={})
            idx = root / "exp" / "session_index.json"
            idx.write_bytes(("漢" * 3000 + BODY).encode("utf-16-le"))
            e.recover_index()
            self.assertFalse(e.delete_exported(X))
            with self.assertRaises(Exception):
                e.export(pixels_u8=PX, shot_id=X, record={})


class TestStaleTmpHugePidS8BPatch(unittest.TestCase):
    """Critic MED-3: huge planted pid must not crash recovery."""

    def test_huge_pid_tmp_kept_no_crash(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = SafeExporter(root / "exp")
            e.export(pixels_u8=PX, shot_id="SIM_000001_A",
                     record={})
            huge = (root / "exp" / "captures"
                    / ".cand_jpg_99999999999999999999_1_0_"
                      "abcd1234.jpg.tmp")
            huge.write_bytes(b"partial")
            rep = e.recover_index()  # OverflowError before patch
            self.assertTrue(huge.exists())  # cannot prove dead: keep
            self.assertEqual(rep["stale_tmps_quarantined"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
