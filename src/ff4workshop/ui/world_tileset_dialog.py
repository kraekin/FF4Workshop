"""Putting a tile of a world map together from four pieces of 8 by 8 pixels."""

from PySide6.QtWidgets import QWidget

from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.world_tiles import COLOUR_SETS, GRAPHIC_COUNT
from ff4workshop.ui.map_form import Apply
from ff4workshop.ui.tile_builder import TileBuilder


class WorldTilesetDialog(TileBuilder):
    ROW = 16

    def __init__(self, editor: MapEditor, apply: Apply, parent: QWidget) -> None:
        names = [f"Colours {number}" for number in range(COLOUR_SETS)]
        super().__init__(editor, apply, "world_tileset", names, parent)

    @property
    def _world(self) -> int:
        return self._scene.map.world

    @property
    def _piece(self) -> int:
        return self._editor.worlds.corners(self._world, self._tile)[self._corner]

    @property
    def _set(self) -> int:
        return self._editor.worlds.colours(self._world, self._piece)

    def _pieces(self) -> list[bytes]:
        return [self._scene.tiles.graphic(piece) for piece in range(GRAPHIC_COUNT)]

    def _sharing(self, piece: int) -> str:
        return f"{super()._sharing(piece)} The colours belong to the piece."

    def _set_piece(self, piece: int) -> None:
        world = self._world
        if piece != self._piece:
            self._apply(
                lambda: self._editor.worlds.set_corner(world, self._tile, self._corner, piece)
            )

    def _set_colours(self, number: int) -> None:
        world, piece = self._world, self._piece
        if number != self._set:
            self._apply(lambda: self._editor.worlds.set_colours(world, piece, number))
