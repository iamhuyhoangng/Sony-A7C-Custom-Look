"""Read-only DualLookSession color pipeline adapter for Sony ILCE-7C LCD Simulator.

STRICT COLOR FREEZE COMPLIANCE:
- Reuses tools/hoang_dual_look_engine.py and app/core.py READ-ONLY (never modifies them or frozen/).
- Frozen defaults:
  * stock    : exact clean source pixels (0% transform, MAE == 0.0000)
  * clear_v5 : JPEG Engine default 75% (0.75) - NO double attenuation!
               Lightroom Classic HOANG CLEAR v5.1 (100%, RGBTableAmount=0.75) == JPEG Engine 75%.
  * fl_v5    : HOANG FL-inspired Soft Film default 100% (1.00) - JPEG-only.
- ALL renders compute from the immutable clean source RGB buffer (ZERO cumulative drift).
- Full-resolution 24 MP processing ALWAYS runs fused LUT + tone deltas in compact row strips
  (default 64 rows) for low Windows RSS peak with bit-exact MAE == 0.0000 vs whole-frame output.
- Custom .cube LUT import (ID03) is strictly validated & atomic (never overwrites active LUT on error)
  with clean rollback to the previous Look and provenance metadata tracking.
- Monitor-only DisplayCalibration NEVER modifies captured/exported JPEG pixels.
"""
from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
import sys
import threading
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from . import (
    FROZEN_DEFAULT_STRENGTH_PCT,
    ISP_SYNC_GATE,
    LOOK_DISPLAY_META,
    LOOK_ORDER,
    REAL_CAMERA_DEPLOYMENT,
    REPO_ROOT,
    SIMULATOR_CAPABILITIES,
    SIMULATOR_VERSION,
    STATE_RECOVERY_BOUNDARY_NOTE,
    TARGET_DEVICE_PROFILE,
)
from .lut_importer import (
    CustomLutRecord,
    CustomLutValidationError,
    SUPPORTED_CUSTOM_CUBE_SIZES,
    apply_lut_tetrahedral,
    load_and_validate_custom_cube,
)

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.hoang_dual_look_engine import (  # noqa: E402
    DualLookSession,
    FreezeIntegrityError,
    RenderCancelledError,
    RenderTicket,
)

DEFAULT_STRIP_ROWS = 32
DEFAULT_STRIP_WORKERS = min(4, max(1, os.cpu_count() or 1))
_PARALLEL_PIXEL_THRESHOLD = 1_000_000
_LOOK_HISTORY_LIMIT = 256
STATE_SCHEMA_VERSION = "1.0.0"
_HIST_BIN_IDX_CACHE: dict[int, np.ndarray] = {}
_HIST_KERNEL = np.array([0.15, 0.70, 0.15], dtype=np.float32)


def _canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _canonical_sha256(obj: Any) -> str:
    return hashlib.sha256(_canonical_json_bytes(obj)).hexdigest()


def _reject_non_finite_json_const(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant rejected: {token!r}")


def _get_hist_bin_idx(bins: int) -> np.ndarray:
    idx = _HIST_BIN_IDX_CACHE.get(bins)
    if idx is None:
        edges = np.linspace(0.0, 256.0, bins + 1, dtype=np.float64)
        idx = np.clip(
            np.searchsorted(edges, np.arange(256, dtype=np.float64), side="right") - 1,
            0,
            bins - 1,
        )
        _HIST_BIN_IDX_CACHE[bins] = idx
    return idx


@dataclass(frozen=True)
class LookParams:
    """Safe, resettable per-look adjustments computed strictly from clean source."""

    strength_pct: int = 0          # 0..100, step 5
    exposure_ev: float = 0.0       # -2.0..+2.0, step 0.25
    contrast: int = 0              # -50..+50, step 5
    highlights: int = 0            # -50..+50, step 5
    shadows: int = 0               # -50..+50, step 5
    saturation: int = 0            # -50..+50, step 5

    @classmethod
    def default_for(cls, look_id: str) -> "LookParams":
        if look_id in FROZEN_DEFAULT_STRENGTH_PCT:
            return cls(strength_pct=FROZEN_DEFAULT_STRENGTH_PCT[look_id])
        if look_id.startswith("custom:"):
            return cls(strength_pct=100)
        return cls(strength_pct=0)

    def has_tone_deltas(self) -> bool:
        return (
            abs(self.exposure_ev) > 1e-9
            or self.contrast != 0
            or self.highlights != 0
            or self.shadows != 0
            or self.saturation != 0
        )

    def is_default_for(self, look_id: str) -> bool:
        return self == self.default_for(look_id)

    def clamped(self) -> "LookParams":
        strength = int(round(max(0, min(100, self.strength_pct)) / 5.0) * 5)
        ev = round(max(-2.0, min(2.0, self.exposure_ev)) * 4.0) / 4.0
        contrast = int(round(max(-50, min(50, self.contrast)) / 5.0) * 5)
        highlights = int(round(max(-50, min(50, self.highlights)) / 5.0) * 5)
        shadows = int(round(max(-50, min(50, self.shadows)) / 5.0) * 5)
        saturation = int(round(max(-50, min(50, self.saturation)) / 5.0) * 5)
        return LookParams(
            strength_pct=strength,
            exposure_ev=ev,
            contrast=contrast,
            highlights=highlights,
            shadows=shadows,
            saturation=saturation,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "strength_pct": self.strength_pct,
            "exposure_ev": self.exposure_ev,
            "contrast": self.contrast,
            "highlights": self.highlights,
            "shadows": self.shadows,
            "saturation": self.saturation,
        }


@dataclass(frozen=True)
class DisplayCalibration:
    """MONITOR-ONLY simulated LCD calibration. NEVER touches captured JPEG pixels."""

    mode: str = "Standard"  # "Standard" | "Sunny Weather"
    temp: int = 0           # -5 (cool) .. +5 (warm)
    tint: int = 0           # -5 (green) .. +5 (magenta)
    contrast: int = 0       # -5 (soft) .. +5 (punchy)
    brightness: int = 0     # -5 (dark) .. +5 (bright)

    def is_neutral(self) -> bool:
        return (
            self.mode == "Standard"
            and self.temp == 0
            and self.tint == 0
            and self.contrast == 0
            and self.brightness == 0
        )

    def clamped(self) -> "DisplayCalibration":
        mode = "Sunny Weather" if self.mode == "Sunny Weather" else "Standard"
        return DisplayCalibration(
            mode=mode,
            temp=max(-5, min(5, int(self.temp))),
            tint=max(-5, min(5, int(self.tint))),
            contrast=max(-5, min(5, int(self.contrast))),
            brightness=max(-5, min(5, int(self.brightness))),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "temp": self.temp,
            "tint": self.tint,
            "contrast": self.contrast,
            "brightness": self.brightness,
            "monitor_only": True,
        }


@dataclass(frozen=True)
class HistogramStats:
    """Real RGB + BT.709 Luma histogram computed from post-Look, pre-OSD RGB pixels."""

    bins: int
    r_hist: np.ndarray
    g_hist: np.ndarray
    b_hist: np.ndarray
    y_hist: np.ndarray
    clip_hi_pct: float
    clip_lo_pct: float
    luma_median: float
    source_tag: str = ""


def apply_tone_deltas_u8(rgb_u8: np.ndarray, params: LookParams) -> np.ndarray:
    """Apply safe, reversible tone deltas onto an RGB uint8 copy (never mutates input).

    Exact baseline operation order and float32 dtypes preserved (MAE == 0.0).
    """
    if not params.has_tone_deltas():
        return rgb_u8

    arr = rgb_u8.astype(np.float32) / np.float32(255.0)

    # 1. Exposure trim (gamma-aware EV approximation in [0..1])
    if abs(params.exposure_ev) > 1e-9:
        gain = np.float32(2.0 ** params.exposure_ev)
        lin = np.power(np.clip(arr, 0.0, 1.0), np.float32(2.2))
        lin = np.clip(lin * gain, 0.0, 1.0)
        arr = np.power(lin, np.float32(1.0 / 2.2))

    # 2. Highlights & Shadows (smooth BT.709 luminance masks)
    if params.highlights != 0 or params.shadows != 0:
        luma = (
            np.float32(0.2126) * arr[:, :, 0]
            + np.float32(0.7152) * arr[:, :, 1]
            + np.float32(0.0722) * arr[:, :, 2]
        )
        if params.highlights != 0:
            hi_mask = np.clip((luma - np.float32(0.45)) / np.float32(0.55), 0.0, 1.0)
            hi_mask = hi_mask * hi_mask
            delta_hi = np.float32(params.highlights / 50.0 * 0.22)
            arr = arr + (hi_mask * delta_hi)[:, :, None]
        if params.shadows != 0:
            sh_mask = np.clip((np.float32(0.55) - luma) / np.float32(0.55), 0.0, 1.0)
            sh_mask = sh_mask * sh_mask
            delta_sh = np.float32(params.shadows / 50.0 * 0.22)
            arr = arr + (sh_mask * delta_sh)[:, :, None]
        np.clip(arr, 0.0, 1.0, out=arr)

    # 3. Contrast trim (smooth midtone pivot 0.5)
    if params.contrast != 0:
        c = np.float32(1.0 + (params.contrast / 50.0) * 0.45)
        arr = np.clip((arr - np.float32(0.5)) * c + np.float32(0.5), 0.0, 1.0)

    # 4. Saturation trim (BT.709 luma preserving)
    if params.saturation != 0:
        sat = np.float32(1.0 + (params.saturation / 50.0) * 0.65)
        luma = (
            np.float32(0.2126) * arr[:, :, 0]
            + np.float32(0.7152) * arr[:, :, 1]
            + np.float32(0.0722) * arr[:, :, 2]
        )[:, :, None]
        arr = np.clip(luma + (arr - luma) * sat, 0.0, 1.0)

    return np.clip(np.rint(arr * np.float32(255.0)), 0.0, 255.0).astype(np.uint8)


def apply_monitor_calibration_u8(
    rgb_u8: np.ndarray,
    calib: DisplayCalibration,
) -> np.ndarray:
    """Apply MONITOR-ONLY LCD calibration preview (NEVER used during JPEG export!)."""
    if calib.is_neutral():
        return rgb_u8

    arr = rgb_u8.astype(np.float32)
    # Warmth (temp) & Green/Magenta tint shift
    r_mul = 1.0 + calib.temp * 0.022 + calib.tint * 0.012
    g_mul = 1.0 - calib.tint * 0.018
    b_mul = 1.0 - calib.temp * 0.022 + calib.tint * 0.012
    arr[:, :, 0] *= np.float32(r_mul)
    arr[:, :, 1] *= np.float32(g_mul)
    arr[:, :, 2] *= np.float32(b_mul)

    # Monitor contrast around mid-gray 127.5
    if calib.contrast != 0:
        c = np.float32(1.0 + calib.contrast * 0.06)
        arr = (arr - np.float32(127.5)) * c + np.float32(127.5)

    # Brightness offset
    if calib.brightness != 0:
        arr += np.float32(calib.brightness * 6.0)

    # Sunny Weather outdoor preview boost
    if calib.mode == "Sunny Weather":
        arr = arr * np.float32(1.10) + np.float32(10.0)

    return np.clip(np.rint(arr), 0.0, 255.0).astype(np.uint8)


def compute_histogram_stats(
    rgb_u8: np.ndarray,
    *,
    bins: int = 96,
    source_tag: str = "",
) -> HistogramStats:
    """Compute REAL RGB + BT.709 Luma histogram from exact post-Look, pre-OSD pixels."""
    arr_in = np.asarray(rgb_u8)
    if arr_in.ndim != 3 or arr_in.shape[2] != 3 or arr_in.size == 0:
        zeros = np.zeros(bins, dtype=np.float32)
        return HistogramStats(bins, zeros, zeros, zeros, zeros, 0.0, 0.0, 0.0, source_tag)

    # Fast vectorized uint8 bincount path (exact RGB bin counts vs np.histogram, ~4x faster)
    if arr_in.dtype == np.uint8:
        bin_idx = _get_hist_bin_idx(bins)
        r = arr_in[:, :, 0]
        g = arr_in[:, :, 1]
        b = arr_in[:, :, 2]

        ch_hists: list[np.ndarray] = []
        for ch_arr in (r, g, b):
            bc = np.bincount(ch_arr.ravel(), minlength=256)
            h = np.bincount(bin_idx, weights=bc, minlength=bins).astype(np.float32)
            ch_hists.append(np.convolve(h, _HIST_KERNEL, mode="same"))

        # Integer-scaled BT.709 luma (54/256=0.2109, 183/256=0.7148, 19/256=0.0742)
        luma_u8 = (
            (
                r.astype(np.uint16) * np.uint16(54)
                + g.astype(np.uint16) * np.uint16(183)
                + b.astype(np.uint16) * np.uint16(19)
                + np.uint16(128)
            )
            >> np.uint16(8)
        ).astype(np.uint8)
        bc_y = np.bincount(luma_u8.ravel(), minlength=256)
        hy = np.bincount(bin_idx, weights=bc_y, minlength=bins).astype(np.float32)
        hy_s = np.convolve(hy, _HIST_KERNEL, mode="same")

        cdf = np.cumsum(bc_y)
        luma_median = float(np.searchsorted(cdf, cdf[-1] * 0.5))
        clip_hi_pct = float(((r >= 252) | (g >= 252) | (b >= 252)).mean() * 100.0)
        clip_lo_pct = float(((r <= 3) & (g <= 3) & (b <= 3)).mean() * 100.0)

        return HistogramStats(
            bins=bins,
            r_hist=ch_hists[0],
            g_hist=ch_hists[1],
            b_hist=ch_hists[2],
            y_hist=hy_s,
            clip_hi_pct=round(clip_hi_pct, 4),
            clip_lo_pct=round(clip_lo_pct, 4),
            luma_median=round(luma_median, 2),
            source_tag=source_tag,
        )

    arr = arr_in.astype(np.float32, copy=False)
    luma = np.clip(
        0.2126 * arr[:, :, 0] + 0.7152 * arr[:, :, 1] + 0.0722 * arr[:, :, 2],
        0.0,
        255.0,
    )
    clip_hi_pct = float((arr >= 252.0).any(axis=2).mean() * 100.0)
    clip_lo_pct = float((arr <= 3.0).all(axis=2).mean() * 100.0)
    luma_median = float(np.median(luma))

    ch_hists_f: list[np.ndarray] = []
    for ch in range(3):
        h, _ = np.histogram(arr[:, :, ch], bins=bins, range=(0, 256))
        h_s = np.convolve(h.astype(np.float32), _HIST_KERNEL, mode="same")
        ch_hists_f.append(h_s)
    hy, _ = np.histogram(luma, bins=bins, range=(0, 256))
    hy_s = np.convolve(hy.astype(np.float32), _HIST_KERNEL, mode="same")

    return HistogramStats(
        bins=bins,
        r_hist=ch_hists_f[0],
        g_hist=ch_hists_f[1],
        b_hist=ch_hists_f[2],
        y_hist=hy_s,
        clip_hi_pct=round(clip_hi_pct, 4),
        clip_lo_pct=round(clip_lo_pct, 4),
        luma_median=round(luma_median, 2),
        source_tag=source_tag,
    )


@dataclass(frozen=True)
class RenderOutput:
    accepted: bool
    reason: str
    generation_id: int
    look_id: str
    params: LookParams
    pixels_u8: np.ndarray | None
    used_fallback_stock: bool = False
    error_message: str = ""


class SimulatorColorPipeline:
    """Thread-safe wrapper over read-only DualLookSession + atomic custom .cube LUTs (ID03).

    Key guarantees:
    - Loads frozen 33^3 JPEG LUTs ONCE via DualLookSession (read-only).
    - Reuses app.core.validate_custom_cube / validate_cube_file / apply_lut_tetrahedral READ-ONLY.
    - NEVER applies double attenuation (clear_v5 default = 75% == LR v5.1 100%).
    - Always computes from immutable clean source buffer (zero drift).
    - Fused row-strip processing (DEFAULT_STRIP_ROWS=64) slashes 24MP RAM peak with MAE == 0.0.
    - On ANY custom LUT import error, active LUT & previous profile remain 100% untouched.
    """

    def __init__(self, repo_root=REPO_ROOT) -> None:
        self.repo_root = repo_root
        self._lock = threading.Lock()
        self._generation_id: int = 0
        self._active_look: str = "clear_v5"
        self._look_history: list[str] = []
        self._params_by_look: dict[str, LookParams] = {
            lid: LookParams.default_for(lid) for lid in LOOK_ORDER
        }
        self._custom_luts: dict[str, CustomLutRecord] = {}
        self._custom_order: list[str] = []
        self._simulate_lut_error: str | None = None
        self._last_error: str = ""
        self.last_rollback_status: str = ""
        self.stale_dropped_count: int = 0
        self.fallback_count: int = 0
        self._session: DualLookSession | None = None
        self._strip_pool: ThreadPoolExecutor | None = None
        self.freeze_ok: bool = False
        self.freeze_summary: str = ""
        self._init_session()

    def _get_strip_pool(self) -> ThreadPoolExecutor:
        with self._lock:
            if self._strip_pool is None:
                self._strip_pool = ThreadPoolExecutor(
                    max_workers=DEFAULT_STRIP_WORKERS,
                    thread_name_prefix="a7c-strip",
                )
            return self._strip_pool

    def shutdown_pool(self) -> None:
        with self._lock:
            pool = self._strip_pool
            self._strip_pool = None
        if pool is not None:
            pool.shutdown(wait=False, cancel_futures=True)

    def _init_session(self) -> None:
        try:
            sess = DualLookSession(repo_root=self.repo_root, initial_look="clear_v5")
            self._session = sess
            self.freeze_ok = bool(sess.freeze_status.get("ok", False))
            vc = sess.freeze_status.get("verified_count", 0)
            ec = sess.freeze_status.get("expected_count", 13)
            self.freeze_summary = f"{vc}/{ec} SHA-256 OK"
        except (FreezeIntegrityError, Exception) as exc:  # noqa: BLE001
            self._session = None
            self.freeze_ok = False
            self.freeze_summary = f"FREEZE ERROR: {exc}"
            self._last_error = f"LUT init error: {exc} - fallback STOCK"
            self._active_look = "stock"

    @property
    def session(self) -> DualLookSession | None:
        return self._session

    @property
    def generation_id(self) -> int:
        with self._lock:
            return self._generation_id

    @property
    def active_look(self) -> str:
        with self._lock:
            return self._active_look

    def list_available_looks(self) -> tuple[str, ...]:
        with self._lock:
            return LOOK_ORDER + tuple(self._custom_order)

    def is_custom_look(self, look_id: str) -> bool:
        with self._lock:
            return look_id in self._custom_luts

    def get_custom_lut(self, look_id: str) -> CustomLutRecord | None:
        with self._lock:
            return self._custom_luts.get(look_id)

    def get_previous_look(self) -> str | None:
        with self._lock:
            return self._look_history[-1] if self._look_history else None

    def get_look_history(self) -> list[str]:
        with self._lock:
            return list(self._look_history)

    @staticmethod
    def get_capabilities() -> tuple[str, ...]:
        return SIMULATOR_CAPABILITIES

    def _compute_state_digest_locked(self) -> str:
        lid = self._active_look
        custom = self._custom_luts.get(lid)
        params = self._params_by_look.get(lid, LookParams.default_for(lid))
        digest_body = {
            "active_look": lid,
            "lut_sha256": custom.sha256 if custom is not None else None,
            "grid_size": int(custom.size) if custom is not None else (None if lid == "stock" else 33),
            "generation_id": int(self._generation_id),
            "active_params": params.to_dict(),
            "look_history": list(self._look_history),
        }
        return _canonical_sha256(digest_body)

    def compute_state_digest(self) -> str:
        """Compute canonical SHA-256 digest of current offline look state."""
        with self._lock:
            return self._compute_state_digest_locked()

    def export_look_state(
        self,
        *,
        session_id: str | None = None,
        include_custom_lut_grids: bool = True,
    ) -> dict[str, Any]:
        """Export contract-compliant offline Look state with checksum/integrity validation.

        BOUNDARY NOTE: Offline PC simulator app state recovery ONLY — NOT real Sony ILCE-7C
        body NVRAM / firmware recovery (isp_sync_gate = 0, REAL CAMERA DEPLOYMENT = NO-GO).
        """
        with self._lock:
            lid = self._active_look
            active_params = self._params_by_look.get(lid, LookParams.default_for(lid))
            params_by_look = {k: v.to_dict() for k, v in self._params_by_look.items()}
            amount_by_look = {k: int(v.strength_pct) for k, v in self._params_by_look.items()}
            custom_entries: dict[str, dict[str, Any]] = {}
            for cid in self._custom_order:
                rec = self._custom_luts[cid]
                entry: dict[str, Any] = rec.provenance_dict()
                if include_custom_lut_grids:
                    raw_f32 = np.ascontiguousarray(rec.grid_bgr_f32, dtype=np.float32).tobytes()
                    entry["grid_sha256"] = hashlib.sha256(raw_f32).hexdigest()
                    entry["grid_zlib_b64"] = base64.b64encode(zlib.compress(raw_f32, level=6)).decode("ascii")
                custom_entries[cid] = entry

            active_prov = (
                self._custom_luts[lid].provenance_dict()
                if lid in self._custom_luts
                else (
                    {
                        "look_id": "stock",
                        "source_type": "built_in_stock",
                        "size": None,
                        "sha256": "",
                        "private_bytes_copied": False,
                    }
                    if lid == "stock"
                    else {
                        "look_id": lid,
                        "source_type": "built_in_frozen",
                        "size": 33,
                        "domain_min": [0.0, 0.0, 0.0],
                        "domain_max": [1.0, 1.0, 1.0],
                        "private_bytes_copied": False,
                    }
                )
            )
            state_digest = self._compute_state_digest_locked()
            payload_body: dict[str, Any] = {
                "schema_version": STATE_SCHEMA_VERSION,
                "offline_recovery_boundary": STATE_RECOVERY_BOUNDARY_NOTE,
                "look_identity": {
                    "active_look": lid,
                    "look_history": list(self._look_history),
                    "known_looks": list(LOOK_ORDER) + list(self._custom_order),
                },
                "amount": {
                    "strength_pct": int(active_params.strength_pct),
                    "strength_norm": round(active_params.strength_pct / 100.0, 4),
                    "by_look": amount_by_look,
                },
                "runtime_parameters": {
                    "active_params": active_params.to_dict(),
                    "params_by_look": params_by_look,
                },
                "lut_provenance": {
                    "active": active_prov,
                    "custom_luts": custom_entries,
                    "custom_order": list(self._custom_order),
                },
                "snapshot_consistency": {
                    "generation_id": int(self._generation_id),
                    "state_digest": state_digest,
                },
                "session_compatibility": {
                    "simulator_version": SIMULATOR_VERSION,
                    "target_model": str(TARGET_DEVICE_PROFILE["model"]),
                    "fw_version": str(TARGET_DEVICE_PROFILE["fw_version"]),
                    "isp_sync_gate": int(ISP_SYNC_GATE),
                    "real_camera_deployment": str(REAL_CAMERA_DEPLOYMENT),
                    "session_id": session_id,
                },
            }
            payload_sha256 = _canonical_sha256(payload_body)
            payload_body["integrity_validation"] = {
                "algorithm": "sha256",
                "payload_sha256": payload_sha256,
            }
            payload_body["error_reporting"] = {
                "ok": True,
                "error_code": "",
                "message": "",
            }
            return payload_body

    def export_state_blob_b64(
        self,
        *,
        session_id: str | None = None,
        include_custom_lut_grids: bool = True,
    ) -> dict[str, Any]:
        """Serialize offline Look state into an integrity-checked base64 blob."""
        state = self.export_look_state(
            session_id=session_id,
            include_custom_lut_grids=include_custom_lut_grids,
        )
        blob_bytes = _canonical_json_bytes(state)
        blob_b64 = base64.b64encode(blob_bytes).decode("ascii")
        return {
            "ok": True,
            "schema_version": state["schema_version"],
            "state_blob_b64": blob_b64,
            "state_digest": state["snapshot_consistency"]["state_digest"],
            "payload_sha256": state["integrity_validation"]["payload_sha256"],
            "offline_recovery_boundary": STATE_RECOVERY_BOUNDARY_NOTE,
            "error_reporting": {"ok": True, "error_code": "", "message": ""},
        }

    def _corrupt_state_response(
        self,
        message: str,
        *,
        error_code: str = "STATE_CORRUPT",
        fallback_to_stock_on_invalid_active: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
            reverted = False
            if fallback_to_stock_on_invalid_active and not self._is_known_look_locked(self._active_look):
                self._active_look = "stock"
                self._generation_id += 1
                if self._session is not None:
                    self._session.select_look("stock")
                reverted = True
            preserved_look = self._active_look
            preserved_digest = self._compute_state_digest_locked()
            self._last_error = f"{error_code}: {message}"
        return {
            "ok": False,
            "error_code": error_code,
            "message": message,
            "preserved_active_look": preserved_look,
            "reverted_to_stock": reverted,
            "state_digest": preserved_digest,
            "offline_recovery_boundary": STATE_RECOVERY_BOUNDARY_NOTE,
            "error_reporting": {
                "ok": False,
                "error_code": error_code,
                "message": message,
            },
        }

    @staticmethod
    def _parse_params_dict(raw: Any) -> LookParams:
        if not isinstance(raw, dict):
            raise ValueError("params entry must be an object")
        req = ("strength_pct", "exposure_ev", "contrast", "highlights", "shadows", "saturation")
        for key in req:
            if key not in raw:
                raise ValueError(f"missing param {key!r}")
            v = raw[key]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
                raise ValueError(f"invalid non-finite param {key!r}={v!r}")
        p = LookParams(
            strength_pct=int(raw["strength_pct"]),
            exposure_ev=float(raw["exposure_ev"]),
            contrast=int(raw["contrast"]),
            highlights=int(raw["highlights"]),
            shadows=int(raw["shadows"]),
            saturation=int(raw["saturation"]),
        )
        if not (0 <= p.strength_pct <= 100):
            raise ValueError(f"strength_pct out of range: {p.strength_pct}")
        if not (-2.0 <= p.exposure_ev <= 2.0):
            raise ValueError(f"exposure_ev out of range: {p.exposure_ev}")
        for name, val in (
            ("contrast", p.contrast),
            ("highlights", p.highlights),
            ("shadows", p.shadows),
            ("saturation", p.saturation),
        ):
            if not (-50 <= val <= 50):
                raise ValueError(f"{name} out of range: {val}")
        return p.clamped()

    def restore_look_state(
        self,
        payload: dict[str, Any],
        *,
        fallback_to_stock_on_invalid_active: bool = False,
    ) -> dict[str, Any]:
        """Validate & atomically restore offline Look state; preserves current state on ANY error."""
        if not isinstance(payload, dict):
            return self._corrupt_state_response(
                "State payload must be a JSON object",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )

        required_top = (
            "schema_version",
            "look_identity",
            "amount",
            "runtime_parameters",
            "lut_provenance",
            "snapshot_consistency",
            "session_compatibility",
            "integrity_validation",
        )
        for key in required_top:
            if key not in payload:
                return self._corrupt_state_response(
                    f"Missing required state section: {key}",
                    fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
                )

        if payload.get("schema_version") != STATE_SCHEMA_VERSION:
            return self._corrupt_state_response(
                f"Unsupported state schema_version: {payload.get('schema_version')!r}",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )

        # 1. Verify integrity checksum BEFORE trusting any field
        integ = payload.get("integrity_validation")
        if not isinstance(integ, dict) or integ.get("algorithm") != "sha256":
            return self._corrupt_state_response(
                "Invalid integrity_validation header",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )
        declared_payload_sha = integ.get("payload_sha256")
        if not isinstance(declared_payload_sha, str) or len(declared_payload_sha) != 64:
            return self._corrupt_state_response(
                "Missing or malformed payload_sha256",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )
        body_for_hash = {
            k: v for k, v in payload.items()
            if k not in ("integrity_validation", "error_reporting")
        }
        try:
            actual_payload_sha = _canonical_sha256(body_for_hash)
        except Exception as exc:  # noqa: BLE001
            return self._corrupt_state_response(
                f"Canonical serialization failed: {exc}",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )
        if actual_payload_sha != declared_payload_sha:
            return self._corrupt_state_response(
                "Integrity checksum mismatch (payload_sha256 tampered or corrupt)",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )

        # 2. Verify session compatibility / governance locks
        compat = payload.get("session_compatibility")
        if not isinstance(compat, dict):
            return self._corrupt_state_response(
                "Invalid session_compatibility section",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )
        if compat.get("isp_sync_gate") != 0 or compat.get("real_camera_deployment") != "NO-GO":
            return self._corrupt_state_response(
                "Incompatible governance lock in session_compatibility",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )

        # 3. Validate custom LUT provenance & reconstruct grids off-lock
        lut_prov = payload.get("lut_provenance")
        if not isinstance(lut_prov, dict):
            return self._corrupt_state_response(
                "Invalid lut_provenance section",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )
        raw_custom_map = lut_prov.get("custom_luts", {})
        raw_custom_order = lut_prov.get("custom_order", [])
        if not isinstance(raw_custom_map, dict) or not isinstance(raw_custom_order, list):
            return self._corrupt_state_response(
                "Invalid custom_luts or custom_order",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )

        reconstructed_custom: dict[str, CustomLutRecord] = {}
        reconstructed_order: list[str] = []
        with self._lock:
            existing_custom_snapshot = dict(self._custom_luts)

        for cid in raw_custom_order:
            if not isinstance(cid, str) or cid not in raw_custom_map:
                return self._corrupt_state_response(
                    f"Missing custom LUT metadata for {cid!r}",
                    fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
                )
            entry = raw_custom_map[cid]
            if not isinstance(entry, dict):
                return self._corrupt_state_response(
                    f"Invalid custom LUT entry for {cid!r}",
                    fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
                )
            try:
                size = int(entry["size"])
                if size not in SUPPORTED_CUSTOM_CUBE_SIZES:
                    raise ValueError(f"Unsupported custom LUT size {size}")
                sha_hex = str(entry["sha256"])
                if len(sha_hex) != 64:
                    raise ValueError("Invalid custom LUT sha256")
                dmin = tuple(float(x) for x in entry["domain_min"])
                dmax = tuple(float(x) for x in entry["domain_max"])
                if len(dmin) != 3 or len(dmax) != 3:
                    raise ValueError("Invalid domain arity")
                if "grid_zlib_b64" in entry:
                    raw_z = base64.b64decode(str(entry["grid_zlib_b64"]), validate=True)
                    raw_f32 = zlib.decompress(raw_z)
                    expected_bytes = (size ** 3) * 3 * 4
                    if len(raw_f32) != expected_bytes:
                        raise ValueError("Decompressed grid byte size mismatch")
                    declared_gsha = str(entry.get("grid_sha256", ""))
                    if hashlib.sha256(raw_f32).hexdigest() != declared_gsha:
                        raise ValueError("Custom LUT grid_sha256 mismatch")
                    grid = np.frombuffer(raw_f32, dtype=np.float32).reshape((size, size, size, 3)).copy()
                    if not np.isfinite(grid).all() or float(grid.min()) < 0.0 or float(grid.max()) > 1.0:
                        raise ValueError("Custom LUT grid contains non-finite or out-of-range values")
                    grid.flags.writeable = False
                    rec = CustomLutRecord(
                        look_id=cid,
                        filename=str(entry.get("filename", f"{cid}.cube")),
                        display_name=str(entry.get("display_name", cid[:12])),
                        size=size,
                        point_count=size ** 3,
                        sha256=sha_hex,
                        domain_min=(dmin[0], dmin[1], dmin[2]),
                        domain_max=(dmax[0], dmax[1], dmax[2]),
                        source_type=str(entry.get("source_type", "custom_cube_offline")),
                        parser_api=str(entry.get("parser_api", "app.core.validate_custom_cube")),
                        grid_bgr_f32=grid,
                    )
                elif cid in existing_custom_snapshot and existing_custom_snapshot[cid].sha256 == sha_hex:
                    rec = existing_custom_snapshot[cid]
                else:
                    raise ValueError(f"Custom LUT grid unavailable for {cid!r}")
                reconstructed_custom[cid] = rec
                reconstructed_order.append(cid)
            except Exception as exc:  # noqa: BLE001
                return self._corrupt_state_response(
                    f"Corrupt custom LUT entry {cid!r}: {exc}",
                    fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
                )

        # 4. Validate look_identity, runtime_parameters, amount, snapshot_consistency
        ident = payload.get("look_identity")
        rparams = payload.get("runtime_parameters")
        amt = payload.get("amount")
        snap_cons = payload.get("snapshot_consistency")
        if not (isinstance(ident, dict) and isinstance(rparams, dict) and isinstance(amt, dict) and isinstance(snap_cons, dict)):
            return self._corrupt_state_response(
                "Malformed look_identity / runtime_parameters / amount / snapshot_consistency",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )

        known_restored = set(LOOK_ORDER) | set(reconstructed_custom.keys())
        target_look = ident.get("active_look")
        if not isinstance(target_look, str) or target_look not in known_restored:
            return self._corrupt_state_response(
                f"Unknown or missing active_look {target_look!r}",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )

        raw_history = ident.get("look_history")
        if not isinstance(raw_history, list) or any(not isinstance(h, str) or h not in known_restored for h in raw_history):
            return self._corrupt_state_response(
                "Invalid or unknown look_history entries",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )

        raw_gen = snap_cons.get("generation_id")
        if type(raw_gen) is not int or raw_gen < 0:
            return self._corrupt_state_response(
                f"Invalid generation_id {raw_gen!r}",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )

        raw_pbl = rparams.get("params_by_look")
        if not isinstance(raw_pbl, dict):
            return self._corrupt_state_response(
                "Invalid params_by_look",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )
        restored_params: dict[str, LookParams] = {lid: LookParams.default_for(lid) for lid in LOOK_ORDER}
        try:
            for lid, pd in raw_pbl.items():
                if lid in known_restored:
                    restored_params[lid] = self._parse_params_dict(pd)
            active_params = self._parse_params_dict(rparams.get("active_params"))
            restored_params[target_look] = active_params
        except Exception as exc:  # noqa: BLE001
            return self._corrupt_state_response(
                f"Invalid runtime_parameters: {exc}",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )

        if amt.get("strength_pct") != active_params.strength_pct:
            return self._corrupt_state_response(
                "Inconsistent amount.strength_pct vs runtime_parameters.active_params.strength_pct",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )

        # Verify state_digest consistency
        custom_active = reconstructed_custom.get(target_look)
        expected_digest = _canonical_sha256({
            "active_look": target_look,
            "lut_sha256": custom_active.sha256 if custom_active is not None else None,
            "grid_size": int(custom_active.size) if custom_active is not None else (None if target_look == "stock" else 33),
            "generation_id": raw_gen,
            "active_params": active_params.to_dict(),
            "look_history": list(raw_history),
        })
        if snap_cons.get("state_digest") != expected_digest:
            return self._corrupt_state_response(
                "snapshot_consistency.state_digest mismatch",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )

        # 5. Atomic commit under lock
        with self._lock:
            self._custom_luts = reconstructed_custom
            self._custom_order = reconstructed_order
            self._params_by_look = restored_params
            self._look_history = list(raw_history)[-_LOOK_HISTORY_LIMIT:]
            self._active_look = target_look
            self._generation_id = raw_gen
            self._last_error = ""
            if self._session is not None and target_look in LOOK_ORDER:
                self._session.select_look(target_look)
            final_digest = self._compute_state_digest_locked()

        return {
            "ok": True,
            "schema_version": STATE_SCHEMA_VERSION,
            "active_look": target_look,
            "generation_id": raw_gen,
            "state_digest": final_digest,
            "look_history_depth": len(raw_history),
            "offline_recovery_boundary": STATE_RECOVERY_BOUNDARY_NOTE,
            "error_reporting": {"ok": True, "error_code": "", "message": ""},
        }

    def restore_state_blob_b64(
        self,
        state_blob_b64: Any,
        *,
        fallback_to_stock_on_invalid_active: bool = False,
    ) -> dict[str, Any]:
        """Decode & restore an integrity-checked base64 Look state blob."""
        if not isinstance(state_blob_b64, str) or not state_blob_b64.strip():
            return self._corrupt_state_response(
                "Empty or non-string state_blob_b64",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )
        try:
            raw_bytes = base64.b64decode(state_blob_b64, validate=True)
            text = raw_bytes.decode("utf-8")
            payload = json.loads(text, parse_constant=_reject_non_finite_json_const)
        except Exception as exc:  # noqa: BLE001
            return self._corrupt_state_response(
                f"Failed to decode state_blob_b64: {exc}",
                fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
            )
        return self.restore_look_state(
            payload,
            fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
        )

    def get_lut_provenance(self, look_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            lid = look_id or self._active_look
            if lid in self._custom_luts:
                return self._custom_luts[lid].provenance_dict()
            if lid == "stock":
                return {
                    "look_id": "stock",
                    "source_type": "built_in_stock",
                    "size": None,
                    "sha256": "",
                    "private_bytes_copied": False,
                }
            return {
                "look_id": lid,
                "source_type": "built_in_frozen",
                "size": 33,
                "domain_min": [0.0, 0.0, 0.0],
                "domain_max": [1.0, 1.0, 1.0],
                "private_bytes_copied": False,
            }

    def get_params(self, look_id: str | None = None) -> LookParams:
        with self._lock:
            lid = look_id or self._active_look
            return self._params_by_look.get(lid, LookParams.default_for(lid))

    def get_all_params(self) -> dict[str, LookParams]:
        with self._lock:
            return dict(self._params_by_look)

    def inject_lut_error(self, message: str | None) -> None:
        """Test/fault hook to simulate invalid LUT state (verified in smoke tests)."""
        with self._lock:
            self._simulate_lut_error = message
            self._generation_id += 1

    def next_generation(self) -> int:
        with self._lock:
            self._generation_id += 1
            return self._generation_id

    def _is_known_look_locked(self, look_id: str) -> bool:
        return look_id in LOOK_ORDER or look_id in self._custom_luts

    def import_custom_lut(
        self,
        cube_path: Path | str,
        *,
        display_name: str | None = None,
        activate: bool = True,
    ) -> CustomLutRecord:
        """Atomically validate & load a custom .cube LUT (ID03).

        On ANY validation/IO error, raises CustomLutValidationError WITHOUT altering
        active look, history, params, custom registry, or generation_id.
        Duplicate imports (same SHA-256) are deduped idempotently without duplicating
        history or overwriting existing parameters.
        """
        rec = load_and_validate_custom_cube(cube_path, display_name=display_name)
        with self._lock:
            existing = self._custom_luts.get(rec.look_id)
            if existing is not None:
                target_rec = existing
            else:
                self._custom_luts[rec.look_id] = rec
                self._custom_order.append(rec.look_id)
                self._params_by_look[rec.look_id] = LookParams(strength_pct=100)
                target_rec = rec

            if activate:
                if self._active_look != target_rec.look_id:
                    self._look_history.append(self._active_look)
                    if len(self._look_history) > _LOOK_HISTORY_LIMIT:
                        self._look_history = self._look_history[-_LOOK_HISTORY_LIMIT:]
                    self._active_look = target_rec.look_id
                    self._generation_id += 1
            return target_rec

    def ensure_active_look_valid(self) -> tuple[bool, str]:
        """Verify active look is available; if missing custom LUT, revert safely to stock."""
        with self._lock:
            if self._is_known_look_locked(self._active_look):
                return True, self._active_look
            missing_id = self._active_look
            self._active_look = "stock"
            self._generation_id += 1
            if self._session is not None:
                self._session.select_look("stock")
            return False, f"CUSTOM LUT MISSING ({missing_id}) - reverted to STOCK"

    def rollback_look_status(self) -> tuple[bool, str, str]:
        """Roll back to previous valid Look and return explicit (rolled_back, look_id, status_code)."""
        with self._lock:
            while self._look_history:
                prev = self._look_history.pop()
                if self._is_known_look_locked(prev):
                    self._active_look = prev
                    self._generation_id += 1
                    self.last_rollback_status = "OK"
                    if self._session is not None and prev in LOOK_ORDER:
                        self._session.select_look(prev)
                    return True, prev, "OK"
            self.last_rollback_status = "NO_PREVIOUS_LOOK"
            return False, self._active_look, "NO_PREVIOUS_LOOK"

    def rollback_look(self) -> str:
        """Roll back cleanly to the previous valid Look in history (returns restored look_id).

        Sets self.last_rollback_status to 'OK' or 'NO_PREVIOUS_LOOK' so callers can
        distinguish empty history from an actual rollback.
        """
        _rolled, look_id, _code = self.rollback_look_status()
        return look_id

    def remove_custom_lut(self, look_id: str) -> bool:
        """Safely remove a custom LUT; rolls back cleanly if it was active."""
        with self._lock:
            if look_id not in self._custom_luts:
                return False
            self._custom_luts.pop(look_id, None)
            if look_id in self._custom_order:
                self._custom_order.remove(look_id)
            self._params_by_look.pop(look_id, None)
            self._look_history = [h for h in self._look_history if h != look_id]
            if self._active_look == look_id:
                fallback = "stock"
                while self._look_history:
                    cand = self._look_history.pop()
                    if self._is_known_look_locked(cand):
                        fallback = cand
                        break
                self._active_look = fallback
                if self._session is not None and fallback in LOOK_ORDER:
                    self._session.select_look(fallback)
            self._generation_id += 1
            return True

    def select_look(self, look_id: str) -> int:
        with self._lock:
            if not self._is_known_look_locked(look_id):
                raise ValueError(f"Unsupported look_id {look_id!r}")
            if self._active_look != look_id:
                self._look_history.append(self._active_look)
                if len(self._look_history) > _LOOK_HISTORY_LIMIT:
                    self._look_history = self._look_history[-_LOOK_HISTORY_LIMIT:]
            self._active_look = look_id
            self._generation_id += 1
            if self._session is not None and look_id in LOOK_ORDER:
                self._session.select_look(look_id)
            return self._generation_id

    def set_params(self, look_id: str, params: LookParams) -> int:
        clamped = params.clamped()
        with self._lock:
            if not self._is_known_look_locked(look_id):
                raise ValueError(f"Unsupported look_id {look_id!r}")
            self._params_by_look[look_id] = clamped
            self._generation_id += 1
            return self._generation_id

    def reset_look_params(self, look_id: str | None = None) -> int:
        with self._lock:
            lid = look_id or self._active_look
            self._params_by_look[lid] = LookParams.default_for(lid)
            self._generation_id += 1
            return self._generation_id

    def reset_all(self, *, default_look: str = "stock") -> int:
        with self._lock:
            for lid in LOOK_ORDER:
                self._params_by_look[lid] = LookParams.default_for(lid)
            for lid in self._custom_order:
                self._params_by_look[lid] = LookParams.default_for(lid)
            self._active_look = default_look if self._is_known_look_locked(default_look) else "stock"
            self._look_history.clear()
            self._simulate_lut_error = None
            self._last_error = ""
            self._generation_id += 1
            if self._session is not None and self._active_look in LOOK_ORDER:
                self._session.select_look(self._active_look)
            return self._generation_id

    def format_badge_label(self, look_id: str | None = None, params: LookParams | None = None) -> str:
        with self._lock:
            lid = look_id or self._active_look
            p = params or self._params_by_look.get(lid, LookParams.default_for(lid))
            custom = self._custom_luts.get(lid)
        mod_mark = "*" if p.has_tone_deltas() else ""
        if lid == "stock":
            return f"STOCK{mod_mark}"
        if custom is not None:
            short_name = custom.display_name[:12]
            return f"CUST {short_name} {p.strength_pct}%{mod_mark}"
        meta = LOOK_DISPLAY_META[lid]
        return f"HOANG {meta['short']} {p.strength_pct}%{mod_mark}"

    def _get_lut_grid_for(self, look_id: str) -> tuple[np.ndarray, bool]:
        """Return (read-only grid_bgr_f32, is_custom) for non-stock look."""
        with self._lock:
            sim_err = self._simulate_lut_error
            custom = self._custom_luts.get(look_id)
        if sim_err is not None:
            raise FreezeIntegrityError(sim_err)
        if custom is not None:
            return custom.grid_bgr_f32, True
        if self._session is None:
            raise FreezeIntegrityError("DualLookSession unavailable (LUT missing)")
        return self._session._jpeg_luts[look_id], False

    def _compute_pure(
        self,
        clean_rgb_u8: np.ndarray,
        look_id: str,
        params: LookParams,
        *,
        cancel_event: threading.Event | None = None,
        strip_rows: int = DEFAULT_STRIP_ROWS,
        use_pool: bool = True,
    ) -> np.ndarray:
        """Pure computation from immutable clean RGB uint8 buffer (NO double attenuation).

        For any image taller than strip_rows, fuses LUT tetrahedral apply AND tone deltas
        inside compact row strips (default 32 rows) so peak RAM stays minimal and output
        is bit-exact (MAE=0.0). UI preview calls pass use_pool=False so UI never queues
        behind full-res 24MP capture strips.
        """
        if cancel_event is not None and cancel_event.is_set():
            raise RenderCancelledError("cancelled_before_compute")
        if clean_rgb_u8.dtype != np.uint8 or clean_rgb_u8.ndim != 3 or clean_rgb_u8.shape[2] != 3:
            raise ValueError(f"Expected (H, W, 3) uint8 clean source, got {clean_rgb_u8.shape} {clean_rgb_u8.dtype}")

        h = int(clean_rgb_u8.shape[0])
        w = int(clean_rgb_u8.shape[1])
        has_deltas = params.has_tone_deltas()
        use_parallel = (
            use_pool
            and DEFAULT_STRIP_WORKERS > 1
            and h > strip_rows > 0
            and (h * w) >= _PARALLEL_PIXEL_THRESHOLD
        )

        # Bit-exact STOCK fast-path
        if look_id == "stock":
            if not has_deltas:
                out = np.array(clean_rgb_u8, dtype=np.uint8, copy=True)
                if cancel_event is not None and cancel_event.is_set():
                    raise RenderCancelledError("cancelled_after_stock_compute")
                return out
            if h > strip_rows > 0:
                out_u8 = np.empty_like(clean_rgb_u8)
                ranges = [(y0, min(h, y0 + strip_rows)) for y0 in range(0, h, strip_rows)]
                if use_parallel:
                    def _tone_strip(r: tuple[int, int]) -> None:
                        if cancel_event is not None and cancel_event.is_set():
                            raise RenderCancelledError("cancelled_during_stock_tone_strips")
                        y0, y1 = r
                        out_u8[y0:y1] = apply_tone_deltas_u8(clean_rgb_u8[y0:y1], params)

                    pool = self._get_strip_pool()
                    futs = [pool.submit(_tone_strip, r) for r in ranges]
                    try:
                        for fut in futs:
                            fut.result()
                    except BaseException:
                        for fut in futs:
                            fut.cancel()
                        raise
                else:
                    for y0, y1 in ranges:
                        if cancel_event is not None and cancel_event.is_set():
                            raise RenderCancelledError("cancelled_during_stock_tone_strips")
                        out_u8[y0:y1] = apply_tone_deltas_u8(clean_rgb_u8[y0:y1], params)
                if cancel_event is not None and cancel_event.is_set():
                    raise RenderCancelledError("cancelled_after_stock_compute")
                return out_u8
            base = np.array(clean_rgb_u8, dtype=np.uint8, copy=True)
            out = apply_tone_deltas_u8(base, params)
            if cancel_event is not None and cancel_event.is_set():
                raise RenderCancelledError("cancelled_after_stock_compute")
            return out

        lut, _is_custom = self._get_lut_grid_for(look_id)
        strength_f = max(0.0, min(1.0, params.strength_pct / 100.0))

        # Reuses app.core.apply_lut_tetrahedral (== tools.hoang_dual_look_engine.apply_cube_tetrahedral)
        if h > strip_rows > 0:
            out_u8 = np.empty_like(clean_rgb_u8)
            ranges = [(y0, min(h, y0 + strip_rows)) for y0 in range(0, h, strip_rows)]

            def _lut_strip(r: tuple[int, int]) -> None:
                if cancel_event is not None and cancel_event.is_set():
                    raise RenderCancelledError("cancelled_during_lut_strips")
                y0, y1 = r
                src_f = clean_rgb_u8[y0:y1].astype(np.float32) / np.float32(255.0)
                graded_f = apply_lut_tetrahedral(src_f, lut, strength=strength_f)
                strip_u8 = np.clip(np.rint(graded_f * np.float32(255.0)), 0.0, 255.0).astype(np.uint8)
                del src_f, graded_f
                if has_deltas:
                    toned_u8 = apply_tone_deltas_u8(strip_u8, params)
                    out_u8[y0:y1] = toned_u8
                    del toned_u8
                else:
                    out_u8[y0:y1] = strip_u8
                del strip_u8

            if use_parallel:
                pool = self._get_strip_pool()
                futs = [pool.submit(_lut_strip, r) for r in ranges]
                try:
                    for fut in futs:
                        fut.result()
                except BaseException:
                    for fut in futs:
                        fut.cancel()
                    raise
            else:
                for r in ranges:
                    _lut_strip(r)
            if cancel_event is not None and cancel_event.is_set():
                raise RenderCancelledError("cancelled_after_lut_strips")
            return out_u8

        src_f = clean_rgb_u8.astype(np.float32) / np.float32(255.0)
        graded_f = apply_lut_tetrahedral(src_f, lut, strength=strength_f)
        out_u8 = np.clip(np.rint(graded_f * np.float32(255.0)), 0.0, 255.0).astype(np.uint8)
        del src_f, graded_f
        return apply_tone_deltas_u8(out_u8, params)

    def render_snapshot(
        self,
        clean_rgb_u8: np.ndarray,
        *,
        look_id: str | None = None,
        params: LookParams | None = None,
        expected_generation: int | None = None,
        use_ticket: bool = False,
    ) -> RenderOutput:
        """Render from immutable clean source with generation_id race guard & error fallback."""
        with self._lock:
            eff_gen = self._generation_id if expected_generation is None else expected_generation
            if eff_gen != self._generation_id:
                self.stale_dropped_count += 1
                return RenderOutput(
                    accepted=False,
                    reason="stale_generation_before_start",
                    generation_id=eff_gen,
                    look_id=look_id or self._active_look,
                    params=params or self._params_by_look.get(look_id or self._active_look, LookParams()),
                    pixels_u8=None,
                )
            eff_look = look_id if look_id is not None else self._active_look
            eff_params = (
                params if params is not None else self._params_by_look.get(eff_look, LookParams.default_for(eff_look))
            ).clamped()
            ticket: RenderTicket | None = None
            if use_ticket and self._session is not None and eff_look in LOOK_ORDER:
                strength_f = 0.0 if eff_look == "stock" else eff_params.strength_pct / 100.0
                ticket = self._session.begin_render(
                    look_id=eff_look,
                    strength=strength_f,
                    source_rgb=clean_rgb_u8,
                )

        # Compute outside lock so UI thread stays snappy under rapid switching
        try:
            if ticket is not None and self._session is not None:
                with self._lock:
                    sim_err = self._simulate_lut_error
                if sim_err is not None:
                    raise FreezeIntegrityError(sim_err)
                if ticket.cancel_event.is_set():
                    raise RenderCancelledError("cancelled_before_ticket_render")
                res = self._session.render_ticket(ticket)
                if not res["accepted"] or res["pixels"] is None:
                    with self._lock:
                        self.stale_dropped_count += 1
                    return RenderOutput(
                        accepted=False,
                        reason=str(res.get("reason", "ticket_rejected")),
                        generation_id=eff_gen,
                        look_id=eff_look,
                        params=eff_params,
                        pixels_u8=None,
                    )
                pixels = apply_tone_deltas_u8(res["pixels"], eff_params)
            else:
                pixels = self._compute_pure(clean_rgb_u8, eff_look, eff_params, use_pool=False)
        except RenderCancelledError:
            with self._lock:
                self.stale_dropped_count += 1
            return RenderOutput(
                accepted=False,
                reason="ticket_cancelled",
                generation_id=eff_gen,
                look_id=eff_look,
                params=eff_params,
                pixels_u8=None,
            )
        except Exception as exc:  # noqa: BLE001
            fallback_pixels = np.array(clean_rgb_u8, dtype=np.uint8, copy=True)
            err_msg = f"LUT ERROR ({exc}) - safe fallback STOCK"
            with self._lock:
                self.fallback_count += 1
                self._last_error = err_msg
                still_current = eff_gen == self._generation_id
            if not still_current:
                with self._lock:
                    self.stale_dropped_count += 1
                return RenderOutput(
                    accepted=False,
                    reason="stale_generation_after_error",
                    generation_id=eff_gen,
                    look_id="stock",
                    params=LookParams.default_for("stock"),
                    pixels_u8=None,
                    used_fallback_stock=True,
                    error_message=err_msg,
                )
            return RenderOutput(
                accepted=True,
                reason="fallback_stock",
                generation_id=eff_gen,
                look_id="stock",
                params=LookParams.default_for("stock"),
                pixels_u8=fallback_pixels,
                used_fallback_stock=True,
                error_message=err_msg,
            )

        with self._lock:
            if eff_gen != self._generation_id:
                self.stale_dropped_count += 1
                return RenderOutput(
                    accepted=False,
                    reason="stale_generation_after_render",
                    generation_id=eff_gen,
                    look_id=eff_look,
                    params=eff_params,
                    pixels_u8=None,
                )
            return RenderOutput(
                accepted=True,
                reason="committed",
                generation_id=eff_gen,
                look_id=eff_look,
                params=eff_params,
                pixels_u8=pixels,
            )

    def render_for_capture(
        self,
        full_clean_rgb_u8: np.ndarray,
        *,
        look_id: str,
        params: LookParams,
        cancel_event: threading.Event | None = None,
        strip_rows: int = DEFAULT_STRIP_ROWS,
    ) -> tuple[np.ndarray, bool, str]:
        """Deterministic full-resolution render locked to exact shutter-press snapshot.

        ALWAYS uses compact row strips (default 64 rows) to bound peak RAM on 24MP images.
        """
        try:
            eff_params = params.clamped()
            out = self._compute_pure(
                full_clean_rgb_u8,
                look_id,
                eff_params,
                cancel_event=cancel_event,
                strip_rows=strip_rows,
            )
            return out, True, ""
        except RenderCancelledError:
            return np.empty((0, 0, 3), dtype=np.uint8), False, "CANCELLED"
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self.fallback_count += 1
            err = f"LUT ERROR ({exc}) - NO wrong-Look JPEG exported"
            return np.empty((0, 0, 3), dtype=np.uint8), False, err

    def render_with_overrides(
        self,
        clean_rgb_u8: np.ndarray,
        look_id: str,
        params: LookParams | None = None,
    ) -> np.ndarray:
        """Render thumbnail preview for Screen 02 Look Selector cards."""
        eff_params = (params or LookParams.default_for(look_id)).clamped()
        try:
            return self._compute_pure(clean_rgb_u8, look_id, eff_params, use_pool=False)
        except Exception:  # noqa: BLE001
            return np.array(clean_rgb_u8, dtype=np.uint8, copy=True)

    def get_metrics(self) -> dict[str, Any]:
        with self._lock:
            metrics: dict[str, Any] = {
                "generation_id": self._generation_id,
                "active_look": self._active_look,
                "custom_lut_count": len(self._custom_luts),
                "freeze_ok": self.freeze_ok,
                "freeze_summary": self.freeze_summary,
                "stale_dropped_count": self.stale_dropped_count,
                "fallback_count": self.fallback_count,
                "last_error": self._last_error,
            }
            if self._session is not None:
                sm = self._session.get_metrics()
                metrics["lut_disk_read_count"] = sm["lut_disk_read_count"]
                metrics["session_committed_count"] = sm["committed_count"]
                metrics["session_stale_discarded_count"] = sm["stale_discarded_count"]
            return metrics
