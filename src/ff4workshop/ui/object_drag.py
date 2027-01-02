"""Showing things in their new place while the mouse drags them. Letting go makes the edit."""

from collections.abc import Sequence
from typing import TYPE_CHECKING

from ff4workshop.model.maps import GameMap, MapObject
from ff4workshop.services.object_groups import kept_on_map, moved
from ff4workshop.services.object_tiles import Cells, ObjectTiles

if TYPE_CHECKING:
    from ff4workshop.ui.map_view import MapView


class ObjectDrag:
    def __init__(self, view: "MapView") -> None:
        self._view = view
        self.items: tuple[MapObject, ...] = ()
        """What the mouse holds, as it is in the project."""
        self.map: GameMap | None = None
        """The map as it is in the project."""
        self.offset: tuple[int, int] | None = None
        """How far they are from their place now. None until they are dragged."""
        self._from = (0, 0)
        self._cells: Cells = {}

    def start(self, items: Sequence[MapObject], x: int, y: int) -> None:
        """Take hold of things at a tile."""
        self.drop()
        if items:
            self.items, self.map, self._from = tuple(items), self._view.scene.map, (x, y)

    def move(self, tiles: ObjectTiles, x: int, y: int) -> None:
        """Show the things as if the tile were here, with the floor as it will be."""
        across, down = x - self._from[0], y - self._from[1]
        offset = kept_on_map(self.map, self.items, across, down)
        if offset == self.offset:
            return
        self.offset = offset
        after, cells, items = moved(tiles, self.map, self.items, *offset)
        self._show(items, after.objects, cells)

    def put_back(self) -> None:
        """Show everything as it was, and let go."""
        if self.offset:
            self._show(list(self.items), self.map.objects, {})
        self.drop()

    def drop(self) -> MapObject | None:
        """Let go, because the map is drawn again anyway. Return what was held, if it was one."""
        held = self.items[0] if len(self.items) == 1 else None
        self.items, self.map, self.offset = (), None, None
        self._cells = {}
        return held

    def _show(self, items: list[MapObject], objects: tuple[MapObject, ...], cells: Cells) -> None:
        restored = {cell: self.map.layer1[cell] for cell in self._cells}
        self._cells = cells
        self._view.show_moved(items, objects, restored | cells)
