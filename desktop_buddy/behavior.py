"""Pip's personality: a small state machine deciding *what* Pip does and *when*.

States
------
IDLE      nothing special; ambient blinking / glancing / breathing happen here, and this is
          the only state in which new autonomous behaviour may begin.
HOPPING   crouch -> airborne (window moves along an arc) -> landing.
ACTION    a one-shot behaviour is playing (random behaviour, reaction, yawning, waking...).
SLEEPING  curled up asleep until the timer runs out or the user interacts.
DRAGGED   the user is carrying Pip.

The behaviour object never draws; it asks the ``AnimationController`` to play clips, the
``Motion`` to move the window, and ``SpeechManager`` / ``EffectsLayer`` for bubbles and
particles. Because the animation controller only ever plays one clip at a time, behaviours
cannot overlap.
"""
from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass
from enum import Enum, auto
from typing import Callable, Optional

from . import config
from .animation import AnimationController
from .config import UiMetrics, interval, scaled
from .effects import EffectsLayer
from .motion import Motion
from .settings import Settings
from .speech import SpeechManager
from .window import PetWindow


class State(Enum):
    IDLE = auto()
    HOPPING = auto()
    ACTION = auto()
    SLEEPING = auto()
    DRAGGED = auto()
    CHASING = auto()          # hopping after a thrown ball


@dataclass(frozen=True)
class RandomAction:
    name: str
    weight: float
    clip: str
    context: str       # dialogue context
    chance: float      # probability of speaking


RANDOM_ACTIONS = (
    RandomAction("stretch", 2, "stretch", "stretch", 0.5),
    RandomAction("surprised", 1, "surprised", "surprise", 0.8),
    RandomAction("dance", 2, "dance", "dance", 0.7),
    RandomAction("catch_fly", 2, "catch_fly", "fly", 0.9),
    RandomAction("wave", 2, "wave", "wave", 0.8),
    RandomAction("yawn", 1, "yawn", "sleepy", 0.8),
)


class PipBehavior:
    def __init__(self, anim: AnimationController, motion: Motion, speech: SpeechManager,
                 effects: EffectsLayer, window: PetWindow, metrics: UiMetrics,
                 rng: Optional[random.Random] = None,
                 clock: Callable[[], float] = time.monotonic,
                 settings: Optional[Settings] = None) -> None:
        self.settings = settings or Settings()          # in-memory defaults if none supplied
        self.anim, self.motion, self.speech = anim, motion, speech
        self.effects, self.window, self.metrics = effects, window, metrics
        self.rng = rng or random.Random()
        self.clock = clock

        now = clock()
        self.state = State.IDLE
        self.last_interaction = now
        self._deadline = {k: now + self._ivl(k) for k in config.INTERVALS}
        self._deadline["hop"] = now + self._ivl_first_hop()
        self._hop_target: tuple[int, int] = (0, 0)
        self._sleep_until = 0.0
        self._next_zzz = 0.0
        self._near = False
        self._last_notice = -1e9
        self._last_startle = -1e9
        self._greeted = False
        self.ball = None                    # set by the app when the ball game exists
        self._chase_started = 0.0
        self._next_nudge = 0.0
        # Optional hook: called with pet=True/False for each user interaction (achievement stats).
        self.on_interaction: Optional[Callable[[bool], None]] = None
        # Optional hook: called each time Pip catches the fetch ball (fetch achievements).
        self.on_fetch: Optional[Callable[[], None]] = None

    # ====================================================================== settings
    def _mult(self, key: str) -> float:
        s = self.settings
        return {"hop": s.hop_mult, "action": s.activity_mult, "chatter": s.chatter_mult}.get(key, 1.0)

    def _ivl(self, key: str) -> float:
        """A random delay for ``key``, shortened/lengthened by the user's settings (inf = never)."""
        m = self._mult(key)
        return interval(key, self.rng) / m if m > 0 else math.inf

    def _ivl_first_hop(self) -> float:
        m = self.settings.hop_mult
        return self.rng.uniform(*config.FIRST_HOP_S) * config.TIME_SCALE / m if m > 0 else math.inf

    def apply_settings(self) -> None:
        """Settings changed: re-roll the affected timers so the change is felt straight away."""
        now = self.clock()
        self._deadline["hop"] = now + self._ivl_first_hop()
        self._deadline["action"] = now + self._ivl("action")
        self._deadline["chatter"] = now + self._ivl("chatter")
        if not self.settings.cursor_awareness:
            self._near = False
            self.anim.set_gaze(None)

    # ====================================================================== scheduling
    def update(self, now: float) -> None:
        """Called every ~200 ms. Starts at most one new autonomous behaviour."""
        if self.state is State.SLEEPING:
            self._update_sleeping(now)
            return
        if self.state is not State.IDLE or not self.anim.is_ambient_or_idle:
            return
        d = self._deadline
        if self._maybe_chase() or self._ball_nudge(now):
            return
        if not self._greeted:
            self._greeted = True
            if self.settings.chatter_mult > 0:
                self.speech.say_for("greet", user=True)
        if self._wants_sleep(now):
            self._begin_sleep_sequence()
        elif now >= d["hop"]:
            self._start_hop(now)
        elif now >= d["action"]:
            self._random_action(now)
        elif now >= d["expression"]:
            d["expression"] = now + interval("expression", self.rng)
            self.anim.play(self.rng.choice(("smile", "curious")))
        elif now >= d["look"]:
            d["look"] = now + interval("look", self.rng)
            if not self._near:
                self.anim.play(self.rng.choice(("look_around_l", "look_around_r")))
        elif now >= d["blink"]:
            double = self.rng.random() < 0.25
            d["blink"] = now + (0.3 if double else interval("blink", self.rng))
            self.anim.play("blink")
        elif now >= d["chatter"]:
            d["chatter"] = now + self._ivl("chatter")
            self.speech.say_for("idle")

    def _to_idle(self) -> None:
        self.state = State.IDLE
        self._maybe_chase()                 # a ball may have been thrown while Pip was busy

    # ========================================================================= hopping
    def _start_hop(self, now: float) -> None:
        self._deadline["hop"] = now + self._ivl("hop")
        target = self._pick_hop_target()
        if target is None:
            return
        self._hop_target = target
        self.state = State.HOPPING
        self.anim.play("hop_crouch", force=True, on_finish=self._hop_launch)

    def _pick_hop_target(self) -> Optional[tuple[int, int]]:
        _, work = self.window.areas()
        l, t, r, b = self.window.frog_rect()
        direction = self.rng.choice((-1, 1))
        dist = self.metrics.px(self.rng.randint(*config.HOP_DISTANCE))
        margin = self.metrics.px(30)
        if l - dist < work[0] + margin:
            direction = 1
        elif r + dist > work[2] - margin:
            direction = -1
        dy = self.metrics.px(self.rng.randint(-20, 20))
        x, y = self.window.clamp_origin(self.window.x + direction * dist, self.window.y + dy, work)
        if abs(x - self.window.x) < self.metrics.px(15) and abs(y - self.window.y) < self.metrics.px(15):
            return None
        return x, y

    def _hop_launch(self) -> None:
        self.anim.play("hop_air", force=True)
        tx, ty = self._hop_target
        self.motion.start(tx - self.window.x, ty - self.window.y, config.HOP_DURATION_S,
                          arc=self.metrics.px(config.HOP_ARC), on_done=self._hop_land)
        self.speech.say_for("hop", chance=0.2)

    def _hop_land(self) -> None:
        self.anim.play("hop_land", force=True, on_finish=self._after_hop)

    def _after_hop(self) -> None:
        self.state = State.IDLE
        if self.settings.hop_mult > 0 and self.rng.random() < 0.25:   # sometimes hop twice
            self._deadline["hop"] = self.clock() + 0.3
        self.speech.say_for("hop_land", chance=0.15)

    # =================================================================== random behaviour
    def _random_action(self, now: float) -> None:
        self._deadline["action"] = now + self._ivl("action")
        action = self.rng.choices(RANDOM_ACTIONS, weights=[a.weight for a in RANDOM_ACTIONS])[0]
        if action.name == "yawn":
            self.state = State.ACTION
            self.speech.say_for(action.context, chance=action.chance)
            self.anim.play("yawn", force=True, on_finish=self._after_yawn)
            return
        self.state = State.ACTION
        self.anim.play(action.clip, force=True, on_finish=self._to_idle)
        if action.name == "catch_fly":
            self._spawn_fly()
        self.speech.say_for(action.context, chance=action.chance)

    def _after_yawn(self) -> None:
        sleepy = self.clock() - self.last_interaction > scaled(config.SLEEP_AFTER_IDLE_S) * 0.6
        if sleepy and self.settings.sleep_enabled and self.rng.random() < 0.5:
            self.anim.play("curl", force=True, on_finish=self._fall_asleep)
        else:
            self.state = State.IDLE

    def _spawn_fly(self) -> None:
        cx, cy = self.window.head_canvas_pos()
        radius = self.window.layout.sprite_w * 0.38
        phase = self.rng.random() * math.tau

        def orbit(age: float) -> tuple[float, float]:
            a = phase + age * 4.5
            return cx + radius * math.cos(a), cy - radius * 0.2 + radius * 0.45 * math.sin(a * 1.3)

        self.effects.spawn("fly_a", cx, cy, path=orbit, life=1.35, kind="fly")

    # ========================================================================== sleeping
    def _wants_sleep(self, now: float) -> bool:
        if not self.settings.sleep_enabled or (self.ball is not None and self.ball.active):
            return False
        if now < self._deadline["sleep_check"]:
            return False
        self._deadline["sleep_check"] = now + interval("sleep_check", self.rng)
        idle_for = now - self.last_interaction
        return idle_for > scaled(config.SLEEP_AFTER_IDLE_S) and self.rng.random() < 0.6

    def _begin_sleep_sequence(self) -> None:
        self.state = State.ACTION
        self.speech.say_for("sleepy", chance=0.8)
        self.anim.play("yawn", force=True,
                       on_finish=lambda: self.anim.play("curl", force=True, on_finish=self._fall_asleep))

    def _fall_asleep(self) -> None:
        now = self.clock()
        self.state = State.SLEEPING
        self._sleep_until = now + self.rng.uniform(*config.SLEEP_DURATION_S) * config.TIME_SCALE
        self._next_zzz = now + 1.0
        self.anim.set_gaze(None)
        self.anim.play("sleep", force=True)

    def _update_sleeping(self, now: float) -> None:
        if now >= self._next_zzz:
            self._next_zzz = now + self.rng.uniform(*config.ZZZ_INTERVAL_S) * config.TIME_SCALE
            cx, cy = self.window.head_canvas_pos()
            self.effects.spawn("z", cx + self.window.layout.sprite_w * 0.3, cy + self.window.layout.sprite_h * 0.1,
                               vx=14, vy=-18, life=2.4)
            if self.rng.random() < 0.15:
                self.speech.say_for("sleeping")
        if now >= self._sleep_until:
            self._wake_naturally()

    def _wake_naturally(self) -> None:
        self.state = State.ACTION
        self.speech.say_for("morning", user=True)
        self.anim.play("stretch", force=True, on_finish=self._to_idle)

    def _is_asleep_or_dozing(self) -> bool:
        return self.state is State.SLEEPING or self.anim.current in ("yawn", "curl") and self.state is State.ACTION

    def _cancel_sleep(self) -> None:
        self.effects.clear("z")

    # ================================================================ cursor awareness
    def on_cursor(self, now: float, dist: float, rel_x: float, rel_y: float, speed: float) -> None:
        """Called ~10x/s with the cursor's distance and offset from Pip's centre (px)."""
        if not self.settings.cursor_awareness:
            self._near = False
            self.anim.set_gaze(None)
            return
        near_r, far_r = self.metrics.px(config.NEAR_RADIUS), self.metrics.px(config.FAR_RADIUS)
        was_near = self._near
        self._near = dist < (far_r if was_near else near_r)
        if self.state is not State.IDLE:
            self.anim.set_gaze(None)
            return
        if self._near and dist > self.window.layout.sprite_w * 0.35:
            if abs(rel_x) >= abs(rel_y) * 0.7:
                self.anim.set_gaze("look_left" if rel_x < 0 else "look_right")
            else:
                self.anim.set_gaze("look_up" if rel_y < 0 else "look_down")
        else:
            self.anim.set_gaze(None)
        # Occasional reactions - Pip only *looks and comments*, it never chases the cursor.
        if self._near and not was_near and now - self._last_notice > scaled(25) and self.rng.random() < 0.5:
            self._last_notice = now
            self.anim.play("curious")
            self.speech.say_for("cursor", chance=0.6)
        elif (self._near and dist < self.metrics.px(config.STARTLE_RADIUS)
              and speed > self.metrics.px(config.STARTLE_SPEED)
              and now - self._last_startle > scaled(18) and self.rng.random() < 0.4):
            self._last_startle = now
            self.anim.play("surprised")
            self.speech.say_for("cursor_fast", chance=0.7)

    # ================================================================ user interaction
    def _touch(self, count: Optional[bool] = None) -> None:
        """Mark the user as active. ``count`` (pet or not) also records a stats interaction."""
        self.last_interaction = self.clock()
        if count is not None and self.on_interaction:
            self.on_interaction(count)

    def _head_xy(self) -> tuple[float, float]:
        return self.window.head_canvas_pos()

    def _spawn_hearts(self, count: int = 1) -> None:
        cx, cy = self._head_xy()
        spread = self.window.layout.sprite_w * 0.25
        for _ in range(count):
            self.effects.spawn("heart", cx + self.rng.uniform(-spread, spread), cy,
                               vx=self.rng.uniform(-8, 8), vy=-28, life=1.0)

    def on_pet(self) -> None:
        """Left click (without dragging)."""
        self._touch(count=True)
        if self.state is State.DRAGGED:
            return
        if self._is_asleep_or_dozing():
            self._wake_from_interaction()
            return
        if self.rng.random() < 0.7:
            self._spawn_hearts()
        if self.state is State.HOPPING:
            return                                         # stay airborne; hearts only
        self._cancel_fly()
        self.state = State.ACTION
        self.anim.play("happy", force=True, on_finish=self._to_idle)
        self.speech.say_for("pet", chance=0.4, user=True)

    def _wake_from_interaction(self) -> None:
        self._cancel_sleep()
        self.state = State.ACTION
        self.anim.play("wake", force=True, on_finish=self._to_idle)
        self.speech.say_for("wake", user=True)

    def _cancel_fly(self) -> None:
        self.effects.clear("fly")

    def on_drag_start(self) -> None:
        self._touch(count=False)
        self._cancel_sleep()
        self._cancel_fly()
        self.motion.cancel()
        self.state = State.DRAGGED
        self.anim.set_gaze(None)
        self.anim.play("carried", force=True)
        self.speech.say_for("drag", chance=0.6, user=True)

    def on_drag_end(self) -> None:
        self._touch()
        self.state = State.ACTION
        self.anim.play("land", force=True, on_finish=self._to_idle)
        self.speech.say_for("drop", chance=0.5, user=True)

    # -- menu actions -------------------------------------------------------------
    def _begin_menu_action(self, pet: bool = False) -> bool:
        """Common prologue; returns False if the action should be ignored (being dragged)."""
        self._touch(count=pet)
        if self.state is State.DRAGGED:
            return False
        self._cancel_sleep()
        self._cancel_fly()
        self.motion.cancel()
        self.state = State.ACTION
        return True

    def on_feed(self) -> None:
        if self._begin_menu_action():
            self.anim.play("nom", force=True, on_finish=self._to_idle)
            self.speech.say_for("feed", user=True)

    def on_talk(self) -> None:
        if self._begin_menu_action():
            self.anim.play("wave", force=True, on_finish=self._to_idle)
            self.speech.say_for("talk", user=True)

    def on_play(self) -> None:
        """Play menu item: the ball has just come out - Pip is excited and waits for a throw."""
        if self._begin_menu_action():
            self._next_nudge = self.clock() + 14 * config.TIME_SCALE
            self.anim.play("wave", force=True, on_finish=self._to_idle)
            self.speech.say_for("play_start", user=True)

    def on_menu_pet(self) -> None:
        if self._begin_menu_action(pet=True):
            self._spawn_hearts(2)
            self.anim.play("happy", force=True, on_finish=self._to_idle)
            self.speech.say_for("pet", user=True)

    def on_returned(self) -> None:
        """Pip reappeared after the Hide menu item."""
        self._touch()
        self.state = State.ACTION
        self.anim.play("wave", force=True, on_finish=self._to_idle)
        self.speech.say_for("peek", user=True)

    # ================================================================== ball game (fetch)
    def on_ball_grab(self) -> None:
        """The user picked the ball up: stop chasing and watch it."""
        self._touch(count=False)
        if self.state is State.CHASING:
            self.motion.cancel()
            self.state = State.IDLE
            self.anim.stop()

    def on_ball_released(self, speed: float) -> None:
        """The ball was thrown (or just dropped): go and get it."""
        self._touch(count=False)
        if self._is_asleep_or_dozing():
            self._wake_from_interaction()           # chases as soon as the wake-up animation ends
        elif self.state is State.IDLE and self.anim.is_ambient_or_idle:
            self._start_chase()

    def on_play_end(self) -> None:
        """The ball was put away (by the user or after a while)."""
        if self.state is State.CHASING:
            self.motion.cancel()
            self.state = State.IDLE
            self.anim.stop()
        self.speech.say_for("play_end", user=True)

    def _chase_wanted(self) -> bool:
        b = self.ball
        return b is not None and b.active and b.fetch_pending and b.state in ("flying", "resting")

    def _maybe_chase(self) -> bool:
        if self.state is State.IDLE and self.anim.is_ambient_or_idle and self._chase_wanted():
            self._start_chase()
            return True
        return False

    def _start_chase(self) -> None:
        self.state = State.CHASING
        self._chase_started = self.clock()
        self.anim.set_gaze(None)
        self.speech.say_for("play_throw", chance=0.7, user=True)
        self.anim.play("chase_crouch", force=True, on_finish=self._chase_step)

    def _ball_catchable(self) -> bool:
        b = self.ball
        if not self._chase_wanted() or self.clock() - b.released_at < config.CATCH_DELAY_S:
            return False
        l, t, r, bottom = self.window.frog_rect()
        width, height = r - l, bottom - t
        return (abs(b.x - (l + r) / 2) < width * 0.42 + b.r * 0.4
                and t + height * 0.1 - b.r < b.y < bottom + b.r * 0.5)

    def _chase_step(self) -> None:
        """One chase step: catch the ball if we're on it, otherwise hop toward it and look again."""
        if self.state is not State.CHASING:
            return
        ball = self.ball
        if not self._chase_wanted():
            self.state = State.IDLE
            return
        if self._ball_catchable():
            self._catch()
            return
        if self.clock() - self._chase_started > config.CHASE_GIVE_UP_S:
            self._give_up()
            return
        l, t, r, bottom = self.window.frog_rect()
        dx = ball.x - (l + r) / 2
        dy = (ball.y + ball.r) - bottom                  # put Pip's feet level with the ball's bottom
        hop = self.metrics.px(config.CHASE_HOP)
        dist = math.hypot(dx, dy)
        if dist > hop:
            dx, dy = dx * hop / dist, dy * hop / dist
        _, work = self.window.areas()
        tx, ty = self.window.clamp_origin(self.window.x + round(dx), self.window.y + round(dy), work)
        mx, my = tx - self.window.x, ty - self.window.y
        if abs(mx) < 3 and abs(my) < 3:                  # as close as we can get right now: wait, look again
            self.anim.play("chase_wait", force=True, on_finish=self._chase_step)
            return
        self.anim.play("hop_air", force=True)
        duration = config.CHASE_HOP_S * (0.55 + 0.45 * min(1.0, dist / hop))
        self.motion.start(mx, my, duration, arc=self.metrics.px(20), on_done=self._chase_land)

    def _chase_land(self) -> None:
        self.anim.play("chase_land", force=True, on_finish=self._chase_step)

    def _catch(self) -> None:
        self.ball.catch()
        self.state = State.ACTION
        if self.on_fetch:
            self.on_fetch()                         # first, so an unlock announcement isn't drowned out
        self._spawn_hearts(2)
        self.speech.say_for("play_catch", user=True)
        self.anim.play("catch_ball", force=True, on_finish=self._return_ball)

    def _return_ball(self) -> None:
        """Pip drops the ball at its feet, ready to be thrown again."""
        if self.ball is not None and self.ball.active:
            self.ball.drop_beside(self.window.frog_rect())
            self._next_nudge = self.clock() + self.rng.uniform(10, 18) * config.TIME_SCALE
        self._to_idle()

    def _give_up(self) -> None:
        self.ball.fetch_pending = False
        self.state = State.IDLE
        self.speech.say_for("play_giveup", user=True)

    def _ball_nudge(self, now: float) -> bool:
        """While the ball sits there, Pip occasionally asks for another throw."""
        b = self.ball
        if b is None or not b.active or b.fetch_pending or b.state != "resting" or now < self._next_nudge:
            return False
        self._next_nudge = now + self.rng.uniform(12, 22) * config.TIME_SCALE
        self.speech.say_for("play_wait", chance=0.8)
        self.anim.play("curious")
        return True
