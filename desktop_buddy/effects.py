"""Small floating effects (hearts, sleep Zs, a fly) drawn on Pip's canvas."""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Callable, Optional

Path = Callable[[float], tuple[float, float]]  # age (s) -> canvas (x, y)


@dataclass
class _Effect:
    item: int
    kind: str
    born: float
    life: float
    x: float
    y: float
    vx: float
    vy: float
    path: Optional[Path]


class EffectsLayer:
    def __init__(self, canvas, bank, clock: Callable[[], float] = time.monotonic) -> None:
        self._canvas = canvas
        self._bank = bank
        self._clock = clock
        self._effects: list[_Effect] = []

    def spawn(self, name: str, x: float, y: float, *, vx: float = 0.0, vy: float = -25.0,
              life: float = 1.1, path: Optional[Path] = None, kind: Optional[str] = None) -> None:
        """Spawn the image ``name`` at canvas position (x, y), drifting by (vx, vy) px/s."""
        item = self._canvas.create_image(x, y, image=self._bank.effect(name), anchor="center", tags=("fx",))
        self._effects.append(_Effect(item, kind or name, self._clock(), life, x, y, vx, vy, path))
        self._canvas.tag_raise("fx")

    def update(self, now: float) -> None:
        alive: list[_Effect] = []
        for fx in self._effects:
            age = now - fx.born
            if age >= fx.life:
                self._canvas.delete(fx.item)
                continue
            x, y = fx.path(age) if fx.path else (fx.x + fx.vx * age, fx.y + fx.vy * age)
            self._canvas.coords(fx.item, x, y)
            alive.append(fx)
        self._effects = alive

    def clear(self, kind: Optional[str] = None) -> None:
        keep: list[_Effect] = []
        for fx in self._effects:
            if kind is None or fx.kind == kind:
                self._canvas.delete(fx.item)
            else:
                keep.append(fx)
        self._effects = keep


# ----------------------------------------------------------------------------- ambient effects
@dataclass(frozen=True)
class EmitterSpec:
    """How one optional wardrobe effect spawns particles around Pip."""
    image: str
    interval: tuple[float, float]       # seconds between particles
    life: float
    vy: float = -20.0                   # px/s (negative = up)
    drift: float = 6.0                  # horizontal px/s (random sign)
    wobble: float = 0.0                 # sideways sine amplitude (px)
    area: str = "around"                # "around" the frog's outline, or "inside" its body


EMITTERS: dict[str, EmitterSpec] = {
    "hearts": EmitterSpec("heart", (1.8, 3.4), 1.7, vy=-22, drift=5, area="around"),
    "sparkles": EmitterSpec("sparkle", (0.45, 1.0), 0.75, vy=-4, drift=3, area="inside"),
    "bubbles": EmitterSpec("bubble", (1.0, 2.2), 2.4, vy=-17, drift=0, wobble=5, area="around"),
}


class EffectEmitter:
    """Spawns the active wardrobe effects on an ``EffectsLayer``.

    Purely cosmetic: particles are plain canvas items that never touch Pip's animation,
    movement or mouse handling. ``box`` returns the frog's (x0, y0, x1, y1) on the canvas.
    """

    def __init__(self, layer: EffectsLayer, box: Callable[[], tuple[float, float, float, float]],
                 rng, clock: Callable[[], float] = time.monotonic) -> None:
        self._layer, self._box, self._rng, self._clock = layer, box, rng, clock
        self._active: tuple[str, ...] = ()
        self._next: dict[str, float] = {}

    def set_active(self, names, enabled: bool = True) -> None:
        self._active = tuple(n for n in names if n in EMITTERS) if enabled else ()
        if not self._active:
            for kind in EMITTERS:
                self._layer.clear("fx_" + kind)

    def update(self, now: float) -> None:
        for name in self._active:
            spec = EMITTERS[name]
            if now < self._next.get(name, 0.0):
                continue
            self._next[name] = now + self._rng.uniform(*spec.interval)
            self._spawn(name, spec)

    def _spawn(self, name: str, spec: EmitterSpec) -> None:
        x0, y0, x1, y1 = self._box()
        r = self._rng
        w, h = x1 - x0, y1 - y0
        if spec.area == "inside":
            x, y = r.uniform(x0 + w * 0.15, x1 - w * 0.15), r.uniform(y0 + h * 0.1, y1 - h * 0.15)
        else:                                   # a point on the left/right/top of the frog
            side = r.choice(("l", "r", "t"))
            if side == "t":
                x, y = r.uniform(x0 + w * 0.2, x1 - w * 0.2), y0 + h * 0.05
            else:
                x, y = (x0 - w * 0.02 if side == "l" else x1 + w * 0.02), r.uniform(y0 + h * 0.2, y0 + h * 0.7)
        vx = r.uniform(-spec.drift, spec.drift)
        path = None
        if spec.wobble:
            phase = r.uniform(0, 6.28)
            path = lambda age, x=x, y=y, vx=vx, ph=phase: (
                x + vx * age + spec.wobble * math.sin(age * 3 + ph), y + spec.vy * age)
        self._layer.spawn(spec.image, x, y, vx=vx, vy=spec.vy, life=spec.life, path=path, kind="fx_" + name)
