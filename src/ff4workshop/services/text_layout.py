"""Laying out dialogue the way the game does. (DecodeDlgText, $00:B21F)

The game fills a page of 4 rows with 26 letters each, from left to right and top to bottom.
It ends a page when exactly 104 places are filled. A letter pair or a name that steps over
that number is written into other memory, so such a text must never reach the ROM.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ff4workshop.codecs.text import TextCodec

COLUMNS, ROWS = 26, 4
PAGE = COLUMNS * ROWS
SPACE = 0xFF
END, NEW_ROW, SPACES, SONG, NAME, PAUSE, CLOSE, ITEM, GP, BLANK = range(10)
PAUSE_UNIT = 8
"""Screen refreshes for each step of a pause."""
LONGEST_NAME = 6
_WITH_NUMBER = (SPACES, SONG, NAME, PAUSE)


@dataclass(frozen=True)
class Page:
    tiles: bytes
    pause: int | None = None
    """Screen refreshes until the window goes on by itself. None waits for a button."""
    songs: tuple[int, ...] = ()
    closes: bool = False
    """The window closes at once after this page."""
    split: tuple[int, ...] = ()
    """The rows that end in the middle of a word."""

    def row(self, number: int) -> bytes:
        return self.tiles[number * COLUMNS : (number + 1) * COLUMNS]


@dataclass(frozen=True)
class Layout:
    pages: tuple[Page, ...]
    overflow: int | None = None
    """Where in the data something steps over the end of a page."""

    @property
    def rows_used(self) -> int:
        """How many rows of the last page hold something."""
        page = self.pages[-1]
        return max((row + 1 for row in range(ROWS) if page.row(row).strip(b"\xff")), default=0)


def has_number(code: int) -> bool:
    """Whether a number follows a code."""
    return code in _WITH_NUMBER


def lay_out(
    codec: TextCodec, data: bytes, names: Sequence[bytes], item: bytes = b"", gp: bytes = b""
) -> Layout:
    """Lay out one string. The names, item and amount fill in for what the game knows."""
    pages: list[Page] = []
    at = 0
    while True:
        tiles, full = bytearray(), False
        songs: list[int] = []
        pause: int | None = None
        breaks: set[int] = set()
        while not full:
            code = data[at] if at < len(data) else END
            if code in (END, CLOSE):
                break
            number = data[at + 1] if code in _WITH_NUMBER and at + 1 < len(data) else 0
            start, before = at, len(tiles)
            at += 1 + (code in _WITH_NUMBER)
            if code in (NEW_ROW, BLANK):
                if code == BLANK or before % COLUMNS:
                    tiles += bytes([SPACE]) * (COLUMNS - before % COLUMNS)
                breaks.add(len(tiles))
            elif code == SPACES:
                tiles += bytes([SPACE]) * min(number or 256, PAGE - before)
            elif code == SONG:
                songs.append(number)
            elif code == PAUSE:
                pause = number * PAUSE_UNIT or None
            elif code == NAME:
                tiles += names[number] if number < len(names) else b""
            elif code == ITEM:
                tiles += item
            elif code == GP:
                tiles += gp
            else:
                tiles += codec.letters_of(code)
            if len(tiles) > PAGE:
                pages.append(_page(tiles[:PAGE], pause, songs, breaks, False, SPACE))
                return Layout(tuple(pages), start)
            full = len(tiles) == PAGE
        code = data[at] if at < len(data) else END
        last = code == END or (code == CLOSE and not full)
        following = codec.letters_of(code)[0] if full and code > BLANK else SPACE
        closes = code == CLOSE and not full
        pages.append(_page(tiles, pause, songs, breaks, closes, following))
        if last:
            return Layout(tuple(pages))


def _page(tiles, pause, songs, breaks, closes: bool, following: int) -> Page:
    """following is the first letter of the next page."""
    filled = bytes(tiles) + bytes([SPACE]) * (PAGE - len(tiles))
    after = filled + bytes((following,))
    split = tuple(
        row
        for row in range(ROWS)
        if (end := (row + 1) * COLUMNS) not in breaks
        and end <= len(tiles)
        and after[end - 1] != SPACE
        and after[end] != SPACE
    )
    return Page(filled, pause, tuple(songs), closes, split)


def make_safe(codec: TextCodec, data: bytes, names: Sequence[bytes]) -> bytes:
    """Store letter pairs that step over the end of a page as single letters.

    The player can rename everyone, so this looks at names of every length.
    """
    return _for_each_length(codec, data, names, lambda found: found)


def name_steps_over(codec: TextCodec, data: bytes, names: Sequence[bytes]) -> bool:
    """Whether a name, item or amount can step over the end of a page."""
    problems: list[int] = []
    _for_each_length(codec, data, names, lambda found: problems.append(1) or found)
    return bool(problems)


def _for_each_length(
    codec: TextCodec, data: bytes, names: Sequence[bytes], on_problem: Callable[[bytes], bytes]
) -> bytes:
    same = [[bytes([0x42]) * size] * len(names) for size in range(1, LONGEST_NAME + 1)]
    for trial in (list(names), *same):
        while True:
            at = lay_out(codec, data, trial, bytes([0x42]) * 9, bytes([0x42]) * 6).overflow
            if at is None:
                break
            if not codec.is_pair(data[at]):
                data = on_problem(data)
                break
            data = codec.split_pair(data, at)
    return data
