"""Opening maps and making new rooms, for the map view."""

from ff4workshop.model.maps import is_high
from ff4workshop.services.map_areas import room_area
from ff4workshop.services.new_rooms import EmptyRoom, NewRooms
from ff4workshop.ui.new_room_dialog import Wanted, choose_room


class MapOpening:
    """A part of MapView. It uses the view's canvas, lists and panels."""

    def open_map(self, number: int) -> None:
        if self.scene and self.scene.map.number == number:
            return
        self.painter.cancel()
        self.objects.cancel()
        if self.scene and self.canvas.picture:
            self._left_at[self.scene.map.number] = self.canvas.centre_cell()
        self.last_cell = None
        self._show_scene(self.maps.get(number))
        self.tilesets.map_changed()
        self._go_to_start()
        self.bottom.show_map()
        self.scripts.open(None)
        self.list.select(number)
        self.history.visit(number)
        self.map_opened.emit(number)

    def _go_to_start(self) -> None:
        """Show what was shown last time, or else the room, or an entrance of a world map."""
        game_map = self.scene.map
        place = self._left_at.get(game_map.number)
        if game_map.world is not None:
            first = next(((o.x, o.y) for o in game_map.objects), (0, 0))
            self.canvas.centre_on(*(place or first))
            self.bottom.world_form.show_tile(*(place or first))
        elif place:
            self.canvas.centre_on(*place)
        elif game_map.layer1 is not None:
            self.canvas.show_area(room_area(game_map))

    def go_to(self, number: int, x: int, y: int) -> None:
        self.open_map(number)
        self.last_cell = (x, y)
        self.canvas.select_cell(x, y)
        self.canvas.show_cell(x, y)

    def make_room(self) -> None:
        """Make a room out of the next empty map number, and open it."""
        self._make_room(choose_room(self, self.maps, high=is_high(self.scene.map.number)))

    def make_room_here(self) -> None:
        """Turn an empty map number into a room, which starts empty or as a copy of another."""
        self._make_room(choose_room(self, self.maps, self.scene.map.number))

    def _make_room(self, wanted: Wanted | None) -> None:
        if wanted is None:
            return
        rooms, number, room = NewRooms(self.editor, self.objects.editor), wanted.number, wanted.room
        if isinstance(room, EmptyRoom):
            made = self.edit(lambda: rooms.make_empty(number, room))
        else:
            made = self.edit(lambda: rooms.make(number, room, things=wanted.things))
        if made and number != self.scene.map.number:
            self.reload(number)
