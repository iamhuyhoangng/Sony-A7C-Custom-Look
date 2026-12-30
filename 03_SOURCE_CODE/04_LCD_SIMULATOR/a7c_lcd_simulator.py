"""Sony ILCE-7C Offline 640x480 LCD Interactive Simulator — Tkinter GUI Shell.

Run via RUN_A7C_LCD_SIMULATOR.bat or:
    python -m 04_LCD_SIMULATOR.a7c_lcd_simulator
    python 04_LCD_SIMULATOR/a7c_lcd_simulator.py

Strictly offline simulator shell hosting an EXACT 640x480 (4:3) LCD canvas
with clickable simulated Sony A7C physical buttons, keyboard shortcuts, and
direct touch/mouse interaction on the 640x480 LCD.

GOVERNANCE:
- COLOR DESIGN FREEZE: ACTIVE
- FIRMWARE ENGINEERING: FROZEN
- REAL CAMERA DEPLOYMENT: NO-GO
- isp_sync_gate = 0
"""
from __future__ import annotations

import ctypes
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

from PIL import ImageTk

# Support direct script launch as well as package import
_THIS_FILE = Path(__file__).resolve()
_REPO_ROOT = _THIS_FILE.parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import importlib  # noqa: E402

_pkg = importlib.import_module("04_LCD_SIMULATOR")
LCD_H = _pkg.LCD_H
LCD_W = _pkg.LCD_W
SCREEN_IDS = _pkg.SCREEN_IDS
SIMULATOR_NAME = _pkg.SIMULATOR_NAME
SIMULATOR_VERSION = _pkg.SIMULATOR_VERSION

_cp = importlib.import_module("04_LCD_SIMULATOR.color_pipeline")
_idisp = importlib.import_module("04_LCD_SIMULATOR.input_dispatch")
_state = importlib.import_module("04_LCD_SIMULATOR.simulator_state")

KEYSYM_MAP = _idisp.KEYSYM_MAP
LogicalKey = _idisp.LogicalKey
SimulatorStateMachine = _state.SimulatorStateMachine

# Sleek matte-black Sony A7C body colors
BG_OUTER = "#0c0d10"
BG_BODY = "#1b1e24"
BG_BEZEL = "#060607"
BG_BTN = "#252932"
BG_BTN_ACTIVE = "#353b47"
FG_TEXT = "#f3f4f6"
FG_MUTED = "#9ca3af"
ACCENT = "#ff9f0a"
ACCENT_RED = "#ef4444"
ACCENT_GREEN = "#34d399"


def _enable_dpi_awareness() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


class A7CLcdSimulatorApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(f"{SIMULATOR_NAME} v{SIMULATOR_VERSION} — OFFLINE ONLY (REAL CAMERA: NO-GO)")
        self.root.configure(bg=BG_OUTER)
        self.root.resizable(False, False)

        self.sm = SimulatorStateMachine()
        self._photo_ref: ImageTk.PhotoImage | None = None
        self._render_lock = threading.Lock()
        self._pending_refresh = False
        self._hold_after_id: str | None = None
        self._hold_step = 0
        self._capture_poll_after_id: str | None = None
        self._closing: bool = False

        self._build_ui()
        self._bind_shortcuts()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._refresh_lcd()

    def _build_ui(self) -> None:
        # Top Governance Status Banner
        banner = tk.Frame(self.root, bg="#261a08", bd=1, relief="solid", highlightbackground=ACCENT, highlightthickness=1)
        banner.pack(fill="x", padx=12, pady=(10, 6))
        tk.Label(
            banner,
            text=(
                "OFFLINE SIMULATOR ONLY (640×480 4:3 LCD)  ·  "
                "COLOR DESIGN FREEZE: ACTIVE  ·  FIRMWARE ENGINEERING: FROZEN  ·  "
                "REAL CAMERA DEPLOYMENT: NO-GO  ·  isp_sync_gate = 0"
            ),
            bg="#261a08",
            fg="#ffd080",
            font=("Segoe UI", 9, "bold"),
            pady=5,
        ).pack(side="left", padx=10)

        # Quick 9-Screen Tab Bar (above camera body shell)
        tabs = tk.Frame(self.root, bg=BG_OUTER)
        tabs.pack(fill="x", padx=12, pady=(0, 6))
        tab_labels = [
            ("01", "01 DISP 1"),
            ("01b", "01b DISP 2"),
            ("02", "02 Look"),
            ("03", "03 Params"),
            ("04", "04 Touch"),
            ("05", "05 LCD Cal"),
            ("06", "06 Playback"),
            ("07", "07 Trash"),
            ("08", "08 Settings"),
        ]
        self._tab_btns: dict[str, tk.Button] = {}
        for sid, label in tab_labels:
            b = tk.Button(
                tabs,
                text=label,
                command=lambda s=sid: self._jump_screen(s),
                bg=BG_BTN,
                fg=FG_MUTED,
                activebackground=ACCENT,
                activeforeground="#0b0b0c",
                relief="flat",
                font=("Segoe UI", 8, "bold"),
                padx=8,
                pady=4,
                cursor="hand2",
            )
            b.pack(side="left", padx=(0, 4))
            self._tab_btns[sid] = b

        # Main Camera Body Shell
        body = tk.Frame(self.root, bg=BG_BODY, bd=2, relief="raised", padx=18, pady=16)
        body.pack(padx=12, pady=(0, 8))

        # Left: Exact 640x480 LCD Bezel
        left = tk.Frame(body, bg=BG_BODY)
        left.grid(row=0, column=0, padx=(0, 18), sticky="n")

        bezel = tk.Frame(left, bg=BG_BEZEL, padx=10, pady=10, bd=2, relief="sunken")
        bezel.pack()

        self.lcd_canvas = tk.Canvas(
            bezel,
            width=LCD_W,
            height=LCD_H,
            bg="#000000",
            highlightthickness=0,
            bd=0,
            cursor="crosshair",
        )
        self.lcd_canvas.pack()
        self.lcd_canvas.bind("<ButtonPress-1>", self._on_lcd_press)
        self.lcd_canvas.bind("<ButtonRelease-1>", self._on_lcd_release)

        meta_row = tk.Frame(left, bg=BG_BODY)
        meta_row.pack(fill="x", pady=(6, 0))
        tk.Label(
            meta_row,
            text="SONY ILCE-7C  ·  3.0\" 4:3 (640×480 px / 921,600 dots)  ·  3:2 Viewport (639×426)",
            bg=BG_BODY,
            fg=FG_MUTED,
            font=("Segoe UI", 8),
        ).pack(side="left")
        self.lbl_hist = tk.Label(
            meta_row,
            text="",
            bg=BG_BODY,
            fg=ACCENT,
            font=("Consolas", 8, "bold"),
        )
        self.lbl_hist.pack(side="right")

        # Right: Simulated Physical Sony A7C Controls
        ctrl = tk.Frame(body, bg=BG_BODY, width=188)
        ctrl.grid(row=0, column=1, sticky="ns")
        tk.Label(ctrl, text="α  ILCE-7C  CONTROLS", bg=BG_BODY, fg="#b0b7c3", font=("Segoe UI", 9, "bold")).pack(pady=(0, 8))

        # Top Shutter cluster (Half-Press + Full-Press)
        sh_frame = tk.Frame(ctrl, bg=BG_BODY)
        sh_frame.pack(fill="x", pady=(0, 10))
        self._make_btn(sh_frame, "½ S1\nAF Lock", lambda: self._send_key(LogicalKey.SHUTTER_HALF), fg=ACCENT_GREEN, width=9).pack(side="left", expand=True, padx=2)
        self._make_btn(sh_frame, "● S2\nChụp", lambda: self._send_key(LogicalKey.SHUTTER_FULL), bg="#3b2608", fg=ACCENT, width=9).pack(side="left", expand=True, padx=2)

        # Function row: MENU / DISP / Fn / C1
        r1 = tk.Frame(ctrl, bg=BG_BODY)
        r1.pack(fill="x", pady=3)
        self._make_btn(r1, "MENU", lambda: self._send_key(LogicalKey.MENU), width=9).pack(side="left", expand=True, padx=2)
        self._make_btn(r1, "▲ DISP", lambda: self._send_key(LogicalKey.DISP), fg=ACCENT, width=9).pack(side="left", expand=True, padx=2)

        r2 = tk.Frame(ctrl, bg=BG_BODY)
        r2.pack(fill="x", pady=3)
        self._make_btn(r2, "Fn (Look)", lambda: self._send_key(LogicalKey.FN), fg=ACCENT, width=9).pack(side="left", expand=True, padx=2)
        self._make_btn(r2, "C1 (Tune)", lambda: self._send_key(LogicalKey.C1), width=9).pack(side="left", expand=True, padx=2)

        # Control Wheel / D-Pad
        wheel = tk.Frame(ctrl, bg="#14161b", bd=2, relief="groove", padx=6, pady=6)
        wheel.pack(pady=10)
        self._make_btn(wheel, "▲", lambda: self._send_key(LogicalKey.UP), width=5).grid(row=0, column=1, pady=2)
        self._make_btn(wheel, "◀", lambda: self._send_key(LogicalKey.LEFT), width=5).grid(row=1, column=0, padx=2)
        self._make_btn(wheel, "OK", lambda: self._send_key(LogicalKey.OK), fg=ACCENT, width=5).grid(row=1, column=1, padx=2, pady=2)
        self._make_btn(wheel, "▶", lambda: self._send_key(LogicalKey.RIGHT), width=5).grid(row=1, column=2, padx=2)
        self._make_btn(wheel, "▼", lambda: self._send_key(LogicalKey.DOWN), width=5).grid(row=2, column=1, pady=2)

        # Rear Dial Wheel -/+
        dial = tk.Frame(ctrl, bg=BG_BODY)
        dial.pack(fill="x", pady=3)
        self._make_btn(dial, "Wheel -", lambda: self._send_key(LogicalKey.WHEEL_PREV), width=9).pack(side="left", expand=True, padx=2)
        self._make_btn(dial, "Wheel +", lambda: self._send_key(LogicalKey.WHEEL_NEXT), width=9).pack(side="left", expand=True, padx=2)

        # Playback / Protect / Trash / Back
        r3 = tk.Frame(ctrl, bg=BG_BODY)
        r3.pack(fill="x", pady=(8, 3))
        self._make_btn(r3, "PLAY [P]", lambda: self._send_key(LogicalKey.PLAY), width=9).pack(side="left", expand=True, padx=2)
        self._make_btn(r3, "PROTECT [L]", lambda: self._send_key(LogicalKey.PROTECT), fg=ACCENT, width=9).pack(side="left", expand=True, padx=2)

        r4 = tk.Frame(ctrl, bg=BG_BODY)
        r4.pack(fill="x", pady=3)
        trash_btn = self._make_btn(r4, "TRASH [T]", lambda: self._send_key(LogicalKey.TRASH), fg=ACCENT_RED, width=9)
        trash_btn.pack(side="left", expand=True, padx=2)
        trash_btn.bind("<ButtonPress-1>", self._on_trash_press)
        trash_btn.bind("<ButtonRelease-1>", self._on_trash_release)
        self._make_btn(r4, "BACK", lambda: self._send_key(LogicalKey.BACK), width=9).pack(side="left", expand=True, padx=2)

        tk.Label(
            ctrl,
            text="Phím tắt:\nF=Fn · D=DISP · C=C1\nH=½S1 · S=Chụp · P=Play\nL=Protect · T/Del=Trash\nM=Menu · Esc=Back\n[ / ]=Wheel · Mũi tên",
            bg=BG_BODY,
            fg=FG_MUTED,
            font=("Consolas", 8),
            justify="left",
        ).pack(pady=(12, 0), anchor="w", padx=4)

        # Bottom Offline Lab Strip (strictly outside 640x480 LCD bezel)
        lab = tk.Frame(self.root, bg="#14171d", bd=1, relief="solid", highlightbackground="#2e3440", highlightthickness=1)
        lab.pack(fill="x", padx=12, pady=(0, 10))

        self._make_btn(lab, "◀ Cảnh trước", lambda: self._step_scene(-1), width=11).pack(side="left", padx=(8, 4), pady=6)
        self._make_btn(lab, "Cảnh sau ▶", lambda: self._step_scene(1), width=11).pack(side="left", padx=(0, 6), pady=6)
        self._make_btn(lab, "Mở thư mục mẫu...", self._open_sample_folder, width=16).pack(side="left", padx=(0, 6), pady=6)
        self._make_btn(lab, "Import .cube...", self._import_cube_lut, width=13).pack(side="left", padx=(0, 4), pady=6)
        self._make_btn(lab, "Rollback Look", self._rollback_look, width=12).pack(side="left", padx=(0, 10), pady=6)

        tk.Label(lab, text="Roll°:", bg="#14171d", fg=FG_MUTED, font=("Segoe UI", 8)).pack(side="left")
        self.roll_var = tk.DoubleVar(value=0.0)
        tk.Scale(
            lab, from_=-12.0, to=12.0, resolution=0.5, orient="horizontal", length=90,
            variable=self.roll_var, command=self._on_level_change, showvalue=False,
            bg="#14171d", fg=FG_TEXT, highlightthickness=0, troughcolor="#2a2f3a",
        ).pack(side="left", padx=(2, 8))

        tk.Label(lab, text="Pitch°:", bg="#14171d", fg=FG_MUTED, font=("Segoe UI", 8)).pack(side="left")
        self.pitch_var = tk.DoubleVar(value=0.0)
        tk.Scale(
            lab, from_=-8.0, to=8.0, resolution=0.5, orient="horizontal", length=70,
            variable=self.pitch_var, command=self._on_level_change, showvalue=False,
            bg="#14171d", fg=FG_TEXT, highlightthickness=0, troughcolor="#2a2f3a",
        ).pack(side="left", padx=(2, 10))

        self.lbl_status = tk.Label(
            lab,
            text="",
            bg="#14171d",
            fg=FG_TEXT,
            font=("Segoe UI", 8),
        )
        self.lbl_status.pack(side="right", padx=10)

    def _make_btn(
        self,
        parent: tk.Widget,
        text: str,
        cmd,
        *,
        bg: str = BG_BTN,
        fg: str = FG_TEXT,
        width: int = 10,
    ) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=cmd,
            bg=bg,
            fg=fg,
            activebackground=BG_BTN_ACTIVE,
            activeforeground=ACCENT,
            relief="raised",
            bd=1,
            font=("Segoe UI", 8, "bold"),
            width=width,
            pady=4,
            cursor="hand2",
        )

    def _bind_shortcuts(self) -> None:
        self.root.bind("<KeyPress>", self._on_key_press)
        self.root.bind("<MouseWheel>", self._on_mouse_wheel)

    def _on_key_press(self, event: tk.Event) -> None:
        key = KEYSYM_MAP.get(event.keysym)
        if key is not None:
            self._send_key(key)

    def _on_mouse_wheel(self, event: tk.Event) -> None:
        self._send_key(LogicalKey.WHEEL_NEXT if event.delta > 0 else LogicalKey.WHEEL_PREV)

    def _on_lcd_press(self, event: tk.Event) -> None:
        self.sm.touch_guard.on_press(event.x, event.y)

    def _on_lcd_release(self, event: tk.Event) -> None:
        valid, sx, sy = self.sm.touch_guard.on_release(event.x, event.y)
        if valid:
            self.sm.handle_lcd_tap(sx, sy)
            self._refresh_lcd()

    def _on_trash_press(self, _event: tk.Event) -> None:
        # Optional visual 1.5s hold indicator when inside Trash modal on unprotected shot
        if self.sm.screen_id == "07" and self.sm.storage.shots:
            rec = self.sm.storage.shots[self.sm.playback_index]
            if not rec.protected:
                self._hold_step = 0
                self._tick_trash_hold()

    def _tick_trash_hold(self) -> None:
        self._hold_step += 1
        self.sm.delete_hold_progress = min(1.0, self._hold_step / 10.0)
        self._refresh_lcd()
        if self._hold_step < 10:
            self._hold_after_id = self.root.after(150, self._tick_trash_hold)

    def _on_trash_release(self, _event: tk.Event) -> None:
        if self._hold_after_id is not None:
            self.root.after_cancel(self._hold_after_id)
            self._hold_after_id = None

    def _on_level_change(self, _val: str) -> None:
        self.sm.roll_deg = float(self.roll_var.get())
        self.sm.pitch_deg = float(self.pitch_var.get())
        self._refresh_lcd()

    def _jump_screen(self, sid: str) -> None:
        self.sm.go_to_screen(sid)
        self._refresh_lcd()

    def _step_scene(self, delta: int) -> None:
        self.sm.step_scene(delta)
        self._refresh_lcd()

    def _open_sample_folder(self) -> None:
        folder = filedialog.askdirectory(title="Chọn thư mục ảnh mẫu (chỉ đọc — KHÔNG ghi file)")
        if folder:
            self.sm.set_sample_folder(folder)
            self._refresh_lcd()

    def _import_cube_lut(self) -> None:
        cube_file = filedialog.askopenfilename(
            title="Import custom 3D .cube LUT (17/32/33/65, offline only)",
            filetypes=[("Adobe .cube LUT", "*.cube"), ("All files", "*.*")],
        )
        if cube_file:
            self.sm.import_custom_lut_file(cube_file, activate=True)
            self._refresh_lcd()

    def _rollback_look(self) -> None:
        self.sm.rollback_look()
        self._refresh_lcd()

    def _send_key(self, key: LogicalKey) -> None:
        if self._closing:
            return
        self.sm.handle_key(key)
        self._refresh_lcd()
        if self.sm.is_capture_busy():
            self._schedule_capture_poll()

    def _schedule_capture_poll(self) -> None:
        if self._closing or self._capture_poll_after_id is not None:
            return
        self._capture_poll_after_id = self.root.after(25, self._poll_capture_events)

    def _poll_capture_events(self) -> None:
        self._capture_poll_after_id = None
        if self._closing:
            return
        events = self.sm.drain_capture_events()
        if events:
            self._refresh_lcd()
        if self.sm.is_capture_busy():
            self._schedule_capture_poll()

    def _on_close(self) -> None:
        if self._closing:
            return
        self._closing = True
        if self._hold_after_id is not None:
            try:
                self.root.after_cancel(self._hold_after_id)
            except Exception:  # noqa: BLE001
                pass
            self._hold_after_id = None
        if self._capture_poll_after_id is not None:
            try:
                self.root.after_cancel(self._capture_poll_after_id)
            except Exception:  # noqa: BLE001
                pass
            self._capture_poll_after_id = None
        try:
            self.lbl_status.configure(text="Đang hủy tác vụ nền & đóng an toàn...")
            self.root.update_idletasks()
        except Exception:  # noqa: BLE001
            pass
        self.sm.shutdown(timeout=15.0)
        self.root.destroy()

    def _refresh_lcd(self) -> None:
        if self._closing:
            return
        img, hist = self.sm.render_frame()
        self._photo_ref = ImageTk.PhotoImage(img)
        self.lcd_canvas.delete("all")
        self.lcd_canvas.create_image(0, 0, anchor="nw", image=self._photo_ref)

        # Update active screen tab highlight
        for sid, btn in self._tab_btns.items():
            if sid == self.sm.screen_id:
                btn.configure(bg=ACCENT, fg="#0b0b0c")
            else:
                btn.configure(bg=BG_BTN, fg=FG_MUTED)

        self.lbl_hist.configure(
            text=f"Luma M:{hist.luma_median:.1f}  Hi:{hist.clip_hi_pct:.2f}%  Lo:{hist.clip_lo_pct:.2f}%  gen#{self.sm.pipeline.generation_id}"
        )
        sname = self.sm.current_sample.name if self.sm.current_sample else "N/A"
        busy_tag = "  |  ⏳ ĐANG XỬ LÝ..." if self.sm.is_capture_busy() else ""
        self.lbl_status.configure(
            text=f"Nguồn (chỉ đọc): {sname}  |  Chụp: {len(self.sm.storage.shots)}  |  Freeze: {self.sm.pipeline.freeze_summary}{busy_tag}"
        )


def main() -> int:
    _enable_dpi_awareness()
    root = tk.Tk()
    A7CLcdSimulatorApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
