"""Showing something in its new place while the mouse drags it. Letting go makes the edit."""

from dataclasses import replace
from typing import TYPE_CHECKING

from ff4workshop.model.maps import GameMap, MapObject
from ff4workshop.services.object_tiles import Cells, ObjectTiles

if TYPE_CHECKING:
    from ff4workshop.ui.map_view import MapView


class ObjectDrag:
    def __init__(self, view: "MapView") -> None:
        self._view = view
        self.item: MapObject | None = None
        """What the mouse holds, as it is in the project."""
        self.map: GameMap | None = None
        """The map as it is in the project."""
        self.place: tuple[int, int] | None = None
        """Where the thing is shown now. None until it is dragged."""
        self._cells: Cells = {}

    def start(self, item: MapObject | None) -> None:
        self.drop()
        if item:
            self.item, self.map = item, self._view.scene.map

    def move(self, tiles: ObjectTiles, x: int, y: int) -> None:
        """Show the thing on another tile, with the floor as it will be."""
        if (x, y) == self.place:
            return
        self.place = (x, y)
        self._show(replace(self.item, x=x, y=y), tiles.moving(self.map, self.item, x, y))

    def put_back(self) -> None:
        """Show everything as it was, and let go."""
        if self.place:
            self._show(self.item, {})
        self.drop()

    def drop(self) -> MapObject | None:
        """Let go, because the map is drawn again anyway. Return what was held."""
        held = self.item
        self.item = self.map = self.place = None
        self._cells = {}
        return held

    def _show(self, item: MapObject, cells: Cells) -> None:
        restored = {cell: self.map.layer1[cell] for cell in self._cells}
        self._cells = cells
        objects = tuple(item if old == self.item else old for old in self.map.objects)
        self._view.show_moved(item, objects, restored | cells)
