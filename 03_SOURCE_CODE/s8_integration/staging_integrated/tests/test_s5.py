"""S5 builder tests: tetra_fast bit-exactness vs a reference mask
implementation of the baseline tetrahedral formula (same float64
fraction accumulation), validation parity, buffer contract, and
render_chunked integration at chunk 16/32/48/64.

VM_STAGING_UNMERGED; 0/18 body-verified; REAL CAMERA NO-GO.
"""
import itertools
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.dont_write_bytecode = True

from capture_candidate import render_chunked  # noqa: E402
from tetra_fast import apply_cube_tetrahedral_fast as fast  # noqa: E402


def reference(rgb_float, lut, strength=1.0):
    """Baseline six-mask tetrahedral formula, verbatim arithmetic."""
    size = lut.shape[0]
    grid = lut
    pts = np.asarray(rgb_float, dtype=np.float32)
    orig = pts.shape
    flat = np.clip(pts.reshape(-1, 3), 0.0, 1.0)
    if strength == 0.0:
        return flat.reshape(orig).astype(np.float32, copy=True)
    scale = np.float32(size - 1)
    max_idx = size - 2
    rs, gs, bs = flat[:, 0] * scale, flat[:, 1] * scale, flat[:, 2] * scale
    r0 = np.minimum(np.floor(rs).astype(np.intp), max_idx)
    g0 = np.minimum(np.floor(gs).astype(np.intp), max_idx)
    b0 = np.minimum(np.floor(bs).astype(np.intp), max_idx)
    r1, g1, b1 = r0 + 1, g0 + 1, b0 + 1
    dr, dg, db = rs - r0, gs - g0, bs - b0
    c000 = grid[b0, g0, r0]
    c111 = grid[b1, g1, r1]
    out = np.empty_like(flat, dtype=np.float32)
    m1 = (dr >= dg) & (dg >= db)
    if np.any(m1):
        c100 = grid[b0[m1], g0[m1], r1[m1]]
        c110 = grid[b0[m1], g1[m1], r1[m1]]
        c0 = c000[m1]
        out[m1] = (c0 + dr[m1, None] * (c100 - c0)
                   + dg[m1, None] * (c110 - c100)
                   + db[m1, None] * (c111[m1] - c110))
    m2 = (dr >= db) & (db > dg)
    if np.any(m2):
        c100 = grid[b0[m2], g0[m2], r1[m2]]
        c101 = grid[b1[m2], g0[m2], r1[m2]]
        c0 = c000[m2]
        out[m2] = (c0 + dr[m2, None] * (c100 - c0)
                   + db[m2, None] * (c101 - c100)
                   + dg[m2, None] * (c111[m2] - c101))
    m3 = (db > dr) & (dr >= dg)
    if np.any(m3):
        c001 = grid[b1[m3], g0[m3], r0[m3]]
        c101 = grid[b1[m3], g0[m3], r1[m3]]
        c0 = c000[m3]
        out[m3] = (c0 + db[m3, None] * (c001 - c0)
                   + dr[m3, None] * (c101 - c001)
                   + dg[m3, None] * (c111[m3] - c101))
    m4 = (dg > dr) & (dr >= db)
    if np.any(m4):
        c010 = grid[b0[m4], g1[m4], r0[m4]]
        c110 = grid[b0[m4], g1[m4], r1[m4]]
        c0 = c000[m4]
        out[m4] = (c0 + dg[m4, None] * (c010 - c0)
                   + dr[m4, None] * (c110 - c010)
                   + db[m4, None] * (c111[m4] - c110))
    m5 = (dg >= db) & (db > dr)
    if np.any(m5):
        c010 = grid[b0[m5], g1[m5], r0[m5]]
        c011 = grid[b1[m5], g1[m5], r0[m5]]
        c0 = c000[m5]
        out[m5] = (c0 + dg[m5, None] * (c010 - c0)
                   + db[m5, None] * (c011 - c010)
                   + dr[m5, None] * (c111[m5] - c011))
    m6 = (db > dg) & (dg > dr)
    if np.any(m6):
        c001 = grid[b1[m6], g0[m6], r0[m6]]
        c011 = grid[b1[m6], g1[m6], r0[m6]]
        c0 = c000[m6]
        out[m6] = (c0 + db[m6, None] * (c001 - c0)
                   + dg[m6, None] * (c011 - c001)
                   + dr[m6, None] * (c111[m6] - c011))
    if strength < 1.0:
        out = flat + np.float32(strength) * (out - flat)
    np.clip(out, 0.0, 1.0, out=out)
    return out.reshape(orig)


def rand_lut(size=33, seed=3):
    rng = np.random.default_rng(seed)
    return rng.random((size, size, size, 3), dtype=np.float32)


class TestTetraFast(unittest.TestCase):
    def assertBitExact(self, x, lut, strength):
        a = reference(x.copy(), lut.copy(), strength=strength)
        b = fast(x.copy(), lut.copy(), strength=strength)
        self.assertEqual(a.dtype, b.dtype)
        self.assertTrue(np.array_equal(a.view(np.int32),
                                       b.view(np.int32)),
                        f"strength={strength} shape={x.shape}")

    def test_random_and_ties_all_strengths(self):
        rng = np.random.default_rng(1)
        lut = rand_lut()
        for strength in (0.0, 0.25, 0.5, 0.75, 1.0):
            for shape in [(32, 600, 3), (17, 333, 3), (1, 1, 3),
                          (64, 64, 3), (5, 3)]:
                x = (rng.random(shape, dtype=np.float32) * 1.2
                     - 0.1).astype(np.float32)
                if x.ndim == 3 and x.shape[1] > 2:
                    x[::3, :, 1] = x[::3, :, 0]      # dr == dg ties
                    x[::5, :, 2] = x[::5, :, 1]      # dg == db ties
                    x[::7, :, 2] = x[::7, :, 0]      # dr == db ties
                self.assertBitExact(x, lut, strength)

    def test_order_tie_grid_exhaustive_small(self):
        vals = np.array([0, 0.25, 0.5, 0.75, 1.0], dtype=np.float32)
        grid = np.array(list(itertools.product(vals, repeat=3)),
                        dtype=np.float32).reshape(-1, 1, 3)
        for size in (2, 3, 17, 33):
            lut = rand_lut(size=size, seed=size)
            for strength in (0.0, 0.5, 0.75, 1.0):
                self.assertBitExact(grid, lut, strength)

    def test_u8_triples_sampled_rows(self):
        lut = rand_lut()
        gg, bb = np.meshgrid(np.arange(256), np.arange(256),
                             indexing="ij")
        for r in (0, 1, 63, 128, 200, 255):
            x = np.empty((256, 256, 3), dtype=np.uint8)
            x[:, :, 0] = r
            x[:, :, 1] = gg
            x[:, :, 2] = bb
            xf = np.divide(x, np.float32(255.0), dtype=np.float32)
            self.assertBitExact(xf, lut, 0.75)

    def test_flat_lut_and_noncontiguous(self):
        lut = rand_lut(size=17)
        x = np.random.default_rng(2).random((9, 40, 3),
                                            dtype=np.float32)
        a = fast(x.copy(), lut.reshape(-1, 3).copy(), strength=0.75)
        b = fast(x.copy(), lut.copy(), strength=0.75)
        self.assertTrue(np.array_equal(a, b))
        big = np.zeros((34, 34, 34, 3), dtype=np.float32)
        big[::2, ::2, ::2] = lut
        c = fast(x.copy(), big[::2, ::2, ::2], strength=0.75)
        self.assertTrue(np.array_equal(b, c))

    def test_validation_parity(self):
        lut = rand_lut(size=2)
        x = np.zeros((2, 2, 3), dtype=np.float32)
        for bad_strength in (True, -0.1, 1.1, float("nan"),
                             float("inf")):
            with self.assertRaises(ValueError):
                fast(x, lut, strength=bad_strength)
        with self.assertRaises(ValueError):
            fast(np.zeros((2, 2, 2), dtype=np.float32), lut)
        bad = x.copy()
        bad[0, 0, 0] = np.nan
        with self.assertRaises(ValueError):
            fast(bad, lut)
        bad_lut = lut.copy()
        bad_lut[0, 0, 0, 0] = np.inf
        with self.assertRaises(ValueError):
            fast(x, bad_lut)
        with self.assertRaises(ValueError):
            fast(x, np.zeros((3, 3, 4, 3), dtype=np.float32))
        with self.assertRaises(ValueError):
            fast(x, np.zeros((10, 3), dtype=np.float32))

    def test_fresh_return_no_mutation_writeable_lut_seen(self):
        lut = rand_lut(size=17)
        lut_before = lut.copy()
        x = np.random.default_rng(4).random((8, 50, 3),
                                            dtype=np.float32)
        x_before = x.copy()
        a = fast(x, lut, strength=0.75)
        b = fast(x, lut, strength=0.75)
        self.assertIsNot(a, b)
        self.assertFalse(np.shares_memory(a, b))
        a[:] = 0  # retaining/mutating a result must not poison scratch
        c = fast(x, lut, strength=0.75)
        self.assertTrue(np.array_equal(b, c))
        self.assertTrue(np.array_equal(x, x_before))
        self.assertTrue(np.array_equal(lut, lut_before))
        lut[:] = 0.25  # writeable LUT mutation seen next call
        d = fast(x, lut, strength=1.0)
        self.assertTrue(np.allclose(d, 0.25))

    def test_render_chunked_chunks_bit_exact(self):
        rng = np.random.default_rng(5)
        src = rng.integers(0, 256, size=(200, 300, 3), dtype=np.uint8)
        lut = rand_lut()
        ref = render_chunked(src, lut=lut, strength=0.75,
                             params=None, chunk_rows=64)
        for chunk in (16, 32, 48, 64):
            out = render_chunked(src, lut=lut, strength=0.75,
                                 params=None, chunk_rows=chunk)
            self.assertEqual(
                int(np.abs(ref.astype(np.int16)
                           - out.astype(np.int16)).max()), 0, chunk)


if __name__ == "__main__":
    unittest.main()
