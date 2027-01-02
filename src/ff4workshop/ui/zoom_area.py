"""Zooming and scrolling over a map, and finding tiles on the screen."""

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QWidget

CELL = 16
ZOOMS = (1, 2, 3, 4, 6)
WORLD_ZOOMS = (0.25, 0.5, 1, 2, 3, 4)
Area = tuple[int, int, int, int]
"""x, y, width, height, in tiles."""


class ZoomArea(QAbstractScrollArea):
    zoom_changed = Signal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.zoom: float = 2
        self._other_zoom: float = 1
        """The last zoom of the other kind of map: field maps or world maps."""
        self._zooms: tuple[float, ...] = ZOOMS
        self._waiting: tuple[int, int] | None = None
        """The tile to centre on once the window has its size."""
        self._pan: tuple[QPoint, QPoint] | None = None
        """Where the mouse took hold of the map, and the scroll bars at that moment."""

    @property
    def zooms(self) -> tuple[float, ...]:
        """The zooms for this kind of map."""
        return self._zooms

    def use_zooms(self, world: bool) -> None:
        """Go back to the zoom that this kind of map had last."""
        zooms = WORLD_ZOOMS if world else ZOOMS
        if zooms is not self._zooms:
            self._zooms = zooms
            self.zoom, self._other_zoom = self._other_zoom, self.zoom
            self.zoom_changed.emit(self.zoom)

    def set_zoom(self, zoom: float, around: QPoint | None = None) -> None:
        self._change_zoom(min(max(zoom, self.zooms[0]), self.zooms[-1]), around)

    def _change_zoom(self, zoom: float, around: QPoint | None = None) -> None:
        if zoom == self.zoom:
            return
        around = around or self.viewport().rect().center()
        origin = self.origin()
        point = ((around.x() - origin.x()) / self.zoom, (around.y() - origin.y()) / self.zoom)
        self.zoom = zoom
        self.update_scrollbars()
        self.horizontalScrollBar().setValue(round(point[0] * zoom - around.x()))
        self.verticalScrollBar().setValue(round(point[1] * zoom - around.y()))
        self.viewport().update()
        self.zoom_changed.emit(zoom)

    def step_zoom(self, direction: int, around: QPoint | None = None) -> None:
        """Go to the next zoom. The one now can be between two of them."""
        if direction > 0:
            following = [zoom for zoom in self.zooms if zoom > self.zoom][:1]
        else:
            following = [zoom for zoom in self.zooms if zoom < self.zoom][-1:]
        if following:
            self.set_zoom(following[0], around)

    def show_cell(self, x: int, y: int) -> None:
        """Scroll to a tile, if it is not already in view."""
        size = self.cell_size
        cell = QRect(x * size, y * size, size, size).translated(self.origin())
        inner = self.viewport().rect().adjusted(size, size, -size, -size)
        if not self.isVisible() or not inner.contains(cell):
            self.centre_on(x, y)

    def centre_on(self, x: int, y: int) -> None:
        """Scroll until a tile is in the middle, or as close to it as the map allows."""
        self._waiting = None if self.isVisible() else (x, y)
        view, size = self.viewport().size(), self.cell_size
        self.horizontalScrollBar().setValue(x * size + size // 2 - view.width() // 2)
        self.verticalScrollBar().setValue(y * size + size // 2 - view.height() // 2)

    @property
    def cell_size(self) -> int:
        return int(CELL * self.zoom)

    def map_size(self) -> QSize:
        """The size of the whole map on the screen."""
        raise NotImplementedError

    # Moving the map with the mouse

    def take_hold(self, point: QPoint) -> None:
        bars = QPoint(self.horizontalScrollBar().value(), self.verticalScrollBar().value())
        self._pan = point, bars
        self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)

    def pull(self, point: QPoint) -> bool:
        """Follow the mouse. False if it does not hold the map."""
        if self._pan is None:
            return False
        start, bars = self._pan
        self.horizontalScrollBar().setValue(bars.x() + start.x() - point.x())
        self.verticalScrollBar().setValue(bars.y() + start.y() - point.y())
        return True

    def let_go(self) -> None:
        self._pan = None

    def update_scrollbars(self) -> None:
        view, size = self.viewport().size(), self.map_size()
        for bar, whole, length in (
            (self.horizontalScrollBar(), size.width(), view.width()),
            (self.verticalScrollBar(), size.height(), view.height()),
        ):
            bar.setRange(0, max(0, whole - length))
            bar.setPageStep(length)
            bar.setSingleStep(max(CELL, self.cell_size))

    def origin(self) -> QPoint:
        """Where the map's corner is. A small map sits in the middle."""
        spare = self.viewport().size() - self.map_size()
        return QPoint(
            spare.width() // 2 if spare.width() > 0 else -self.horizontalScrollBar().value(),
            spare.height() // 2 if spare.height() > 0 else -self.verticalScrollBar().value(),
        )

    def resizeEvent(self, event) -> None:  # noqa: N802
        self.update_scrollbars()
        if self._waiting:
            self.centre_on(*self._waiting)

    def showEvent(self, event) -> None:  # noqa: N802
        if self._waiting:
            self.centre_on(*self._waiting)
        super().showEvent(event)

    def scrollContentsBy(self, dx: int, dy: int) -> None:  # noqa: N802
        self.viewport().update()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            step = event.angleDelta().y()
            if step:
                self.step_zoom(1 if step > 0 else -1, event.position().toPoint())
            event.accept()
            return
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            # Some mice already turn the wheel sideways with Shift.
            turned = event.angleDelta().y() or event.angleDelta().x()
            bar = self.horizontalScrollBar()
            lines = QApplication.wheelScrollLines() * turned / 120
            bar.setValue(round(bar.value() - lines * bar.singleStep()))
            event.accept()
            return
        super().wheelEvent(event)

    def cell_near(self, point: QPoint) -> tuple[int, int]:
        """The tile at a point, counting on past the edges of the map."""
        local, size = point - self.origin(), self.cell_size
        return local.x() // size, local.y() // size

    def cell_rect(self, x: int, y: int) -> QRectF:
        return self.area_rect((x, y, 1, 1))

    def area_rect(self, area: Area) -> QRectF:
        origin, size = self.origin(), self.cell_size
        x, y, width, height = area
        return QRectF(origin.x() + x * size, origin.y() + y * size, width * size, height * size)
