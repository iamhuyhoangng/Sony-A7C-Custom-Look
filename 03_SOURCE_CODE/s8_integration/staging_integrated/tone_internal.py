"""VM_STAGING_UNMERGED (S7 rearchitecture): internal tone deltas.

SIMULATOR_CONTRACT_PENDING_BODY_VERIFY; 0/18 body-verified; REAL CAMERA
NO-GO; isp_sync_gate=0. VM only.

The tone math is the frozen baseline expression, verbatim operation
order/dtypes (exposure gamma pair, BT.709 highlight/shadow masks,
contrast pivot, saturation luma blend, rint/clip store), so output is
bit-exact vs the previously injected baseline callable. What changed
is ownership: params arrive as plain data (dict or None), are
validated and frozen into an immutable ToneParams value at the
capture boundary, and no caller callback/object is retained or
invoked during render.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

_FIELDS = ("exposure_ev", "contrast", "highlights", "shadows",
           "saturation")
_RANGES = {"exposure_ev": (-2.0, 2.0), "contrast": (-50, 50),
           "highlights": (-50, 50), "shadows": (-50, 50),
           "saturation": (-50, 50)}


@dataclass(frozen=True)
class ToneParams:
    exposure_ev: float = 0.0
    contrast: int = 0
    highlights: int = 0
    shadows: int = 0
    saturation: int = 0

    def has_tone_deltas(self) -> bool:
        return (abs(self.exposure_ev) > 1e-9 or self.contrast != 0
                or self.highlights != 0 or self.shadows != 0
                or self.saturation != 0)


def freeze_tone_params(params) -> ToneParams:
    """Plain-data params -> frozen ToneParams. Accepts None, a dict
    with a subset of the tone fields (strength_pct tolerated and
    ignored: strength is the separate render argument), or an
    already-frozen ToneParams. Anything else (caller objects with
    methods, subclasses lying about values) is refused typed."""
    if params is None:
        return ToneParams()
    if type(params) is ToneParams:
        values = {f: getattr(params, f) for f in _FIELDS}
    elif type(params) is dict:
        unknown = set(params) - set(_FIELDS) - {"strength_pct"}
        if unknown:
            raise TypeError(
                f"tone params unknown fields {sorted(unknown)}")
        values = {f: params.get(f, 0.0 if f == "exposure_ev" else 0)
                  for f in _FIELDS}
    else:
        raise TypeError(
            "tone params must be a plain dict or None, got "
            f"{type(params).__name__}; caller objects/callbacks are "
            "not accepted")
    out = {}
    for f in _FIELDS:
        v = values[f]
        if type(v) not in (int, float) or not math.isfinite(v):
            raise ValueError(f"tone param {f} must be finite number, "
                             f"got {v!r}")
        lo, hi = _RANGES[f]
        if not (lo <= float(v) <= hi):
            raise ValueError(f"tone param {f}={v!r} outside {lo}..{hi}")
        out[f] = float(v) if f == "exposure_ev" else int(v) \
            if float(v).is_integer() else _bad_int(f, v)
    return ToneParams(**out)


def _bad_int(f, v):
    raise ValueError(f"tone param {f} must be an integer value, got {v!r}")


def apply_tone_deltas_u8(rgb_u8: np.ndarray,
                         params: ToneParams) -> np.ndarray:
    """Frozen baseline tone expression, verbatim. Never mutates
    input; returns input itself only when no deltas (caller owns
    the chunk scratch and copies out immediately)."""
    if not params.has_tone_deltas():
        return rgb_u8
    arr = rgb_u8.astype(np.float32) / np.float32(255.0)
    if abs(params.exposure_ev) > 1e-9:
        gain = np.float32(2.0 ** params.exposure_ev)
        lin = np.power(np.clip(arr, 0.0, 1.0), np.float32(2.2))
        lin = np.clip(lin * gain, 0.0, 1.0)
        arr = np.power(lin, np.float32(1.0 / 2.2))
    if params.highlights != 0 or params.shadows != 0:
        luma = (np.float32(0.2126) * arr[:, :, 0]
                + np.float32(0.7152) * arr[:, :, 1]
                + np.float32(0.0722) * arr[:, :, 2])
        if params.highlights != 0:
            hi_mask = np.clip((luma - np.float32(0.45))
                              / np.float32(0.55), 0.0, 1.0)
            hi_mask = hi_mask * hi_mask
            delta_hi = np.float32(params.highlights / 50.0 * 0.22)
            arr = arr + (hi_mask * delta_hi)[:, :, None]
        if params.shadows != 0:
            sh_mask = np.clip((np.float32(0.55) - luma)
                              / np.float32(0.55), 0.0, 1.0)
            sh_mask = sh_mask * sh_mask
            delta_sh = np.float32(params.shadows / 50.0 * 0.22)
            arr = arr + (sh_mask * delta_sh)[:, :, None]
        np.clip(arr, 0.0, 1.0, out=arr)
    if params.contrast != 0:
        c = np.float32(1.0 + (params.contrast / 50.0) * 0.45)
        arr = np.clip((arr - np.float32(0.5)) * c + np.float32(0.5),
                      0.0, 1.0)
    if params.saturation != 0:
        sat = np.float32(1.0 + (params.saturation / 50.0) * 0.65)
        luma = (np.float32(0.2126) * arr[:, :, 0]
                + np.float32(0.7152) * arr[:, :, 1]
                + np.float32(0.0722) * arr[:, :, 2])[:, :, None]
        arr = np.clip(luma + (arr - luma) * sat, 0.0, 1.0)
    return np.clip(np.rint(arr * np.float32(255.0)), 0.0,
                   255.0).astype(np.uint8)
