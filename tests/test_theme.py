"""Tk-free tests for the sprite-colour UI theme."""
import colorsys
import unittest

from desktop_buddy import style
from desktop_buddy.catalog import COLOURS, ITEM_BY_ID, items_in
from desktop_buddy.theme import Theme

BG, PANEL, HOVER = "#cfeab9", style.MENU_BG, style.MENU_HOVER


def lum(h):
    f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = [f(int(h[i:i + 2], 16) / 255) for i in (1, 3, 5)]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def hue_deg(h):
    r, g, b = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return colorsys.rgb_to_hls(r, g, b)[0] * 360


class ThemeTests(unittest.TestCase):
    def themed(self, colour):
        t = Theme()
        t.set_colour(colour)
        return t

    def test_classic_is_unchanged(self):
        t = Theme()
        for c in (BG, PANEL, HOVER, style.OUTLINE, "#ffffff", "#3f9b57"):
            self.assertEqual(t.c(c), c)
        self.assertFalse(t.set_colour("classic"))             # already classic: no change, no redraw

    def test_ui_hue_follows_the_sprite_colour(self):
        for item in items_in(COLOURS):
            if not item.palette:
                continue
            t = self.themed(item.id)
            want = hue_deg(item.palette["body"])
            for colour in (BG, PANEL, style.OUTLINE, "#3f9b57"):
                diff = abs((hue_deg(t.c(colour)) - want + 180) % 360 - 180)
                # a quarter of the classic palette's hue variety is kept on purpose, so accents differ slightly
                self.assertLess(diff, 15, (item.id, colour))

    def test_readability_in_every_theme(self):
        for item in items_in(COLOURS):
            t = self.themed(item.id)
            self.assertGreaterEqual(contrast(t.c(style.MENU_TEXT), t.c(PANEL)), 7, item.id)
            self.assertGreaterEqual(contrast(t.c(style.MENU_TEXT), t.c(HOVER)), 5.5, item.id)
            self.assertGreaterEqual(contrast(t.c(style.OUTLINE), t.c(BG)), 3.4, item.id)

    def test_neutrals_stay_neutral_and_version_listeners_fire(self):
        t, calls = Theme(), []
        t.add_listener(lambda: calls.append(t.colour))
        self.assertTrue(t.set_colour("sky"))
        self.assertEqual((t.c("#ffffff"), t.c("#000000")), ("#ffffff", "#000000"))
        self.assertFalse(t.set_colour("sky"))
        t.set_colour("classic")
        self.assertEqual(calls, ["sky", "classic"])
        self.assertEqual(t.version, 2)
        self.assertEqual(t.c(BG), BG)

    def test_unknown_colour_falls_back_to_classic(self):
        t = self.themed("sky")
        t.set_colour("not-a-colour")
        self.assertEqual((t.colour, t.c(BG)), ("classic", BG))


if __name__ == "__main__":
    unittest.main()
