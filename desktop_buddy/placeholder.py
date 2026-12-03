"""Temporary procedurally generated frog (and effect icons) used until real art exists.

Frames are 32x32 "pixmaps": lists of rows, each cell either a ``#rrggbb`` string or
``None`` for transparent. This module knows nothing about Tkinter, so it is easy to test
or export to PNG for inspection.

THIS IS NOT FINAL ART. It exists so the animation system has something to display. A real
sprite sheet (see ``sprites.py`` / README) replaces it without code changes.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from . import style

SIZE = 32
Pixmap = list[list["str | None"]]


# --- tiny raster helpers -------------------------------------------------------------
def _blank() -> Pixmap:
    return [[None] * SIZE for _ in range(SIZE)]


def _ellipse(g: Pixmap, cx: float, cy: float, rx: float, ry: float, color: str) -> None:
    for y in range(SIZE):
        for x in range(SIZE):
            dx = (x + 0.5 - cx) / rx
            dy = (y + 0.5 - cy) / ry
            if dx * dx + dy * dy <= 1.0:
                g[y][x] = color


def _plot(g: Pixmap, pts, color: str) -> None:
    for x, y in pts:
        if 0 <= x < SIZE and 0 <= y < SIZE:
            g[y][x] = color


def _rect(g: Pixmap, x0: int, y0: int, x1: int, y1: int, color: str) -> None:
    _plot(g, ((x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)), color)


def _outline(g: Pixmap, color: str) -> Pixmap:
    """Add a one-pixel outline around every opaque pixel."""
    out = [row[:] for row in g]
    h, w = len(g), len(g[0])
    for y in range(h):
        for x in range(w):
            if g[y][x] is None:
                for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                    if 0 <= nx < w and 0 <= ny < h and g[ny][nx] is not None:
                        out[y][x] = color
                        break
    return out


def _shift(g: Pixmap, dx: int) -> Pixmap:
    if dx == 0:
        return g
    out = _blank()
    for y in range(SIZE):
        for x in range(SIZE):
            nx = x + dx
            if 0 <= nx < SIZE:
                out[y][nx] = g[y][x]
    return out


# --- pose description ----------------------------------------------------------------
@dataclass(frozen=True)
class Pose:
    body: tuple[float, float, float, float] = (16.0, 20.0, 11.0, 8.5)  # cx, cy, rx, ry
    eye_y: float = 11.0
    eyes: str = "open"        # open | wide | closed | happy
    look: tuple[int, int] = (0, 0)
    mouth: str = "smile"      # smile | open | o | flat | big
    mouth_y: int = 17
    arms: tuple[str, str] = ("down", "down")   # down | out | up | high
    legs: str = "sit"         # sit | wide | extended
    blush: bool = True
    shift_x: int = 0
    tongue: bool = False


_LEGS = {
    "sit": [(8.5, 28.5, 4.0, 2.0), (23.5, 28.5, 4.0, 2.0)],
    "wide": [(7.0, 28.5, 4.5, 2.0), (25.0, 28.5, 4.5, 2.0)],
    "extended": [(11.0, 26.5, 1.8, 3.5), (21.0, 26.5, 1.8, 3.5)],
}
_ARMS = {  # left arm: (cx, cy, rx, ry); right arm is mirrored
    "down": (5.5, 22.5, 2.0, 3.0),
    "out": (3.8, 21.0, 3.0, 1.8),
    "up": (5.0, 15.5, 2.0, 3.5),
    "high": (3.5, 11.5, 2.0, 3.5),
}
_MOUTHS = {  # (x offset from centre line, y offset) - offsets -4..3 are symmetric about x=16
    "smile": [(-4, 0), (-3, 1), (-2, 1), (-1, 1), (0, 1), (1, 1), (2, 1), (3, 0)],
    "flat": [(-2, 0), (-1, 0), (0, 0), (1, 0)],
    "o": [(-1, 0), (0, 0), (-1, 1), (0, 1)],
}


def _draw_eye(g: Pixmap, ex: int, ey: int, pose: Pose) -> None:
    if pose.eyes in ("open", "wide"):
        _ellipse(g, ex, ey, 3.7 if pose.eyes == "wide" else 3.2, 3.7 if pose.eyes == "wide" else 3.2, style.EYE_WHITE)
        lx, ly = pose.look
        _rect(g, ex - 1 + lx, ey - 1 + ly, ex + lx, ey + ly, style.PUPIL)
    elif pose.eyes == "closed":
        _rect(g, ex - 2, ey, ex + 1, ey, style.PUPIL)
    elif pose.eyes == "happy":  # ^ shape
        _plot(g, [(ex - 2, ey + 1), (ex - 1, ey), (ex, ey), (ex + 1, ey + 1)], style.PUPIL)


def render_frog(pose: Pose) -> Pixmap:
    g = _blank()
    for fx, fy, frx, fry in _LEGS[pose.legs]:
        _ellipse(g, fx, fy, frx, fry, style.BODY)
    cx, cy, rx, ry = pose.body
    _ellipse(g, cx, cy, rx, ry, style.BODY)
    _ellipse(g, 16.0, cy + ry * 0.3, rx * 0.6, ry * 0.62, style.BELLY)
    for side, arm in enumerate(pose.arms):
        ax, ay, arx, ary = _ARMS[arm]
        _ellipse(g, ax if side == 0 else 32 - ax, ay, arx, ary, style.BODY_SHADE)
    # eye bumps, then eyes
    ey = int(round(pose.eye_y))
    for ex in (10, 22):
        _ellipse(g, ex, pose.eye_y, 4.2, 4.0, style.BODY)
    for ex in (10, 22):
        _draw_eye(g, ex, ey, pose)
    # cheeks and mouth
    my = pose.mouth_y
    if pose.blush:
        _plot(g, [(8, my), (9, my), (22, my), (23, my)], style.CHEEK)
    if pose.mouth in _MOUTHS:
        _plot(g, [(16 + dx, my + dy) for dx, dy in _MOUTHS[pose.mouth]], style.MOUTH)
    elif pose.mouth == "open":
        _rect(g, 14, my, 17, my + 1, style.MOUTH)
        _rect(g, 15, my + 1, 16, my + 1, style.TONGUE)
    elif pose.mouth == "big":
        _rect(g, 13, my, 18, my + 3, style.MOUTH)
        _rect(g, 14, my + 3, 17, my + 3, style.TONGUE)
    if pose.tongue:
        _plot(g, [(17, my), (18, my - 1), (19, my - 2), (20, my - 3), (21, my - 4), (22, my - 5), (21, my - 5)], style.TONGUE)
    return _shift(_outline(g, style.OUTLINE), pose.shift_x)


_IDLE = Pose()
POSES: dict[str, Pose] = {
    "idle_a": _IDLE,
    "idle_b": replace(_IDLE, body=(16.0, 19.6, 11.0, 9.0), eye_y=10.0),
    "blink": replace(_IDLE, eyes="closed"),
    "look_left": replace(_IDLE, look=(-1, 0)),
    "look_right": replace(_IDLE, look=(1, 0)),
    "look_up": replace(_IDLE, look=(0, -1)),
    "look_down": replace(_IDLE, look=(0, 1)),
    "smile": replace(_IDLE, eyes="happy"),
    "curious": replace(_IDLE, eyes="wide", mouth="flat", look=(0, -1)),
    "happy": replace(_IDLE, eyes="happy", mouth="open", arms=("up", "up")),
    "surprised": replace(_IDLE, eyes="wide", mouth="o", body=(16.0, 19.5, 10.5, 9.2), eye_y=10.0, arms=("out", "out")),
    "crouch": replace(_IDLE, body=(16.0, 22.5, 12.0, 6.2), eye_y=14.0, mouth="flat", mouth_y=20, legs="wide"),
    "jump": replace(_IDLE, body=(16.0, 16.5, 9.5, 9.5), eye_y=9.0, mouth="o", mouth_y=15, legs="extended"),
    "land": replace(_IDLE, body=(16.0, 23.0, 12.5, 5.8), eye_y=15.0, eyes="closed", mouth="flat", mouth_y=20, legs="wide"),
    "yawn": replace(_IDLE, eyes="closed", mouth="big", mouth_y=16),
    "sleep_a": replace(_IDLE, body=(16.0, 23.0, 11.5, 6.5), eye_y=17.0, eyes="closed", mouth="flat", mouth_y=21, legs="wide"),
    "sleep_b": replace(_IDLE, body=(16.0, 22.7, 11.5, 7.0), eye_y=16.5, eyes="closed", mouth="flat", mouth_y=21, legs="wide"),
    "stretch_a": replace(_IDLE, body=(16.0, 19.5, 10.0, 9.5), eyes="closed", mouth="open", mouth_y=16, arms=("high", "high")),
    "stretch_b": replace(_IDLE, body=(16.0, 22.0, 12.5, 7.2), eye_y=13.0, eyes="happy", mouth_y=19, legs="wide", arms=("out", "out")),
    "dance_a": replace(_IDLE, eyes="happy", arms=("up", "down"), shift_x=-1),
    "dance_b": replace(_IDLE, eyes="happy", arms=("down", "up"), shift_x=1),
    "wave_a": replace(_IDLE, arms=("down", "high")),
    "wave_b": replace(_IDLE, arms=("down", "up")),
    "catch_a": replace(_IDLE, look=(0, -1), mouth="open"),
    "catch_b": replace(_IDLE, look=(0, -1), mouth="open", tongue=True),
    "carried": replace(_IDLE, body=(16.0, 17.5, 10.0, 9.2), eye_y=10.0, eyes="wide", look=(0, 1), mouth="o",
                       mouth_y=16, legs="extended", arms=("out", "out")),
}


def build_frames() -> dict[str, Pixmap]:
    return {name: render_frog(pose) for name, pose in POSES.items()}


@dataclass(frozen=True)
class Anchors:
    """Where the parts of the frog are in one frame, so accessories can follow the animation.

    All values are pixel coordinates in the frame (``cx`` is the vertical centre line: art is
    centred between pixel columns cx-1 and cx).
    """
    cx: int = 16
    head_top: int = 7          # top of the eye bumps
    eye_y: int = 11
    mouth_y: int = 17
    outfit_bottom: int = 26    # last body row an outfit may cover (feet stay green)


def anchors_for(name: str) -> Anchors:
    pose = POSES[name]
    cy, ry = pose.body[1], pose.body[3]
    eye = int(round(pose.eye_y))
    return Anchors(cx=16 + pose.shift_x, head_top=eye - 4, eye_y=eye, mouth_y=pose.mouth_y,
                   outfit_bottom=int(round(cy + ry * 0.8)))


def build_anchors() -> dict[str, Anchors]:
    return {name: anchors_for(name) for name in POSES}


# --- effect icons ---------------------------------------------------------------------
def _from_strings(rows: list[str], legend: dict[str, str]) -> Pixmap:
    return [[legend.get(c) for c in row] for row in rows]


def _pad_outline(pix: Pixmap, color: str) -> Pixmap:
    w = len(pix[0])
    padded = [[None] * (w + 2)] + [[None, *row, None] for row in pix] + [[None] * (w + 2)]
    return _outline(padded, color)


def build_effects() -> dict[str, Pixmap]:
    heart = _from_strings(
        [".rr.rr.", "rwrrrrr", "rrrrrrr", ".rrrrr.", "..rrr..", "...r..."],
        {"r": "#ff6f8f", "w": "#ffd6e0"},
    )
    z = _from_strings(["zzzz", "..z.", ".z..", "zzzz"], {"z": "#8fc0ff"})
    sparkle = _from_strings(
        ["..y..", ".yyy.", "yyyyy", ".yyy.", "..y.."], {"y": "#ffe36b"}
    )
    fly_a = _from_strings(["ww.ww", ".kkk."], {"w": "#dcecff", "k": "#2b2b2b"})
    fly_b = _from_strings([".kkk.", "ww.ww"], {"w": "#dcecff", "k": "#2b2b2b"})
    bubble = _from_strings([".bbb.", "bwbbb", "bbbbb", "bbbbb", ".bbb."], {"b": "#bfe6ff", "w": "#ffffff"})
    return {
        "bubble": _pad_outline(bubble, "#5b9ad0"),
        "heart": _pad_outline(heart, "#b53a5a"),
        "z": _pad_outline(z, "#3d62a8"),
        "sparkle": _pad_outline(sparkle, "#b08a1a"),
        "fly_a": fly_a,
        "fly_b": fly_b,
    }
