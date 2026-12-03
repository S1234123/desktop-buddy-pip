"""Sprite loading and per-loadout rendering.

``SpriteBank`` is the *only* thing the rest of the app uses to get images, so swapping the
placeholder frog for real artwork never touches animation or behaviour code.

Frames are kept as pixmaps (rows of ``#rrggbb`` / ``None``). ``get(name)`` composites the
current wardrobe loadout (see accessory_renderer.py) onto the frame and caches the resulting
PhotoImage; changing the loadout clears the cache and frames re-render lazily.

Sprite-sheet format (``assets/sprites/pip.json`` + the PNG it points at)::

    {
      "image": "pip.png",
      "frame_width": 32,
      "frame_height": 32,
      "frames": {"idle_a": [0, 0], "blink": [1, 0], ...},     # name -> [column, row]
      "anchors": {"crouch": {"head_top": 10, "eye_y": 14, "mouth_y": 20, "cx": 16, "outfit_bottom": 27}},
      "palette": {"body": "#8ad98f", "shade": "#69c07b", "belly": "#e4f7d0",
                  "outline": "#2f6b45", "cheek": "#f7a8a8"}
    }

``frames`` may also be a plain list of names, filled left-to-right, top-to-bottom. Only
``idle_a`` is required: missing frames fall back along ``FALLBACKS``. ``anchors`` (optional,
per frame, defaulting to the idle_a anchors) tell the wardrobe where the head/eyes/mouth are;
``palette`` (optional) tells it which of your colours are the body/shade/belly/outline/cheek
tones so colour variants and outfits can recolour them. Loading a sheet needs Pillow; if it
is missing or the sheet is invalid, a warning is logged and the placeholder frog is used.
"""
from __future__ import annotations

import json
import logging
import tkinter as tk
from pathlib import Path
from typing import Optional

from . import accessory_renderer, config, placeholder
from .catalog import CANONICAL_ROLES, Loadout
from .config import UiMetrics
from .placeholder import Anchors, Pixmap

log = logging.getLogger(__name__)

# Every frame name the animation clips can ask for (documented for artists).
FRAME_NAMES: tuple[str, ...] = tuple(placeholder.POSES)

FALLBACKS: dict[str, str] = {
    "idle_b": "idle_a", "blink": "idle_a", "look_left": "idle_a", "look_right": "idle_a",
    "look_up": "idle_a", "look_down": "idle_a", "smile": "idle_a", "curious": "idle_a",
    "happy": "smile", "surprised": "idle_a", "crouch": "idle_a", "jump": "idle_a",
    "land": "crouch", "yawn": "idle_a", "sleep_a": "crouch", "sleep_b": "sleep_a",
    "stretch_a": "idle_a", "stretch_b": "stretch_a", "dance_a": "happy", "dance_b": "dance_a",
    "wave_a": "idle_a", "wave_b": "wave_a", "catch_a": "idle_a", "catch_b": "catch_a",
    "carried": "surprised",
}


def pixmap_to_photo(root: tk.Misc, pix: Pixmap, scale: int) -> tk.PhotoImage:
    """Build a PhotoImage from a pixmap at 1x (with real transparency), then zoom it."""
    h, w = len(pix), len(pix[0])
    img = tk.PhotoImage(master=root, width=w, height=h)
    img.put(" ".join("{" + " ".join(c or "#000000" for c in row) + "}" for row in pix))
    for y, row in enumerate(pix):
        for x, c in enumerate(row):
            if c is None:
                img.transparency_set(x, y, True)
    return img.zoom(scale, scale) if scale > 1 else img


class SpriteBank:
    """Holds frame pixmaps and renders (and caches) PhotoImages for the current loadout."""

    def __init__(self, root: tk.Misc, pixmaps: dict[str, Pixmap], anchors: dict[str, Anchors],
                 effects: dict[str, tk.PhotoImage], frame_size: tuple[int, int], scale: int,
                 source: str, roles: Optional[dict] = None) -> None:
        self._root = root
        self._pixmaps = pixmaps
        self._anchors = anchors
        self._effects = effects
        self.frame_size = frame_size    # source pixels per frame
        self.scale = scale
        self.source = source            # "placeholder" or the sheet path (for logging)
        self._roles = roles or CANONICAL_ROLES
        self._k = max(1, frame_size[0] // config.SPRITE_PX)   # overlay art is authored at 32px
        self._loadout = Loadout()
        self._photos: dict[tuple, tk.PhotoImage] = {}

    @property
    def display_size(self) -> tuple[int, int]:
        return self.frame_size[0] * self.scale, self.frame_size[1] * self.scale

    @property
    def loadout(self) -> Loadout:
        return self._loadout

    def set_loadout(self, loadout: Loadout) -> bool:
        """Switch wardrobe appearance. Returns True if it actually changed."""
        if loadout.key == self._loadout.key:
            return False
        self._loadout = loadout
        self._photos.clear()
        return True

    def has(self, name: str) -> bool:
        return name in self._pixmaps

    def resolve(self, name: str) -> str:
        """Follow FALLBACKS until a drawn frame is found."""
        seen: set[str] = set()
        while name not in self._pixmaps and name in FALLBACKS and name not in seen:
            seen.add(name)
            name = FALLBACKS[name]
        return name if name in self._pixmaps else "idle_a"

    def render_pixmap(self, name: str, loadout: Optional[Loadout] = None) -> Pixmap:
        name = self.resolve(name)
        anchors = self._anchors.get(name) or self._anchors["idle_a"]
        return accessory_renderer.render_frame(self._pixmaps[name], anchors, loadout or self._loadout,
                                               self._roles, self._k)

    def photo(self, name: str, loadout: Optional[Loadout] = None, scale: Optional[int] = None) -> tk.PhotoImage:
        loadout = loadout or self._loadout
        scale = scale or self.scale
        name = self.resolve(name)
        key = (name, loadout.key, scale)
        img = self._photos.get(key)
        if img is None:
            if len(self._photos) > 600:                   # previews can create many; keep bounded
                self._photos.clear()
            img = self._photos[key] = pixmap_to_photo(self._root, self.render_pixmap(name, loadout), scale)
        return img

    def get(self, name: str) -> tk.PhotoImage:
        """Image for ``name`` wearing the current loadout (falls back along FALLBACKS)."""
        return self.photo(name)

    def effect(self, name: str) -> tk.PhotoImage:
        return self._effects[name]

    # -- construction ----------------------------------------------------------------
    @classmethod
    def load(cls, root: tk.Misc, sprite_dir: Path, metrics: UiMetrics) -> "SpriteBank":
        effects = cls._build_effects(root, metrics)
        manifest = sprite_dir / "pip.json"
        if manifest.exists():
            try:
                return cls._load_sheet(root, manifest, metrics, effects)
            except Exception as exc:  # noqa: BLE001 - any problem -> placeholder
                log.warning("Could not load sprite sheet %s (%s); using placeholder frog", manifest, exc)
        return cls._load_placeholder(root, metrics, effects)

    @staticmethod
    def _build_effects(root: tk.Misc, metrics: UiMetrics) -> dict[str, tk.PhotoImage]:
        scale = max(2, metrics.px(3))
        return {n: pixmap_to_photo(root, p, scale) for n, p in placeholder.build_effects().items()}

    @classmethod
    def _load_placeholder(cls, root, metrics, effects) -> "SpriteBank":
        scale = max(1, round(config.DISPLAY_FROG_PX * metrics.factor / config.SPRITE_PX))
        return cls(root, placeholder.build_frames(), placeholder.build_anchors(), effects,
                   (config.SPRITE_PX, config.SPRITE_PX), scale, "placeholder")

    @classmethod
    def _load_sheet(cls, root, manifest: Path, metrics, effects) -> "SpriteBank":
        from PIL import Image  # Pillow only needed for real sheets

        data = json.loads(manifest.read_text(encoding="utf-8"))
        fw, fh = int(data["frame_width"]), int(data["frame_height"])
        frames_spec = data["frames"]
        sheet = Image.open(manifest.parent / data["image"]).convert("RGBA")
        cols = max(1, sheet.width // fw)
        if isinstance(frames_spec, list):
            frames_spec = {name: [i % cols, i // cols] for i, name in enumerate(frames_spec)}
        if "idle_a" not in frames_spec:
            raise ValueError("sheet must define 'idle_a'")
        scale = int(data.get("display_scale") or max(1, round(config.DISPLAY_FROG_PX * metrics.factor / fw)))

        pixmaps: dict[str, Pixmap] = {}
        for name, (col, row) in frames_spec.items():
            tile = sheet.crop((col * fw, row * fh, (col + 1) * fw, (row + 1) * fh))
            px = tile.load()
            # hard alpha edges: the window uses colour-key transparency
            pixmaps[name] = [[("#%02x%02x%02x" % px[x, y][:3]) if px[x, y][3] >= 128 else None
                              for x in range(fw)] for y in range(fh)]
        k = max(1, fw // config.SPRITE_PX)
        default = placeholder.anchors_for("idle_a")
        anchors = {name: Anchors(**{f: int(v) * k for f, v in vars(default).items()}) for name in pixmaps}
        for name, spec in (data.get("anchors") or {}).items():
            base = vars(anchors.get(name, anchors["idle_a"]))
            anchors[name] = Anchors(**{**base, **{f: int(v) for f, v in spec.items() if f in base}})
        roles = {**CANONICAL_ROLES, **(data.get("palette") or {})}
        return cls(root, pixmaps, anchors, effects, (fw, fh), scale, str(manifest), roles)
