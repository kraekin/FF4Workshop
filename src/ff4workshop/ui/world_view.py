"""A picture of a whole world, so small that all of it can be seen."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from ff4workshop.services.cutscenes.backdrop import World
from ff4workshop.services.cutscenes.overview import small_world
from ff4workshop.services.cutscenes.picture import CutscenePictures
from ff4workshop.ui.kit import ACCENT

SIZE = 288
DOT, _RING = 3, 8


class WorldView(QWidget):
    """What is marked on the world is up to the others."""

    _kept: tuple[World | None, QImage] = None, QImage()
    """Making one takes a moment, so the last one is kept, for all of these."""

    def __init__(self) -> None:
        super().__init__()
        self._image, self._width = QImage(), 1
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(SIZE, SIZE)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(SIZE, SIZE)

    def show_world(self, pictures: CutscenePictures, world: int) -> None:
        now = pictures.world(world)
        if WorldView._kept[0] is not now:
            width, pixels = small_world(pictures, world)
            image = QImage(pixels, width, width, width * 3, QImage.Format.Format_RGB888)
            WorldView._kept = now, image.copy()
        self._image = WorldView._kept[1]
        self._width = self._image.width()
        self.update()

    def point(self, x: float, y: float) -> QPointF:
        """Where a place in tiles is in the picture."""
        scale = SIZE / self._width
        return QPointF(x * scale, y * scale)

    def tile_at(self, point: QPointF) -> tuple[int, int]:
        """The tile at a point, or the nearest one."""
        x, y = (int(v / SIZE * self._width) for v in (point.x(), point.y()))
        return max(0, min(x, self._width - 1)), max(0, min(y, self._width - 1))

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        if self._image.isNull():
            return
        painter = QPainter(self)
        whole = QRectF(0, 0, SIZE, SIZE)
        painter.setClipRect(whole)
        painter.drawImage(whole, self._image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.mark(painter)
        painter.end()

    def mark(self, painter: QPainter) -> None:
        raise NotImplementedError


def paint_spot(painter: QPainter, here: QPointF) -> None:
    """One chosen place."""
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for pen in (QPen(QColor(0, 0, 0), 4), QPen(QColor("white"), 2)):
        painter.setPen(pen)
        painter.drawEllipse(here, _RING, _RING)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(ACCENT))
    painter.drawEllipse(here, DOT, DOT)
