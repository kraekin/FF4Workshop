"""What was on the screen at one moment, and how to put it together from its layers.

The game's own code decides what it shows. A shot keeps what that left in the memory for
pictures, and the layers of a shot are plain pixels that the window can draw.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from itertools import groupby

from ff4workshop.codecs.graphics import unpack_tiles
from ff4workshop.services.animations.turned import Turned, TurnedGround, draw
from ff4workshop.simulator.cpu import Cpu

WIDTH, HEIGHT = 256, 224
BLOCK = 0x800
"""Bytes. The memory for pictures is kept in blocks, so that shots share what stays the same."""
_LINE = 4
"""Bytes for where a layer is on one line: two for each direction."""
BACKDROP = 5
SPRITES = 4


@dataclass(frozen=True)
class Shot:
    video: tuple[bytes, ...]
    colours: bytes
    sprites: bytes
    scroll: tuple[bytes, bytes, bytes]
    """For each of the three backgrounds, where it is on every line."""
    mixing: bytes
    """For every line, what the colour below changes."""
    fixed: tuple[int, int, int]
    """The colour that is added to layers or taken away from them."""
    ports: bytes
    """What the game last wrote to the picture hardware, $2100 to $213F."""
    step: tuple[int, int] | None = None
    """Where the script that runs is in the ROM, and which of its bytes is the picture's step."""

    sounds: tuple[tuple[int, int], ...] = ()
    """The sounds that start with it, and from how far right each one comes."""
    turned: Turned | None = None
    """How the only background is turned, if the console shows it that way."""
    window: bytes = b""
    """Between which places each line shows something, or nothing. Battles do without it."""

    def port(self, address: int) -> int:
        return self.ports[address - 0x2100]

    @property
    def brightness(self) -> int:
        value = self.port(0x2100)
        return 0 if value & 0x80 else value & 15


class Camera:
    """Takes shots of a running game."""

    def __init__(self) -> None:
        self._video: list[bytes] = []

    def forget(self) -> None:
        self._video = []

    def take(self, cpu: Cpu, step: tuple[int, int] | None = None) -> Shot:
        if not self._video:
            cpu.changed_video.update(range(len(cpu.vram) // BLOCK))
            self._video = [b""] * (len(cpu.vram) // BLOCK)
        for block in cpu.changed_video:
            self._video[block] = bytes(cpu.vram[block * BLOCK : (block + 1) * BLOCK])
        cpu.changed_video.clear()
        running = cpu.io[0x420C]
        scroll = tuple(
            by_line(cpu, channel, _LINE) if running >> channel & 1 else bytes(_LINE * HEIGHT)
            for channel in range(3)
        )
        mixing = by_line(cpu, 7, 1) if running >> 7 & 1 else bytes((cpu.io[0x2131],)) * HEIGHT
        return Shot(
            tuple(self._video), bytes(cpu.colours), bytes(cpu.sprites), scroll, mixing,
            tuple(cpu.fixed_colour), bytes(cpu.io[0x2100:0x2140]), step,
        )  # fmt: skip


def by_line(cpu: Cpu, channel: int, size: int) -> bytes:
    """What a channel writes to the picture hardware on each line of the screen (HDMA)."""
    io, at = cpu.io, 0x4300 + channel * 16
    table = io[at + 4] << 16 | io[at + 3] << 8 | io[at + 2]
    indirect, bank = io[at] & 0x40, io[at + 7] << 16
    result, now = bytearray(), bytes(size)
    while len(result) < HEIGHT * size and (count := cpu.read(table)):
        lines = count & 0x7F or 128
        each_line = count > 0x80
        if indirect:
            source, table = bank | cpu._word(table + 1), table + 3
        else:
            source, table = table + 1, table + 1 + size * (lines if each_line else 1)
        length = size * (lines if each_line else 1)
        data = bytes(cpu.read(source + i) for i in range(length)) if source >> 17 != 0x3F else (
            bytes(cpu.ram[source - 0x7E0000 : source - 0x7E0000 + length])
        )  # fmt: skip
        result += data if each_line else data * lines
        now = data[-size:]
    result += now * HEIGHT
    return bytes(result[: HEIGHT * size])


# Pieces


@lru_cache
def _of_row(first: int) -> bytes:
    """Turns the colours of a piece into places among all colours."""
    return bytes((0, *(first + value & 0xFF for value in range(1, 256))))


@lru_cache(8192)
def piece(data: bytes, depth: int, row: int, flips: int) -> tuple[bytes, ...]:
    """The 8 lines of a piece. Pixels are places among all colours, and 0 is clear."""
    first = row << depth
    pixels = bytes(unpack_tiles(data, depth)).translate(_of_row(first))
    lines = [pixels[i : i + 8] for i in range(0, 64, 8)]
    if flips & 1:
        lines = [line[::-1] for line in lines]
    return tuple(lines[::-1] if flips & 2 else lines)


@dataclass(frozen=True, eq=False)
class Sheet:
    """One screen of 32 by 32 pieces, 256 pixels wide. Kept, so that windows can keep pictures."""

    pixels: bytes
    empty: bool


_ROW = 64
"""Bytes for the 32 pieces next to each other."""
Rows = tuple[bytes, bytes]


@lru_cache(8192)
def _blocks_of(words: bytes, depth: int) -> tuple[int, ...]:
    """The blocks of graphics that a row uses."""
    shift = 6 if depth == 4 else 7
    numbers = {words[at] | (words[at + 1] & 3) << 8 for at in range(0, _ROW, 2)}
    return tuple(sorted({number >> shift for number in numbers}))


@lru_cache(4096)
def _row(words: bytes, depth: int, places: tuple[int, ...], used: tuple[bytes, ...]) -> Rows:
    """The pixels of a row, behind and in front of the sprites."""
    blocks, size, nothing = dict(zip(places, used, strict=True)), depth * 8, (bytes(8),) * 8
    layers: tuple[list, list] = ([], [])
    for at in range(0, _ROW, 2):
        low, high = words[at], words[at + 1]
        block, place = divmod((low | (high & 3) << 8) * size, BLOCK)
        front = high >> 5 & 1
        data = blocks[block][place : place + size]
        layers[front].append(piece(data, depth, high >> 2 & 7, high >> 6))
        layers[1 - front].append(nothing)
    return tuple(
        b"".join([one[line] for line in range(8) for one in layer]) for layer in layers
    )  # fmt: skip


class Screens:
    """Draws backgrounds, and remembers them, because they rarely change."""

    def __init__(self) -> None:
        self._known: dict[tuple[Rows, ...], tuple[Sheet, Sheet]] = {}

    def sheets(self, shot: Shot, place: int, pieces: int, depth: int) -> tuple[Sheet, Sheet]:
        """The pieces behind and in front of the sprites. Places are counted in blocks."""
        video, all_words = shot.video, shot.video[place % 32]
        rows = []
        for start in range(0, BLOCK, _ROW):
            words = all_words[start : start + _ROW]
            places = _blocks_of(words, depth)
            used = tuple([video[(pieces + i) % 32] for i in places])
            rows.append(_row(words, depth, places, used))
        key = tuple(rows)
        found = self._known.get(key)
        if found is None:
            if len(self._known) > 64:
                self._known.clear()
            both = (b"".join(layer) for layer in zip(*rows, strict=True))
            found = self._known[key] = tuple(Sheet(pixels, not any(pixels)) for pixels in both)
        return found


# Layers


@dataclass(frozen=True)
class Strip:
    """Neighbouring lines that are at the same place."""

    top: int
    lines: int
    x: int
    y: int
    mixing: int


@dataclass(frozen=True)
class Ground:
    """A background, behind or in front of the sprites."""

    number: int
    sheets: tuple[tuple[Sheet, ...], ...]
    """The screens it is made of, by row and column."""
    strips: tuple[Strip, ...]


@dataclass(frozen=True)
class Sprite:
    x: int
    y: int
    pixels: bytes
    size: int


Layer = Ground | TurnedGround | tuple[Sprite, ...]


def layers(shot: Shot, screens: Screens) -> Iterator[Layer]:
    """Everything on the screen, from the back to the front."""
    shown = shot.port(0x212C)
    if shot.turned:
        sprites = _sprites(shot) if shown >> SPRITES & 1 else [()] * 4
        yield sprites[0]
        if shown & 1:
            yield draw(shot.video, shot.turned)
        yield from sprites[1:]
        return
    grounds = {n: _ground(shot, screens, n) for n in range(3) if shown >> n & 1}
    sprites = _sprites(shot) if shown >> SPRITES & 1 else [()] * 4
    text_in_front = shot.port(0x2105) & 8

    def ground(number: int, front: int) -> Iterator[Ground]:
        if number in grounds:
            sheets, strips = grounds[number]
            chosen = tuple(tuple(pair[front] for pair in row) for row in sheets)
            if any(not sheet.empty for row in chosen for sheet in row):
                yield Ground(number, chosen, strips)

    yield from ground(2, 0)
    yield sprites[0]
    if not text_in_front:
        yield from ground(2, 1)
    yield sprites[1]
    yield from ground(1, 0)
    yield from ground(0, 0)
    yield sprites[2]
    yield from ground(1, 1)
    yield from ground(0, 1)
    yield sprites[3]
    if text_in_front:
        yield from ground(2, 1)


def _ground(shot: Shot, screens: Screens, number: int) -> tuple[tuple, tuple[Strip, ...]]:
    place = shot.port(0x2107 + number)
    pieces = shot.port(0x210B + number // 2) >> 4 * (number % 2) & 15
    depth = 2 if number == 2 else 4
    across, down = 1 + (place & 1), 1 + (place >> 1 & 1)
    sheets = tuple(
        tuple(
            screens.sheets(shot, (place >> 2) + row * across + column, pieces * 4, depth)
            for column in range(across)
        )
        for row in range(down)
    )
    return sheets, _strips(shot, number, across * WIDTH, down * 256)


def _strips(shot: Shot, number: int, width: int, height: int) -> tuple[Strip, ...]:
    lines, mixing, result, top = shot.scroll[number], shot.mixing, [], 0
    all_lines = ((lines[i * _LINE : (i + 1) * _LINE], mixing[i]) for i in range(HEIGHT))
    for (place, mix), same in groupby(all_lines):
        count = sum(1 for _ in same)
        x, y = int.from_bytes(place[:2], "little"), int.from_bytes(place[2:], "little")
        # The first line of the screen is never shown.
        result.append(Strip(top, count, x % width, (y + 1 + top) % height, mix))
        top += count
    return tuple(result)


_SIZES = ((8, 16), (8, 32), (8, 64), (16, 32), (16, 64), (32, 64), (16, 32), (16, 32))


def _sprites(shot: Shot) -> list[tuple[Sprite, ...]]:
    """The sprites for each of the four depths, with those in front last."""
    data, base = shot.sprites, shot.port(0x2101)
    result: list[list[Sprite]] = [[], [], [], []]
    first = shot.port(0x2102) >> 1 if shot.port(0x2103) & 0x80 else 0
    names = (base & 7) * 0x4000
    other = names + ((base >> 3 & 3) + 1) * 0x2000
    for i in reversed(range(128)):
        i = (i + first) % 128
        x, y, name, look = data[i * 4 : i * 4 + 4]
        more = data[0x200 + i // 4] >> i % 4 * 2
        size = _SIZES[base >> 5][more >> 1 & 1]
        x -= (more & 1) << 8
        y -= 256 if y >= 240 else 0
        if x <= -size or y >= HEIGHT or y <= -size:
            continue
        pixels = _sprite(shot.video, other if look & 1 else names, name, look >> 1 & 7, look >> 6,
                         size // 8)  # fmt: skip
        if pixels:
            result[look >> 4 & 3].append(Sprite(x, y, pixels, size))
    return [tuple(depth) for depth in result]


def _sprite(video: tuple, start: int, name: int, row: int, flips: int, across: int) -> bytes:
    found = []
    for down in range(across):
        for right in range(across):
            number = (name + down * 16 & 0xF0) | (name + right & 15)
            at = (start + number * 32) % 0x10000
            block, place = video[at // BLOCK], at % BLOCK
            found.append(block[place : place + 32])
    return _put_together(tuple(found), row + 8, flips, across)


@lru_cache(4096)
def _put_together(data: tuple[bytes, ...], row: int, flips: int, across: int) -> bytes:
    """One picture from the pieces of a sprite. Empty if there is nothing to see."""
    if not any(map(any, data)):
        return b""
    pieces = [piece(one, 4, row, flips) for one in data]
    rows = [pieces[i : i + across] for i in range(0, len(pieces), across)]
    rows = rows[::-1] if flips & 2 else rows
    rows = [row[::-1] for row in rows] if flips & 1 else rows
    return b"".join(one[line] for row in rows for line in range(8) for one in row)


# Colours


@lru_cache(512)
def colour_values(
    colours: bytes, layer: int, mixing: int, fixed: tuple[int, int, int], brightness: int
) -> tuple[tuple[int, int, int], ...]:
    """Red, green and blue from 0 to 255 of all colours, as they look on one layer.

    Layers 0 to 2 are the backgrounds. The hardware mixes only the last four of the eight
    palettes of sprites.
    """
    mixes = mixing >> layer & 1
    sign, half = -1 if mixing & 0x80 else 1, mixing & 0x40
    result = []
    for i in range(256):
        value = colours[i * 2] | colours[i * 2 + 1] << 8
        parts = [value & 31, value >> 5 & 31, value >> 10 & 31]
        if mixes and (layer != SPRITES or i >= 192):
            parts = [one + sign * add >> bool(half) for one, add in zip(parts, fixed, strict=True)]
            parts = [min(max(one, 0), 31) for one in parts]
        result.append(tuple((p << 3 | p >> 2) * brightness // 15 for p in parts))
    return tuple(result)


def is_see_through(shot: Shot, mixing: int, layer: int) -> bool:
    """True if a layer is mixed half and half with what is behind it."""
    return bool(shot.port(0x2130) & 2 and mixing >> layer & 1 and mixing & 0x40)
