"""Ready-made edits of graphics and colours for the test sheets."""

from ff4workshop.model.data_refs import DataRef
from ff4workshop.services.pictures.book import PictureBook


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
