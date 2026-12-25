"""Pictures as PNG files: what to export, and checking what comes back.

The console has strict rules: every 8 by 8 piece uses one row of colours, and pieces that
appear at several places are stored only once. An image from outside is checked against them.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

from ff4workshop.codecs.graphics import from_rgb, to_rgb
from ff4workshop.errors import WorkshopError
from ff4workshop.model.pictures import AREA, SIDE, Colours, Picture
from ff4workshop.services.pictures.drawing import Drawing, place_in_piece

Rgb = tuple[int, int, int]
CLEAR = None
"""A see-through pixel."""
_VISIBLE = 0x7FFF
"""The console ignores the highest bit of a colour, and the game has it set in some."""
_FEW = 8
_Row = tuple[int, int]
"""A row of colours, and how many of them a piece can have."""
_SEEN = 128
"""Pixels less solid than this are see-through."""


@dataclass(frozen=True)
class Image:
    """An image file. Rgba has four bytes for each pixel."""

    width: int
    height: int
    rgba: bytes
    numbers: bytes = b""
    """The colour numbers, if the file has a list of colours."""
    table: tuple[Rgb, ...] = ()


@dataclass
class Result:
    """What an image would change, before it is done."""

    drawing: Drawing
    new_colours: dict[int, int] = field(default_factory=dict)
    unknown: int = 0
    """How many different colours of the image the picture does not have."""
    squeezed: int = 0
    """How many colours found no place, and were replaced by a similar one."""
    unlike: int = 0
    """Pieces that are at several places, but look different there in the image."""
    foreign: int = 0
    """Pieces that belong to something else, and stay as they are."""

    @property
    def is_empty(self) -> bool:
        return not self.drawing.changes() and not self.new_colours


def import_image(
    drawing: Drawing, colours: Colours, values: Sequence[int], image: Image, *, adapt: bool
) -> Result:
    """Turn an image into pieces. With adapt, unused colours are replaced by missing ones.

    The drawing is changed, but nothing is stored yet.
    """
    picture = drawing.picture
    if (image.width, image.height) != (picture.width, picture.height):
        raise WorkshopError(
            f"The image must be {picture.width} by {picture.height} pixels, "
            f"but it is {image.width} by {image.height}"
        )
    return _Import(drawing, colours, list(values), image).run(adapt)


class _Import:
    def __init__(self, drawing: Drawing, colours: Colours, values: list[int], image: Image) -> None:
        self._drawing, self._colours = drawing, colours
        self._values = [value & _VISIBLE for value in values]
        self._picture: Picture = drawing.picture
        self._image = image
        self._pixels = self._read()
        self._numbered = self._keeps_numbers()

    def _read(self) -> list[int | None]:
        """Every pixel as a colour of the console, or None if it is see-through."""
        rgba, known, result = self._image.rgba, {}, []
        for at in range(0, len(rgba), 4):
            pixel = rgba[at : at + 4]
            if pixel not in known:
                known[pixel] = from_rgb(*pixel[:3]) if pixel[3] >= _SEEN else CLEAR
            result.append(known[pixel])
        return result

    def _keeps_numbers(self) -> bool:
        """Whether the file still has the list of colours that it was exported with."""
        table = self._image.table
        return bool(self._image.numbers) and all(
            number < len(self._values) and number < len(table)
            and (not number or from_rgb(*table[number]) == self._values[number])
            for number in set(self._image.numbers)
        )  # fmt: skip

    def run(self, adapt: bool) -> Result:
        picture, result = self._picture, Result(self._drawing)
        wanted = self._wanted()
        most = max((size for _, size in wanted), default=0)
        rows: dict[_Row, dict[int, int]] = {}
        missing: set[int] = set()
        # The pieces with the most colours choose first which colours the rows get.
        for key in sorted(wanted, key=lambda key: -key[1]):
            row, size = key
            counts, known = wanted[key], self._known(row, size)
            unknown = [colour for colour in counts if colour not in known]
            missing.update(unknown)
            if adapt and size == most:
                others = wanted.get((row, min(size, _FEW)), Counter())
                self._adapt(key, unknown, counts, counts | others, known, result)
            for colour in counts:
                if colour not in known:
                    known[colour] = self._nearest(row, size, colour)
                    result.squeezed += 1
            rows[key] = known
        result.unknown = len(missing)
        done: dict[int, bytes] = {}
        unlike, foreign = set(), set()
        for index, cell in enumerate(picture.cells):
            if cell is None:
                continue
            old = self._drawing.piece(cell.at)
            new = self._piece(index, old, rows.get((cell.row, picture.size_of(cell)), {}))
            if new == old:
                continue
            if not self._drawing.is_own(cell.at):
                foreign.add(cell.at)
            elif done.setdefault(cell.at, new) != new:
                unlike.add(cell.at)
        for at, piece in done.items():
            self._drawing.set_piece(at, piece)
        result.unlike, result.foreign = len(unlike), len(foreign)
        return result

    # Colours

    def _wanted(self) -> dict[_Row, Counter]:
        """The colours that the image has in the pieces of each row of colours."""
        picture, width = self._picture, self._picture.width
        rows: dict[_Row, Counter] = {}
        for index, cell in enumerate(picture.cells):
            if cell is None:
                continue
            found = rows.setdefault((cell.row, picture.size_of(cell)), Counter())
            left, top = index % picture.columns * SIDE, index // picture.columns * SIDE
            for y in range(top, top + SIDE):
                found.update(self._pixels[y * width + left : y * width + left + SIDE])
        for found in rows.values():
            found.pop(CLEAR, None)
        return rows

    def _first(self, row: int) -> int:
        """The first colour of a row that is not see-through."""
        return 1 if self._picture.is_clear(row, 0) else 0

    def _known(self, row: int, size: int) -> dict[int, int]:
        """The colours of a row, by what they look like."""
        base, result = row * self._picture.row_size, {}
        for colour in range(self._first(row), size):
            result.setdefault(self._values[base + colour], colour)
        return result

    def _adapt(
        self, key: _Row, unknown: list[int], counts: Counter, wanted: Counter,
        known: dict[int, int], result: Result,
    ) -> None:  # fmt: skip
        """Put missing colours where the row has some that the image does not use."""
        row, size = key
        base = row * self._picture.row_size
        kept = {known[colour] for colour in wanted if colour in known}
        if self._numbered:
            kept |= {n % self._picture.row_size for n in set(self._image.numbers)
                     if n // self._picture.row_size == row}  # fmt: skip
        free = [
            colour
            for colour in range(self._first(row), size)
            if colour not in kept and self._colours.places[base + colour] is not None
        ]
        unknown = sorted(unknown, key=lambda colour: -counts[colour])
        for colour, number in zip(unknown, free, strict=False):
            if known.get(self._values[base + number]) == number:
                del known[self._values[base + number]]
            self._values[base + number] = colour
            known[colour] = number
            result.new_colours[base + number] = colour

    def _nearest(self, row: int, size: int, colour: int) -> int:
        base = row * self._picture.row_size
        red, green, blue = to_rgb(colour)

        def distance(number: int) -> int:
            r, g, b = to_rgb(self._values[base + number])
            return 3 * (r - red) ** 2 + 4 * (g - green) ** 2 + 2 * (b - blue) ** 2

        return min(range(self._first(row), size), key=distance)

    # Pieces

    def _piece(self, index: int, old: bytes, known: dict[int, int]) -> bytes:
        """What the image has in a cell, as it would be stored."""
        picture, image = self._picture, self._image
        cell, width = picture.cells[index], picture.width
        left, top = index % picture.columns * SIDE, index // picture.columns * SIDE
        base, clear = cell.row * picture.row_size, picture.is_clear(cell.row, 0)
        size, new = picture.size_of(cell), bytearray(AREA)
        for y in range(SIDE):
            for x in range(SIDE):
                at = (top + y) * width + left + x
                place = place_in_piece(cell, x, y)
                colour, before = self._pixels[at], old[place]
                if colour is CLEAR:
                    # A colour that looks solid here cannot become see-through.
                    new[place] = 0
                elif self._numbered and 0 <= image.numbers[at] - base < size:
                    new[place] = image.numbers[at] - base
                elif self._values[base + before] == colour and (before or not clear):
                    # Some colours are in a row twice. Then the number stays as it is.
                    new[place] = before
                else:
                    new[place] = known[colour]
        return bytes(new)
