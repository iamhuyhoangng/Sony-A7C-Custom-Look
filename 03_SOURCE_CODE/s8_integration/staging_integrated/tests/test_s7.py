#!/usr/bin/env python3
"""S7 rearchitecture tests (VM staging, synthetic only).

S5: no mmap/shared aliasing, owned private copies writeable=False,
tetra_fast internal (no caller callback/buffer/override), local
lifecycle scratch (no shared pool), chunk rows {16,32,48,64}
default 32 typed error.
S4: one strict JSON parser (duplicate keys all depths, NaN/Infinity,
bool-as-int, string epoch, overflow, size bounds); invalid =>
FAIL-SAFE PROTECT, delete refused, structured quarantine event,
zero-unlink; epoch sanitize never crashes.
Locks: 0/18 body-verified; REAL CAMERA NO-GO; isp_sync_gate=0.
"""
import inspect
import json
import mmap
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import capture_candidate as cap  # noqa: E402
import integrated as integ  # noqa: E402
import strict_json as sj  # noqa: E402
import tetra_fast  # noqa: E402
import tone_internal  # noqa: E402
from capture_candidate import (  # noqa: E402
    InvalidChunkRows, SafeExporter, freeze_lut, freeze_params,
    freeze_source, render_chunked, validate_chunk_rows)
from shot_store import ShotStore  # noqa: E402

A, B = "SIM_000001_A", "SIM_000002_B"
PX = np.full((16, 16, 3), 120, np.uint8)
LUT = np.zeros((2, 2, 2, 3), np.float32)


def export_pair(root, sid=A, protect=True):
    e = SafeExporter(root / "exp")
    e.export(pixels_u8=PX, shot_id=sid, record={"look_id": "stock"})
    if protect:
        e.set_protected(sid, True)
    return e


class TestStrictParser(unittest.TestCase):
    def parse(self, raw):
        return sj.parse_strict_json_bytes(raw, max_bytes=1 << 20)

    def test_duplicate_keys_all_depths(self):
        for raw in (b'{"a":1,"a":2}',
                    b'{"a":{"b":1,"b":2}}',
                    b'{"a":[{"b":1,"b":2}]}',
                    b'[{"x":1},{"x":2,"x":3}]'):
            with self.assertRaises(sj.StrictJsonError, msg=raw):
                self.parse(raw)
        self.assertEqual(self.parse(b'{"a":{"b":1}}'), {"a": {"b": 1}})

    def test_constants_and_overflow(self):
        for raw in (b'{"a":NaN}', b'{"a":Infinity}', b'{"a":-Infinity}',
                    b'{"a":1e999}', b'{"a":123456789012345678901234567890}',
                    b'{"a":1e309}'):
            with self.assertRaises(sj.StrictJsonError, msg=raw):
                self.parse(raw)
        # epoch MAX+1 parses (19-digit cap) then schema-sanitises.
        self.assertEqual(self.parse(b'{"e":1000000000000000001}'),
                         {"e": 10 ** 18 + 1})

    def test_size_depth_token_bounds(self):
        with self.assertRaises(sj.StrictJsonError):
            sj.parse_strict_json_bytes(b'{"a":"' + b'x' * 100 + b'"}',
                                       max_bytes=32)
        with self.assertRaises(sj.StrictJsonError):
            sj.parse_strict_json_bytes(b'[' * 100 + b']' * 100,
                                       max_bytes=1 << 20, max_depth=10)
        with self.assertRaises(sj.StrictJsonError):
            sj.parse_strict_json_bytes(b'[1,2,3,4,5]',
                                       max_bytes=1 << 20, max_tokens=3)

    def test_epoch_sanitize_no_crash(self):
        for bad in (True, False, "5", 5.0, -1, 10 ** 18 + 1, None,
                    [], {}, 10 ** 40):
            self.assertEqual(sj.sanitize_epoch(bad), 0, repr(bad))
            self.assertFalse(sj.epoch_valid(bad), repr(bad))
        for good in (0, 1, 10 ** 18):
            self.assertEqual(sj.sanitize_epoch(good), good)
            self.assertTrue(sj.epoch_valid(good))


class TestFailSafeProtect(unittest.TestCase):
    def test_duplicate_key_index_protects_all_delete_refused(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = export_pair(root, A, protect=True)
            e.export(pixels_u8=PX, shot_id=B,
                     record={"look_id": "stock"})
            idx = root / "exp/session_index.json"
            data = json.loads(idx.read_text())
            # Duplicate-key index carrying protect evidence for A;
            # strict parser rejects, salvage must NOT run: both A
            # and B become fail-safe protected, zero-unlink.
            raw = json.dumps(data).encode()
            raw = raw.replace(b'"shots":', b'"shots":[],"shots":', 1)
            idx.write_bytes(raw)
            report = e.recover_index()
            self.assertEqual(report["action"], "quarantine_and_rebuild")
            self.assertEqual(sorted(report["fail_safe_protected"]),
                             [A, B])
            events = report["quarantine_events"]
            self.assertTrue(any(
                ev.get("fail_safe_protect") and ev.get("zero_unlink")
                for ev in events), events)
            self.assertFalse(e.delete_exported(A))
            self.assertFalse(e.delete_exported(B))
            self.assertTrue((root / f"exp/protected/{A}.jpg").is_file())
            self.assertTrue((root / f"exp/protected/{B}.jpg").is_file())
            # Explicit unprotect is the deterministic exit.
            self.assertFalse(e.set_protected(B, False)["protect"])
            self.assertTrue(e.delete_exported(B))

    def test_corrupt_index_and_strict_invalid_meta(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = export_pair(root, A, protect=False)
            (root / f"exp/captures/{A}.json").write_bytes(
                b'{"shot_id":"' + A.encode() +
                b'","protect":true,"protect":false}')
            (root / "exp/session_index.json").write_bytes(b"{torn")
            report = e.recover_index()
            self.assertIn(A, report["fail_safe_protected"])
            self.assertFalse(e.delete_exported(A))
            self.assertTrue(report["quarantine_events"])

    def test_oversize_index_fail_safe(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            e = export_pair(root, A, protect=False)
            (root / "exp/session_index.json").write_bytes(
                b'{"shots":[]}' + b' ' * (5 * 1024 * 1024))
            report = e.recover_index()
            self.assertIn(A, report["fail_safe_protected"])
            self.assertFalse(e.delete_exported(A))

    def test_store_strict_invalid_manifest_delete_refused(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            store = ShotStore(root / "store")
            store.capture(A, "a.jpg", b"\xff\xd8\xff\xd9",
                          {"look_id": "stock"}, protect=True)
            man = root / f"store/captures/{A}/manifest.json"
            raw = man.read_bytes().replace(
                b'"protect": true', b'"protect": true, "protect": false')
            man.write_bytes(raw)
            self.assertFalse(store.delete(A))
            self.assertTrue(man.is_file())
            self.assertTrue(any(
                ev.get("event") == "fail_safe_protect"
                for ev in store.last_recovery_errors))
            index = store.recover()
            self.assertNotIn(A, index)  # quarantined, zero-unlink
            self.assertTrue(list((root / "store/quarantine").glob("*")))

    def test_invalid_epoch_sanitized_protect_preserved(self):
        for bad in ("7", True, 7.5, -3, 10 ** 18 + 1):
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                e = export_pair(root, A, protect=True)
                mp = root / f"exp/protected/{A}.json"
                m = json.loads(mp.read_text())
                m["protect_epoch"] = bad
                mp.write_text(json.dumps(m))
                report = e.recover_index()  # never crashes
                self.assertIn(A, report["epoch_sanitized"], repr(bad))
                self.assertTrue(e.exported_record(A)["protect"])
                self.assertFalse(e.delete_exported(A))


class TestOwnership(unittest.TestCase):
    def test_freeze_source_always_private_copy(self):
        src = np.arange(64 * 64 * 3, dtype=np.uint8).reshape(64, 64, 3)
        for cand in (src, src[:, ::-1],
                     np.frombuffer(src.tobytes(), np.uint8)
                     .reshape(64, 64, 3)):
            frozen = freeze_source(cand, chunk_rows=16)
            self.assertTrue(frozen.flags.c_contiguous)
            self.assertFalse(frozen.flags.writeable)
            self.assertFalse(np.shares_memory(frozen, src))
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "src.bin"
            p.write_bytes(src.tobytes())
            with open(p, "r+b") as f, mmap.mmap(
                    f.fileno(), 0) as mm:
                view = np.frombuffer(mm, np.uint8).reshape(64, 64, 3)
                frozen = freeze_source(view, chunk_rows=16)
                self.assertFalse(np.shares_memory(frozen, view))
                mm[:] = b"\x00" * len(mm)
                self.assertTrue(np.array_equal(frozen, src))
                del view

    def test_freeze_lut_private_copy_writeable_false(self):
        lut = np.random.default_rng(3).random((33, 33, 33, 3)) \
            .astype(np.float32)
        frozen = freeze_lut(lut)
        self.assertTrue(frozen.flags.c_contiguous)
        self.assertFalse(frozen.flags.writeable)
        self.assertFalse(np.shares_memory(frozen, lut))
        lut[:] = 0
        self.assertNotEqual(float(frozen.max()), 0.0)

    def test_no_injection_surface(self):
        for fn in (render_chunked, integ.IntegratedSession.capture,
                   cap.CaptureCore.capture, cap.CaptureCore.__init__):
            params = inspect.signature(fn).parameters
            for banned in ("apply_cube_fn", "tone_fn", "out_buffer",
                           "progress_cb", "zero_copy_stock", "pool"):
                self.assertNotIn(banned, params, fn)
        self.assertFalse(hasattr(cap, "BufferPool"))
        stats = tetra_fast._scratch_stats()
        self.assertEqual(stats["retained_n"], 0)
        self.assertEqual(stats["retained_bytes"], 0)

    def test_params_plain_data_only(self):
        self.assertFalse(freeze_params(None).has_tone_deltas())
        frozen = freeze_params({"contrast": 5, "exposure_ev": 0.5})
        self.assertIsInstance(frozen, tone_internal.ToneParams)
        with self.assertRaises(TypeError):
            freeze_params(object())
        with self.assertRaises((TypeError, ValueError)):
            freeze_params({"contrast": True})
        with self.assertRaises(ValueError):
            freeze_params({"contrast": 51})

    def test_chunk_contract(self):
        self.assertEqual(cap.ALLOWED_CHUNK_ROWS, (16, 32, 48, 64))
        self.assertEqual(cap.DEFAULT_CHUNK_ROWS, 32)
        for good in (16, 32, 48, 64):
            self.assertEqual(validate_chunk_rows(good), good)
        for bad in (0, 8, 128, 256, -32, True, "32", 32.0, None):
            with self.assertRaises(InvalidChunkRows, msg=repr(bad)):
                validate_chunk_rows(bad)
            with self.assertRaises(InvalidChunkRows, msg=repr(bad)):
                render_chunked(PX, lut=None, strength=1.0,
                               params=None, chunk_rows=bad)
        err = None
        try:
            validate_chunk_rows(128)
        except InvalidChunkRows as e:
            err = e.to_dict()
        self.assertEqual(err["allowed"], [16, 32, 48, 64])

    def test_chunk_bit_exact_and_fresh_output(self):
        src = np.random.default_rng(5).integers(
            0, 256, (96, 80, 3), dtype=np.uint8)
        outs = [render_chunked(src, lut=LUT, strength=0.75,
                               params={"contrast": 5}, chunk_rows=r)
                for r in cap.ALLOWED_CHUNK_ROWS]
        for out in outs[1:]:
            self.assertTrue(np.array_equal(outs[0], out))
        outs[0][:] = 0
        again = render_chunked(src, lut=LUT, strength=0.75,
                               params={"contrast": 5}, chunk_rows=32)
        self.assertFalse(np.array_equal(outs[0], again))
        self.assertFalse(np.shares_memory(outs[0], again))


class TestS7SmallPatch(unittest.TestCase):
    """Critic S7 HIGH-2/HIGH-3/MED-4 regression (one small patch)."""

    def test_cancel_event_exact_threading_event_only(self):
        src = np.full((64, 16, 3), 40, np.uint8)

        class Mutating:
            def __init__(self):
                self.n = 0
            def is_set(self):
                self.n += 1
                if self.n == 2:
                    src[:] = 200
                return False

        class SubEvent(threading.Event):
            pass

        for bad in (Mutating(), SubEvent(), object(), 1, "x"):
            with self.assertRaises(TypeError, msg=repr(bad)):
                freeze_source(src, chunk_rows=16, cancel_event=bad)
            with self.assertRaises(TypeError, msg=repr(bad)):
                render_chunked(src, lut=None, strength=1.0,
                               cancel_event=bad)
        self.assertTrue((src == 40).all())  # callback never ran
        ev = threading.Event()
        frozen = freeze_source(src, chunk_rows=16, cancel_event=ev)
        self.assertTrue((frozen == 40).all())
        ev.set()  # cancel semantics preserved
        with self.assertRaises(cap.CaptureCancelled):
            freeze_source(src, chunk_rows=16, cancel_event=ev)
        with self.assertRaises(cap.CaptureCancelled):
            render_chunked(src, lut=None, strength=1.0,
                           cancel_event=ev)

    def test_nonregular_no_index_authority_fail_safe(self):
        # meta/jpeg symlink/FIFO/dir in captures/, no index: tombstone,
        # delete refused, explicit unprotect exit, zero-unlink.
        for kind in ("meta", "jpeg"):
            for shape in ("symlink", "fifo", "dir"):
                with tempfile.TemporaryDirectory() as td:
                    root = Path(td)
                    exp = root / "exp"
                    (exp / "captures").mkdir(parents=True)
                    (exp / "protected").mkdir()
                    victim = root / "victim"
                    victim.write_bytes(b"victim-bytes")
                    meta = {"shot_id": A, "protect": False,
                            "jpeg_rel": f"captures/{A}.jpg",
                            "meta_rel": f"captures/{A}.json",
                            "protect_epoch": 0, "width": 16,
                            "height": 16}
                    if kind == "meta":
                        (exp / f"captures/{A}.jpg").write_bytes(b"jpeg")
                        other = exp / f"captures/{A}.json"
                    else:
                        (exp / f"captures/{A}.json").write_text(
                            json.dumps(meta))
                        other = exp / f"captures/{A}.jpg"
                    if shape == "symlink":
                        os.symlink(victim, other)
                    elif shape == "fifo":
                        os.mkfifo(other)
                    else:
                        other.mkdir()
                    e = SafeExporter(exp)
                    report = e.recover_index()
                    self.assertIn(A, report["fail_safe_protected"],
                                  (kind, shape, report))
                    self.assertFalse(e.delete_exported(A), (kind, shape))
                    self.assertEqual(victim.read_bytes(), b"victim-bytes")
                    # explicit unprotect is the only exit
                    e.set_protected(A, False)
                    self.assertTrue(e.delete_exported(A), (kind, shape))
                    self.assertEqual(victim.read_bytes(), b"victim-bytes")

    def test_read_strict_json_file_oserror_structured(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            f = root / "x.json"
            f.write_text('{"a": 1}')
            real_open = os.open

            def eloop(path, flags, *a, **k):
                raise OSError(40, "Too many levels of symbolic links")

            def eacces(path, flags, *a, **k):
                raise PermissionError(13, "Permission denied")

            for fake in (eloop, eacces):
                sj.os.open = fake
                try:
                    with self.assertRaises(sj.StrictJsonError) as cm:
                        sj.read_strict_json_file(f, max_bytes=1 << 20)
                    self.assertEqual(cm.exception.reason, "unreadable")
                finally:
                    sj.os.open = real_open
            self.assertEqual(
                sj.read_strict_json_file(f, max_bytes=1 << 20),
                {"a": 1})


if __name__ == "__main__":
    unittest.main(verbosity=2)
