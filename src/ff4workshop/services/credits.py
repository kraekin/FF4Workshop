"""The credits of the About window: airships carry them past, one box after another.

The land, the ships and the letters are read from the open project, so it shows the user's own
changes too. How the ships are put together is in services/cutscenes/kinds.py.
"""

from dataclasses import dataclass

from ff4workshop import __version__
from ff4workshop.codecs.graphics import to_rgb, unpack_palette, unpack_tiles
from ff4workshop.model.cutscene import Turn
from ff4workshop.model.maps import FIRST_WORLD_MAP
from ff4workshop.project.session import Session
from ff4workshop.services.cutscenes.kinds import EFFECTS, FLIP, object_kinds
from ff4workshop.services.maps import Maps
from ff4workshop.services.sound.player import Piece
from ff4workshop.services.sound.tune import song_piece
from ff4workshop.services.text_picture import TextPicture
from ff4workshop.services.world_scene import WorldScene

PAGES = (
    ("FF4Workshop", "", "An editor for", "Final Fantasy IV"),
    ("Built on the disassembly", "of the game", "by everything8215"),
    (
        "With thanks to pinkpuff",
        "for ff4kster, and to all",
        "who explored the game",
        "in the past.",
    ),
    ("Created by Kraekin,", "With assistance from AI"),
)
"""What the boxes say, row by row."""
SHIPS = 1, 2, 3, 5
"""Who carries them: Enterprise, Red Wings airship, Falcon and Lunar Whale."""
PLACE = 88 * 16, 148 * 16
"""The part of the overworld behind them, by the castle of Baron."""

ARRIVING, LEAVING, PAUSE = 100, 80, 25
_READING, _FOR_A_LETTER = 150, 3
"""Times are in screen refreshes of the console, 60 each second."""
_SONG = 24
"""The airship's own song."""
_FIRST_PIECE, _PIECE = 0x30, 64
"""The number that the game gives the first piece of the vehicle graphics, and its pixels."""


class Parade:
    """Which box is on its way, and where it is."""

    def __init__(self, pages: tuple[tuple[str, ...], ...] = PAGES) -> None:
        self.pages = pages
        self.page, self.time = 0, 0

    @property
    def reading(self) -> int:
        """How long the ship waits, so that all of the box can be read."""
        return _READING + _FOR_A_LETTER * sum(map(len, self.pages[self.page]))

    @property
    def to_right(self) -> bool:
        """The ships come from the left and from the right in turns."""
        return self.page % 2 == 0

    @property
    def place(self) -> float:
        """From -1, outside on the left, to 1, outside on the right. At 0 the ship waits."""
        left = self.time - ARRIVING - self.reading
        if self.time < ARRIVING:
            way = -((1 - self.time / ARRIVING) ** 2)
        else:
            way = min(1.0, max(0, left) / LEAVING) ** 2
        return way if self.to_right else -way

    def advance(self, frames: int) -> None:
        self.time += frames
        if self.time >= ARRIVING + self.reading + LEAVING + PAUSE:
            self.page, self.time = (self.page + 1) % len(self.pages), 0

    def hurry(self) -> None:
        """Send a waiting ship away, or let the next one come if it is already leaving."""
        leaves = ARRIVING + self.reading
        if self.time > leaves:
            self.advance(LEAVING + PAUSE)
        elif self.time >= ARRIVING:
            self.time = leaves


@dataclass(frozen=True, slots=True)
class Drawing:
    """Colour numbers, where zero is transparent, and the colours."""

    pixels: bytes
    width: int
    height: int
    colours: list[tuple[int, int, int]]


class CreditPictures:
    def __init__(self, session: Session) -> None:
        self._session = session
        maps = Maps(session)
        self.world = WorldScene(maps, maps.get(FIRST_WORLD_MAP))
        self._pieces = unpack_tiles(session.entries("vehicleGraphics")[0], 3)
        self._text = TextPicture(session)
        self._codec = maps.labels.dialogue_codec

    def ship(self, page: int, to_right: bool, time: int) -> Drawing:
        """The ship of a page. Its propellers turn."""
        kind = object_kinds()[SHIPS[page % len(SHIPS)]]
        picture = kind.picture(Turn.RIGHT if to_right else Turn.LEFT)
        left, top, right, bottom = picture.box
        width, height = right - left, bottom - top
        pixels = bytearray(width * height)
        for part in picture.frame(time):
            number = part.tile + (0x100 if part.look & EFFECTS else 0) - _FIRST_PIECE
            piece = self._pieces[number * _PIECE :][:_PIECE]
            for y in range(8):
                row = piece[y * 8 : y * 8 + 8]
                at = (part.y - top + y) * width + part.x - left
                pixels[at : at + 8] = row[::-1] if part.look & FLIP else row
        colours = unpack_palette(self._session.entries("npcPalettes")[kind.colours])
        return Drawing(bytes(pixels), width, height, [to_rgb(colour) for colour in colours])

    def box(self, rows: tuple[str, ...]) -> Drawing:
        """The game's own window around some text."""
        width = max(map(len, rows))
        lines = [self._letters(row.center(width).rstrip()) for row in rows]
        return Drawing(*self._text.box(lines, width), self._text.colours)

    def _letters(self, row: str) -> bytes:
        data = self._codec.encode(row)[:-1]
        return b"".join(bytes(self._codec.letters_of(code)) for code in data)

    def music(self) -> Piece:
        return song_piece(self._session, _SONG)


def version_name() -> str:
    return f"FF4Workshop {__version__}"
