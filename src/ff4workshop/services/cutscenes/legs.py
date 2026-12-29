"""The way between the points of a path, as the game moves along it.

The game adds a speed in 1/256 of a pixel on every screen. A steady way needs only a few speeds,
and one with a slow start and stop has a new speed every few screens. The preview counts in the
same way, so it is always right, and every point is reached exactly.
"""

from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache

from ff4workshop.model.cutscene import CameraKey, Key, Way

FINE = 256
START = FINE // 2
"""Things begin in the middle of a pixel."""
FASTEST = 0x7FFF
_CHUNK, _MOST_CHUNKS = 6, 16
"""A slow start and stop is made of steps of at least so many screens, and of so many steps."""


@dataclass(frozen=True, slots=True)
class Leg:
    """From this time on, move with this speed from this place."""

    at: int
    x: int
    y: int
    speed_x: int = 0
    speed_y: int = 0
    jump: bool = False
    """It is put there, instead of getting there."""

    def place(self, time: int) -> tuple[int, int]:
        passed = time - self.at
        return (self.x + self.speed_x * passed) >> 8, (self.y + self.speed_y * passed) >> 8


def _exactly(way: int, screens: int) -> Iterator[tuple[int, int]]:
    """Speeds for a way of whole 1/256 pixels. The rest is spread over the first screens."""
    speed, rest = divmod(way, screens)
    if rest:
        yield rest, speed + 1
    yield screens - rest, speed


def _speeds(way: Way, distance: int, screens: int) -> list[tuple[int, int]]:
    """How many screens to move with which speed, for one direction."""
    if way is not Way.SOFT:
        return list(_exactly(distance, screens))
    chunks = max(1, min(_MOST_CHUNKS, screens // _CHUNK))
    found, now, done = [], 0, 0
    for i in range(1, chunks):
        time = screens * i // chunks
        goal = distance * time * time * (3 * screens - 2 * time) // screens**3
        speed = (goal - now) // (time - done)
        found.append((time - done, speed))
        now += speed * (time - done)
        done = time
    return [*found, *_exactly(distance - now, screens - done)]


def _between(a: Key | CameraKey, b: Key | CameraKey, jump: bool) -> Iterator[Leg]:
    screens = b.time - a.time
    x, y = a.x * FINE + START, a.y * FINE + START
    ways = [_speeds(a.way, (q - p) * FINE, screens) for p, q in ((a.x, b.x), (a.y, b.y))]
    changes: dict[int, list[int | None]] = {}
    for i, way in enumerate(ways):
        at = 0
        for length, speed in way:
            changes.setdefault(at, [None, None])[i] = speed
            at += length
    speeds, last = [0, 0], 0
    for at in sorted(changes):
        x, y = x + speeds[0] * (at - last), y + speeds[1] * (at - last)
        speeds = [old if new is None else new for old, new in zip(speeds, changes[at], strict=True)]
        yield Leg(a.time + at, x, y, *speeds, jump and at == 0)
        last = at


def _is_jump(a: Key | CameraKey, b: Key | CameraKey) -> bool:
    """Whether it stays where it is until the next point. Too fast for the game looks the same."""
    if a.way is Way.WAIT:
        return True
    farthest = max(abs(b.x - a.x), abs(b.y - a.y))
    # A slow start needs up to one and a half times the speed.
    return farthest * FINE * 2 > FASTEST * (b.time - a.time)


@lru_cache(1024)
def legs(keys: tuple[Key, ...] | tuple[CameraKey, ...]) -> tuple[Leg, ...]:
    """The whole path. The first one is always a jump, and the last one stands still."""
    result, jump = [], True
    for a, b in zip(keys, keys[1:], strict=False):
        if _is_jump(a, b):
            result.append(Leg(a.time, a.x * FINE + START, a.y * FINE + START, jump=jump))
            jump = True
        else:
            result += _between(a, b, jump)
            jump = False
    last = keys[-1]
    result.append(Leg(last.time, last.x * FINE + START, last.y * FINE + START, jump=jump))
    return tuple(result)


def place_on(keys: tuple[Key, ...] | tuple[CameraKey, ...], time: int) -> tuple[int, int]:
    """Where it is at a time. Before the first point, it is there already."""
    path = legs(keys)
    at = bisect_right(path, time, key=lambda leg: leg.at) - 1
    return path[at].place(time) if at >= 0 else path[0].place(path[0].at)
