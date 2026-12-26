"""The window for changing how tiles look. World maps have one of their own."""

from collections.abc import Callable
from typing import TYPE_CHECKING

from ff4workshop.services.pictures.pages import IN_GAME
from ff4workshop.services.pictures.tile_pieces import tileset_of
from ff4workshop.ui.tileset_dialog import TilesetDialog
from ff4workshop.ui.world_tileset_dialog import WorldTilesetDialog

if TYPE_CHECKING:
    from ff4workshop.ui.map_view import MapView


class TilesetWindows:
    def __init__(self, view: "MapView", apply: Callable) -> None:
        self._view, self._apply = view, apply
        self.dialog: TilesetDialog | WorldTilesetDialog | None = None

    def open(self, tile: int) -> None:
        kind = TilesetDialog if self._view.scene.map.world is None else WorldTilesetDialog
        if not isinstance(self.dialog, kind):
            self.close()
            self.dialog = kind(self._view.editor, self._apply, self._view)
            self.dialog.picture_wanted.connect(self._view.picture_wanted)
        self.dialog.load(self._view.scene, tile)
        self.dialog.show()
        self.dialog.raise_()

    def draw(self, tile: int) -> None:
        """Open the picture of a tile in the window for graphics."""
        here = self._view.scene.map
        ref = tileset_of(here.graphics, here.world)
        self._view.picture_wanted.emit(ref, IN_GAME, f"Tile {tile}")

    def refresh(self) -> None:
        """Show the tileset as it is now."""
        if self.dialog:
            self.dialog.load(self._view.scene)

    def map_changed(self) -> None:
        """Go on with the tileset of the new map.

        A window for field maps cannot show a world map, or the other way round.
        """
        world = self._view.scene.map.world is not None
        if self.dialog and isinstance(self.dialog, WorldTilesetDialog) != world:
            self.close()
        self.refresh()

    def close(self) -> None:
        if self.dialog:
            self.dialog.close()
            self.dialog.deleteLater()
            self.dialog = None
