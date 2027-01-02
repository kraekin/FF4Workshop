"""The rooms that the Room tool can draw with the current tileset."""

from collections.abc import Callable

from PySide6.QtCore import Signal

from ff4workshop.errors import WorkshopError
from ff4workshop.services.painting import Pattern
from ff4workshop.services.room_styles import Border, sized
from ff4workshop.services.stamps import Stamp
from ff4workshop.ui.stamp_list import _STAMP, StampList

_SHOWN = 5
"""How many tiles of floor a picture has, across."""


class RoomList(StampList):
    changed = Signal()
    """A room was added, renamed or deleted."""

    KIND = "room"
    SAVE = "Take from selection..."
    SAVE_TIP = "Keep the walls and floor of the selected room, to draw others like it"
    EMPTY = (
        "No rooms for this tileset yet. Select a whole room on a map, with its walls, then "
        "choose Take from selection."
    )

    def __init__(self) -> None:
        super().__init__()
        self._last: dict[int, tuple[Pattern, Border]] = {}
        """The tiles of the room chosen last, for each tileset."""

    def _ready_made(self) -> list[Stamp]:
        return self._ready.rooms(*self._scene.stamp_keys) if self._ready else []

    def _shown(self, stamp: Stamp) -> tuple[Pattern, str]:
        sample = stamp.pattern
        size = sample.width - 1 + _SHOWN, sample.height - 1 + _SHOWN - 1
        text = f"At least {sample.width} by {sample.height}"
        return sized(sample, stamp.border, *size), text

    @property
    def usual(self) -> Stamp | None:
        """The room chosen last for this tileset, or else the first one."""
        try:
            own = self._library.for_tileset(*self._scene.stamp_keys)
        except WorkshopError:
            own = []
        rooms = [*own, *self._ready_made()]
        last = self._last.get(self._scene.stamp_keys[0])
        same = (room for room in rooms if (room.pattern, room.border) == last)
        return next(same, rooms[0] if rooms else None)

    def _change(self, work: Callable[[], None]) -> None:
        super()._change(work)
        self.changed.emit()

    def show_chosen(self, room: Stamp | None) -> None:
        """Mark the room that the tool draws."""
        if room:
            self._last[self._scene.stamp_keys[0]] = room.pattern, room.border
        for row in range(self.stamps.count()):
            if room and self.stamps.item(row).data(_STAMP) == room:
                self.stamps.setCurrentRow(row)
                return
        self.stamps.setCurrentRow(-1)
