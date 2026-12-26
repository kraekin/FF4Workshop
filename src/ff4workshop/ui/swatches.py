"""Rows of colours to choose from. Several can be chosen together."""

from collections.abc import Sequence

from PySide6.QtCore import QEvent, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QHelpEvent,
    QIcon,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from ff4workshop.codecs.graphics import to_rgb
from ff4workshop.services.pictures.colour_tools import code, split
from ff4workshop.ui.kit import ACCENT, COLORS

_LARGEST, _SMALLEST = 30, 17
_SIDE = 5
"""Room at the left for the mark of the row that is in use."""
STRIP = QSize(72, 12)
_KEYS = (
    QKeySequence.StandardKey.Copy, QKeySequence.StandardKey.Paste,
    QKeySequence.StandardKey.SelectAll,
)  # fmt: skip


def strip_icon(colours: Sequence[tuple[int, int, int]]) -> QIcon:
    """Colours next to each other, for lists."""
    picture = QPixmap(STRIP)
    painter = QPainter(picture)
    for i, colour in enumerate(colours):
        left, right = (STRIP.width() * n // len(colours) for n in (i, i + 1))
        painter.fillRect(left, 0, right - left, STRIP.height(), QColor(*colour))
    painter.end()
    return QIcon(picture)


class Swatches(QWidget):
    chosen = Signal(int)
    several = Signal()
    """More than one is chosen now, or only one again."""
    copy_wanted = Signal()
    paste_wanted = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.row_size, self.shown = 8, 8
        self._values: list[int] = []
        self._locked: set[int] = set()
        self._notes: dict[int, str] = {}
        self._clear: set[int] = set()
        self._marked: int | None = None
        self.number = 1
        self._first = self._other = 1
        """Both ends of the colours that are chosen together. The number is one of them."""
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def load(
        self, values: Sequence[int], row_size: int, shown: int, clear: set[int],
        locked: set[int], notes: dict[int, str],
    ) -> None:  # fmt: skip
        self._values, self.row_size, self.shown = list(values), row_size, shown
        self._clear, self._locked, self._notes = clear, locked, notes
        if max(self._first, self._other) >= len(values):
            self.number = self._first = self._other = 0
        self.setFixedHeight(self.rows * self._side + 2)
        self.update()

    @property
    def rows(self) -> int:
        return max(1, -(-len(self._values) // self.row_size))

    @property
    def _side(self) -> int:
        return max(_SMALLEST, min(_LARGEST, (self.width() - 2 - _SIDE) // max(self.shown, 1)))

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(_SMALLEST * 16 + 2 + _SIDE, self.rows * _LARGEST)

    def resizeEvent(self, event) -> None:  # noqa: N802
        self.setFixedHeight(self.rows * self._side + 2)

    def area(self, number: int) -> QRect:
        side = self._side
        across, down = number % self.row_size, number // self.row_size
        return QRect(1 + _SIDE + across * side, 1 + down * side, side, side)

    def number_at(self, x: float, y: float) -> int | None:
        column, row = int((x - 1 - _SIDE) // self._side), int((y - 1) // self._side)
        number = row * self.row_size + column
        inside = 0 <= column < self.shown and row >= 0 and number < len(self._values)
        return number if inside else None

    # Choosing

    @property
    def numbers(self) -> list[int]:
        """Everything that is chosen, without colours that the pieces cannot use."""
        first, last = sorted((self._first, self._other))
        return [n for n in range(first, last + 1) if n % self.row_size < self.shown]

    def show_chosen(self, number: int) -> None:
        number = min(max(number, 0), max(len(self._values) - 1, 0))
        had_several = self._other != self._first
        self.number = self._first = self._other = number
        self.update()
        if had_several:
            self.several.emit()

    def _stretch(self, number: int, first: int | None = None) -> None:
        """Choose everything from the first one, which is the number itself if it is left out."""
        ends = self.number if first is None else first, number
        if ends != (self._first, self._other):
            self._first, self._other = ends
            self.update()
            self.several.emit()

    def mark_row(self, row: int | None) -> None:
        """Show which row the piece under the mouse has."""
        if row != self._marked:
            self._marked = row
            self.update()

    # Painting

    def paintEvent(self, _: QPaintEvent) -> None:  # noqa: N802
        painter, chosen = QPainter(self), self.numbers
        for number, value in enumerate(self._values):
            if number % self.row_size >= self.shown:
                continue
            inner = self.area(number).adjusted(1, 1, -1, -1)
            if number in self._clear:
                painter.fillRect(inner, QColor("#2b2d31"))
                painter.fillRect(inner, QBrush(QColor("#5d636b"), Qt.BrushStyle.Dense4Pattern))
            else:
                painter.fillRect(inner, QColor(*to_rgb(value)))
            if number in self._locked and number not in self._clear:
                painter.setPen(QPen(QColor(COLORS["text_dim"])))
                painter.drawLine(inner.bottomLeft(), inner.topRight())
        if self._marked is not None and self._marked < self.rows and self.rows > 1:
            row = self.area(self._marked * self.row_size)
            painter.fillRect(0, row.top() + 2, 3, row.height() - 4, QColor(ACCENT))
        for number in chosen if len(chosen) > 1 else ():
            self._frame(painter, number, ACCENT)
        self._frame(painter, self.number, ACCENT if self.hasFocus() else "#ffffff")
        painter.end()

    def _frame(self, painter: QPainter, number: int, colour: str) -> None:
        area = self.area(number)
        painter.setPen(QPen(QColor("#000000")))
        painter.drawRect(area.adjusted(1, 1, -2, -2))
        painter.setPen(QPen(QColor(colour), 2))
        painter.drawRect(area)

    # Input

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        number = self.number_at(event.position().x(), event.position().y())
        if number is None:
            return
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self._stretch(number)
        else:
            self.show_chosen(number)
            self.chosen.emit(number)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        number = self.number_at(event.position().x(), event.position().y())
        if number is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self._stretch(number)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        keys = Qt.Key
        step = {
            keys.Key_Left: -1, keys.Key_Right: 1,
            keys.Key_Up: -self.row_size, keys.Key_Down: self.row_size,
        }.get(event.key())  # fmt: skip
        if event.matches(QKeySequence.StandardKey.Copy):
            self.copy_wanted.emit()
        elif event.matches(QKeySequence.StandardKey.Paste):
            self.paste_wanted.emit()
        elif event.matches(QKeySequence.StandardKey.SelectAll):
            self._stretch(len(self._values) - 1, 0)
        elif step is None:
            super().keyPressEvent(event)
        else:
            stretch = event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            number = (self._other if stretch else self.number) + step
            if 0 <= number < len(self._values) and number % self.row_size < self.shown:
                if stretch:
                    self._stretch(number)
                else:
                    self.show_chosen(number)
                    self.chosen.emit(number)

    def event(self, event) -> bool:
        if isinstance(event, QHelpEvent):
            number = self.number_at(event.x(), event.y())
            QToolTip.showText(event.globalPos(), self.describe(number), self)
            return True
        if event.type() == QEvent.Type.ShortcutOverride and any(map(event.matches, _KEYS)):
            event.accept()  # These are for the colours here, and not for the picture.
            return True
        return super().event(event)

    def describe(self, number: int | None) -> str:
        if number is None:
            return ""
        if number in self._clear:
            return "See-through"
        value = self._values[number]
        text = "{}. Red {}, green {}, blue {}".format(code(value), *split(value))
        note = self._notes.get(number)
        return f"{text}. {note}" if note else text
