"""Getting around a map: showing all of it, going to a room, and scrolling during a drag."""

from PySide6.QtCore import QPoint, QTimer, Signal
from PySide6.QtWidgets import QWidget

from ff4workshop.model.maps import Grid
from ff4workshop.ui.zoom_area import CELL, Area, ZoomArea

_TURN_MS = 30
_SLOWEST, _FASTEST = 3, 48
"""How many pixels the map scrolls at once when the mouse drags past the edge."""


class MapArea(ZoomArea):
    fit_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.fitting = False
        """Whether the whole map is shown, also in a window of another size."""
        self._outside: QPoint | None = None
        """Where the mouse is past the edge while it drags."""
        self._scroller = QTimer(self, interval=_TURN_MS)
        self._scroller.timeout.connect(self._scroll_on)

    def grid(self) -> Grid | None:
        """The size of the map in tiles, or None without a map."""
        raise NotImplementedError

    # Showing all of it

    def fit(self) -> None:
        """Show the whole map until the user chooses another zoom."""
        self.fitting = True
        self._fit_now()
        self.fit_changed.emit()

    def _fit_now(self) -> None:
        if grid := self.grid():
            room = self.maximumViewportSize()
            size = min(room.width() // grid.width, room.height() // grid.height)
            self._change_zoom(min(max(size, 1), CELL * self.zooms[-1]) / CELL)
            self.update_scrollbars()

    def set_zoom(self, zoom: float, around: QPoint | None = None) -> None:
        fitted, self.fitting = self.fitting, False
        super().set_zoom(zoom, around)
        if fitted:
            self.fit_changed.emit()

    def use_zooms(self, world: bool) -> None:
        if self.fitting:
            # Each kind of map goes back to a usual zoom when it is not shown whole any more.
            smaller = [zoom for zoom in self.zooms if zoom <= self.zoom]
            self.zoom = smaller[-1] if smaller else self.zooms[0]
        super().use_zooms(world)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.fitting:
            self._fit_now()

    # Going to a place

    def show_area(self, area: Area) -> None:
        """Scroll until an area is in the middle, or as close to it as the map allows."""
        left, top, width, height = area
        self.centre_on(left + width // 2, top + height // 2)

    # Scrolling while the mouse drags

    def follow_drag(self, point: QPoint) -> None:
        """Keep scrolling while the mouse is past the edge."""
        outside = not self.viewport().rect().contains(point)
        self._outside = point if outside else None
        if outside and not self._scroller.isActive():
            self._scroller.start()

    def end_drag(self) -> None:
        self._outside = None
        self._scroller.stop()

    def _scroll_on(self) -> None:
        if self._outside is None:
            self._scroller.stop()
            return
        point, room = self._outside, self.viewport().rect()
        for bar, at, last in (
            (self.horizontalScrollBar(), point.x(), room.right()),
            (self.verticalScrollBar(), point.y(), room.bottom()),
        ):
            past = at if at < 0 else max(at - last, 0)
            if past:
                speed = min(max(abs(past) // 2, _SLOWEST), _FASTEST)
                bar.setValue(bar.value() + (speed if past > 0 else -speed))
        self.dragged_to(point)

    def dragged_to(self, point: QPoint) -> None:
        """The map has moved under a mouse that drags."""
