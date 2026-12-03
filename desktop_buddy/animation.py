"""Data-driven animation system.

A *clip* is a short list of frames (sprite name + duration + vertical bounce). The
``AnimationController`` plays exactly one clip at a time and enforces priorities:

* A new clip may start only if nothing is playing or its priority is *higher* than the
  current clip's - so a blink can never interrupt a hop, and a hop can't interrupt being
  carried. Callers that are deliberately changing state pass ``force=True``.
* When no clip is playing Pip is in the *idle pose*: gentle breathing (alternating
  ``idle_a`` / ``idle_b``) or, if the cursor is near, a look-at-cursor frame.

The controller has no Tkinter dependency: it is driven by ``update(now)`` and reports
frames through a ``render(sprite_name, dy)`` callback, which makes it trivially testable.
Clips refer to sprites by *name only*, so they work with any sprite sheet.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Optional

# Priority levels (higher wins).
P_AMBIENT = 5        # blinks, glances, expression changes
P_RANDOM = 20        # random behaviours, startle
P_SLEEP = 25         # yawn / curl up / sleep
P_HOP = 30
P_REACTION = 50      # being petted
P_WAKE = 60
P_LAND = 80          # landing after a drag
P_CARRIED = 90       # being dragged

BREATH_PERIOD_S = 0.9


@dataclass(frozen=True)
class Frame:
    sprite: str
    ms: int
    dy: int = 0          # vertical offset in *sprite* pixels (negative = up)


@dataclass(frozen=True)
class Clip:
    name: str
    frames: tuple[Frame, ...]
    priority: int
    loop: bool = False

    @property
    def duration_s(self) -> float:
        return sum(f.ms for f in self.frames) / 1000.0


def _f(sprite: str, ms: int, dy: int = 0) -> Frame:
    return Frame(sprite, ms, dy)


def _alternate(a: str, b: str, times: int, ms: int, bounce: int = 0) -> tuple[Frame, ...]:
    out: list[Frame] = []
    for i in range(times):
        out.append(_f(a, ms, -bounce if i % 2 else 0))
        out.append(_f(b, ms, 0 if i % 2 else -bounce))
    return tuple(out)


def _clip(name: str, priority: int, frames, loop: bool = False) -> Clip:
    return Clip(name, tuple(frames), priority, loop)


CLIPS: dict[str, Clip] = {c.name: c for c in [
    # --- ambient (only play while idle) ---
    _clip("blink", P_AMBIENT, [_f("blink", 110)]),
    _clip("look_around_l", P_AMBIENT, [_f("look_left", 900), _f("idle_a", 250), _f("look_right", 900), _f("idle_a", 150)]),
    _clip("look_around_r", P_AMBIENT, [_f("look_right", 900), _f("idle_a", 250), _f("look_left", 900), _f("idle_a", 150)]),
    _clip("smile", P_AMBIENT, [_f("smile", 1700)]),
    _clip("curious", P_AMBIENT, [_f("curious", 1400)]),
    # --- random behaviours ---
    _clip("surprised", P_RANDOM, [_f("surprised", 1000, -1), _f("surprised", 300)]),
    _clip("stretch", P_RANDOM, [_f("crouch", 250), _f("stretch_a", 700, -1), _f("stretch_b", 800), _f("stretch_a", 500, -1), _f("idle_a", 200)]),
    _clip("dance", P_RANDOM, [*_alternate("dance_a", "dance_b", 6, 210, bounce=1), _f("idle_a", 150)]),
    _clip("wave", P_RANDOM, [_f("wave_a", 180), *_alternate("wave_b", "wave_a", 4, 190), _f("smile", 500)]),
    _clip("catch_fly", P_RANDOM, [_f("look_up", 500), _f("catch_a", 300), _f("look_up", 350), _f("catch_a", 250),
                                  _f("catch_b", 170), _f("catch_a", 300), _f("smile", 900)]),
    _clip("nom", P_REACTION, [_f("catch_a", 220), _f("catch_b", 170), _f("catch_a", 220), _f("smile", 300),
                              _f("happy", 280, -2), _f("happy", 280), _f("smile", 400)]),
    # --- sleeping ---
    _clip("yawn", P_SLEEP, [_f("idle_a", 200), _f("yawn", 1500), _f("blink", 300)]),
    _clip("curl", P_SLEEP, [_f("crouch", 400), _f("sleep_a", 600)]),
    _clip("sleep", P_SLEEP, [_f("sleep_a", 1100), _f("sleep_b", 1100)], loop=True),
    # --- hopping ---
    _clip("hop_crouch", P_HOP, [_f("crouch", 280)]),
    _clip("hop_air", P_HOP, [_f("jump", 1000)], loop=True),
    _clip("hop_land", P_HOP, [_f("land", 170), _f("crouch", 100), _f("idle_a", 60)]),
    # --- reactions ---
    _clip("happy", P_REACTION, [_f("happy", 230, -2), _f("happy", 230), _f("happy", 230, -2), _f("happy", 230), _f("smile", 300)]),
    _clip("wake", P_WAKE, [_f("surprised", 700, -2), _f("surprised", 250)]),
    _clip("carried", P_CARRIED, [_f("carried", 260), _f("carried", 260, 1)], loop=True),
    # --- ball game ---
    _clip("chase_crouch", P_HOP, [_f("crouch", 130)]),
    _clip("chase_land", P_HOP, [_f("land", 80)]),
    _clip("chase_wait", P_HOP, [_f("crouch", 120)]),
    _clip("catch_ball", P_REACTION, [_f("happy", 230, -3), _f("happy", 230), _f("happy", 230, -3), _f("smile", 350)]),
    _clip("land", P_LAND, [_f("land", 220), _f("crouch", 120), _f("idle_a", 80)]),
]}


class AnimationController:
    """Plays one clip at a time; falls back to the breathing / gaze idle pose."""

    def __init__(self, render: Callable[[str, int], None],
                 clips: Optional[dict[str, Clip]] = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._render = render
        self._clips = clips or CLIPS
        self._clock = clock
        self._clip: Optional[Clip] = None
        self._index = 0
        self._frame_end = 0.0
        self._on_finish: Optional[Callable[[], None]] = None
        self._gaze: Optional[str] = None
        self._last: Optional[tuple[str, int]] = None

    # -- state queries ------------------------------------------------------------
    @property
    def current(self) -> Optional[str]:
        return self._clip.name if self._clip else None

    @property
    def is_idle(self) -> bool:
        """True when no clip is playing (idle pose showing)."""
        return self._clip is None

    @property
    def is_ambient_or_idle(self) -> bool:
        """True when idle or only an interruptible ambient clip (blink etc.) is playing."""
        return self._clip is None or self._clip.priority <= P_AMBIENT

    def clip_duration(self, name: str) -> float:
        return self._clips[name].duration_s

    # -- control --------------------------------------------------------------------
    def play(self, name: str, *, on_finish: Optional[Callable[[], None]] = None, force: bool = False) -> bool:
        """Start ``name``. Returns False (and does nothing) if blocked by priority.

        ``on_finish`` runs once when the clip ends *naturally*. If the clip is replaced
        first, the callback is dropped, so stale chains can never fire.
        """
        clip = self._clips[name]
        if self._clip is not None and not force and clip.priority <= self._clip.priority:
            return False
        self._clip = clip
        self._index = 0
        self._frame_end = self._clock() + clip.frames[0].ms / 1000.0
        self._on_finish = on_finish
        self._emit(self._clock())
        return True

    def stop(self) -> None:
        """Abandon the current clip (its on_finish is dropped) and return to idle."""
        self._clip = None
        self._on_finish = None
        self._emit(self._clock())

    def set_gaze(self, sprite: Optional[str]) -> None:
        """Idle pose looks toward the cursor using ``sprite`` (e.g. 'look_left'), or None."""
        self._gaze = sprite

    # -- per-tick ------------------------------------------------------------------
    def update(self, now: float) -> None:
        while self._clip is not None and now >= self._frame_end:
            self._index += 1
            if self._index >= len(self._clip.frames):
                if self._clip.loop:
                    self._index = 0
                else:
                    callback = self._on_finish
                    self._clip = None
                    self._on_finish = None
                    self._emit(now)
                    if callback:
                        callback()   # may start the next clip
                    break
            self._frame_end += self._clip.frames[self._index].ms / 1000.0
        self._emit(now)

    def _emit(self, now: float) -> None:
        if self._clip is not None:
            frame = self._clip.frames[self._index]
            state = (frame.sprite, frame.dy)
        elif self._gaze:
            state = (self._gaze, 0)
        else:
            state = ("idle_b" if int(now / BREATH_PERIOD_S) % 2 else "idle_a", 0)
        if state != self._last:
            self._last = state
            self._render(*state)
