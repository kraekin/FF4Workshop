"""Ready-made edits of graphics and colours for the test sheets."""

from collections.abc import Sequence

from ff4workshop.model.data_refs import TILE_PICTURE, DataRef
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.pictures.colour_tools import Change
from ff4workshop.services.pictures.drawing import Drawing
from ff4workshop.services.pictures.parts import Part, parts_of
from ff4workshop.services.pictures.patches import Lift, Patch, copy, lift
from ff4workshop.services.pictures.tile_making import TileMaker
from ff4workshop.services.pictures.tile_pieces import TilePieces


class PictureEdits:
    def __init__(self, book: PictureBook) -> None:
        self._book = book

    def box(
        self, kind: str, index: int, x: int, y: int, width: int, height: int, colour: int
    ) -> None:  # fmt: skip
        """Fill a rectangle with a colour."""
        page = self._book.pages[DataRef(kind, index)]
        drawing = self._book.drawing(page, 0)
        for down in range(y, y + height):
            for right in range(x, x + width):
                drawing.put(right, down, colour)
        self._book.save(page, drawing)

    def turn(self, kind: str, index: int) -> None:
        """Put a picture upside down."""
        page = self._book.pages[DataRef(kind, index)]
        old, new = self._book.drawing(page, 0), self._book.drawing(page, 0)
        width, height = old.picture.width, old.picture.height
        for y in range(height):
            for x in range(width):
                colour = old.colour_at(x, height - 1 - y)
                if colour is not None:
                    new.put(x, y, colour)
        self._book.save(page, new)

    def rows(self, kind: str, index: int, part: str, rows: Sequence[str]) -> None:
        """Draw a pose or tile. Each text is a row, with the number of the colour for each pixel,
        and dots where one can see through."""
        drawing, _ = self._part(kind, index, part)
        for y, row in enumerate(rows):
            for x, colour in enumerate(row):
                drawing.put(x, y, 0 if colour == "." else int(colour, 16))
        self._book.save(self._book.pages[DataRef(kind, index)], drawing)

    def replace(self, kind: str, index: int, colours: dict[str, int]) -> None:
        """Draw everything that has one colour in another one."""
        drawing, _ = self._part(kind, index)
        size = drawing.picture.width, drawing.picture.height
        for y in range(size[1]):
            for x in range(size[0]):
                if (new := colours.get(str(drawing.colour_at(x, y)))) is not None:
                    drawing.put(x, y, new)
        self._book.save(self._book.pages[DataRef(kind, index)], drawing)

    def swap(self, kind: str, index: int, first: str, second: str) -> None:
        """Exchange two of red, green and blue in the colours that a picture has."""
        page = self._book.pages[DataRef(kind, index)]
        colours = page.colours[0]
        one, two = ("red green blue".split().index(name) * 5 for name in (first, second))
        new = {}
        for number, at in enumerate(colours.places):
            if at is not None:
                value = self._book.colour(colours, number)
                a, b = value >> one & 31, value >> two & 31
                rest = value & ~(31 << one | 31 << two)
                new[number] = rest | b << one | a << two
        self._book.set_colours(page, colours, new)

    def flip(self, kind: str, index: int, part: str) -> None:
        """Put one pose upside down, as the button in the window does."""
        page = self._book.pages[DataRef(kind, index)]
        drawing, values = self._part(kind, index, part)
        whole = 0, 0, drawing.picture.width, drawing.picture.height
        lifted = lift(drawing, values, whole)
        Lift(lifted.patch.flipped(False), lifted.below, whole).put(drawing, values, 0, 0)
        self._book.save(page, drawing)

    def paste(self, kind: str, index: int, source: list, x: int, y: int) -> None:
        """Copy a whole picture into another one. Each colour becomes the nearest there."""
        patch = self._whole(*source)
        page = self._book.pages[DataRef(kind, index)]
        drawing, values = self._part(kind, index)
        box = x, y, patch.width, patch.height
        Lift(patch, drawing.keep(), box).put(drawing, values, x, y)
        self._book.save(page, drawing)

    def own_tile(self, kind: str, index: int, tile: int, colour: int) -> None:
        """Give a tile its own copy, and draw a cross on it."""
        ref = DataRef(kind, index)
        TilePieces(self._book.session).own_copy(ref, tile, ref)
        drawing, _ = self._part(kind, index, f"Tile {tile}")
        for i in range(16):
            for x in (i, 15 - i):
                drawing.put(x, i, colour)
        self._book.save(self._book.pages[ref], drawing)

    def new_tile(self, kind: str, index: int, upper: Sequence[int], lower: Sequence[int]) -> None:
        """Make a tile whose upper and lower half have a row and a colour each."""
        ref = DataRef(kind, index)
        maker = TileMaker(self._book.maps)
        tile = maker.new_tile(ref, upper[0])
        maker.set_tile_rows(ref, tile, dict.fromkeys((2, 3), lower[0]))
        drawing, _ = self._part(kind, index, f"Tile {tile}")
        drawing.paint((x, y, (upper, lower)[y // 8][1]) for y in range(16) for x in range(16))
        self._book.save(self._book.pages[ref], drawing)

    def adjust(self, kind: str, index: int, hue: int, strength: int, bright: int) -> None:
        """Change all colours of a picture together."""
        page = self._book.pages[DataRef(kind, index)]
        colours, change = page.colours[0], Change(hue, strength, bright)
        values = self._book.colour_values(colours)
        # The first row of a tileset belongs to the text window.
        first = page.row_size if kind == TILE_PICTURE else 0
        usable = [i for i, at in enumerate(colours.places) if at is not None and i >= first]
        self._book.set_colours(page, colours, {i: change.of(values[i]) for i in usable})

    def _whole(self, kind: str, index: int) -> Patch:
        drawing, values = self._part(kind, index)
        return copy(drawing, values, (0, 0, drawing.picture.width, drawing.picture.height))

    def _part(self, kind: str, index: int, name: str = "") -> tuple[Drawing, list[int]]:
        """A picture or one pose or tile of it, with the colours that the game has for it."""
        page = self._book.pages[DataRef(kind, index)]
        found: Part | None = None
        if name:
            found = next(part for part in parts_of(page, 0).parts if part.name == name)
        return self._book.drawing(page, 0, found), self._book.colour_values(page.colours[0])
