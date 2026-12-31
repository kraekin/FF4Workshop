"""What a page of the graphics window shows, and tools to put pages together."""

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from ff4workshop.model.data_refs import DataRef
from ff4workshop.model.pictures import Cell, Colours, Form, Picture, View
from ff4workshop.project.session import Session
from ff4workshop.services.pictures.store import size_of, start_of

IN_GAME, WHOLE, PIECES = "As in the game", "Whole picture", "All pieces"
SEE_THROUGH = "See-through"
_MANY = 3


@dataclass(frozen=True)
class Page:
    ref: DataRef
    name: str
    group: str
    views: tuple[View, ...]
    """Empty for colours that have no picture. The first one is closest to the game."""
    colours: tuple[Colours, ...]
    """What it can be shown with. Those that the game uses are first."""
    row_size: int = 16
    used: int = 1
    """How many of the colours the game uses for it."""
    by_parts: bool = False
    """It opens with its first pose, because loose pieces say too little."""
    poses: int = 1
    """How many poses of the same size are next to each other in the first view."""
    sheet: bool = False
    """Only a store of graphics. A preview would show the same sheet again."""
    walks: bool = False
    """It begins with the four poses of someone who walks in all directions."""

    @property
    def start(self) -> int:
        """The view to begin with: one to draw on, unless it opens with a pose."""
        if self.by_parts:
            return 0
        return next((i for i, view in enumerate(self.views) if not view.preview), 0)


def line_up(
    at: int, count: int, form: Form, columns: int = 16, row: int = 0, row_size: int = 16
) -> Picture:
    """Pieces in the order in which they are stored."""
    cells = tuple(Cell(at + i * form.size, 0, row) for i in range(count))
    return Picture(form, columns, cells, row_size)


def in_blocks(
    at: int, count: int, form: Form, across: int = 8, width: int = 2, height: int = 2,
    row_size: int = 16,
) -> Picture:  # fmt: skip
    """Pieces that belong together in blocks, such as the steps of a character."""
    each = width * height
    down = -(-count // (across * each))
    cells: list[Cell | None] = [None] * (across * width * down * height)
    for i in range(count):
        block, part = divmod(i, each)
        x = block % across * width + part % width
        y = block // across * height + part // width
        cells[y * across * width + x] = Cell(at + i * form.size)
    return Picture(form, across * width, tuple(cells), row_size)


def arranged(
    at: int, order: Iterable[int | None], count: int, form: Form, columns: int, row_size: int = 16
) -> Picture:
    """Pieces by their numbers. Numbers past the last piece stay empty."""
    cells = tuple(
        None if i is None or not 0 <= i < count else Cell(at + i * form.size) for i in order
    )
    return Picture(form, columns, cells, row_size)


def from_tilemap(data: bytes, at: int, form: Form, columns: int, row_size: int = 16) -> Picture:
    """A screen, with two bytes for each piece as the console reads them."""
    cells = []
    for i in range(0, len(data), 2):
        word = data[i] | data[i + 1] << 8
        cells.append(Cell(at + (word & 0x3FF) * form.size, word >> 14, word >> 10 & 7))
    return Picture(form, columns, tuple(cells), row_size)


def coloured(pieces: Picture, views: Iterable[View]) -> Picture:
    """Loose pieces in the row of colours that each of them has in the game most often."""
    rows: dict[int, Counter[int]] = defaultdict(Counter)
    for view in views:
        for cell in view.picture.cells:
            if cell:
                rows[cell.at][cell.row] += 1
    cells = tuple(
        cell._replace(row=rows[cell.at].most_common(1)[0][0]) if cell and cell.at in rows else cell
        for cell in pieces.cells
    )
    return replace(pieces, cells=cells)


class PageTools:
    """Finds where things are stored."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def start(self, table: str, index: int = 0) -> int:
        return start_of(self.session, table, index)

    def count(self, table: str, form: Form, index: int = 0) -> int:
        """How many pieces an entry has."""
        return size_of(self.session, table, index) // form.size

    def places(self, table: str, index: int, count: int, first: int = 0) -> tuple[int, ...]:
        """Where some colours are stored."""
        start = self.start(table, index) + first * 2
        return tuple(start + i * 2 for i in range(count))

    def choices(
        self, table: str, names: Sequence[str], count: int, first: Iterable[int] = ()
    ) -> tuple[Colours, ...]:
        """One choice for each palette of a table, with the most likely ones first."""
        order = dict.fromkeys((*first, *range(len(names))))
        return tuple(Colours(names[i], self.places(table, i, count), number=i) for i in order)


def some_names(names: Iterable[str], most: int = _MANY) -> str:
    """A short list of names."""
    found = list(dict.fromkeys(names))
    text = ", ".join(found[:most])
    return f"{text} and {len(found) - most} more" if len(found) > most else text


def numbered(names: dict[int, list[str]], count: int, word: str = "Colours") -> list[str]:
    """Names for palettes after what uses them."""
    return [
        f"{word} {i}: {some_names(names[i])}" if names.get(i) else f"{word} {i}"
        for i in range(count)
    ]
