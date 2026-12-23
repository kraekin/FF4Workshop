"""Drawing on a picture of the game, pixel by pixel."""

from collections.abc import Iterable, Sequence

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QMouseEvent, QPainter, QPaintEvent, QPen, qRgb
from PySide6.QtWidgets import QWidget

from ff4workshop.codecs.graphics import to_rgb
from ff4workshop.model.pictures import SIDE
from ff4workshop.services.pictures.drawing import Drawing
from ff4workshop.ui.kit import ACCENT, COLORS
from ff4workshop.ui.map_picture import indexed_image
from ff4workshop.ui.zoom_area import ZoomArea

PENCIL, FILL, PICK = range(3)
_ZOOMS = (1, 2, 3, 4, 6, 8, 12, 16, 24, 32)
_BIGGEST_AT_FIRST = 12
_PIXEL_GRID, _PIECE_GRID = 12, 3
"""The zooms from which on the lines are shown."""
_MARGIN = 16
_CLEAR = 0


def picture_colours(values: Sequence[int]) -> list[int]:
    """For showing a drawing. Its number 0 is always see-through."""
    return [_CLEAR, *(qRgb(*to_rgb(value)) for value in values[1:])]


def line(start: tuple[int, int], end: tuple[int, int]) -> list[tuple[int, int]]:
    """Every pixel between two, so that a fast stroke has no gaps."""
    (x, y), (x2, y2) = start, end
    steps = max(abs(x2 - x), abs(y2 - y), 1)
    return [
        (x + round((x2 - x) * i / steps), y + round((y2 - y) * i / steps)) for i in range(steps + 1)
    ]


class PixelCanvas(ZoomArea):
    drawn = Signal()
    """A stroke is finished."""
    picked = Signal(int, int)
    """The row and number of the colour under the mouse."""
    blocked = Signal()
    hovered = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._zooms = _ZOOMS
        self.zoom = 4
        self.tool = PENCIL
        self.colour = 1
        self.show_grid = True
        self.drawing: Drawing | None = None
        self._table: list[int] = []
        self._image = QImage()
        self._last: tuple[int, int] | None = None
        self._stroke = False
        self._over: int | None = None
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewport().setCursor(Qt.CursorShape.CrossCursor)

    # Showing

    def show_drawing(self, drawing: Drawing | None, values: Sequence[int]) -> None:
        self.drawing, self._stroke, self._last = drawing, False, None
        self._over = None
        self.show_colours(values)
        self.update_scrollbars()

    def show_colours(self, values: Sequence[int]) -> None:
        self._table = picture_colours(values)
        self._make_image()
        self.viewport().update()

    def _make_image(self) -> None:
        if self.drawing is None:
            self._image = QImage()
            return
        picture = self.drawing.picture
        pixels = bytes(self.drawing.pixels)
        self._image = indexed_image(pixels, picture.width, picture.height, self._table)

    def fit(self) -> None:
        """Choose the largest zoom that shows the whole picture."""
        if self.drawing is None:
            return
        room, picture = self.viewport().size(), self.drawing.picture
        fits = [
            zoom for zoom in _ZOOMS[: _ZOOMS.index(_BIGGEST_AT_FIRST) + 1]
            if picture.width * zoom + _MARGIN <= room.width()
            and picture.height * zoom + _MARGIN <= room.height()
        ]  # fmt: skip
        self.set_zoom(fits[-1] if fits else 1)
        self.update_scrollbars()

    @property
    def cell_size(self) -> int:
        return int(self.zoom)

    def map_size(self) -> QSize:
        if self.drawing is None:
            return QSize(0, 0)
        picture = self.drawing.picture
        return QSize(picture.width, picture.height) * self.cell_size

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self.viewport())
        painter.fillRect(event.rect(), QColor(COLORS["window"]))
        if self.drawing is None:
            painter.end()
            return
        whole = QRect(self.origin(), self.map_size())
        painter.setClipRect(event.rect() & whole)
        painter.fillRect(whole, QColor("#2b2d31"))
        painter.setBrushOrigin(self.origin())
        painter.fillRect(whole, QBrush(QColor("#3a3d42"), Qt.BrushStyle.Dense4Pattern))
        painter.drawImage(whole, self._image)
        if self.show_grid:
            self._paint_grid(painter, whole, event.rect())
        self._paint_copies(painter)
        painter.end()

    def _paint_grid(self, painter: QPainter, whole: QRect, shown: QRect) -> None:
        """Lines around the pieces, and around pixels when they are large."""
        size, origin = self.cell_size, self.origin()
        shown = shown & whole
        for step, strength in ((1, 28), (SIDE, 85)):
            if size < (_PIXEL_GRID if step == 1 else _PIECE_GRID):
                continue
            painter.setPen(QPen(QColor(255, 255, 255, strength)))
            each = step * size
            for x in range(origin.x() + (shown.left() - origin.x()) // each * each,
                           shown.right() + 1, each):  # fmt: skip
                painter.drawLine(x, shown.top(), x, shown.bottom())
            for y in range(origin.y() + (shown.top() - origin.y()) // each * each,
                           shown.bottom() + 1, each):  # fmt: skip
                painter.drawLine(shown.left(), y, shown.right(), y)

    def _paint_copies(self, painter: QPainter) -> None:
        """Show where else the piece under the mouse is."""
        if self._over is None:
            return
        cell = self.drawing.picture.cells[self._over]
        copies = self.drawing.users[cell.at]
        if len(copies) < 2:
            return
        painter.setPen(QPen(QColor(ACCENT), 1))
        for index in copies:
            painter.drawRect(self._cell_area(index).adjusted(0, 0, -1, -1))

    def _cell_area(self, index: int) -> QRectF:
        columns = self.drawing.picture.columns
        return self.area_rect((index % columns * SIDE, index // columns * SIDE, SIDE, SIDE))

    def _update_cells(self, cells: Iterable[int]) -> None:
        for index in cells:
            self.viewport().update(self._cell_area(index).toAlignedRect().adjusted(-1, -1, 1, 1))

    # Mouse

    def _pixel(self, event: QMouseEvent) -> tuple[int, int]:
        return self.cell_near(event.position().toPoint())

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.drawing is None or self._stroke:
            return
        at = self._pixel(event)
        if event.button() == Qt.MouseButton.RightButton or (
            event.button() == Qt.MouseButton.LeftButton and self.tool == PICK
        ):
            self._pick(at)
        elif event.button() == Qt.MouseButton.LeftButton:
            if self.drawing.cell_at(*at) is not None and not self.drawing.can_change(*at):
                self.blocked.emit()
                return
            self._stroke = True
            self._put(self.drawing.area(*at) if self.tool == FILL else [at])
            self._last = at

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.drawing is None:
            return
        at = self._pixel(event)
        self._hover(at)
        if self._stroke and self.tool == PENCIL and at != self._last:
            self._put(line(self._last, at))
            self._last = at

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._stroke and event.button() == Qt.MouseButton.LeftButton:
            self._stroke = False
            self.drawn.emit()

    def viewportEvent(self, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Leave:
            self._hover((-1, -1))
        return super().viewportEvent(event)

    def _put(self, pixels: Iterable[tuple[int, int]]) -> None:
        changed: set[int] = set()
        for x, y in pixels:
            changed.update(self.drawing.put(x, y, self.colour))
        if changed:
            self._make_image()
            self._update_cells(changed)

    def _pick(self, at: tuple[int, int]) -> None:
        colour = self.drawing.colour_at(*at)
        if colour is not None:
            self.picked.emit(self.drawing.row_at(*at), colour)

    def _hover(self, at: tuple[int, int]) -> None:
        cell = self.drawing.cell_at(*at) if self.drawing else None
        if cell != self._over:
            self._over = cell
            self.viewport().update()
        self.hovered.emit(at if cell is not None else None)

    @property
    def is_drawing(self) -> bool:
        return self._stroke

    def cancel(self) -> None:
        """Stop a stroke without keeping it. The picture must be shown again after this."""
        self._stroke = False

    def show_point(self, at: tuple[int, int]) -> QPoint:
        """Where a pixel is on the screen."""
        return self.cell_rect(*at).center().toPoint()
