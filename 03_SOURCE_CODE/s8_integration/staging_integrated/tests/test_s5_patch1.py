"""S5 patch1 tests (critic HIGH1/HIGH2/MED).

HIGH1: detached non-contiguous read-only LUT cache stale -- no LUT
cache at all; base mutation / writeable-toggle / F-order view must
be seen on the next call exactly as the baseline sees it.
HIGH2: scratch capped by internal tiling (chunk128/256 retain the
chunk32 scratch), shrink after a large call, bit-exact across tiles.
MED: modal render/pointer-context stat identity (no JPEG hash, no
store index scan); open/confirm full-hash gate unchanged, incl.
stat-forged content swaps (ABA) refusing the first confirm.

VM_STAGING_UNMERGED; 0/18 body-verified; REAL CAMERA NO-GO.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

import tetra_fast  # noqa: E402
from capture_candidate import render_chunked  # noqa: E402
from integrated import IntegratedSession  # noqa: E402
from tetra_fast import apply_cube_tetrahedral_fast as fast  # noqa: E402
from test_s5 import reference  # noqa: E402

PX = np.zeros((8, 8, 3), dtype=np.uint8)
A, B = "SIM_000001_A", "SIM_000002_B"


def rand_lut(size=33, seed=3):
    return np.random.default_rng(seed).random(
        (size, size, size, 3), dtype=np.float32)


class TestHigh1DetachedReadonlyLut(unittest.TestCase):
    def test_detached_noncontiguous_readonly_base_mutation_seen(self):
        x = np.full((4, 4, 3), 0.5, np.float32)
        big = np.full((34, 34, 34, 3), 0.2, np.float32)
        view = big[::2, ::2, ::2]
        view.flags.writeable = False
        self.assertFalse(view.flags.c_contiguous)
        self.assertTrue(big.flags.writeable)
        self.assertTrue(np.allclose(fast(x, view, strength=1.0), 0.2))
        big[::2, ::2, ::2] = 0.8  # mutate through the writeable base
        out = fast(x, view, strength=1.0)
        self.assertTrue(np.allclose(out, 0.8),
                        f"stale cached LUT: {out[0, 0]}")
        # And bit-exact vs reference on the mutated values.
        ref = reference(x.copy(), np.ascontiguousarray(view).copy(),
                        strength=0.75)
        got = fast(x.copy(), view, strength=0.75)
        self.assertTrue(np.array_equal(ref.view(np.int32),
                                       got.view(np.int32)))

    def test_fortran_and_toggle_and_flat_views_seen(self):
        x = np.full((3, 5, 3), 0.4, np.float32)
        base = np.full((17, 17, 17, 3), 0.2, np.float32)
        fview = np.asfortranarray(base)
        fview.flags.writeable = False
        self.assertTrue(np.allclose(fast(x, fview, strength=1.0), 0.2))
        base[:] = 0.7
        # fview is a copy (asfortranarray), so it must still read 0.2;
        # a transposed view of a writeable base must read current.
        self.assertTrue(np.allclose(fast(x, fview, strength=1.0), 0.2))
        tview = base.transpose(2, 1, 0, 3)
        tview.flags.writeable = False
        self.assertTrue(np.allclose(fast(x, tview, strength=1.0), 0.7))
        base[:] = 0.3
        self.assertTrue(np.allclose(fast(x, tview, strength=1.0), 0.3))
        own = np.full((17, 17, 17, 3), 0.2, np.float32)
        own.flags.writeable = False
        self.assertTrue(np.allclose(fast(x, own, strength=1.0), 0.2))
        own.flags.writeable = True
        own[:] = 0.6
        own.flags.writeable = False
        self.assertTrue(np.allclose(fast(x, own, strength=1.0), 0.6))
        self.assertFalse(hasattr(tetra_fast, "_local"))  # patch2 pool
        self.assertFalse(hasattr(tetra_fast, "lut_cache"))


class TestHigh2ScratchCap(unittest.TestCase):
    def scratch_n(self):
        # S7: local lifecycle scratch, nothing retained.
        return tetra_fast._scratch_stats()["retained_n"]

    def test_tile_cap_and_shrink_bit_exact(self):
        lut = rand_lut()
        lut.flags.writeable = False
        rng = np.random.default_rng(9)
        x = rng.random((256, 2000, 3), dtype=np.float32)  # 512k px
        out = fast(x, lut, strength=0.75)
        self.assertEqual(self.scratch_n(), 0)  # nothing retained
        ref = reference(x.copy(), lut.copy(), strength=0.75)
        self.assertTrue(np.array_equal(ref.view(np.int32),
                                       out.view(np.int32)))
        small = rng.random((10, 100, 3), dtype=np.float32)
        fast(small, lut, strength=0.75)
        self.assertEqual(self.scratch_n(), 0)
        self.assertFalse(hasattr(tetra_fast, "_idle_bufs"))
        self.assertFalse(hasattr(tetra_fast, "_acquire_scratch"))

    def test_render_chunked_128_256_bit_exact_capped(self):
        # S7: chunk only {16,32,48,64}; 128/256 typed refusal,
        # allowed chunks bit-exact, no retained scratch.
        from capture_candidate import InvalidChunkRows
        rng = np.random.default_rng(5)
        src = rng.integers(0, 256, size=(300, 2000, 3), dtype=np.uint8)
        lut = rand_lut()
        ref = render_chunked(src, lut=lut, strength=0.75,
                             params=None, chunk_rows=32)
        for chunk in (16, 48, 64):
            out = render_chunked(src, lut=lut, strength=0.75,
                                 params=None, chunk_rows=chunk)
            self.assertTrue(np.array_equal(ref, out), chunk)
            self.assertEqual(self.scratch_n(), 0)
        for chunk in (128, 256, 0, -32, True, "32", 32.0):
            with self.assertRaises(InvalidChunkRows, msg=repr(chunk)):
                render_chunked(src, lut=lut, strength=0.75,
                               params=None, chunk_rows=chunk)


def session(root):
    s = IntegratedSession(root / "exp", root / "store")
    s.capture(source_rgb=PX, shot_id=A, display_name="A.JPG", record={})
    s.capture(source_rgb=PX, shot_id=B, display_name="B.JPG", record={})
    s.playback.refresh()
    s.playback._index = 1  # B
    return s


def swap_same_size(path, fill=b"\x5a"):
    st = path.stat()
    data = path.read_bytes()
    path.write_bytes(fill * len(data))
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))  # restore mtime
    return data


class TestMedModalStatRender(unittest.TestCase):
    def test_render_context_cancel_do_not_hash_or_index(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = session(root)
            pb = s.playback
            self.assertEqual(pb.key_trash(), "pb_open_trash")
            calls = {"index": 0, "full_store": 0, "full_exp": 0}
            orig_index = s.store.index
            orig_pb_full = pb._file_identity
            orig_exp_full = s._file_identity

            def counting_index():
                calls["index"] += 1
                return orig_index()
            s.store.index = counting_index
            pb._file_identity = lambda p: (
                calls.__setitem__("full_store", calls["full_store"] + 1),
                orig_pb_full(p))[1]
            s._file_identity = lambda p: (
                calls.__setitem__("full_exp", calls["full_exp"] + 1),
                orig_exp_full(p))[1]
            try:
                for _ in range(5):
                    pb.render()
                    pb._context()
                self.assertEqual(pb.banner, "")
                self.assertEqual(pb.tap_region("trash_cancel"),
                                 "trash_cancel")
            finally:
                s.store.index = orig_index
                pb._file_identity = orig_pb_full
                s._file_identity = orig_exp_full
            self.assertEqual(calls, {"index": 0, "full_store": 0,
                                     "full_exp": 0})

    def test_exporter_swap_stat_banner_and_confirm_refuses(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = session(root)
            pb = s.playback
            pb.key_trash()
            swap_same_size(root / f"exp/captures/{B}.jpg")
            pb.render()
            self.assertEqual(pb.banner, "EXPORTER CHANGED - CONFIRM AGAIN")
            self.assertEqual(pb.key_trash(), "")  # first confirm refused
            self.assertTrue((root / f"exp/captures/{B}.jpg").exists())
            self.assertTrue(
                (root / f"store/captures/{B}/image.jpg").exists())
            self.assertEqual(pb.key_trash(), "trash_confirm_delete")

    def test_stat_forged_exporter_swap_full_confirm_refuses(self):
        # Simulate stat forgery/collision: sync the stat snapshot to
        # the swapped file so render/context see no change. The
        # full-hash confirm gate must still refuse (no ABA delete).
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = session(root)
            pb = s.playback
            pb.key_trash()
            swap_same_size(root / f"exp/captures/{B}.jpg")
            pb._modal_external_stat = pb._external_state(B, full=False)
            pb.render()
            self.assertEqual(pb.banner, "")
            self.assertEqual(pb.tap_region("trash_confirm_delete"), "")
            self.assertIn("CONFIRM AGAIN", pb.banner)
            self.assertTrue((root / f"exp/captures/{B}.jpg").exists())
            self.assertTrue(
                (root / f"store/captures/{B}/image.jpg").exists())
            self.assertEqual(pb.key_trash(), "trash_confirm_delete")

    def test_store_swap_manifest_updated_confirm_refuses(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = session(root)
            pb = s.playback
            pb.key_trash()
            img = root / f"store/captures/{B}/image.jpg"
            swap_same_size(img)
            mp = root / f"store/captures/{B}/manifest.json"
            m = json.loads(mp.read_text())
            m["sha256"] = hashlib.sha256(img.read_bytes()).hexdigest()
            mp.write_text(json.dumps(m))  # index() passes again
            pb.render()
            self.assertEqual(pb.banner, "SHOT CHANGED - CONFIRM AGAIN")
            self.assertEqual(pb.key_trash(), "")
            self.assertTrue(img.exists())
            self.assertEqual(pb.key_trash(), "trash_confirm_delete")

    def test_corrupt_store_image_confirm_closes_no_delete(self):
        # Light manifest keeps the modal up (stat banner), but the
        # full manifest check at confirm closes it; exporter intact.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = session(root)
            pb = s.playback
            pb.key_trash()
            swap_same_size(root / f"store/captures/{B}/image.jpg")
            self.assertIsNotNone(s.store.manifest_stat(B))
            self.assertNotIn(B, s.store.index())
            self.assertEqual(pb.key_trash(), "")
            self.assertIsNone(pb.modal)
            self.assertTrue((root / f"exp/captures/{B}.jpg").exists())

    def test_dangling_store_image_render_closes_modal(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = session(root)
            pb = s.playback
            pb.key_trash()
            (root / f"store/captures/{B}/image.jpg").rename(
                root / "gone.jpg")
            pb.render()
            self.assertIsNone(pb.modal)
            self.assertEqual(pb.banner, "SHOT GONE - MODAL CLOSED")


if __name__ == "__main__":
    unittest.main()
