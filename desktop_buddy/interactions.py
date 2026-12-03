"""Mouse interactions: click = pet, drag = carry, right-click = menu."""
from __future__ import annotations

from typing import Callable

from . import config
from .behavior import PipBehavior
from .config import UiMetrics
from .window import PetWindow


class InteractionHandler:
    """Binds mouse events on Pip's canvas.

    The press/move/release logic separates *click* from *drag* with a small movement
    threshold, so dragging never also pets Pip.
    """

    def __init__(self, window: PetWindow, behavior: PipBehavior, metrics: UiMetrics,
                 on_right_click: Callable[[int, int], None]) -> None:
        self._window = window
        self._behavior = behavior
        self._on_right_click = on_right_click
        self._threshold = metrics.px(config.DRAG_THRESHOLD)
        self._press_root = (0, 0)
        self._origin = (0, 0)
        self._dragging = False
        self._pressed = False
        c = window.canvas
        c.bind("<ButtonPress-1>", self._press)
        c.bind("<B1-Motion>", self._motion)
        c.bind("<ButtonRelease-1>", self._release)
        c.bind("<ButtonPress-3>", lambda e: on_right_click(e.x_root, e.y_root))

    def _press(self, event) -> None:
        self._pressed = True
        self._dragging = False
        self._press_root = (event.x_root, event.y_root)
        self._origin = (self._window.x, self._window.y)

    def _motion(self, event) -> None:
        if not self._pressed:
            return
        dx = event.x_root - self._press_root[0]
        dy = event.y_root - self._press_root[1]
        if not self._dragging:
            if max(abs(dx), abs(dy)) < self._threshold:
                return
            self._dragging = True
            self._behavior.on_drag_start()
        self._window.move_to(self._origin[0] + dx, self._origin[1] + dy)

    def _release(self, event) -> None:
        if not self._pressed:
            return
        self._pressed = False
        if self._dragging:
            self._dragging = False
            self._window.keep_on_screen()
            self._behavior.on_drag_end()
        else:
            self._behavior.on_pet()
