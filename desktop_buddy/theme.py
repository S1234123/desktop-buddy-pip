"""UI colour theme that follows Pip's colour variant.

The UI is designed in the classic green palette. For another sprite colour we keep every
UI colour's lightness and saturation relationships and rotate its *hue* to the sprite's hue,
so a blue Pip gets the same design in matching blues. Classic is returned unchanged.

Usage: wrap a classic-palette colour with ``T.c("#cfeab9")`` at draw time. Semantic colours
(rarity colours, red "locked" text, the gold toast, the preview scene) are not wrapped, so
they stay fixed. ``set_colour`` bumps ``T.version`` and calls listeners so open windows
can redraw.
"""
from __future__ import annotations

import colorsys
from typing import Callable

from . import style
from .catalog import ITEM_BY_ID


def _rgb(hexcol: str) -> tuple[float, float, float]:
    return tuple(int(hexcol[i:i + 2], 16) / 255 for i in (1, 3, 5))  # type: ignore[return-value]


def _hex(r: float, g: float, b: float) -> str:
    return "#%02x%02x%02x" % tuple(round(min(max(v, 0.0), 1.0) * 255) for v in (r, g, b))


def _hls(hexcol: str) -> tuple[float, float, float]:
    return colorsys.rgb_to_hls(*_rgb(hexcol))


_UI_H = _hls("#cfeab9")[0]            # hue of the classic UI background (the page colour)
_CLASSIC_S = _hls(style.BODY)[2]
_SPREAD = 0.25                          # how much of the classic hue variety to keep (0 = one hue)


class Theme:
    def __init__(self) -> None:
        self.colour = "classic"
        self.version = 0
        self._target = _UI_H
        self._ds = 1.0
        self._cache: dict[str, str] = {}
        self._listeners: list[Callable[[], None]] = []

    def c(self, hexcol: str) -> str:
        """The current theme's version of a classic-palette colour."""
        if self.colour == "classic":
            return hexcol
        out = self._cache.get(hexcol)
        if out is None:
            h, l, s = _hls(hexcol)
            if s > 0.0:                                   # pure greys/white stay as they are
                off = (h - _UI_H + 0.5) % 1.0 - 0.5            # this colour's hue offset from the page colour
                h = (self._target + off * _SPREAD) % 1.0        # keep a hint of it, so accents still differ
                s = min(1.0, s * self._ds)
            out = self._cache[hexcol] = _hex(*colorsys.hls_to_rgb(h, l, s))
        return out

    def set_colour(self, colour_id: str) -> bool:
        """Follow the given colour variant. Returns True if the theme changed."""
        item = ITEM_BY_ID.get(colour_id)
        body = (item.palette or {}).get("body") if item else None
        if body:
            h, _, s = _hls(body)
            target = h                                       # UI hue lands on the sprite's hue
            ds = min(max(s / _CLASSIC_S, 0.75), 1.15)      # keep the UI soft: don't oversaturate
        else:
            colour_id, target, ds = "classic", _UI_H, 1.0
        if colour_id == self.colour:
            return False
        self.colour, self._target, self._ds = colour_id, target, ds
        self._cache.clear()
        self.version += 1
        for cb in list(self._listeners):
            cb()
        return True

    def add_listener(self, cb: Callable[[], None]) -> None:
        self._listeners.append(cb)

    def remove_listener(self, cb: Callable[[], None]) -> None:
        if cb in self._listeners:
            self._listeners.remove(cb)


T = Theme()
