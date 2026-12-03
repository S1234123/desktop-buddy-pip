"""Shared pixel-art window chrome (frameless window + notched border + title bar + close button).

Used by the wardrobe and the settings page so every Desktop Buddy window looks the same.
``PixelWindow.canvas`` is the empty body area to draw into; ``PixelWindow.win`` is the Toplevel.
The frame canvas is colour-keyed, so its notched corners are genuinely transparent.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from typing import Callable, Optional

from . import accessory_renderer, config, style
from .config import UiMetrics
from .sprites import pixmap_to_photo
from .theme import T

BG = "#cfeab9"                # classic-palette values; wrapped with T.c(...) when drawn
PANEL = "#eaf8dc"
TEXT = "#26402e"


class PixelWindow:
    def __init__(self, root: tk.Tk, metrics: UiMetrics, body_w: int, body_h: int, *, title: str,
                 on_close: Callable[[], None], icon_item: str = "crown") -> None:
        self.f = metrics.factor
        self._on_close = on_close
        self._drag: Optional[tuple[int, int]] = None
        S = self.S
        self.win = tk.Toplevel(root)
        self.win.title(title)
        self.win.overrideredirect(True)
        self.win.configure(bg=config.TRANSPARENT_KEY)
        self.win.attributes("-topmost", True)
        try:
            self.win.attributes("-transparentcolor", config.TRANSPARENT_KEY)
        except tk.TclError:
            pass
        self._font = tkfont.Font(root=root, family=style.pick_font_family(root), size=-S(13), weight="bold")
        bd, bar = S(4), S(36)
        tw, th = S(body_w) + 2 * bd, S(body_h) + bar + 2 * bd
        self.frame = tk.Canvas(self.win, width=tw, height=th, bg=config.TRANSPARENT_KEY, highlightthickness=0, bd=0)
        self.frame.pack()
        self._bar_bottom = bd + bar
        self._frame_args = (root, tw, th, bd, bar, title, icon_item)
        self._draw_frame(*self._frame_args)
        self.canvas = tk.Canvas(self.frame, width=S(body_w), height=S(body_h), bg=T.c(BG), highlightthickness=0, bd=0)
        self.canvas.place(x=bd, y=bd + bar)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        self.win.geometry(f"{tw}x{th}+{max(0, (sw - tw) // 2)}+{max(0, (sh - th) // 2 - S(20))}")

    def retheme(self) -> None:
        """Redraw the frame and title bar in the current theme (the body canvas is left to the caller)."""
        self.frame.delete("all")
        self._draw_frame(*self._frame_args)
        self.canvas.configure(bg=T.c(BG))

    def S(self, v: float) -> int:
        return round(v * self.f)

    def _draw_frame(self, root, tw: int, th: int, bd: int, bar: int, title: str, icon_item: str) -> None:
        f, u = self.frame, self.S(2)
        style.pixel_box(f, 0, 0, tw, th, u * 2, T.c(style.OUTLINE))
        style.pixel_box(f, u, u, tw - u, th - u, u * 2, T.c(BG))
        f.create_rectangle(bd, bd, tw - bd, bd + bar, fill=T.c(style.MENU_HOVER), outline="")
        f.create_rectangle(bd, bd + bar - u, tw - bd, bd + bar, fill=T.c(style.OUTLINE), outline="")
        self._icon = pixmap_to_photo(root, accessory_renderer.item_art(icon_item), max(1, self.S(1.5)))
        f.create_image(bd + self.S(26), bd + bar // 2 - 1, image=self._icon)
        f.create_text(bd + self.S(52), bd + bar // 2, text=title, font=self._font, fill=T.c(TEXT), anchor="w")
        cs = bar - self.S(12)                                    # close button
        cx0, cy0 = tw - bd - cs - self.S(8), bd + (bar - cs) // 2
        self._close_box = (cx0, cy0, cx0 + cs, cy0 + cs)
        style.pixel_box(f, cx0, cy0, cx0 + cs, cy0 + cs, u, T.c(style.OUTLINE))
        style.pixel_box(f, cx0 + u, cy0 + u, cx0 + cs - u, cy0 + cs - u, u, T.c(PANEL), ("closebg",))
        m = cs // 4
        for a, b, c, d in ((m, m, cs - m, cs - m), (m, cs - m, cs - m, m)):
            f.create_line(cx0 + a, cy0 + b, cx0 + c, cy0 + d, fill=T.c(style.OUTLINE), width=u)
        f.bind("<Motion>", lambda e: f.itemconfigure("closebg", fill="#f4b3a8" if self._in_close(e) else T.c(PANEL)))
        f.bind("<ButtonPress-1>", self._press)
        f.bind("<B1-Motion>", self._motion)

    def _in_close(self, e) -> bool:
        x0, y0, x1, y1 = self._close_box
        return x0 <= e.x < x1 and y0 <= e.y < y1

    def _press(self, e) -> None:
        if self._in_close(e):
            self._on_close()
        elif e.y < self._bar_bottom:
            self._drag = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())
        else:
            self._drag = None

    def _motion(self, e) -> None:
        if self._drag:
            self.win.geometry(f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}")
