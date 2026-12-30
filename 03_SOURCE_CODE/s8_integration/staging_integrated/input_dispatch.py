"""VM_STAGING_UNMERGED (S0 builder): LCD input dispatch + G4 HIGH closures.
SIMULATOR_CONTRACT_PENDING_BODY_VERIFY; 0/18 body-verified; camera NO-GO.
S0 changes vs candidate: explicit pointer_id palm/multi-touch guard (every
active pointer tracked; a cancelled gesture stays cancelled until ALL
pointers release), region suffixes validated against closed sets
(fail-closed), modal-flip swallow lives in playback.PlaybackController
(generation-bound hit regions + fresh down-up confirm).

Clean-room logical input dispatch & touch release guard.

Architectural concept referenced from AlphaPrism-dev/prism-research
(commit c9acb6dba70f9a00f52b0cf6ec4bd41a276883f4, MIT):
- tools/native_camera/menu_touch_policy.h (1-release-1-select guard)
- mods/film_sims/live_picker/film_sim_live_template.c (LK_* logical key enum)

Zero firmware hardware keycodes (0x1501xxxx) and zero C code copied.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum

STAGING_LABEL = "VM_STAGING_UNMERGED"
CONTRACT_LABEL = "SIMULATOR_CONTRACT_PENDING_BODY_VERIFY"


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
    """Explicit-pointer_id mistouch / palm guard (S0 staging contract).

    Every contact is tracked by its explicit ``pointer_id`` (required
    keyword; int or str). States: IDLE -> DOWN (one pointer) -> IDLE on
    its release if within slop. ANY second distinct pointer (palm /
    multi-touch, near or far), or a same-pointer re-press far from its
    start, moves DOWN -> CANCELLED; the gesture then stays cancelled
    until EVERY active pointer has released -- releasing the first
    finger while a palm finger is still down can never revive a tap,
    and a re-press of a still-down pointer is a duplicate, not a new
    tap. A duplicate press of the same pointer within slop is ignored
    (driver duplicate), original start kept. Drag beyond threshold on
    release is invalid. Release of an unknown pointer is invalid and
    changes nothing. reset() from any state -> IDLE, no pointers held.
    """

    IDLE = "IDLE"
    DOWN = "DOWN"
    CANCELLED = "CANCELLED"

    def __init__(self, drag_threshold_px: int = 8) -> None:
        self.drag_threshold_px = max(1, int(drag_threshold_px))
        self._active: dict = {}  # pointer_id -> (start_x, start_y)
        self._primary_id = None
        self._cancelled = False
        self._locked_until_release: bool = False

    @property
    def state(self) -> str:
        if not self._active:
            return self.IDLE
        return self.CANCELLED if self._cancelled else self.DOWN

    @property
    def active_pointer_ids(self) -> tuple:
        return tuple(self._active)

    def _sync_lock(self) -> None:
        self._locked_until_release = bool(self._active)

    @staticmethod
    def _check_pointer_id(pointer_id) -> None:
        if type(pointer_id) not in (int, str) \
                or (type(pointer_id) is str and not pointer_id):
            raise TypeError("pointer_id must be a non-bool int or non-empty str")

    @staticmethod
    def _check_xy(x, y) -> tuple[int, int]:
        # Exact int pixel coords only: float truncation would let
        # tap(622.9) hit a region ending at x=622.
        for v in (x, y):
            if type(v) is not int:
                raise TypeError("touch coordinates must be int pixels")
        return x, y

    def on_press(self, x: int, y: int, *, pointer_id) -> None:
        try:
            self._check_pointer_id(pointer_id)
            x, y = self._check_xy(x, y)
        except TypeError:
            # An invalid second contact cancels the in-flight gesture:
            # the primary tap must not dispatch after it.
            if self._active:
                self._cancelled = True
                self._sync_lock()
            raise
        if pointer_id in self._active:
            sx, sy = self._active[pointer_id]
            if (abs(x - sx) > self.drag_threshold_px
                    or abs(y - sy) > self.drag_threshold_px):
                self._cancelled = True  # same-pointer jump / palm re-press
            self._sync_lock()
            return  # duplicate press: never a new tap, start kept
        if not self._active:
            self._active[pointer_id] = (x, y)
            self._primary_id = pointer_id
            self._cancelled = False
        else:
            # Second distinct pointer: palm/multi-touch, always cancels.
            self._active[pointer_id] = (x, y)
            self._cancelled = True
        self._sync_lock()

    def on_release(self, x: int, y: int, *, pointer_id) -> tuple[bool, int, int]:
        """Return (is_valid_tap, start_x, start_y) for the finished gesture."""
        try:
            self._check_pointer_id(pointer_id)
            x, y = self._check_xy(x, y)
        except TypeError:
            if self._active:
                self._cancelled = True
                self._sync_lock()
            raise
        if pointer_id not in self._active:
            return False, x, y  # unknown pointer: invalid, no state change
        sx, sy = self._active.pop(pointer_id)
        was_primary = pointer_id == self._primary_id
        cancelled = self._cancelled
        if not self._active:
            self._primary_id = None
            self._cancelled = False
        self._sync_lock()
        if cancelled or not was_primary:
            return False, sx, sy
        dx = abs(x - sx); dy = abs(y - sy)
        return (dx <= self.drag_threshold_px
                and dy <= self.drag_threshold_px), sx, sy

    def invalidate(self) -> None:
        """Cancel the in-flight gesture (e.g. modal flip mid-press): all
        currently-down pointers must release before a fresh tap can count."""
        if self._active:
            self._cancelled = True
            self._sync_lock()

    def reset(self) -> None:
        self._active.clear()
        self._primary_id = None
        self._cancelled = False
        self._sync_lock()


# Candidate region -> touch-toggle gate map. The toggle semantics are a
# simulator design decision (no real-body evidence): each touch toggle
# gates only its own touch surface; physical/logical keys are never gated.
# Returns the toggle name that must be enabled, None for a known region
# that is always touch-operable (toggle pills = recovery path, trash
# cancel = escape path), or "" for an unknown region (fail closed).
_REGION_GATES: dict[str, str | None] = {
    "open_selector": "touch_fn",
    "reset_look_params": "touch_fn",
    "toggle_disp": "touch_menu",
    "toggle_calib_mode": "touch_menu",
    "pb_toggle_zoom": "touch_playback",
    "pb_toggle_protect": "touch_playback",
    "pb_open_trash": "touch_playback",
    "pb_prev": "touch_playback",
    "pb_next": "touch_playback",
    "trash_confirm_delete": "touch_playback",
    "trash_cancel": None,
}
# Closed suffix sets (S0): a prefixed region id is valid ONLY with a suffix
# from its closed set / range; anything else fails closed ("").
_REGION_SUFFIX_GATES: dict[str, tuple[str | None, frozenset]] = {
    "select_look:": ("touch_fn", frozenset({"stock", "clear_v5", "fl_v5"})),
    "select_param:": ("touch_fn", frozenset(str(i) for i in range(6))),
    "param_bar:": ("touch_fn", frozenset({"0"})),
    "calib_select:": ("touch_menu", frozenset(str(i) for i in range(3))),
    "settings_row:": ("touch_menu", frozenset(str(i) for i in range(5))),
    "toggle_touch:": (None, frozenset(
        {"touch_menu", "touch_fn", "touch_playback", "touch_af"})),
}


def validate_region_id(region_id) -> bool:
    """True only for a known exact region or prefix + closed-set suffix."""
    if not isinstance(region_id, str) or not region_id:
        return False
    if region_id in _REGION_GATES:
        return True
    for prefix, (_gate, suffixes) in _REGION_SUFFIX_GATES.items():
        if region_id.startswith(prefix):
            return region_id[len(prefix):] in suffixes
    return False


def region_touch_gate(region_id: str) -> str | None:
    """Gate for a hit region: toggle name, None (always allowed), "" (unknown
    or invalid suffix -- fail closed)."""
    if not isinstance(region_id, str):
        return ""
    if region_id in _REGION_GATES:
        return _REGION_GATES[region_id]
    for prefix, (gate, suffixes) in _REGION_SUFFIX_GATES.items():
        if region_id.startswith(prefix):
            return gate if region_id[len(prefix):] in suffixes else ""
    return ""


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
