"""A small map of the whole world that shows where the camera of a cutscene is and goes."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPaintEvent, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from ff4workshop.services.cutscenes.overview import TILE, middle_of, seen, small_world
from ff4workshop.services.cutscenes.sections import CameraPlace
from ff4workshop.ui.kit import ACCENT

_SIZE = 288
_DOT = 3


class CameraMap(QWidget):
    wanted = Signal(object)

    _worlds: dict[tuple, QImage] = {}
    """Making one takes a moment, so they are kept."""

    def __init__(self) -> None:
        super().__init__()
        self._data: CameraPlace | None = None
        self._image, self._width = QImage(), 1
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip("Click to look there")

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(_SIZE, _SIZE)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(_SIZE, _SIZE)

    def load(self, data: CameraPlace) -> None:
        self._data = data
        pictures, world = data.book.pictures, data.scene.world
        tiles = pictures.world(world).tiles
        key = world, tiles
        if key not in self._worlds:
            self._worlds.clear()
            width, pixels = small_world(pictures, world)
            image = QImage(pixels, width, width, width * 3, QImage.Format.Format_RGB888)
            self._worlds[key] = image.copy()
        self._image = self._worlds[key]
        self._width = self._image.width()
        self.update()

    @property
    def _place(self) -> QRectF:
        """The map in the widget."""
        return QRectF(0, 0, _SIZE, _SIZE)

    def _point(self, x: float, y: float) -> QPointF:
        scale = _SIZE / self._width
        return QPointF(x * scale, y * scale)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        if self._data is None:
            return
        painter.setClipRect(self._place)
        painter.drawImage(self._place, self._image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        scene, time = self._data.scene, self._data.time
        ways = [self._point(key.x / TILE + 0.5, key.y / TILE + 0.5) for key in scene.camera]
        here = self._point(*middle_of(scene, time))
        corners = seen(self._data.book.zoom, scene, time)
        # Beyond the edge, a world begins again at the other side.
        for right in (-_SIZE, 0, _SIZE):
            for down in (-_SIZE, 0, _SIZE):
                painter.save()
                painter.translate(right, down)
                self._draw_way(painter, ways, here, corners)
                painter.restore()
        painter.end()

    def _draw_way(self, painter: QPainter, ways: list[QPointF], here: QPointF, corners) -> None:
        for pen in (QPen(QColor(0, 0, 0, 160), 4), QPen(QColor(ACCENT), 2)):
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolyline(QPolygonF(ways))
        painter.setPen(QPen(QColor(0, 0, 0), 1))
        painter.setBrush(QColor(ACCENT))
        for point in ways:
            painter.drawEllipse(point, _DOT, _DOT)
        painter.setBrush(QColor(255, 255, 255, 40))
        painter.setPen(QPen(QColor("white"), 1.5))
        painter.drawPolygon(QPolygonF([self._point(*corner) for corner in corners]))
        painter.drawEllipse(here, 1, 1)

    def _look(self, event: QMouseEvent) -> None:
        if self._data is None or not event.buttons() & Qt.MouseButton.LeftButton:
            return
        at, put, limit = event.position(), self._data.put, self._width * TILE - 1
        x, y = (round((v / _SIZE * self._width - 0.5) * TILE) for v in (at.x(), at.y()))
        x, y = max(0, min(x, limit)), max(0, min(y, limit))
        self.wanted.emit(lambda: put(x, y))

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._look(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._look(event)
