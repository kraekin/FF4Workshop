"""The pictures of the weather, and those that can appear above someone.

They are drawn here, because the game has none. The weather is a square of 128 pixels that
repeats, on a layer that has three colours. extras.asm moves it and sets the colours.
"""

import math
import random
from functools import cache

from ff4workshop.codecs.graphics import pack_tiles

SIZE = 128
_TILE = 8
RAIN, SNOW, FOG = 1, 2, 3
WEATHER = ("None", "Rain", "Snow", "Fog")
MARKS = ("!", "?", "...", "Heart", "Music note", "Zzz")
_BAYER = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))


def _spread(chance: random.Random, count: int) -> list[tuple[int, int]]:
    """Places without holes or clumps, as real chance would make them."""
    side = SIZE / count
    return [
        (int((x + chance.random()) * side), int((y + chance.random()) * side))
        for y in range(count)
        for x in range(count)
    ]


def _rain(pixels: list[bytearray]) -> None:
    """Drops that lean the way they fall: one to the left for three down."""
    chance = random.Random(4)
    for x, y in _spread(chance, 6):
        length = chance.randint(7, 15)
        near = chance.random() < 0.4
        for step in range(length):
            colour = 1 if near and step > length // 2 else 2 if step > length // 3 else 3
            pixels[(y + step) % SIZE][(x - step // 3) % SIZE] = colour


def _snow(pixels: list[bytearray]) -> None:
    chance = random.Random(12)
    small, middle = ((0, 0, 2),), ((0, 0, 1), (1, 0, 2), (0, 1, 2), (1, 1, 3))
    large = ((1, 0, 2), (0, 1, 2), (1, 1, 1), (2, 1, 2), (1, 2, 3))
    for flake, count in ((small, 5), (middle, 4), (large, 3)):
        for x, y in _spread(chance, count):
            for dx, dy, colour in flake:
                pixels[(y + dy) % SIZE][(x + dx) % SIZE] = colour


def _fog(pixels: list[bytearray]) -> None:
    """Soft clouds from waves that fit into the square, so that no edge can be seen."""
    chance = random.Random(3)
    waves = [
        (across, down, chance.random() * math.tau, 1 / (across + abs(down)))
        for across, down in ((1, 0), (0, 2), (1, 1), (2, 1), (1, 3), (3, 2), (2, 4), (4, 3), (5, 5))
        for down in (down, -down)
    ]
    most = sum(abs(size) for *_, size in waves) * 0.42
    for y in range(SIZE):
        for x in range(SIZE):
            height = sum(
                size * math.sin((x * across + y * down) * math.tau / SIZE + start)
                for across, down, start, size in waves
            )
            level = (height / most + 1) * 1.5
            level += (_BAYER[y % 4][x % 4] / 16 - 0.5) * 0.9
            pixels[y][x] = min(3, max(0, round(level)))


@cache
def weather_pixels(kind: int) -> tuple[bytes, ...]:
    """The rows of the picture, with the colours 0 to 3. Nothing is seen where it is 0."""
    pixels = [bytearray(SIZE) for _ in range(SIZE)]
    {RAIN: _rain, SNOW: _snow, FOG: _fog}[kind](pixels)
    return tuple(map(bytes, pixels))


def _tiles(rows: tuple[bytes, ...]) -> bytes:
    """The same pixels, one tile after the other."""
    return b"".join(
        rows[y + line][x : x + _TILE]
        for y in range(0, len(rows), _TILE)
        for x in range(0, len(rows[0]), _TILE)
        for line in range(_TILE)
    )


@cache
def weather_picture(kind: int) -> bytes:
    """As the console wants it, with 16 bytes for each tile."""
    return pack_tiles(_tiles(weather_pixels(kind)), 2)


_BUBBLE = """
..############..
.#oooooooooooo#.
#oooooooooooooo#
#oooooooooooooo#
#oooooooooooooo#
#oooooooooooooo#
#oooooooooooooo#
#oooooooooooooo#
#oooooooooooooo#
#oooooooooooooo#
#oooooooooooooo#
.#oooooooooooo#.
..####oooo####..
.....#oooo#.....
......#oo#......
.......##.......
"""
_INSIDE = (
    """
......xx......
......xx......
......xx......
......xx......
......xx......
..............
......xx......
......xx......
""",
    """
.....####.....
....##..##....
........##....
.......##.....
......##......
..............
......##......
......##......
""",
    """
..............
..............
..............
..............
..##..##..##..
..##..##..##..
..............
..............
""",
    """
...xxx..xxx...
..xxxxxxxxxx..
..xxxxxxxxxx..
..xxxxxxxxxx..
...xxxxxxxx...
....xxxxxx....
.....xxxx.....
......xx......
""",
    """
......####....
......#..#....
......#..#....
......#..#....
...####..###..
..#####.####..
..#####.####..
...###...##...
""",
    """
.....#####....
........#.....
.......#......
..###.#####...
....#.........
...#..........
..###.........
..............
""",
)
_COLOURS = {".": 0, "o": 8, "#": 9, "x": 10}
"""White, dark and red. The colours 8 to 15 of the characters are free."""


@cache
def mark_pixels(which: int) -> tuple[bytes, ...]:
    """The 16 rows of a picture in its bubble."""
    rows = [bytearray(_COLOURS[letter] for letter in row) for row in _BUBBLE.split()]
    for y, row in enumerate(_INSIDE[which].split()):
        for x, letter in enumerate(row):
            if letter != ".":
                rows[y + 2][x + 1] = _COLOURS[letter]
    return tuple(map(bytes, rows))


def mark_picture(which: int) -> bytes:
    return pack_tiles(_tiles(mark_pixels(which)), 4)
