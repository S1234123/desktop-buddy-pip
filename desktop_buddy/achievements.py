"""Achievements: real unlock conditions evaluated against tracked stats.

To add one, append an ``Achievement`` below. ``stat`` names a value from ``stat_value``;
``rewards`` lists item ids (see catalog.py). Rewards for already-completed achievements are
re-granted on load, so adding rewards later reaches existing players too.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Achievement:
    id: str
    name: str
    description: str
    stat: str                  # "interactions" | "pets" | "catches" | "hours" | "days"
    target: float
    rewards: tuple[str, ...]


ACHIEVEMENTS: tuple[Achievement, ...] = (
    Achievement("first_hello", "First Interaction", "Interact with Pip for the first time", "interactions", 1, ("bow",)),
    Achievement("pet_10", "Friendly Fingers", "Pet Pip 10 times", "pets", 10, ("beanie",)),
    Achievement("pet_25", "Bubble Buddy", "Pet Pip 25 times", "pets", 25, ("bubbles",)),
    Achievement("hour_1", "1 Hour Together", "Spend 1 hour with Pip", "hours", 1, ("headphones",)),
    Achievement("hour_3", "3 Hours Together", "Spend 3 hours with Pip", "hours", 3, ("glasses", "sunset")),
    Achievement("day_3", "Regular Visitor", "Visit Pip on 3 different days", "days", 3, ("partyhat",)),
    Achievement("hour_5", "5 Hours Together", "Spend 5 hours with Pip", "hours", 5, ("winter",)),
    Achievement("pet_50", "Sparkly Friends", "Pet Pip 50 times", "pets", 50, ("sparkles",)),
    Achievement("hour_10", "10 Hours Together", "Spend 10 hours with Pip", "hours", 10, ("hoodie",)),
    Achievement("pet_100", "100 Pet Interactions", "Pet Pip 100 times", "pets", 100, ("crown",)),
    Achievement("day_7", "7 Days Together", "Visit Pip on 7 different days", "days", 7, ("twilight",)),
    Achievement("day_30", "30 Days Together", "Visit Pip on 30 different days", "days", 30, ("wizard",)),
    Achievement("fetch_1", "First Fetch", "Let Pip catch the ball once", "catches", 1, ("ball_tennis",)),
    Achievement("fetch_10", "Fetch Fan", "Play fetch: 10 catches", "catches", 10, ("ball_beach",)),
    Achievement("fetch_25", "Fetch Pro", "Play fetch: 25 catches", "catches", 25, ("ball_soccer",)),
    Achievement("fetch_50", "Fetch Champion", "Play fetch: 50 catches", "catches", 50, ("ball_basket",)),
    Achievement("fetch_100", "Fetch Legend", "Play fetch: 100 catches", "catches", 100, ("ball_golden",)),
)
ACHIEVEMENT_BY_ID = {a.id: a for a in ACHIEVEMENTS}

_UNITS = {"interactions": "", "pets": "", "catches": " catches", "hours": " hours", "days": " days"}


def stat_value(stats: dict, stat: str) -> float:
    if stat == "hours":
        return float(stats.get("seconds", 0.0)) / 3600.0
    if stat == "days":
        return float(len(stats.get("active_days", [])))
    return float(stats.get(stat, 0))


def is_complete(ach: Achievement, stats: dict) -> bool:
    return stat_value(stats, ach.stat) >= ach.target


def progress_text(ach: Achievement, stats: dict) -> str:
    cur = min(stat_value(stats, ach.stat), ach.target)
    shown = f"{cur:.1f}" if ach.stat == "hours" and cur < ach.target else f"{int(cur)}"
    return f"{shown} / {int(ach.target)}{_UNITS.get(ach.stat, '')}"


def progress_fraction(ach: Achievement, stats: dict) -> float:
    return max(0.0, min(1.0, stat_value(stats, ach.stat) / ach.target))


def achievement_for_item(item_id: str):
    for ach in ACHIEVEMENTS:
        if item_id in ach.rewards:
            return ach
    return None
