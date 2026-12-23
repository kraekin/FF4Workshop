"""The colours of a picture: choosing one to draw with, and changing them."""

from collections.abc import Sequence

from PySide6.QtCore import QRect, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QHelpEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import (
    QGridLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.codecs.graphics import to_rgb
from ff4workshop.model.pictures import Colours
from ff4workshop.ui.fields import SearchCombo
from ff4workshop.ui.kit import ACCENT, COLORS, L, M, mark, set_margins

_PARTS = ("Red", "Green", "Blue")
_MOST = 31
_LARGEST, _SMALLEST = 30, 17


class Swatches(QWidget):
    """Rows of colours. One of them is chosen."""

    chosen = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self.row_size, self.shown = 8, 8
        self._values: list[int] = []
        self._locked: set[int] = set()
        self._notes: dict[int, str] = {}
        self._clear: set[int] = set()
        self.number = 1
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def load(
        self, values: Sequence[int], row_size: int, shown: int, clear: set[int],
        locked: set[int], notes: dict[int, str],
    ) -> None:  # fmt: skip
        self._values, self.row_size, self.shown = list(values), row_size, shown
        self._clear, self._locked, self._notes = clear, locked, notes
        self.setFixedHeight(self.rows * self._side + 2)
        self.update()

    @property
    def rows(self) -> int:
        return max(1, -(-len(self._values) // self.row_size))

    @property
    def _side(self) -> int:
        return max(_SMALLEST, min(_LARGEST, (self.width() - 2) // max(self.shown, 1)))

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(_SMALLEST * 16 + 2, self.rows * _LARGEST)

    def resizeEvent(self, event) -> None:  # noqa: N802
        self.setFixedHeight(self.rows * self._side + 2)

    def area(self, number: int) -> QRect:
        side = self._side
        return QRect(
            1 + number % self.row_size * side, 1 + number // self.row_size * side, side, side
        )

    def number_at(self, x: float, y: float) -> int | None:
        column, row = int((x - 1) // self._side), int((y - 1) // self._side)
        number = row * self.row_size + column
        inside = 0 <= column < self.shown and row >= 0 and number < len(self._values)
        return number if inside else None

    def show_chosen(self, number: int) -> None:
        self.number = min(max(number, 0), max(len(self._values) - 1, 0))
        self.update()

    def paintEvent(self, _: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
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
        painter.setPen(QPen(QColor("#000000")))
        area = self.area(self.number)
        painter.drawRect(area.adjusted(1, 1, -2, -2))
        painter.setPen(QPen(QColor(ACCENT if self.hasFocus() else "#ffffff"), 2))
        painter.drawRect(area)
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        number = self.number_at(event.position().x(), event.position().y())
        if number is not None:
            self.show_chosen(number)
            self.chosen.emit(number)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        keys = Qt.Key
        step = {
            keys.Key_Left: -1, keys.Key_Right: 1,
            keys.Key_Up: -self.row_size, keys.Key_Down: self.row_size,
        }.get(event.key())  # fmt: skip
        if step is None:
            super().keyPressEvent(event)
            return
        number = self.number + step
        if 0 <= number < len(self._values) and number % self.row_size < self.shown:
            self.show_chosen(number)
            self.chosen.emit(number)

    def event(self, event) -> bool:
        if isinstance(event, QHelpEvent):
            number = self.number_at(event.x(), event.y())
            QToolTip.showText(event.globalPos(), self.describe(number), self)
            return True
        return super().event(event)

    def describe(self, number: int | None) -> str:
        if number is None:
            return ""
        if number in self._clear:
            return "See-through"
        text = "Red {}, green {}, blue {}".format(*_split(self._values[number]))
        note = self._notes.get(number)
        return f"{text}. {note}" if note else text


def _split(value: int) -> tuple[int, int, int]:
    return value & 31, value >> 5 & 31, value >> 10 & 31


class ColourPanel(QWidget):
    colours_chosen = Signal(int)
    """The place in the list of the colours to show the picture with."""
    chosen = Signal(int)
    """The number of a colour."""
    edited = Signal(int, int)
    """The number of a colour, and its new value."""
    edit_finished = Signal()
    restore_wanted = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._colours: Colours | None = None
        self._values: list[int] = []
        self._clear: set[int] = set()
        self.which = SearchCombo()
        self.swatches = Swatches()
        self.note = mark(QLabel(wordWrap=True), role="hint")
        self.sharing = mark(QLabel(wordWrap=True), role="hint")
        self.restore = QPushButton("Restore colours", autoDefault=False)
        self.restore.setToolTip("Give these colours the values of the original game")
        self.sliders: list[QSlider] = []
        self.spins: list[QSpinBox] = []
        grid = set_margins(QGridLayout(), 0, M)
        grid.setColumnStretch(1, 1)
        for row, name in enumerate(_PARTS):
            slider = QSlider(Qt.Orientation.Horizontal, maximum=_MOST, pageStep=4)
            spin = QSpinBox(maximum=_MOST)
            slider.setAccessibleName(name)
            spin.setAccessibleName(name)
            slider.valueChanged.connect(lambda value, i=row: self._moved(i, value))
            spin.valueChanged.connect(lambda value, i=row: self._moved(i, value))
            slider.sliderReleased.connect(self.edit_finished)
            for column, widget in enumerate((QLabel(name), slider, spin)):
                grid.addWidget(widget, row, column)
            self.sliders.append(slider)
            self.spins.append(spin)
        layout = set_margins(QVBoxLayout(self), 0, L)
        layout.addWidget(self.which)
        layout.addWidget(self.swatches)
        layout.addLayout(grid)
        layout.addWidget(self.note)
        layout.addWidget(self.sharing)
        layout.addWidget(self.restore, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch(1)
        self.which.setToolTip(
            "The colours to show the picture in. The first ones are those the game uses for it."
        )
        self.which.activated.connect(
            lambda: (
                self.which.currentData() is not None
                and self.colours_chosen.emit(self.which.currentData())
            )
        )
        self.swatches.chosen.connect(self._choose)
        self.restore.clicked.connect(self.restore_wanted)

    @property
    def number(self) -> int:
        return self.swatches.number

    def load(
        self, names: list[str], which: int, colours: Colours, values: list[int], row_size: int,
        shown: int, clear: set[int],
    ) -> None:  # fmt: skip
        """Shown is how many colours of each row the pieces can use. Clear are see-through."""
        self.which.set_names(names)
        self.which.show_value(which)
        self.which.setVisible(len(names) > 1)
        self._colours, self._values = colours, values
        self._clear = clear
        locked = {i for i, at in enumerate(colours.places) if at is None}
        self.swatches.load(values, row_size, shown, self._clear, locked, colours.notes)
        self.show_colour(self.number)

    def _choose(self, number: int) -> None:
        self.show_colour(number)
        self.chosen.emit(number)

    def show_colour(self, number: int) -> None:
        """Choose a colour, and show what it is mixed from."""
        self.swatches.show_chosen(number)
        number = self.number
        locked = self._colours.places[number] is None
        clear = number in self._clear
        parts = _split(self._values[number])
        for slider, spin, value in zip(self.sliders, self.spins, parts, strict=True):
            for widget in (slider, spin):
                with QSignalBlocker(widget):
                    widget.setValue(value)
                widget.setEnabled(not locked and not clear)
        note = self._colours.notes.get(number, "")
        if clear:
            note = "This one is see-through. Drawing with it makes a hole"
        elif locked and not note:
            note = "The game never loads this colour"
        self.note.setText(f"{note}." if note else "")
        self.note.setVisible(bool(note))

    def _moved(self, part: int, value: int) -> None:
        for widget in (self.sliders[part], self.spins[part]):
            with QSignalBlocker(widget):
                widget.setValue(value)
        red, green, blue = (slider.value() for slider in self.sliders)
        self.edited.emit(self.number, red | green << 5 | blue << 10)

    def show_sharing(self, text: str) -> None:
        self.sharing.setText(text)
        self.sharing.setVisible(bool(text))
