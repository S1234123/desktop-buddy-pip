"""The play ball: pixel-art art, simple physics, and a draggable transparent window.

* ``BallPhysics`` is pure maths (gravity, bounces off the floor/walls/ceiling, rolling friction),
  so it can be unit-tested without Tk.
* ``throw_velocity`` turns recent pointer samples into the release velocity, so a flick of the
  mouse throws the ball with matching momentum.
* ``Ball`` owns the small frameless window. Drag it with the mouse and let go to throw it; right-click
  puts it away. Pip's chase/catch decisions live in ``behavior.py``; the ball only reports events.

States: ``hidden`` | ``held`` (being dragged) | ``flying`` (physics running) | ``resting``.
"""
from __future__ import annotations

import math
import time
import tkinter as tk
from collections import deque
from dataclasses import dataclass
from typing import Callable, Optional

from . import config, winapi
from .config import UiMetrics
from .placeholder import Pixmap
from .sprites import pixmap_to_photo
from .window import configure_overlay

Rect = tuple[int, int, int, int]
Sample = tuple[float, float, float]            # (time, x, y)

# ----------------------------------------------------------------------------- art and styles
OUTLINE, WHITE = "#3a2d3f", "#fff4e6"
RED, SHADE = "#e8504f", "#b92f3a"
BALL_PX = 12                                   # art size in art pixels
_FRAMES = 4                                    # spin frames per rotation period


@dataclass(frozen=True)
class BallStyle:
    """One unlockable ball: how it looks as it spins, and a little physical personality."""
    colour_at: Callable[[float, float, float, float], str]   # (dx, dy, distance, theta) -> colour inside the disc
    period: float = math.pi                    # rotation after which the art repeats (frames cover one period)
    gravity: float = 1.0                       # x normal gravity (1.0 = normal)
    bounce: float = 0.62                       # floor bounciness
    drag: float = 0.25                         # air drag
    highlight: Optional[tuple[str, str]] = None   # (body colour, light colour) for a small shine


def _rot(dx: float, dy: float, theta: float) -> tuple[float, float]:
    """(u, v): the pixel's coordinates in axes rotated by ``theta``."""
    ct, st = math.cos(theta), math.sin(theta)
    return dx * st - dy * ct, dx * ct + dy * st


def _red(dx, dy, d, th):                       # red with a white band
    return WHITE if abs(_rot(dx, dy, th)[0]) < 1.1 else (SHADE if dx + dy > 2.6 else RED)


def _tennis(dx, dy, d, th):                    # yellow-green with a wavy white seam
    u, v = _rot(dx, dy, th)
    if abs(u - 1.7 * math.sin(v * 0.62)) < 0.8:
        return WHITE
    return "#b5c824" if dx + dy > 2.6 else "#d9ec3c"


def _beach(dx, dy, d, th):                     # red / yellow / blue panels around a white pole
    if d < 1.3:
        return "#ffffff"
    sector = int(((math.atan2(dy, dx) - th) % math.tau) / (math.tau / 6))
    return ("#ff5d5d", "#ffd84d", "#4da3ff")[sector % 3]


def _soccer(dx, dy, d, th):                    # white with dark patches
    patches = [(0.0, 0.0, 1.8)] + [(4.1 * math.cos(th + k * math.tau / 3), 4.1 * math.sin(th + k * math.tau / 3), 1.5)
                                   for k in range(3)]
    if any(math.hypot(dx - px, dy - py) < r for px, py, r in patches):
        return "#2b2b3a"
    return "#d6d6e4" if dx + dy > 2.6 else "#f6f6f6"


def _basketball(dx, dy, d, th):                # orange with black seams
    u, v = _rot(dx, dy, th)
    ct, st = math.cos(th), math.sin(th)
    arcs = min(abs(math.hypot(dx - sgn * 7.2 * ct, dy - sgn * 7.2 * st) - 6.1) for sgn in (-1, 1))
    if abs(u) < 0.5 or arcs < 0.5:                 # one straight seam and two curved ones
        return "#4a2a14"
    return "#c96a1a" if dx + dy > 2.6 else "#f08a2c"


def _golden(dx, dy, d, th):                    # shiny gold with sparkles
    for sgn in (-1, 1):
        sx, sy = sgn * 2.9 * math.cos(th), sgn * 2.9 * math.sin(th)
        if abs(dx - sx) + abs(dy - sy) < 1.25:
            return "#ffffff"
    if abs(_rot(dx, dy, th)[0]) < 0.9:
        return "#fff1a8"
    return "#e0a82e" if dx + dy > 2.6 else "#ffd34d"


BALL_STYLES: dict[str, BallStyle] = {
    "ball_red": BallStyle(_red, highlight=(RED, "#ff9a96")),
    "ball_tennis": BallStyle(_tennis, bounce=0.7, highlight=("#d9ec3c", "#f2ff8a")),
    "ball_beach": BallStyle(_beach, period=math.tau / 3, gravity=0.55, bounce=0.7, drag=0.9),   # light and floaty
    "ball_soccer": BallStyle(_soccer, period=math.tau / 3, bounce=0.64),
    "ball_basket": BallStyle(_basketball, bounce=0.8, highlight=("#f08a2c", "#ffc27a")),         # extra bouncy
    "ball_golden": BallStyle(_golden, gravity=1.15, bounce=0.6),                                  # heavy and shiny
}
DEFAULT_BALL = "ball_red"


def ball_pixmap(theta: float, style_id: str = DEFAULT_BALL) -> Pixmap:
    """The ball of the given style, rotated by ``theta`` (spinning = cycling through the frames)."""
    st = BALL_STYLES.get(style_id, BALL_STYLES[DEFAULT_BALL])
    c = BALL_PX / 2
    g: Pixmap = [[None] * BALL_PX for _ in range(BALL_PX)]
    for y in range(BALL_PX):
        for x in range(BALL_PX):
            dx, dy = x + 0.5 - c, y + 0.5 - c
            d = math.hypot(dx, dy)
            if d <= 5.9:
                g[y][x] = OUTLINE if d > 4.9 else st.colour_at(dx, dy, d, theta)
    if st.highlight:
        for hx, hy in ((3, 3), (4, 3), (3, 4)):
            if g[hy][hx] == st.highlight[0]:
                g[hy][hx] = st.highlight[1]
    return g


def ball_frames(style_id: str) -> list[Pixmap]:
    period = BALL_STYLES.get(style_id, BALL_STYLES[DEFAULT_BALL]).period
    return [ball_pixmap(period * i / _FRAMES, style_id) for i in range(_FRAMES)]


# ----------------------------------------------------------------------------- physics
@dataclass
class BallPhysics:
    """Position is the ball's centre in screen pixels; ``f`` is the DPI scale factor."""
    r: float
    f: float = 1.0
    x: float = 0.0
    y: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    angle: float = 0.0
    gravity_mult: float = 1.0
    floor_bounce: float = 0.62
    air_drag: float = 0.25

    GRAVITY = 2600.0           # px/s^2 (at f=1)
    WALL_BOUNCE = 0.72
    ROLL_FRICTION = 650.0      # px/s^2 while on the floor
    MIN_BOUNCE = 140.0         # below this vertical speed the ball stops bouncing
    REST_SPEED = 14.0
    MAX_SPEED = 5200.0

    def throw(self, vx: float, vy: float) -> None:
        speed = math.hypot(vx, vy)
        cap = self.MAX_SPEED * self.f
        if speed > cap:
            vx, vy = vx * cap / speed, vy * cap / speed
        self.vx, self.vy = vx, vy

    def on_floor(self, work: Rect) -> bool:
        return self.y >= work[3] - self.r - 0.5

    def step(self, dt: float, monitor: Rect, work: Rect) -> bool:
        """Advance ``dt`` seconds. Returns True once the ball has come to rest on the floor."""
        f = self.f
        self.vy += self.GRAVITY * self.gravity_mult * f * dt
        self.vx *= max(0.0, 1.0 - self.air_drag * dt)
        self.x += self.vx * dt
        self.y += self.vy * dt
        floor, ceil = work[3] - self.r, monitor[1] + self.r
        left, right = monitor[0] + self.r, monitor[2] - self.r
        if self.y >= floor:
            self.y = floor
            if self.vy > 0:
                bounced = -self.vy * self.floor_bounce
                self.vy = bounced if abs(bounced) > self.MIN_BOUNCE * f else 0.0
        if self.y <= ceil:
            self.y = ceil
            self.vy = abs(self.vy) * self.WALL_BOUNCE
        if self.x <= left:
            self.x, self.vx = left, abs(self.vx) * self.WALL_BOUNCE
        elif self.x >= right:
            self.x, self.vx = right, -abs(self.vx) * self.WALL_BOUNCE
        if self.on_floor(work) and self.vy == 0.0:      # rolling on the floor
            drag = self.ROLL_FRICTION * f * dt
            self.vx = 0.0 if abs(self.vx) <= drag else self.vx - math.copysign(drag, self.vx)
        self.angle += self.vx / self.r * dt
        return (self.on_floor(work) and abs(self.vx) < self.REST_SPEED * f
                and abs(self.vy) < self.REST_SPEED * f)


def throw_velocity(samples: list[Sample], release_time: float, window: float = 0.1) -> tuple[float, float]:
    """Release velocity (px/s) from pointer samples: the movement over the last ``window`` seconds.

    If the pointer has been still for a moment before release (stale samples) the ball is just dropped.
    """
    recent = [s for s in samples if release_time - s[0] <= window]
    if len(recent) < 2:
        return 0.0, 0.0
    (t0, x0, y0), (t1, x1, y1) = recent[0], recent[-1]
    if release_time - t1 > 0.06 or t1 - t0 < 0.01:
        return 0.0, 0.0
    return (x1 - x0) / (t1 - t0), (y1 - y0) / (t1 - t0)


# ----------------------------------------------------------------------------- window
class Ball:
    def __init__(self, root: tk.Tk, metrics: UiMetrics, clock: Callable[[], float] = time.monotonic,
                 style_id: str = DEFAULT_BALL) -> None:
        self.root, self._clock = root, clock
        self.f = metrics.factor
        self.scale = max(2, int(2.5 * self.f + 0.5))
        self.d = BALL_PX * self.scale
        self.phys = BallPhysics(r=self.d / 2, f=self.f)
        self.style_id = style_id if style_id in BALL_STYLES else DEFAULT_BALL
        self._frames = []
        self._frame = 0
        self.state = "hidden"
        self.active = False                    # a play session is on (the ball may be hidden while Pip holds it)
        self.fetch_pending = False             # thrown and not yet caught: Pip should go and get it
        self.released_at = 0.0
        self.last_activity = clock()
        self.topmost = True
        # callbacks set by the app / behaviour
        self.on_grab: Callable[[], None] = lambda: None
        self.on_release: Callable[[float], None] = lambda speed: None
        self.on_dismiss: Callable[[], None] = lambda: None

        self.win = tk.Toplevel(root)
        self.win.withdraw()
        configure_overlay(self.win)
        self.canvas = tk.Canvas(self.win, width=self.d, height=self.d, bg=config.TRANSPARENT_KEY,
                                highlightthickness=0, bd=0)
        self.canvas.pack()
        self._img = self.canvas.create_image(0, 0, anchor="nw")
        self.set_style(self.style_id)
        self._last_geo: Optional[tuple[int, int]] = None
        self._last_step = clock()
        self._samples: deque[Sample] = deque(maxlen=10)
        self._grab = (0.0, 0.0)
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<ButtonPress-3>", lambda e: self.on_dismiss())
        self.canvas.configure(cursor="hand2")

    def set_style(self, style_id: str) -> None:
        """Switch to another ball design (also changes how it bounces); safe to call while it is out."""
        style_id = style_id if style_id in BALL_STYLES else DEFAULT_BALL
        if style_id == self.style_id and self._frames:
            return
        self.style_id = style_id
        st = BALL_STYLES[self.style_id]
        self._frames = [pixmap_to_photo(self.root, pix, self.scale) for pix in ball_frames(self.style_id)]
        self.phys.gravity_mult, self.phys.floor_bounce, self.phys.air_drag = st.gravity, st.bounce, st.drag
        self._frame = 0
        self.canvas.itemconfigure(self._img, image=self._frames[0])

    # -- geometry helpers -------------------------------------------------------------
    @property
    def x(self) -> float: return self.phys.x
    @property
    def y(self) -> float: return self.phys.y
    @property
    def r(self) -> float: return self.phys.r

    def _screen(self) -> Rect:
        return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()

    def _areas(self) -> tuple[Rect, Rect]:
        return winapi.monitor_areas_at(int(self.phys.x), int(self.phys.y), self._screen())

    def _place(self) -> None:
        pos = (round(self.phys.x - self.phys.r), round(self.phys.y - self.phys.r))
        if pos != self._last_geo:
            self._last_geo = pos
            self.win.geometry(f"{self.d}x{self.d}+{pos[0]}+{pos[1]}")

    def _show(self) -> None:
        self._place()
        self.win.deiconify()
        winapi.make_overlay(self.win)
        self._raise()

    def _raise(self) -> None:
        self.win.lift() if self.topmost else self.win.lift(self.root)

    def set_topmost(self, flag: bool) -> None:
        self.topmost = flag
        self.win.attributes("-topmost", flag)

    def rect(self) -> Rect:
        r = self.phys.r
        return int(self.x - r), int(self.y - r), int(self.x + r), int(self.y + r)

    # -- lifecycle ---------------------------------------------------------------------
    def start_session(self, near: Rect) -> None:
        """Bring the ball out next to Pip (``near`` is Pip's on-screen rectangle) and let it drop."""
        self.active = True
        self.fetch_pending = False
        self.drop_beside(near, toss=False)

    def drop_beside(self, near: Rect, toss: bool = True) -> None:
        """Place the ball at Pip's feet on the side with more room; ``toss`` pops it up playfully."""
        monitor, _ = winapi.monitor_areas_at((near[0] + near[2]) // 2, (near[1] + near[3]) // 2, self._screen())
        side = 1 if (monitor[2] - near[2]) >= (near[0] - monitor[0]) else -1
        gap = self.phys.r + self.d * 0.3
        self.phys.x = (near[2] + gap) if side > 0 else (near[0] - gap)
        self.phys.y = near[3] - self.phys.r
        self.phys.vx = side * 180.0 * self.f if toss else 0.0
        self.phys.vy = -820.0 * self.f if toss else 0.0
        self.fetch_pending = False
        self.state = "flying"
        self._last_step = self._clock()
        self.touch()
        self._show()

    def catch(self) -> None:
        """Pip has the ball: hide it (the session stays active)."""
        self.fetch_pending = False
        self.state = "hidden"
        self.win.withdraw()

    def end_session(self) -> None:
        self.active = False
        self.fetch_pending = False
        self.state = "hidden"
        self.win.withdraw()

    def touch(self) -> None:
        self.last_activity = self._clock()

    def idle_for(self, now: float) -> float:
        return now - self.last_activity

    # -- physics tick ------------------------------------------------------------------
    def update(self, now: float) -> None:
        if self.state != "flying":
            self._last_step = now
            return
        dt = min(now - self._last_step, 0.05)
        self._last_step = now
        if dt <= 0:
            return
        monitor, work = self._areas()
        if self.phys.step(dt, monitor, work):
            self.phys.vx = self.phys.vy = 0.0
            self.state = "resting"
            self.touch()
        self._spin()
        self._place()
        self._raise()

    def _spin(self) -> None:
        idx = int(self.phys.angle / (BALL_STYLES[self.style_id].period / _FRAMES)) % _FRAMES
        if idx != self._frame:
            self._frame = idx
            self.canvas.itemconfigure(self._img, image=self._frames[idx])

    # -- mouse: drag to throw -------------------------------------------------------------
    def _press(self, e) -> None:
        self.state = "held"
        self.fetch_pending = False
        self._grab = (e.x_root - self.phys.x, e.y_root - self.phys.y)
        self._samples.clear()
        self._samples.append((self._clock(), float(e.x_root), float(e.y_root)))
        self.phys.vx = self.phys.vy = 0.0
        self.touch()
        self.on_grab()

    def _motion(self, e) -> None:
        if self.state != "held":
            return
        self.phys.x, self.phys.y = e.x_root - self._grab[0], e.y_root - self._grab[1]
        self._samples.append((self._clock(), float(e.x_root), float(e.y_root)))
        self._place()
        self._raise()

    def _release(self, e) -> None:
        if self.state != "held":
            return
        now = self._clock()
        vx, vy = throw_velocity(list(self._samples), now)
        self.phys.throw(vx, vy)
        self.state = "flying"
        self._last_step = now
        self.released_at = now
        self.fetch_pending = True
        self.touch()
        self.on_release(math.hypot(self.phys.vx, self.phys.vy))
