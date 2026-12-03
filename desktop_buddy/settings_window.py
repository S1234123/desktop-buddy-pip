"""The settings page: pixel-art sliders and toggles that change Pip's behaviour live.

Uses the same window chrome (``PixelWindow``), palette and pixel boxes as the wardrobe. Every
change is applied immediately and saved to ``data/settings.json`` by ``Settings``.
"""
from __future__ import annotations

import logging
import time
import tkinter as tk
from tkinter import font as tkfont
from typing import Callable, Optional

from . import style
from .config import UiMetrics
from .pixel_window import BG, PANEL, TEXT, PixelWindow
from .settings import Settings
from .theme import T

log = logging.getLogger(__name__)

DIM = "#7f9a85"          # classic-palette values; wrapped with T.c(...) when drawn
GOOD = "#3f9b57"
TRACK = "#dfe8d8"
FILL = "#7cc58a"
KNOB = "#ffffff"

# (key, title, description, kind, slider labels)
SPECS: tuple[tuple, ...] = (
    ("hop_rate", "Hop frequency", "How often Pip hops around your desktop.", "slider",
     ("Never", "Rare", "Normal", "Often", "Constant")),
    ("activity", "Activity level", "How often Pip stretches, dances, waves and chases flies.", "slider",
     ("Calm", "Normal", "Lively")),
    ("chatter", "Chattiness", "How often Pip talks on its own. Silent mutes automatic speech.", "slider",
     ("Silent", "Quiet", "Normal", "Chatty")),
    ("sleep_enabled", "Sleepy mode", "Let Pip yawn and nod off when you've been away.", "toggle", ()),
    ("cursor_awareness", "Cursor awareness", "Pip looks at your cursor and reacts when it's close.", "toggle", ()),
    ("always_on_top", "Stay on top", "Keep Pip above your other windows.", "toggle", ()),
)

W, H = 560, 566
ROW_Y, ROW_H, ROW_GAP = 78, 62, 6


class SettingsWindow:
    def __init__(self, root: tk.Tk, settings: Settings, metrics: UiMetrics, on_close: Callable[[], None]) -> None:
        self.settings = settings
        self._on_close = on_close
        self.chrome = PixelWindow(root, metrics, W, H, title="Desktop Buddy", on_close=self.close, icon_item="beanie")
        self.win, self.canvas, self.S = self.chrome.win, self.chrome.canvas, self.chrome.S
        fam = style.pick_font_family(root)
        S = self.S
        self.font = tkfont.Font(root=root, family=fam, size=-S(13), weight="bold")
        self.font_small = tkfont.Font(root=root, family=fam, size=-S(11))
        self.font_tiny = tkfont.Font(root=root, family=fam, size=-S(9), weight="bold")
        self.font_big = tkfont.Font(root=root, family=fam, size=-S(20), weight="bold")
        self._hits: list[tuple[tuple[int, int, int, int], str, object]] = []
        self.hover: Optional[tuple[str, object]] = None
        self._drag_row: Optional[int] = None
        self._confirm_until = 0.0
        self._closed = False

        c = self.canvas
        c.bind("<Motion>", self._on_motion)
        c.bind("<Leave>", lambda e: self._set_hover(None))
        c.bind("<ButtonPress-1>", self._on_press)
        c.bind("<Double-Button-1>", self._on_press)      # a fast second click arrives as a double-click
        c.bind("<B1-Motion>", self._on_drag)
        c.bind("<ButtonRelease-1>", lambda e: setattr(self, "_drag_row", None))
        self.win.bind("<Escape>", lambda e: self.close())
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        T.add_listener(self._retheme)
        self.canvas.configure(bg=T.c(BG))
        self.refresh()
        self.win.focus_force()

    # ------------------------------------------------------------------ lifecycle
    def lift(self) -> None:
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        T.remove_listener(self._retheme)
        self.win.destroy()
        self._on_close()

    def _retheme(self) -> None:
        """Sprite colour changed: redraw the frame and everything in the new colours."""
        if not self._closed:
            self.chrome.retheme()
            self.refresh()

    # ------------------------------------------------------------------ drawing
    def _box(self, x0, y0, x1, y1, border, fill, u=2):
        u = self.S(u)
        style.pixel_box(self.canvas, x0, y0, x1, y1, u, border, ("ui",))
        style.pixel_box(self.canvas, x0 + u, y0 + u, x1 - u, y1 - u, u, fill, ("ui",))

    def _text(self, x, y, text, font, fill=None, anchor="w", width=0):
        return self.canvas.create_text(x, y, text=text, font=font, fill=fill or T.c(TEXT), anchor=anchor, width=width, tags=("ui",))

    def refresh(self) -> None:
        S, c = self.S, self.canvas
        c.delete("ui")
        self._hits = []
        self._text(S(24), S(30), "Settings", self.font_big, T.c(style.OUTLINE))
        self._text(S(24), S(58), "Changes apply instantly and are saved automatically.", self.font_small, T.c(DIM))
        for i, spec in enumerate(SPECS):
            self._row(i, spec)
        self._footer()

    def _row(self, i: int, spec: tuple) -> None:
        S, c = self.S, self.canvas
        key, title, desc, kind, labels = spec
        y = S(ROW_Y + i * (ROW_H + ROW_GAP))
        h = S(ROW_H)
        x0, x1 = S(20), S(540)
        hov = self.hover and self.hover[1] == i
        self._box(x0, y, x1, y + h, T.c(style.OUTLINE), T.c("#f3fbe9") if hov else T.c(PANEL))
        self._text(S(38), y + S(20), title, self.font)
        self._text(S(38), y + S(42), desc, self.font_tiny, T.c(DIM), "w", S(268))
        value = self.settings.get(key)
        if kind == "slider":
            self._slider(i, y, labels, value)
        else:
            self._toggle(i, y, value)

    def _slider_x(self, n: int, idx: int) -> int:
        S = self.S
        return S(326) + round(idx * S(182) / (n - 1))

    def _slider(self, row: int, y: int, labels: tuple, value: int) -> None:
        S, c = self.S, self.canvas
        n = len(labels)
        ty = y + S(42)
        xa, xb = self._slider_x(n, 0), self._slider_x(n, n - 1)
        self._box(xa - S(8), ty - S(5), xb + S(8), ty + S(5), T.c(style.OUTLINE), T.c(TRACK), u=1)
        kx = self._slider_x(n, value)
        if kx > xa:
            c.create_rectangle(xa - S(5), ty - S(3), kx, ty + S(3), fill=T.c(FILL), outline="", tags=("ui",))
        for idx in range(n):                                  # stop marks
            sx = self._slider_x(n, idx)
            c.create_rectangle(sx - S(1), ty + S(8), sx + S(1), ty + S(11), fill=T.c(DIM), outline="", tags=("ui",))
        kh = self.hover == ("slider", row) or self._drag_row == row
        self._box(kx - S(8), ty - S(11), kx + S(8), ty + S(11), T.c(style.OUTLINE), "#fff6c2" if kh else KNOB)
        c.create_line(kx - S(2), ty - S(4), kx - S(2), ty + S(4), fill=T.c(DIM), width=S(1), tags=("ui",))
        c.create_line(kx + S(2), ty - S(4), kx + S(2), ty + S(4), fill=T.c(DIM), width=S(1), tags=("ui",))
        self._text(S(524), y + S(20), labels[value], self.font, T.c(GOOD), "e")
        self._hits.append(((S(300), y + S(26), S(540), y + S(ROW_H)), "slider", row))

    def _toggle(self, row: int, y: int, on: bool) -> None:
        S, c = self.S, self.canvas
        x0, y0, x1, y1 = S(444), y + S(16), S(524), y + S(46)
        hov = self.hover == ("toggle", row)
        self._box(x0, y0, x1, y1, T.c(style.OUTLINE), (T.c(GOOD) if on else (T.c("#dbe6d4") if hov else T.c("#c8d2c3"))))
        kw = S(26)
        kx = x1 - S(4) - kw if on else x0 + S(4)
        self._box(kx, y0 + S(4), kx + kw, y1 - S(4), T.c(style.OUTLINE), KNOB, u=1)
        self._text((x0 + S(20)) if on else (x1 - S(20)), (y0 + y1) // 2, "ON" if on else "OFF", self.font_tiny,
                   "#ffffff" if on and not hov else T.c(TEXT), "center")
        self._hits.append(((x0, y0, x1, y1), "toggle", row))

    def _footer(self) -> None:
        S = self.S
        confirming = time.monotonic() < self._confirm_until
        buttons = (("reset", "Sure? Reset all" if confirming else "Reset to defaults", S(20), S(270)),
                   ("done", "Done", S(430), S(110)))
        for name, label, x, w in buttons:
            y, h = S(502), S(46)
            hov = self.hover == ("btn", name)
            self._box(x, y, x + w, y + h, T.c(style.OUTLINE), T.c(style.MENU_HOVER) if hov else (T.c(PANEL) if name == "reset" else T.c("#bfe8b3")))
            self._text(x + w // 2, y + h // 2, label, self.font, T.c(TEXT), "center")
            self._hits.append(((x, y, x + w, y + h), "btn", name))

    # ------------------------------------------------------------------ events
    def _hit(self, x: int, y: int) -> Optional[tuple[str, object]]:
        for (x0, y0, x1, y1), kind, payload in reversed(self._hits):
            if x0 <= x < x1 and y0 <= y < y1:
                return kind, payload
        return None

    def _set_hover(self, hit) -> None:
        if hit != self.hover:
            self.hover = hit
            self.canvas.configure(cursor="hand2" if hit else "")
            self.refresh()

    def _on_motion(self, e) -> None:
        self._set_hover(self._hit(e.x, e.y))

    def _slider_set(self, row: int, x: int) -> None:
        key, _, _, _, labels = SPECS[row]
        n = len(labels)
        idx = min(range(n), key=lambda i: abs(self._slider_x(n, i) - x))
        self.settings.set(key, idx)
        self.refresh()

    def _on_press(self, e) -> None:
        hit = self._hit(e.x, e.y)
        if not hit:
            return
        kind, payload = hit
        if kind == "slider":
            self._drag_row = payload
            self._slider_set(payload, e.x)
        elif kind == "toggle":
            key = SPECS[payload][0]
            self.settings.set(key, not self.settings.get(key))
            self.refresh()
        elif payload == "done":
            self.close()
        elif payload == "reset":
            if time.monotonic() < self._confirm_until:
                self._confirm_until = 0.0
                self.settings.reset_behaviour()
            else:
                self._confirm_until = time.monotonic() + 3.0
                self.win.after(3100, self._expire_confirm)
            self.refresh()

    def _expire_confirm(self) -> None:
        if not self._closed and self._confirm_until and time.monotonic() >= self._confirm_until:
            self._confirm_until = 0.0
            self.refresh()

    def _on_drag(self, e) -> None:
        if self._drag_row is not None:
            self._slider_set(self._drag_row, e.x)
