"""Tk-free tests for the ball: physics, throw velocity, and Pip's chase / catch behaviour."""
import math
import random
import unittest

from desktop_buddy import config
from desktop_buddy.animation import AnimationController
from desktop_buddy.ball import BALL_PX, BallPhysics, ball_pixmap, throw_velocity
from desktop_buddy.behavior import PipBehavior, State
from desktop_buddy.config import UiMetrics
from desktop_buddy.settings import Settings
from tests.test_settings import FakeClock, FakeEffects, FakeSpeech

MONITOR = (0, 0, 1920, 1080)
WORK = (0, 0, 1920, 1040)


def settle(ball, seconds=20.0, dt=1 / 60):
    for i in range(int(seconds / dt)):
        if ball.step(dt, MONITOR, WORK):
            return i * dt
    return None


class PhysicsTests(unittest.TestCase):
    def test_falls_bounces_and_comes_to_rest_on_the_floor(self):
        b = BallPhysics(r=18, x=500, y=100)
        t = settle(b)
        self.assertIsNotNone(t)
        self.assertAlmostEqual(b.y, WORK[3] - 18, delta=1)
        self.assertLess(abs(b.vx), 15)                        # genuinely at rest, not just touching the floor
        self.assertLess(abs(b.vy), 15)

    def test_bounces_get_lower(self):
        b = BallPhysics(r=18, x=500, y=100)
        peaks, last_vy = [], 0.0
        for _ in range(60 * 8):
            b.step(1 / 60, MONITOR, WORK)
            if last_vy < 0 <= b.vy:                          # apex of a bounce
                peaks.append(b.y)
            last_vy = b.vy
        floor = WORK[3] - 18
        heights = [floor - p for p in peaks]
        self.assertGreaterEqual(len(heights), 2)
        self.assertEqual(heights, sorted(heights, reverse=True))

    def test_thrown_ball_flies_forward_then_rolls_to_a_stop(self):
        b = BallPhysics(r=18, x=200, y=900)
        b.throw(1800, -900)
        self.assertIsNotNone(settle(b))
        self.assertGreater(b.x, 600)                          # carried by momentum
        self.assertLess(b.x, MONITOR[2] - 18 + 1)

    def test_bounces_off_walls_and_ceiling(self):
        b = BallPhysics(r=18, x=1850, y=600)
        b.throw(2500, 0)
        for _ in range(30):
            b.step(1 / 60, MONITOR, WORK)
        self.assertLess(b.vx, 0)                              # rebounded off the right wall
        self.assertLessEqual(b.x, MONITOR[2] - 18)
        c = BallPhysics(r=18, x=500, y=60)
        c.throw(0, -3000)
        for _ in range(10):
            c.step(1 / 60, MONITOR, WORK)
        self.assertGreaterEqual(c.y, MONITOR[1] + 18)

    def test_stays_inside_the_screen_even_when_hurled(self):
        b = BallPhysics(r=18, x=960, y=500)
        b.throw(9000, -9000)
        for _ in range(60 * 10):
            b.step(1 / 60, MONITOR, WORK)
            self.assertTrue(18 <= b.x <= MONITOR[2] - 18 and 18 <= b.y <= WORK[3] - 18)

    def test_throw_speed_is_capped_and_scales_with_dpi(self):
        b = BallPhysics(r=18)
        b.throw(100000, 0)
        self.assertAlmostEqual(math.hypot(b.vx, b.vy), BallPhysics.MAX_SPEED)
        c = BallPhysics(r=27, f=1.5)
        c.throw(0, 100000)
        self.assertAlmostEqual(math.hypot(c.vx, c.vy), BallPhysics.MAX_SPEED * 1.5)

    def test_throw_velocity_matches_the_flick(self):
        samples = [(10.00 + i * 0.01, 100 + i * 20.0, 500 - i * 10.0) for i in range(8)]   # 2000 px/s right, 1000 up
        vx, vy = throw_velocity(samples, release_time=10.075)
        self.assertAlmostEqual(vx, 2000, delta=1)
        self.assertAlmostEqual(vy, -1000, delta=1)

    def test_pausing_before_release_just_drops_the_ball(self):
        samples = [(10.00 + i * 0.01, 100 + i * 20.0, 500.0) for i in range(8)]
        self.assertEqual(throw_velocity(samples, release_time=10.5), (0.0, 0.0))     # stale: held still
        self.assertEqual(throw_velocity([(1.0, 5.0, 5.0)], 1.01), (0.0, 0.0))        # not enough movement data

    def test_ball_art_is_clean_and_spins(self):
        frames = [ball_pixmap(math.pi * i / 4) for i in range(4)]
        for f in frames:
            self.assertEqual((len(f), len(f[0])), (BALL_PX, BALL_PX))
            self.assertIsNone(f[0][0])                       # transparent corners (colour-key window)
        self.assertEqual(len({tuple(map(tuple, f)) for f in frames}), 4)


# ----------------------------------------------------------------------------- chase behaviour
class FakeWindow:
    def __init__(self):
        self.x, self.y = 100, 880                           # frog starts bottom-left
        self.layout = type("L", (), {"sprite_w": 100, "sprite_h": 100})()

    def frog_rect(self): return self.x + 20, self.y + 30, self.x + 120, self.y + 130
    def areas(self): return MONITOR, WORK

    def clamp_origin(self, x, y, area, margin=4):
        l, t, r, b = area
        return min(max(x, l + margin - 20), r - margin - 20 - 100), min(max(y, t + margin - 30), b - margin - 30 - 100)

    def head_canvas_pos(self): return 70, 40


class FakeMotion:
    """Applies the move straight away and finishes it on the next ``finish()`` (no real time)."""
    def __init__(self, window): self.window, self._done, self.hops = window, None, 0
    @property
    def active(self): return self._done is not None

    def start(self, dx, dy, duration, arc=0, on_done=None):
        self.window.x += dx
        self.window.y += dy
        self.hops += 1
        self._done = on_done

    def cancel(self): self._done = None

    def finish(self):
        done, self._done = self._done, None
        if done:
            done()


class FakeBall:
    def __init__(self, clock, x=1500.0, y=1022.0):
        self.clock, self.x, self.y, self.r = clock, x, y, 18.0
        self.active, self.fetch_pending, self.state = True, False, "resting"
        self.released_at, self.caught, self.dropped = 0.0, 0, 0

    def throw(self):
        self.fetch_pending, self.released_at = True, self.clock()

    def catch(self):
        self.fetch_pending, self.state = False, "hidden"
        self.caught += 1

    def drop_beside(self, near):
        self.state, self.dropped = "resting", self.dropped + 1
        self.x, self.y = near[2] + 40, near[3] - 18


def make(ball_x=1500.0, ball_y=1022.0):
    clock, window = FakeClock(), FakeWindow()
    s = Settings()
    anim = AnimationController(lambda sprite, dy: None, clock=clock)
    motion = FakeMotion(window)
    b = PipBehavior(anim, motion, FakeSpeech(), FakeEffects(), window, UiMetrics(1.0),
                    rng=random.Random(3), clock=clock, settings=s)
    ball = FakeBall(clock, ball_x, ball_y)
    b.ball = ball
    return b, clock, window, motion, ball


def run(b, clock, motion, seconds, until=None):
    for _ in range(int(seconds / 0.05)):
        clock.t += 0.05
        b.anim.update(clock.t)
        motion.finish()
        b.update(clock.t)
        if until and until():
            return True
    return False


class ChaseTests(unittest.TestCase):
    def test_pip_hops_to_the_ball_catches_it_and_brings_it_back(self):
        b, clock, window, motion, ball = make()
        ball.throw()
        b.on_ball_released(1800)
        self.assertIs(b.state, State.CHASING)
        self.assertTrue(run(b, clock, motion, 20, until=lambda: ball.caught))
        self.assertGreater(motion.hops, 3)                    # took several hops to cross the screen
        self.assertTrue(run(b, clock, motion, 5, until=lambda: ball.dropped))
        self.assertTrue(run(b, clock, motion, 3, until=lambda: b.state is State.IDLE))
        self.assertFalse(ball.fetch_pending)
        self.assertIn("play_catch", b.speech.said)

    def test_chase_hops_are_bounded_and_head_the_right_way(self):
        b, clock, window, motion, ball = make(ball_x=1500.0)
        ball.throw()
        b.on_ball_released(1000)
        x0 = window.x
        run(b, clock, motion, 1.0, until=lambda: motion.hops >= 1)
        self.assertGreater(window.x, x0)                       # toward the ball
        self.assertLessEqual(window.x - x0, config.CHASE_HOP + 5)

    def test_cannot_catch_in_the_instant_after_release(self):
        b, clock, window, motion, ball = make(ball_x=170.0, ball_y=1000.0)   # right on top of Pip
        ball.throw()
        b.on_ball_released(0)
        run(b, clock, motion, 0.3)
        self.assertEqual(ball.caught, 0)
        self.assertTrue(run(b, clock, motion, 3, until=lambda: ball.caught))

    def test_grabbing_the_ball_cancels_the_chase(self):
        b, clock, window, motion, ball = make()
        ball.throw()
        b.on_ball_released(1000)
        run(b, clock, motion, 0.6)
        ball.fetch_pending = False                            # the Ball does this on grab
        b.on_ball_grab()
        self.assertIs(b.state, State.IDLE)
        self.assertFalse(motion.active)
        hops = motion.hops
        run(b, clock, motion, 2)
        self.assertEqual(motion.hops, hops)                    # no more chasing

    def test_gives_up_on_an_unreachable_ball(self):
        b, clock, window, motion, ball = make(ball_x=-900.0)   # off the left edge, can't get closer
        ball.throw()
        b.on_ball_released(1000)
        self.assertTrue(run(b, clock, motion, config.CHASE_GIVE_UP_S + 10, until=lambda: b.state is State.IDLE))
        self.assertFalse(ball.fetch_pending)
        self.assertIn("play_giveup", b.speech.said)

    def test_throw_while_sleeping_wakes_pip_who_then_chases(self):
        b, clock, window, motion, ball = make()
        b.state = State.SLEEPING
        b.anim.play("sleep", force=True)
        ball.throw()
        b.on_ball_released(1500)
        self.assertTrue(run(b, clock, motion, 5, until=lambda: b.state is State.CHASING))
        self.assertTrue(run(b, clock, motion, 20, until=lambda: ball.caught))

    def test_throw_while_busy_chases_once_free(self):
        b, clock, window, motion, ball = make()
        b.state = State.ACTION
        b.anim.play("dance", force=True, on_finish=b._to_idle)
        ball.throw()
        b.on_ball_released(1500)
        self.assertIsNot(b.state, State.CHASING)               # dancing: doesn't interrupt itself
        self.assertTrue(run(b, clock, motion, 10, until=lambda: b.state is State.CHASING))

    def test_no_sleeping_while_playing(self):
        b, clock, *_ = make()
        clock.t += 100000
        self.assertFalse(b._wants_sleep(clock.t))
        b.ball.active = False
        self.assertTrue(any(b._wants_sleep(clock.t + i * 100) for i in range(60)))

    def test_pip_nudges_for_another_throw_while_ball_rests(self):
        b, clock, window, motion, ball = make()
        b._next_nudge = clock.t + 1
        run(b, clock, motion, 3)
        self.assertIn("play_wait", b.speech.said)

    def test_ending_play_mid_chase_stops_pip(self):
        b, clock, window, motion, ball = make()
        ball.throw()
        b.on_ball_released(1000)
        run(b, clock, motion, 0.5)
        ball.active = False
        b.on_play_end()
        self.assertIs(b.state, State.IDLE)
        self.assertFalse(motion.active)


if __name__ == "__main__":
    unittest.main()
