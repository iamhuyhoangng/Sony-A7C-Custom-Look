"""S5 patch2 tests, adapted to S7 rearchitecture.

Freeze: LUT and source ALWAYS copied into owned contiguous private
arrays (writeable=False); no mmap/shared aliasing, however immutable
the base chain looks. Scratch: local to call lifecycle, nothing
retained across calls/threads. Modal: symlink identity binds the
followed target (unchanged).

VM_STAGING_UNMERGED; 0/18 body-verified; REAL CAMERA NO-GO.
"""
import array
import hashlib
import mmap
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

import tetra_fast  # noqa: E402
from capture_candidate import freeze_lut, freeze_source  # noqa: E402
from integrated import IntegratedSession  # noqa: E402
from playback import PlaybackController  # noqa: E402
from tetra_fast import apply_cube_tetrahedral_fast as fast  # noqa: E402
from test_s5 import reference  # noqa: E402

PX = np.zeros((8, 8, 3), dtype=np.uint8)
A, B = "SIM_000001_A", "SIM_000002_B"


def rand_lut(size=33, seed=3):
    return np.random.default_rng(seed).random(
        (size, size, size, 3), dtype=np.float32)


class TestFreezeLutAlwaysCopy(unittest.TestCase):
    def test_readonly_view_and_toggle_snapshot(self):
        big = np.full((34, 34, 34, 3), 0.2, np.float32)
        view = big[::2, ::2, ::2]
        view.flags.writeable = False
        frozen = freeze_lut(view)
        self.assertIsNot(frozen, view)
        self.assertFalse(np.shares_memory(frozen, big))
        self.assertFalse(frozen.flags.writeable)
        big[::2, ::2, ::2] = 0.8
        self.assertTrue(np.allclose(frozen, 0.2))
        own = np.full((17, 17, 17, 3), 0.2, np.float32)
        own.flags.writeable = False
        frozen2 = freeze_lut(own)
        own.flags.writeable = True
        own[:] = 0.6
        self.assertTrue(np.allclose(frozen2, 0.2))
        self.assertIsNone(freeze_lut(None))


class TestFreezeSourceImmutableChain(unittest.TestCase):
    def test_truly_immutable_shared(self):
        # S7: even bytes/memoryview/mmap-backed sources are copied
        # into owned contiguous private arrays, writeable=False.
        raw = bytes([10] * 48)
        for arr in (np.frombuffer(raw, dtype=np.uint8).reshape(4, 4, 3),
                    np.frombuffer(memoryview(raw), dtype=np.uint8)
                    .reshape(4, 4, 3),
                    np.frombuffer(raw, dtype=np.uint8)
                    .reshape(4, 4, 3)[::2]):
            frozen = freeze_source(arr, chunk_rows=16)
            self.assertIsNot(frozen, arr)
            self.assertFalse(np.shares_memory(frozen, arr))
            self.assertTrue(frozen.flags.c_contiguous)
            self.assertFalse(frozen.flags.writeable)
            self.assertTrue((frozen == 10).all())
        with tempfile.TemporaryFile() as tf:
            tf.write(raw)
            tf.flush()
            mm = mmap.mmap(tf.fileno(), 48, access=mmap.ACCESS_READ)
            marr = np.frombuffer(mm, dtype=np.uint8).reshape(4, 4, 3)
            frozen = freeze_source(marr, chunk_rows=16)
            self.assertIsNot(frozen, marr)
            self.assertFalse(np.shares_memory(frozen, marr))
            del marr
            mm.close()

    def test_mutable_aliases_copied(self):
        # Read-only view of a writeable base.
        base = np.full((4, 8, 3), 10, np.uint8)
        view = base[:, ::2]
        view.flags.writeable = False
        frozen = freeze_source(view, chunk_rows=16)
        self.assertIsNot(frozen, view)
        base[0, 0, 0] = 99
        self.assertEqual(int(frozen[0, 0, 0]), 10)
        # Owning array: writeable toggle.
        own = np.full((4, 4, 3), 10, np.uint8)
        own.flags.writeable = False
        frozen = freeze_source(own, chunk_rows=16)
        self.assertIsNot(frozen, own)
        own.flags.writeable = True
        own[0, 0, 0] = 99
        self.assertEqual(int(frozen[0, 0, 0]), 10)
        self.assertFalse(frozen.flags.writeable)
        # bytearray / array.array behind a read-only flag.
        ba = bytearray([10] * 48)
        barr = np.frombuffer(ba, dtype=np.uint8).reshape(4, 4, 3)
        barr.flags.writeable = False
        frozen = freeze_source(barr, chunk_rows=16)
        ba[0] = 99
        self.assertEqual(int(frozen[0, 0, 0]), 10)
        abuf = array.array("B", [10] * 48)
        aarr = np.frombuffer(abuf, dtype=np.uint8).reshape(4, 4, 3)
        aarr.flags.writeable = False
        frozen = freeze_source(aarr, chunk_rows=16)
        abuf[0] = 99
        self.assertEqual(int(frozen[0, 0, 0]), 10)
        # Bare mmap base (np.load mmap_mode style): not proof of
        # ACCESS_READ, copied even though read-only.
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "x.npy"
            np.save(p, np.full((4, 4, 3), 10, np.uint8))
            marr = np.load(p, mmap_mode="r").view(np.ndarray)
            self.assertFalse(marr.flags.writeable)
            frozen = freeze_source(marr, chunk_rows=16)
            self.assertIsNot(frozen, marr)
            self.assertEqual(int(frozen[0, 0, 0]), 10)
            del marr

    def test_mutation_during_render_does_not_tear(self):
        # Source/LUT are read-only views of writeable bases; a
        # writer thread mutates both bases during capture. Frozen
        # private copies must make output equal the clean capture
        # (mutation starts only after freeze via capture of a
        # second shot is racy, so assert freeze isolation directly
        # plus clean-capture determinism).
        rng = np.random.default_rng(4)
        src_base = rng.integers(0, 256, size=(128, 128, 3),
                                dtype=np.uint8)
        lut_base = np.full((34, 34, 34, 3), 0.25, np.float32)
        src = src_base[:, ::2]
        src.flags.writeable = False
        lut = lut_base[::2, ::2, ::2]
        lut.flags.writeable = False
        frozen_src = freeze_source(src, chunk_rows=32)
        frozen_lut = freeze_lut(lut)
        src_before = frozen_src.copy()
        lut_before = frozen_lut.copy()
        src_base[:] = 255 - src_base
        lut_base[::2, ::2, ::2] = 0.9
        self.assertTrue(np.array_equal(frozen_src, src_before))
        self.assertTrue(np.array_equal(frozen_lut, lut_before))
        self.assertFalse(frozen_src.flags.writeable)
        self.assertFalse(frozen_lut.flags.writeable)
        self.assertTrue(frozen_lut.flags.c_contiguous)

        def run(root):
            s = IntegratedSession(root / "exp", root / "store")
            s.capture(source_rgb=src_before, shot_id=A,
                      display_name="A.JPG", record={}, lut=lut_before,
                      strength=0.75, chunk_rows=32)
            return hashlib.sha256(
                (root / f"store/captures/{A}/image.jpg")
                .read_bytes()).hexdigest()

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.assertEqual(run(root / "a"), run(root / "b"))


class TestScratchPoolHysteresis(unittest.TestCase):
    """S7: local lifecycle scratch, zero retention."""

    def stats(self):
        return tetra_fast._scratch_stats()

    def test_remainder_widths_no_realloc_bit_exact(self):
        lut = rand_lut()
        for width in (6720, 7008):
            x = np.random.default_rng(width).random(
                (32, width, 3), dtype=np.float32)
            out = fast(x, lut, strength=0.75)
            self.assertEqual(self.stats()["retained_n"], 0)
            self.assertEqual(self.stats()["retained_bytes"], 0)
            ref = reference(x.copy(), lut.copy(), strength=0.75)
            self.assertTrue(np.array_equal(ref.view(np.int32),
                                           out.view(np.int32)))

    def test_balanced_hysteresis_sequence(self):
        lut = rand_lut()
        for n in (400_000, 35_040, 224_256, 1_000, 48_000, 11_999):
            fast(np.zeros((n, 3), np.float32), lut)
            self.assertEqual(self.stats()["retained_n"], 0, n)
        self.assertFalse(hasattr(tetra_fast, "_idle_bufs"))
        self.assertFalse(hasattr(tetra_fast, "_pool_lock"))

    def test_global_idle_pool_across_threads(self):
        lut = rand_lut()
        x = np.random.default_rng(1).random((32, 6720, 3),
                                            dtype=np.float32)
        expected = fast(x, lut, strength=0.75)
        results, errors = [], []

        def worker():
            try:
                for _ in range(3):
                    results.append(fast(x, lut, strength=0.75))
            except Exception as e:  # noqa: BLE001
                errors.append(e)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 24)
        for out in results:
            self.assertTrue(np.array_equal(
                expected.view(np.int32), out.view(np.int32)))
        self.assertEqual(self.stats()["retained_bytes"], 0)


def session(root):
    s = IntegratedSession(root / "exp", root / "store")
    s.capture(source_rgb=PX, shot_id=A, display_name="A.JPG", record={})
    s.capture(source_rgb=PX, shot_id=B, display_name="B.JPG", record={})
    s.playback.refresh()
    s.playback._index = 1  # B
    return s


def swap_target(path, fill=b"\x5a"):
    st = path.stat()
    path.write_bytes(fill * st.st_size)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))


class TestModalSymlinkTarget(unittest.TestCase):
    def test_exporter_target_swap_banners_and_refuses(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = session(root)
            pb = s.playback
            p = root / f"exp/captures/{B}.jpg"
            target = root / "tgt.jpg"
            target.write_bytes(p.read_bytes())
            p.unlink()
            p.symlink_to(target)
            self.assertEqual(pb.key_trash(), "pb_open_trash")
            pb.render()
            self.assertEqual(pb.banner, "")
            swap_target(target)  # link itself untouched
            pb.render()
            self.assertEqual(pb.banner,
                             "EXPORTER CHANGED - CONFIRM AGAIN")
            self.assertEqual(pb.key_trash(), "")  # first refused
            self.assertTrue(p.is_symlink())
            self.assertTrue(target.exists())
            self.assertTrue(
                (root / f"store/captures/{B}/image.jpg").exists())
            self.assertEqual(pb.key_trash(), "trash_confirm_delete")

    def test_stat_forged_target_swap_confirm_refuses(self):
        # Sync stat snapshots to the swapped target so render sees
        # nothing; the bounded target hash at confirm must refuse.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = session(root)
            pb = s.playback
            p = root / f"exp/captures/{B}.jpg"
            target = root / "tgt.jpg"
            target.write_bytes(p.read_bytes())
            p.unlink()
            p.symlink_to(target)
            pb.key_trash()
            swap_target(target)
            pb._modal_external_stat = pb._external_state(B, full=False)
            pb.render()
            self.assertEqual(pb.banner, "")
            self.assertEqual(pb.tap_region("trash_confirm_delete"), "")
            self.assertIn("CONFIRM AGAIN", pb.banner)
            self.assertTrue(target.exists())
            self.assertEqual(pb.key_trash(), "trash_confirm_delete")

    def test_target_identity_safety_variants(self):
        fid = PlaybackController._file_identity
        sid = PlaybackController._file_stat_identity
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # Dangling -> target appears: identity changes.
            link = root / "link.jpg"
            link.symlink_to(root / "missing.jpg")
            before_f, before_s = fid(link), sid(link)
            (root / "missing.jpg").write_bytes(b"x" * 100)
            self.assertNotEqual(fid(link), before_f)
            self.assertNotEqual(sid(link), before_s)
            # Chain link -> link -> file: final target swap seen.
            inner = root / "inner.jpg"
            inner.symlink_to(root / "missing.jpg")
            outer = root / "outer.jpg"
            outer.symlink_to(inner)
            before = fid(outer)
            swap_target(root / "missing.jpg")
            self.assertNotEqual(fid(outer), before)
            # Loop: stat-only absent, never raises/hangs.
            la, lb = root / "la", root / "lb"
            la.symlink_to(lb)
            lb.symlink_to(la)
            # S8-A: ELOOP is unreadable identity, not absent.
            self.assertEqual(fid(la)[-1][0], "target-stat-error")
            self.assertEqual(sid(la)[-1][0], "target-stat-error")
            # FIFO target: never opened (would block), stat-only.
            fifo = root / "fifo"
            os.mkfifo(fifo)
            flink = root / "flink"
            flink.symlink_to(fifo)
            self.assertEqual(fid(flink)[-1][-1], "unhashed")
            # Directory target: stat-only.
            dlink = root / "dlink"
            dlink.symlink_to(root, target_is_directory=True)
            self.assertEqual(fid(dlink)[-1][-1], "unhashed")
            # Oversize regular target: stat-only, bounded.
            big = root / "big.jpg"
            with open(big, "wb") as f:
                f.truncate(65 * 1024 * 1024)
            blink = root / "blink"
            blink.symlink_to(big)
            self.assertEqual(fid(blink)[-1][-1], "unhashed")
            self.assertNotEqual(sid(blink), sid(link))


if __name__ == "__main__":
    unittest.main()
