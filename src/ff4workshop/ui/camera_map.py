"""Small maps of a whole world in a form. They show a place, and open the large map to choose it."""

from PySide6.QtCore import QPointF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QPushButton, QVBoxLayout

from ff4workshop.services.cutscenes.map_choice import MapChoice
from ff4workshop.services.cutscenes.overview import TILE, middle_of, seen
from ff4workshop.services.cutscenes.sections import CameraPlace
from ff4workshop.ui.kit import ACCENT, M, set_margins
from ff4workshop.ui.spot_dialog import SpotDialog
from ff4workshop.ui.world_view import DOT, SIZE, WorldView, paint_spot


class PlaceMap(WorldView):
    wanted = Signal(object)
    settled = Signal()
    """The next choice is a step of its own."""

    def __init__(self) -> None:
        super().__init__()
        self.button = QPushButton("Choose on the map...", autoDefault=False)
        self.button.clicked.connect(lambda: self._choose())
        column = set_margins(QVBoxLayout(self), 0, 0)
        column.setContentsMargins(0, SIZE + M, 0, 0)
        column.addWidget(self.button, 0, Qt.AlignmentFlag.AlignLeft)
        self.setToolTip("Click to open the large map there")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setCursor(Qt.CursorShape.ArrowCursor)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(SIZE, SIZE + M + self.button.sizeHint().height())

    minimumSizeHint = sizeHint  # noqa: N815

    @property
    def choice(self) -> MapChoice:
        raise NotImplementedError

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        point = event.position()
        on_map = 0 <= point.x() < SIZE and 0 <= point.y() < SIZE
        if event.button() == Qt.MouseButton.LeftButton and on_map:
            self._choose(self.tile_at(point))

    def _choose(self, look_at: tuple[int, int] | None = None) -> None:
        choice = self.choice
        dialog = SpotDialog(self.window(), choice, look_at)
        chosen = dialog.exec() == SpotDialog.DialogCode.Accepted
        place = *dialog.place, dialog.world
        dialog.deleteLater()
        if chosen and place != (choice.x, choice.y, choice.world):
            self.settled.emit()
            self.wanted.emit(lambda: choice.put(*place))
            self.settled.emit()


class SpotMap(PlaceMap):
    """One place, such as where a ship is parked."""

    def load(self, data: MapChoice) -> None:
        self._data = data
        self.show_world(data.pictures, data.world)

    @property
    def choice(self) -> MapChoice:
        return self._data

    def mark(self, painter: QPainter) -> None:
        paint_spot(painter, self.point(self._data.x + 0.5, self._data.y + 0.5))


class CameraMap(PlaceMap):
    def load(self, data: CameraPlace) -> None:
        self._data = data
        self.show_world(data.book.pictures, data.scene.world)

    @property
    def choice(self) -> MapChoice:
        return self._data.choice

    def mark(self, painter: QPainter) -> None:
        scene, time = self._data.scene, self._data.time
        ways = [self.point(key.x / TILE + 0.5, key.y / TILE + 0.5) for key in scene.camera]
        here = self.point(*middle_of(scene, time))
        corners = seen(self._data.book.zoom, scene, time)
        # Beyond the edge, a world begins again at the other side.
        for right in (-SIZE, 0, SIZE):
            for down in (-SIZE, 0, SIZE):
                painter.save()
                painter.translate(right, down)
                self._draw_way(painter, ways, here, corners)
                painter.restore()

    def _draw_way(self, painter: QPainter, ways: list[QPointF], here: QPointF, corners) -> None:
        for pen in (QPen(QColor(0, 0, 0, 160), 4), QPen(QColor(ACCENT), 2)):
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolyline(QPolygonF(ways))
        painter.setPen(QPen(QColor(0, 0, 0), 1))
        painter.setBrush(QColor(ACCENT))
        for point in ways:
            painter.drawEllipse(point, DOT, DOT)
        painter.setBrush(QColor(255, 255, 255, 40))
        painter.setPen(QPen(QColor("white"), 1.5))
        painter.drawPolygon(QPolygonF([self.point(*corner) for corner in corners]))
        painter.drawEllipse(here, 1, 1)
