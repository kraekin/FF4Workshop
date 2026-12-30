"""A large map to choose one place on. Everything on it can be seen, and looking around is easy."""

from collections.abc import Callable

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPen, QWheelEvent
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.services.cutscenes.map_choice import MapChoice
from ff4workshop.ui.fields import narrow_combo
from ff4workshop.ui.kit import XL, L, M, mark, set_margins
from ff4workshop.ui.map_canvas import MapCanvas
from ff4workshop.ui.world_view import WorldView, paint_spot

_LEFT = Qt.MouseButton.LeftButton
_NOTCH = 120
"""How far one step of a mouse wheel is."""
_START_ZOOM = 2
_HELP = "Drag the map to look around, and use the wheel to zoom. Click where it should be."


class PlaceCanvas(MapCanvas):
    """The left button moves the map, and only a click without moving chooses a tile."""

    def __init__(self) -> None:
        super().__init__()
        self._start: QPoint | None = None
        self._turned = 0
        self.viewport().setCursor(Qt.CursorShape.CrossCursor)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == _LEFT:
            self._start = event.position().toPoint()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        way = event.position().toPoint() - self._start if self._start else QPoint()
        if way.manhattanLength() >= QApplication.startDragDistance() and self._pan is None:
            self.take_hold(self._start)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == _LEFT and self._start is not None:
            cell, self._start = self.cell_at(self._start), None
            if self._pan is None and cell:
                self.clicked.emit(*cell)
        self.let_go()
        self.viewport().setCursor(Qt.CursorShape.CrossCursor)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self.mousePressEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        # A touchpad sends many small parts of a step.
        self._turned += event.angleDelta().y()
        if abs(self._turned) >= _NOTCH:
            self.step_zoom(1 if self._turned > 0 else -1, event.position().toPoint())
            self._turned = 0
        event.accept()


class Overview(WorldView):
    """The whole world, with a frame around the part that the large map shows."""

    def __init__(self, canvas: MapCanvas, place: Callable[[], tuple[int, int]]) -> None:
        super().__init__()
        self._canvas, self._place = canvas, place
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Click or drag to look somewhere else")
        for bar in (canvas.horizontalScrollBar(), canvas.verticalScrollBar()):
            bar.valueChanged.connect(self.update)
            bar.rangeChanged.connect(self.update)
        canvas.zoom_changed.connect(self.update)

    def mark(self, painter: QPainter) -> None:
        x, y = self._place()
        paint_spot(painter, self.point(x + 0.5, y + 0.5))
        canvas, size = self._canvas, self._canvas.cell_size
        corner, view = canvas.origin(), canvas.viewport()
        frame = QRectF(
            self.point(-corner.x() / size, -corner.y() / size),
            self.point((view.width() - corner.x()) / size, (view.height() - corner.y()) / size),
        ).intersected(QRectF(QPointF(1, 1), QPointF(self.sizeHint().width() - 1,
                                                    self.sizeHint().height() - 1)))  # fmt: skip
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for pen in (QPen(QColor(0, 0, 0), 4), QPen(QColor("white"), 2)):
            painter.setPen(pen)
            painter.drawRect(frame)

    def _look(self, event: QMouseEvent) -> None:
        if event.buttons() & _LEFT:
            self._canvas.centre_on(*self.tile_at(event.position()))

    mousePressEvent = mouseMoveEvent = _look  # noqa: N815


class SpotDialog(QDialog):
    def __init__(
        self, parent: QWidget, choice: MapChoice, look_at: tuple[int, int] | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Choose a place on the map")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self._choice = choice
        self.place, self.world = (choice.x, choice.y), choice.world
        self.canvas = PlaceCanvas()
        self.overview = Overview(self.canvas, lambda: self.place)
        self.worlds = narrow_combo()
        self.where = mark(QLabel(), role="heading")
        self.closer = QPushButton("Zoom in", autoDefault=False)
        self.farther = QPushButton("Zoom out", autoDefault=False)
        self.back = QPushButton("Show chosen place", autoDefault=False)
        self._build()
        self.canvas.clicked.connect(self._clicked)
        self.canvas.zoom_changed.connect(self._show_zoom)
        self.closer.clicked.connect(lambda: self.canvas.step_zoom(1))
        self.farther.clicked.connect(lambda: self.canvas.step_zoom(-1))
        self.back.clicked.connect(lambda: self.canvas.centre_on(*self.place))
        self.worlds.activated.connect(lambda: self._open(self.worlds.currentData()))
        self._open(self.world, look_at)
        self.canvas.set_zoom(_START_ZOOM)
        self._show_zoom()
        self.canvas.setFocus()

    def _build(self) -> None:
        left = set_margins(QVBoxLayout(), 0, M)
        for number, name in self._choice.worlds:
            self.worlds.addItem(name, number)
        self.worlds.setCurrentIndex(self.worlds.findData(self.world))
        self.worlds.setVisible(bool(self._choice.worlds))
        self.worlds.setAccessibleName("World")
        left.addWidget(self.worlds)
        left.addWidget(self.overview)
        zoom = set_margins(QHBoxLayout(), 0, M)
        zoom.addWidget(self.closer, 1)
        zoom.addWidget(self.farther, 1)
        left.addLayout(zoom)
        left.addWidget(self.back)
        left.addWidget(mark(QLabel(_HELP, wordWrap=True), role="hint"))
        left.addStretch(1)
        both = set_margins(QHBoxLayout(), 0, L)
        both.addLayout(left)
        both.addWidget(self.canvas, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.use = buttons.addButton("Use this place", QDialogButtonBox.ButtonRole.AcceptRole)
        self.use.setDefault(True)
        # The default button has bolder text, which it does not plan for.
        self.use.setMinimumWidth(self.use.sizeHint().width() + 2 * L)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        below = set_margins(QHBoxLayout(), 0, M)
        below.addWidget(self.where, 1)
        below.addWidget(buttons)
        layout = set_margins(QVBoxLayout(self), XL, L)
        layout.addLayout(both, 1)
        layout.addLayout(below)
        self.setMinimumSize(760, 560)
        self.resize(1200, 820)

    def _open(self, world: int, look_at: tuple[int, int] | None = None) -> None:
        self.world = world
        scene = self._choice.scene(world)
        self.canvas.set_scene(scene)
        self.overview.show_world(self._choice.pictures, world)
        self._clicked(*scene.map.grid.nearest(*self.place))
        self.canvas.centre_on(*(look_at or self.place))

    def _clicked(self, x: int, y: int) -> None:
        self.place = x, y
        self.canvas.set_labels([(x, y, self._choice.what)])
        self.where.setText(f"{self._choice.what}: {x} across, {y} down")
        self.overview.update()

    def _show_zoom(self) -> None:
        zooms = self.canvas.zooms
        self.closer.setEnabled(self.canvas.zoom < zooms[-1])
        self.farther.setEnabled(self.canvas.zoom > zooms[0])
