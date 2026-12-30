"""Things that fly in a circle, such as the lights of the Bomb Ring.

How they move comes from the everything8215/ff4 disassembly (field/special.asm, GPL-3.0). In a
spiral, each one is a little ahead of the next. In a knot, they go up and down more slowly than to
the sides, and in groups of four of which the first one leads. (_00da21 and Special_08)

The game works out their places itself, so this counts in the same way as patches/cutscenes.asm:
a pixel and an angle have 256 parts, and a circle has 256 angles.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from math import pi, sin

from ff4workshop.model.cutscene import KNOT, Actor, Cutscene, Effect, Key, Kind
from ff4workshop.services.cutscenes.kinds import FIRE

FARTHEST = 255
"""How far from the middle lights can be, in pixels."""
MOST_LIGHTS = 16
_FINE, _CIRCLE = 256, 256
_SPIRAL_STEP = 8
"""Each light of a spiral turns by so many parts of a turn more than the one before."""
_GROUP, _BEHIND = 4, 2
_TRAIL = FIRE
_SINES = tuple(round(sin(i * pi / 128) * 255) for i in range(128))


@dataclass(frozen=True, slots=True)
class Circle:
    """Where lights are at one moment, or how that changes with each screen."""

    far: int
    across: int
    down: int
    more: int
    """How much further each light has turned than the one before."""

    def after(self, speed: "Circle", time: int) -> "Circle":
        return Circle(
            self.far + speed.far * time, self.across + speed.across * time,
            self.down + speed.down * time, self.more + speed.more * time,
        )  # fmt: skip


@lru_cache(64)
def circles(effect: Effect) -> tuple[Circle, Circle]:
    """Where it begins, and the speed."""
    style, _, _, _, _, _, first, last, turn = effect.values
    by = int((last - first) * _FINE / max(effect.length, 1))
    if style == KNOT:
        start = Circle(first * _FINE, 4 * turn * _FINE, (3 * turn + _CIRCLE // 2) * _FINE, 0)
        return start, Circle(by, 4 * _FINE, 3 * _FINE, 0)
    angle = 2 * turn * first * _FINE
    start = Circle(
        first * _FINE, angle, angle + _CIRCLE // 4 * _FINE, turn * first * _FINE // _SPIRAL_STEP
    )
    return start, Circle(by, 2 * turn * by, 2 * turn * by, turn * by // _SPIRAL_STEP)


def ahead(effect: Effect, number: int) -> tuple[int, int]:
    """Two angles that a light always has more, across and down."""
    if effect.values[0] != KNOT:
        return 0, 0
    own = number // _GROUP * 64 + (_GROUP - 1 - number % _GROUP) * _BEHIND
    return 3 * own % _CIRCLE, 2 * own % _CIRCLE


@dataclass(frozen=True, slots=True)
class Light:
    """One of them. It looks like an object of the cutscene."""

    effect: Effect
    number: int
    actor: Actor

    def place(self, time: int) -> tuple[int, int] | None:
        """Where it is on the screen, or None if it is not there."""
        effect = self.effect
        if not effect.start <= time < effect.end:
            return None
        start, speed = circles(effect)
        now = start.after(speed, time - effect.start)
        right, below = ahead(effect, self.number)
        far = now.far // _FINE & 0xFF
        across = (now.across + now.more * self.number) // _FINE + right
        down = (now.down + now.more * self.number) // _FINE + below
        return effect.values[1] + _turned(across, far), effect.values[2] + _turned(down, far)


def _turned(angle: int, far: int) -> int:
    size = _SINES[angle & 0x7F] * far >> 8
    return -size if angle & 0x80 else size


@lru_cache(64)
def lights_of(effect: Effect) -> tuple[Light, ...]:
    style, _, _, look, colours, count, *_ = effect.values
    result = []
    for number in range(count):
        kind = _TRAIL if style == KNOT and number % _GROUP else look
        actor = Actor(kind, colours, (Key(effect.start, 0, 0),), effect.end)
        result.append(Light(effect, number, actor))
    return tuple(result)


def lights(scene: Cutscene) -> Iterator[Light]:
    """All of them, those that begin first in front."""
    found = [effect for effect in scene.effects if effect.kind is Kind.LIGHTS]
    for effect in sorted(found, key=lambda one: one.start):
        yield from lights_of(effect)
