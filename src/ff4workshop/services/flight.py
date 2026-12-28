"""A flight over the overworld in the Enterprise, for the About window.

Everything is read from the open project, so it shows the user's own changes too. How the
ship is put together comes from the everything8215/ff4 disassembly (VehicleSpriteTbl and
DrawEnterprise in field/sprite.asm, GPL-3.0).
"""

from ff4workshop import __version__
from ff4workshop.codecs.graphics import to_rgb, unpack_palette, unpack_tiles
from ff4workshop.model.maps import FIRST_WORLD_MAP, Facing
from ff4workshop.project.session import Session
from ff4workshop.services.maps import Maps
from ff4workshop.services.sound.player import Piece
from ff4workshop.services.sound.tune import song_piece
from ff4workshop.services.text_layout import COLUMNS, PAGE, SPACE, Page
from ff4workshop.services.text_picture import TextPicture
from ff4workshop.services.world_scene import WorldScene

PAGES = (
    ("FF4Workshop", "", "An editor for", "Final Fantasy IV"),
    ("Built on the disassembly", "of the game", "by everything8215"),
    ("With thanks to pinkpuff", "for ff4kster, and to all", "who explored this game", "before us"),
    ("The crystals are yours.", "Go and make a new world!"),
)
"""What the window says, row by row."""
STEERING = ("The Enterprise is yours!", "", "Fly it with", "the arrow keys.")
"""One more page for when there is a ship."""

SHIP_SIZE = 16
WORLD_SIZE = 256 * 16
"""Pixels until a flight comes back to where it began."""
START = 102 * 16, 156 * 16
"""By the castle of Baron."""
ROUTE = (
    (Facing.UP, 8), (Facing.LEFT, 17), (Facing.UP, 28), (Facing.RIGHT, 20),
    (Facing.UP, 20), (Facing.RIGHT, 18), (Facing.UP, 43), (Facing.RIGHT, 12),
    (Facing.DOWN, 60), (Facing.LEFT, 33), (Facing.DOWN, 39),
)  # fmt: skip
"""Where the ship goes by itself, in map tiles: past Damcyan and back to Baron, for ever."""
_STEERED_SPEED = 2
_MOVES = {
    Facing.UP: (0, -1), Facing.RIGHT: (1, 0), Facing.DOWN: (0, 1), Facing.LEFT: (-1, 0),
}  # fmt: skip

_FIRST_PIECE = 72
_PALETTE = 4
_PIECES = {Facing.UP: 8, Facing.RIGHT: 16, Facing.DOWN: 0, Facing.LEFT: 16}
"""The first of the ship's eight pieces for each direction. To the right it is mirrored."""
_PROPELLER_TIME = 4
_SONG = 24
"""The airship's own song."""


class Course:
    """Where the ship is. It follows a route until somebody takes the helm."""

    def __init__(self) -> None:
        self.x, self.y = START
        self.facing, self._left = ROUTE[0][0], ROUTE[0][1] * 16
        self._part = 0
        self.steered = False

    def steer(self, facing: Facing) -> None:
        self.facing, self.steered = facing, True

    def advance(self, frames: int) -> None:
        for _ in range(frames * (_STEERED_SPEED if self.steered else 1)):
            right, down = _MOVES[self.facing]
            self.x, self.y = (self.x + right) % WORLD_SIZE, (self.y + down) % WORLD_SIZE
            self._left -= 1
            if not self.steered and self._left <= 0:
                self._part = (self._part + 1) % len(ROUTE)
                self.facing, tiles = ROUTE[self._part]
                self._left = tiles * 16


class Flight:
    def __init__(self, session: Session) -> None:
        self._session = session
        maps = Maps(session)
        self.world = WorldScene(maps, maps.get(FIRST_WORLD_MAP))
        self.course = Course()
        colours = unpack_palette(session.entries("npcPalettes")[_PALETTE])
        self.ship_colours = [to_rgb(colour) for colour in colours]
        pixels = unpack_tiles(session.entries("vehicleGraphics")[0], 3)
        self._pieces = [pixels[at : at + 64] for at in range(0, len(pixels), 64)]
        self._text = TextPicture(session)
        self._codec = maps.labels.dialogue_codec

    def ship(self, time: int) -> bytes:
        """The ship as 16 by 16 colour numbers. Its propellers turn. Zero is transparent."""
        facing = self.course.facing
        turned = 4 * (time // _PROPELLER_TIME & 1)
        first = _FIRST_PIECE + _PIECES[facing] + turned
        a, b, c, d = self._pieces[first : first + 4]
        rows = [left[at : at + 8] + right[at : at + 8]
                for left, right in ((a, b), (c, d)) for at in range(0, 64, 8)]  # fmt: skip
        if facing is Facing.RIGHT:
            rows = [row[::-1] for row in rows]
        return b"".join(rows)

    @property
    def text_colours(self) -> list[tuple[int, int, int]]:
        return self._text.colours

    def window(self, rows: tuple[str, ...], letters: int) -> tuple[bytes, int, int]:
        """The pixels, width and height of the game's window with the first letters of a page."""
        tiles = b"".join(self._letters(row).ljust(COLUMNS, b"\xff") for row in rows)
        shown = 0
        result = bytearray()
        for tile in tiles.ljust(PAGE, b"\xff"):
            shown += tile != SPACE
            result.append(tile if shown <= letters else SPACE)
        return self._text.dialogue(Page(bytes(result)))

    def _letters(self, row: str) -> bytes:
        data = self._codec.encode(row)[:-1]
        return b"".join(bytes(self._codec.letters_of(code)) for code in data)

    def music(self) -> Piece:
        return song_piece(self._session, _SONG)


def letter_count(rows: tuple[str, ...]) -> int:
    """How many letters a page has, without the spaces."""
    return sum(len(row.replace(" ", "")) for row in rows)


def version_name() -> str:
    return f"FF4Workshop {__version__}"
