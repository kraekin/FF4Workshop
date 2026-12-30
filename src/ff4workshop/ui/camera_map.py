"""Small maps of a whole world, to choose where the camera of a cutscene or something else is."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPaintEvent, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from ff4workshop.services.cutscenes.backdrop import World
from ff4workshop.services.cutscenes.overview import TILE, middle_of, seen, small_world
from ff4workshop.services.cutscenes.picture import CutscenePictures
from ff4workshop.services.cutscenes.program_sections import Spot
from ff4workshop.services.cutscenes.sections import CameraPlace
from ff4workshop.ui.kit import ACCENT

_SIZE = 288
_DOT, _RING = 3, 8


class SmallMap(QWidget):
    """A world that can be clicked. What is marked on it is up to the others."""

    wanted = Signal(object)

    _kept: tuple[World | None, QImage] = None, QImage()
    """Making one takes a moment, so the last one is kept, for all of these."""

    def __init__(self) -> None:
        super().__init__()
        self._data: CameraPlace | Spot | None = None
        self._image, self._width = QImage(), 1
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(_SIZE, _SIZE)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(_SIZE, _SIZE)

    def _show_world(self, pictures: CutscenePictures, world: int) -> None:
        now = pictures.world(world)
        if SmallMap._kept[0] is not now:
            width, pixels = small_world(pictures, world)
            image = QImage(pixels, width, width, width * 3, QImage.Format.Format_RGB888)
            SmallMap._kept = now, image.copy()
        self._image = SmallMap._kept[1]
        self._width = self._image.width()
        self.update()

    def _point(self, x: float, y: float) -> QPointF:
        scale = _SIZE / self._width
        return QPointF(x * scale, y * scale)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        if self._data is None:
            return
        whole = QRectF(0, 0, _SIZE, _SIZE)
        painter.setClipRect(whole)
        painter.drawImage(whole, self._image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._mark(painter)
        painter.end()

    def _mark(self, painter: QPainter) -> None:
        raise NotImplementedError

    def _go_to(self, x: float, y: float) -> None:
        """A place in tiles was clicked."""
        raise NotImplementedError

    def _look(self, event: QMouseEvent) -> None:
        if self._data is not None and event.buttons() & Qt.MouseButton.LeftButton:
            at = event.position()
            self._go_to(at.x() / _SIZE * self._width, at.y() / _SIZE * self._width)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._look(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._look(event)


class SpotMap(SmallMap):
    """One place, such as where a ship is parked."""

    def __init__(self) -> None:
        super().__init__()
        self.setToolTip("Click to choose the place")

    def load(self, data: Spot) -> None:
        self._data = data
        self._show_world(data.pictures, data.world)

    def _mark(self, painter: QPainter) -> None:
        here = self._point(self._data.x + 0.5, self._data.y + 0.5)
        for pen in (QPen(QColor(0, 0, 0), 4), QPen(QColor("white"), 2)):
            painter.setPen(pen)
            painter.drawEllipse(here, _RING, _RING)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(ACCENT))
        painter.drawEllipse(here, _DOT, _DOT)

    def _go_to(self, x: float, y: float) -> None:
        put, last = self._data.put, self._width - 1
        x, y = (max(0, min(int(v), last)) for v in (x, y))
        self.wanted.emit(lambda: put(x, y))


class CameraMap(SmallMap):
    def __init__(self) -> None:
        super().__init__()
        self.setToolTip("Click to look there")

    def load(self, data: CameraPlace) -> None:
        self._data = data
        self._show_world(data.book.pictures, data.scene.world)

    def _mark(self, painter: QPainter) -> None:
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

    def _go_to(self, x: float, y: float) -> None:
        put, limit = self._data.put, self._width * TILE - 1
        x, y = (max(0, min(round((v - 0.5) * TILE), limit)) for v in (x, y))
        self.wanted.emit(lambda: put(x, y))
