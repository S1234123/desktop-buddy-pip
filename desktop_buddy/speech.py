"""Pixel-art speech bubbles and the rules for when Pip talks."""
from __future__ import annotations

import random
import time
import tkinter as tk
from tkinter import font as tkfont
from typing import Callable, Optional

from . import config, style
from .config import UiMetrics
from .settings import Settings
from .theme import T
from .window import PetWindow, configure_overlay

Rect = tuple[int, int, int, int]

# Dialogue by context. Behaviour code asks for a *context*, not specific text.
LINES: dict[str, list[str]] = {
    "idle": ["Ribbit!", "Hello!", "Hehe!", "Can we play?", "Ribbit ribbit!", "Nice day, huh?", "Look what I found!"],
    "greet": ["Hello!", "Ribbit!", "Hi there!"],
    "pet": ["Hehe!", "That tickles!", "Ribbit!", "Yay!", "More pets, please!", "You're nice!"],
    "hop": ["Boing!", "Wheee!", "Hop hop!"],
    "hop_land": ["Look what I found!", "Ta-da!", "Hehe!"],
    "sleepy": ["I'm sleepy...", "*yawn*", "Time for a nap..."],
    "sleeping": ["Zzz...", "...flies...", "Mm..."],
    "wake": ["Oh! Hello!", "Huh? I'm up!", "Five more minutes..."],
    "morning": ["Good morning!", "Ahh, nice nap!"],
    "surprise": ["Whoa!", "Eep!", "Huh?!"],
    "cursor": ["What's that?", "Hello?", "I see you!"],
    "cursor_fast": ["What's that?", "Whoa, fast!"],
    "dance": ["La la la!", "Dance party!", "Hehe!"],
    "wave": ["Hello!", "Hi there!"],
    "fly": ["Come here, fly!", "Got you!", "Nom!"],
    "stretch": ["Ahh, stretchy!", "Ribbit~"],
    "drag": ["Whoa!", "Wheee!", "Where are we going?"],
    "drop": ["Hehe!", "Phew!", "Landed!"],
    "feed": ["Nom nom!", "Yummy!", "Mmm, flies!"],
    "talk": ["Ribbit! Did you know frogs drink through their skin?", "I love sitting on your desktop!",
             "What are you working on?", "Ribbit ribbit!", "You're doing great!", "Can we play?"],
    "peek": ["Peekaboo!", "I'm back!"],
    "play_start": ["Ooh, a ball!", "Throw it! Throw it!", "Let's play!"],
    "play_throw": ["I'll get it!", "Wheee!", "Mine!", "Fetch!"],
    "play_catch": ["Got it!", "Gotcha!", "Hehe, mine!", "Again, again!"],
    "play_wait": ["Throw it again!", "Your turn!", "Again?", "Ribbit! Throw!"],
    "play_end": ["That was fun!", "Good game!"],
    "play_giveup": ["I can't reach it...", "It got away!"],
}


class BubbleWindow:
    """A separate frameless window drawn like a retro RPG dialogue box with a tail."""

    def __init__(self, root: tk.Tk, metrics: UiMetrics) -> None:
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        configure_overlay(self.win)
        self.u = max(2, metrics.px(2))
        self.pad = self.u * 4
        self.max_text_w = metrics.px(190)
        self.canvas = tk.Canvas(self.win, bg=config.TRANSPARENT_KEY, highlightthickness=0, bd=0)
        self.canvas.pack()
        self.font = tkfont.Font(root=root, family=style.pick_font_family(root), size=-metrics.px(13), weight="bold")
        self.w = self.h = 0           # body size (excluding tail)
        self.visible = False
        self.topmost = True
        self._root = root
        self._text = ""
        self._drawn: Optional[tuple[int, bool, str]] = None

    def _measure(self, text: str) -> tuple[int, int]:
        item = self.canvas.create_text(0, 0, text=text, font=self.font, width=self.max_text_w, anchor="nw")
        x0, y0, x1, y1 = self.canvas.bbox(item)
        self.canvas.delete(item)
        return x1 - x0, y1 - y0

    def set_text(self, text: str) -> None:
        self._text = text
        tw, th = self._measure(text)
        u = self.u
        self.w = -(-(tw + 2 * self.pad) // u) * u        # round up to whole art pixels
        self.h = -(-(th + 2 * self.pad) // u) * u
        self._drawn = None

    def _draw(self, tail_x: int, below: bool) -> None:
        u, w, h = self.u, self.w, self.h
        total_h = h + 2 * u
        c = self.canvas
        c.delete("all")
        c.config(width=w, height=total_h)

        def rect(x0, y0, x1, y1, color):
            if below:                                     # mirror vertically
                y0, y1 = total_h - y1, total_h - y0
            c.create_rectangle(x0, y0, x1, y1, fill=color, outline="", width=0)

        def box(x0, y0, x1, y1, color):
            rect(x0 + u, y0, x1 - u, y1, color)
            rect(x0, y0 + u, x1, y1 - u, color)

        box(0, 0, w, h, T.c(style.BUBBLE_BORDER))
        box(u, u, w - u, h - u, style.BUBBLE_FILL)
        for i, half in enumerate((3 * u, 2 * u, u)):      # tail border (stepped triangle)
            rect(tail_x - half, h - u + i * u, tail_x + half, h + i * u, T.c(style.BUBBLE_BORDER))
        for i, half in enumerate((2 * u, u)):             # tail fill, opens the body border
            rect(tail_x - half, h - u + i * u, tail_x + half, h + i * u, style.BUBBLE_FILL)
        ty = total_h - h / 2 if below else h / 2
        c.create_text(w / 2, ty, text=self._text, font=self.font, fill=T.c(style.BUBBLE_TEXT),
                      width=self.max_text_w, justify="center", anchor="center")
        self._drawn = (tail_x, below, self._text, T.version)

    def place(self, head: tuple[float, float], feet: tuple[float, float], area: Rect) -> None:
        """Position above Pip's head (or below his feet if there's no room), tail pointing at Pip."""
        u, w, h = self.u, self.w, self.h
        total_h = h + 2 * u
        l, t, r, b = area
        x = int(min(max(head[0] - w / 2, l + 4), max(l + 4, r - w - 4)))
        y = int(head[1] - total_h)
        below = y < t + 2
        if below:
            y = int(feet[1])
        tail_x = int(min(max(head[0] - x, 4 * u), w - 4 * u)) // u * u
        if self._drawn != (tail_x, below, self._text, T.version):
            self._draw(tail_x, below)
        self.win.geometry(f"{w}x{total_h}+{x}+{y}")
        if not self.visible:
            self.visible = True
            self.win.deiconify()
            configure_overlay_refresh(self.win)
        self.win.lift() if self.topmost else self.win.lift(self._root)

    def set_topmost(self, flag: bool) -> None:
        self.topmost = flag
        self.win.attributes("-topmost", flag)

    def hide(self) -> None:
        if self.visible:
            self.visible = False
            self.win.withdraw()


def configure_overlay_refresh(win: tk.Misc) -> None:
    from . import winapi
    winapi.make_overlay(win)


class SpeechManager:
    """Decides when Pip talks. Automatic bubbles are rate-limited; user-driven ones less so."""

    def __init__(self, root: tk.Tk, window: PetWindow, metrics: UiMetrics, rng: random.Random,
                 clock: Callable[[], float] = time.monotonic, settings: Optional[Settings] = None) -> None:
        self.settings = settings or Settings()
        self._window = window
        self._rng = rng
        self._clock = clock
        self.bubble = BubbleWindow(root, metrics)
        self._hide_at = 0.0
        self._next_auto = clock() + 3.0
        self._next_user = 0.0

    @property
    def visible(self) -> bool:
        return self.bubble.visible

    def say(self, text: str, *, duration: Optional[float] = None, user: bool = False, force: bool = False) -> bool:
        """Show ``text``. Automatic speech is skipped while a bubble is showing or too soon
        after the last one; ``user=True`` (a click/menu reaction) replaces the current bubble."""
        now = self._clock()
        if force:
            pass                                            # important news (e.g. an unlock): always shows
        elif user:
            if now < self._next_user:
                return False
        elif self.visible or now < self._next_auto or self.settings.chatter_mult <= 0:
            return False                                    # automatic speech: rate-limited / silenced
        if duration is None:
            duration = min(5.0, max(2.4, 1.8 + 0.07 * len(text)))
        self.bubble.set_text(text)
        self._reposition()
        self._hide_at = now + duration
        self._next_user = now + config.USER_BUBBLE_GAP_S
        lo, hi = config.AUTO_BUBBLE_GAP_S
        mult = self.settings.chatter_mult or 1.0
        self._next_auto = now + duration + self._rng.uniform(lo, hi) * config.TIME_SCALE / mult
        return True

    def say_for(self, context: str, *, chance: float = 1.0, user: bool = False) -> bool:
        if self._rng.random() > chance:
            return False
        return self.say(self._rng.choice(LINES[context]), user=user)

    def update(self, now: float) -> None:
        if not self.visible:
            return
        if now >= self._hide_at or not self._window.shown:
            self.hide()
        else:
            self._reposition()

    def hide(self) -> None:
        self.bubble.hide()

    def _reposition(self) -> None:
        l, t, r, b = self._window.frog_rect()
        cx = (l + r) / 2
        monitor, _ = self._window.areas()
        self.bubble.place((cx, t + (b - t) * 0.12), (cx, b - (b - t) * 0.03), monitor)
