"""Tk-free tests for the animation controller, motion and placeholder art."""
import unittest

from desktop_buddy import placeholder, style
from desktop_buddy.animation import CLIPS, AnimationController
from desktop_buddy.motion import Motion
from desktop_buddy.sprites import FALLBACKS, FRAME_NAMES


class FakeClock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def make(clock):
    shown = []
    return AnimationController(lambda s, dy: shown.append((s, dy)), clock=clock), shown


class AnimationControllerTests(unittest.TestCase):
    def test_lower_priority_cannot_interrupt(self):
        clock = FakeClock()
        anim, _ = make(clock)
        self.assertTrue(anim.play("hop_crouch"))
        self.assertFalse(anim.play("blink"))          # ambient < hop
        self.assertEqual(anim.current, "hop_crouch")

    def test_higher_priority_interrupts_and_drops_callback(self):
        clock = FakeClock()
        anim, _ = make(clock)
        fired = []
        anim.play("hop_crouch", on_finish=lambda: fired.append("stale"))
        self.assertTrue(anim.play("carried"))
        clock.t += 5
        anim.update(clock.t)
        self.assertEqual(fired, [])                    # replaced clip's callback never fires

    def test_equal_priority_blocked_unless_forced(self):
        clock = FakeClock()
        anim, _ = make(clock)
        anim.play("dance")
        self.assertFalse(anim.play("wave"))
        self.assertTrue(anim.play("wave", force=True))

    def test_clip_finishes_and_chains(self):
        clock = FakeClock()
        anim, shown = make(clock)
        order = []
        anim.play("blink", on_finish=lambda: (order.append("done"), anim.play("smile")))
        clock.t += 0.2
        anim.update(clock.t)
        self.assertEqual(order, ["done"])
        self.assertEqual(anim.current, "smile")
        self.assertIn(("blink", 0), shown)

    def test_loop_never_finishes(self):
        clock = FakeClock()
        anim, _ = make(clock)
        anim.play("sleep")
        for _ in range(100):
            clock.t += 0.5
            anim.update(clock.t)
        self.assertEqual(anim.current, "sleep")

    def test_idle_pose_breathes_and_gazes(self):
        clock = FakeClock()
        anim, shown = make(clock)
        anim.update(clock.t)
        clock.t += 1.0
        anim.update(clock.t)
        self.assertEqual({s for s, _ in shown}, {"idle_a", "idle_b"})
        anim.set_gaze("look_left")
        anim.update(clock.t)
        self.assertEqual(shown[-1][0], "look_left")

    def test_all_clip_sprites_are_known_frames(self):
        for clip in CLIPS.values():
            for frame in clip.frames:
                self.assertIn(frame.sprite, FRAME_NAMES, clip.name)

    def test_fallbacks_resolve_to_idle_a(self):
        for name in FALLBACKS:
            seen = set()
            while name in FALLBACKS:
                self.assertNotIn(name, seen)
                seen.add(name)
                name = FALLBACKS[name]
            self.assertEqual(name, "idle_a")


class MotionTests(unittest.TestCase):
    def test_hop_arc_and_completion(self):
        class W:
            x, y = 100, 500

            def move_to(self, x, y):
                self.x, self.y = x, y

        clock, w, done, ys = FakeClock(), W(), [], []
        m = Motion(w, clock=clock)
        m.start(80, 0, 0.4, arc=30, on_done=lambda: done.append(1))
        for _ in range(10):
            clock.t += 0.05
            m.update(clock.t)
            ys.append(w.y)
        self.assertEqual((w.x, w.y), (180, 500))
        self.assertEqual(done, [1])
        self.assertLess(min(ys), 500 - 20)             # went up in the middle


class PlaceholderTests(unittest.TestCase):
    def test_frames_are_32x32_with_valid_colours(self):
        for name, pix in placeholder.build_frames().items():
            self.assertEqual((len(pix), len(pix[0])), (32, 32), name)
            for row in pix:
                for c in row:
                    self.assertTrue(c is None or (len(c) == 7 and c[0] == "#"), name)
            self.assertTrue(any(c for row in pix for c in row), name)

    def test_nothing_is_clipped_at_the_border(self):
        """Only the outline colour may touch the edge (a body pixel there means clipping)."""
        for name, pix in placeholder.build_frames().items():
            edge = pix[0] + pix[-1] + [r[0] for r in pix] + [r[-1] for r in pix]
            self.assertTrue(all(c in (None, style.OUTLINE) for c in edge), f"{name} is clipped")


if __name__ == "__main__":
    unittest.main()
