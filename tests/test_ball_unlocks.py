"""Tk-free tests for unlockable fetch balls: catalog <-> styles, catch-based unlocks, saving, physics."""
import tempfile
import unittest
from pathlib import Path

from desktop_buddy import achievements as ach_mod
from desktop_buddy.ball import BALL_PX, BALL_STYLES, BallPhysics, ball_frames
from desktop_buddy.catalog import BALLS, ITEM_BY_ID, ITEMS, items_in
from desktop_buddy.customisation import DEFAULT_BALL, Profile
from desktop_buddy.save_manager import SaveManager
from tests.test_ball import make, run

MONITOR, WORK = (0, 0, 1920, 1080), (0, 0, 1920, 1040)


def profile(tmp):
    return Profile(SaveManager(Path(tmp)))


class BallCatalogTests(unittest.TestCase):
    def test_every_ball_item_has_art_and_every_style_has_an_item(self):
        self.assertEqual({i.id for i in items_in(BALLS)}, set(BALL_STYLES))

    def test_exactly_one_starter_ball_and_the_rest_are_earned_by_catching(self):
        starters = [i.id for i in items_in(BALLS) if i.starter]
        self.assertEqual(starters, [DEFAULT_BALL])
        for item in items_in(BALLS):
            if not item.starter:
                ach = ach_mod.achievement_for_item(item.id)
                self.assertIsNotNone(ach, item.id)
                self.assertEqual(ach.stat, "catches", item.id)

    def test_catch_targets_rise_with_rarity(self):
        order = ["common", "uncommon", "rare", "legendary"]
        earned = sorted((order.index(i.rarity), ach_mod.achievement_for_item(i.id).target)
                        for i in items_in(BALLS) if not i.starter)
        targets = [t for _, t in earned]
        self.assertEqual(targets, sorted(targets))
        self.assertEqual({i.rarity for i in items_in(BALLS)}, {"common", "uncommon", "rare", "legendary"})

    def test_art_is_clean_distinct_and_spins_for_every_ball(self):
        for sid in BALL_STYLES:
            frames = ball_frames(sid)
            self.assertEqual(len(frames), 4, sid)
            self.assertEqual(len({tuple(map(tuple, f)) for f in frames}), 4, f"{sid} doesn't visibly spin")
            for f in frames:
                self.assertEqual((len(f), len(f[0])), (BALL_PX, BALL_PX))
                self.assertIsNone(f[0][0], sid)                  # transparent corners for the colour-key window
                self.assertIsNotNone(f[BALL_PX // 2][BALL_PX // 2], sid)

    def test_total_item_count_includes_balls(self):
        self.assertEqual(len([i for i in ITEMS if i.category == BALLS]), 6)


class BallProfileTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def test_new_profile_has_the_red_ball_only(self):
        p = profile(self.tmp)
        self.assertEqual(p.ball_style, DEFAULT_BALL)
        self.assertTrue(p.is_unlocked("ball_red"))
        self.assertFalse(p.is_unlocked("ball_tennis"))
        self.assertFalse(p.equip("ball_tennis"))                  # locked balls can't be selected
        self.assertEqual(p.ball_style, DEFAULT_BALL)

    def test_catches_unlock_balls_and_announce_them(self):
        p, got = profile(self.tmp), []
        p.on_unlock.append(lambda items, achs: got.extend(i.id for i in items))
        p.record_catch()
        self.assertTrue(p.is_unlocked("ball_tennis"))
        self.assertEqual(got, ["ball_tennis"])
        for _ in range(9):
            p.record_catch()
        self.assertTrue(p.is_unlocked("ball_beach"))
        self.assertFalse(p.is_unlocked("ball_soccer"))
        for _ in range(90):
            p.record_catch()
        self.assertEqual(p.stats["catches"], 100)
        self.assertTrue(all(p.is_unlocked(i.id) for i in items_in(BALLS)))

    def test_equip_remove_reset_and_persistence(self):
        p = profile(self.tmp)
        for _ in range(10):
            p.record_catch()
        self.assertTrue(p.equip("ball_beach"))
        self.assertTrue(p.is_equipped(ITEM_BY_ID["ball_beach"]))
        self.assertFalse(p.is_equipped(ITEM_BY_ID["ball_red"]))
        p.flush()
        q = profile(self.tmp)
        self.assertEqual((q.ball_style, q.stats["catches"]), ("ball_beach", 10))
        self.assertTrue(q.unequip("ball_beach"))
        self.assertEqual(q.ball_style, DEFAULT_BALL)
        self.assertFalse(q.unequip("ball_red"))                    # the default can't be "removed"
        q.equip("ball_tennis")
        q.reset()
        self.assertEqual(q.ball_style, DEFAULT_BALL)
        self.assertTrue(q.is_unlocked("ball_beach"))               # reset keeps unlocks

    def test_preview_ball_does_not_change_the_equipped_ball(self):
        p = profile(self.tmp)
        self.assertEqual(p.preview_ball(ITEM_BY_ID["ball_golden"]), "ball_golden")   # locked: preview only
        self.assertEqual(p.preview_ball(ITEM_BY_ID["cap"]), DEFAULT_BALL)
        self.assertEqual(p.preview_ball(None), DEFAULT_BALL)
        self.assertEqual(p.ball_style, DEFAULT_BALL)

    def test_tampered_or_old_saves_are_safe(self):
        sm = SaveManager(Path(self.tmp))
        sm.write(sm.save_path, {"customisation": {"ball": "ball_golden"}})          # locked: must not stick
        self.assertEqual(profile(self.tmp).ball_style, DEFAULT_BALL)
        sm.write(sm.save_path, {"customisation": {"ball": "not-a-ball"}, "stats": {"catches": "lots"}})
        p = profile(self.tmp)
        self.assertEqual((p.ball_style, p.stats["catches"]), (DEFAULT_BALL, 0))
        sm.write(sm.save_path, {"stats": {"pets": 4}})                              # saved before fetch balls existed
        self.assertEqual(profile(self.tmp).stats["catches"], 0)

    def test_progress_text_for_catches(self):
        ach = ach_mod.ACHIEVEMENT_BY_ID["fetch_10"]
        self.assertEqual(ach_mod.progress_text(ach, {"catches": 3}), "3 / 10 catches")


class BallPersonalityTests(unittest.TestCase):
    def phys(self, style_id):
        st = BALL_STYLES[style_id]
        return BallPhysics(r=18, x=500, y=100, gravity_mult=st.gravity, floor_bounce=st.bounce, air_drag=st.drag)

    def first_floor_contact(self, b):
        for i in range(60 * 5):
            b.step(1 / 60, MONITOR, WORK)
            if b.y >= WORK[3] - b.r - 0.5:
                return i / 60
        return None

    def test_beach_ball_is_floaty_and_golden_is_heavy(self):
        self.assertGreater(self.first_floor_contact(self.phys("ball_beach")),
                           self.first_floor_contact(self.phys("ball_golden")) * 1.2)

    def test_every_ball_still_settles_and_stays_on_screen(self):
        for sid in BALL_STYLES:
            b = self.phys(sid)
            b.throw(1800, -1200)
            rested = False
            for _ in range(60 * 40):
                rested = b.step(1 / 60, MONITOR, WORK)
                self.assertTrue(b.r <= b.x <= MONITOR[2] - b.r and b.r <= b.y <= WORK[3] - b.r, sid)
                if rested:
                    break
            self.assertTrue(rested, f"{sid} never came to rest")


class FetchStatsTests(unittest.TestCase):
    def test_each_catch_is_reported_once(self):
        b, clock, window, motion, ball = make()
        calls = []
        b.on_fetch = lambda: calls.append(1)
        ball.throw()
        b.on_ball_released(1500)
        self.assertTrue(run(b, clock, motion, 20, until=lambda: ball.caught))
        self.assertEqual(calls, [1])
        run(b, clock, motion, 3)                                   # nothing more until another throw
        self.assertEqual(calls, [1])


if __name__ == "__main__":
    unittest.main()
