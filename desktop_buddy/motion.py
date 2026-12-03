"""Timed movement of the Pip window (used for hops)."""
from __future__ import annotations

import time
from typing import Callable, Optional, Protocol


class Movable(Protocol):
    x: int
    y: int

    def move_to(self, x: int, y: int) -> None: ...


class Motion:
    """Moves a window from its current spot by (dx, dy) over ``duration`` seconds.

    ``arc`` adds a parabolic bump (px) so a hop looks like a hop. Driven by ``update(now)``
    from the main loop - no threads, no sleeping.
    """

    def __init__(self, window: Movable, clock: Callable[[], float] = time.monotonic) -> None:
        self._window = window
        self._clock = clock
        self._active = False
        self._start = 0.0
        self._duration = 1.0
        self._x0 = self._y0 = 0
        self._dx = self._dy = 0
        self._arc = 0.0
        self._on_done: Optional[Callable[[], None]] = None

    @property
    def active(self) -> bool:
        return self._active

    def start(self, dx: int, dy: int, duration: float, arc: float = 0.0,
              on_done: Optional[Callable[[], None]] = None) -> None:
        self._x0, self._y0 = self._window.x, self._window.y
        self._dx, self._dy = dx, dy
        self._duration = max(duration, 0.01)
        self._arc = arc
        self._on_done = on_done
        self._start = self._clock()
        self._active = True

    def cancel(self) -> None:
        self._active = False
        self._on_done = None

    def update(self, now: float) -> None:
        if not self._active:
            return
        t = min(1.0, (now - self._start) / self._duration)
        x = self._x0 + self._dx * t
        y = self._y0 + self._dy * t - self._arc * 4.0 * t * (1.0 - t)
        self._window.move_to(round(x), round(y))
        if t >= 1.0:
            self._active = False
            callback, self._on_done = self._on_done, None
            if callback:
                callback()
