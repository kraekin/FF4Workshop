"""Turning a path into speeds.

The game moves things by a speed in 1/256 of a pixel. A path is cut into as few pieces as needed
for every place to be exactly right.
"""

from dataclasses import dataclass, replace

from ff4workshop.services.cutscenes.legs import FASTEST, FINE, START

_FASTEST = FASTEST
_FARTHEST = _FASTEST // FINE
"""How many pixels a speed is surely enough for."""


@dataclass(frozen=True, slots=True)
class Piece:
    """From this moment on, move with this speed."""

    at: int
    speed: int
    jump: bool = False
    """Too far for a speed, so it has to be put there."""


def fit(places: list[int]) -> list[Piece]:
    """The first piece is always there. It counts from the first place."""
    result: list[Piece] = []
    at, now, jump = 0, places[0] * FINE + START, True
    while True:
        low, high, end = -_FASTEST, _FASTEST, at
        for time in range(at + 1, len(places)):
            steps, first = time - at, places[time] * FINE
            lowest = max(low, -((now - first) // steps))
            highest = min(high, (first + FINE - 1 - now) // steps)
            if lowest > highest:
                break
            low, high, end = lowest, highest, time
        if end == at:
            if at + 1 < len(places):  # Even the next place is too far.
                result.append(Piece(at, 0, jump))
                at, jump = at + 1, True
                now = places[at] * FINE + START
                continue
            if jump:
                result.append(Piece(at, 0, True))
            return result
        speed = min(max((low + high) // 2, low), high)
        result.append(Piece(at, speed, jump))
        now += speed * (end - at)
        at, jump = end, False
        if end == len(places) - 1:
            return result


def fit_both(places: list[tuple[int, int]]) -> tuple[list[Piece], list[Piece]]:
    """Both directions. If one of them is too far for a speed, both begin again there."""
    starts = [0]
    for time in range(1, len(places)):
        (old_x, old_y), (x, y) = places[time - 1], places[time]
        if max(abs(x - old_x), abs(y - old_y)) > _FARTHEST:
            starts.append(time)
    across: list[Piece] = []
    down: list[Piece] = []
    for start, end in zip(starts, [*starts[1:], len(places)], strict=True):
        for i, result in enumerate((across, down)):
            pieces = fit([place[i] for place in places[start:end]])
            result += [replace(piece, at=piece.at + start) for piece in pieces]
    return across, down


def follow(pieces: list[Piece], places: list[int]) -> list[int]:
    """What the game makes of it, to check the result."""
    result, speeds, now, speed = [], {piece.at: piece for piece in pieces}, 0, 0
    for time, place in enumerate(places):
        now += speed
        if piece := speeds.get(time):
            speed = piece.speed
            if piece.jump:
                now = place * FINE + START
        result.append(now >> 8)
    return result
