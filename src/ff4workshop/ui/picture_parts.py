"""The poses or tiles of the picture in the graphics window, and its preview."""

from collections import Counter
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QTimer

from ff4workshop.model.data_refs import (
    MOVING_PICTURE,
    TILE_PICTURE,
    WEAPON_PICTURE,
    WORLD_PICTURE,
)
from ff4workshop.model.pictures import SIDE
from ff4workshop.rom.graphics import FIRST_EFFECT
from ff4workshop.services.pictures.drawing import Drawing, Place
from ff4workshop.services.pictures.effect_pages import SHEET
from ff4workshop.services.pictures.pages import PIECES, Page
from ff4workshop.services.pictures.parts import Part, Parts, parts_of
from ff4workshop.services.pictures.previews import preview_of
from ff4workshop.services.pictures.shapes import Box
from ff4workshop.services.pictures.tile_pieces import TilePieces
from ff4workshop.ui.pixel_paint import drawing_image, picture_colours

if TYPE_CHECKING:
    from ff4workshop.ui.picture_window import PictureWindow

_WAIT = 30
"""Milliseconds. A stroke changes the picture more often than anyone can see."""
_TILES = (TILE_PICTURE, WORLD_PICTURE)
_TILE_COLUMNS = 16
_PIECES_HINT = "The tiles are put together from these pieces. To draw a tile, use As in the game."

_REPEATED_HINT = (
    "You can draw on the whole background here. The game repeats its pieces, so what you draw "
    "shows at every place that has the same piece."
)


_WEAPON_HINT = "Only bows, whips and thrown weapons show the second picture."


class PictureParts(QObject):
    def __init__(self, window: "PictureWindow") -> None:
        super().__init__(window)
        self._window, self._canvas = window, window.canvas
        self._pieces = TilePieces(window.book.session)
        self.all: Parts | None = None
        """None if the picture has only one part."""
        self.number: int | None = None
        """The one that is open alone."""
        self.near: int | None = None
        """The one that was last clicked while all are shown."""
        self._counted: tuple[Page, Counter[int]] | None = None
        self._soon = QTimer(self, singleShot=True, interval=_WAIT)
        self._soon.timeout.connect(self._show_preview)
        self._canvas.pressed.connect(self._note)
        self._canvas.redrawn.connect(self._soon.start)

    def forget(self) -> None:
        """Another picture is going to be shown, or none."""
        self.all = self.number = self.near = None

    def load(self) -> None:
        """Find the parts of the picture that the window shows now."""
        window = self._window
        self.all = parts_of(window.page, window.view_number) if window.page else None
        count = len(self.all.parts) if self.all else 0
        if self.number is not None and self.number >= count:
            self.number = None
        if self.near is not None and self.near >= count:
            self.near = None

    @property
    def open(self) -> Part | None:
        return self.all.parts[self.number] if self.all and self.number is not None else None

    def find(self, name: str) -> int | None:
        """The number of the part with this name."""
        names = [part.name for part in self.all.parts] if self.all else []
        return names.index(name) if name in names else None

    def at(self, x: int, y: int) -> int | None:
        """The one at a pixel, if all of them are shown."""
        if self.all is None or self.number is not None or self._canvas.drawing is None:
            return None
        cell = self._canvas.drawing.cell_at(x, y)
        return None if cell is None else self.all.by_cell[cell]

    # Looking at all of it as the game shows it

    @property
    def is_preview(self) -> bool:
        """Whether the window shows a view that is only for looking."""
        view = self._window.page.views[self._window.view_number]
        return view.preview and not view.drawable and self.number is None

    @property
    def is_drawable_preview(self) -> bool:
        """The whole picture as in the game, and one can draw on it."""
        return self._window.page.views[self._window.view_number].drawable

    def hint(self) -> str:
        """What to do there."""
        window = self._window
        if self.is_drawable_preview:
            return _REPEATED_HINT
        if not self.is_preview:
            if self._view_name == PIECES and window.ref.kind in _TILES and self.number is None:
                shared = window.book.sharing(window.ref)
                return f"{_PIECES_HINT} {shared}"
            if window.ref.kind == WEAPON_PICTURE and FIRST_EFFECT <= window.ref.index != SHEET:
                return _WEAPON_HINT
            return ""
        word = self.all.word.lower()[:-1] if self.all else "piece"
        return f"This is how it looks in the game. Click a {word} to draw on it."

    def target(self, at: Place) -> Box | None:
        """What a click at a pixel opens."""
        x, y = at
        return self.region(at) or (x // SIDE * SIDE, y // SIDE * SIDE, SIDE, SIDE)

    def open_at(self, x: int, y: int) -> None:
        """Open the pose or tile at a pixel. If there are none, open the piece."""
        window, part = self._window, self.at(x, y)
        if part is not None:
            window.choose_part(part)
            return
        cell = self._canvas.drawing.cell_at(x, y)
        if cell is None:
            return
        piece = self._canvas.drawing.picture.cells[cell].at
        for number, view in enumerate(window.page.views):
            cells = view.picture.cells
            found = next((i for i, one in enumerate(cells) if one and one.at == piece), None)
            if view.name == PIECES and found is not None:
                window.choose_view(number)
                window.choose_part(self.all.by_cell[found])

    def places(self, at: Place) -> int:
        """How often the game shows the piece at a pixel."""
        page, drawing = self._window.page, self._canvas.drawing
        if self._counted is None or self._counted[0] is not page:
            shown = [v.picture for v in page.views if v.preview] or [page.views[0].picture]
            count = Counter(cell.at for picture in shown for cell in picture.cells if cell)
            self._counted = page, count
        return self._counted[1][drawing.picture.cells[drawing.cell_at(*at)].at]

    def region(self, at: Place) -> Box | None:
        """The pixels of the pose or tile at a pixel, if all of them are shown."""
        part = self.at(*at)
        return None if part is None else _pixels(self.all.parts[part].box)

    def outlines(self) -> list[Box]:
        """The edges between the parts. Pieces have the lines of the grid anyway."""
        if self.all is None or self.number is not None or self._view_name == PIECES:
            return []
        return [_pixels(part.box) for part in self.all.parts]

    @property
    def by_tiles(self) -> bool:
        """Whether only whole tiles can be selected."""
        return self._window.ref.kind in (*_TILES, MOVING_PICTURE)

    @property
    def has_preview(self) -> bool:
        """Tiles say little alone. How they look in the game is a view of its own."""
        page = self._window.page
        return bool(page.views) and not page.sheet and page.ref.kind not in _TILES

    @property
    def _view_name(self) -> str:
        return self._window.page.views[self._window.view_number].name

    def _note(self, x: int, y: int) -> None:
        part = self.at(x, y)
        if part is not None and part != self.near:
            self.near = part
            self._soon.start()

    def show_place(self, at: Place | None) -> None:
        """Tell what is under the mouse."""
        window, canvas = self._window, self._canvas
        window.colouring.mark_row(window.tools.row_for(at) if at else None)
        if canvas.looking:
            canvas.show_frame(self.target(at) if at else None)
        elif at:
            window.tile_work.show_target(*at)
        if at is None:
            window.place.setText("")
            return
        text, count = f"x {at[0]}, y {at[1]}", self.places(at)
        part = self.at(*at)
        if part is not None:
            text = f"{self.all.parts[part].name}, {text}"
        if not count and window.ref.kind in _TILES:
            text = f"{text}. No tile uses it"
        window.place.setText(f"{text}. Used in {count} places" if count > 1 else text)

    # The strip below the picture

    def show(self, whole: Drawing) -> None:
        window, bar, chosen = self._window, self._window.part_bar, self.number
        one = window.acts.one
        one.setEnabled(self.all is not None)
        one.setChecked(chosen is not None)
        window.acts.explain(
            one, "Work on only one pose or tile, as large as it fits" if self.all
            else "This picture has only one part",
        )  # fmt: skip
        bar.setVisible(chosen is not None)
        if chosen is None:
            return
        picture, parts = whole.picture, self.all
        image = drawing_image(whole, picture_colours(window.colouring.values))
        bar.load(image, picture.columns, parts)
        mine = {picture.cells[i].at for i in parts.parts[chosen].cells if picture.cells[i]}
        same = {parts.by_cell[i] for at in mine for i in whole.users[at]} - {chosen}
        word = parts.word.lower()
        word = word[:-1] if len(same) == 1 else word
        about = f"Drawing here also changes {len(same)} other {word}" if same else ""
        bar.show_part(self.open.name, about, chosen, same, self._why_no_copy())

    @property
    def tile(self) -> int | None:
        """The map tile that is open alone."""
        if self.open is None or self._window.ref.kind not in _TILES or self._view_name == PIECES:
            return None
        return self.open.box[1] // 2 * _TILE_COLUMNS + self.open.box[0] // 2

    def _why_no_copy(self) -> str | None:
        tile = self.tile
        return None if tile is None else self._pieces.why_no_copy(self._window.ref, tile)

    def own_copy(self) -> None:
        self._pieces.own_copy(self._window.ref, self.tile, self._window.ref)

    # The preview

    def _show_preview(self) -> None:
        window, page = self._window, self._window.page
        if page is None or not self.has_preview or self._canvas.drawing is None:
            return
        number = self.near if self.number is None else self.number
        if number is None and page.ref.kind == MOVING_PICTURE:
            number = 0
        chosen = self.all.parts[number] if self.all and number is not None else None
        preview = preview_of(window.book.session, page, window.view_number, chosen)
        window.preview.show_preview(preview, lambda each: Drawing(window.book.store, each))
        window.preview.redraw(self._canvas.drawing.keep(), window.colouring.values)


def _pixels(box: Box) -> Box:
    x, y, width, height = (side * SIDE for side in box)
    return x, y, width, height
