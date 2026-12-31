"""All tiles of a tileset, to choose several of them and to drag them to another tileset."""

from collections.abc import Callable, Iterable

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QHelpEvent,
    QImage,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import QApplication, QSizePolicy, QToolTip, QWidget

from ff4workshop.services.pictures.tile_taking import ACROSS
from ff4workshop.services.tiles import TILE_COUNT

_DOWN = TILE_COUNT // ACROSS
_TILE, _STEP, _LEAST, _MOST = 16, 8, 24, 64
_GHOST = 0.75


class TileSheet(QWidget):
    chosen = Signal()
    opened = Signal(int)
    """A tile that was double-clicked."""
    dragged = Signal(QPoint)
    """The chosen tiles are over this place of the screen. Only if they can be dragged."""
    dropped = Signal(QPoint)

    def __init__(self, name: str, *, drags: bool = False) -> None:
        super().__init__()
        self._drags = drags
        self._image, self._back = QImage(), QColor(0, 0, 0)
        self.selected: set[int] = set()
        self.marked: set[int] = set()
        """These get a white corner."""
        self.empty: set[int] = set()
        """These get a thin frame, so that they do not look like black tiles."""
        self.ghost: dict[int, QImage] = {}
        """Tiles that would come here."""
        self.describe: Callable[[int], str] | None = None
        self.grabbed: int | None = None
        """The tile the mouse was on when the drag began."""
        self._start: int | None = None
        self._before: set[int] = set()
        self._pressed = QPoint()
        self._dragging = False
        self._size = _LEAST
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(name)
        self.setMinimumSize(ACROSS * _LEAST, _DOWN * _LEAST)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(ACROSS * 40, _DOWN * 40)

    def show_image(
        self, image: QImage, back: QColor, marked: Iterable[int], empty: Iterable[int]
    ) -> None:
        self._image, self._back = image, back
        self.marked, self.empty = set(marked), set(empty)
        self.update()

    def tile_image(self, tile: int) -> QImage:
        return self._image.copy(tile % ACROSS * _TILE, tile // ACROSS * _TILE, _TILE, _TILE)

    def select(self, tiles: Iterable[int]) -> None:
        tiles = set(tiles)
        if tiles != self.selected:
            self.selected = tiles
            self.update()
            self.chosen.emit()

    def show_ghost(self, ghost: dict[int, QImage]) -> None:
        if ghost.keys() != self.ghost.keys():
            self.ghost = ghost
            self.update()

    # Places

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        """The largest size at which the pixels stay even."""
        fits = min(self.width() // ACROSS, self.height() // _DOWN) // _STEP * _STEP
        self._size = min(max(fits, _LEAST), _MOST)

    def rect_of(self, tile: int) -> QRect:
        size = self._size
        return QRect(tile % ACROSS * size, tile // ACROSS * size, size, size)

    def tile_at(self, point: QPoint, *, near: bool = False) -> int | None:
        """The tile at a point. With near, the closest one for a point outside."""
        x, y = point.x() // self._size, point.y() // self._size
        if near:
            x, y = min(max(x, 0), ACROSS - 1), min(max(y, 0), _DOWN - 1)
        return y * ACROSS + x if 0 <= x < ACROSS and 0 <= y < _DOWN else None

    # Mouse and keys

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        tile = self.tile_at(event.position().toPoint())
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if tile is None:
            self.select(())
            return
        self._pressed = event.position().toPoint()
        more = event.modifiers() & Qt.KeyboardModifier.ControlModifier
        if more:
            self.select(self.selected ^ {tile})
        elif self._drags and tile in self.selected:
            self.grabbed = tile
        else:
            self._start, self._before = tile, set()
            self.select({tile})

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        point = event.position().toPoint()
        if self.grabbed is not None:
            far = (point - self._pressed).manhattanLength() >= QApplication.startDragDistance()
            if self._dragging or far:
                self._dragging = True
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self.dragged.emit(event.globalPosition().toPoint())
        elif self._start is not None:
            here = self.tile_at(point, near=True)
            (left, right), (top, bottom) = (
                sorted((here % ACROSS, self._start % ACROSS)),
                sorted((here // ACROSS, self._start // ACROSS)),
            )
            self.select(
                y * ACROSS + x for y in range(top, bottom + 1) for x in range(left, right + 1)
            )

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._dragging:
            self.unsetCursor()
            self.dropped.emit(event.globalPosition().toPoint())
        elif self.grabbed is not None:
            self.select({self.grabbed})
        self._start = self.grabbed = None
        self._dragging = False

    def stop_drag(self) -> bool:
        """Let go without dropping anything. False if nothing was dragged."""
        dragging, self._dragging = self._dragging, False
        self._start = self.grabbed = None
        self.unsetCursor()
        return dragging

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        tile = self.tile_at(event.position().toPoint())
        if tile is not None and event.button() == Qt.MouseButton.LeftButton:
            self.opened.emit(tile)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        steps = {
            Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1,
            Qt.Key.Key_Up: -ACROSS, Qt.Key.Key_Down: ACROSS,
        }  # fmt: skip
        if event.matches(QKeySequence.StandardKey.SelectAll):
            self.select(range(TILE_COUNT))
        elif event.key() in steps:
            now = min(self.selected, default=0)
            step = steps[event.key()]
            same_row = abs(step) > 1 or (now + step) // ACROSS == now // ACROSS
            if same_row and 0 <= now + step < TILE_COUNT:
                self.select({now + step})
        else:
            super().keyPressEvent(event)

    def event(self, event: QEvent) -> bool:
        if isinstance(event, QHelpEvent) and self.describe:
            tile = self.tile_at(event.pos())
            text = self.describe(tile) if tile is not None else ""
            QToolTip.showText(event.globalPos(), text, self)
            return True
        return super().event(event)

    # Drawing

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter, size = QPainter(self), self._size
        whole = QRect(0, 0, ACROSS * size, _DOWN * size)
        painter.fillRect(whole, self._back)
        painter.drawImage(whole, self._image)
        painter.setPen(QPen(QColor(128, 128, 140, 90)))
        for tile in self.empty:
            painter.drawRect(self.rect_of(tile).adjusted(3, 3, -4, -4))
        painter.setPen(QPen(QColor(0, 0, 0, 160)))
        painter.setBrush(QColor("#ffffff"))
        for tile in self.marked:
            corner = self.rect_of(tile).topLeft()
            painter.drawPolygon([corner, corner + QPoint(8, 0), corner + QPoint(0, 8)])
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setOpacity(_GHOST)
        for tile, image in self.ghost.items():
            painter.fillRect(self.rect_of(tile), self._back)
            painter.drawImage(self.rect_of(tile), image)
        painter.setOpacity(1)
        for tiles in (self.selected, self.ghost.keys()):
            self._outline(painter, tiles)

    def _outline(self, painter: QPainter, tiles: Iterable[int]) -> None:
        """A line around tiles, but not between them."""
        tiles = set(tiles)
        for width, colour in ((4, QColor(0, 0, 0, 200)), (2, QColor("#ffffff"))):
            painter.setPen(QPen(colour, width, c=Qt.PenCapStyle.SquareCap))
            for tile in tiles:
                column = tile % ACROSS
                up, down = tile - ACROSS not in tiles, tile + ACROSS not in tiles
                left = column == 0 or tile - 1 not in tiles
                right = column == ACROSS - 1 or tile + 1 not in tiles
                area = self.rect_of(tile).adjusted(2 * left, 2 * up, -2 * right, -2 * down)
                for wanted, start, end in (
                    (up, area.topLeft(), area.topRight()),
                    (down, area.bottomLeft(), area.bottomRight()),
                    (left, area.topLeft(), area.bottomLeft()),
                    (right, area.topRight(), area.bottomRight()),
                ):
                    if wanted:
                        painter.drawLine(start, end)
