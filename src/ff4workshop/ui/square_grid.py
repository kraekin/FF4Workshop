"""A picture made of equal squares, one of which is chosen."""

from collections.abc import Callable, Iterable

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QHelpEvent, QImage, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QToolTip, QWidget

from ff4workshop.ui.map_picture import colour_table, indexed_image

GRAPHIC_COLUMNS = 16


class SquareGrid(QWidget):
    picked = Signal(int)

    def __init__(self, columns: int, size: int) -> None:
        super().__init__()
        self._columns, self._size = columns, size
        self._image = QImage()
        self._back = QColor(0, 0, 0)
        self.selected = self._count = 0
        self.marked: set[int] = set()
        """These get a white corner."""
        self.describe: Callable[[int], str] | None = None

    def show_image(self, image: QImage, back: QColor, count: int, selected: int) -> None:
        self._image, self._back, self.selected = image, back, selected
        self._count = count
        self.setFixedSize(
            QSize(self._columns * self._size, -(-count // self._columns) * self._size)
        )
        self.update()

    def rect_of(self, index: int) -> QRect:
        size = self._size
        return QRect(index % self._columns * size, index // self._columns * size, size, size)

    def _at(self, point: QPoint) -> int | None:
        number = point.y() // self._size * self._columns + point.x() // self._size
        return number if self.rect().contains(point) and number < self._count else None

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        number = self._at(event.position().toPoint())
        if number is not None:
            self.picked.emit(number)

    def event(self, event: QEvent) -> bool:
        if isinstance(event, QHelpEvent) and self.describe:
            number = self._at(event.pos())
            text = self.describe(number) if number is not None else ""
            QToolTip.showText(event.globalPos(), text, self)
            return True
        return super().event(event)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._back)
        painter.drawImage(self.rect(), self._image)
        painter.setPen(QPen(QColor(0, 0, 0, 160)))
        painter.setBrush(QColor("#ffffff"))
        for number in self.marked:
            corner = self.rect_of(number).topLeft()
            painter.drawPolygon([corner, corner + QPoint(10, 0), corner + QPoint(0, 10)])
        painter.setBrush(Qt.BrushStyle.NoBrush)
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
