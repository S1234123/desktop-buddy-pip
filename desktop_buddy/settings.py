"""User settings (persisted to ``data/settings.json``).

Slider settings are small integer *levels* (an index into a label list) rather than raw
numbers, so the UI stays simple and values can't be set to anything silly. To add a setting:
add a default + validation here, a row in ``settings_window.SPECS``, and use it where needed.
"""
from __future__ import annotations

import logging
from typing import Callable, Optional

from .save_manager import SaveManager

log = logging.getLogger(__name__)

# key -> (default, kind, max level). kind is "level" (0..max) or "bool".
SCHEMA: dict[str, tuple] = {
    "effects_enabled": (True, "bool", None),     # master switch for wardrobe effects
    "hop_rate": (2, "level", 4),                 # Never / Rare / Normal / Often / Constant
    "activity": (1, "level", 2),                 # Calm / Normal / Lively (stretching, dancing...)
    "chatter": (2, "level", 3),                  # Silent / Quiet / Normal / Chatty
    "sleep_enabled": (True, "bool", None),       # may yawn and fall asleep when idle
    "cursor_awareness": (True, "bool", None),    # looks at / reacts to the cursor
    "always_on_top": (True, "bool", None),       # stay above other windows
}
# Level -> how much more often it happens (0 = never).
HOP_MULT = (0.0, 0.4, 1.0, 2.5, 5.0)
ACTIVITY_MULT = (0.4, 1.0, 2.5)
CHATTER_MULT = (0.0, 0.4, 1.0, 2.5)


class Settings:
    def __init__(self, manager: Optional[SaveManager] = None) -> None:
        self._manager = manager
        self._listeners: list[Callable[[str], None]] = []
        raw = (manager.load(manager.settings_path) if manager else None) or {}
        self._raw = raw
        self._values = {k: self._valid(k, raw.get(k, spec[0])) for k, spec in SCHEMA.items()}
        if manager and not manager.settings_path.exists():
            self._save()

    # -- values ------------------------------------------------------------------------
    @staticmethod
    def _valid(key: str, value):
        default, kind, top = SCHEMA[key]
        if kind == "bool":
            return value if isinstance(value, bool) else default
        if isinstance(value, bool) or not isinstance(value, int):
            return default
        return min(max(value, 0), top)

    def get(self, key: str):
        return self._values[key]

    def set(self, key: str, value) -> None:
        value = self._valid(key, value)
        if value == self._values[key]:
            return
        self._values[key] = value
        self._save()
        for cb in list(self._listeners):
            cb(key)

    def reset_behaviour(self) -> None:
        """Restore every setting except the wardrobe's effects switch to its default."""
        for key, (default, _, _) in SCHEMA.items():
            if key != "effects_enabled":
                self.set(key, default)

    def add_listener(self, cb: Callable[[str], None]) -> None:
        self._listeners.append(cb)

    def remove_listener(self, cb: Callable[[str], None]) -> None:
        if cb in self._listeners:
            self._listeners.remove(cb)

    def _save(self) -> None:
        if self._manager:
            data = dict(self._raw)                    # keep unknown keys from newer versions
            data.update(self._values)
            if self._manager.write(self._manager.settings_path, data):
                self._raw = data

    # -- convenient derived values --------------------------------------------------------
    @property
    def effects_enabled(self) -> bool: return self._values["effects_enabled"]
    @property
    def sleep_enabled(self) -> bool: return self._values["sleep_enabled"]
    @property
    def cursor_awareness(self) -> bool: return self._values["cursor_awareness"]
    @property
    def always_on_top(self) -> bool: return self._values["always_on_top"]
    @property
    def hop_mult(self) -> float: return HOP_MULT[self._values["hop_rate"]]
    @property
    def activity_mult(self) -> float: return ACTIVITY_MULT[self._values["activity"]]
    @property
    def chatter_mult(self) -> float: return CHATTER_MULT[self._values["chatter"]]
