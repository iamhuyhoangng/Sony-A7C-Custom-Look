"""Deterministic .cube fixtures for the independent QA harness.

Stdlib only. Valid LUTs (17/32/33/65) are generated on demand from a recipe
rather than stored (a 65^3 cube is ~274k rows); ``fixtures/manifest.json``
pins their SHA-256 and byte length so generation drift is detectable.
Small invalid fixtures are also materialised under ``fixtures/``.

Cube layout: ``LUT_3D_SIZE n``, then n^3 rows "r g b", red varying fastest
(standard .cube order). Identity: output == input lattice point. Shifted:
r' = min(1, r+0.10), g' = g, b' = max(0, b-0.10) -- distinguishable from
identity in renders and hashes, still in [0, 1].
"""

from __future__ import annotations

import base64
import hashlib

from .adapter import sha256_hex

EXAMPLE_METADATA = {
    "camera_model": "EXAMPLE-CAMERA",
    "firmware": "0.0-example",
    "color_space": "sRGB",
    "bit_depth": 8,
}
# Small render input, values chosen so identity trilinear round-trips exactly.
EXAMPLE_PIXELS = [[0, 0, 0], [255, 255, 255], [128, 64, 32], [16, 200, 90]]


def _fmt(v: float) -> str:
    return f"{v:.6f}"


def make_cube(grid: int, kind: str = "identity") -> bytes:
    """Deterministic valid .cube bytes for ``grid`` (kind: identity|shifted)."""
    if kind not in ("identity", "shifted"):
        raise ValueError(kind)
    lines = [f'TITLE "harness-{kind}-{grid}"', f"LUT_3D_SIZE {grid}",
             "DOMAIN_MIN 0.0 0.0 0.0", "DOMAIN_MAX 1.0 1.0 1.0"]
    denom = grid - 1
    for bi in range(grid):
        b = bi / denom
        for gi in range(grid):
            g = gi / denom
            for ri in range(grid):
                r = ri / denom
                if kind == "shifted":
                    lines.append(f"{_fmt(min(1.0, r + 0.10))} {_fmt(g)} "
                                 f"{_fmt(max(0.0, b - 0.10))}")
                else:
                    lines.append(f"{_fmt(r)} {_fmt(g)} {_fmt(b)}")
    return ("\n".join(lines) + "\n").encode("ascii")


def _with_first_row_replaced(data: bytes, row: str) -> bytes:
    lines = data.decode("ascii").splitlines()
    # First data row is after the 4 header lines from make_cube.
    lines[4] = row
    return ("\n".join(lines) + "\n").encode("ascii")


def fixture_bytes(name: str) -> bytes:
    """Bytes for a named fixture. Valid names: identity_<n>/shifted_<n> for
    n in 17/32/33/65; invalid names below are all based on a 17-grid header
    with the named defect placed so contract precedence (§4) triggers it."""
    if name.startswith(("identity_", "shifted_")):
        kind, _, n = name.partition("_")
        return make_cube(int(n), kind)
    base = make_cube(17, "identity")
    if name == "malformed_bad_token":
        return _with_first_row_replaced(base, "abc 0.000000 0.000000")
    if name == "malformed_two_columns":
        return _with_first_row_replaced(base, "0.000000 0.000000")
    if name == "malformed_missing_header":
        return b"0.0 0.0 0.0\n0.5 0.5 0.5\n1.0 1.0 1.0\n"
    if name == "malformed_extra_rows":
        return base + b"0.000000 0.000000 0.000000\n"
    if name == "malformed_short_rows":  # valid rows, far too few for 17^3
        return b"\n".join(base.splitlines()[:100]) + b"\n"
    if name == "nan_value":
        return _with_first_row_replaced(base, "nan 0.000000 0.000000")
    if name == "inf_value":
        return _with_first_row_replaced(base, "inf 0.000000 0.000000")
    if name == "neg_inf_value":
        return _with_first_row_replaced(base, "0.000000 -inf 0.000000")
    if name == "out_of_range_value":
        return _with_first_row_replaced(base, "1.500000 0.000000 0.000000")
    if name == "partial_truncated":  # cut mid-row, as a partial file copy
        return base[: len(base) // 2 + 7]
    if name == "empty":
        return b""
    if name == "grid_unsupported_66":
        return (b'TITLE "harness-grid-66"\nLUT_3D_SIZE 66\n'
                b"0.000000 0.000000 0.000000\n")
    if name == "grid_unsupported_1":
        return b'TITLE "harness-grid-1"\nLUT_3D_SIZE 1\n0.000000 0.000000 0.000000\n'
    raise KeyError(f"unknown fixture {name!r}")


VALID_FIXTURES = [f"{kind}_{n}" for n in (17, 32, 33, 65)
                  for kind in ("identity", "shifted")]
INVALID_FIXTURES = [
    "malformed_bad_token", "malformed_two_columns", "malformed_missing_header",
    "malformed_extra_rows", "malformed_short_rows", "nan_value", "inf_value",
    "neg_inf_value", "out_of_range_value", "partial_truncated", "empty",
    "grid_unsupported_66", "grid_unsupported_1",
]


def manifest() -> dict:
    """{name: {sha256, byte_len, recipe}} for every fixture."""
    out = {}
    for name in VALID_FIXTURES + INVALID_FIXTURES:
        data = fixture_bytes(name)
        kind, _, n = name.partition("_")
        recipe = (f"make_cube({n}, {kind!r})" if name in VALID_FIXTURES
                  else f"fixture_bytes({name!r})")
        out[name] = {"sha256": sha256_hex(data), "byte_len": len(data),
                     "recipe": recipe}
    return out


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def import_args(look_id: str, data: bytes, grid: int,
                declared_sha256: str | None = None,
                declared_grid: int | None = None) -> dict:
    """Kwargs for adapter.import_lut with correct declarations by default."""
    return {
        "look_id": look_id,
        "data_b64": b64(data),
        "declared_sha256": declared_sha256 or sha256_hex(data),
        "declared_grid": grid if declared_grid is None else declared_grid,
    }


def image_sha(image_id: str) -> str:
    """Deterministic stand-in image hash for an image_id."""
    return hashlib.sha256(f"harness-image:{image_id}".encode()).hexdigest()
