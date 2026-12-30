"""Complete headless state machine for Sony ILCE-7C 640x480 Offline LCD Simulator.

Supports all 9 approved screens (01, 01b, 02, 03, 04, 05, 06, 07, 08), physical button
dispatch, touch AF placement, custom .cube LUT import & rollback (ID03), monitor-only
LCD calibration with contrast + Before/After + Reset (ID14), disk-backed Playback with
honest AF Frame / NO AF DATA & EXIF 1/6/8 + pan/zoom (ID15), Protect-guarded Trash,
and low-RAM lifecycle cleanup (WP04 / G2).
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import gc
from pathlib import Path
import queue
import threading
import time
from typing import Any

import numpy as np
from PIL import Image

from . import (
    DEFAULT_SAMPLE_DIR,
    DEFAULT_SESSION_OUTPUT_DIR,
    LOOK_DISPLAY_META,
    LOOK_ORDER,
    LV_H,
    LV_W,
    LV_Y0,
    SCREEN_IDS,
    TARGET_DEVICE_PROFILE,
)
from .color_pipeline import (
    DisplayCalibration,
    HistogramStats,
    LookParams,
    SimulatorColorPipeline,
    compute_histogram_stats,
)
from .input_dispatch import (
    GestureEvent,
    GestureKind,
    LCDCoordinateSystem,
    LogicalKey,
    TOUCH_SIMULATION_METADATA,
    TouchGestureRecognizer,
    TouchHitRegion,
    TouchPolicyGuard,
)
from .lcd_renderer import render_lcd_frame
from .lut_importer import CustomLutRecord, CustomLutValidationError
from .session_storage import (
    CaptureCancelledError,
    LoadedSample,
    SessionStorage,
    ShotRecord,
    list_sample_images,
    load_sample_readonly,
    resolve_playback_display_af,
    validate_af_coords,
)


@dataclass(frozen=True)
class CaptureSnapshot:
    """Immutable shutter-press capture snapshot passed to the background worker thread."""

    capture_id: str
    source_rgb: np.ndarray  # read-only uint8 RGB buffer (shared view, zero 72MB copy)
    source_path: Path
    sample_snapshot: LoadedSample
    look_id: str
    look_badge: str
    strength_pct: int
    params: LookParams
    lut_provenance: dict[str, Any]
    af_frame: tuple[float, float, float, float] | None
    af_source: str
    protected: bool
    auto_open_playback: bool


@dataclass(frozen=True)
class CaptureEvent:
    """Thread-safe result event pushed by capture worker onto queue.Queue."""

    kind: str  # "completed" | "error" | "cancelled"
    capture_id: str
    look_id: str
    look_badge: str
    auto_open_playback: bool
    record: ShotRecord | None = None
    error_message: str = ""
    fallback_stock: bool = False
    elapsed_ms: float = 0.0


class SimulatorStateMachine:
    """Headless interactive Sony A7C LCD simulator state machine."""

    def __init__(
        self,
        *,
        sample_dir: Path | str = DEFAULT_SAMPLE_DIR,
        session_output_dir: Path | str = DEFAULT_SESSION_OUTPUT_DIR,
        repo_root: Path | None = None,
    ) -> None:
        self.pipeline = SimulatorColorPipeline(repo_root=repo_root) if repo_root else SimulatorColorPipeline()
        self.storage = SessionStorage(session_output_dir)
        self.coords = LCDCoordinateSystem()
        self.touch_guard = TouchPolicyGuard(drag_threshold_px=8)
        self.gesture_recognizer = TouchGestureRecognizer(coords=self.coords, drag_threshold_px=8)
        self.last_gesture: GestureEvent | None = None
        self.touch_metadata: dict[str, object] = dict(TOUCH_SIMULATION_METADATA)

        # Sample library (STRICTLY READ-ONLY)
        self.sample_dir = Path(sample_dir)
        self.sample_paths: list[Path] = list_sample_images(self.sample_dir)
        self.sample_index: int = 0
        self.current_sample: LoadedSample | None = None

        # Default to P17B_S07_ooc.jpg (3:2 landscape) if available
        for idx, p in enumerate(self.sample_paths):
            if "S07" in p.name.upper():
                self.sample_index = idx
                break

        # Navigation & 9-screen state
        self.screen_id: str = "01"
        self.last_live_screen: str = "01"
        self.selector_index: int = LOOK_ORDER.index("clear_v5")
        self.param_index: int = 0      # 0=strength,1=ev,2=contrast,3=hi,4=sh,5=sat
        self.calib_index: int = 0      # 0=temp,1=tint,2=contrast,3=brightness
        self.calib_show_before: bool = False
        self.settings_row: int = 1
        self.hud_opacity_pct: int = 75
        self.protect_default_guard: bool = False
        self.startup_look: str = "clear_v5"

        # Monitor-Only LCD Calibration
        self.calibration = DisplayCalibration()

        # Touch toggles
        self.touch_enabled: dict[str, bool] = {
            "touch_menu": True,
            "touch_fn": True,
            "touch_playback": True,
            "touch_af": True,
        }
        self.touch_ripple_xy: tuple[float, float] | None = None

        # AF & Electronic Level state
        self.af_x: float = 0.50
        self.af_y: float = 0.44
        self.af_w: float = 0.08
        self.af_h: float = 0.12
        self.af_locked: bool = False
        self.processing_active: bool = False
        self.roll_deg: float = 0.0
        self.pitch_deg: float = 0.0

        # Playback state (always disk-backed!)
        self.playback_index: int = 0
        self.playback_zoom_100: bool = False
        self.playback_show_af: bool = True
        self.zoom_center_x: float = 0.50
        self.zoom_center_y: float = 0.50
        self._playback_disk_rgb: np.ndarray | None = None
        self._playback_full_size: tuple[int, int] = (0, 0)
        self._playback_crop_box: tuple[int, int, int, int] = (0, 0, 0, 0)
        self.delete_hold_progress: float = 0.0

        # Buffers & telemetry
        self._live_post_look_rgb: np.ndarray | None = None
        self._live_render_cache_key: tuple[Any, ...] | None = None
        self._selector_thumbs: dict[str, np.ndarray] = {}
        self.last_histogram: HistogramStats | None = None
        self.last_hit_regions: list[TouchHitRegion] = []
        self.last_img_rect: tuple[int, int, int, int] = (0, 0, LV_W, LV_H)
        self.error_banner: str = ""
        self.toast_msg: str = ""
        self.sample_broken: bool = False
        self.last_capture_record: ShotRecord | None = None
        self.capture_error_count: int = 0

        # Async capture worker state (strict max_in_flight = 1, queue.Queue -> main thread)
        self.max_in_flight: int = 1
        self.async_shutter: bool = True
        self._capture_lock = threading.Lock()
        self._capture_busy: bool = False
        self._capture_seq: int = 0
        self._active_capture_id: str | None = None
        self._active_capture_badge: str = ""
        self._active_capture_thread: threading.Thread | None = None
        self._capture_cancel_event: threading.Event | None = None
        self.capture_event_queue: queue.Queue[CaptureEvent] = queue.Queue()
        self.capture_rejected_busy_count: int = 0
        self.capture_cancelled_count: int = 0
        self.last_capture_ui_return_ms: float = 0.0
        self.last_capture_elapsed_ms: float = 0.0
        self.last_capture_event: CaptureEvent | None = None

        # Initial load
        if not self.pipeline.freeze_ok:
            self.error_banner = self.pipeline._last_error or "Freeze LUT verify failed - fallback STOCK"
        self.load_current_sample()

    # ------------------------------------------------------------------
    # Sample loading, memory lifecycle & safe fallback
    # ------------------------------------------------------------------
    def _empty_fallback_rgb(self) -> np.ndarray:
        arr = np.zeros((LV_H, LV_W, 3), dtype=np.uint8)
        arr[:, :, :] = 18
        return arr

    def release_buffers(self, *, run_gc: bool = True) -> None:
        """Explicitly release large image buffers to reclaim Windows RSS promptly."""
        self._live_post_look_rgb = None
        self._live_render_cache_key = None
        self._playback_disk_rgb = None
        self._selector_thumbs = {}
        self.current_sample = None
        self.last_histogram = None
        self.storage.clear_playback_cache()
        if run_gc:
            gc.collect()

    def set_sample_folder(self, folder: Path | str) -> bool:
        paths = list_sample_images(folder)
        if not paths:
            self.error_banner = f"No valid images found in: {Path(folder).name}"
            return False
        self.sample_dir = Path(folder)
        self.sample_paths = paths
        self.sample_index = 0
        return self.load_current_sample()

    def load_sample_path(self, path: Path | str) -> bool:
        p = Path(path)
        # Invalidate any in-flight async preview render from the previous image (zero wrong-image return)
        self.pipeline.next_generation()
        # Release old 24MP sample buffer before decoding the new one so peaks do not stack
        self._live_post_look_rgb = None
        self._live_render_cache_key = None
        self._selector_thumbs = {}
        self.current_sample = None
        try:
            sample = load_sample_readonly(p)
        except Exception as exc:  # noqa: BLE001
            self.sample_broken = True
            self.current_sample = None
            self.pipeline.select_look("stock")
            self._live_post_look_rgb = self._empty_fallback_rgb()
            self._selector_thumbs = {}
            self.error_banner = f"IMAGE READ ERROR ({p.name}): {exc} - fallback STOCK"
            self.toast_msg = "Press Next Scene for valid image"
            return False

        self.sample_broken = False
        self.current_sample = sample
        self.error_banner = "" if self.pipeline.freeze_ok else (self.pipeline._last_error or "LUT error")
        self.af_locked = False
        self.rebuild_selector_thumbs()
        self.render_live_now()
        return True

    def load_current_sample(self) -> bool:
        if not self.sample_paths:
            self.sample_broken = True
            self.current_sample = None
            self._live_post_look_rgb = self._empty_fallback_rgb()
            self.error_banner = "No sample images - check read-only sample dir"
            return False
        self.sample_index = self.sample_index % len(self.sample_paths)
        return self.load_sample_path(self.sample_paths[self.sample_index])

    def step_scene(self, delta: int) -> bool:
        if not self.sample_paths:
            return False
        self.sample_index = (self.sample_index + delta) % len(self.sample_paths)
        ok = self.load_current_sample()
        if ok and self.current_sample is not None:
            self.toast_msg = f"Scene: {self.current_sample.name} ({self.sample_index + 1}/{len(self.sample_paths)})"
        return ok

    def rebuild_selector_thumbs(self) -> None:
        if self.current_sample is None:
            self._selector_thumbs = {}
            return
        src = self.current_sample.preview_rgb_u8
        im = Image.fromarray(src, mode="RGB")
        im.thumbnail((200, 140), Image.Resampling.LANCZOS)
        mini = np.array(im, dtype=np.uint8, copy=True)
        del im
        self._selector_thumbs = {
            lid: self.pipeline.render_with_overrides(mini, lid)
            for lid in LOOK_ORDER
        }
        del mini

    # ------------------------------------------------------------------
    # ID03: Custom .cube LUT import & rollback (atomic, safe)
    # ------------------------------------------------------------------
    def import_custom_lut_file(
        self,
        cube_path: Path | str,
        *,
        display_name: str | None = None,
        activate: bool = True,
    ) -> tuple[bool, CustomLutRecord | None, str]:
        """Validate & load custom .cube LUT atomically; never mutates active LUT on error."""
        try:
            rec = self.pipeline.import_custom_lut(
                cube_path,
                display_name=display_name,
                activate=activate,
            )
            if activate:
                self.render_live_now()
            msg = f"Loaded LUT {rec.display_name} ({rec.size}^3)"
            self.toast_msg = msg
            self.error_banner = "" if self.pipeline.freeze_ok else self.error_banner
            return True, rec, msg
        except CustomLutValidationError as exc:
            err = f"LUT IMPORT REJECTED: {exc}"
            self.error_banner = err
            return False, None, err
        except Exception as exc:  # noqa: BLE001
            err = f"LUT IMPORT ERROR: {exc}"
            self.error_banner = err
            return False, None, err

    def rollback_look(self) -> str:
        rolled_back, restored, code = self.pipeline.rollback_look_status()
        if not rolled_back:
            self.toast_msg = f"NO PREVIOUS LOOK ({code}) - History empty"
            return restored
        if restored in LOOK_ORDER:
            self.selector_index = LOOK_ORDER.index(restored)
        self.render_live_now()
        self.toast_msg = f"Rollback: {self.pipeline.format_badge_label(restored)}"
        return restored

    def export_look_state(
        self,
        *,
        session_id: str | None = None,
        include_custom_lut_grids: bool = True,
    ) -> dict[str, Any]:
        """Export offline simulator Look state (app-side ONLY, != camera body NVRAM)."""
        return self.pipeline.export_look_state(
            session_id=session_id,
            include_custom_lut_grids=include_custom_lut_grids,
        )

    def export_state_blob_b64(
        self,
        *,
        session_id: str | None = None,
        include_custom_lut_grids: bool = True,
    ) -> dict[str, Any]:
        return self.pipeline.export_state_blob_b64(
            session_id=session_id,
            include_custom_lut_grids=include_custom_lut_grids,
        )

    def restore_look_state(
        self,
        payload: dict[str, Any],
        *,
        fallback_to_stock_on_invalid_active: bool = False,
    ) -> dict[str, Any]:
        res = self.pipeline.restore_look_state(
            payload,
            fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
        )
        if res.get("ok"):
            if self.pipeline.active_look in LOOK_ORDER:
                self.selector_index = LOOK_ORDER.index(self.pipeline.active_look)
            self.rebuild_selector_thumbs()
            self.render_live_now()
            self.toast_msg = f"Restored: {self.pipeline.format_badge_label()}"
            self.error_banner = "" if self.pipeline.freeze_ok else self.error_banner
        else:
            self.error_banner = f"{res.get('error_code', 'STATE_CORRUPT')}: {res.get('message', 'Restore failed')}"
            self.toast_msg = "State restore rejected - active state preserved"
        return res

    def restore_state_blob_b64(
        self,
        state_blob_b64: Any,
        *,
        fallback_to_stock_on_invalid_active: bool = False,
    ) -> dict[str, Any]:
        res = self.pipeline.restore_state_blob_b64(
            state_blob_b64,
            fallback_to_stock_on_invalid_active=fallback_to_stock_on_invalid_active,
        )
        if res.get("ok"):
            if self.pipeline.active_look in LOOK_ORDER:
                self.selector_index = LOOK_ORDER.index(self.pipeline.active_look)
            self.rebuild_selector_thumbs()
            self.render_live_now()
            self.toast_msg = f"Restored: {self.pipeline.format_badge_label()}"
            self.error_banner = "" if self.pipeline.freeze_ok else self.error_banner
        else:
            self.error_banner = f"{res.get('error_code', 'STATE_CORRUPT')}: {res.get('message', 'Restore failed')}"
            self.toast_msg = "State restore rejected - active state preserved"
        return res

    def set_af_point(
        self,
        af_x: Any,
        af_y: Any,
        af_w: Any | None = None,
        af_h: Any | None = None,
    ) -> bool:
        """Validate and set AF coordinates; strictly rejects non-finite or out-of-range values."""
        w_val = self.af_w if af_w is None else af_w
        h_val = self.af_h if af_h is None else af_h
        valid = validate_af_coords(af_x, af_y, w_val, h_val)
        if valid is None:
            self.toast_msg = "NO AF DATA - Invalid AF coords rejected"
            return False
        self.af_x, self.af_y, self.af_w, self.af_h = valid
        self.touch_ripple_xy = (self.af_x, self.af_y)
        return True

    def trigger_touch_fn(self, action: str = "open_look") -> str:
        """Execute a real Touch Fn quick-control action (not just an ON/OFF toggle)."""
        if not self.touch_enabled.get("touch_fn", True):
            self.toast_msg = "Touch Fn is OFF"
            return "touch_fn_disabled"
        if action == "open_look":
            self.go_to_screen("02")
            return "fn_open_look"
        if action == "cycle_look":
            avail = self.pipeline.list_available_looks()
            cur_i = avail.index(self.pipeline.active_look) if self.pipeline.active_look in avail else 0
            nxt = avail[(cur_i + 1) % len(avail)]
            self.select_look_now(nxt)
            self.toast_msg = f"Touch Fn Look: {self.pipeline.format_badge_label()}"
            return "fn_cycle_look"
        if action == "open_params":
            self.go_to_screen("03")
            return "fn_open_params"
        if action == "rollback":
            self.rollback_look()
            return "fn_rollback_look"
        return "fn_unknown_action"

    def recover_missing_custom_lut(self, cube_path: Path | str | None = None) -> tuple[bool, str]:
        """Handle missing custom LUT path or unavailable active custom LUT cleanly.

        Safely reverts to STOCK with a clear 7-bit ASCII warning without crashing.
        """
        if cube_path is not None:
            p = Path(cube_path)
            if not p.is_file():
                self.pipeline.select_look("stock")
                self.selector_index = LOOK_ORDER.index("stock")
                self.render_live_now()
                msg = f"CUSTOM LUT MISSING ({p.name}) - reverted to STOCK"
                self.error_banner = msg
                self.toast_msg = "Reverted to STOCK"
                return False, msg
            ok, _rec, msg = self.import_custom_lut_file(p, activate=True)
            if not ok:
                self.pipeline.select_look("stock")
                self.selector_index = LOOK_ORDER.index("stock")
                self.render_live_now()
                warn = f"CUSTOM LUT UNAVAILABLE ({p.name}) - reverted to STOCK"
                self.error_banner = warn
                return False, warn
            return True, msg

        valid, msg = self.pipeline.ensure_active_look_valid()
        if not valid:
            self.selector_index = LOOK_ORDER.index("stock")
            self.render_live_now()
            self.error_banner = msg
            self.toast_msg = "Reverted to STOCK"
            return False, msg
        return True, msg

    # ------------------------------------------------------------------
    # Rendering & race guard
    # ------------------------------------------------------------------
    def render_live_now(self, *, use_ticket: bool = False) -> bool:
        if self.current_sample is None:
            self._live_post_look_rgb = self._empty_fallback_rgb()
            self._live_render_cache_key = None
            return False
        gen = self.pipeline.generation_id
        active_look = self.pipeline.active_look
        active_params = self.pipeline.get_params(active_look)
        cache_key = (
            id(self.current_sample.preview_rgb_u8),
            gen,
            active_look,
            active_params,
            self.pipeline._simulate_lut_error,
        )
        if not use_ticket and self._live_post_look_rgb is not None and self._live_render_cache_key == cache_key:
            return True
        out = self.pipeline.render_snapshot(
            self.current_sample.preview_rgb_u8,
            expected_generation=gen,
            use_ticket=use_ticket,
        )
        if not out.accepted or out.pixels_u8 is None:
            return False
        self._live_post_look_rgb = out.pixels_u8
        if out.used_fallback_stock:
            self._live_render_cache_key = None
            self.error_banner = out.error_message
            self.pipeline.select_look("stock")
        else:
            self._live_render_cache_key = cache_key
        return True

    def get_live_post_look_rgb(self) -> np.ndarray:
        if self._live_post_look_rgb is None:
            self.render_live_now()
        return self._live_post_look_rgb if self._live_post_look_rgb is not None else self._empty_fallback_rgb()

    def apply_async_render_result(self, out) -> bool:
        if not out.accepted or out.pixels_u8 is None:
            return False
        if out.generation_id != self.pipeline.generation_id:
            self.pipeline.stale_dropped_count += 1
            return False
        self._live_post_look_rgb = out.pixels_u8
        self._live_render_cache_key = None
        if out.used_fallback_stock:
            self.error_banner = out.error_message
        return True

    # ------------------------------------------------------------------
    # Playback disk loading (NEVER reads from RAM live buffer!)
    # ------------------------------------------------------------------
    def _refresh_playback_from_disk(self) -> bool:
        if not self.storage.shots:
            self._playback_disk_rgb = None
            self._playback_full_size = (0, 0)
            self._playback_crop_box = (0, 0, 0, 0)
            return False
        self.playback_index = max(0, min(len(self.storage.shots) - 1, self.playback_index))
        rec = self.storage.shots[self.playback_index]
        try:
            if self.playback_zoom_100:
                arr, fsize, cbox = self.storage.load_zoom_100_crop_from_disk(
                    rec,
                    center_norm_x=self.zoom_center_x,
                    center_norm_y=self.zoom_center_y,
                    viewport_w=LV_W,
                    viewport_h=LV_H,
                )
                self._playback_disk_rgb = arr
                self._playback_full_size = fsize
                self._playback_crop_box = cbox
            else:
                arr, fsize = self.storage.load_playback_image_from_disk(rec, box=(LV_W, LV_H))
                self._playback_disk_rgb = arr
                self._playback_full_size = fsize
                self._playback_crop_box = (0, 0, fsize[0], fsize[1])
            return True
        except Exception as exc:  # noqa: BLE001
            self.error_banner = f"PLAYBACK DISK READ ERROR: {exc}"
            self._playback_disk_rgb = self._empty_fallback_rgb()
            return False

    def enter_playback(self, index: int | None = None) -> None:
        if index is not None:
            self.playback_index = index
        elif self.storage.shots:
            self.playback_index = len(self.storage.shots) - 1
        self.playback_zoom_100 = False
        self.delete_hold_progress = 0.0
        self.screen_id = "06"
        self._refresh_playback_from_disk()

    def toggle_playback_af(self) -> bool:
        self.playback_show_af = not self.playback_show_af
        self.toast_msg = f"AF Frame: {'ON' if self.playback_show_af else 'OFF'}"
        return self.playback_show_af

    def toggle_playback_zoom(self) -> bool:
        if self.screen_id != "06" or not self.storage.shots:
            return False
        rec = self.storage.shots[self.playback_index]
        self.playback_zoom_100 = not self.playback_zoom_100
        if self.playback_zoom_100:
            disp_af = resolve_playback_display_af(rec)
            if disp_af is not None:
                self.zoom_center_x, self.zoom_center_y = disp_af[0], disp_af[1]
                self.toast_msg = "Zoom 100% 1:1 at AF Frame"
            else:
                self.zoom_center_x, self.zoom_center_y = 0.50, 0.50
                self.toast_msg = "Zoom 100% 1:1 (NO AF DATA)"
        else:
            self.toast_msg = "Exit Zoom 100%"
        self._refresh_playback_from_disk()
        return self.playback_zoom_100

    def pan_zoom(self, dx_norm: float, dy_norm: float) -> None:
        if self.screen_id == "06" and self.playback_zoom_100 and self.storage.shots:
            self.zoom_center_x = max(0.0, min(1.0, self.zoom_center_x + dx_norm))
            self.zoom_center_y = max(0.0, min(1.0, self.zoom_center_y + dy_norm))
            self._refresh_playback_from_disk()

    # ------------------------------------------------------------------
    # Capture cycle: Half-Press -> Full-Press -> Async Worker -> Export -> Playback
    # ------------------------------------------------------------------
    def is_capture_busy(self) -> bool:
        with self._capture_lock:
            return self._capture_busy

    def active_capture_info(self) -> tuple[str | None, str]:
        with self._capture_lock:
            return self._active_capture_id, self._active_capture_badge

    def half_press(self) -> None:
        if self.screen_id not in ("01", "01b"):
            self.screen_id = self.last_live_screen
            self.delete_hold_progress = 0.0
        self.af_locked = True
        self.toast_msg = f"AF Lock ({self.af_x:.2f}, {self.af_y:.2f})"

    def _capture_worker(self, snap: CaptureSnapshot, cancel_event: threading.Event) -> None:
        """Background worker thread: 24 MP strip LUT + atomic Q95 4:4:4 JPEG write."""
        t0 = time.perf_counter()
        full_out: np.ndarray | None = None
        h_stats: HistogramStats | None = None
        try:
            if cancel_event.is_set():
                self.capture_event_queue.put(
                    CaptureEvent(
                        kind="cancelled",
                        capture_id=snap.capture_id,
                        look_id=snap.look_id,
                        look_badge=snap.look_badge,
                        auto_open_playback=False,
                        error_message="CANCELLED",
                        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                    )
                )
                return

            full_out, ok, err_msg = self.pipeline.render_for_capture(
                snap.source_rgb,
                look_id=snap.look_id,
                params=snap.params,
                cancel_event=cancel_event,
            )
            if not ok:
                if err_msg == "CANCELLED" or cancel_event.is_set():
                    self.capture_event_queue.put(
                        CaptureEvent(
                            kind="cancelled",
                            capture_id=snap.capture_id,
                            look_id=snap.look_id,
                            look_badge=snap.look_badge,
                            auto_open_playback=False,
                            error_message="CANCELLED",
                            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                        )
                    )
                    return
                self.capture_event_queue.put(
                    CaptureEvent(
                        kind="error",
                        capture_id=snap.capture_id,
                        look_id=snap.look_id,
                        look_badge=snap.look_badge,
                        auto_open_playback=False,
                        error_message=err_msg,
                        fallback_stock=True,
                        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                    )
                )
                return

            if cancel_event.is_set():
                self.capture_event_queue.put(
                    CaptureEvent(
                        kind="cancelled",
                        capture_id=snap.capture_id,
                        look_id=snap.look_id,
                        look_badge=snap.look_badge,
                        auto_open_playback=False,
                        error_message="CANCELLED",
                        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                    )
                )
                return

            h_stats = compute_histogram_stats(full_out[::4, ::4, :], bins=96, source_tag=snap.look_id)
            af_x, af_y, af_w, af_h = (
                snap.af_frame if snap.af_frame is not None else (None, None, None, None)
            )

            record = self.storage.export_capture(
                pixels_u8=full_out,
                sample=snap.sample_snapshot,
                look_id=snap.look_id,
                look_label=snap.look_badge,
                strength_pct=snap.strength_pct,
                params=snap.params.to_dict(),
                af_x=af_x,
                af_y=af_y,
                af_w=af_w,
                af_h=af_h,
                af_source=snap.af_source,
                af_coord_space="display",
                lut_provenance=snap.lut_provenance,
                hist_luma_median=h_stats.luma_median,
                protected=snap.protected,
                cancel_event=cancel_event,
            )
            self.capture_event_queue.put(
                CaptureEvent(
                    kind="completed",
                    capture_id=snap.capture_id,
                    look_id=snap.look_id,
                    look_badge=snap.look_badge,
                    auto_open_playback=snap.auto_open_playback,
                    record=record,
                    elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                )
            )
        except CaptureCancelledError:
            self.capture_event_queue.put(
                CaptureEvent(
                    kind="cancelled",
                    capture_id=snap.capture_id,
                    look_id=snap.look_id,
                    look_badge=snap.look_badge,
                    auto_open_playback=False,
                    error_message="CANCELLED",
                    elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                )
            )
        except Exception as exc:  # noqa: BLE001
            # Keep exact keyword "GHI FILE" for unmodified smoke_test_phase20.py; LCD renderer displays ASCII.
            self.capture_event_queue.put(
                CaptureEvent(
                    kind="error",
                    capture_id=snap.capture_id,
                    look_id=snap.look_id,
                    look_badge=snap.look_badge,
                    auto_open_playback=False,
                    error_message=f"LỖI GHI FILE ({exc}) — Chưa xuất JPEG!",
                    fallback_stock=False,
                    elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                )
            )
        finally:
            del full_out, h_stats

    def start_capture_async(self, *, auto_open_playback: bool = True) -> tuple[bool, str, str]:
        """Accept shutter press immediately and dispatch 24 MP capture to 1 background worker."""
        t0 = time.perf_counter()
        if self.sample_broken or self.current_sample is None:
            self.capture_error_count += 1
            msg = "CHẶN CHỤP: Ảnh nguồn lỗi — KHÔNG xuất JPEG sai!"
            self.error_banner = msg
            self.last_capture_ui_return_ms = (time.perf_counter() - t0) * 1000.0
            return False, "", msg

        with self._capture_lock:
            if self._capture_busy:
                self.capture_rejected_busy_count += 1
                busy_msg = "ĐANG XỬ LÝ ẢNH — Vui lòng chờ..."
                self.toast_msg = busy_msg
                self.last_capture_ui_return_ms = (time.perf_counter() - t0) * 1000.0
                return False, self._active_capture_id or "", busy_msg

            if not self.af_locked:
                self.af_locked = True

            self._capture_seq += 1
            cap_id = f"CAP_{self._capture_seq:04d}"

            snap_sample = self.current_sample
            src_rgb = snap_sample.full_rgb_u8
            if src_rgb.flags.writeable:
                src_rgb = np.array(src_rgb, dtype=np.uint8, copy=True)
                src_rgb.flags.writeable = False

            snap_look = self.pipeline.active_look
            snap_params = self.pipeline.get_params(snap_look)
            snap_badge = self.pipeline.format_badge_label(snap_look, snap_params)
            snap_prov = self.pipeline.get_lut_provenance(snap_look)
            valid_af = validate_af_coords(self.af_x, self.af_y, self.af_w, self.af_h)
            snapshot = CaptureSnapshot(
                capture_id=cap_id,
                source_rgb=src_rgb,
                source_path=snap_sample.path,
                sample_snapshot=snap_sample,
                look_id=snap_look,
                look_badge=snap_badge,
                strength_pct=int(snap_params.strength_pct),
                params=snap_params,
                lut_provenance=snap_prov,
                af_frame=valid_af,
                af_source="SIMULATOR_USER_AF" if valid_af is not None else "MISSING",
                protected=bool(self.protect_default_guard),
                auto_open_playback=bool(auto_open_playback),
            )
            cancel_event = threading.Event()
            worker = threading.Thread(
                target=self._capture_worker,
                args=(snapshot, cancel_event),
                name=f"a7c-capture-{cap_id}",
                daemon=True,
            )
            self._capture_busy = True
            self._active_capture_id = cap_id
            self._active_capture_badge = snap_badge
            self._active_capture_thread = worker
            self._capture_cancel_event = cancel_event
            self.processing_active = True
            self.toast_msg = ""
            worker.start()

        self.last_capture_ui_return_ms = (time.perf_counter() - t0) * 1000.0
        return True, cap_id, f"Processing {cap_id} ({snap_badge})..."

    def drain_capture_events(self) -> list[CaptureEvent]:
        events: list[CaptureEvent] = []
        while True:
            try:
                ev = self.capture_event_queue.get_nowait()
            except queue.Empty:
                break
            events.append(ev)
            self.last_capture_event = ev
            self.last_capture_elapsed_ms = ev.elapsed_ms

            with self._capture_lock:
                self._capture_busy = False
                self._active_capture_id = None
                self._active_capture_badge = ""
                self._active_capture_thread = None
                self._capture_cancel_event = None
            self.processing_active = False

            if ev.kind == "completed" and ev.record is not None:
                jpg_ok = self.storage.get_jpeg_path(ev.record).is_file()
                meta_ok = self.storage.get_meta_path(ev.record).is_file()
                if jpg_ok and meta_ok and any(s.shot_id == ev.record.shot_id for s in self.storage.shots):
                    self.last_capture_record = ev.record
                    self.toast_msg = f"Saved: {ev.record.shot_id} ({ev.look_badge})"
                    if ev.auto_open_playback:
                        self.enter_playback(len(self.storage.shots) - 1)
                else:
                    self.capture_error_count += 1
                    self.error_banner = f"EXPORT VERIFY FAILED: {ev.record.shot_id} incomplete on disk!"
                    self.toast_msg = ""
            elif ev.kind == "cancelled":
                self.capture_cancelled_count += 1
                self.storage.cleanup_temp_files()
                self.toast_msg = f"Cancelled {ev.capture_id} - 0 partial files"
            elif ev.kind == "error":
                self.capture_error_count += 1
                self.storage.cleanup_temp_files()
                self.error_banner = ev.error_message
                if ev.fallback_stock:
                    self.pipeline.select_look("stock")
                    self.render_live_now()
        return events

    def wait_for_capture(self, timeout: float = 120.0) -> CaptureEvent | None:
        with self._capture_lock:
            worker = self._active_capture_thread
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=timeout)
            if worker.is_alive():
                return None
        events = self.drain_capture_events()
        if events:
            return events[-1]
        return self.last_capture_event

    def cancel_active_capture(self, timeout: float = 15.0) -> bool:
        with self._capture_lock:
            ev = self._capture_cancel_event
            worker = self._active_capture_thread
        if ev is not None:
            ev.set()
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=timeout)
            if worker.is_alive():
                return False
        self.drain_capture_events()
        with self._capture_lock:
            self._capture_busy = False
            self._active_capture_id = None
            self._active_capture_badge = ""
            self._active_capture_thread = None
            self._capture_cancel_event = None
        self.processing_active = False
        self.storage.cleanup_temp_files()
        return True

    def shutdown(self, timeout: float = 15.0) -> bool:
        ok = self.cancel_active_capture(timeout=timeout)
        self.storage.cleanup_temp_files()
        self.pipeline.shutdown_pool()
        self.release_buffers(run_gc=False)
        return ok

    def full_press_capture(
        self,
        *,
        auto_open_playback: bool = True,
        timeout: float = 120.0,
    ) -> tuple[bool, ShotRecord | None, str]:
        accepted, _, msg = self.start_capture_async(auto_open_playback=auto_open_playback)
        if not accepted:
            return False, None, msg
        ev = self.wait_for_capture(timeout=timeout)
        if ev is None:
            self.cancel_active_capture(timeout=5.0)
            return False, None, "Capture worker timed out."
        if ev.kind == "completed" and ev.record is not None:
            return True, ev.record, ""
        return False, None, ev.error_message or "CANCELLED"

    # ------------------------------------------------------------------
    # Look / Parameter / Calibration / Reset helpers
    # ------------------------------------------------------------------
    def select_look_now(self, look_id: str) -> None:
        self.pipeline.select_look(look_id)
        if look_id in LOOK_ORDER:
            self.selector_index = LOOK_ORDER.index(look_id)
        self.render_live_now()
        self.toast_msg = f"Look: {self.pipeline.format_badge_label()}"

    def adjust_active_param(self, delta_steps: int) -> None:
        lid = self.pipeline.active_look
        p = self.pipeline.get_params(lid)
        if self.param_index == 0:
            p = replace(p, strength_pct=p.strength_pct + delta_steps * 5)
        elif self.param_index == 1:
            p = replace(p, exposure_ev=p.exposure_ev + delta_steps * 0.25)
        elif self.param_index == 2:
            p = replace(p, contrast=p.contrast + delta_steps * 5)
        elif self.param_index == 3:
            p = replace(p, highlights=p.highlights + delta_steps * 5)
        elif self.param_index == 4:
            p = replace(p, shadows=p.shadows + delta_steps * 5)
        elif self.param_index == 5:
            p = replace(p, saturation=p.saturation + delta_steps * 5)
        self.pipeline.set_params(lid, p)
        self.render_live_now()

    def adjust_calibration(self, delta_steps: int) -> None:
        c = self.calibration
        if self.calib_index == 0:
            c = replace(c, temp=c.temp + delta_steps)
        elif self.calib_index == 1:
            c = replace(c, tint=c.tint + delta_steps)
        elif self.calib_index == 2:
            c = replace(c, contrast=c.contrast + delta_steps)
        elif self.calib_index == 3:
            c = replace(c, brightness=c.brightness + delta_steps)
        self.calibration = c.clamped()

    def toggle_calib_before_after(self) -> bool:
        self.calib_show_before = not self.calib_show_before
        self.toast_msg = "LCD Cal: BEFORE (Neutral)" if self.calib_show_before else "LCD Cal: AFTER (Preview)"
        return self.calib_show_before

    def reset_calibration(self) -> None:
        self.calibration = DisplayCalibration()
        self.calib_show_before = False
        self.toast_msg = "LCD Monitor-Only reset (0/0/0/0)"

    def safe_default_reset(self) -> None:
        self.pipeline.reset_all(default_look="stock")
        self.calibration = DisplayCalibration()
        self.calib_show_before = False
        self.touch_enabled = {
            "touch_menu": True,
            "touch_fn": True,
            "touch_playback": True,
            "touch_af": True,
        }
        self.af_x, self.af_y = 0.50, 0.44
        self.af_locked = False
        self.touch_ripple_xy = None
        self.roll_deg = 0.0
        self.pitch_deg = 0.0
        self.hud_opacity_pct = 75
        self.selector_index = LOOK_ORDER.index("stock")
        self.error_banner = ""
        self.rebuild_selector_thumbs()
        self.render_live_now()
        self.toast_msg = "Safe reset: STOCK | 0 delta | LCD neutral"

    def go_to_screen(self, screen_id: str) -> None:
        if screen_id not in SCREEN_IDS:
            return
        # Cleanly cancel any in-flight touch gesture on screen switch
        self.cancel_active_gesture("screen_switch")
        self.toast_msg = ""
        if screen_id != "07" and "PROTECT" in self.error_banner.upper():
            self.error_banner = ""
        if screen_id in ("01", "01b"):
            self.last_live_screen = screen_id
            self.screen_id = screen_id
            self.delete_hold_progress = 0.0
            self.render_live_now()
        elif screen_id == "02":
            if self.pipeline.active_look in LOOK_ORDER:
                self.selector_index = LOOK_ORDER.index(self.pipeline.active_look)
            self.rebuild_selector_thumbs()
            self.screen_id = "02"
        elif screen_id == "06":
            self.enter_playback()
        elif screen_id == "07":
            if self.storage.shots:
                self.screen_id = "07"
                self.delete_hold_progress = 0.0
                if self.storage.shots[self.playback_index].protected:
                    self.error_banner = "PROTECTED: DELETE BLOCKED!"
            else:
                self.toast_msg = "No simulated shot to delete"
        else:
            self.screen_id = screen_id
            if screen_id in ("03", "04", "05"):
                self.render_live_now()

    # ------------------------------------------------------------------
    # Physical button & logical key dispatcher
    # ------------------------------------------------------------------
    def handle_key(self, key: LogicalKey) -> None:
        # Cleanly resolve simultaneous touch + physical key by cancelling active pointer gesture
        if self.gesture_recognizer.is_active:
            self.cancel_active_gesture("physical_key_interrupt")
        if key == LogicalKey.SHUTTER_HALF:
            self.half_press()
            return
        if key == LogicalKey.SHUTTER_FULL:
            if self.async_shutter:
                self.start_capture_async(auto_open_playback=True)
            else:
                self.full_press_capture(auto_open_playback=True)
            return

        sc = self.screen_id

        if sc == "07":
            if key in (LogicalKey.BACK, LogicalKey.OK, LogicalKey.MENU):
                self.screen_id = "06"
                self.delete_hold_progress = 0.0
                self.toast_msg = "Delete cancelled - shot safe"
            elif key == LogicalKey.PROTECT and self.storage.shots:
                st = self.storage.toggle_protect(self.playback_index)
                self.toast_msg = f"Protect: {'PROT ON (Locked)' if st else 'PROT OFF (Unlocked)'}"
            elif key == LogicalKey.TRASH:
                ok, msg = self.storage.delete_shot(self.playback_index)
                self.toast_msg = msg
                if ok:
                    self.delete_hold_progress = 0.0
                    self.playback_index = max(0, min(len(self.storage.shots) - 1, self.playback_index))
                    self.screen_id = "06"
                    self._refresh_playback_from_disk()
                else:
                    self.error_banner = msg
            return

        if key == LogicalKey.PLAY:
            if sc == "06":
                self.go_to_screen(self.last_live_screen)
            else:
                self.enter_playback()
            return

        if key == LogicalKey.MENU:
            if sc == "08":
                self.go_to_screen(self.last_live_screen)
            else:
                self.screen_id = "08"
            return

        if key == LogicalKey.FN:
            if sc == "02":
                self.go_to_screen(self.last_live_screen)
            else:
                self.go_to_screen("02")
            return

        if key == LogicalKey.DISP:
            if sc == "01":
                self.go_to_screen("01b")
            elif sc == "01b":
                self.go_to_screen("01")
            else:
                self.go_to_screen("01b" if self.last_live_screen == "01" else "01")
            return

        if key == LogicalKey.BACK:
            if sc in ("02", "03", "04", "05", "08"):
                self.go_to_screen(self.last_live_screen)
            elif sc == "06":
                if self.playback_zoom_100:
                    self.toggle_playback_zoom()
                else:
                    self.go_to_screen(self.last_live_screen)
            return

        if sc in ("01", "01b"):
            avail = self.pipeline.list_available_looks()
            cur_i = avail.index(self.pipeline.active_look) if self.pipeline.active_look in avail else 0
            if key == LogicalKey.UP:
                self.go_to_screen("01b" if sc == "01" else "01")
            elif key == LogicalKey.C1:
                self.go_to_screen("03")
            elif key in (LogicalKey.LEFT, LogicalKey.WHEEL_PREV):
                self.select_look_now(avail[(cur_i - 1) % len(avail)])
            elif key in (LogicalKey.RIGHT, LogicalKey.WHEEL_NEXT):
                self.select_look_now(avail[(cur_i + 1) % len(avail)])
            elif key == LogicalKey.OK:
                self.af_locked = not self.af_locked
                self.toast_msg = "AF Locked" if self.af_locked else "AF Unlocked"
            elif key == LogicalKey.TRASH:
                self.go_to_screen("04")
            return

        if sc == "02":
            if key in (LogicalKey.LEFT, LogicalKey.WHEEL_PREV):
                self.selector_index = (self.selector_index - 1) % len(LOOK_ORDER)
                self.select_look_now(LOOK_ORDER[self.selector_index])
            elif key in (LogicalKey.RIGHT, LogicalKey.WHEEL_NEXT):
                self.selector_index = (self.selector_index + 1) % len(LOOK_ORDER)
                self.select_look_now(LOOK_ORDER[self.selector_index])
            elif key == LogicalKey.OK:
                self.select_look_now(LOOK_ORDER[self.selector_index])
                self.go_to_screen(self.last_live_screen)
            elif key == LogicalKey.C1:
                self.select_look_now(LOOK_ORDER[self.selector_index])
                self.go_to_screen("03")
            return

        if sc == "03":
            if key == LogicalKey.UP:
                self.param_index = (self.param_index - 1) % 6
            elif key == LogicalKey.DOWN:
                self.param_index = (self.param_index + 1) % 6
            elif key in (LogicalKey.LEFT, LogicalKey.WHEEL_PREV):
                self.adjust_active_param(-1)
            elif key in (LogicalKey.RIGHT, LogicalKey.WHEEL_NEXT):
                self.adjust_active_param(1)
            elif key == LogicalKey.C1:
                self.pipeline.reset_look_params()
                self.render_live_now()
                self.toast_msg = f"Reset {self.pipeline.format_badge_label()}"
            elif key == LogicalKey.OK:
                self.go_to_screen(self.last_live_screen)
            return

        if sc == "04":
            if key == LogicalKey.OK:
                self.go_to_screen(self.last_live_screen)
            elif key == LogicalKey.LEFT:
                self.af_x = max(0.05, self.af_x - 0.05)
                self.touch_ripple_xy = (self.af_x, self.af_y)
            elif key == LogicalKey.RIGHT:
                self.af_x = min(0.95, self.af_x + 0.05)
                self.touch_ripple_xy = (self.af_x, self.af_y)
            elif key == LogicalKey.UP:
                self.af_y = max(0.05, self.af_y - 0.05)
                self.touch_ripple_xy = (self.af_x, self.af_y)
            elif key == LogicalKey.DOWN:
                self.af_y = min(0.95, self.af_y + 0.05)
                self.touch_ripple_xy = (self.af_x, self.af_y)
            return

        if sc == "05":
            if key == LogicalKey.UP:
                self.calib_index = (self.calib_index - 1) % 4
            elif key == LogicalKey.DOWN:
                self.calib_index = (self.calib_index + 1) % 4
            elif key in (LogicalKey.LEFT, LogicalKey.WHEEL_PREV):
                self.adjust_calibration(-1)
            elif key in (LogicalKey.RIGHT, LogicalKey.WHEEL_NEXT):
                self.adjust_calibration(1)
            elif key == LogicalKey.C1:
                self.reset_calibration()
            elif key == LogicalKey.OK:
                new_mode = "Sunny Weather" if self.calibration.mode == "Standard" else "Standard"
                self.calibration = replace(self.calibration, mode=new_mode)
                self.calib_show_before = False
                self.toast_msg = f"LCD Mode: {new_mode} (Monitor-Only)"
            elif key == LogicalKey.PROTECT:
                self.toggle_calib_before_after()
            return

        if sc == "06":
            if not self.storage.shots:
                return
            if key == LogicalKey.C1:
                self.toggle_playback_zoom()
            elif key == LogicalKey.PROTECT:
                st = self.storage.toggle_protect(self.playback_index)
                self.toast_msg = f"Protect: {'PROT ON (Locked)' if st else 'PROT OFF (Unlocked)'}"
            elif key == LogicalKey.TRASH:
                self.screen_id = "07"
                self.delete_hold_progress = 0.0
                if self.storage.shots[self.playback_index].protected:
                    self.error_banner = "PROTECTED: DELETE BLOCKED!"
            elif self.playback_zoom_100:
                if key == LogicalKey.LEFT:
                    self.pan_zoom(-0.08, 0.0)
                elif key == LogicalKey.RIGHT:
                    self.pan_zoom(0.08, 0.0)
                elif key == LogicalKey.UP:
                    self.pan_zoom(0.0, -0.08)
                elif key == LogicalKey.DOWN:
                    self.pan_zoom(0.0, 0.08)
            else:
                if key in (LogicalKey.LEFT, LogicalKey.WHEEL_PREV):
                    self.playback_index = (self.playback_index - 1) % len(self.storage.shots)
                    self._refresh_playback_from_disk()
                elif key in (LogicalKey.RIGHT, LogicalKey.WHEEL_NEXT):
                    self.playback_index = (self.playback_index + 1) % len(self.storage.shots)
                    self._refresh_playback_from_disk()
                elif key == LogicalKey.OK:
                    self.toggle_playback_zoom()
            return

        if sc == "08":
            if key == LogicalKey.UP:
                self.settings_row = (self.settings_row - 1) % 5
            elif key == LogicalKey.DOWN:
                self.settings_row = (self.settings_row + 1) % 5
            elif key in (LogicalKey.LEFT, LogicalKey.RIGHT, LogicalKey.WHEEL_PREV, LogicalKey.WHEEL_NEXT):
                step = 1 if key in (LogicalKey.RIGHT, LogicalKey.WHEEL_NEXT) else -1
                if self.settings_row == 1:
                    i = (LOOK_ORDER.index(self.startup_look) + step) % len(LOOK_ORDER)
                    self.startup_look = LOOK_ORDER[i]
                elif self.settings_row == 2:
                    self.protect_default_guard = not self.protect_default_guard
                elif self.settings_row == 3:
                    self.hud_opacity_pct = max(40, min(95, self.hud_opacity_pct + step * 5))
            elif key == LogicalKey.OK:
                if self.settings_row == 4:
                    self.safe_default_reset()
                elif self.settings_row == 2:
                    self.protect_default_guard = not self.protect_default_guard
                elif self.settings_row == 1:
                    self.select_look_now(self.startup_look)
            return

    # ------------------------------------------------------------------
    # Touch interaction on exact 640x480 LCD (Windows mouse/touch sim != ILCE-7C FW 2.03 HW)
    # ------------------------------------------------------------------
    def cancel_active_gesture(self, reason: str = "cancelled") -> GestureEvent:
        """Cancel any active touch gesture and reset touch guard cleanly."""
        self.touch_guard.reset()
        ev = self.gesture_recognizer.cancel(reason)
        if ev.kind == GestureKind.CANCELLED:
            self.last_gesture = ev
        return ev

    def handle_touch_press(self, x: int, y: int, *, timestamp_ms: float | None = None) -> str:
        if self.processing_active or self.is_capture_busy():
            self.cancel_active_gesture("processing_locked")
            self.toast_msg = "PROCESSING - Touch locked"
            return "blocked_processing"
        cx, cy = self.coords.clamp_lcd_xy(x, y)
        self.touch_guard.on_press(cx, cy)
        self.gesture_recognizer.on_press(cx, cy, timestamp_ms=timestamp_ms)
        return "touch_down"

    def handle_touch_move(self, x: int, y: int, *, timestamp_ms: float | None = None) -> str:
        if self.processing_active or self.is_capture_busy():
            self.cancel_active_gesture("processing_locked")
            self.toast_msg = "PROCESSING - Touch locked"
            return "blocked_processing"
        ev = self.gesture_recognizer.on_move(x, y, timestamp_ms=timestamp_ms)
        if ev is None:
            return ""
        self.last_gesture = ev
        return self.handle_gesture(ev)

    def handle_touch_release(self, x: int, y: int, *, timestamp_ms: float | None = None) -> str:
        if self.processing_active or self.is_capture_busy():
            self.cancel_active_gesture("processing_locked")
            self.toast_msg = "PROCESSING - Touch locked"
            return "blocked_processing"
        self.touch_guard.on_release(x, y)
        ev = self.gesture_recognizer.on_release(x, y, timestamp_ms=timestamp_ms)
        self.last_gesture = ev
        return self.handle_gesture(ev)

    def handle_touch_zoom(
        self,
        cx: int,
        cy: int,
        scale: float,
        *,
        timestamp_ms: float | None = None,
    ) -> str:
        if self.processing_active or self.is_capture_busy():
            self.cancel_active_gesture("processing_locked")
            self.toast_msg = "PROCESSING - Touch locked"
            return "blocked_processing"
        ev = self.gesture_recognizer.on_zoom(cx, cy, scale, timestamp_ms=timestamp_ms)
        self.last_gesture = ev
        return self.handle_gesture(ev)

    def handle_gesture(self, event: GestureEvent) -> str:
        """Deterministic unified gesture dispatcher across all 9 LCD screens."""
        if self.processing_active or self.is_capture_busy():
            self.toast_msg = "PROCESSING - Touch locked"
            return "blocked_processing"

        kind = event.kind
        if kind in (GestureKind.NONE, GestureKind.CANCELLED):
            return "gesture_cancelled" if kind == GestureKind.CANCELLED else ""

        sx, sy = event.start_xy
        ex, ey = event.end_xy

        if kind == GestureKind.TAP:
            return self.handle_lcd_tap(ex, ey)

        if kind == GestureKind.DOUBLE_TAP:
            if self.screen_id == "06" and self.storage.shots:
                norm = self.coords.lcd_to_norm(ex, ey, self.last_img_rect)
                if not self.playback_zoom_100:
                    self.playback_zoom_100 = True
                    if norm is not None:
                        self.zoom_center_x, self.zoom_center_y = norm
                    else:
                        self.zoom_center_x, self.zoom_center_y = 0.50, 0.50
                    self._refresh_playback_from_disk()
                    self.toast_msg = "Double-Tap Zoom 100%"
                else:
                    self.toggle_playback_zoom()
                return "double_tap_zoom"
            if self.screen_id in ("01", "01b", "04") and self.touch_enabled.get("touch_af", True):
                norm = self.coords.lcd_to_norm(ex, ey, self.last_img_rect, clamp_margin=0.04)
                if norm is not None:
                    self.af_x, self.af_y = norm
                    self.af_locked = not self.af_locked
                    self.touch_ripple_xy = norm
                    self.toast_msg = "Double-Tap AF Lock" if self.af_locked else "Double-Tap AF Unlock"
                    return "double_tap_af_lock"
                return "outside_image"
            return self.handle_lcd_tap(ex, ey)

        if kind == GestureKind.LONG_PRESS:
            if self.screen_id in ("01", "01b", "04") and self.touch_enabled.get("touch_af", True):
                norm = self.coords.lcd_to_norm(ex, ey, self.last_img_rect, clamp_margin=0.04)
                if norm is not None:
                    self.af_x, self.af_y = norm
                    self.af_locked = True
                    self.touch_ripple_xy = norm
                    self.toast_msg = f"Long Press AF Lock ({norm[0]:.2f}, {norm[1]:.2f})"
                    return "long_press_af_lock"
                return "outside_image"
            if self.screen_id == "06" and self.storage.shots:
                st = self.storage.toggle_protect(self.playback_index)
                self.toast_msg = f"Long Press Protect: {'PROT ON (Locked)' if st else 'PROT OFF (Unlocked)'}"
                return "long_press_protect"
            if self.screen_id == "07":
                for region in reversed(self.last_hit_regions):
                    if region.region_id == "trash_confirm_delete" and region.contains(ex, ey):
                        self.delete_hold_progress = 1.0
                        self.handle_key(LogicalKey.TRASH)
                        return "long_press_trash_confirm"
                return "long_press_noop"
            return "long_press_noop"

        if kind == GestureKind.PINCH_ZOOM:
            if self.screen_id == "06" and self.storage.shots:
                if event.scale > 1.0 and not self.playback_zoom_100:
                    norm = self.coords.lcd_to_norm(sx, sy, self.last_img_rect)
                    self.playback_zoom_100 = True
                    if norm is not None:
                        self.zoom_center_x, self.zoom_center_y = norm
                    self._refresh_playback_from_disk()
                    self.toast_msg = "Pinch Zoom 100%"
                    return "pinch_zoom_in"
                if event.scale < 1.0 and self.playback_zoom_100:
                    self.toggle_playback_zoom()
                    return "pinch_zoom_out"
            return "pinch_zoom_noop"

        if kind in (GestureKind.SWIPE_LEFT, GestureKind.SWIPE_RIGHT, GestureKind.SWIPE_UP, GestureKind.SWIPE_DOWN):
            if self.screen_id == "06" and self.storage.shots:
                if self.playback_zoom_100:
                    self.pan_zoom(-event.dx / float(LV_W), -event.dy / float(LV_H))
                    return "swipe_pan"
                if kind == GestureKind.SWIPE_LEFT:
                    self.playback_index = (self.playback_index + 1) % len(self.storage.shots)
                    self._refresh_playback_from_disk()
                    return "swipe_next_shot"
                if kind == GestureKind.SWIPE_RIGHT:
                    self.playback_index = (self.playback_index - 1) % len(self.storage.shots)
                    self._refresh_playback_from_disk()
                    return "swipe_prev_shot"
            elif self.screen_id == "02":
                if kind == GestureKind.SWIPE_LEFT:
                    self.handle_key(LogicalKey.RIGHT)
                    return "swipe_look_next"
                if kind == GestureKind.SWIPE_RIGHT:
                    self.handle_key(LogicalKey.LEFT)
                    return "swipe_look_prev"
            elif self.screen_id in ("01", "01b"):
                if kind in (GestureKind.SWIPE_UP, GestureKind.SWIPE_DOWN):
                    self.handle_key(LogicalKey.DISP)
                    return "swipe_disp_toggle"
                if kind == GestureKind.SWIPE_LEFT:
                    self.handle_key(LogicalKey.RIGHT)
                    return "swipe_look_next"
                if kind == GestureKind.SWIPE_RIGHT:
                    self.handle_key(LogicalKey.LEFT)
                    return "swipe_look_prev"
            elif self.screen_id == "03":
                if kind == GestureKind.SWIPE_LEFT:
                    self.adjust_active_param(-1)
                    return "swipe_param_dec"
                if kind == GestureKind.SWIPE_RIGHT:
                    self.adjust_active_param(1)
                    return "swipe_param_inc"
            return f"swipe_{kind.value.lower()}"

        if kind == GestureKind.DRAG:
            if self.screen_id == "06" and self.playback_zoom_100 and self.storage.shots:
                self.pan_zoom(-event.dx / float(LV_W), -event.dy / float(LV_H))
                return "drag_pan"
            if self.screen_id == "03":
                for region in reversed(self.last_hit_regions):
                    if region.region_id == "param_bar:0" and region.contains(sx, sy):
                        self.param_index = 0
                        frac = max(0.0, min(1.0, (ex - region.x0) / max(1, region.x1 - region.x0)))
                        pct = int(round((frac * 100.0) / 5.0) * 5)
                        p = replace(self.pipeline.get_params(), strength_pct=pct)
                        self.pipeline.set_params(self.pipeline.active_look, p)
                        self.render_live_now()
                        return "drag_param_bar"
            if self.screen_id in ("01", "01b", "04") and self.touch_enabled.get("touch_af", True):
                norm = self.coords.lcd_to_norm(ex, ey, self.last_img_rect, clamp_margin=0.04)
                if norm is not None:
                    self.af_x, self.af_y = norm
                    self.af_locked = False
                    self.touch_ripple_xy = norm
                    return "drag_af"
                return "outside_image"
            return "drag_noop"

        return ""

    def handle_lcd_tap(self, x: int, y: int) -> str:
        if self.processing_active or self.is_capture_busy():
            self.toast_msg = "PROCESSING - Touch locked"
            return "blocked_processing"
        cx, cy = self.coords.clamp_lcd_xy(x, y)
        for region in reversed(self.last_hit_regions):
            if region.contains(cx, cy):
                rid = region.region_id
                if rid == "open_selector":
                    if not self.touch_enabled.get("touch_fn", True):
                        self.toast_msg = "Touch Fn is OFF"
                        return "touch_fn_disabled"
                    self.go_to_screen("02")
                elif rid == "toggle_disp":
                    self.handle_key(LogicalKey.DISP)
                elif rid.startswith("select_look:"):
                    lid = rid.split(":", 1)[1]
                    self.select_look_now(lid)
                elif rid.startswith("select_param:"):
                    self.param_index = int(rid.split(":", 1)[1])
                elif rid == "param_bar:0":
                    self.param_index = 0
                    frac = max(0.0, min(1.0, (cx - region.x0) / max(1, region.x1 - region.x0)))
                    pct = int(round((frac * 100.0) / 5.0) * 5)
                    p = replace(self.pipeline.get_params(), strength_pct=pct)
                    self.pipeline.set_params(self.pipeline.active_look, p)
                    self.render_live_now()
                elif rid == "reset_look_params":
                    self.handle_key(LogicalKey.C1)
                elif rid.startswith("toggle_touch:"):
                    k = rid.split(":", 1)[1]
                    self.touch_enabled[k] = not self.touch_enabled.get(k, True)
                    self.toast_msg = f"{k}: {'ON' if self.touch_enabled[k] else 'OFF'}"
                elif rid.startswith("fn_action:"):
                    act = rid.split(":", 1)[1]
                    return self.trigger_touch_fn(act)
                elif rid == "toggle_calib_mode":
                    self.handle_key(LogicalKey.OK)
                elif rid == "calib_toggle_ba":
                    self.toggle_calib_before_after()
                elif rid == "calib_reset":
                    self.reset_calibration()
                elif rid.startswith("calib_select:"):
                    self.calib_index = int(rid.split(":", 1)[1])
                elif rid == "pb_toggle_zoom":
                    self.toggle_playback_zoom()
                elif rid == "pb_toggle_af":
                    self.toggle_playback_af()
                elif rid == "pb_toggle_protect":
                    self.handle_key(LogicalKey.PROTECT)
                elif rid == "pb_open_trash":
                    self.handle_key(LogicalKey.TRASH)
                elif rid == "trash_confirm_delete":
                    self.handle_key(LogicalKey.TRASH)
                elif rid == "trash_cancel":
                    self.handle_key(LogicalKey.BACK)
                elif rid.startswith("settings_row:"):
                    idx = int(rid.split(":", 1)[1])
                    self.settings_row = idx
                    if idx == 4:
                        self.safe_default_reset()
                    elif idx == 2:
                        self.protect_default_guard = not self.protect_default_guard
                return rid

        if self.screen_id in ("01", "01b", "04") and self.touch_enabled.get("touch_af", True):
            norm = self.coords.lcd_to_norm(cx, cy, self.last_img_rect, clamp_margin=0.04)
            if norm is not None:
                nx, ny = norm
                self.af_x = nx
                self.af_y = ny
                self.af_locked = False
                self.touch_ripple_xy = (nx, ny)
                self.toast_msg = f"Touch AF: ({nx:.2f}, {ny:.2f})"
                return "touch_af"
            return "outside_image"

        return "outside_image" if not self.coords.is_inside_image_rect(cx, cy, self.last_img_rect) else ""

    # ------------------------------------------------------------------
    # Frame composition
    # ------------------------------------------------------------------
    def render_frame(self) -> tuple[Image.Image, HistogramStats]:
        is_pb = self.screen_id in ("06", "07")
        if is_pb:
            post_rgb = self._playback_disk_rgb if self._playback_disk_rgb is not None else self._empty_fallback_rgb()
            pb_rec = self.storage.shots[self.playback_index].to_dict() if (0 <= self.playback_index < len(self.storage.shots)) else None
        else:
            post_rgb = self.get_live_post_look_rgb()
            pb_rec = None

        clean_prev = (
            self.current_sample.preview_rgb_u8
            if self.current_sample is not None
            else self._empty_fallback_rgb()
        )
        lid = self.pipeline.active_look
        params = self.pipeline.get_params(lid)
        badge = self.pipeline.format_badge_label(lid, params)

        cap_id, cap_badge = self.active_capture_info()
        proc_detail = f"{cap_id} | {cap_badge} | Q95 4:4:4" if (self.processing_active and cap_id) else ""

        img, hist, hits, img_rect = render_lcd_frame(
            screen_id=self.screen_id,
            post_look_rgb_u8=post_rgb,
            clean_preview_rgb_u8=clean_prev,
            look_id=lid,
            look_badge=badge,
            params=params,
            param_index=self.calib_index if self.screen_id == "05" else self.param_index,
            selector_index=self.selector_index,
            selector_thumbs=self._selector_thumbs,
            calibration=self.calibration,
            calib_show_before=self.calib_show_before,
            touch_enabled=self.touch_enabled,
            af_x=self.af_x,
            af_y=self.af_y,
            af_w=self.af_w,
            af_h=self.af_h,
            af_locked=self.af_locked,
            processing_active=self.processing_active,
            processing_detail=proc_detail,
            roll_deg=self.roll_deg,
            pitch_deg=self.pitch_deg,
            shutter=self.current_sample.shutter if self.current_sample else "1/125",
            aperture=self.current_sample.aperture if self.current_sample else "F2.8",
            iso=self.current_sample.iso if self.current_sample else "ISO 100",
            ev=self.current_sample.ev if self.current_sample else "+/-0.0",
            shots_count=len(self.storage.shots),
            hud_opacity_pct=self.hud_opacity_pct,
            protect_default_guard=self.protect_default_guard,
            startup_look=self.startup_look,
            settings_row=self.settings_row,
            playback_record=pb_rec,
            playback_index=self.playback_index,
            playback_zoom_100=self.playback_zoom_100,
            playback_show_af=self.playback_show_af,
            playback_zoom_crop_box=self._playback_crop_box,
            playback_full_size=self._playback_full_size,
            delete_hold_progress=self.delete_hold_progress,
            error_banner=self.error_banner,
            toast_msg=self.toast_msg,
            touch_ripple_xy=self.touch_ripple_xy,
            device_profile=TARGET_DEVICE_PROFILE,
            freeze_summary=self.pipeline.freeze_summary,
        )
        self.last_histogram = hist
        self.last_hit_regions = hits
        self.last_img_rect = img_rect
        return img, hist
