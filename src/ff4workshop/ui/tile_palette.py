"""The tileset to paint with. Drag over several tiles to paint with them all."""

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from ff4workshop.services.painting import Pattern
from ff4workshop.services.scene import Scene
from ff4workshop.services.tiles import TILE_COUNT
from ff4workshop.ui.map_picture import pattern_image

_COLUMNS = 8
_ROWS = TILE_COUNT // _COLUMNS


class TilePalette(QWidget):
    """All 128 tiles of the map's tileset."""

    picked = Signal(object)
    """The tiles that were clicked or dragged over, as a pattern."""

    def __init__(self) -> None:
        super().__init__()
        self._image: QImage | None = None
        self._back = QColor(0, 0, 0)
        self.selected: int | None = None
        self._area: QRect | None = None
        self._start: tuple[int, int] | None = None
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.setAccessibleName("Tile palette")
        self.setToolTip("Click a tile to paint with it, or drag over several")

    def set_scene(self, scene: Scene) -> None:
        self._image = pattern_image(
            scene, Pattern(_COLUMNS, _ROWS, ((None, bytes(range(TILE_COUNT))),))
        )
        self._back = QColor(*scene.colours[0])
        self.update()

    def show_pattern(self, pattern: Pattern | None) -> None:
        """Mark a single tile. Blocks keep the mark they were chosen with."""
        tile = pattern.tile if pattern else None
        if tile is not None:
            self.selected = tile
            self._area = QRect(tile % _COLUMNS, tile // _COLUMNS, 1, 1)
        elif self._start is None:
            self.selected = None
            if pattern != self._pattern():
                self._area = None
        self.update()

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return width // _COLUMNS * _ROWS

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(_COLUMNS * 32, _ROWS * 32)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(_COLUMNS * 16, _ROWS * 16)

    def _size(self) -> int:
        return max(16, self.width() // _COLUMNS)

    def _cell(self, event: QMouseEvent) -> tuple[int, int]:
        size, point = self._size(), event.position()
        x, y = int(point.x()) // size, int(point.y()) // size
        return min(max(x, 0), _COLUMNS - 1), min(max(y, 0), _ROWS - 1)

    def _pattern(self) -> Pattern | None:
        if not self._area:
            return None
        area = self._area
        tiles = bytes(
            y * _COLUMNS + x
            for y in range(area.top(), area.bottom() + 1)
            for x in range(area.left(), area.right() + 1)
        )
        return Pattern(area.width(), area.height(), ((None, tiles),))

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._start = self._cell(event)
            self._area = QRect(*self._start, 1, 1)
            self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._start:
            x, y = self._cell(event)
            left, top = min(x, self._start[0]), min(y, self._start[1])
            width, height = abs(x - self._start[0]) + 1, abs(y - self._start[1]) + 1
            self._area = QRect(left, top, width, height)
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._start and event.button() == Qt.MouseButton.LeftButton:
            self._start = None
            self.picked.emit(self._pattern())

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        if not self._image:
            return
        size = self._size()
        painter = QPainter(self)
        whole = QRect(0, 0, size * _COLUMNS, size * _ROWS)
        painter.fillRect(whole, self._back)
        painter.drawImage(whole, self._image)
        if self._area:
            area = self._area
            mark = QRect(
                area.x() * size, area.y() * size, area.width() * size, area.height() * size
            )
            painter.setPen(QPen(QColor(0, 0, 0, 200), 1))
            painter.drawRect(mark.adjusted(0, 0, -1, -1))
            painter.setPen(QPen(QColor("#ffffff"), 2))
            painter.drawRect(mark.adjusted(2, 2, -2, -2))
