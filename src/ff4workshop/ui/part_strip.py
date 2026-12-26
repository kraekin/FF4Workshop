"""The poses or tiles of a picture next to each other, to choose the one to work on."""

from PySide6.QtCore import QEvent, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QHelpEvent, QImage, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QFrame, QScrollArea, QToolTip, QWidget

from ff4workshop.model.pictures import SIDE
from ff4workshop.services.pictures.parts import Part, Parts
from ff4workshop.ui.kit import ACCENT, S
from ff4workshop.ui.pixel_paint import paint_back

_ZOOMS = {8: 3, 16: 2}
_ZOOM = 2
_ROWS = 2


class _Grid(QWidget):
    chosen = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self._image, self._columns = QImage(), 1
        self._parts: tuple[Part, ...] = ()
        self._same: set[int] = set()
        self.selected: int | None = None

    def load(self, image: QImage, columns: int, parts: tuple[Part, ...]) -> None:
        """The image shows the whole picture, which has so many columns of pieces."""
        self._image, self._columns, self._parts = image, columns, parts
        self.fit_height()
        self.update()

    def show_selected(self, selected: int | None, same: set[int]) -> None:
        self.selected, self._same = selected, same
        self.update()

    @property
    def cell(self) -> QSize:
        """The room for one, with its margin."""
        wide = max((part.columns for part in self._parts), default=1) * SIDE
        high = max((len(p.cells) // p.columns for p in self._parts), default=1) * SIDE
        zoom = self.zoom
        return QSize(wide * zoom + S * 2, high * zoom + S * 2)

    @property
    def zoom(self) -> int:
        widest = max((part.columns for part in self._parts), default=1) * SIDE
        return _ZOOMS.get(widest, _ZOOM)

    def across(self) -> int:
        return max(1, self.width() // self.cell.width())

    def fit_height(self) -> None:
        rows = -(-len(self._parts) // self.across())
        self.setFixedHeight(max(rows, 1) * self.cell.height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        self.fit_height()

    def area(self, index: int) -> QRect:
        cell, across = self.cell, self.across()
        return QRect(
            index % across * cell.width(), index // across * cell.height(),
            cell.width(), cell.height(),
        )  # fmt: skip

    def _at(self, point) -> int | None:
        cell = self.cell
        column = point.x() // cell.width()
        index = point.y() // cell.height() * self.across() + column
        return index if column < self.across() and 0 <= index < len(self._parts) else None

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter, side = QPainter(self), SIDE * self.zoom
        for index, part in enumerate(self._parts):
            area = self.area(index)
            if not area.intersects(event.rect()):
                continue
            size = QSize(part.columns * side, len(part.cells) // part.columns * side)
            inner = QRect(area.topLeft(), size)
            inner.moveCenter(area.center())
            paint_back(painter, inner)
            for i, cell in enumerate(part.cells):
                source = QRect(
                    cell % self._columns * SIDE, cell // self._columns * SIDE, SIDE, SIDE
                )
                x, y = i % part.columns * side, i // part.columns * side
                target = QRect(inner.x() + x, inner.y() + y, side, side)
                painter.drawImage(target, self._image, source)
            if index == self.selected:
                painter.setPen(QPen(QColor("#ffffff"), 2))
                painter.drawRect(inner.adjusted(-1, -1, 1, 1))
            elif index in self._same:
                painter.setPen(QPen(QColor(ACCENT), 2))
                painter.drawRect(inner.adjusted(-1, -1, 1, 1))
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        index = self._at(event.position().toPoint())
        if index is not None and event.button() == Qt.MouseButton.LeftButton:
            self.chosen.emit(index)

    def event(self, event: QEvent) -> bool:
        if isinstance(event, QHelpEvent):
            index = self._at(event.pos())
            text = self._parts[index].name if index is not None else ""
            if index in self._same and index != self.selected:
                text += ". It has some of the same pieces"
            QToolTip.showText(event.globalPos(), text, self)
            return True
        return super().event(event)


class PartStrip(QScrollArea):
    chosen = Signal(int)

    def __init__(self) -> None:
        super().__init__(widgetResizable=True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.grid = _Grid()
        self.setWidget(self.grid)
        self.grid.chosen.connect(self.chosen)

    def load(self, image: QImage, columns: int, parts: Parts) -> None:
        self.grid.load(image, columns, parts.parts)
        self._fit()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        """As high as its rows, but at most two of them."""
        cell = self.grid.cell.height()
        rows = min(_ROWS, max(1, self.grid.height() // max(cell, 1)))
        self.setFixedHeight(rows * cell)

    def show_selected(self, selected: int | None, same: set[int]) -> None:
        moved = selected != self.grid.selected
        self.grid.show_selected(selected, same)
        if moved and selected is not None:
            centre = self.grid.area(selected).center()
            self.ensureVisible(centre.x(), centre.y(), 0, self.grid.cell.height() // 2)
