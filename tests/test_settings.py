"""Tk-free tests for the Settings store and how settings change Pip's behaviour."""
import json
import math
import random
import tempfile
import unittest
from pathlib import Path

from desktop_buddy import config
from desktop_buddy.animation import AnimationController
from desktop_buddy.behavior import PipBehavior, State
from desktop_buddy.config import UiMetrics
from desktop_buddy.save_manager import SaveManager
from desktop_buddy.settings import SCHEMA, Settings


class SettingsStoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.sm = SaveManager(Path(self._tmp.name))

    def tearDown(self):
        self._tmp.cleanup()

    def test_defaults_and_file_created(self):
        s = Settings(self.sm)
        self.assertTrue(self.sm.settings_path.exists())
        self.assertEqual({k: s.get(k) for k in SCHEMA}, {k: v[0] for k, v in SCHEMA.items()})

    def test_changes_persist_and_notify_once(self):
        s, seen = Settings(self.sm), []
        s.add_listener(seen.append)
        s.set("hop_rate", 4)
        s.set("hop_rate", 4)                                  # unchanged -> no second notification
        s.set("sleep_enabled", False)
        self.assertEqual(seen, ["hop_rate", "sleep_enabled"])
        t = Settings(self.sm)
        self.assertEqual((t.get("hop_rate"), t.get("sleep_enabled")), (4, False))

    def test_invalid_values_fall_back_or_clamp(self):
        self.sm.write(self.sm.settings_path, {"hop_rate": 99, "activity": "lots", "chatter": -5,
                                              "sleep_enabled": "yes", "always_on_top": 1, "cursor_awareness": None})
        s = Settings(self.sm)
        self.assertEqual(s.get("hop_rate"), 4)                # clamped to the top level
        self.assertEqual(s.get("activity"), SCHEMA["activity"][0])
        self.assertEqual(s.get("chatter"), 0)
        self.assertEqual((s.get("sleep_enabled"), s.get("always_on_top"), s.get("cursor_awareness")), (True, True, True))
        s.set("hop_rate", 1000)
        self.assertEqual(s.get("hop_rate"), 4)

    def test_unknown_keys_preserved_and_corrupt_file_survives(self):
        self.sm.write(self.sm.settings_path, {"future": 7})
        Settings(self.sm).set("activity", 2)
        self.assertEqual(json.loads(self.sm.settings_path.read_text())["future"], 7)
        self.sm.settings_path.write_text("{nope", encoding="utf-8")
        self.assertEqual(Settings(self.sm).get("activity"), SCHEMA["activity"][0])
        self.assertTrue(list(Path(self._tmp.name).glob("settings.corrupt-*.json")))

    def test_reset_keeps_effects_switch(self):
        s = Settings(self.sm)
        s.set("effects_enabled", False)
        s.set("hop_rate", 0)
        s.set("chatter", 3)
        s.reset_behaviour()
        self.assertEqual((s.get("hop_rate"), s.get("chatter")), (SCHEMA["hop_rate"][0], SCHEMA["chatter"][0]))
        self.assertFalse(s.get("effects_enabled"))

    def test_multipliers_increase_with_level(self):
        s = Settings()
        mults = []
        for lvl in range(5):
            s.set("hop_rate", lvl)
            mults.append(s.hop_mult)
        self.assertEqual(mults[0], 0.0)
        self.assertEqual(mults, sorted(mults))


class FakeClock:
    t = 1000.0

    def __call__(self):
        return self.t


class FakeSpeech:
    def __init__(self):
        self.said = []

    def say_for(self, ctx, **kw):
        self.said.append(ctx)

    def say(self, text, **kw):
        self.said.append(text)


class FakeEffects:
    def spawn(self, *a, **k): pass
    def clear(self, *a, **k): pass


class FakeMotion:
    def __init__(self): self.started = 0
    def start(self, *a, **k): self.started += 1
    def cancel(self): pass


class FakeLayout:
    sprite_w = sprite_h = 100


class FakeWindow:
    x, y, layout = 500, 500, FakeLayout()

    def areas(self): return (0, 0, 1920, 1080), (0, 0, 1920, 1040)
    def frog_rect(self): return 500, 500, 600, 600
    def clamp_origin(self, x, y, area, margin=4): return x, y
    def head_canvas_pos(self): return 50, 20


def make_behavior(**settings):
    clock, s = FakeClock(), Settings()
    for k, v in settings.items():
        s.set(k, v)
    anim = AnimationController(lambda sprite, dy: None, clock=clock)
    b = PipBehavior(anim, FakeMotion(), FakeSpeech(), FakeEffects(), FakeWindow(), UiMetrics(1.0),
                    rng=random.Random(1), clock=clock, settings=s)
    return b, clock, s


class BehaviourSettingsTests(unittest.TestCase):
    def test_hop_never_means_no_hops_ever(self):
        b, clock, _ = make_behavior(hop_rate=0)
        self.assertEqual(b._deadline["hop"], math.inf)
        for _ in range(3000):                                  # ~10 simulated minutes of ticks
            clock.t += 0.2
            b.anim.update(clock.t)
            b.update(clock.t)
            self.assertIsNot(b.state, State.HOPPING)

    def test_hop_rate_scales_the_interval(self):
        means = {}
        for level in (1, 2, 4):
            b, _, _ = make_behavior(hop_rate=level)
            means[level] = sum(b._ivl("hop") for _ in range(300)) / 300
        self.assertGreater(means[1], means[2])
        self.assertGreater(means[2], means[4] * 3)             # "Constant" is ~5x as often as "Normal"

    def test_apply_settings_rerolls_hop_timer_immediately(self):
        b, clock, s = make_behavior(hop_rate=0)
        s.set("hop_rate", 4)
        b.apply_settings()
        self.assertLess(b._deadline["hop"] - clock.t, 60 * config.TIME_SCALE + 1)
        s.set("hop_rate", 0)
        b.apply_settings()
        self.assertEqual(b._deadline["hop"], math.inf)

    def test_actually_hops_when_enabled(self):
        b, clock, _ = make_behavior(hop_rate=4)
        for _ in range(1500):
            clock.t += 0.2
            b.anim.update(clock.t)
            b.update(clock.t)
            if b.state is State.HOPPING:
                break
        self.assertIs(b.state, State.HOPPING)

    def test_sleep_disabled(self):
        b, clock, s = make_behavior(sleep_enabled=False)
        clock.t += 100000                                      # idle for ages
        self.assertFalse(b._wants_sleep(clock.t))
        s.set("sleep_enabled", True)
        found = any(b._wants_sleep(clock.t + i * 100) for i in range(50))
        self.assertTrue(found)

    def test_cursor_awareness_off_ignores_cursor(self):
        b, clock, _ = make_behavior(cursor_awareness=False)
        b.on_cursor(clock.t, 50.0, -40.0, 0.0, 0.0)
        self.assertIsNone(b.anim._gaze)
        self.assertFalse(b._near)
        b2, clock2, _ = make_behavior(cursor_awareness=True)
        b2.on_cursor(clock2.t, 150.0, -140.0, 0.0, 0.0)
        self.assertEqual(b2.anim._gaze, "look_left")

    def test_silent_chatter_schedules_no_speech_and_no_greeting(self):
        b, clock, _ = make_behavior(chatter=0)
        self.assertEqual(b._deadline["chatter"], math.inf)
        clock.t += 1
        b.update(clock.t)
        self.assertEqual(b.speech.said, [])


if __name__ == "__main__":
    unittest.main()
