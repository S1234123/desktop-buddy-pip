"""Tk-free tests for the catalog, achievements, profile/save logic and the renderer."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

from desktop_buddy import accessory_renderer as renderer
from desktop_buddy import achievements as ach_mod
from desktop_buddy import placeholder
from desktop_buddy.catalog import CATEGORIES, ITEM_BY_ID, ITEMS, RARITY_ORDER, Loadout, items_in
from desktop_buddy.customisation import Profile
from desktop_buddy.save_manager import SaveManager


def make_profile(tmp, day=dt.date(2026, 1, 1)):
    state = {"day": day}
    profile = Profile(SaveManager(Path(tmp)), today=lambda: state["day"])
    return profile, state


class CatalogTests(unittest.TestCase):
    def test_every_locked_item_has_exactly_one_achievement(self):
        for item in ITEMS:
            sources = [a for a in ach_mod.ACHIEVEMENTS if item.id in a.rewards]
            if item.starter:
                self.assertEqual(sources, [], f"{item.id} is a starter but also a reward")
            else:
                self.assertEqual(len(sources), 1, f"{item.id} must be unlockable exactly once")

    def test_rewards_exist_and_all_rarities_used(self):
        for a in ach_mod.ACHIEVEMENTS:
            for r in a.rewards:
                self.assertIn(r, ITEM_BY_ID)
        self.assertEqual({i.rarity for i in ITEMS}, set(RARITY_ORDER))

    def test_all_categories_populated_and_art_is_even_width(self):
        for cat in CATEGORIES:
            self.assertTrue(items_in(cat), cat)
        for item in ITEMS:
            if item.rows:
                self.assertTrue(all(len(r) == len(item.rows[0]) for r in item.rows), item.id)
                self.assertEqual(len(item.rows[0]) % 2, 0, item.id)


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def test_new_install_creates_data_files_and_defaults(self):
        target = Path(self.tmp) / "nested" / "data"
        Profile(SaveManager(target))
        self.assertTrue((target / "save.json").exists())
        self.assertTrue((target / "settings.json").exists())
        p = Profile(SaveManager(target))
        self.assertEqual(p.colour, "classic")
        self.assertEqual(p.equipped, {})

    def test_locked_items_cannot_be_equipped(self):
        p, _ = make_profile(self.tmp)
        self.assertFalse(p.equip("crown"))
        self.assertNotIn("hat", p.equipped)
        self.assertTrue(p.equip("cap"))

    def test_first_interaction_unlocks_bow(self):
        p, _ = make_profile(self.tmp)
        self.assertFalse(p.is_unlocked("bow"))
        unlocked = []
        p.on_unlock.append(lambda items, achs: unlocked.extend(i.id for i in items))
        p.record_interaction()
        self.assertTrue(p.is_unlocked("bow"))
        self.assertEqual(unlocked, ["bow"])
        self.assertTrue(p.equip("bow"))

    def test_pet_counts_and_crown_at_100(self):
        p, _ = make_profile(self.tmp)
        for _ in range(99):
            p.record_interaction(pet=True)
        self.assertFalse(p.is_unlocked("crown"))
        self.assertTrue(p.is_unlocked("beanie"))            # 10 pets
        p.record_interaction(pet=True)
        self.assertTrue(p.is_unlocked("crown"))
        p.record_interaction(pet=False)                      # non-pet interactions don't count as pets
        self.assertEqual(p.stats["pets"], 100)
        self.assertEqual(p.stats["interactions"], 101)

    def test_time_based_unlocks(self):
        p, _ = make_profile(self.tmp)
        p.add_time(3599)
        p.evaluate()
        self.assertFalse(p.is_unlocked("headphones"))
        p.add_time(2)
        p.evaluate()
        self.assertTrue(p.is_unlocked("headphones"))
        self.assertFalse(p.is_unlocked("hoodie"))
        p.add_time(10 * 3600)
        p.evaluate()
        self.assertTrue(p.is_unlocked("hoodie"))

    def test_days_together_counts_distinct_days(self):
        p, day = make_profile(self.tmp)
        for n in range(2, 8):
            day["day"] = dt.date(2026, 1, n)
            p.check_day()
        self.assertEqual(len(p.stats["active_days"]), 7)
        self.assertTrue(p.is_unlocked("twilight"))
        p.check_day()                                         # same day again: no double count
        self.assertEqual(len(p.stats["active_days"]), 7)
        self.assertFalse(p.is_unlocked("wizard"))
        for n in range(8, 31):
            day["day"] = dt.date(2026, 1, n)
            p.check_day()
        self.assertTrue(p.is_unlocked("wizard"))

    def test_everything_persists_across_restart(self):
        p, _ = make_profile(self.tmp)
        for _ in range(30):
            p.record_interaction(pet=True)
        p.equip("beanie"); p.equip("tshirt"); p.equip("bow"); p.equip("sky"); p.equip("hearts")
        p.set_effects_enabled(False)
        p.add_time(4000)
        p.flush()
        q, _ = make_profile(self.tmp)
        self.assertEqual(q.equipped, {"hat": "beanie", "outfit": "tshirt", "neck": "bow"})
        self.assertEqual(q.colour, "sky")
        self.assertEqual(q.effects, ["hearts"])
        self.assertFalse(q.effects_enabled)
        self.assertEqual(q.stats["pets"], 30)
        self.assertGreaterEqual(q.stats["seconds"], 4000)
        self.assertTrue(q.is_unlocked("bubbles"))

    def test_multiple_slots_combine_and_same_slot_replaces(self):
        p, _ = make_profile(self.tmp)
        for _ in range(10):                                   # 10 pets unlocks the beanie (and 1st = bow)
            p.record_interaction(pet=True)
        p.equip("cap"); p.equip("tshirt"); p.equip("bow")
        self.assertEqual(len(p.loadout().items), 3)
        p.equip("beanie")                                     # replaces the cap, same slot
        self.assertEqual(p.equipped["hat"], "beanie")
        self.assertEqual(len(p.loadout().items), 3)

    def test_unequip_and_reset_keep_unlocks(self):
        p, _ = make_profile(self.tmp)
        p.equip("cap"); p.equip("mint"); p.equip("hearts")
        self.assertTrue(p.unequip("cap"))
        self.assertFalse(p.unequip("cap"))
        self.assertTrue(p.unequip("mint"))
        self.assertEqual(p.colour, "classic")
        self.assertFalse(p.unequip("classic"))
        p.equip("cap")
        p.reset()
        self.assertEqual((p.equipped, p.colour, p.effects), ({}, "classic", []))
        self.assertTrue(p.is_unlocked("cap"))

    def test_tampered_save_cannot_equip_locked_items(self):
        sm = SaveManager(Path(self.tmp))
        sm.write(sm.save_path, {"unlocked": ["bogus"], "customisation": {
            "equipped": {"hat": "crown", "outfit": "nonsense"}, "colour": "twilight", "effects": ["sparkles", 5]}})
        p, _ = make_profile(self.tmp)
        self.assertEqual(p.equipped, {})
        self.assertEqual(p.colour, "classic")
        self.assertEqual(p.effects, [])

    def test_save_edits_preserve_unknown_keys(self):
        sm = SaveManager(Path(self.tmp))
        sm.write(sm.save_path, {"future_feature": {"x": 1}})
        p, _ = make_profile(self.tmp)
        p.equip("cap")
        self.assertEqual(json.loads(sm.save_path.read_text())["future_feature"], {"x": 1})

    def test_new_rewards_for_completed_achievements_are_granted_on_load(self):
        sm = SaveManager(Path(self.tmp))
        sm.write(sm.save_path, {"stats": {"interactions": 5, "pets": 0, "seconds": 0, "active_days": []},
                                "completed_achievements": ["first_hello"], "unlocked": []})
        p, _ = make_profile(self.tmp)
        self.assertTrue(p.is_unlocked("bow"))


class SaveSafetyTests(unittest.TestCase):
    def test_corrupt_save_is_moved_aside_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            sm = SaveManager(Path(tmp))
            sm.save_path.write_text("{ this is not json", encoding="utf-8")
            p, _ = make_profile(tmp)
            self.assertEqual(p.stats["interactions"], 0)      # started fresh...
            kept = list(Path(tmp).glob("save.corrupt-*.json"))
            self.assertEqual(len(kept), 1)                    # ...but the damaged file was preserved
            self.assertEqual(kept[0].read_text(encoding="utf-8"), "{ this is not json")

    def test_backup_is_used_when_save_is_corrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, _ = make_profile(tmp)
            p.record_interaction(pet=True)
            p.flush(); p.flush()                              # second write creates the .bak of a good file
            (Path(tmp) / "save.json").write_text("garbage", encoding="utf-8")
            q, _ = make_profile(tmp)
            self.assertEqual(q.stats["pets"], 1)

    def test_non_dict_json_is_treated_as_corrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            sm = SaveManager(Path(tmp))
            sm.save_path.write_text("[1, 2, 3]", encoding="utf-8")
            make_profile(tmp)
            self.assertTrue(list(Path(tmp).glob("save.corrupt-*.json")))

    def test_write_failure_does_not_raise(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "file"
            blocker.write_text("x")
            sm = SaveManager(blocker / "data")                # a directory can't be created under a file
            self.assertFalse(sm.write(sm.save_path, {}))


class RendererTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = placeholder.build_frames()
        cls.anchors = placeholder.build_anchors()

    def diff(self, name, loadout):
        base = self.frames[name]
        out = renderer.render_frame(base, self.anchors[name], loadout)
        return base, out, {(x, y) for y, row in enumerate(out) for x, c in enumerate(row) if c != base[y][x]}

    def test_original_frames_are_not_mutated(self):
        before = {n: [r[:] for r in f] for n, f in self.frames.items()}
        for name in self.frames:
            renderer.render_frame(self.frames[name], self.anchors[name],
                                  Loadout("sunset", ("cap", "hoodie", "glasses", "headphones", "bow")))
        self.assertEqual(before, self.frames)

    def test_head_accessories_sit_on_the_head_in_every_frame(self):
        for name in self.frames:
            a = self.anchors[name]
            for item_id in ("cap", "beanie", "partyhat", "crown"):
                _, _, changed = self.diff(name, Loadout("classic", (item_id,)))
                rows = [y for _, y in changed]
                self.assertTrue(rows, (name, item_id))
                self.assertGreaterEqual(max(rows), a.head_top - 1, (name, item_id, "floating above the head"))
                self.assertLessEqual(max(rows), a.head_top + 3, (name, item_id, "sunk too deep"))
                self.assertGreaterEqual(min(rows), 0)
                self.assertTrue(all(abs(x - a.cx) <= 8 for x, _ in changed), (name, item_id, "drifted sideways"))

    def test_face_accessories_follow_the_eyes(self):
        for name in self.frames:
            a = self.anchors[name]
            for item_id in ("glasses", "headphones"):
                _, _, changed = self.diff(name, Loadout("classic", (item_id,)))
                rows = [y for _, y in changed]
                self.assertTrue(all(a.eye_y - 7 <= y <= a.eye_y + 5 for y in rows), (name, item_id))

    def test_outfits_never_leave_the_silhouette(self):
        for name in self.frames:
            for item_id in ("tshirt", "hoodie", "winter", "wizard"):
                base, out, changed = self.diff(name, Loadout("classic", (item_id,)))
                self.assertTrue(changed, (name, item_id))
                for x, y in changed:
                    self.assertIsNotNone(base[y][x], (name, item_id, "painted outside the frog"))
                self.assertEqual({(x, y) for y, r in enumerate(out) for x, c in enumerate(r) if c is None},
                                 {(x, y) for y, r in enumerate(base) for x, c in enumerate(r) if c is None})

    def test_colour_variants_keep_shading_and_transparency(self):
        for name in self.frames:
            for colour in ("mint", "sky", "sunset", "twilight"):
                base, out, _ = self.diff(name, Loadout(colour, ()))
                flat = lambda p: [c for r in p for c in r]
                self.assertEqual([c is None for c in flat(base)], [c is None for c in flat(out)])
                # one-to-one palette swap: same number of distinct tones, so no shading is lost
                self.assertEqual(len(set(flat(base)) - {None}), len(set(flat(out)) - {None}), (name, colour))

    def test_everything_at_once_works_on_every_frame(self):
        everything = Loadout("twilight", ("crown", "glasses", "headphones", "bow", "hoodie"))
        for name in self.frames:
            out = renderer.render_frame(self.frames[name], self.anchors[name], everything)
            self.assertEqual((len(out), len(out[0])), (32, 32))


if __name__ == "__main__":
    unittest.main()
