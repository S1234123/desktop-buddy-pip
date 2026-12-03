"""The transparent, frameless, always-on-top window that holds Pip."""
from __future__ import annotations

import logging
import tkinter as tk
from dataclasses import dataclass

from . import config, style, winapi
from .config import UiMetrics
from .sprites import SpriteBank

log = logging.getLogger(__name__)
Rect = tuple[int, int, int, int]


def configure_overlay(win: tk.Misc) -> None:
    """Make a Tk window frameless, topmost, colour-key transparent and non-activating.

    Windows-specific parts, and why:
    * ``-transparentcolor`` makes every pixel of KEY colour see-through *and* click-through,
      which is how only Pip's pixels receive mouse events.
    * ``make_overlay`` stops the window taking keyboard focus when clicked.
    """
    win.overrideredirect(True)
    win.configure(bg=config.TRANSPARENT_KEY)
    win.attributes("-topmost", True)
    try:
        win.attributes("-transparentcolor", config.TRANSPARENT_KEY)
    except tk.TclError:
        log.warning("This platform doesn't support -transparentcolor; the window background will be visible")
    winapi.make_overlay(win)


@dataclass(frozen=True)
class Layout:
    sprite_w: int
    sprite_h: int
    margin_x: int
    margin_top: int
    margin_bottom: int

    @property
    def width(self) -> int:
        return self.sprite_w + 2 * self.margin_x

    @property
    def height(self) -> int:
        return self.sprite_h + self.margin_top + self.margin_bottom


class PetWindow:
    """Owns the root window, the canvas and the frog image; knows where Pip is on screen."""

    def __init__(self, root: tk.Tk, bank: SpriteBank, metrics: UiMetrics) -> None:
        self.root = root
        self.bank = bank
        self.metrics = metrics
        sw, sh = bank.display_size
        self.layout = Layout(sw, sh, margin_x=sw // 5, margin_top=sw // 4, margin_bottom=sw // 16)
        self.x = 0
        self.y = 0
        self._shown = True
        self.topmost = True

        configure_overlay(root)
        self.canvas = tk.Canvas(root, width=self.layout.width, height=self.layout.height,
                                bg=config.TRANSPARENT_KEY, highlightthickness=0, bd=0)
        self.canvas.pack()
        self._frog_item = self.canvas.create_image(
            self.layout.margin_x, self.layout.margin_top, anchor="nw", image=bank.get("idle_a"))
        self._last_frame: tuple[str, int] = ("idle_a", 0)
        self.place_default()

    # -- geometry -----------------------------------------------------------------
    def _screen_rect(self) -> Rect:
        return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()

    def frog_rect(self) -> Rect:
        lay = self.layout
        left, top = self.x + lay.margin_x, self.y + lay.margin_top
        return left, top, left + lay.sprite_w, top + lay.sprite_h

    def frog_center(self) -> tuple[float, float]:
        l, t, r, b = self.frog_rect()
        return (l + r) / 2, (t + b) / 2

    def areas(self) -> tuple[Rect, Rect]:
        """(monitor rect, work area) of the monitor Pip is on."""
        cx, cy = self.frog_center()
        return winapi.monitor_areas_at(int(cx), int(cy), self._screen_rect())

    def move_to(self, x: int, y: int) -> None:
        if (x, y) == (self.x, self.y):
            return
        self.x, self.y = x, y
        self.root.geometry(f"{self.layout.width}x{self.layout.height}+{x}+{y}")

    def clamp_origin(self, x: int, y: int, area: Rect, margin: int = 4) -> tuple[int, int]:
        """Clamp a window origin so the *frog* (not the empty margins) stays inside ``area``."""
        lay = self.layout
        l, t, r, b = area
        x = min(max(x, l + margin - lay.margin_x), r - margin - lay.margin_x - lay.sprite_w)
        y = min(max(y, t + margin - lay.margin_top), b - margin - lay.margin_top - lay.sprite_h)
        return x, y

    def place_default(self) -> None:
        sw, sh = self._screen_rect()[2:]
        _, work = winapi.monitor_areas_at(sw // 2, sh // 2, self._screen_rect())   # primary monitor
        l, t, r, b = work
        x, y = self.clamp_origin(r - self.layout.width - self.metrics.px(80), b, work)
        self.move_to(x, y)
        self.root.geometry(f"{self.layout.width}x{self.layout.height}+{self.x}+{self.y}")

    def keep_on_screen(self) -> None:
        """After a drag: make sure Pip is fully on a monitor (the taskbar is allowed)."""
        monitor, _ = self.areas()
        self.move_to(*self.clamp_origin(self.x, self.y, monitor, margin=0))

    # -- drawing --------------------------------------------------------------------
    def refresh_frame(self) -> None:
        """Re-render the current frame (e.g. after the wardrobe loadout changed)."""
        self.set_frame(*self._last_frame)

    def set_frame(self, sprite: str, dy: int = 0) -> None:
        self._last_frame = (sprite, dy)
        self.canvas.itemconfigure(self._frog_item, image=self.bank.get(sprite))
        self.canvas.coords(self._frog_item, self.layout.margin_x,
                           self.layout.margin_top + dy * self.bank.scale)

    def head_canvas_pos(self) -> tuple[float, float]:
        """Canvas coordinates just above Pip's head (where hearts appear)."""
        lay = self.layout
        return lay.margin_x + lay.sprite_w / 2, lay.margin_top + lay.sprite_h * 0.12

    # -- visibility -----------------------------------------------------------------
    @property
    def shown(self) -> bool:
        return self._shown

    def hide(self) -> None:
        self._shown = False
        self.root.withdraw()

    def show(self) -> None:
        self._shown = True
        self.root.deiconify()
        self.reassert_topmost()

    def set_topmost(self, flag: bool) -> None:
        self.topmost = flag
        self.reassert_topmost()

    def reassert_topmost(self) -> None:
        """Other always-on-top windows can bury Pip; re-raise now and then (if 'stay on top' is on)."""
        try:
            self.root.attributes("-topmost", self.topmost)
            if self.topmost:
                self.root.lift()
        except tk.TclError:
            pass
