"""Graphics as pictures: which 8 by 8 pieces they are put together from, and their colours.

A place is a file offset in the original ROM. Graphics and colours always have a fixed size
and never move, so a place says exactly which piece or colour is meant.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import NamedTuple

SIDE = 8
"""Pixels along one side of a piece."""
AREA = SIDE * SIDE
FLIP_X, FLIP_Y = 1, 2


class Form(Enum):
    """How a piece is stored. The value is its number of bytes."""

    TWO_BITS = 16
    THREE_BITS = 24
    FOUR_BITS = 32
    WORLD = 33
    """Four bits as on the world maps: two pixels to a byte. It has 32 bytes too."""

    @property
    def size(self) -> int:
        return self.value & ~1

    @property
    def colours(self) -> int:
        """How many different colours a piece can have."""
        return {Form.TWO_BITS: 4, Form.THREE_BITS: 8}.get(self, 16)


class Cell(NamedTuple):
    """A piece at one place in a picture."""

    at: int
    flip: int = 0
    row: int = 0
    """The row of colours that it uses."""
    form: Form | None = None
    """Only if it is not stored like the rest of the picture."""


@dataclass(frozen=True)
class Picture:
    form: Form
    columns: int
    cells: tuple[Cell | None, ...]
    """Row by row. None is a part of the picture that has no graphics."""
    row_size: int = 16
    """How many colours are in a row."""
    solid: bool = False
    """The first colour of a row is a real one, except in the first row."""

    @property
    def rows(self) -> int:
        return -(-len(self.cells) // self.columns)

    @property
    def width(self) -> int:
        return self.columns * SIDE

    @property
    def height(self) -> int:
        return self.rows * SIDE

    def has(self, x: int, y: int) -> bool:
        """Whether a pixel is inside."""
        return 0 <= x < self.width and 0 <= y < self.height

    def form_of(self, cell: Cell) -> Form:
        return cell.form or self.form

    def size_of(self, cell: Cell) -> int:
        """How many colours the piece in a cell can have."""
        return min(self.row_size, self.form_of(cell).colours)

    def pieces(self) -> dict[int, Form]:
        """Every piece once, by its place."""
        return {cell.at: self.form_of(cell) for cell in self.cells if cell}

    def is_clear(self, row: int, colour: int) -> bool:
        """Whether a colour is see-through."""
        return colour == 0 and not (self.solid and row)


@dataclass(frozen=True)
class Colours:
    """The colours to show a picture with: rows of row_size colours."""

    name: str
    places: tuple[int | None, ...]
    """Where each colour is stored. None if it is not a colour that can be changed."""
    fixed: dict[int, int] = field(default_factory=dict, hash=False)
    """Colours that the program sets, by their number here."""
    notes: dict[int, str] = field(default_factory=dict, hash=False)
    """What to know about a colour, by its number here."""
    number: int = 0
    """Which one it is in the game's list."""
    taken: dict[int, int] = field(default_factory=dict, hash=False)
    """Where the program takes colours from that it changes all the time, by their number here."""


@dataclass(frozen=True)
class View:
    """One way to lay out the pieces of a page."""

    name: str
    picture: Picture
    preview: bool = False
    """Only for looking, because the game shows the same pieces at many places."""
    drawable: bool = False
    """One can draw on the preview all the same."""
    rows: tuple[int, ...] = ()
    """The number of each row of pieces, if empty rows between them are left out."""

    def piece_at(self, cell: int) -> int:
        """The number of the piece in a cell, in a view of all pieces."""
        row, column = divmod(cell, self.picture.columns)
        return (self.rows[row] if self.rows else row) * self.picture.columns + column
