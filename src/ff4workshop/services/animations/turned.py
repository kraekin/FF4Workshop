"""The background that the console can turn and make larger or smaller (mode 7).

World maps, space and the end credits use it. Every line of the screen can look at another part
of the map, so each one is worked out by itself.
"""

from dataclasses import dataclass
from functools import lru_cache

WIDTH, HEIGHT = 256, 224
SIZE = 1024
"""The map is that many pixels wide and high."""


@dataclass(frozen=True)
class Turned:
    matrix: bytes
    middle: tuple[int, int]
    scroll: tuple[int, int]
    outside: int
    """What is around the map: 0 and 1 for the map again, 2 for nothing, 3 for its first tile."""


@dataclass(frozen=True, eq=False)
class TurnedGround:
    """The background as it is on the screen."""

    pixels: bytes


@lru_cache(4)
def _map(video: tuple[bytes, ...]) -> tuple[bytes, bytes]:
    """The numbers of the tiles, and the pixels of all tiles."""
    data = b"".join(video)
    return data[0::2], data[1::2]


@lru_cache(2048)
def _row(tiles: bytes, pieces: bytes, line: int) -> bytes:
    """One line of the map, with an empty pixel after it."""
    return b"".join([pieces[at + line : at + line + 8] for at in [t << 6 for t in tiles]]) + b"\0"


@lru_cache(4096)
def _across(step: int, start: int, outside: int) -> tuple[int, ...]:
    """Which pixels of a line of the map are next to each other on the screen."""
    places = [start + step * x >> 8 for x in range(WIDTH)]
    if outside < 2:
        return tuple([x & SIZE - 1 for x in places])
    return tuple([x if 0 <= x < SIZE else SIZE for x in places])


def draw(video: tuple[bytes, ...], turned: Turned) -> TurnedGround:
    """The pixels of the screen. They are places among all colours, and 0 is clear."""
    tiles, pieces = _map(video[:16])
    (middle_x, middle_y), (right, down) = turned.middle, turned.scroll
    outside, left, lines = turned.outside, right - middle_x, []
    numbers = memoryview(turned.matrix).cast("h")
    for line in range(HEIGHT):
        a, b, c, d = numbers[line * 4 : line * 4 + 4]
        below = line + 1 + down - middle_y
        x = a * left + b * below + (middle_x << 8)
        y = c * left + d * below + (middle_y << 8)
        if c:
            lines.append(_slanted(tiles, pieces, (x, a, y, c), outside))
            continue
        y >>= 8
        if not 0 <= y < SIZE and outside >= 2:
            lines.append(bytes(WIDTH))
            continue
        y &= SIZE - 1
        row = _row(tiles[(y >> 3) * 128 : (y >> 3) * 128 + 128], pieces, (y & 7) * 8)
        lines.append(bytes(map(row.__getitem__, _across(a, x, outside))))
    return TurnedGround(b"".join(lines))


def _slanted(tiles: bytes, pieces: bytes, way: tuple[int, int, int, int], outside: int) -> bytes:
    x, right, y, down = way
    places = [(x + right * i >> 8, y + down * i >> 8) for i in range(WIDTH)]
    if outside < 2:
        places = [(x & SIZE - 1, y & SIZE - 1) for x, y in places]
    return bytes([
        pieces[tiles[(y >> 3) * 128 + (x >> 3)] << 6 | (y & 7) << 3 | x & 7]
        if 0 <= x < SIZE and 0 <= y < SIZE else 0
        for x, y in places
    ])  # fmt: skip
