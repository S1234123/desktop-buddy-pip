"""Composites a wardrobe loadout onto one pet frame (pure pixmap code, no Tkinter).

Pipeline for each frame, always starting from the untouched base pixmap:
1. **Outfit** - recolours the frog's own body/arm pixels (so it can never leave the silhouette
   or drift between frames) and paints details clipped to those pixels.
2. **Colour variant** - swaps the frog's palette roles (body / shade / belly / outline / cheek)
   for hand-designed colours. It is a palette swap, not a filter, so the 4-tone shading and
   outline of the original art are preserved; outfit colours are left alone.
3. **Accessories** - transparent overlays placed at the frame's anchors (head top, eye row,
   mouth row), drawn in slot order. Anything not opaque is skipped, so transparency survives.

Nothing here modifies or stretches the original sprite; callers get a new pixmap.
"""
from __future__ import annotations

import functools
import logging
from typing import Optional

from . import config
from .catalog import CANONICAL_ROLES, ITEM_BY_ID, SLOT_LAYER, Item, Loadout, _grid
from .placeholder import Anchors, Pixmap

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------- art lookup
@functools.lru_cache(maxsize=None)
def item_art(item_id: str) -> Pixmap:
    """The overlay pixmap for an accessory: assets/accessories/<id>.png if present, else built-in."""
    item = ITEM_BY_ID[item_id]
    png = config.ASSETS_DIR / "accessories" / f"{item_id}.png"
    if png.exists():
        try:
            from PIL import Image
            img = Image.open(png).convert("RGBA")
            w, h = img.size
            px = img.load()
            return [[("#%02x%02x%02x" % px[x, y][:3]) if px[x, y][3] >= 128 else None for x in range(w)]
                    for y in range(h)]
        except Exception as exc:  # noqa: BLE001 - fall back to the built-in art
            log.warning("Could not load %s (%s); using built-in art", png, exc)
    return item.art_fn(item) if item.art_fn else _grid(item)


def _scaled(art: Pixmap, k: int) -> Pixmap:
    if k == 1:
        return art
    return [[c for c in row for _ in range(k)] for row in art for _ in range(k)]


# ---------------------------------------------------------------------------- outfits
def _apply_outfit(pix: Pixmap, a: Anchors, roles: dict, spec: dict) -> None:
    top, bottom = a.mouth_y + 2, a.outfit_bottom
    mask: set[tuple[int, int]] = set()
    for y, row in enumerate(pix):
        for x, c in enumerate(row):
            if c == roles["shade"]:                          # arms become sleeves
                row[x] = spec["shade"]
                mask.add((x, y))
            elif top <= y <= bottom and c in (roles["body"], roles["belly"]):
                row[x] = spec["body"] if c == roles["body"] else spec["belly"]
                mask.add((x, y))

    def paint(x: int, y: int, color: str) -> None:           # only ever on outfit pixels
        if (x, y) in mask:
            pix[y][x] = color

    def paint_row(y: int, color: str, x0: int, x1: int) -> None:
        for x in range(x0, x1 + 1):
            paint(x, y, color)

    cx, trim, kind = a.cx, spec["trim"], spec["kind"]
    if kind == "tshirt":
        paint_row(top, trim, cx - 3, cx + 2)
        paint(cx - 1, top + 3, "#ffffff"), paint(cx, top + 3, "#ffffff")
    elif kind == "hoodie":
        paint_row(top, trim, cx - 6, cx + 5)
        for dy in range(1, 4):
            paint(cx - 3, top + dy, "#f4f1ff"), paint(cx + 2, top + dy, "#f4f1ff")
        paint_row(bottom - 3, trim, cx - 4, cx + 3)
        paint(cx - 4, bottom - 2, trim), paint(cx + 3, bottom - 2, trim)
    elif kind == "winter":
        for x in range(cx - 8, cx + 8):                       # scarf: stripy band under the chin
            for y in (top, top + 1):
                paint(x, y, "#f6f1e7" if (x + (y - top)) % 2 == 0 else "#2f7d5a")
        for dy in range(2, 5):
            paint(cx + 2, top + dy, "#f6f1e7" if dy % 2 == 0 else "#2f7d5a")
            paint(cx + 3, top + dy, "#f6f1e7" if dy % 2 == 0 else "#2f7d5a")
        paint_row(bottom, trim, cx - 6, cx + 5)
    elif kind == "wizard":
        for sx, sy in ((cx - 4, top + 2), (cx + 3, top + 4), (cx - 2, bottom - 3), (cx + 5, top + 1)):
            paint(sx, sy, "#ffd84d")
        paint_row(bottom - 3, trim, cx - 7, cx + 6)
        paint_row(top, trim, cx - 3, cx + 2)
        paint_row(bottom, trim, cx - 7, cx + 6)


# ---------------------------------------------------------------------------- main entry
def render_frame(base: Pixmap, anchors: Anchors, loadout: Loadout,
                 roles: Optional[dict] = None, k: int = 1) -> Pixmap:
    """Return a new pixmap: ``base`` with ``loadout`` applied. ``k`` = frame size / 32."""
    roles = roles or CANONICAL_ROLES
    pix = [row[:] for row in base]
    a = anchors   # already in frame pixels; only the 32px-authored overlay art is scaled by k

    worn = [ITEM_BY_ID[i] for i in loadout.items if i in ITEM_BY_ID]
    for item in worn:
        if item.outfit:
            _apply_outfit(pix, a, roles, item.outfit)

    variant = ITEM_BY_ID.get(loadout.colour)
    if variant and variant.palette:
        swap = {roles[r]: hexcol for r, hexcol in variant.palette.items() if r in roles}
        for row in pix:
            for x, c in enumerate(row):
                if c in swap:
                    row[x] = swap[c]

    h, w = len(pix), len(pix[0])
    for item in sorted((i for i in worn if i.slot and not i.outfit), key=lambda i: SLOT_LAYER[i.slot]):
        art = _scaled(item_art(item.id), k)
        ah, aw = len(art), len(art[0])
        x0 = a.cx - aw // 2
        if item.attach == "head":
            y0 = max(0, a.head_top + item.sink * k - ah + item.dy * k)   # never clipped at the frame top
        elif item.attach == "eyes":
            y0 = a.eye_y - item.ref_row * k + item.dy * k
        else:  # neck
            y0 = a.mouth_y + 4 * k - item.ref_row * k + item.dy * k
        for y in range(ah):
            for x in range(aw):
                c = art[y][x]
                if c is not None and 0 <= x0 + x < w and 0 <= y0 + y < h:
                    pix[y0 + y][x0 + x] = c
    return pix


def silhouette(pix: Pixmap, fill: str, edge: str) -> Pixmap:
    """Flat two-tone version of a pixmap (used for locked-item thumbnails)."""
    h, w = len(pix), len(pix[0])
    out: Pixmap = [[None] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            if pix[y][x] is not None:
                near_empty = any(not (0 <= x + dx < w and 0 <= y + dy < h) or pix[y + dy][x + dx] is None
                                 for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
                out[y][x] = edge if near_empty else fill
    return out
