"""New map tiles, and the row of colours of tiles and pieces, in the graphics window."""

from typing import TYPE_CHECKING

from ff4workshop.errors import WorkshopError
from ff4workshop.model.data_refs import MOVING_PICTURE, TILE_PICTURE, WORLD_PICTURE
from ff4workshop.model.pictures import SIDE
from ff4workshop.services.pictures.pages import IN_GAME
from ff4workshop.services.pictures.tile_making import TileMaker
from ff4workshop.ui.picture_bar import PictureActions
from ff4workshop.ui.pixel_tools import Tool

if TYPE_CHECKING:
    from ff4workshop.ui.picture_window import PictureWindow

_ROW_TIP = (
    "Click a piece to give it the row of the chosen colour. Each piece of 8 by 8 pixels can only "
    "use the colours of one row"
)
_WHY_NO_ROW = {MOVING_PICTURE: "Open the tile in the group Map tiles to choose its row"}


class TileWork:
    def __init__(self, window: "PictureWindow") -> None:
        self._window = window
        self._maker = TileMaker(window.book.maps)
        self.jumped = False
        """A stroke began on a piece with another row than the chosen colour."""
        window.tools.row_wanted.connect(self.change_row)
        window.tools.changed.connect(lambda: window.canvas.show_frame(None))
        window.acts.new_tile.triggered.connect(self.new_tile)

    def load(self) -> None:
        """Turn on what the page has."""
        window, tools = self._window, self._window.tools
        ref = window.ref
        kind = ref.kind if ref else None
        tools.takes_row = kind == TILE_PICTURE and window.parts.tile is not None
        action = window.column.actions_[Tool.ROW]
        on = kind in (TILE_PICTURE, WORLD_PICTURE)
        action.setEnabled(on)
        why = _WHY_NO_ROW.get(kind, "Only the tiles of maps can change to other colours here")
        PictureActions.explain(action, _ROW_TIP if on else why)
        if not on and tools.tool is Tool.ROW:
            tools.set_tool(Tool.PENCIL)
        window.top.new_tile.setVisible(kind == TILE_PICTURE)
        if kind == TILE_PICTURE:
            why, new = self._maker.why_no_tile(ref), window.acts.new_tile
            room = 0 if why else self._maker.room(ref)
            more = f"There is room for {room} more" if room > 1 else "There is room for one more"
            new.setEnabled(not why)
            PictureActions.explain(new, why or f"An empty tile to draw on. {more}")
        else:
            window.acts.new_tile.setEnabled(False)

    # The row of colours

    @property
    def _row(self) -> int:
        """The row of the chosen colour."""
        return self._window.colouring.number // self._window.page.row_size

    def change_row(self, x: int, y: int) -> None:
        """Give the piece at a pixel the row of the chosen colour."""
        window, parts = self._window, self._window.parts
        drawing, ref, row = window.canvas.drawing, window.ref, self._row
        cell = drawing.cell_at(x, y)
        if cell is None:
            return
        old = drawing.row_at(x, y)
        if old == row:
            window.say("It has this row already. Choose a colour in another row first.")
            return
        try:
            if parts.tile is not None:
                self._maker.set_tile_rows(ref, parts.tile, {cell: row})
            else:
                chosen = parts.number if parts.number is not None else parts.at(x, y)
                piece = int(parts.all.parts[chosen].name.split()[-1])
                self._maker.set_piece_row(ref, piece, old, row)
        except WorkshopError as error:
            window.say(f"{error}.")
            return
        window.take_over()

    def save(self, name: str, merge: object) -> None:
        """Store a stroke. Empty corners of a tile take the row that it was drawn in."""
        window, drawing = self._window, self._window.canvas.drawing
        page, rows = window.page, drawing.new_rows
        with window.book.session.step(name, page.ref, merge):
            if rows and drawing.changes():
                self._maker.set_tile_rows(page.ref, window.parts.tile, rows)
            window.book.save(page, drawing, name, merge)

    def explain_jump(self) -> None:
        """After a stroke that did not get the chosen colour."""
        window, jumped = self._window, self.jumped
        self.jumped = False
        if jumped and window.ref.kind in (TILE_PICTURE, WORLD_PICTURE):
            window.say(
                "This piece has another row of colours. To change that, choose a colour and click "
                "the piece with Colour row (C)."
            )

    def show_target(self, x: int, y: int) -> None:
        """A frame around what the tool for rows would change."""
        if self._window.tools.tool is Tool.ROW:
            self._window.canvas.show_frame((x // SIDE * SIDE, y // SIDE * SIDE, SIDE, SIDE))

    # New tiles

    def new_tile(self) -> None:
        """Make one, and open it alone."""
        window, found = self._window, []
        ref, row = window.ref, self._row or 1
        window.tools.cancel()
        if not window.attempt(lambda: found.append(self._maker.new_tile(ref, row))):
            return
        window.take_over()
        names = [view.name for view in window.page.views]
        window.choose_view(names.index(IN_GAME))
        window.choose_part(window.parts.find(f"Tile {found[0]}"))
        if window.tools.tool in (Tool.SELECT, Tool.ERASER, Tool.ROW):
            window.tools.set_tool(Tool.PENCIL)
        window.say(f"This is tile {found[0]}, still empty. Draw it, then paint with it on a map.")
