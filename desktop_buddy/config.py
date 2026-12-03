"""Tunable constants for Desktop Buddy.

Everything that controls *feel* (timings, distances, probabilities) lives here so it
can be tweaked without touching behaviour code.

Set the environment variable ``DESKTOP_BUDDY_FAST=1`` to shrink every long timer by 5x,
which is handy when testing sleeping / hopping / random behaviours.
"""
from __future__ import annotations

import os
import random
import sys
from dataclasses import dataclass
from pathlib import Path

# Where things live. Running from source, everything is relative to the project folder. In a packaged
# (PyInstaller one-file) exe, the code and bundled assets are unpacked to a temporary folder that is deleted
# on exit, so saves must go next to the .exe instead - and assets are read from the bundle.
FROZEN = bool(getattr(sys, "frozen", False))
APP_DIR = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent.parent
ROOT_DIR = APP_DIR
_BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR)) if FROZEN else APP_DIR
# An "assets" folder next to the exe (your own sprite sheet / accessory PNGs) wins over the bundled one.
ASSETS_DIR = APP_DIR / "assets" if (FROZEN and (APP_DIR / "assets").is_dir()) else _BUNDLE_DIR / "assets"
# save.json / settings.json: personal data, git-ignored and never packaged.
# DESKTOP_BUDDY_DATA_DIR overrides the location (used by the release self-test and handy for testing).
DATA_DIR = Path(os.environ.get("DESKTOP_BUDDY_DATA_DIR") or APP_DIR / "data")

TIME_SCALE = 0.2 if os.environ.get("DESKTOP_BUDDY_FAST") == "1" else 1.0

# --- Rendering -------------------------------------------------------------------
FRAME_MS = 33                 # main loop period (~30 fps)
DISPLAY_FROG_PX = 104         # on-screen size of Pip (logical px, before DPI scaling)
SPRITE_PX = 32                # size of one placeholder frame
REASSERT_TOPMOST_S = 3.0      # re-raise the window now and then so it stays on top

# --- Behaviour timing (seconds, random range; scaled by TIME_SCALE) ----------------
INTERVALS: dict[str, tuple[float, float]] = {
    "blink": (2.5, 6.0),
    "look": (7.0, 15.0),
    "expression": (25.0, 60.0),
    "hop": (20.0, 50.0),
    "action": (35.0, 80.0),       # random behaviours: stretch, dance, wave...
    "chatter": (40.0, 90.0),      # idle speech
    "sleep_check": (20.0, 40.0),
}
FIRST_HOP_S = (6.0, 12.0)
SLEEP_AFTER_IDLE_S = 150.0        # no interaction for this long -> may get sleepy
SLEEP_DURATION_S = (60.0, 150.0)
ZZZ_INTERVAL_S = (2.5, 5.0)

# --- Speech ----------------------------------------------------------------------
AUTO_BUBBLE_GAP_S = (10.0, 22.0)  # quiet time after an automatic bubble
USER_BUBBLE_GAP_S = 2.0           # minimum gap between click-driven bubbles

# --- Cursor awareness (logical px; multiplied by DPI factor) ------------------------
NEAR_RADIUS = 260
FAR_RADIUS = 320                  # hysteresis so Pip doesn't flicker at the boundary
STARTLE_RADIUS = 200
STARTLE_SPEED = 1400              # px/second of cursor speed
CURSOR_POLL_MS = 100
BEHAVIOR_TICK_MS = 200

# --- Hopping ---------------------------------------------------------------------
HOP_DISTANCE = (50, 120)          # horizontal distance (logical px)
HOP_DURATION_S = 0.42
HOP_ARC = 34                      # peak height of the arc (logical px)

# --- Ball game ---------------------------------------------------------------------
CHASE_HOP = 170                   # longest single chase hop (logical px)
CHASE_HOP_S = 0.27                # duration of a full-length chase hop
CATCH_DELAY_S = 0.45              # Pip can't catch a ball the instant it is let go
CHASE_GIVE_UP_S = 25.0            # stop chasing an unreachable ball after this long
PLAY_IDLE_S = 60.0                # nobody threw the ball for this long -> put it away

# --- Misc ------------------------------------------------------------------------
DRAG_THRESHOLD = 5                # px of movement before a click becomes a drag
HIDE_SECONDS = 60
TRANSPARENT_KEY = "#010203"       # colour Windows treats as see-through


def scaled(seconds: float) -> float:
    return seconds * TIME_SCALE


def interval(key: str, rng: random.Random) -> float:
    lo, hi = INTERVALS[key]
    return rng.uniform(lo, hi) * TIME_SCALE


@dataclass(frozen=True)
class UiMetrics:
    """DPI scale factor with a helper for converting logical px to real px."""

    factor: float = 1.0

    def px(self, n: float) -> int:
        return max(1, round(n * self.factor))

    @classmethod
    def from_root(cls, root) -> "UiMetrics":
        try:
            factor = root.winfo_fpixels("1i") / 96.0
        except Exception:  # noqa: BLE001 - any Tk failure -> assume 100%
            factor = 1.0
        return cls(min(max(factor, 1.0), 4.0))
