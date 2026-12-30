"""Where the explosions of a cutscene are. (UpdateExplosions)

The game picks places at random, so they are different each time. These have the same rhythm.
"""

from collections.abc import Callable, Iterator
from random import Random

from ff4workshop.model.cutscene import RING, Effect
from ff4workshop.services.cutscenes.kinds import EXPLOSION_STAGES, Part

SPREADS = (0x7C, 0x3C, 0x1C, 0x0C)
"""How far apart explosions can be, in pixels."""
CALM_TIME = 32
"""An explosion takes so long, so no new ones begin that late."""
_TICK = 8
_STAGES = 4
_RING = (
    (0, -60), (23, -55), (42, -42), (55, -23), (60, 0), (55, 23), (42, 42), (23, 55),
    (0, 60), (-23, 55), (-42, 42), (-55, 23), (-60, 0), (-55, -23), (-42, -42), (-23, -55),
)  # fmt: skip
"""Places on a circle. (ExplosionPosTbl)"""


PLACE_TIME = 16
"""With several places, the next one is used after so many screens."""
Box = tuple[int, int, int, int]
"""The middle of the explosions on the screen, and how far they spread across and down."""


def places(effect: Effect) -> list[Box]:
    """All places of a group of explosions."""
    x, y, _, across, down, _, _, *more = effect.values
    return [(x, y, across, down), *zip(*[iter(more)] * 4, strict=True)]


def place_number(effect: Effect, time: int) -> int:
    """Which of its places new explosions use at a time."""
    return max(time - effect.start, 0) // PLACE_TIME % len(places(effect))


def last_new(effect: Effect) -> int:
    """From this moment on, no explosion begins."""
    return max(effect.end - CALM_TIME, effect.start + 1)


def blasts(
    effect: Effect, time: int, box_at: Callable[[int], Box]
) -> Iterator[tuple[int, int, tuple[Part, ...]]]:
    """The explosions at a time: where each one is, and its parts. Each stays where it began."""
    count, ring = effect.values[2], effect.values[6] & RING
    ticks = time // _TICK - (effect.start - 1) // _TICK
    calm = last_new(effect)
    for number in range(count):
        # They begin one after another, and each comes again after four ticks.
        passed = ticks - 1 - number % _STAGES
        if passed < 0:
            continue
        turn, stage = divmod(passed, _STAGES)
        born = ((time // _TICK) - stage) * _TICK
        if born >= calm:
            continue
        x, y, across, down = box_at(max(born, effect.start))
        if ring:
            # Each one that begins takes the next place, and every fourth begins at the same time.
            earlier = sum(other % _STAGES < number % _STAGES for other in range(count))
            place = turn * count + earlier + number // _STAGES
            right, below = _RING[place % len(_RING)]
        else:
            chance = Random(effect.start * 4096 + turn * 16 + number)
            right = (chance.randrange(256) & SPREADS[across]) - SPREADS[across] // 2
            below = (chance.randrange(256) & SPREADS[down]) - SPREADS[down] // 2
        yield x + right, y + below, EXPLOSION_STAGES[stage]
