"""The Stamps and Rooms pages beside the map: choosing from them and saving to them."""

from ff4workshop.errors import WorkshopError
from ff4workshop.services.room_styles import learn
from ff4workshop.services.stamps import Stamp
from ff4workshop.ui.tools import Tool


class MapKeeping:
    """A part of MapView. It uses its panels and painter."""

    def _connect_keeping(self) -> None:
        self._tool_before = self.painter.tool
        stamps, rooms = self.top.stamps, self.top.rooms
        stamps.picked.connect(lambda stamp: self.painter.set_pattern(stamp.pattern))
        stamps.save_wanted.connect(self.save_stamp)
        stamps.failed.connect(self._failed)
        rooms.picked.connect(self._room_picked)
        rooms.changed.connect(self._offer_room)
        rooms.save_wanted.connect(self.save_room)
        rooms.failed.connect(self._failed)

    def _offer_room(self) -> None:
        """Have a room ready for the tool that fits the tileset."""
        room = self.top.rooms.usual
        self.painter.room = room
        self.top.rooms.show_chosen(room)

    def _room_picked(self, room: Stamp) -> None:
        self.top.rooms.show_chosen(room)
        self.painter.set_room(room)

    def _follow_tool(self) -> None:
        """Show the rooms when the user takes the Room tool, and the tiles for another one."""
        tool, before = self.painter.tool, self._tool_before
        self._tool_before = tool
        if tool is not before and Tool.ROOM in (tool, before):
            self.top.show_rooms(tool is Tool.ROOM)

    def save_stamp(self) -> None:
        pattern = self.painter.selected_pattern()
        if pattern:
            self.top.stamps.add(pattern)

    def save_room(self) -> None:
        """Keep the walls and floor of the selected room."""
        area, scene, painter = self.painter.selection, self.scene, self.painter
        if area is None:
            return
        flags = scene.flags
        never = [tile for tile, flag in enumerate(flags) if flag.trigger]
        layers = {layer: scene.layer(layer) for layer in (0, 1) if scene.layer(layer) is not None}
        try:
            pattern, border = learn(
                layers, area, painter.active, painter.both,
                lambda tile: flags[tile].walkable, never, scene.map.grid,
            )  # fmt: skip
        except WorkshopError as error:
            self._failed(str(error))
            return
        room = self.top.rooms.add(pattern, border)
        if room:
            self._room_picked(room)
