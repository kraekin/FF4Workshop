"""A picture made of equal squares, one of which is chosen."""

from collections.abc import Iterable

from PySide6.QtCore import QRect, QSize, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from ff4workshop.ui.map_picture import colour_table, indexed_image

GRAPHIC_COLUMNS = 16


class SquareGrid(QWidget):
    picked = Signal(int)

    def __init__(self, columns: int, size: int) -> None:
        super().__init__()
        self._columns, self._size = columns, size
        self._image = QImage()
        self._back = QColor(0, 0, 0)
        self.selected = 0

    def show_image(self, image: QImage, back: QColor, count: int, selected: int) -> None:
        self._image, self._back, self.selected = image, back, selected
        self.setFixedSize(
            QSize(self._columns * self._size, -(-count // self._columns) * self._size)
        )
        self.update()

    def rect_of(self, index: int) -> QRect:
        size = self._size
        return QRect(index % self._columns * size, index // self._columns * size, size, size)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        point = event.position().toPoint()
        if self.rect().contains(point):
            row = point.y() // self._size
            self.picked.emit(row * self._columns + point.x() // self._size)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._back)
        painter.drawImage(self.rect(), self._image)
        mark_at = self.rect_of(self.selected)
        painter.setPen(QPen(QColor(0, 0, 0, 200), 4))
        painter.drawRect(mark_at.adjusted(2, 2, -2, -2))
        painter.setPen(QPen(QColor("#ffffff"), 2))
        painter.drawRect(mark_at.adjusted(2, 2, -2, -2))


def graphic_sheet(graphics: Iterable[bytes], colours: list[tuple[int, int, int]]) -> QImage:
    """Many 8 by 8 graphics as one picture, 16 in a row."""
    pictures = list(graphics)
    rows = -(-len(pictures) // GRAPHIC_COLUMNS)
    sheet = QImage(GRAPHIC_COLUMNS * 8, rows * 8, QImage.Format.Format_ARGB32_Premultiplied)
    sheet.fill(0)
    table = colour_table(colours)
    painter = QPainter(sheet)
    for number, pixels in enumerate(pictures):
        column, row = number % GRAPHIC_COLUMNS, number // GRAPHIC_COLUMNS
        painter.drawImage(column * 8, row * 8, indexed_image(pixels, 8, 8, table))
    painter.end()
    return sheet
