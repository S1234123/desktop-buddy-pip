"""Custom pixel-art right-click menu.

A normal Tk ``Menu`` would look like a stock Windows menu, so this draws its own popup.
Because the popup is non-activating it never receives focus, so "click elsewhere to close"
is detected by polling the mouse button state (see ``winapi.mouse_button_down``).
"""
from __future__ import annotations

import time
import tkinter as tk
from dataclasses import dataclass
from tkinter import font as tkfont
from typing import Callable, Optional

from . import config, style, winapi
from .config import UiMetrics
from .theme import T
from .window import configure_overlay

Rect = tuple[int, int, int, int]


@dataclass
class MenuItem:
    label: str
    action: Callable[[], None]
    placeholder: bool = False       # shown with a "soon" tag - feature isn't built yet
    separator_before: bool = False


class ContextMenu:
    def __init__(self, root: tk.Tk, metrics: UiMetrics, area_provider: Callable[[], Rect]) -> None:
        self.root = root
        self._area = area_provider
        self.u = max(2, metrics.px(2))
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        configure_overlay(self.win)
        self.canvas = tk.Canvas(self.win, bg=config.TRANSPARENT_KEY, highlightthickness=0, bd=0)
        self.canvas.pack()
        family = style.pick_font_family(root)
        self._font = tkfont.Font(root=root, family=family, size=-metrics.px(13), weight="bold")
        self._small = tkfont.Font(root=root, family=family, size=-metrics.px(10))
        self._row_h = metrics.px(28)
        self._sep_h = metrics.px(8)
        self._items: list[MenuItem] = []
        self._rows: list[tuple[int, int]] = []     # (y0, y1) per item
        self._hover = -1
        self._rect: Rect = (0, 0, 0, 0)
        self._opened = 0.0
        self._last_inside = 0.0
        self.visible = False
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", lambda e: self._set_hover(-1))
        self.canvas.bind("<ButtonPress-1>", self._on_click)

    # -- public ---------------------------------------------------------------------
    def show(self, x: int, y: int, items: list[MenuItem]) -> None:
        self._items = items
        self._build()
        w, h = self._size
        l, t, r, b = self._area()
        x = min(max(x, l), r - w)
        y = y if y + h <= b else max(t, y - h)       # flip upward near the bottom edge
        self._rect = (x, y, x + w, y + h)
        self.win.geometry(f"{w}x{h}+{x}+{y}")
        self.win.deiconify()
        winapi.make_overlay(self.win)
        self.win.lift()
        self.visible = True
        self._opened = self._last_inside = time.monotonic()
        self.root.after(50, self._poll)

    def close(self) -> None:
        if self.visible:
            self.visible = False
            self.win.withdraw()

    # -- drawing --------------------------------------------------------------------
    def _build(self) -> None:
        u, c = self.u, self.canvas
        c.delete("all")
        pad_x = u * 6
        text_w = max(self._font.measure(i.label) for i in self._items)
        soon_w = self._small.measure("soon") + u * 2 if any(i.placeholder for i in self._items) else 0
        w = text_w + soon_w + pad_x * 2 + u * 6
        y = u * 2 + u
        self._rows = []
        for item in self._items:
            if item.separator_before:
                y += self._sep_h
            self._rows.append((y, y + self._row_h))
            y += self._row_h
        h = y + u * 3
        self._size = (w, h)
        c.config(width=w, height=h)
        style.pixel_box(c, 0, 0, w, h, u, T.c(style.MENU_BORDER))
        style.pixel_box(c, u, u, w - u, h - u, u, T.c(style.MENU_BG))
        for idx, (item, (y0, y1)) in enumerate(zip(self._items, self._rows)):
            if item.separator_before:
                sy = y0 - self._sep_h // 2
                c.create_rectangle(u * 3, sy, w - u * 3, sy + u, fill=T.c(style.MENU_HOVER), outline="")
            c.create_rectangle(u * 2, y0, w - u * 2, y1, fill=T.c(style.MENU_HOVER), outline="",
                               state="hidden", tags=(f"hover{idx}",))
            color = T.c(style.MENU_DIM) if item.placeholder else T.c(style.MENU_TEXT)
            c.create_text(pad_x, (y0 + y1) / 2, text=item.label, anchor="w", font=self._font, fill=color)
            if item.placeholder:
                c.create_text(w - pad_x // 2 - u, (y0 + y1) / 2, text="soon", anchor="e",
                              font=self._small, fill=T.c(style.MENU_DIM))
        self._hover = -1

    def _row_at(self, y: int) -> int:
        for i, (y0, y1) in enumerate(self._rows):
            if y0 <= y < y1:
                return i
        return -1

    def _set_hover(self, idx: int) -> None:
        if idx == self._hover:
            return
        if self._hover >= 0:
            self.canvas.itemconfigure(f"hover{self._hover}", state="hidden")
        if idx >= 0:
            self.canvas.itemconfigure(f"hover{idx}", state="normal")
        self._hover = idx

    def _on_motion(self, event) -> None:
        self._set_hover(self._row_at(event.y))

    def _on_click(self, event) -> None:
        idx = self._row_at(event.y)
        if idx < 0:
            return
        action = self._items[idx].action
        self.close()
        self.root.after(1, action)

    # -- auto-close -------------------------------------------------------------------
    def _poll(self) -> None:
        if not self.visible:
            return
        now = time.monotonic()
        px, py = self.root.winfo_pointerxy()
        l, t, r, b = self._rect
        inside = l <= px < r and t <= py < b
        if inside:
            self._last_inside = now
        if not inside and now - self._opened > 0.25 and winapi.mouse_button_down():
            self.close()
            return
        if not inside and now - self._last_inside > 5.0:
            self.close()
            return
        self.root.after(50, self._poll)
