"""Putting the picture of an animation together from blocks of 16 by 16 pixels."""

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QTransform,
)
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ff4workshop.codecs.animation import BLANK, is_blank
from ff4workshop.ui.kit import ACCENT, COLORS, L, M, mark, set_margins
from ff4workshop.ui.square_grid import SquareGrid

_BLOCK = 16
_COLUMNS, _COUNT = 8, 32
_FLIP_X, _FLIP_Y = 0x20, 0x40
_LARGEST = 48
"""The most screen pixels for a block."""
_BACK = "#2b2d31"
_TIP = "Left button: place the chosen block. Right button: choose the block that is there"


class BlockCanvas(QWidget):
    """The picture, as it is on the screen."""

    drawn = Signal(tuple)
    """A stroke is finished. All blocks of the picture as they are now."""
    picked = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self._images: dict[int, QImage] = {}
        self._size = (1, 1)
        self.blocks: tuple[int, ...] = ()
        self.brush = 0
        self._stroke: list[int] | None = None
        self._over: int | None = None
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMinimumSize(_BLOCK * 16, _BLOCK * 9)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setToolTip(_TIP)

    def show_picture(
        self, blocks: tuple[int, ...], size: tuple[int, int], images: dict[int, QImage]
    ) -> None:
        self.blocks, self._size, self._images = blocks, size, images
        self._stroke = None
        self.update()

    @property
    def _scale(self) -> int:
        """Screen pixels for each block. Even steps keep the pixels square."""
        across, down = self._size
        room = min(self.width() // across, self.height() // down, _LARGEST)
        return max(room // _BLOCK, 1) * _BLOCK

    def rect_of(self, index: int) -> QRect:
        across, down = self._size
        side = self._scale
        left = max((self.width() - across * side) // 2, 0)
        top = max((self.height() - down * side) // 2, 0)
        return QRect(left + index % across * side, top + index // across * side, side, side)

    def _block_at(self, point: QPoint) -> int | None:
        return next((i for i in range(len(self.blocks)) if self.rect_of(i).contains(point)), None)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(COLORS["window"]))
        if not self.blocks:
            painter.end()
            return
        whole = self.rect_of(0).united(self.rect_of(len(self.blocks) - 1))
        painter.fillRect(whole, QColor(_BACK))
        painter.fillRect(whole, QBrush(QColor("#3a3d42"), Qt.BrushStyle.Dense4Pattern))
        for index, block in enumerate(self._stroke or self.blocks):
            if not is_blank(block):
                painter.drawImage(self.rect_of(index), self._image(block))
        if self._over is not None and self._stroke is None:
            if is_blank(self.brush):
                painter.fillRect(self.rect_of(self._over), QColor(_BACK))
            else:
                painter.setOpacity(0.7)
                painter.drawImage(self.rect_of(self._over), self._image(self.brush))
                painter.setOpacity(1)
        painter.setPen(QPen(QColor(255, 255, 255, 60), 1))
        for index in range(len(self.blocks)):
            painter.drawRect(self.rect_of(index).adjusted(0, 0, -1, -1))
        if self._over is not None:
            painter.setPen(QPen(QColor(ACCENT), 2))
            painter.drawRect(self.rect_of(self._over).adjusted(1, 1, -1, -1))
        painter.end()

    def _image(self, block: int) -> QImage:
        return flipped(self._images.get(block & BLANK, QImage()), block)

    # The mouse

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        at = self._block_at(event.position().toPoint())
        if at is None:
            return
        if event.button() == Qt.MouseButton.RightButton:
            self.picked.emit(self.blocks[at])
        elif event.button() == Qt.MouseButton.LeftButton:
            self._stroke = list(self.blocks)
            self._put(at)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        at = self._block_at(event.position().toPoint())
        if self._stroke is not None and at is not None:
            self._put(at)
        if at != self._over:
            self._over = at
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._stroke is not None:
            new, self._stroke = tuple(self._stroke), None
            if new != self.blocks:
                self.blocks = new
                self.drawn.emit(new)
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._over = None
        self.update()

    def _put(self, at: int) -> None:
        self._stroke[at] = self.brush
        self.update()


def flipped(image: QImage, block: int) -> QImage:
    if not block & (_FLIP_X | _FLIP_Y) or image.isNull():
        return image
    across, down = -1 if block & _FLIP_X else 1, -1 if block & _FLIP_Y else 1
    return image.transformed(QTransform.fromScale(across, down))


class BlockEditor(QWidget):
    drawn = Signal(tuple)

    def __init__(self) -> None:
        super().__init__()
        self.canvas = BlockCanvas()
        self.picker = SquareGrid(_COLUMNS, _BLOCK * 2)
        self.picker.setToolTip("The blocks of these graphics. The last one is empty")
        self.title = mark(QLabel("Picture"), role="heading")
        self.hint = mark(QLabel(wordWrap=True), role="hint")
        self._sheet: QImage | None = None
        self._chosen = 0
        flips = set_margins(QHBoxLayout(), 0, L)
        self.flips: dict[int, QCheckBox] = {}
        for bit, name, key, tip in (
            (_FLIP_X, "Flip across", "X", "Place blocks flipped from left to right (X)"),
            (_FLIP_Y, "Flip down", "Y", "Place blocks upside down (Y)"),
        ):
            box = self.flips[bit] = QCheckBox(name, toolTip=tip)
            box.setShortcut(key)
            box.toggled.connect(lambda: self._show_brush())
            flips.addWidget(box)
        flips.addStretch(1)
        side = set_margins(QVBoxLayout(), 0, M)
        side.addWidget(self.picker)
        side.addLayout(flips)
        side.addWidget(self.hint)
        side.addStretch(1)
        row = set_margins(QHBoxLayout(), 0, L)
        row.addWidget(self.canvas, 1)
        row.addLayout(side)
        column = set_margins(QVBoxLayout(self), 0, M)
        column.addWidget(self.title)
        column.addLayout(row, 1)
        self.picker.picked.connect(self.choose)
        self.canvas.picked.connect(self.choose)
        self.canvas.drawn.connect(self.drawn)
        self.hint.setMaximumWidth(_COLUMNS * _BLOCK * 2)

    def show_sheet(self, sheet: QImage) -> None:
        """The graphics that the blocks are cut from, 128 by 64 pixels in their colours."""
        self._sheet = sheet.copy()
        # Some graphics have fewer blocks, and all of those can be seen.
        last = QRect(BLANK % _COLUMNS * _BLOCK, BLANK // _COLUMNS * _BLOCK, _BLOCK, _BLOCK)
        painter = QPainter(self._sheet)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.fillRect(last, QColor(0, 0, 0, 0))
        painter.end()
        self._images = {
            i: self._sheet.copy(i % _COLUMNS * _BLOCK, i // _COLUMNS * _BLOCK, _BLOCK, _BLOCK)
            for i in range(_COUNT)
        }
        self._show_brush()

    def show_picture(self, blocks: tuple[int, ...], size: tuple[int, int], title: str) -> None:
        self.title.setText(title)
        self.canvas.show_picture(blocks, size, self._images)
        self.canvas.setEnabled(bool(blocks))

    def choose(self, block: int) -> None:
        """Choose what to place. A block of the picture brings its flips along."""
        if self.sender() is self.canvas and not is_blank(block):
            for bit, box in self.flips.items():
                box.setChecked(bool(block & bit))
        self._chosen = block & BLANK
        self._show_brush()

    def _show_brush(self) -> None:
        flips = sum(bit for bit, box in self.flips.items() if box.isChecked())
        self.canvas.brush = BLANK if self._chosen == BLANK else self._chosen | flips
        if self._sheet is not None:
            self.picker.show_image(self._sheet, QColor(_BACK), _COUNT, self._chosen)
        self.canvas.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(_LARGEST * 9 + _COLUMNS * _BLOCK * 2, 320)
