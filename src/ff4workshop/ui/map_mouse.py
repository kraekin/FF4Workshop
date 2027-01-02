"""What the mouse does on the map in each mode, for the map view."""

from PySide6.QtCore import QPoint

from ff4workshop.model.maps import EventTrigger, MapObject, Npc
from ff4workshop.services.details import describe
from ff4workshop.services.world_rules import places_at

TILES, OBJECTS, EVENTS = range(3)


class MapMouse:
    """A part of MapView. It uses the view's canvas, painter and object tools."""

    def objects_at(self, x: int, y: int) -> list[MapObject]:
        found = [item for item in self.scene.map.objects if (item.x, item.y) == (x, y)]
        if self.mode == EVENTS:
            found = [item for item in found if isinstance(item, EventTrigger | Npc)]
        # Characters who are there when the game starts come first.
        return sorted(found, key=lambda item: isinstance(item, Npc) and not item.visible_at_start)

    def _cell_clicked(self, x: int, y: int) -> None:
        self.last_cell = (x, y)
        if self.scene.map.world is not None:
            self.bottom.world_form.show_tile(x, y)
        if self.mode == TILES:
            self.painter.press(x, y)
            return
        if self.mode == OBJECTS:
            self.objects.press(x, y)
            return
        found = self.objects_at(x, y)
        # Clicking again moves on to the next thing in the same place.
        current = self.canvas.selected_object
        at = found.index(current) + 1 if current in found else 0
        self.show_object(found[at % len(found)] if found else None)

    def _released(self) -> None:
        if self.mode == TILES:
            self.painter.release()
        elif self.mode == OBJECTS:
            self.objects.release()

    def _take_tile(self, x: int, y: int) -> bool:
        """Paint with the tile that was right-clicked. False if there are no tiles to take."""
        if self.mode != TILES or not self.painter.usable:
            return False
        self.last_cell = (x, y)
        if self.scene.map.world is not None:
            self.bottom.world_form.show_tile(x, y)
        self.painter.take(x, y)
        return True

    def _menu_wanted(self, x: int, y: int, place: QPoint) -> None:
        self.last_cell = (x, y)
        if self.mode == OBJECTS:
            self.objects.put_back()
            found = self.objects_at(x, y)
            if not any(item in found for item in self.objects.chosen):
                self.show_object(found[0] if found else None)
        else:
            if self.mode == TILES:
                # A stroke that is still going on ends here.
                self.painter.release()
            if self.mode != TILES or self.painter.selection is None:
                self.canvas.select_cell(x, y)
        self.menu_wanted.emit(x, y, place)

    def _dragged(self, x: int, y: int) -> None:
        if self.mode == TILES:
            self.painter.drag(x, y)
            self.last_cell = self.scene.map.grid.nearest(x, y)
        elif self.mode == OBJECTS:
            self.objects.drag(x, y)

    def _cell_double_clicked(self, x: int, y: int) -> None:
        if self.mode == TILES or self.objects.placing:
            self._cell_clicked(x, y)
            return
        for item in self.objects_at(x, y):
            target = describe(self.maps, item).target
            if target:
                self.go_to(*target)
                return

    def _hovered(self, x: int, y: int) -> None:
        if x < 0 or not self.scene or self.scene.map.layer1 is None:
            self.status.emit("")
            return
        names = [describe(self.maps, item).title for item in self.objects_at(x, y)]
        cell = self.scene.map.grid.cell(x, y)
        if self.scene.map.world is not None:
            names += [place.text for place in places_at(self.scene.map.world, x, y)]
        tiles = f"Tile {self.scene.map.layer1[cell]}"
        if self.scene.map.layer2:
            tiles += f", behind it {self.scene.map.layer2[cell]}"
        area = self.painter.selection
        if self.mode == TILES and area and area[2:] != (1, 1):
            names.insert(0, f"Selected {area[2]} by {area[3]}")
        self.status.emit("    ".join([f"{x}, {y}", tiles, *names[:3]]))
