"""Shows a picture of the game with large pixels, and tells what the mouse does on it."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import QWidget

from ff4workshop.model.pictures import SIDE, Picture
from ff4workshop.services.pictures.drawing import Drawing, Place
from ff4workshop.services.pictures.shapes import Box
from ff4workshop.ui.kit import ACCENT, COLORS
from ff4workshop.ui.pixel_paint import (
    dimmed,
    drawing_image,
    paint_back,
    paint_frame,
    paint_tiles,
    picture_colours,
)
from ff4workshop.ui.zoom_area import ZoomArea

_ZOOMS = (1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48)
_BIGGEST_AT_FIRST = 32
_PIXEL_GRID, _PIECE_GRID = 12, 3
"""The zooms from which on the lines are shown."""
_MARGIN = 16
Look = tuple[bool, float, int, int]
"""Whether it fits the window, the zoom, and the scroll bars."""


@dataclass
class Ghost:
    """What a click would draw, shown under the mouse."""

    pixels: Collection[Place] = ()
    colours: dict[Place, int | None] = field(default_factory=dict)
    """The number of each pixel's colour in the picture."""


class PixelCanvas(ZoomArea):
    pressed = Signal(int, int)
    dragged = Signal(int, int)
    released = Signal()
    pick_wanted = Signal(int, int)
    double_clicked = Signal(int, int)
    hovered = Signal(object)
    """The pixel under the mouse, or None."""
    redrawn = Signal()
    """The drawing or its colours look different now."""
    keyed = Signal(int, int)
    """An arrow key: how far to the right and down."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._zooms = _ZOOMS
        self.zoom = 4
        self.fitted = True
        self.show_grid = True
        self.drawing: Drawing | None = None
        self.blocks: list[Box] = []
        """The poses or tiles in the picture, in pixels."""
        self.looking = False
        """The picture is only for looking: a click opens what is there."""
        self.mark_copies = True
        """Whether the same piece at other places gets a frame."""
        self.frame: Box | None = None
        """What a click would open."""
        self.selection: Box | None = None
        self._tiles: Collection[Place] | None = None
        self.ghost = Ghost()
        self.only: int | None = None
        """The number of a colour to show brighter than all others."""
        self._table: list[int] = []
        self._image = QImage()
        self._over: int | None = None
        self._down: Place | None = None
        self._clicked: Picture | None = None
        self._space = False
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewport().setCursor(Qt.CursorShape.CrossCursor)

    # Showing

    def show_drawing(self, drawing: Drawing | None, values: Sequence[int]) -> None:
        self.drawing = drawing
        self._over = self.frame = None
        self.show_colours(values)
        self.update_scrollbars()

    def show_colours(self, values: Sequence[int]) -> None:
        self._table = picture_colours(values)
        self.redraw()

    def show_only(self, number: int | None) -> None:
        if number != self.only:
            self.only = number
            self.redraw()

    def redraw(self) -> None:
        """Show the drawing as it is now."""
        table = self._table
        if self.only is not None:
            table = [c if i == self.only else dimmed(c) for i, c in enumerate(table)]
        self._image = drawing_image(self.drawing, table) if self.drawing else QImage()
        self.viewport().update()
        self.redrawn.emit()

    def set_looking(self, on: bool) -> None:
        self.looking = on
        self._show_cursor()

    def show_frame(self, box: Box | None) -> None:
        if box != self.frame:
            self.frame = box
            self.viewport().update()

    def show_selection(self, box: Box | None, tiles: Collection[Place] | None = None) -> None:
        """Tiles are the corners of the selected ones, if not everything in the box is."""
        self.selection, self._tiles = box, tiles
        self.viewport().update()

    def show_ghost(self, ghost: Ghost) -> None:
        if ghost != self.ghost:
            self.ghost = ghost
            self.viewport().update()

    def best_zoom(self) -> int:
        """The largest zoom that shows the whole picture."""
        room, picture = self.viewport().size(), self.drawing.picture
        fits = [
            zoom for zoom in _ZOOMS[: _ZOOMS.index(_BIGGEST_AT_FIRST) + 1]
            if picture.width * zoom + _MARGIN <= room.width()
            and picture.height * zoom + _MARGIN <= room.height()
        ]  # fmt: skip
        return fits[-1] if fits else 1

    def fit(self) -> None:
        """Show the whole picture, also when the window changes its size, until the user zooms."""
        self.fitted = True
        if self.drawing is not None:
            self.set_zoom(self.best_zoom())
            self.update_scrollbars()

    def zoom_to(self, zoom: float) -> None:
        self.fitted = False
        self.set_zoom(zoom)

    def step_zoom(self, direction: int, around: QPoint | None = None) -> None:
        self.fitted = False
        super().step_zoom(direction, around)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.fitted:
            self.fit()

    @property
    def look(self) -> Look:
        """The zoom and place, to come back to."""
        bars = self.horizontalScrollBar(), self.verticalScrollBar()
        return self.fitted, self.zoom, *(bar.value() for bar in bars)

    def set_look(self, look: Look) -> None:
        self.fitted, zoom, across, down = look
        if self.fitted:
            self.fit()
            return
        self.set_zoom(zoom)
        self.update_scrollbars()
        self.horizontalScrollBar().setValue(across)
        self.verticalScrollBar().setValue(down)

    def first_shown(self) -> Place:
        """The first pixel that can be seen."""
        x, y = self.cell_near(QPoint(0, 0))
        return max(x, 0), max(y, 0)

    @property
    def cell_size(self) -> int:
        return int(self.zoom)

    def map_size(self) -> QSize:
        if self.drawing is None:
            return QSize(0, 0)
        picture = self.drawing.picture
        return QSize(picture.width, picture.height) * self.cell_size

    # Painting

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self.viewport())
        painter.fillRect(event.rect(), QColor(COLORS["window"]))
        if self.drawing is None:
            painter.end()
            return
        whole = QRect(self.origin(), self.map_size())
        painter.setClipRect(event.rect() & whole)
        paint_back(painter, whole)
        painter.drawImage(whole, self._image)
        if self.show_grid and not self.looking:
            self._paint_grid(painter, whole, event.rect() & whole)
        for index, cell in enumerate(self.drawing.picture.cells):
            if cell is None:  # There is nothing to draw on.
                painter.fillRect(self._cell_area(index), QColor(COLORS["window"]))
        self._paint_copies(painter)
        self._paint_ghost(painter)
        painter.setClipping(False)
        if self.frame:
            paint_frame(painter, self.area_rect(self.frame).toRect(), ACCENT, 2)
        if self.selection:
            self._paint_selection(painter)
        painter.end()

    def _paint_grid(self, painter: QPainter, whole: QRect, shown: QRect) -> None:
        """Lines around the pieces, around pixels when they are large, and around poses."""
        size, origin = self.cell_size, whole.topLeft()
        for step, strength in ((1, 28), (SIDE, 75 if self.blocks else 85)):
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
        if self.blocks:
            painter.setPen(QPen(QColor(255, 255, 255, 130)))
            for box in self.blocks:
                area = self.area_rect(box).toRect()
                if area.intersects(shown):
                    painter.drawRect(area)

    def _paint_copies(self, painter: QPainter) -> None:
        """Show where else the piece under the mouse is."""
        if self._over is None or self.looking or not self.mark_copies:
            return
        copies = self.copies
        if len(copies) < 2:
            return
        painter.setPen(QPen(QColor(ACCENT), 1))
        for index in copies:
            painter.drawRect(self._cell_area(index).adjusted(0, 0, -1, -1))

    @property
    def copies(self) -> list[int]:
        """Every cell with the piece under the mouse."""
        cell = self.drawing.picture.cells[self._over] if self._over is not None else None
        return self.drawing.users[cell.at] if cell else []

    def _paint_ghost(self, painter: QPainter) -> None:
        for at in self.ghost.pixels:
            number = self.ghost.colours.get(at)
            area = self.cell_rect(*at)
            if number is None:
                continue
            if number and number < len(self._table):
                painter.fillRect(area, QColor(self._table[number]))
            else:
                paint_back(painter, area.toRect())
        if self.cell_size >= _PIXEL_GRID // 2 and self.ghost.pixels:
            across, down = zip(*self.ghost.pixels, strict=True)
            box = min(across), min(down), max(across) - min(across) + 1, max(down) - min(down) + 1
            paint_frame(painter, self.area_rect(box).toRect())

    def _paint_selection(self, painter: QPainter) -> None:
        if self._tiles is None:
            paint_frame(painter, self.area_rect(self.selection).toRect(), ACCENT, 2)
            return
        areas = {at: self.area_rect((*at, SIDE, SIDE)).toRect() for at in self._tiles}
        paint_tiles(painter, areas, SIDE)

    def _cell_area(self, index: int) -> QRectF:
        columns = self.drawing.picture.columns
        return self.area_rect((index % columns * SIDE, index // columns * SIDE, SIDE, SIDE))

    # Mouse

    def _pixel(self, event: QMouseEvent) -> Place:
        return self.cell_near(event.position().toPoint())

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.drawing is None or self._down is not None:
            return
        point, button = event.position().toPoint(), event.button()
        left = button == Qt.MouseButton.LeftButton
        if button == Qt.MouseButton.MiddleButton or (left and self._space):
            self.take_hold(point)
        elif button == Qt.MouseButton.RightButton:
            self.pick_wanted.emit(*self._pixel(event))
        elif left:
            self._down, self._clicked = self._pixel(event), self.drawing.picture
            self.pressed.emit(*self._down)
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.drawing is None or self.pull(event.position().toPoint()):
            return
        at = self._pixel(event)
        self._hover(at)
        if self._down is not None and at != self._down:
            self._down = at
            self.dragged.emit(*at)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self.let_go()
        self._show_cursor()
        if self._down is not None and event.button() == Qt.MouseButton.LeftButton:
            self._down = None
            self.released.emit()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        """Quick single clicks while drawing arrive here too."""
        if self.drawing and self.drawing.picture != self._clicked:
            return  # The first click has opened something, and this one should not draw on it.
        self.mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self.drawing and not self._space:
            self.double_clicked.emit(*self._pixel(event))

    def viewportEvent(self, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Leave:
            self._hover((-1, -1))
        return super().viewportEvent(event)

    def _hover(self, at: Place) -> None:
        cell = self.drawing.cell_at(*at) if self.drawing else None
        if cell != self._over:
            self._over = cell
            self.viewport().update()
        self.hovered.emit(at if cell is not None else None)

    def keep_click(self) -> None:
        """The same picture has only changed, so another quick click can draw on it too."""
        self._clicked = self.drawing.picture if self.drawing else None

    def forget_press(self) -> None:
        """Something else has taken over, such as another picture."""
        self._down = None

    def show_point(self, at: Place) -> QPoint:
        """Where a pixel is on the screen."""
        return self.cell_rect(*at).center().toPoint()

    # Keys

    def _show_cursor(self) -> None:
        shapes = Qt.CursorShape
        usual = shapes.PointingHandCursor if self.looking else shapes.CrossCursor
        self.viewport().setCursor(shapes.OpenHandCursor if self._space else usual)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        keys = Qt.Key
        way = {
            keys.Key_Left: (-1, 0), keys.Key_Right: (1, 0),
            keys.Key_Up: (0, -1), keys.Key_Down: (0, 1),
        }.get(event.key())  # fmt: skip
        if event.key() == keys.Key_Space:
            if not event.isAutoRepeat():
                self._space = True
                self._show_cursor()
        elif way and self.selection:
            self.keyed.emit(*way)
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space = False
            self._show_cursor()
        else:
            super().keyReleaseEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: N802
        self._space = False
        self._show_cursor()
        super().focusOutEvent(event)
