"""Customisation state: what's unlocked, what's worn, progress stats - plus the rules.

``Profile`` is the single source of truth. The UI and the desktop pet both read from it and
listen for changes; nothing else touches the save files.
"""
from __future__ import annotations

import datetime as dt
import logging
import time
from typing import Callable, Optional

from . import achievements as ach_mod
from .catalog import (BALLS, CATEGORIES, EFFECTS, ITEM_BY_ID, ITEMS, WEARABLE_SLOTS, COLOURS, Item, Loadout)
from .save_manager import SaveManager
from .settings import Settings

log = logging.getLogger(__name__)

SAVE_VERSION = 1
SAVE_INTERVAL_S = 60.0
DEFAULT_COLOUR = "classic"
DEFAULT_BALL = "ball_red"


class Profile:
    def __init__(self, manager: SaveManager, today: Callable[[], dt.date] = dt.date.today,
                 settings: Optional[Settings] = None) -> None:
        self.manager = manager
        self.settings = settings or Settings(manager)
        self._today = today
        self.on_change: list[Callable[[], None]] = []                       # appearance / unlocks changed
        self.on_unlock: list[Callable[[list[Item], list], None]] = []      # (new items, completed achievements)
        self._dirty = False
        self._next_save = time.monotonic() + SAVE_INTERVAL_S
        self._raw: dict = {}
        self._load()

    # ================================================================== load / save
    def _load(self) -> None:
        raw = self.manager.load(self.manager.save_path)
        fresh = raw is None
        self._raw = raw or {}
        raw = self._raw
        stats = raw.get("stats") if isinstance(raw.get("stats"), dict) else {}
        self.stats = {
            "interactions": _nonneg_int(stats.get("interactions")),
            "pets": _nonneg_int(stats.get("pets")),
            "catches": _nonneg_int(stats.get("catches")),      # fetch: times Pip caught the ball
            "seconds": float(max(0.0, _num(stats.get("seconds")))),
            "active_days": sorted({d for d in stats.get("active_days", []) if _is_date(d)}),
        }
        starter = {i.id for i in ITEMS if i.starter}
        saved_unlocked = {i for i in _list(raw.get("unlocked")) if i in ITEM_BY_ID}
        self.unlocked: set[str] = starter | saved_unlocked
        self.completed: set[str] = {a for a in _list(raw.get("completed_achievements")) if a in ach_mod.ACHIEVEMENT_BY_ID}

        cust = raw.get("customisation") if isinstance(raw.get("customisation"), dict) else {}
        self.equipped: dict[str, str] = {}
        for slot, item_id in (cust.get("equipped") or {}).items() if isinstance(cust.get("equipped"), dict) else []:
            item = ITEM_BY_ID.get(item_id)
            if item and item.slot == slot and slot in WEARABLE_SLOTS and item_id in self.unlocked:
                self.equipped[slot] = item_id
        colour = cust.get("colour")
        self.colour = colour if colour in ITEM_BY_ID and ITEM_BY_ID[colour].category == COLOURS \
            and colour in self.unlocked else DEFAULT_COLOUR
        ball = cust.get("ball")
        self.ball_style = ball if ball in ITEM_BY_ID and ITEM_BY_ID[ball].category == BALLS \
            and ball in self.unlocked else DEFAULT_BALL
        self.effects: list[str] = [e for e in _list(cust.get("effects"))
                                   if e in ITEM_BY_ID and ITEM_BY_ID[e].category == EFFECTS and e in self.unlocked]

        today = self._today().isoformat()
        if today not in self.stats["active_days"]:
            self.stats["active_days"].append(today)
            self._dirty = True
        # Grant rewards of anything already completed (covers achievements/rewards added later).
        self._evaluate(announce=False)
        if fresh or self._dirty:
            self.flush()

    def flush(self) -> None:
        """Write everything now."""
        data = dict(self._raw)
        data.update({
            "version": SAVE_VERSION,
            "stats": self.stats,
            "unlocked": sorted(self.unlocked),
            "completed_achievements": sorted(self.completed),
            "customisation": {"equipped": dict(self.equipped), "colour": self.colour, "effects": list(self.effects),
                              "ball": self.ball_style},
        })
        if self.manager.write(self.manager.save_path, data):
            self._raw, self._dirty = data, False
        self._next_save = time.monotonic() + SAVE_INTERVAL_S

    def maybe_save(self, now: float) -> None:
        if self._dirty and now >= self._next_save:
            self.flush()

    def _changed(self, save_now: bool = True) -> None:
        self._dirty = True
        if save_now:
            self.flush()
        for cb in list(self.on_change):
            cb()

    # ================================================================== queries
    def loadout(self) -> Loadout:
        return Loadout(self.colour, tuple(self.equipped.values()))

    def is_unlocked(self, item_id: str) -> bool:
        return item_id in self.unlocked

    def is_equipped(self, item: Item) -> bool:
        if item.category == COLOURS:
            return self.colour == item.id
        if item.category == EFFECTS:
            return item.id in self.effects
        if item.category == BALLS:
            return self.ball_style == item.id
        return self.equipped.get(item.slot) == item.id

    def preview_loadout(self, item: Optional[Item]) -> tuple[Loadout, list[str]]:
        """Loadout + active effects as they'd look with ``item`` tried on (even if locked)."""
        equipped, colour, effects = dict(self.equipped), self.colour, list(self.effects)
        if item is not None:
            if item.category == COLOURS:
                colour = item.id
            elif item.category == EFFECTS:
                if item.id not in effects:
                    effects.append(item.id)
            else:
                equipped[item.slot] = item.id
        return Loadout(colour, tuple(equipped.values())), effects

    def preview_ball(self, item: Optional[Item]) -> str:
        """The ball style as it would be with ``item`` tried on (the equipped ball unless it's a ball)."""
        return item.id if item is not None and item.category == BALLS else self.ball_style

    def count_unlocked(self) -> tuple[int, int]:
        return len(self.unlocked), len(ITEMS)

    # ================================================================== changes
    def equip(self, item_id: str) -> bool:
        item = ITEM_BY_ID.get(item_id)
        if item is None or not self.is_unlocked(item_id):
            return False                                     # locked items can never be worn
        if item.category == COLOURS:
            self.colour = item.id
        elif item.category == EFFECTS:
            if item.id not in self.effects:
                self.effects.append(item.id)
        elif item.category == BALLS:
            self.ball_style = item.id
        else:
            self.equipped[item.slot] = item.id
        self._changed()
        return True

    def unequip(self, item_id: str) -> bool:
        item = ITEM_BY_ID.get(item_id)
        if item is None or not self.is_equipped(item):
            return False
        if item.category == COLOURS:
            if item.id == DEFAULT_COLOUR:
                return False
            self.colour = DEFAULT_COLOUR
        elif item.category == EFFECTS:
            self.effects.remove(item.id)
        elif item.category == BALLS:
            if item.id == DEFAULT_BALL:
                return False
            self.ball_style = DEFAULT_BALL
        else:
            del self.equipped[item.slot]
        self._changed()
        return True

    def reset(self) -> None:
        """Take everything off and restore the default colour and ball. Unlocks are kept."""
        self.equipped.clear()
        self.colour = DEFAULT_COLOUR
        self.ball_style = DEFAULT_BALL
        self.effects.clear()
        self._changed()

    @property
    def effects_enabled(self) -> bool:
        return self.settings.effects_enabled

    def set_effects_enabled(self, enabled: bool) -> None:
        self.settings.set("effects_enabled", enabled)
        self._changed()

    # ================================================================== progress
    def record_interaction(self, pet: bool = False) -> None:
        self.stats["interactions"] += 1
        if pet:
            self.stats["pets"] += 1
        self._dirty = True
        self._evaluate()

    def record_catch(self) -> None:
        """Pip caught the fetch ball (counts toward the fetch achievements)."""
        self.stats["catches"] += 1
        self._dirty = True
        self._evaluate()
        if self._dirty:
            self.flush()                    # catches are rare and count toward unlocks: don't risk losing one

    def add_time(self, seconds: float) -> None:
        self.stats["seconds"] += max(0.0, seconds)
        self._dirty = True

    def check_day(self) -> None:
        today = self._today().isoformat()
        if today not in self.stats["active_days"]:
            self.stats["active_days"].append(today)
            self._dirty = True
            self._evaluate()

    def evaluate(self) -> None:
        self._evaluate()

    def _evaluate(self, announce: bool = True) -> None:
        newly_done = []
        new_items: list[Item] = []
        for ach in ach_mod.ACHIEVEMENTS:
            if ach_mod.is_complete(ach, self.stats):
                if ach.id not in self.completed:
                    self.completed.add(ach.id)
                    newly_done.append(ach)
                    self._dirty = True
                for item_id in ach.rewards:
                    if item_id in ITEM_BY_ID and item_id not in self.unlocked:
                        self.unlocked.add(item_id)
                        new_items.append(ITEM_BY_ID[item_id])
                        self._dirty = True
        if new_items and announce:
            self.flush()
            for cb in list(self.on_unlock):
                cb(new_items, newly_done)
            for cb in list(self.on_change):
                cb()


# -- tolerant parsing helpers (hand-edited or damaged saves must never crash the app) ----
def _list(value) -> list:
    return value if isinstance(value, list) else []


def _num(value) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def _nonneg_int(value) -> int:
    return max(0, int(_num(value)))


def _is_date(value) -> bool:
    try:
        dt.date.fromisoformat(value)
        return True
    except (TypeError, ValueError):
        return False
