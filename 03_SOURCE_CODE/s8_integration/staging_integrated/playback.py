"""VM_STAGING_UNMERGED (S0 builder): G4 playback/zoom/protect/delete contract.
SIMULATOR_CONTRACT_PENDING_BODY_VERIFY; 0/18 body-verified; camera NO-GO.

Generation-bound hit regions over the G1 ShotStore (no legacy
session_storage path in staging). Every state mutation -- modal flip by
physical key, protect toggle, zoom, shot change, delete -- increments the
render generation. A pointer gesture dispatches ONLY if the generation,
modal state, current shot and protect state are identical at render,
pointer-down and pointer-up; otherwise the gesture is swallowed whole
(modal-flip pointer swallow) and a fresh down-up on freshly rendered
regions is required to confirm (e.g. trash delete). Region actions are
identity-dispatched (pb_open_trash only opens the modal, it can never
confirm; trash_confirm_delete only deletes inside the modal), never
state-dependent logical keys. Touch toggles gate dispatch; trash_cancel
is always touch-operable (escape path); physical keys are never gated.
Patch round 2 (critic_rerun): the trash modal binds the shot_id and
protect state it displayed -- an external protect change mid-modal
refuses the first confirm and refreshes the banner (fresh confirm
required), confirm/protect callbacks can never crash the UI with an
untyped exporter/store exception, and a mutated zoom_center fails
closed to None instead of raising.
S2 patch1 (critic_s2 MED-1): the modal snapshot also binds the
manifest protect_epoch, so an external protect->unprotect ABA flip
(net protect state identical) still refuses the first confirm and
swallows an in-flight pointer gesture; a fresh confirm against the
refreshed banner is required.
S2 patch2: integrated sessions also bind exporter existence/protect/
epoch/tombstone into the modal snapshot and pointer context (an
exporter-only ABA flip or exporter delete mid-modal refuses the
first confirm), and a modal whose shot vanished externally closes
on refresh/render instead of dangling over a different shot.
S2.3: the modal also binds the actual store target identity
(inode/size/hash/file type of image.jpg + manifest.json; exporter
identity arrives via the modal-state callback), rechecked before
confirm-delete -- a swapped/replaced/symlinked target since modal
open refuses that confirm, rebinds the snapshot and requires a
fresh confirm against the displayed target.
S5 patch1 (critic MED): render/pointer-context use STAT identity
(kind/dev/inode/size/mtime_ns/ctime_ns/mode, symlink target; light
manifest without JPEG hash) instead of hashing the 8/16 MB JPEG
several times per frame. Modal OPEN and CONFIRM keep the full
hash identity + full manifest/index validation, so a content swap
that forges/restores stat fields (same inode/size/mtime, ctime
collision) may leave the banner stale but still refuses the first
confirm and rebinds -- no delete/ABA regression: the delete gate
is exactly the pre-patch full-hash comparison.
S5 patch2: symlink identity also binds the followed target (stat
on render, bounded regular-file hash on open/confirm; non-regular
or oversize targets are stat-only and never opened), so swapping
target bytes behind an unchanged link banners and refuses the
first confirm instead of deleting against a changed target.
"""
from __future__ import annotations

import errno
import hashlib
import math
import os
import stat

from pathlib import Path

from input_dispatch import (
    CONTRACT_LABEL,
    TouchHitRegion,
    TouchPolicyGuard,
    region_touch_gate,
    validate_region_id,
)
from shot_store import Conflict, NotFound, ShotStore

STAGING_LABEL = "VM_STAGING_UNMERGED"
LABEL = CONTRACT_LABEL
LCD_W, LCD_H = 640, 480

# Playback bar regions (640x480 contract geometry, mirrors candidate ids).
_PLAYBACK_REGIONS = [
    TouchHitRegion("pb_prev", 16, 432, 76, 468),
    TouchHitRegion("pb_next", 84, 432, 144, 468),
    TouchHitRegion("pb_toggle_zoom", 152, 432, 262, 468),
    TouchHitRegion("pb_toggle_protect", 416, 432, 526, 468),
    TouchHitRegion("pb_open_trash", 536, 432, 622, 468),
]
_TRASH_REGIONS = [
    TouchHitRegion("trash_confirm_delete", 170, 300, 310, 344),
    TouchHitRegion("trash_cancel", 330, 300, 470, 344),
]



# S5 patch2: modal symlink identity binds the TARGET, not just the
# link. Hashing the target is bounded and safe: only a regular file
# at/under the cap is opened (O_NONBLOCK + fstat identity check, so
# a race swapping in a FIFO/device cannot block or be read); other
# targets (dir/device/FIFO/oversize/dangling/loop) bind stat only.
_LINK_TARGET_HASH_CAP = 64 * 1024 * 1024


def _link_target_stat_identity(path):
    """Followed-target stat identity; never opens, never raises."""
    try:
        st = os.stat(path)  # follows the link (chain to final target)
    except OSError as e:
        # S8-A: only ENOENT/ENOTDIR prove the target absent; EACCES/
        # ELOOP/EIO/... are unreadable identity, never absent.
        if e.errno in (errno.ENOENT, errno.ENOTDIR):
            return ("target-absent", type(e).__name__)
        return ("target-stat-error", e.errno, type(e).__name__)
    return ("target-stat", st.st_dev, st.st_ino, st.st_size,
            st.st_mtime_ns, st.st_ctime_ns, st.st_mode)


def _link_target_full_identity(path, link_st, target):
    """Followed-target full identity for modal open/confirm.

    Regular target at/under cap: stream-hash with the opened fd's
    fstat verified against the pre-open stat, read bounded to
    size+1, then link + target re-stat'ed -- any swap during the
    hash is an identity-race state mismatching every snapshot.
    Non-regular/oversize target: stat identity + "unhashed" (never
    opened, so no FIFO/device/dir read). Never raises."""
    try:
        tst = os.stat(path)
    except OSError as e:
        if e.errno in (errno.ENOENT, errno.ENOTDIR):
            return ("target-absent", type(e).__name__)
        return ("target-stat-error", e.errno, type(e).__name__)
    base = ("target", tst.st_dev, tst.st_ino, tst.st_size,
            tst.st_mtime_ns, tst.st_ctime_ns, tst.st_mode)
    if not stat.S_ISREG(tst.st_mode) \
            or tst.st_size > _LINK_TARGET_HASH_CAP:
        return base + ("unhashed",)
    try:
        fd = os.open(path, os.O_RDONLY
                     | getattr(os, "O_NONBLOCK", 0))
        try:
            fst = os.fstat(fd)
            if (fst.st_dev, fst.st_ino, fst.st_size) != \
                    (tst.st_dev, tst.st_ino, tst.st_size) \
                    or not stat.S_ISREG(fst.st_mode):
                return ("error", "identity-race")
            h = hashlib.sha256()
            remaining = tst.st_size + 1  # +1 detects growth
            while remaining > 0:
                chunk = os.read(fd, min(1 << 20, remaining))
                if not chunk:
                    break
                h.update(chunk)
                remaining -= len(chunk)
            if remaining != 1:  # shrank or grew during hash
                return ("error", "identity-race")
        finally:
            os.close(fd)
        lst = os.lstat(path)
        if (lst.st_dev, lst.st_ino) != (link_st.st_dev, link_st.st_ino) \
                or not stat.S_ISLNK(lst.st_mode) \
                or os.readlink(path) != target:
            return ("error", "identity-race")
        tst2 = os.stat(path)
        if (tst2.st_dev, tst2.st_ino, tst2.st_size,
                tst2.st_mtime_ns, tst2.st_ctime_ns) != \
                (tst.st_dev, tst.st_ino, tst.st_size,
                 tst.st_mtime_ns, tst.st_ctime_ns):
            return ("error", "identity-race")
        return base + (h.hexdigest(),)
    except OSError as e:
        return ("error", type(e).__name__)

class PlaybackController:
    """Playback over ShotStore with modal-flip-safe touch dispatch."""

    def __init__(self, store: ShotStore, protect_callback=None,
                 delete_callback=None, modal_state_callback=None,
                 modal_stat_state_callback=None) -> None:
        self.store = store
        # Integrated sessions wire these so protect/delete act on BOTH
        # stores (exporter + ShotStore), not ShotStore alone.
        self.protect_callback = protect_callback
        self.delete_callback = delete_callback
        # S2 patch2: exporter existence/protect/epoch for the modal
        # snapshot (integrated sessions); None = store-only playback.
        self.modal_state_callback = modal_state_callback
        # S5 patch1: stat-only variant for render/pointer-context;
        # None falls back to the full callback (correct, just slow).
        self.modal_stat_state_callback = modal_stat_state_callback
        self.guard = TouchPolicyGuard(drag_threshold_px=8)
        self.touch_enabled = {"touch_menu": True, "touch_fn": True,
                              "touch_playback": True, "touch_af": True}
        self.modal: str | None = None  # None | "trash"
        self._modal_shot_id: str | None = None
        self._modal_protect: bool | None = None
        self._modal_epoch: int | None = None
        self._modal_external = None
        self._modal_identity = None
        self._modal_stat_identity = None
        self._modal_external_stat = None
        self.zoom_100 = False
        self.zoom_center = (0.50, 0.50)
        self.banner = ""
        self._generation = 0
        self._rendered_generation: int | None = None
        self._rendered_regions: list[TouchHitRegion] = []
        self._press_context: dict | None = None
        self._shot_ids: list[str] = []
        self._index = 0
        self.refresh()

    # -- state ---------------------------------------------------------
    @property
    def generation(self) -> int:
        return self._generation

    def _bump(self) -> None:
        self._generation += 1

    def refresh(self) -> None:
        """Re-read store index; keep selection by shot_id where possible."""
        current = self.current_shot_id()
        self._shot_ids = sorted(self.store.index())
        if current in self._shot_ids:
            self._index = self._shot_ids.index(current)
        else:
            self._index = max(0, min(self._index, len(self._shot_ids) - 1))
        if not self._shot_ids:
            self.modal = None
            self._modal_shot_id = None
            self._modal_protect = None
            self._modal_epoch = None
            self._modal_external = None
            self._modal_identity = None
            self._modal_stat_identity = None
            self._modal_external_stat = None
            self.zoom_100 = False
        elif self.modal == "trash" and self._modal_shot_id is not None \
                and self._modal_shot_id not in self._shot_ids:
            # S2 patch2 dangling-modal exit: the displayed shot was
            # deleted/corrupted externally; close the modal instead
            # of leaving it dangling over a different shot.
            self.modal = None
            self._modal_shot_id = None
            self._modal_protect = None
            self._modal_epoch = None
            self._modal_external = None
            self._modal_identity = None
            self._modal_stat_identity = None
            self._modal_external_stat = None
            self.banner = "SHOT GONE - MODAL CLOSED"
        self._bump()

    def current_shot_id(self) -> str | None:
        if 0 <= self._index < len(self._shot_ids):
            return self._shot_ids[self._index]
        return None

    def current_manifest(self) -> dict | None:
        """Full manifest (index() hashes image.jpg vs manifest sha).
        Open/confirm/protect paths only -- never per render frame."""
        sid = self.current_shot_id()
        if sid is None:
            return None
        return self.store.index().get(sid)

    def _manifest_light(self, sid) -> dict | None:
        """S5 patch1 render-path manifest: strict parse, no JPEG
        hash. Falls back to the full index for a duck-typed store
        without manifest_stat (correctness over speed)."""
        if sid is None:
            return None
        fn = getattr(self.store, "manifest_stat", None)
        if fn is None:
            return self.store.index().get(sid)
        return fn(sid)

    @staticmethod
    def _epoch(m: dict | None) -> int | None:
        """Manifest protect_epoch (legacy manifests read as 0)."""
        if m is None:
            return None
        epoch = m.get("protect_epoch", 0)
        # S7: epoch sanitize, never crash / never bool-as-int.
        return epoch if type(epoch) is int and 0 <= epoch <= 10 ** 18 \
            else 0

    def _external_state(self, sid, full=True):
        """Exporter modal state via callback; None store-only.
        full=False uses the stat callback when wired (render path);
        without one it falls back to the full callback. Never
        raises -- an error is a snapshot-mismatching state."""
        if sid is None:
            return None
        cb = self.modal_state_callback if full else (
            self.modal_stat_state_callback or self.modal_state_callback)
        if cb is None:
            return None
        try:
            return cb(sid)
        except Exception as e:
            return ("error", type(e).__name__)

    @staticmethod
    def _file_identity(path):
        """S8-A modal target identity, verified before confirm.

        (kind, dev, inode, size, hash|marker, mtime_ns, ctime_ns,
        mode) for regular/other; symlink binds link stat + target
        string + followed-target identity (stat+bounded hash).
        Only ENOENT/ENOTDIR are "absent"; any other lstat/readlink/
        open OSError is ("error", "stat_error", errno) -- unreadable
        identity that must refuse confirm, never match an absent
        snapshot. Regular files over the 64 MiB cap are NOT hashed
        unbounded (anti symlink-oversize / stall): stat identity +
        "unhashed-oversize" (ctime cannot be restored by utime, so
        in-place mutation still moves the identity). At/under cap:
        stream-hash O_NOFOLLOW|O_NONBLOCK, fstat-verified, bounded
        to size+1, re-lstat'ed full-stat -- a swap during hashing is
        an identity-race state mismatching every snapshot. Never
        raises."""
        try:
            st = os.lstat(path)
        except OSError as e:
            if e.errno in (errno.ENOENT, errno.ENOTDIR):
                return ("absent",)
            return ("error", "stat_error", e.errno)
        base = (st.st_dev, st.st_ino, st.st_size,
                st.st_mtime_ns, st.st_ctime_ns, st.st_mode)
        if stat.S_ISLNK(st.st_mode):
            try:
                target = os.readlink(path)
            except OSError as e:
                return ("error", "stat_error", e.errno)
            return ("other", st.st_dev, st.st_ino, st.st_size, target,
                    _link_target_full_identity(path, st, target))
        if not stat.S_ISREG(st.st_mode):
            return ("other",) + base[:3] + (None,) + base[3:]
        if st.st_size > _LINK_TARGET_HASH_CAP:
            return ("regular",) + base[:3] + \
                ("unhashed-oversize",) + base[3:]
        try:
            fd = os.open(path, os.O_RDONLY
                         | getattr(os, "O_NOFOLLOW", 0)
                         | getattr(os, "O_NONBLOCK", 0))
            try:
                fst = os.fstat(fd)
                if (fst.st_dev, fst.st_ino, fst.st_size) != base[:3] \
                        or not stat.S_ISREG(fst.st_mode):
                    return ("error", "identity-race")
                h = hashlib.sha256()
                remaining = st.st_size + 1  # +1 detects growth
                while remaining > 0:
                    chunk = os.read(fd, min(1 << 20, remaining))
                    if not chunk:
                        break
                    h.update(chunk)
                    remaining -= len(chunk)
                if remaining != 1:  # shrank or grew during hash
                    return ("error", "identity-race")
            finally:
                os.close(fd)
            st2 = os.lstat(path)
            if (st2.st_dev, st2.st_ino, st2.st_size,
                    st2.st_mtime_ns, st2.st_ctime_ns, st2.st_mode) \
                    != base or not stat.S_ISREG(st2.st_mode):
                return ("error", "identity-race")
            return ("regular",) + base[:3] + (h.hexdigest(),) + base[3:]
        except OSError as e:
            return ("error", "stat_error", e.errno)

    @staticmethod
    def _file_stat_identity(path):
        """S8-A stat identity: kind/dev/inode/size/mtime_ns/ctime_ns/
        mode[, link-target]; no hash, never raises. Only ENOENT/
        ENOTDIR are absent; other OSError is ("stat-error", errno).
        Render-path only; confirm uses _file_identity."""
        try:
            st = os.lstat(path)
        except OSError as e:
            if e.errno in (errno.ENOENT, errno.ENOTDIR):
                return ("absent",)
            return ("stat-error", e.errno)
        base = (st.st_dev, st.st_ino, st.st_size,
                st.st_mtime_ns, st.st_ctime_ns, st.st_mode)
        if stat.S_ISLNK(st.st_mode):
            try:
                target = os.readlink(path)
            except OSError as e:
                return ("stat-error", e.errno)
            return ("stat-other",) + base + (
                target, _link_target_stat_identity(path))
        if not stat.S_ISREG(st.st_mode):
            return ("stat-other",) + base + (None,)
        return ("stat-regular",) + base

    def _store_identity(self, sid, full=True):
        """S2.3 actual-target identity of the store copy; full=False
        is the S5 patch1 stat variant for render/context."""
        if sid is None:
            return None
        base = self.store.root / "captures" / sid
        fn = self._file_identity if full else self._file_stat_identity
        return (fn(base), fn(base / "image.jpg"),
                fn(base / "manifest.json"))

    def _rebind_modal(self, sid, m, external=None):
        """Bind BOTH snapshots: full hash identity/external (the
        confirm gate) and stat identity/external (render/context).
        `external`, when passed, is the full exporter state."""
        self._modal_shot_id = sid
        self._modal_protect = bool(m["protect"]) if m else None
        self._modal_epoch = self._epoch(m)
        self._modal_external = self._external_state(sid) \
            if external is None else external
        self._modal_external_stat = self._external_state(sid, full=False)
        self._modal_identity = self._store_identity(sid)
        self._modal_stat_identity = self._store_identity(sid, full=False)

    @staticmethod
    def _external_error(state) -> bool:
        return bool(state) and state[0] == "error"

    @staticmethod
    def _identity_unreadable(state) -> bool:
        """S8-A: True if any nested identity is unreadable
        (error/stat-error/target-stat-error). Such an identity must
        refuse modal confirm even if it matches the snapshot --
        matching unreadable states prove nothing about the target."""
        if isinstance(state, (tuple, list)):
            if state and state[0] in ("error", "stat-error",
                                      "target-stat-error"):
                return True
            return any(PlaybackController._identity_unreadable(x)
                       for x in state)
        return False

    @staticmethod
    def _external_protected(state) -> bool:
        return bool(state) and state[0] is True and (
            state[1] is True or state[3] is True)

    def _close_modal(self) -> None:
        self.modal = None
        self._modal_shot_id = None
        self._modal_protect = None
        self._modal_epoch = None
        self._modal_external = None
        self._modal_identity = None
        self._modal_stat_identity = None
        self._modal_external_stat = None

    def _context(self) -> dict:
        """Pointer-gesture context (S5 patch1: stat identity + light
        manifest, no JPEG hash). A stat-forged content swap between
        down/up is not swallowed here, but dispatch lands in
        _confirm_delete, whose full-hash gate refuses it."""
        sid = self.current_shot_id()
        m = self._manifest_light(sid)
        return {"generation": self._generation, "modal": self.modal,
                "shot_id": sid,
                "protect": bool(m["protect"]) if m else None,
                "protect_epoch": self._epoch(m),
                "external": self._external_state(sid, full=False)
                if self.modal == "trash" else None,
                "identity": self._store_identity(sid, full=False)
                if self.modal == "trash" else None}

    # -- rendering (hit-region generation) ------------------------------
    def render(self) -> dict:
        """Publish hit regions bound to the current generation/state.
        In the trash modal the banner always reflects the CURRENT
        protect state (an external change must not leave a stale
        DELETE BLOCKED / blank banner over a changed shot)."""
        if self.modal == "trash":
            sid = self.current_shot_id()
            if self._modal_shot_id is not None and \
                    self._manifest_light(self._modal_shot_id) is None:
                # Dangling modal: displayed shot gone externally
                # (stale _shot_ids may still name it as current).
                self._close_modal()
                self.banner = "SHOT GONE - MODAL CLOSED"
                self._bump()
            elif self._modal_shot_id is not None \
                    and sid != self._modal_shot_id:
                self.banner = "SHOT CHANGED - CONFIRM AGAIN"
            else:
                m = self._manifest_light(sid)
                if m is not None:
                    external = self._external_state(sid, full=False)
                    ext_changed = self.modal_state_callback is not None \
                        and external != self._modal_external_stat
                    changed = self._modal_protect is True or (
                        self._modal_epoch is not None
                        and self._epoch(m) != self._modal_epoch)
                    if m["protect"] or self._external_protected(external):
                        self.banner = "PROTECT ON - DELETE BLOCKED"
                    elif self._external_error(external):
                        self.banner = "DELETE FAILED - SHOT KEPT"
                    elif self._store_identity(sid, full=False) \
                            != self._modal_stat_identity:
                        self.banner = "SHOT CHANGED - CONFIRM AGAIN"
                    elif ext_changed:
                        self.banner = "EXPORTER CHANGED - CONFIRM AGAIN"
                    elif changed:
                        self.banner = "PROTECT CHANGED - CONFIRM AGAIN"
                    else:
                        self.banner = ""
        self._rendered_regions = list(
            _TRASH_REGIONS if self.modal == "trash" else _PLAYBACK_REGIONS)
        self._rendered_generation = self._generation
        return {"label": LABEL, "generation": self._generation,
                "modal": self.modal, "shot_id": self.current_shot_id(),
                "zoom_100": self.zoom_100,
                "regions": list(self._rendered_regions)}

    def region_center(self, region_id: str) -> tuple[int, int]:
        for r in self._rendered_regions:
            if r.region_id == region_id:
                return (r.x0 + r.x1) // 2, (r.y0 + r.y1) // 2
        raise KeyError(region_id)

    # -- zoom ------------------------------------------------------------
    def zoom_crop_box(self) -> tuple[int, int, int, int] | None:
        """1:1 zoom crop (640x426 viewport) centred on zoom_center, clamped
        to the stored image size from manifest meta (width/height)."""
        m = self._manifest_light(self.current_shot_id())
        if not self.zoom_100 or m is None:
            return None
        w = m["meta"].get("width")
        h = m["meta"].get("height")
        # Planted meta must not crash or fabricate an absurd crop:
        # exact int dimensions in a sane sensor range only.
        if type(w) is not int or type(h) is not int \
                or not (1 <= w <= 100000) or not (1 <= h <= 100000):
            return None
        cw, ch = min(640, w), min(426, h)
        center = self.zoom_center
        if type(center) not in (tuple, list) or len(center) != 2 \
                or any(type(v) not in (int, float)
                       or not math.isfinite(v) for v in center):
            return None  # mutated centre: fail closed, never crash
        cx, cy = float(center[0]), float(center[1])
        x0 = max(0, min(w - cw, int(round(cx * w - cw / 2))))
        y0 = max(0, min(h - ch, int(round(cy * h - ch / 2))))
        return x0, y0, x0 + cw, y0 + ch

    def current_jpeg_path(self) -> Path | None:
        sid = self.current_shot_id()
        if sid is None:
            return None
        return self.store.root / "captures" / sid / "image.jpg"

    # -- physical keys (never touch-gated; modal flips bump generation) --
    def key_trash(self) -> str:
        if self.modal == "trash":
            return self._confirm_delete()
        opened = self._open_trash()
        if opened:
            self.guard.invalidate()  # in-flight pointer is swallowed
        return opened

    def key_back(self) -> str:
        if self.modal == "trash":
            self._close_modal()
            self.banner = ""
            self._bump()
            self.guard.invalidate()
            return "trash_cancel"
        if self.zoom_100:
            self.zoom_100 = False
            self._bump()
            return "pb_toggle_zoom"
        return ""

    def key_protect(self) -> str:
        return self._toggle_protect()

    def key_zoom(self) -> str:
        return self._toggle_zoom()

    # -- actions (identity-dispatched) -----------------------------------
    def _toggle_zoom(self) -> str:
        if self.current_shot_id() is None or self.modal == "trash":
            return ""
        self.zoom_100 = not self.zoom_100
        self._bump()
        return "pb_toggle_zoom"

    def _toggle_protect(self) -> str:
        # Modal snapshot: protect key inside the trash modal must not
        # unprotect under a DELETE BLOCKED banner (critic S0 MED);
        # same modal gating as zoom/step.
        if self.modal == "trash":
            return ""
        sid = self.current_shot_id()
        if sid is None:
            return ""
        m = self.current_manifest()
        if m is None:  # shot vanished externally: refresh, never crash
            self.refresh()
            return ""
        try:
            if self.protect_callback is not None:
                ok = self.protect_callback(sid, not bool(m["protect"]))
                if not ok:
                    self.banner = "PROTECT CHANGE FAILED"
                    self._bump()
                    return ""
            else:
                self.store.set_protect(sid, not bool(m["protect"]))
        except NotFound:
            self.refresh()
            return ""
        except Exception:
            # Any store/exporter failure (Conflict, CorruptIndex, lock
            # timeout, ...) is a banner, never a UI crash.
            self.banner = "PROTECT CHANGE FAILED"
            self._bump()
            return ""
        self._bump()
        return "pb_toggle_protect"

    def _open_trash(self) -> str:
        if self.modal == "trash" or self.current_shot_id() is None:
            return ""  # open-trash can never confirm a delete
        if self.current_manifest() is None:
            self.refresh()
            return ""
        self.modal = "trash"
        m = self.current_manifest()
        self._rebind_modal(self.current_shot_id(), m)
        self.banner = "PROTECT ON - DELETE BLOCKED" if (
            m and m["protect"]) or self._external_protected(
                self._modal_external) else ""
        self._bump()
        return "pb_open_trash"

    def _confirm_delete(self) -> str:
        sid = self.current_shot_id()
        if self.modal != "trash" or sid is None:
            return ""  # confirm only inside the modal
        m = self.current_manifest()
        if m is None:
            self._close_modal()
            self.refresh()
            self.banner = "SHOT GONE - MODAL CLOSED"
            return ""
        if self._modal_shot_id is not None and sid != self._modal_shot_id:
            # Selection changed under the modal: never delete a shot
            # the modal did not display.
            self._rebind_modal(sid, m)
            self.banner = "SHOT CHANGED - CONFIRM AGAIN"
            self._bump()
            return ""
        if (self._modal_protect is not None
                and bool(m["protect"]) != self._modal_protect) or (
                self._modal_epoch is not None
                and self._epoch(m) != self._modal_epoch):
            # External/second-controller protect change mid-modal --
            # including a protect->unprotect ABA flip whose net state
            # matches the snapshot (epoch moved): the banner the user
            # confirmed against is stale. Refuse this confirm, rebind
            # the snapshot, require a fresh confirm.
            self._rebind_modal(sid, m)
            self.banner = "PROTECT ON - DELETE BLOCKED" if m["protect"] \
                else "PROTECT CHANGED - CONFIRM AGAIN"
            self._bump()
            return ""
        if self._identity_unreadable(self._store_identity(sid)):
            # S8-A identity verify before confirm: unreadable store
            # target (stat_error) refuses, shot kept, snapshot kept
            # so a retry after it clears is a fresh confirm.
            self.banner = "DELETE FAILED - SHOT KEPT"
            self._bump()
            return ""
        if self._store_identity(sid) != self._modal_identity:
            # S2.3: actual target swapped/replaced/symlinked since
            # modal open (inode/size/hash/type mismatch), even if
            # protect+epoch net out identical. Refuse this confirm,
            # rebind to the displayed target, require fresh confirm.
            self._rebind_modal(sid, m)
            self.banner = "PROTECT ON - DELETE BLOCKED" if m["protect"] \
                else "SHOT CHANGED - CONFIRM AGAIN"
            self._bump()
            return ""
        if self.modal_state_callback is not None:
            external = self._external_state(sid)
            if self._external_error(external) \
                    or self._identity_unreadable(external):
                # Transient exporter check failure (e.g. ENOSPC on
                # the lock open): fail closed, keep the original
                # snapshot so a retry after it clears is a fresh
                # confirm against the displayed state, not a second
                # spurious EXPORTER CHANGED refusal.
                self.banner = "DELETE FAILED - SHOT KEPT"
                self._bump()
                return ""
            if external != self._modal_external:
                # S2 patch2: exporter-only ABA flip / exporter
                # delete / tombstone mid-modal -- store snapshot
                # alone cannot see it. Refuse first confirm, rebind.
                self._rebind_modal(sid, m, external=external)
                self.banner = "PROTECT ON - DELETE BLOCKED" if (
                    m["protect"] or self._external_protected(external)
                ) else "EXPORTER CHANGED - CONFIRM AGAIN"
                self._bump()
                return ""
        try:
            if self.delete_callback is not None:
                deleted = self.delete_callback(sid)
            else:
                deleted = self.store.delete(sid)  # False iff protected
        except NotFound:
            self._close_modal()
            self.refresh()
            self.banner = "SHOT GONE - MODAL CLOSED"
            return ""
        except Exception:
            # e.g. trash collision, exporter CorruptIndex from a
            # symlinked protected/, lock timeout: stay in modal, shot
            # intact, failure surfaced as banner, never a UI crash.
            self.banner = "DELETE FAILED - SHOT KEPT"
            self._bump()
            return ""
        if not deleted:
            m = self.current_manifest()
            self._rebind_modal(sid, m)
            self.banner = "PROTECT ON - DELETE BLOCKED"
            self._bump()
            return ""  # stay in modal, shot intact
        self.banner = ""
        self._close_modal()
        self.zoom_100 = False
        self.refresh()  # bumps generation
        return "trash_confirm_delete"

    def _cancel_trash(self) -> str:
        if self.modal != "trash":
            return ""
        self._close_modal()
        self.banner = ""
        self._bump()
        return "trash_cancel"

    def _step(self, delta: int, rid: str) -> str:
        if not self._shot_ids or self.modal == "trash":
            return ""
        self._index = (self._index + delta) % len(self._shot_ids)
        self.zoom_100 = False
        self._bump()
        return rid

    def _dispatch(self, rid: str) -> str:
        if rid == "pb_toggle_zoom":
            return self._toggle_zoom()
        if rid == "pb_toggle_protect":
            return self._toggle_protect()
        if rid == "pb_open_trash":
            return self._open_trash()
        if rid == "trash_confirm_delete":
            return self._confirm_delete()
        if rid == "trash_cancel":
            return self._cancel_trash()
        if rid == "pb_prev":
            return self._step(-1, rid)
        if rid == "pb_next":
            return self._step(1, rid)
        return ""  # unknown in playback surface: fail closed

    # -- pointer gesture --------------------------------------------------
    def pointer_down(self, x: int, y: int, *, pointer_id) -> None:
        self.guard.on_press(x, y, pointer_id=pointer_id)
        if self._press_context is None:
            ctx = self._context()
            ctx["rendered_generation"] = self._rendered_generation
            self._press_context = ctx

    def pointer_up(self, x: int, y: int, *, pointer_id) -> str:
        """Dispatch a completed gesture, or swallow it whole ("") if the
        modal/generation/shot/protect state flipped since render or
        pointer-down. A swallowed confirm requires a fresh down-up."""
        valid, sx, sy = self.guard.on_release(x, y, pointer_id=pointer_id)
        if self.guard.active_pointer_ids:
            return ""  # palm/other pointers still down: no dispatch
        ctx, self._press_context = self._press_context, None
        if not valid or ctx is None:
            return ""
        now = self._context()
        if (ctx["rendered_generation"] != self._generation
                or ctx["generation"] != now["generation"]
                or ctx["modal"] != now["modal"]
                or ctx["shot_id"] != now["shot_id"]
                or ctx["protect"] != now["protect"]
                or ctx.get("protect_epoch") != now["protect_epoch"]
                or ctx.get("external") != now.get("external")
                or ctx.get("identity") != now.get("identity")):
            return ""  # modal-flip / stale-generation swallow
        if not (0 <= sx < LCD_W and 0 <= sy < LCD_H):
            return ""
        for region in reversed(self._rendered_regions):
            if region.contains(sx, sy):
                rid = region.region_id
                if not validate_region_id(rid):
                    return ""
                gate = region_touch_gate(rid)
                if gate == "":
                    return ""
                if gate is not None and not self.touch_enabled.get(gate, False):
                    return ""  # blocked: no fallthrough, no mutation
                return self._dispatch(rid)
        return ""

    def tap(self, x: int, y: int, *, pointer_id=0) -> str:
        """Fresh down-up tap convenience (single explicit pointer)."""
        self.pointer_down(x, y, pointer_id=pointer_id)
        return self.pointer_up(x, y, pointer_id=pointer_id)

    def tap_region(self, region_id: str, *, pointer_id=0) -> str:
        self.render()
        x, y = self.region_center(region_id)
        return self.tap(x, y, pointer_id=pointer_id)
