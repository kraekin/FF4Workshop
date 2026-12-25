"""How the cursor goes from one monster of a battle to the next. The game has it stored."""

from collections.abc import Sequence

MOST = 8
"""Monsters in one battle."""
_NONE = 0x0F
_UP, _DOWN, _LEFT, _RIGHT = (0, -1), (0, 1), (-1, 0), (1, 0)
_SIDEWAYS = 2
"""How much more a step to the side counts than one in the wanted direction."""


def cursor_paths(centres: Sequence[tuple[float, float]]) -> bytes:
    """For each monster, the ones that the cursor goes to in every direction.

    To the right of the last one are the characters, which the game does by itself.
    """
    result = bytearray()
    for here in centres:
        down, up, left, right = (
            _next(centres, here, way) for way in (_DOWN, _UP, _LEFT, _RIGHT)
        )  # fmt: skip
        result += bytes((up << 4 | down, left << 4 | right))
    return bytes(result) + bytes((0xFF,)) * (2 * (MOST - len(centres)))


def _next(centres: Sequence[tuple[float, float]], here: tuple[float, float], way) -> int:
    best, found = None, _NONE
    for number, there in enumerate(centres):
        x, y = there[0] - here[0], there[1] - here[1]
        ahead = x * way[0] + y * way[1]
        aside = abs(x * way[1] + y * way[0])
        if ahead <= 0 or aside > ahead * _SIDEWAYS:
            continue
        distance = ahead + aside * _SIDEWAYS
        if best is None or distance < best:
            best, found = distance, number
    return found
