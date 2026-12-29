"""Where the explosions of a cutscene are. (UpdateExplosions)

The game picks places at random, so they are different each time. These have the same rhythm.
"""

from collections.abc import Iterator
from random import Random

from ff4workshop.model.cutscene import Effect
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


def last_new(effect: Effect) -> int:
    """From this moment on, no explosion begins."""
    return max(effect.end - CALM_TIME, effect.start + 1)


def blasts(effect: Effect, time: int) -> Iterator[tuple[int, int, tuple[Part, ...]]]:
    """The explosions at a time: where each one is, and its parts."""
    x, y, count, across, down, _, ring = effect.values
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
        if ring:
            right, below = _RING[(turn * count + number) % len(_RING)]
        else:
            chance = Random(effect.start * 4096 + turn * 16 + number)
            right = (chance.randrange(256) & SPREADS[across]) - SPREADS[across] // 2
            below = (chance.randrange(256) & SPREADS[down]) - SPREADS[down] // 2
        yield x + right, y + below, EXPLOSION_STAGES[stage]
