"""VM_STAGING_UNMERGED (S7 rearchitecture): bit-exact fast tetrahedral
LUT apply, internal to the capture render path.

SIMULATOR_CONTRACT_PENDING_BODY_VERIFY; 0/18 body-verified; REAL CAMERA
NO-GO; isp_sync_gate=0. VM only. No color/LUT/tone math change: same
validation, clip, strength blend and per-pixel arithmetic ORDER/dtypes
as baseline ``apply_cube_tetrahedral`` (float32 scaled coords, float64
fractions/accumulation left-to-right from c000, float32 store, baseline
comparison chain as 3-bit code -> grid offsets, coefficients by
min/max selection only). Bit-exact vs baseline.

S7 ownership (replaces S5 freeze/pool patch rounds):
- S8-A: pts (rgb_float) ALSO copied EVERY call into an owned,
  contiguous, private float32 snapshot (writeable=False) before any
  tile is read, so a direct caller mutating/mmap-sharing pts
  mid-call cannot tear the output. This module is internal to the
  capture render path; the snapshot makes even direct calls safe.
- No mmap/shared aliasing: LUT copied EVERY call into an owned,
  contiguous, private NumPy array, writeable=False, before any pixel
  is read; caller/other-thread mutation of source LUT/mmap/view
  mid-call cannot change this call's grid (33^3 copy = 431 KB).
- Scratch LOCAL to call lifecycle: allocated in-call, tile-capped,
  released on return. No global idle pool, no thread-local retention,
  no caller buffer/callback/override. Concurrent calls own scratch.
- Lean layout (reuse only across disjoint lifetimes, values/order
  unchanged): ~149 B/px x 96k tile ~= 14 MB local, vs S5 pool
  ~245 B/px x 192k ~= 47 MB retained indefinitely.
"""
from __future__ import annotations

import numpy as np

_TILE_PIXELS = 96_000  # 16 rows x 6000 px


def _alloc_scratch(n: int) -> dict:
    return {
        "n": n,
        "flat": np.empty((n, 3), dtype=np.float32),
        "rs": np.empty(n, dtype=np.float32),
        "gs": np.empty(n, dtype=np.float32),
        "bs": np.empty(n, dtype=np.float32),
        "dr": np.empty(n, dtype=np.float64),
        "dg": np.empty(n, dtype=np.float64),
        "db": np.empty(n, dtype=np.float64),
        "a1": np.empty(n, dtype=np.float64),
        "a2": np.empty(n, dtype=np.float64),
        "a3": np.empty(n, dtype=np.float64),
        "idx": np.empty(n, dtype=np.intp),
        "off1": np.empty(n, dtype=np.intp),
        "off2": np.empty(n, dtype=np.intp),
        "tmp_i": np.empty(n, dtype=np.intp),
        "m_a": np.empty(n, dtype=bool),
        "c000": np.empty((n, 3), dtype=np.float32),
        "c111": np.empty((n, 3), dtype=np.float32),
        "p1": np.empty((n, 3), dtype=np.float32),
        "p2": np.empty((n, 3), dtype=np.float32),
        "acc": np.empty((n, 3), dtype=np.float64),
        "term": np.empty((n, 3), dtype=np.float64),
    }


def _scratch_stats() -> dict:
    """S7: no retained scratch exists to report; tile cap + bytes of
    one call's local set (evidence/tests only, allocates nothing
    retained -- sizes computed arithmetically)."""
    per_px = (12 + 4 * 3 + 8 * 6 + 8 * 4 + 1 + 12 * 4 + 24 * 2)
    return {"retained_n": 0, "retained_bytes": 0,
            "tile_pixels_cap": _TILE_PIXELS,
            "local_bytes_at_cap": per_px * _TILE_PIXELS,
            "bytes_per_pixel": per_px}


def _private_lut_grid(lut) -> tuple[int, np.ndarray]:
    """Exact-type validation, then owned contiguous private copy
    (writeable=False). Never shares caller/mmap memory.

    S8-A patch (Critic MED-3): exact np.ndarray + exact float32
    dtype only -- a list/subclass/object-dtype LUT is refused
    before any copy, so no caller __float__ can run during the
    snapshot (an object LUT previously mutated pts pre-snapshot
    and the mutated values were rendered)."""
    if type(lut) is not np.ndarray:
        raise TypeError(
            f"lut must be a numpy.ndarray, got {type(lut).__name__}")
    if lut.dtype != np.float32:
        raise TypeError(
            f"lut dtype must be float32, got {lut.dtype}")
    arr = lut
    if arr.ndim == 4:
        if arr.shape[3] != 3 or arr.shape[0] != arr.shape[1] \
                or arr.shape[1] != arr.shape[2]:
            raise ValueError(
                f"Expected cubic 4D LUT shape (S, S, S, 3), got {arr.shape}")
        size = int(arr.shape[0])
        grid_src = arr
    elif arr.ndim == 2 and arr.shape[1] == 3:
        n = int(arr.shape[0])
        size = round(n ** (1.0 / 3.0))
        if size < 2 or size ** 3 != n:
            raise ValueError(
                f"Flat LUT length {n} is not a cubic S^3 table (S >= 2)")
        grid_src = arr.reshape((size, size, size, 3))
    else:
        raise ValueError(
            f"Unsupported LUT shape {arr.shape}; expected (S,S,S,3) "
            "or (S^3,3)")
    if size < 2:
        raise ValueError(f"LUT size must be >= 2, got {size}")
    grid = np.array(grid_src, dtype=np.float32, copy=True, order="C")
    grid = grid.reshape(-1, 3)
    if not np.all(np.isfinite(grid)):
        raise ValueError("LUT contains non-finite values")
    grid.flags.writeable = False
    return size, grid


def _apply_tile(pts_tile, out_tile, grid, size, strength_f,
                table1, table2, s):
    n = int(pts_tile.shape[0])
    flat = s["flat"][:n]
    np.clip(pts_tile, 0.0, 1.0, out=flat)
    scale = np.float32(size - 1)
    max_idx = size - 2
    rs, gs, bs = s["rs"][:n], s["gs"][:n], s["bs"][:n]
    np.multiply(flat[:, 0], scale, out=rs)
    np.multiply(flat[:, 1], scale, out=gs)
    np.multiply(flat[:, 2], scale, out=bs)
    # idx = (b0*size+g0)*size+r0 in place; fractions float64.
    idx, tmp_i = s["idx"][:n], s["tmp_i"][:n]
    dr, dg, db = s["dr"][:n], s["dg"][:n], s["db"][:n]
    np.copyto(tmp_i, bs, casting="unsafe")
    np.minimum(tmp_i, max_idx, out=tmp_i)
    np.subtract(bs, tmp_i, out=db)
    np.copyto(idx, tmp_i)
    idx *= size
    np.copyto(tmp_i, gs, casting="unsafe")
    np.minimum(tmp_i, max_idx, out=tmp_i)
    np.subtract(gs, tmp_i, out=dg)
    idx += tmp_i
    idx *= size
    np.copyto(tmp_i, rs, casting="unsafe")
    np.minimum(tmp_i, max_idx, out=tmp_i)
    np.subtract(rs, tmp_i, out=dr)
    idx += tmp_i
    # Tetrahedron selection (baseline chain, 3-bit code).
    step_r, step_g, step_b = 1, size, size * size
    off1, off2 = s["off1"][:n], s["off2"][:n]
    a1, a2, a3 = s["a1"][:n], s["a2"][:n], s["a3"][:n]
    m_a = s["m_a"][:n]
    np.greater_equal(dr, dg, out=m_a)
    np.copyto(off1, m_a, casting="unsafe")
    off1 *= 4
    np.greater_equal(dg, db, out=m_a)
    np.copyto(tmp_i, m_a, casting="unsafe")
    tmp_i *= 2
    off1 += tmp_i
    np.greater_equal(dr, db, out=m_a)
    np.copyto(tmp_i, m_a, casting="unsafe")
    off1 += tmp_i
    np.take(table2, off1, out=off2)
    np.take(table1, off1, out=tmp_i)
    np.copyto(off1, tmp_i)
    np.maximum(dr, dg, out=a1)
    np.maximum(a1, db, out=a1)
    np.minimum(dr, dg, out=a3)
    np.minimum(a3, db, out=a3)
    med = dr  # dr dead after a1/a3; median scratch reuses it
    np.minimum(dr, dg, out=a2)
    np.maximum(dr, dg, out=med)
    np.minimum(med, db, out=med)
    np.maximum(a2, med, out=a2)
    c000, c111 = s["c000"][:n], s["c111"][:n]
    p1, p2 = s["p1"][:n], s["p2"][:n]
    np.take(grid, idx, axis=0, out=c000)
    np.add(idx, step_b + step_g + step_r, out=tmp_i)
    np.take(grid, tmp_i, axis=0, out=c111)
    np.add(idx, off1, out=tmp_i)
    np.take(grid, tmp_i, axis=0, out=p1)
    np.add(idx, off2, out=tmp_i)
    np.take(grid, tmp_i, axis=0, out=p2)
    # Corner diffs float32, in place reverse-dependency order:
    # diff3=c111-p2, diff2=p2-p1, diff1=p1-c000 (same values).
    acc, term = s["acc"][:n], s["term"][:n]
    np.subtract(c111, p2, out=c111)
    np.subtract(p2, p1, out=p2)
    np.subtract(p1, c000, out=p1)
    np.copyto(acc, c000)
    np.multiply(a1[:, None], p1, out=term)
    acc += term
    np.multiply(a2[:, None], p2, out=term)
    acc += term
    np.multiply(a3[:, None], c111, out=term)
    acc += term
    np.copyto(out_tile, acc)
    if strength_f < 1.0:
        np.subtract(out_tile, flat, out=p1)
        p1 *= np.float32(strength_f)
        np.add(flat, p1, out=out_tile)
    np.clip(out_tile, 0.0, 1.0, out=out_tile)


def apply_cube_tetrahedral_fast(rgb_float, lut_33, strength=1.0):
    """Bit-exact tetrahedral apply (INTERNAL; S8-A pts snapshot).
    Fresh output every call; input and LUT never mutated/retained/
    shared. Local scratch only. Arithmetic order/dtypes unchanged:
    the pts snapshot is an exact float32 copy, so results are
    bit-identical to reading the caller's array directly."""
    if type(strength) not in (int, float) \
            or not np.isfinite(strength):
        raise ValueError(
            f"strength must be finite in [0.0, 1.0], got {strength!r}")
    strength_f = float(strength)
    if not (0.0 <= strength_f <= 1.0):
        raise ValueError(
            f"strength must be within [0.0, 1.0], got {strength_f!r}")
    # S8-A patch (Critic MED-3): snapshot pts FIRST, before the
    # LUT copy, and require exact np.ndarray + exact float32
    # dtype for both. Object-dtype pts/LUT (caller __float__
    # tearing the snapshot / mutating the other input), lists,
    # subclasses and other numeric dtypes are refused typed
    # before any element is read. The public capture path already
    # passes exact float32 scratch + frozen float32 LUT, so
    # arithmetic/order/dtypes -- and bit-exactness -- are
    # unchanged.
    if type(rgb_float) is not np.ndarray:
        raise TypeError(
            f"rgb_float must be a numpy.ndarray, got "
            f"{type(rgb_float).__name__}")
    if rgb_float.dtype != np.float32:
        raise TypeError(
            f"rgb_float dtype must be float32, got "
            f"{rgb_float.dtype}")
    pts = np.array(rgb_float, dtype=np.float32, copy=True, order="C")
    pts.flags.writeable = False
    size, grid = _private_lut_grid(lut_33)
    if pts.ndim < 1 or pts.shape[-1] != 3:
        raise ValueError(
            f"rgb_float must have last dimension 3, got shape {pts.shape}")
    if not np.all(np.isfinite(pts)):
        raise ValueError("rgb_float contains non-finite values")
    orig_shape = pts.shape
    n = int(pts.size // 3)
    if strength_f == 0.0 or n == 0:
        return np.clip(pts.reshape(-1, 3), 0.0, 1.0) \
            .reshape(orig_shape).astype(np.float32, copy=True)
    step_r, step_g, step_b = 1, size, size * size
    table1 = np.array([step_b, 0, step_g, step_g,
                       step_b, step_r, 0, step_r], dtype=np.intp)
    table2 = np.array([step_b + step_g, 0, step_g + step_b,
                       step_g + step_r, step_b + step_r,
                       step_r + step_b, 0, step_r + step_g],
                      dtype=np.intp)
    flat_in = pts.reshape(-1, 3)
    out = np.empty((n, 3), dtype=np.float32)
    scratch = _alloc_scratch(min(n, _TILE_PIXELS))
    try:
        for start in range(0, n, _TILE_PIXELS):
            end = min(start + _TILE_PIXELS, n)
            _apply_tile(flat_in[start:end], out[start:end], grid, size,
                        strength_f, table1, table2, scratch)
    finally:
        del scratch, grid
    return out.reshape(orig_shape)
