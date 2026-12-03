"""Every wardrobe item, defined as data.

To add an item: append an ``Item`` to ``ITEMS`` (art can be a few strings, see below). To make
it unlockable, add its id to an achievement's ``rewards`` in ``achievements.py`` - or mark it
``starter=True`` to give it to everyone.

Art conventions (accessory overlays, drawn for the 32x32 frog):
* ``rows`` are strings, one char per pixel, ``.`` = transparent, other chars map via ``legend``.
* Art must have an EVEN width so it centres on the frog's centre line.
* ``attach`` says which part of the frog the art follows (anchors differ per animation frame):
    "head" - the bottom ``sink`` rows overlap the top of the head
    "eyes" - art row ``ref_row`` lines up with the eye row
    "neck" - art row ``ref_row`` lines up with 4 rows under the mouth
* A PNG with the same id in ``assets/accessories/`` (needs Pillow) overrides the built-in art.

Outfits don't have art: they recolour the frog's own body pixels (see accessory_renderer.py),
so they follow every animation frame exactly.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from . import placeholder, style

COMMON, UNCOMMON, RARE, LEGENDARY = "common", "uncommon", "rare", "legendary"
RARITY_ORDER = (COMMON, UNCOMMON, RARE, LEGENDARY)
RARITY_LABEL = {COMMON: "Common", UNCOMMON: "Uncommon", RARE: "Rare", LEGENDARY: "Legendary"}
RARITY_COLOR = {COMMON: "#8d9e92", UNCOMMON: "#4fb86b", RARE: "#4f94e0", LEGENDARY: "#f0a92b"}

HATS, OUTFITS, COLOURS, EFFECTS, BALLS = "hats", "outfits", "colours", "effects", "balls"
CATEGORIES = (HATS, OUTFITS, COLOURS, EFFECTS, BALLS)
CATEGORY_TITLE = {HATS: "Hats and Accessories", OUTFITS: "Outfits", COLOURS: "Colours", EFFECTS: "Effects",
                  BALLS: "Fetch Balls"}
CATEGORY_TAB = {HATS: "Hats", OUTFITS: "Outfits", COLOURS: "Colours", EFFECTS: "Effects", BALLS: "Balls"}

# Slots: one item per slot may be worn. Different slots combine freely.
SLOT_LAYER = {"outfit": 0, "neck": 10, "ears": 20, "face": 30, "hat": 40}   # draw order
WEARABLE_SLOTS = tuple(SLOT_LAYER)

Pixmap = list[list[Optional[str]]]


@dataclass(frozen=True)
class Item:
    id: str
    name: str
    category: str
    rarity: str
    desc: str = ""
    slot: str = ""                          # wearable slot ("" for colours / effects)
    starter: bool = False                   # unlocked for everyone from the start
    attach: str = "head"
    sink: int = 2                           # head attach: rows overlapping the head
    ref_row: int = 0                        # eyes/neck attach: art row aligned to anchor
    dy: int = 0                             # manual nudge (px)
    rows: tuple[str, ...] = ()
    legend: dict = field(default_factory=dict, hash=False, compare=False)
    outfit: Optional[dict] = field(default=None, hash=False, compare=False)
    palette: Optional[dict] = field(default=None, hash=False, compare=False)
    art_fn: Optional[object] = field(default=None, hash=False, compare=False)


@dataclass(frozen=True)
class Loadout:
    """What the sprite renderer needs: a colour variant and worn item ids."""
    colour: str = "classic"
    items: tuple[str, ...] = ()

    @property
    def key(self) -> tuple:
        return (self.colour, tuple(sorted(self.items)))


# ----------------------------------------------------------------------------- art
DARK = "#3a2d3f"


def _grid(item: Item) -> Pixmap:
    return [[item.legend.get(c) if c != "." else None for c in row] for row in item.rows]


def _ring_pixmap(w: int, h: int, centres: list[float], cy: float, r_out: float, r_in: float,
                 color: str, bridge: Optional[tuple[int, int, int]] = None) -> Pixmap:
    g: Pixmap = [[None] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            for cx in centres:
                d = ((x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2) ** 0.5
                if r_in <= d <= r_out:
                    g[y][x] = color
    if bridge:
        row, x0, x1 = bridge
        for x in range(x0, x1 + 1):
            g[row][x] = color
    return g


def _glasses_art(_item: Item) -> Pixmap:
    # 20 wide: eye centres sit at columns 4 and 16; 10 rows with the eye row at row 5
    return _ring_pixmap(20, 10, [4.0, 16.0], 5.0, 4.6, 3.4, "#3b3550", bridge=(4, 8, 11))


def _headphones_art(_item: Item) -> Pixmap:
    w, h = 26, 10
    g: Pixmap = [[None] * w for _ in range(h)]
    band, cup, pad = DARK, "#4ecdc4", "#2f9e97"
    for x in range(1, 25):
        g[0][x] = band
    for y in range(0, 4):
        g[y][1] = g[y][24] = band
    for x0 in (0, 23):
        for y in range(4, 10):
            for x in range(x0, x0 + 3):
                edge = y in (4, 9) or x in (x0, x0 + 2)
                g[y][x] = band if edge else (pad if y == 8 else cup)
    return g


def _wearable(**kw) -> Item:
    return Item(category=HATS, **kw)


_CAP = ("....oooooooo....", "...orrrrrrrro...", "..orrwwrrrrrro..", ".orrrwrrrrrrrro.",
        "orrrrrrrrrrrrrro", "oddddddddddddddo", "oooooooooooooooo")
_BEANIE = (".......oo.......", "......oppo......", "....oobbbboo....", "..oobbbbbbbboo..",
           ".obbbbbbbbbbbbo.", "obbbbbbbbbbbbbbo", "oCcCcCcCcCcCcCco", "oooooooooooooooo")
_PARTY = ("...oo...", "..oyyo..", "..opbo..", ".opbpbo.", ".obpbpo.", "opbpbpbo", "obpbpbpo", "oooooooo")
_CROWN = ("oo...oo...oo", "oyo.oyyo.oyo", "oyyoyyyyoyyo", "oyyyyyyyyyyo", "oyyyyggyyyyo", "oooooooooooo")
_BOW = ("oo......oo", "oppo..oppo", "opppkkpppo", "oppo..oppo", "oo......oo")

ITEMS: tuple[Item, ...] = (
    # --- hats and accessories ---
    _wearable(id="cap", name="Baseball Cap", rarity=COMMON, slot="hat", starter=True, desc="Ready for a sunny day.",
              sink=1, rows=_CAP, legend={"o": DARK, "r": "#e8504f", "w": "#ff9a96", "d": "#b92f3a"}),
    _wearable(id="beanie", name="Beanie", rarity=COMMON, slot="hat", desc="Cosy and warm.",
              sink=1, rows=_BEANIE, legend={"o": DARK, "b": "#5aa0e8", "c": "#f5f0e6", "C": "#c9dff7", "p": "#ffffff"}),
    _wearable(id="partyhat", name="Party Hat", rarity=UNCOMMON, slot="hat", desc="Every day is a party!",
              sink=1, rows=_PARTY, legend={"o": DARK, "y": "#ffd34d", "p": "#ff7fb0", "b": "#6fb4ff"}),
    _wearable(id="crown", name="Crown", rarity=RARE, slot="hat", desc="Fit for the Frog King.",
              sink=1, rows=_CROWN, legend={"o": DARK, "y": "#ffd34d", "g": "#e34b5b"}),
    _wearable(id="headphones", name="Headphones", rarity=UNCOMMON, slot="ears", attach="eyes", ref_row=6,
              desc="Vibing to lo-fi beats.", art_fn=_headphones_art),
    _wearable(id="glasses", name="Round Glasses", rarity=UNCOMMON, slot="face", attach="eyes", ref_row=5,
              desc="Very scholarly.", art_fn=_glasses_art),
    _wearable(id="bow", name="Bow Tie", rarity=COMMON, slot="neck", attach="neck", ref_row=2,
              desc="Dressed to impress.", rows=_BOW,
              legend={"o": DARK, "p": "#ff7fa8", "k": "#d94f7e"}),
    # --- outfits (colours recolour the frog's own body, so they follow every frame) ---
    Item(id="tshirt", name="T-Shirt", category=OUTFITS, rarity=COMMON, slot="outfit", starter=True,
         desc="Simple and comfy.",
         outfit={"kind": "tshirt", "body": "#5aa9e6", "shade": "#3f8ed0", "belly": "#8cc6f2", "trim": "#2f6fa8"}),
    Item(id="winter", name="Winter Outfit", category=OUTFITS, rarity=UNCOMMON, slot="outfit",
         desc="A jumper and a stripy scarf.",
         outfit={"kind": "winter", "body": "#d64550", "shade": "#b5303d", "belly": "#ea6b73", "trim": "#f6f1e7"}),
    Item(id="hoodie", name="Hoodie", category=OUTFITS, rarity=RARE, slot="outfit", desc="Peak desktop-companion fashion.",
         outfit={"kind": "hoodie", "body": "#8f7ae5", "shade": "#6f5bc8", "belly": "#a99af0", "trim": "#5846a8"}),
    Item(id="wizard", name="Wizard Costume", category=OUTFITS, rarity=LEGENDARY, slot="outfit",
         desc="Mysterious robes. Ribbit-cadabra!",
         outfit={"kind": "wizard", "body": "#5b3fa0", "shade": "#432c7e", "belly": "#7658bd", "trim": "#f2c14e"}),
    # --- colours: hand-made palette variants that keep the sprite's 4-tone shading ---
    Item(id="classic", name="Classic Green", category=COLOURS, rarity=COMMON, starter=True, desc="Pip's original look.",
         palette={}),
    Item(id="mint", name="Mint", category=COLOURS, rarity=COMMON, starter=True, desc="Cool and minty.",
         palette={"body": "#7fdcc8", "shade": "#5cc2ae", "belly": "#e0faf3", "outline": "#2a6b60"}),
    Item(id="sky", name="Sky Blue", category=COLOURS, rarity=COMMON, starter=True, desc="Head in the clouds.",
         palette={"body": "#8ec5f2", "shade": "#6aa8e0", "belly": "#e6f3ff", "outline": "#2f5a8a"}),
    Item(id="sunset", name="Sunset", category=COLOURS, rarity=UNCOMMON, desc="Warm orange glow.",
         palette={"body": "#f5b070", "shade": "#e18e4f", "belly": "#fff0d6", "outline": "#8a4a22", "cheek": "#ff8f8f"}),
    Item(id="twilight", name="Twilight", category=COLOURS, rarity=RARE, desc="A dreamy purple frog.",
         palette={"body": "#b39be8", "shade": "#9279d0", "belly": "#efe8ff", "outline": "#4b3a85"}),
    # --- effects (optional particles around Pip) ---
    Item(id="hearts", name="Floating Hearts", category=EFFECTS, rarity=COMMON, starter=True, desc="Love is in the air."),
    Item(id="bubbles", name="Bubbles", category=EFFECTS, rarity=COMMON, desc="Pop pop pop!"),
    Item(id="sparkles", name="Sparkles", category=EFFECTS, rarity=UNCOMMON, desc="Pip is shiny today."),
    # --- fetch balls: earned by catching them (art and physics personality live in ball.py) ---
    Item(id="ball_red", name="Red Ball", category=BALLS, rarity=COMMON, starter=True, desc="The classic."),
    Item(id="ball_tennis", name="Tennis Ball", category=BALLS, rarity=COMMON, desc="A little extra bounce."),
    Item(id="ball_beach", name="Beach Ball", category=BALLS, rarity=UNCOMMON, desc="Light and floaty. Hard to catch!"),
    Item(id="ball_soccer", name="Soccer Ball", category=BALLS, rarity=UNCOMMON, desc="Pip is a natural striker."),
    Item(id="ball_basket", name="Basketball", category=BALLS, rarity=RARE, desc="Bounces like crazy."),
    Item(id="ball_golden", name="Golden Ball", category=BALLS, rarity=LEGENDARY, desc="Heavy, shiny and very fancy."),
)

ITEM_BY_ID = {i.id: i for i in ITEMS}
assert len(ITEM_BY_ID) == len(ITEMS), "duplicate item ids"


def items_in(category: str) -> list[Item]:
    return [i for i in ITEMS if i.category == category]


# Canonical palette roles used by the placeholder frog (a sprite sheet can override via its manifest).
CANONICAL_ROLES = {
    "body": style.BODY, "shade": style.BODY_SHADE, "belly": style.BELLY,
    "outline": style.OUTLINE, "cheek": style.CHEEK,
}
