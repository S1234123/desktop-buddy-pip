"""Application wiring and the single main-thread loop."""
from __future__ import annotations

import logging
import math
import os
import random
import sys
import time
import tkinter as tk

from . import config, winapi
from .animation import AnimationController
from .ball import Ball
from .behavior import PipBehavior
from .config import UiMetrics
from .customisation import Profile
from .effects import EffectEmitter, EffectsLayer
from .interactions import InteractionHandler
from .menu import ContextMenu, MenuItem
from .motion import Motion
from .save_manager import SaveManager
from .settings_window import SettingsWindow
from .theme import T
from .speech import SpeechManager
from .sprites import SpriteBank
from .wardrobe import Wardrobe
from .window import PetWindow

log = logging.getLogger("desktop_buddy")


class DesktopBuddyApp:
    def __init__(self) -> None:
        winapi.enable_dpi_awareness()          # must happen before the Tk root exists
        self.root = tk.Tk()
        self.root.title("Desktop Buddy")
        self.root.report_callback_exception = self._on_tk_error
        self.metrics = UiMetrics.from_root(self.root)
        rng = random.Random()

        self.profile = Profile(SaveManager(config.DATA_DIR))
        T.set_colour(self.profile.colour)                      # UI colours follow Pip's colour from the start
        self.bank = SpriteBank.load(self.root, config.ASSETS_DIR / "sprites", self.metrics)
        self.bank.set_loadout(self.profile.loadout())          # wardrobe look applies from the first frame
        log.info("Sprites: %s (scale %d)", self.bank.source, self.bank.scale)
        self.window = PetWindow(self.root, self.bank, self.metrics)
        self.effects = EffectsLayer(self.window.canvas, self.bank)
        self.settings = self.profile.settings
        self.speech = SpeechManager(self.root, self.window, self.metrics, rng, settings=self.settings)
        self.anim = AnimationController(self.window.set_frame)
        self.motion = Motion(self.window)
        self.behavior = PipBehavior(self.anim, self.motion, self.speech, self.effects,
                                    self.window, self.metrics, rng, settings=self.settings)
        lay = self.window.layout
        self.emitter = EffectEmitter(self.effects, lambda: (lay.margin_x, lay.margin_top,
                                                             lay.margin_x + lay.sprite_w, lay.margin_top + lay.sprite_h), rng)
        self.emitter.set_active(self.profile.effects, self.profile.effects_enabled)
        self.behavior.on_interaction = self.profile.record_interaction
        self.behavior.on_fetch = self.profile.record_catch
        self.ball = Ball(self.root, self.metrics, style_id=self.profile.ball_style)   # hidden until "Play"
        self.behavior.ball = self.ball
        self.ball.on_grab = self.behavior.on_ball_grab
        self.ball.on_release = self.behavior.on_ball_released
        self.ball.on_dismiss = self.stop_play                  # right-click the ball to put it away
        self.profile.on_change.append(self._appearance_changed)
        self.profile.on_unlock.append(self._announce_unlock)
        self.wardrobe: Wardrobe | None = None
        self.settings_window: SettingsWindow | None = None
        self.settings.add_listener(self._setting_changed)
        self._setting_changed("always_on_top")                 # apply saved stay-on-top choice at start
        self.menu = ContextMenu(self.root, self.metrics, lambda: self.window.areas()[0])
        self.interactions = InteractionHandler(self.window, self.behavior, self.metrics, self._open_menu)

        self._last_cursor: tuple[float, float, float] | None = None   # x, y, time
        self._next_cursor = 0.0
        self._next_behavior = 0.0
        self._next_topmost = 0.0
        self._hide_job: str | None = None
        self._last_tick = time.monotonic()
        self._next_progress = 0.0
        self._next_day_check = 0.0
        self.anim.update(time.monotonic())

    # ------------------------------------------------------------------ menu
    def _open_menu(self, x: int, y: int) -> None:
        b = self.behavior
        items = [
            MenuItem("Pet", b.on_menu_pet),
            MenuItem("Feed", b.on_feed),
            MenuItem("Talk", b.on_talk),
            MenuItem("Put ball away" if self.ball.active else "Play", self.toggle_play),
            MenuItem("Customise", self.open_wardrobe),
            MenuItem("Settings", self.open_settings),
            MenuItem("Hide", self.hide_for_a_while),
            MenuItem("Quit", self.quit, separator_before=True),
        ]
        self.menu.show(x, y, items)

    def open_wardrobe(self) -> None:
        """Open (or raise) the wardrobe window."""
        if self.wardrobe is not None:
            self.wardrobe.lift()
            return
        try:
            self.wardrobe = Wardrobe(self.root, self.bank, self.profile, self.metrics,
                                     on_close=lambda: setattr(self, "wardrobe", None))
        except Exception:  # noqa: BLE001 - a UI problem must never take the pet down
            log.exception("Could not open the wardrobe")
            self.wardrobe = None
            self.speech.say("Oops, my wardrobe is stuck!", user=True)

    def open_settings(self) -> None:
        """Open (or raise) the settings window."""
        if self.settings_window is not None:
            self.settings_window.lift()
            return
        try:
            self.settings_window = SettingsWindow(self.root, self.settings, self.metrics,
                                                  on_close=lambda: setattr(self, "settings_window", None))
        except Exception:  # noqa: BLE001
            log.exception("Could not open settings")
            self.settings_window = None
            self.speech.say("Oops, my settings are stuck!", user=True)

    def _setting_changed(self, key: str) -> None:
        """A setting changed: apply it to the running pet straight away."""
        if key == "always_on_top":
            self.window.set_topmost(self.settings.always_on_top)
            self.speech.bubble.set_topmost(self.settings.always_on_top)
            self.ball.set_topmost(self.settings.always_on_top)
        elif key == "effects_enabled":
            self.emitter.set_active(self.profile.effects, self.settings.effects_enabled)
        else:
            self.behavior.apply_settings()
            if key == "chatter" and self.settings.chatter_mult <= 0:
                self.speech.hide()

    def _appearance_changed(self) -> None:
        """Profile changed (equip / reset / unlock): update Pip on the desktop immediately."""
        T.set_colour(self.profile.colour)                      # menus, bubbles and open windows recolour
        self.ball.set_style(self.profile.ball_style)           # equipped fetch ball (no-op if unchanged)
        if self.bank.set_loadout(self.profile.loadout()):
            self.window.refresh_frame()
        self.emitter.set_active(self.profile.effects, self.profile.effects_enabled)

    def _announce_unlock(self, items, _achievements) -> None:
        self.speech.say("New item unlocked: " + ", ".join(i.name for i in items) + "!", user=True, duration=5.0, force=True)

    def toggle_play(self) -> None:
        """Play: bring out a ball to drag and throw (Pip fetches it). Choose again to put it away."""
        self.stop_play() if self.ball.active else self.start_play()

    def start_play(self) -> None:
        self.behavior.on_play()
        self.ball.start_session(self.window.frog_rect())

    def stop_play(self, quiet: bool = False) -> None:
        if not self.ball.active:
            return
        self.ball.end_session()
        if not quiet:
            self.behavior.on_play_end()

    def hide_for_a_while(self) -> None:
        """Pip hides, then reappears. (No tray icon yet, so it can't stay hidden forever.)"""
        self.stop_play(quiet=True)
        self.speech.hide()
        self.menu.close()
        self.window.hide()
        self._hide_job = self.root.after(int(config.HIDE_SECONDS * 1000 * config.TIME_SCALE), self._unhide)

    def _unhide(self) -> None:
        self._hide_job = None
        self.window.show()
        self.behavior.on_returned()

    def quit(self) -> None:
        self.profile.flush()
        if self._hide_job:
            self.root.after_cancel(self._hide_job)
        self.root.destroy()

    # ------------------------------------------------------------------ loop
    def _poll_cursor(self, now: float) -> None:
        px, py = self.root.winfo_pointerxy()
        speed = 0.0
        if self._last_cursor is not None:
            lx, ly, lt = self._last_cursor
            if now > lt:
                speed = math.hypot(px - lx, py - ly) / (now - lt)
        self._last_cursor = (px, py, now)
        cx, cy = self.window.frog_center()
        self.behavior.on_cursor(now, math.hypot(px - cx, py - cy), px - cx, py - cy, speed)

    def _tick(self) -> None:
        now = time.monotonic()
        try:
            self._track_progress(now)
            if self.window.shown:
                self.anim.update(now)
                self.motion.update(now)
                self.emitter.update(now)
                self.effects.update(now)
                self.speech.update(now)
                self.ball.update(now)
                if (self.ball.active and self.ball.state == "resting" and not self.ball.fetch_pending
                        and self.ball.idle_for(now) > config.scaled(config.PLAY_IDLE_S)):
                    self.stop_play()                           # nobody's throwing it any more
                if now >= self._next_cursor:
                    self._next_cursor = now + config.CURSOR_POLL_MS / 1000
                    self._poll_cursor(now)
                if now >= self._next_behavior:
                    self._next_behavior = now + config.BEHAVIOR_TICK_MS / 1000
                    self.behavior.update(now)
                if now >= self._next_topmost:
                    self._next_topmost = now + config.REASSERT_TOPMOST_S
                    self.window.reassert_topmost()
        except Exception:  # noqa: BLE001 - keep the pet alive whatever goes wrong
            log.exception("Error in main loop tick")
        self.root.after(config.FRAME_MS, self._tick)

    def _track_progress(self, now: float) -> None:
        """Time together, day rollover, achievement checks and periodic saving."""
        self.profile.add_time(min(now - self._last_tick, 5.0))   # cap: ignore sleep/hibernate gaps
        self._last_tick = now
        if now >= self._next_progress:
            self._next_progress = now + 5.0
            self.profile.evaluate()
            self.profile.maybe_save(now)
        if now >= self._next_day_check:
            self._next_day_check = now + 60.0
            self.profile.check_day()

    def _on_tk_error(self, exc, val, tb) -> None:
        log.error("Tk callback error", exc_info=(exc, val, tb))

    def run(self) -> None:
        self.root.after(config.FRAME_MS, self._tick)
        try:
            self.root.mainloop()
        except KeyboardInterrupt:
            pass
        finally:
            self.profile.flush()          # never lose progress on exit


def _setup_logging() -> None:
    level = logging.INFO if os.environ.get("DESKTOP_BUDDY_DEBUG") else logging.WARNING
    fmt = "%(asctime)s %(levelname)s %(name)s: %(message)s"
    if config.FROZEN:
        # A windowed .exe has no console, so keep warnings/errors in a log file next to the saves.
        try:
            config.DATA_DIR.mkdir(parents=True, exist_ok=True)
            logging.basicConfig(level=level, format=fmt, filename=config.DATA_DIR / "desktop_buddy.log", encoding="utf-8")
            return
        except OSError:
            pass
    logging.basicConfig(level=level, format=fmt)


def main(argv: list[str] | None = None) -> None:
    """Run the pet. ``--selftest`` starts it, lets it run for a moment, and exits 0 (used by the release build
    to prove the packaged exe really starts and can save); any startup failure exits 1."""
    args = sys.argv[1:] if argv is None else argv
    _setup_logging()
    if "--selftest" not in args:
        DesktopBuddyApp().run()
        return
    try:
        app = DesktopBuddyApp()
        app.root.after(2500, app.quit)
        app.run()
    except Exception:  # noqa: BLE001
        logging.getLogger("desktop_buddy").exception("Self-test failed")
        sys.exit(1)
