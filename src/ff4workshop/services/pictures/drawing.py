"""A picture as pixels, and changing its pixels.

A pixel is the number of a colour: row of colours * colours in a row + colour. Zero is
see-through. One piece can be at several places in a picture, and then all of them change.
"""

from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import replace

from ff4workshop.codecs.graphics import (
    pack_linear4,
    pack_tiles,
    unpack_linear4,
    unpack_tiles,
)
from ff4workshop.model.pictures import AREA, FLIP_X, FLIP_Y, SIDE, Cell, Form, Picture
from ff4workshop.services.pictures.store import Store

Place = tuple[int, int]
Pixel = tuple[int, int, int]
"""x, y, and the colour within its row."""
State = dict[int, bytes]
_DEPTH = {Form.TWO_BITS: 2, Form.THREE_BITS: 3, Form.FOUR_BITS: 4}


def unpack(form: Form, data: bytes) -> bytes:
    return unpack_linear4(data) if form is Form.WORLD else unpack_tiles(data, _DEPTH[form])


def pack(form: Form, pixels: bytes) -> bytes:
    return pack_linear4(pixels) if form is Form.WORLD else pack_tiles(pixels, _DEPTH[form])


def place_in_piece(cell: Cell, x: int, y: int) -> int:
    """Which pixel of a stored piece is at a position in a cell."""
    x = SIDE - 1 - x if cell.flip & FLIP_X else x
    y = SIDE - 1 - y if cell.flip & FLIP_Y else y
    return y * SIDE + x


class Drawing:
    def __init__(self, store: Store, picture: Picture) -> None:
        self.picture = picture
        self._store = store
        self.users: dict[int, list[int]] = defaultdict(list)
        """For each piece, the cells that show it."""
        for index, cell in enumerate(picture.cells):
            if cell is not None:
                self.users[cell.at].append(index)
        self._forms = picture.pieces()
        self._pieces = {
            at: bytearray(unpack(form, store.read(at, form.size)))
            for at, form in self._forms.items()
        }
        self._stored = {at: store.is_stored(at, form.size) for at, form in self._forms.items()}
        self.pixels = bytearray(picture.width * picture.height)
        """The whole picture as colour numbers, row by row."""
        self.new_rows: dict[int, int] = {}
        """Cells that have another row of colours than when the drawing was made."""
        self._before = self.keep()
        self.redraw(range(len(picture.cells)))

    # Showing

    def redraw(self, cells) -> None:
        picture, width = self.picture, self.picture.width
        for index in cells:
            cell = picture.cells[index]
            if cell is None:
                continue
            piece = self._pieces[cell.at]
            base = cell.row * picture.row_size
            if picture.is_clear(cell.row, 0):
                table = bytes([0, *range(base + 1, base + 16)])
            else:
                table = bytes(range(base, base + 16))
            at = index // picture.columns * SIDE * width + index % picture.columns * SIDE
            rows = [bytes(piece[y : y + SIDE]) for y in range(0, AREA, SIDE)]
            if cell.flip & FLIP_Y:
                rows.reverse()
            for row in rows:
                line = row[::-1] if cell.flip & FLIP_X else row
                self.pixels[at : at + SIDE] = line.translate(table.ljust(256, b"\0"))
                at += width

    def cell_at(self, x: int, y: int) -> int | None:
        """The cell at a pixel, or None where the picture has nothing."""
        picture = self.picture
        if not (0 <= x < picture.width and 0 <= y < picture.height):
            return None
        index = y // SIDE * picture.columns + x // SIDE
        return index if index < len(picture.cells) and picture.cells[index] else None

    def row_at(self, x: int, y: int) -> int | None:
        index = self.cell_at(x, y)
        return None if index is None else self.picture.cells[index].row

    def colour_at(self, x: int, y: int) -> int | None:
        """The colour within the row of colours."""
        index = self.cell_at(x, y)
        if index is None:
            return None
        cell = self.picture.cells[index]
        return self._pieces[cell.at][place_in_piece(cell, x % SIDE, y % SIDE)]

    def is_empty(self, index: int) -> bool:
        """Whether nothing is drawn in a cell yet."""
        cell = self.picture.cells[index]
        return cell is not None and not any(self._pieces[cell.at])

    def can_change(self, x: int, y: int) -> bool:
        index = self.cell_at(x, y)
        return index is not None and self._stored[self.picture.cells[index].at]

    # Changing

    def give_row(self, cells: Iterable[int], row: int) -> None:
        """Show cells in another row of colours."""
        new = {i: row for i in cells if self.picture.cells[i].row != row}
        if new:
            self.new_rows |= new
            cells = list(self.picture.cells)
            for index in new:
                cells[index] = cells[index]._replace(row=row)
            self.picture = replace(self.picture, cells=tuple(cells))
            self.redraw(new)

    def put(self, x: int, y: int, colour: int) -> list[int]:
        """Change one pixel. Return the cells that look different."""
        return sorted(self.paint([(x, y, colour)]))

    def paint(self, pixels: Iterable[Pixel]) -> set[int]:
        """Change many pixels. What the game or the piece does not allow is left out."""
        picture, changed = self.picture, set()
        for x, y, colour in pixels:
            index = self.cell_at(x, y)
            if index is None:
                continue
            cell = picture.cells[index]
            if not self._stored[cell.at] or not 0 <= colour < picture.size_of(cell):
                continue
            place, piece = place_in_piece(cell, x % SIDE, y % SIDE), self._pieces[cell.at]
            if piece[place] != colour:
                piece[place] = colour
                changed.add(cell.at)
        return self._show(changed)

    def _show(self, pieces: Iterable[int]) -> set[int]:
        cells = {index for at in pieces for index in self.users[at]}
        self.redraw(cells)
        return cells

    def area(self, x: int, y: int, cells: Collection[int] | None = None) -> list[Place]:
        """The pixels of the same colour around one, as far as its row of colours goes.

        With cells, it does not go on into others.
        """
        start = self.colour_at(x, y), self.row_at(x, y)
        if start[1] is None:
            return []

        def fits(x: int, y: int) -> bool:
            return (self.colour_at(x, y), self.row_at(x, y)) == start and (
                cells is None or self.cell_at(x, y) in cells
            )

        found, waiting = {(x, y)}, [(x, y)]
        while waiting:
            x, y = waiting.pop()
            for near in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if near not in found and fits(*near):
                    found.add(near)
                    waiting.append(near)
        return sorted(found)

    def keep(self) -> State:
        """Everything as it is now, to come back to with go_back."""
        return {at: bytes(piece) for at, piece in self._pieces.items()}

    def go_back(self, state: State) -> set[int]:
        """Return the cells that look different. The state can be from an older drawing."""
        changed = [
            at for at, piece in state.items() if self._stored.get(at) and piece != self._pieces[at]
        ]
        for at in changed:
            self._pieces[at][:] = state[at]
        return self._show(changed)

    def follow(self, state: State) -> None:
        """Show the pieces of another drawing where this one has the same."""
        changed = [at for at, piece in state.items() if self._pieces.get(at, piece) != piece]
        for at in changed:
            self._pieces[at][:] = state[at]
        self._show(changed)

    def set_piece(self, at: int, pixels: bytes) -> None:
        self.go_back({at: pixels})

    def is_own(self, at: int) -> bool:
        """False for a piece that the game takes from something else."""
        return self._stored[at]

    def piece(self, at: int) -> bytes:
        return bytes(self._pieces[at])

    def changes(self) -> dict[int, bytes]:
        """What to store, by place."""
        return {
            at: pack(self._forms[at], bytes(piece))
            for at, piece in sorted(self._pieces.items())
            if piece != self._before[at]
        }
