"""Shared palette and pixel-art drawing helpers so Pip, bubbles and menus match."""
from __future__ import annotations

from tkinter import font as tkfont

# Pip's palette (soft greens)
OUTLINE = "#2f6b45"
BODY = "#8ad98f"
BODY_SHADE = "#69c07b"
BELLY = "#e4f7d0"
EYE_WHITE = "#ffffff"
PUPIL = "#24372b"
CHEEK = "#f7a8a8"
MOUTH = "#4a2535"
TONGUE = "#ff7f95"

# Speech bubble
BUBBLE_BORDER = "#2f6b45"
BUBBLE_FILL = "#fffbea"
BUBBLE_TEXT = "#2b4a35"

# Context menu
MENU_BORDER = "#2f6b45"
MENU_BG = "#eaf8dc"
MENU_HOVER = "#a8e0a0"
MENU_TEXT = "#26402e"
MENU_DIM = "#7f9a85"

FONT_CANDIDATES = ("Press Start 2P", "Consolas", "Lucida Console", "Courier New")


def pick_font_family(root) -> str:
    """First installed font from FONT_CANDIDATES (monospace reads as 'retro')."""
    available = set(tkfont.families(root))
    for name in FONT_CANDIDATES:
        if name in available:
            return name
    return "TkFixedFont"


def pixel_box(canvas, x0: int, y0: int, x1: int, y1: int, u: int, color: str, tags=()) -> None:
    """Rectangle with 1-unit notched corners - the classic rounded pixel-art box.

    ``u`` is the size of one 'art pixel' in screen pixels.
    """
    canvas.create_rectangle(x0 + u, y0, x1 - u, y1, fill=color, outline="", width=0, tags=tags)
    canvas.create_rectangle(x0, y0 + u, x1, y1 - u, fill=color, outline="", width=0, tags=tags)
