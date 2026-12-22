"""The map view: zooming, scrolling, selecting and overlays."""

from dataclasses import replace

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QImage,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QWheelEvent,
)
from PySide6.QtWidgets import QAbstractScrollArea, QFrame, QWidget

from ff4workshop.model.maps import Chest, Door, EventTrigger, MapObject, Npc
from ff4workshop.services.painting import LAYER1
from ff4workshop.services.scene import CELLS, SIZE, Scene
from ff4workshop.ui.kit import ACCENT, COLORS
from ff4workshop.ui.map_picture import MapPicture, walking_image

CELL = 16
ZOOMS = (1, 2, 3, 4, 6)
MARKER_COLOURS = {Chest: "#e3b341", Door: "#58a6ff", EventTrigger: "#d773e0", Npc: "#56d364"}
_TICK_MS = 66
_TICK_TIME = 4


class MapCanvas(QAbstractScrollArea):
    hovered = Signal(int, int)
    """The tile under the mouse, or -1, -1."""
    clicked = Signal(int, int)
    dragged = Signal(int, int)
    """The mouse moved to another tile with the left button down. It may be off the map."""
    released = Signal()
    clicked_outside = Signal()
    """A click next to the map, where there are no tiles."""
    double_clicked = Signal(int, int)
    menu_wanted = Signal(int, int, QPoint)
    """A right click on a tile, and where on the screen it was."""
    zoom_changed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMinimumSize(320, 240)
        self.viewport().setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.picture: MapPicture | None = None
        self.message = ""
        self.zoom = 2
        self.show_markers = False
        self.show_grid = False
        self.selected_object: MapObject | None = None
        self.selected_cell: tuple[int, int] | None = None
        self._selection: tuple[int, int, int, int] | None = None
        self._problems: list[tuple[int, int]] = []
        self._labels: list[tuple[int, int, str]] = []
        self._brush: QImage | None = None
        self._show_brush = False
        self._hover: tuple[int, int] | None = None
        self._pressed: tuple[int, int] | None = None
        self._image: QImage | None = None
        self._walking: QImage | None = None
        self._show_walking = False
        self._drag: tuple[QPoint, QPoint] | None = None
        self._timer = QTimer(self, interval=_TICK_MS)
        self._timer.timeout.connect(self._tick)

    # Content

    def set_scene(self, scene: Scene | None, message: str = "") -> None:
        old = self.picture
        self.message = message
        self.picture = MapPicture(scene) if scene else None
        if old and self.picture:
            for name in ("show_layer1", "show_layer2", "show_characters", "show_hidden"):
                setattr(self.picture, name, getattr(old, name))
        self.selected_object = self.selected_cell = None
        self._walking = None
        self.refresh()
        self._update_scrollbars()

    def refresh(self) -> None:
        self._image = self.picture.draw() if self.picture else None
        self.viewport().update()

    def paint(self, layer: int, cells: dict[int, int]) -> None:
        """Change tiles in the picture. The project is changed separately."""
        area = self.picture.paint(layer, cells)
        self._walking = None
        zoom, origin = self.zoom, self._origin()
        view = QRect(area.topLeft() * zoom + origin, area.size() * zoom)
        self.viewport().update(self.viewport().rect() if self._show_walking else view)

    def set_selection(self, area: tuple[int, int, int, int] | None) -> None:
        """Outline an area: x, y, width, height."""
        self._selection = area
        self.selected_cell = None
        self.viewport().update()

    def set_brush(self, image: QImage | None, shown: bool) -> None:
        """Show what a click would paint, or only the tile it would start at."""
        self._brush, self._show_brush = image, shown
        self.viewport().update()

    def show_objects(self) -> None:
        """Draw the things on the map again, after they have changed in the scene."""
        self.selected_object = self.selected_cell = None
        self.picture.chosen_npc = None
        self.refresh()

    def show_moved(
        self, item: MapObject, objects: tuple[MapObject, ...], cells: dict[int, int]
    ) -> None:
        """Draw one thing in another place, and the layer 1 tiles that change with it."""
        scene = self.picture.scene
        scene.show_objects(replace(scene.map, objects=objects))
        if cells:
            self.paint(LAYER1, cells)
        if isinstance(item, Npc):
            self.refresh()
        self.select_object(item)

    def set_problems(self, cells: list[tuple[int, int]]) -> None:
        if cells != self._problems:
            self._problems = cells
            self.viewport().update()

    def set_labels(self, places: list[tuple[int, int, str]]) -> None:
        """Mark tiles with a name: x, y, name."""
        self._labels = places
        self.viewport().update()

    def set_option(self, name: str, on: bool) -> None:
        if self.picture:
            setattr(self.picture, name, on)
            self.refresh()

    def set_markers(self, on: bool) -> None:
        self.show_markers = on
        self.viewport().update()

    def set_grid(self, on: bool) -> None:
        self.show_grid = on
        self.viewport().update()

    def set_walking(self, on: bool) -> None:
        self._show_walking = on
        self.viewport().update()

    def set_animated(self, on: bool) -> None:
        if on:
            self._timer.start()
        else:
            self._timer.stop()

    def select_object(self, item: MapObject | None) -> None:
        self.selected_object = item
        self.selected_cell = (item.x, item.y) if item else None
        if self.picture:
            chosen = item.index if isinstance(item, Npc) else None
            if chosen != self.picture.chosen_npc:
                self.picture.chosen_npc = chosen
                self.refresh()
        self.viewport().update()

    def select_cell(self, x: int, y: int) -> None:
        self.select_object(None)
        self.selected_cell = (x, y)

    def _tick(self) -> None:
        if self.picture and self.isVisible():
            scene = self.picture.scene
            if scene.advance(scene.time + _TICK_TIME):
                self.refresh()

    # Zoom and scrolling

    def set_zoom(self, zoom: int, around: QPoint | None = None) -> None:
        zoom = min(max(zoom, ZOOMS[0]), ZOOMS[-1])
        if zoom == self.zoom:
            return
        around = around or self.viewport().rect().center()
        origin = self._origin()
        point = ((around.x() - origin.x()) / self.zoom, (around.y() - origin.y()) / self.zoom)
        self.zoom = zoom
        self._update_scrollbars()
        self.horizontalScrollBar().setValue(round(point[0] * zoom - around.x()))
        self.verticalScrollBar().setValue(round(point[1] * zoom - around.y()))
        self.viewport().update()
        self.zoom_changed.emit(zoom)

    def step_zoom(self, direction: int, around: QPoint | None = None) -> None:
        at = ZOOMS.index(self.zoom) + direction
        if 0 <= at < len(ZOOMS):
            self.set_zoom(ZOOMS[at], around)

    def show_cell(self, x: int, y: int) -> None:
        """Scroll to a tile, if it is not already in view."""
        size = CELL * self.zoom
        cell = QRect(x * size, y * size, size, size).translated(self._origin())
        if self.viewport().rect().adjusted(size, size, -size, -size).contains(cell):
            return
        view = self.viewport().size()
        self.horizontalScrollBar().setValue(x * size + size // 2 - view.width() // 2)
        self.verticalScrollBar().setValue(y * size + size // 2 - view.height() // 2)

    def _update_scrollbars(self) -> None:
        view, size = self.viewport().size(), SIZE * self.zoom if self.picture else 0
        for bar, length in (
            (self.horizontalScrollBar(), view.width()),
            (self.verticalScrollBar(), view.height()),
        ):
            bar.setRange(0, max(0, size - length))
            bar.setPageStep(length)
            bar.setSingleStep(CELL * self.zoom)

    def _origin(self) -> QPoint:
        """Where the map's corner is. A small map sits in the middle."""
        size, view = SIZE * self.zoom, self.viewport().size()
        x = (
            (view.width() - size) // 2
            if view.width() > size
            else -self.horizontalScrollBar().value()
        )
        y = (
            (view.height() - size) // 2
            if view.height() > size
            else -self.verticalScrollBar().value()
        )
        return QPoint(x, y)

    def resizeEvent(self, event) -> None:  # noqa: N802
        self._update_scrollbars()

    def scrollContentsBy(self, dx: int, dy: int) -> None:  # noqa: N802
        self.viewport().update()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            step = event.angleDelta().y()
            if step:
                self.step_zoom(1 if step > 0 else -1, event.position().toPoint())
            event.accept()
            return
        super().wheelEvent(event)

    # Mouse

    def cell_at(self, point: QPoint) -> tuple[int, int] | None:
        size = CELL * self.zoom
        local = point - self._origin()
        x, y = local.x() // size, local.y() // size
        return (x, y) if self.picture and 0 <= x < CELLS and 0 <= y < CELLS else None

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        point = event.position().toPoint()
        if event.button() == Qt.MouseButton.MiddleButton:
            bars = QPoint(self.horizontalScrollBar().value(), self.verticalScrollBar().value())
            self._drag = (point, bars)
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
        elif event.button() == Qt.MouseButton.LeftButton:
            if cell := self.cell_at(point):
                self._pressed = cell
                self.clicked.emit(*cell)
            else:
                self.clicked_outside.emit()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        point = event.position().toPoint()
        if self._drag:
            start, bars = self._drag
            self.horizontalScrollBar().setValue(bars.x() + start.x() - point.x())
            self.verticalScrollBar().setValue(bars.y() + start.y() - point.y())
        cell = self.cell_at(point)
        if self._pressed and event.buttons() & Qt.MouseButton.LeftButton:
            near = self._cell_near(point)
            if near != self._pressed:
                self._pressed = near
                self.dragged.emit(*near)
        self._set_hover(cell)
        self.hovered.emit(*(cell or (-1, -1)))

    def _cell_near(self, point: QPoint) -> tuple[int, int]:
        """The tile at a point, counting on past the edges of the map."""
        local, size = point - self._origin(), CELL * self.zoom
        return local.x() // size, local.y() // size

    def _set_hover(self, cell: tuple[int, int] | None) -> None:
        if cell != self._hover:
            self._hover = cell
            if self._show_brush:
                self.viewport().update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.MiddleButton:
            self._drag = None
            self.viewport().unsetCursor()
        elif event.button() == Qt.MouseButton.LeftButton and self._pressed:
            self._pressed = None
            self.released.emit()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        cell = self.cell_at(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and cell:
            # Quick single clicks while painting arrive here too.
            self._pressed = cell
            self.double_clicked.emit(*cell)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802
        if cell := self.cell_at(event.pos()):
            self.menu_wanted.emit(*cell, event.globalPos())

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._set_hover(None)
        self.hovered.emit(-1, -1)

    # Painting

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self.viewport())
        painter.fillRect(event.rect(), QColor("#101113"))
        if self._image is None:
            painter.setPen(QColor(COLORS["text_dim"]))
            flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
            area = self.viewport().rect().adjusted(24, 24, -24, -24)
            painter.drawText(area, flags, self.message)
            return
        origin = self._origin()
        target = QRect(origin.x(), origin.y(), SIZE * self.zoom, SIZE * self.zoom)
        painter.drawImage(target, self._image)
        if self._show_walking:
            if self._walking is None:
                self._walking = walking_image(self.picture.scene)
            painter.drawImage(target, self._walking)
        if self.show_grid and self.zoom > 1:
            self._paint_grid(painter, target)
        if self.show_markers:
            self._paint_markers(painter)
        for x, y in self._problems:
            painter.setPen(QPen(QColor(COLORS["danger"]), 2))
            painter.setBrush(QColor(229, 83, 75, 90))
            painter.drawRect(self._cell_rect(x, y).adjusted(1, 1, -1, -1))
        top = min((y for _, y, _ in self._labels), default=0)
        for place, (x, y, name) in enumerate(self._labels):
            # Two places next to each other need their names on different sides.
            above = y == top and not any(o[1] == top for o in self._labels[:place])
            self._paint_label(painter, self._cell_rect(x, y), name, above)
        if self._show_brush and self._hover and not self._pressed:
            self._paint_brush(painter)
        if self._selection:
            x, y, width, height = self._selection
            first, last = self._cell_rect(x, y), self._cell_rect(x + width - 1, y + height - 1)
            self._outline(painter, first.united(last))
        elif self.selected_cell:
            self._outline(painter, self._cell_rect(*self.selected_cell))

    def _paint_brush(self, painter: QPainter) -> None:
        rect = self._cell_rect(*self._hover)
        if self._brush:
            rect.setSize(self._brush.size().toSizeF() * self.zoom)
            painter.setOpacity(0.8)
            painter.drawImage(rect, self._brush)
            painter.setOpacity(1)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(ACCENT), 2))
        painter.drawRect(rect)

    @staticmethod
    def _paint_label(painter: QPainter, rect: QRectF, name: str, above: bool) -> None:
        """A named place, with its name above or below it."""
        MapCanvas._outline(painter, rect)
        size = painter.fontMetrics().size(0, name)
        box = QRectF(0, 0, size.width() + 8, size.height() + 2)
        box.moveCenter(rect.center())
        if above:
            box.moveBottom(rect.top() - 3)
        else:
            box.moveTop(rect.bottom() + 3)
        painter.fillRect(box, QColor(0, 0, 0, 200))
        painter.setPen(QColor("#ffffff"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, name)

    def _cell_rect(self, x: int, y: int) -> QRectF:
        origin, size = self._origin(), CELL * self.zoom
        return QRectF(origin.x() + x * size, origin.y() + y * size, size, size)

    @staticmethod
    def _outline(painter: QPainter, rect: QRectF) -> None:
        """Dark and light lines together show up on any background."""
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for colour, width in ((QColor(0, 0, 0, 200), 4), (QColor("#ffffff"), 2)):
            pen = QPen(colour, width)
            pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
            painter.setPen(pen)
            painter.drawRect(rect)

    def _paint_grid(self, painter: QPainter, target: QRect) -> None:
        painter.setPen(QPen(QColor(255, 255, 255, 40), 1))
        size = CELL * self.zoom
        for i in range(CELLS + 1):
            x, y = target.left() + i * size, target.top() + i * size
            painter.drawLine(x, target.top(), x, target.top() + target.height())
            painter.drawLine(target.left(), y, target.left() + target.width(), y)

    def _paint_markers(self, painter: QPainter) -> None:
        painter.save()
        for item in self.picture.scene.map.objects:
            colour = QColor(MARKER_COLOURS[type(item)])
            rect = self._cell_rect(item.x, item.y).adjusted(1.5, 1.5, -1.5, -1.5)
            pen = QPen(colour, 1.5 if self.zoom < 3 else 2)
            if isinstance(item, Npc) and not item.visible_at_start:
                pen.setStyle(Qt.PenStyle.DotLine)
            painter.setPen(pen)
            fill = QColor(colour)
            fill.setAlpha(0 if isinstance(item, Npc) else 55)
            painter.setBrush(fill)
            painter.drawRect(rect)
        painter.restore()
