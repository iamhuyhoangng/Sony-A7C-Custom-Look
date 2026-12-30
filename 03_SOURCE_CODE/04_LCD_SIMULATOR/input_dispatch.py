"""Clean-room logical input dispatch, unified LCD coordinate system & touch gesture engine.

SIMULATION BOUNDARY DISCLAIMER (HARD):
- Windows mouse / touchscreen simulation in this module is STRICTLY an offline PC
  simulator model and is NOT equivalent to real Sony ILCE-7C FW 2.03 hardware touch
  digitizer, capacitive driver, or firmware touch event routing.
- Real camera deployment remains NO-GO (isp_sync_gate = 0, BODY VERIFIED = 0/18).

Architectural concept referenced from AlphaPrism-dev/prism-research
(commit c9acb6dba70f9a00f52b0cf6ec4bd41a276883f4, MIT):
- tools/native_camera/menu_touch_policy.h (1-release-1-select guard)
- mods/film_sims/live_picker/film_sim_live_template.c (LK_* logical key enum)

Zero firmware hardware keycodes (0x1501xxxx) and zero C code copied.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
import time

from . import LCD_H, LCD_W, LV_H, LV_W, LV_Y0

TOUCH_SIMULATION_DISCLAIMER = (
    "WINDOWS_MOUSE_TOUCH_SIMULATION_NOT_REAL_ILCE_7C_FW_2_03_HARDWARE_TOUCH"
)
TOUCH_SIMULATION_METADATA: dict[str, object] = {
    "simulated_input": True,
    "real_ilce_7c_fw_2_03_hardware_touch": False,
    "disclaimer": TOUCH_SIMULATION_DISCLAIMER,
    "lcd_resolution": (LCD_W, LCD_H),
    "viewport_offset_y": LV_Y0,
    "viewport_resolution": (LV_W, LV_H),
}


class LogicalKey(Enum):
    UP = "UP"
    DOWN = "DOWN"
    LEFT = "LEFT"
    RIGHT = "RIGHT"
    WHEEL_PREV = "WHEEL_PREV"
    WHEEL_NEXT = "WHEEL_NEXT"
    OK = "OK"
    FN = "FN"
    DISP = "DISP"
    C1 = "C1"
    SHUTTER_HALF = "SHUTTER_HALF"
    SHUTTER_FULL = "SHUTTER_FULL"
    PLAY = "PLAY"
    TRASH = "TRASH"
    PROTECT = "PROTECT"
    MENU = "MENU"
    BACK = "BACK"


# Clean keyboard shortcut map (Tkinter keysym -> LogicalKey)
KEYSYM_MAP: dict[str, LogicalKey] = {
    "Up": LogicalKey.UP,
    "Down": LogicalKey.DOWN,
    "Left": LogicalKey.LEFT,
    "Right": LogicalKey.RIGHT,
    "bracketleft": LogicalKey.WHEEL_PREV,
    "minus": LogicalKey.WHEEL_PREV,
    "bracketright": LogicalKey.WHEEL_NEXT,
    "equal": LogicalKey.WHEEL_NEXT,
    "plus": LogicalKey.WHEEL_NEXT,
    "Return": LogicalKey.OK,
    "space": LogicalKey.OK,
    "f": LogicalKey.FN,
    "F": LogicalKey.FN,
    "d": LogicalKey.DISP,
    "D": LogicalKey.DISP,
    "c": LogicalKey.C1,
    "C": LogicalKey.C1,
    "1": LogicalKey.C1,
    "h": LogicalKey.SHUTTER_HALF,
    "H": LogicalKey.SHUTTER_HALF,
    "s": LogicalKey.SHUTTER_FULL,
    "S": LogicalKey.SHUTTER_FULL,
    "p": LogicalKey.PLAY,
    "P": LogicalKey.PLAY,
    "l": LogicalKey.PROTECT,
    "L": LogicalKey.PROTECT,
    "Delete": LogicalKey.TRASH,
    "t": LogicalKey.TRASH,
    "T": LogicalKey.TRASH,
    "m": LogicalKey.MENU,
    "M": LogicalKey.MENU,
    "Escape": LogicalKey.BACK,
    "BackSpace": LogicalKey.BACK,
}


@dataclass(frozen=True)
class TouchHitRegion:
    """Normalized or pixel-space clickable region on the 640x480 LCD."""

    region_id: str
    x0: int
    y0: int
    x1: int
    y1: int

    def contains(self, x: int, y: int) -> bool:
        return self.x0 <= x <= self.x1 and self.y0 <= y <= self.y1


class TouchPolicyGuard:
    """1-press-1-release guard preventing double activation and drag misfires."""

    def __init__(self, drag_threshold_px: int = 8) -> None:
        self.drag_threshold_px = max(1, int(drag_threshold_px))
        self._down_pos: tuple[int, int] | None = None
        self._locked_until_release: bool = False

    def on_press(self, x: int, y: int) -> None:
        if self._locked_until_release or self._down_pos is not None:
            return
        self._down_pos = (int(x), int(y))

    def on_release(self, x: int, y: int) -> tuple[bool, int, int]:
        """Return (is_valid_tap, start_x, start_y) if press-release stayed within tap slop."""
        if self._down_pos is None:
            self._locked_until_release = False
            return False, int(x), int(y)
        sx, sy = self._down_pos
        self._down_pos = None
        self._locked_until_release = False
        dx = abs(int(x) - sx)
        dy = abs(int(y) - sy)
        return (dx <= self.drag_threshold_px and dy <= self.drag_threshold_px), sx, sy

    def reset(self) -> None:
        self._down_pos = None
        self._locked_until_release = False


def resolve_aspect_rect(
    container_w: int,
    container_h: int,
    content_w: int,
    content_h: int,
) -> tuple[int, int, int, int]:
    """Clean-room mathematical aspect-preserving inscribed rectangle (zero stretching).

    Returns (x0, y0, width, height) centered strictly inside (container_w, container_h).
    """
    if container_w <= 0 or container_h <= 0 or content_w <= 0 or content_h <= 0:
        return 0, 0, max(0, container_w), max(0, container_h)
    scale = min(container_w / float(content_w), container_h / float(content_h))
    rw = max(1, min(container_w, int(round(content_w * scale))))
    rh = max(1, min(container_h, int(round(content_h * scale))))
    x0 = (container_w - rw) // 2
    y0 = (container_h - rh) // 2
    return x0, y0, rw, rh


@dataclass(frozen=True)
class LCDCoordinateSystem:
    """Unified coordinate transform: lcd_xy (640x480) <-> viewport_rect (3:2) <-> norm_xy [0..1]."""

    lcd_w: int = LCD_W
    lcd_h: int = LCD_H
    lv_y0: int = LV_Y0
    lv_w: int = LV_W
    lv_h: int = LV_H

    def clamp_lcd_xy(self, x: int, y: int) -> tuple[int, int]:
        return (
            max(0, min(self.lcd_w - 1, int(x))),
            max(0, min(self.lcd_h - 1, int(y))),
        )

    def is_inside_lcd(self, x: int, y: int) -> bool:
        return 0 <= int(x) < self.lcd_w and 0 <= int(y) < self.lcd_h

    def lcd_to_viewport(self, x: int, y: int) -> tuple[int, int]:
        cx, cy = self.clamp_lcd_xy(x, y)
        return cx, cy - self.lv_y0

    def viewport_to_lcd(self, vx: int, vy: int) -> tuple[int, int]:
        return self.clamp_lcd_xy(int(vx), int(vy) + self.lv_y0)

    def is_inside_viewport(self, x: int, y: int) -> bool:
        return 0 <= int(x) < self.lv_w and self.lv_y0 <= int(y) < (self.lv_y0 + self.lv_h)

    def is_inside_image_rect(
        self,
        x: int,
        y: int,
        img_rect: tuple[int, int, int, int],
    ) -> bool:
        """Return True iff LCD pixel (x, y) lies strictly inside half-open [x0, x0+w) x [y0, y0+h)."""
        rx0, ry0, rw, rh = img_rect
        if rw <= 0 or rh <= 0:
            return False
        vx = int(x)
        vy = int(y) - self.lv_y0
        return rx0 <= vx < (rx0 + rw) and ry0 <= vy < (ry0 + rh)

    def lcd_to_norm(
        self,
        x: int,
        y: int,
        img_rect: tuple[int, int, int, int],
        *,
        clamp_margin: float = 0.0,
    ) -> tuple[float, float] | None:
        """Convert 640x480 LCD pixel coords to normalized [0..1] image coords, or None if outside."""
        if not self.is_inside_image_rect(x, y, img_rect):
            return None
        rx0, ry0, rw, rh = img_rect
        vx = int(x)
        vy = int(y) - self.lv_y0
        nx = (vx - rx0) / float(max(1, rw - 1)) if rw > 1 else 0.0
        ny = (vy - ry0) / float(max(1, rh - 1)) if rh > 1 else 0.0
        lo = max(0.0, min(0.49, float(clamp_margin)))
        hi = 1.0 - lo
        return (
            max(lo, min(hi, nx)),
            max(lo, min(hi, ny)),
        )

    def norm_to_lcd(
        self,
        nx: float,
        ny: float,
        img_rect: tuple[int, int, int, int],
    ) -> tuple[int, int]:
        """Inverse transform from normalized [0..1] image coords to valid pixels inside [x0, x0+w-1] x [y0, y0+h-1]."""
        rx0, ry0, rw, rh = img_rect
        fx = float(nx)
        fy = float(ny)
        if not (math.isfinite(fx) and math.isfinite(fy)):
            raise ValueError(f"Non-finite normalized coordinates: ({nx!r}, {ny!r})")
        fnx = max(0.0, min(1.0, fx))
        fny = max(0.0, min(1.0, fy))
        span_x = max(0, rw - 1)
        span_y = max(0, rh - 1)
        vx = rx0 + int(round(fnx * span_x))
        vy = ry0 + int(round(fny * span_y))
        vx = max(rx0, min(rx0 + span_x, vx))
        vy = max(ry0, min(ry0 + span_y, vy))
        return self.viewport_to_lcd(vx, vy)


class GestureKind(Enum):
    NONE = "NONE"
    TAP = "TAP"
    DOUBLE_TAP = "DOUBLE_TAP"
    LONG_PRESS = "LONG_PRESS"
    DRAG = "DRAG"
    SWIPE_LEFT = "SWIPE_LEFT"
    SWIPE_RIGHT = "SWIPE_RIGHT"
    SWIPE_UP = "SWIPE_UP"
    SWIPE_DOWN = "SWIPE_DOWN"
    PINCH_ZOOM = "PINCH_ZOOM"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True)
class GestureEvent:
    """Deterministic gesture output from simulated Windows mouse/touch input."""

    kind: GestureKind
    start_xy: tuple[int, int]
    end_xy: tuple[int, int]
    dx: int
    dy: int
    duration_ms: float
    scale: float = 1.0
    cancelled_reason: str = ""
    simulated_input: bool = True


class TouchGestureRecognizer:
    """Deterministic touch gesture recognizer for offline 640x480 LCD simulation.

    NOTE: Simulates touch via Windows pointer/mouse events; NOT real ILCE-7C FW 2.03 hardware touch.
    """

    def __init__(
        self,
        *,
        coords: LCDCoordinateSystem | None = None,
        drag_threshold_px: int = 8,
        swipe_threshold_px: int = 48,
        swipe_max_ms: float = 450.0,
        long_press_ms: float = 550.0,
        double_tap_ms: float = 320.0,
        double_tap_radius_px: int = 24,
    ) -> None:
        self.coords = coords or LCDCoordinateSystem()
        self.drag_threshold_px = max(1, int(drag_threshold_px))
        self.swipe_threshold_px = max(self.drag_threshold_px + 4, int(swipe_threshold_px))
        self.swipe_max_ms = float(swipe_max_ms)
        self.long_press_ms = float(long_press_ms)
        self.double_tap_ms = float(double_tap_ms)
        self.double_tap_radius_px = max(4, int(double_tap_radius_px))

        self._active: bool = False
        self._dragging: bool = False
        self._start_xy: tuple[int, int] = (0, 0)
        self._last_xy: tuple[int, int] = (0, 0)
        self._start_ts_ms: float = 0.0
        self._last_tap_xy: tuple[int, int] | None = None
        self._last_tap_ts_ms: float = -1e9

    @property
    def is_active(self) -> bool:
        return self._active

    @staticmethod
    def _now_ms(timestamp_ms: float | None) -> float:
        return float(timestamp_ms) if timestamp_ms is not None else time.monotonic() * 1000.0

    def on_press(self, x: int, y: int, *, timestamp_ms: float | None = None) -> None:
        """Begin a new gesture; deterministically ignore competing 2nd press while active."""
        if self._active:
            return
        cx, cy = self.coords.clamp_lcd_xy(x, y)
        self._active = True
        self._dragging = False
        self._start_xy = (cx, cy)
        self._last_xy = (cx, cy)
        self._start_ts_ms = self._now_ms(timestamp_ms)

    def on_move(self, x: int, y: int, *, timestamp_ms: float | None = None) -> GestureEvent | None:
        if not self._active:
            return None
        cx, cy = self.coords.clamp_lcd_xy(x, y)
        now = self._now_ms(timestamp_ms)
        total_dx = cx - self._start_xy[0]
        total_dy = cy - self._start_xy[1]
        step_dx = cx - self._last_xy[0]
        step_dy = cy - self._last_xy[1]
        self._last_xy = (cx, cy)

        if not self._dragging and math.hypot(total_dx, total_dy) > self.drag_threshold_px:
            self._dragging = True
            return GestureEvent(
                kind=GestureKind.DRAG,
                start_xy=self._start_xy,
                end_xy=(cx, cy),
                dx=total_dx,
                dy=total_dy,
                duration_ms=max(0.0, now - self._start_ts_ms),
            )
        if self._dragging and (step_dx != 0 or step_dy != 0):
            return GestureEvent(
                kind=GestureKind.DRAG,
                start_xy=self._start_xy,
                end_xy=(cx, cy),
                dx=step_dx,
                dy=step_dy,
                duration_ms=max(0.0, now - self._start_ts_ms),
            )
        return None

    def on_release(self, x: int, y: int, *, timestamp_ms: float | None = None) -> GestureEvent:
        cx, cy = self.coords.clamp_lcd_xy(x, y)
        now = self._now_ms(timestamp_ms)
        if not self._active:
            return GestureEvent(
                kind=GestureKind.NONE,
                start_xy=(cx, cy),
                end_xy=(cx, cy),
                dx=0,
                dy=0,
                duration_ms=0.0,
            )

        sx, sy = self._start_xy
        dx = cx - sx
        dy = cy - sy
        dist = math.hypot(dx, dy)
        dur = max(0.0, now - self._start_ts_ms)
        was_dragging = self._dragging
        self._active = False
        self._dragging = False

        # 1. Swipe (fast directional movement exceeding swipe_threshold_px)
        if dist >= self.swipe_threshold_px and dur <= self.swipe_max_ms:
            self._last_tap_xy = None
            if abs(dx) >= abs(dy):
                kind = GestureKind.SWIPE_RIGHT if dx > 0 else GestureKind.SWIPE_LEFT
            else:
                kind = GestureKind.SWIPE_DOWN if dy > 0 else GestureKind.SWIPE_UP
            return GestureEvent(kind=kind, start_xy=(sx, sy), end_xy=(cx, cy), dx=dx, dy=dy, duration_ms=dur)

        # 2. Drag completion
        if was_dragging or dist > self.drag_threshold_px:
            self._last_tap_xy = None
            return GestureEvent(
                kind=GestureKind.DRAG,
                start_xy=(sx, sy),
                end_xy=(cx, cy),
                dx=dx,
                dy=dy,
                duration_ms=dur,
            )

        # 3. Long press (held stationary >= long_press_ms)
        if dur >= self.long_press_ms:
            self._last_tap_xy = None
            return GestureEvent(
                kind=GestureKind.LONG_PRESS,
                start_xy=(sx, sy),
                end_xy=(cx, cy),
                dx=dx,
                dy=dy,
                duration_ms=dur,
            )

        # 4. Double tap (second stationary tap within double_tap_ms & radius)
        if self._last_tap_xy is not None:
            dt = now - self._last_tap_ts_ms
            dd = math.hypot(sx - self._last_tap_xy[0], sy - self._last_tap_xy[1])
            if 0.0 <= dt <= self.double_tap_ms and dd <= self.double_tap_radius_px:
                self._last_tap_xy = None
                self._last_tap_ts_ms = -1e9
                return GestureEvent(
                    kind=GestureKind.DOUBLE_TAP,
                    start_xy=(sx, sy),
                    end_xy=(cx, cy),
                    dx=dx,
                    dy=dy,
                    duration_ms=dur,
                )

        # 5. Single tap
        self._last_tap_xy = (sx, sy)
        self._last_tap_ts_ms = now
        return GestureEvent(
            kind=GestureKind.TAP,
            start_xy=(sx, sy),
            end_xy=(cx, cy),
            dx=dx,
            dy=dy,
            duration_ms=dur,
        )

    def on_zoom(
        self,
        cx: int,
        cy: int,
        scale: float,
        *,
        timestamp_ms: float | None = None,
    ) -> GestureEvent:
        px, py = self.coords.clamp_lcd_xy(cx, cy)
        if isinstance(scale, bool):
            return GestureEvent(
                kind=GestureKind.NONE,
                start_xy=(px, py),
                end_xy=(px, py),
                dx=0,
                dy=0,
                duration_ms=0.0,
                scale=1.0,
                cancelled_reason="invalid_pinch_scale",
            )
        try:
            fscale = float(scale)
        except (TypeError, ValueError):
            return GestureEvent(
                kind=GestureKind.NONE,
                start_xy=(px, py),
                end_xy=(px, py),
                dx=0,
                dy=0,
                duration_ms=0.0,
                scale=1.0,
                cancelled_reason="invalid_pinch_scale",
            )
        if not math.isfinite(fscale) or fscale <= 0.0:
            return GestureEvent(
                kind=GestureKind.NONE,
                start_xy=(px, py),
                end_xy=(px, py),
                dx=0,
                dy=0,
                duration_ms=0.0,
                scale=1.0,
                cancelled_reason="invalid_pinch_scale",
            )
        self._active = False
        self._dragging = False
        self._last_tap_xy = None
        safe_scale = max(0.1, min(10.0, fscale))
        return GestureEvent(
            kind=GestureKind.PINCH_ZOOM,
            start_xy=(px, py),
            end_xy=(px, py),
            dx=0,
            dy=0,
            duration_ms=0.0,
            scale=safe_scale,
        )

    def cancel(self, reason: str = "cancelled") -> GestureEvent:
        sx, sy = self._start_xy
        ex, ey = self._last_xy
        was_active = self._active
        self._active = False
        self._dragging = False
        self._last_tap_xy = None
        return GestureEvent(
            kind=GestureKind.CANCELLED if was_active else GestureKind.NONE,
            start_xy=(sx, sy),
            end_xy=(ex, ey),
            dx=ex - sx,
            dy=ey - sy,
            duration_ms=0.0,
            cancelled_reason=reason if was_active else "",
        )

    def reset(self) -> None:
        self._active = False
        self._dragging = False
        self._last_tap_xy = None
        self._last_tap_ts_ms = -1e9
