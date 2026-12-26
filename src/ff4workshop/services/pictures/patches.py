"""A part of a picture that is copied, moved, flipped or turned."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace

from ff4workshop.codecs.graphics import from_rgb, to_rgb
from ff4workshop.model.pictures import SIDE
from ff4workshop.services.pictures.drawing import Drawing, Place, State
from ff4workshop.services.pictures.shapes import Box, inside, tile_at

_COLOUR = 0x7FFF
_SEEN = 128
CLEAR = -1
"""The value of a see-through pixel."""
NOTHING = -2
"""The value of a place that has no graphics. It is left out when pasting."""


@dataclass(frozen=True)
class Patch:
    width: int
    height: int
    numbers: tuple[int, ...]
    """The colour of each pixel within its row. -1 if it comes from another program."""
    values: tuple[int, ...]
    """What each pixel looks like, as the console has colours."""

    def _rearranged(self, order: list[int], width: int, height: int) -> "Patch":
        return Patch(
            width, height,
            tuple(self.numbers[i] for i in order), tuple(self.values[i] for i in order),
        )  # fmt: skip

    def flipped(self, sideways: bool) -> "Patch":
        rows = [range(y * self.width, (y + 1) * self.width) for y in range(self.height)]
        rows = [row[::-1] for row in rows] if sideways else rows[::-1]
        return self._rearranged([i for row in rows for i in row], self.width, self.height)

    def turned(self) -> "Patch":
        """A quarter turn to the right."""
        order = [
            (self.height - 1 - x) * self.width + y
            for y in range(self.width) for x in range(self.height)
        ]  # fmt: skip
        return self._rearranged(order, self.height, self.width)

    def cut_to(self, width: int, height: int) -> "Patch":
        width, height = min(width, self.width), min(height, self.height)
        order = [y * self.width + x for y in range(height) for x in range(width)]
        return self._rearranged(order, width, height)

    def tiles(self, x: int, y: int) -> frozenset[Place]:
        """The corners of the tiles it covers when it is put at a place."""
        used = {
            (i % self.width // SIDE, i // self.width // SIDE)
            for i, value in enumerate(self.values) if value != NOTHING
        }  # fmt: skip
        return frozenset((x + across * SIDE, y + down * SIDE) for across, down in used)

    @property
    def rgba(self) -> bytes:
        """For other programs."""
        return b"".join(
            bytes(4) if value < 0 else bytes((*to_rgb(value), 255)) for value in self.values
        )


def from_rgba(width: int, height: int, rgba: bytes) -> Patch:
    known: dict[bytes, int] = {}
    values = []
    for at in range(0, width * height * 4, 4):
        pixel = rgba[at : at + 4]
        if pixel not in known:
            known[pixel] = from_rgb(*pixel[:3]) if pixel[3] >= _SEEN else CLEAR
        values.append(known[pixel])
    return Patch(width, height, (-1,) * len(values), tuple(values))


def copy(
    drawing: Drawing, values: Sequence[int], box: Box, only: Collection[Place] | None = None
) -> Patch:
    """Values are the colours that the picture is shown with.

    Only has the corners of the tiles to take from the box, or is None for all of it.
    """
    picture, numbers, looks = drawing.picture, [], []
    for x, y in inside(box):
        row, colour = drawing.row_at(x, y), drawing.colour_at(x, y)
        if only is not None and tile_at((x, y)) not in only:
            colour = None
        numbers.append(-1 if colour is None else colour)
        if colour is None:
            looks.append(NOTHING)
        elif picture.is_clear(row, colour):
            looks.append(CLEAR)
        else:
            looks.append(values[row * picture.row_size + colour] & _COLOUR)
    return Patch(box[2], box[3], tuple(numbers), tuple(looks))


def nearest(values: Sequence[int], base: int, choices: Sequence[int], value: int) -> int:
    """Which of the colours of a row looks most like another one."""
    red, green, blue = to_rgb(value)

    def distance(number: int) -> int:
        r, g, b = to_rgb(values[base + number])
        return 3 * (r - red) ** 2 + 4 * (g - green) ** 2 + 2 * (b - blue) ** 2

    return min(choices, key=distance)


def paste(
    drawing: Drawing, values: Sequence[int], patch: Patch, x: int, y: int,
    by_number: bool = False, see_through: bool = False,
) -> set[int]:  # fmt: skip
    """Put a patch into a drawing. By number, it takes on the colours that are there.

    Otherwise it keeps its look, as far as the colours there allow it. See-through pixels make
    holes, or else show what was there before.
    """
    picture, pixels, known = drawing.picture, [], {}
    across = range(max(0, -x), min(patch.width, picture.width - x))
    down = range(max(0, -y), min(patch.height, picture.height - y))
    for i in (row * patch.width + column for row in down for column in across):
        value = patch.values[i]
        if value == NOTHING or see_through and value == CLEAR:
            continue
        at = x + i % patch.width, y + i // patch.width
        index = drawing.cell_at(*at)
        if index is None:
            continue
        cell = picture.cells[index]
        number, size = patch.numbers[i], picture.size_of(cell)
        key = cell.row, size, number, value
        if key not in known:
            known[key] = _choose(picture, values, *key, by_number)
        pixels.append((*at, known[key]))
    return drawing.paint(pixels)


def _choose(picture, values, row, size, number, value, by_number) -> int:
    if by_number and 0 <= number < size:
        return number
    if value == CLEAR:
        return 0
    base = row * picture.row_size
    first = 1 if picture.is_clear(row, 0) else 0
    if first <= number < size and values[base + number] & _COLOUR == value:
        return number
    return nearest(values, base, range(first, size), value)


def erase(drawing: Drawing, box: Box, only: Collection[Place] | None = None) -> set[int]:
    return drawing.paint((*at, 0) for at in inside(box) if only is None or tile_at(at) in only)


@dataclass(frozen=True)
class Lift:
    """A part of a picture that is being moved. What is below it comes back when it moves on."""

    patch: Patch
    below: State
    box: Box
    by_number: bool = False
    see_through: bool = True

    def put(self, drawing: Drawing, values: Sequence[int], x: int, y: int) -> set[int]:
        changed = drawing.go_back(self.below)
        new = paste(drawing, values, self.patch, x, y, self.by_number, self.see_through)
        return changed | new

    def moved(self, x: int, y: int) -> "Lift":
        return replace(self, box=(x, y, self.patch.width, self.patch.height))


def lift(
    drawing: Drawing, values: Sequence[int], box: Box, only: Collection[Place] | None = None
) -> Lift:
    """Take a part out of a picture. The drawing itself does not change yet."""
    patch, before = copy(drawing, values, box, only), drawing.keep()
    erase(drawing, box, only)
    below = drawing.keep()
    drawing.go_back(before)
    # Numbers fit as long as it stays in the same colours, and looks do so in others.
    return Lift(patch, below, box)
