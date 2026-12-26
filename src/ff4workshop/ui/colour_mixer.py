"""Mixing one colour: a field and a strip to click on, its code, and its three parts."""

from PySide6.QtCore import QPointF, QRect, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPaintEvent, QPen, qRgb
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.codecs.graphics import to_rgb
from ff4workshop.services.pictures.colour_tools import (
    MOST,
    code,
    from_code,
    from_hsv,
    join,
    split,
    to_hsv,
)
from ff4workshop.ui.kit import COLORS, L, M, S, mark, set_margins

_STEPS = 32
_HUES = 96
_FIELD, _STRIP = 132, 18


class _Picker(QWidget):
    """A picture of colours. The mouse chooses a place in it, from 0 to 1 both ways."""

    moved = Signal(float, float)
    finished = Signal()
    """The mouse went down or up, so what comes next is not part of the same change."""

    def __init__(self, name: str) -> None:
        super().__init__()
        self.setAccessibleName(name)
        self.image = QImage()
        self.place: tuple[float, float] | None = None
        self.setFixedHeight(_FIELD)
        self.setCursor(Qt.CursorShape.CrossCursor)

    def show_place(self, x: float, y: float) -> None:
        self.place = x, y
        self.update()

    def _choose(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton and self.isEnabled():
            x = event.position().x() / max(self.width() - 1, 1)
            y = event.position().y() / max(self.height() - 1, 1)
            self.moved.emit(min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0))

    mouseMoveEvent = _choose  # noqa: N815

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self.finished.emit()
        self._choose(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self.finished.emit()

    def paintEvent(self, _: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        if not self.isEnabled():
            painter.fillRect(self.rect(), QColor(COLORS["field"]))
            return
        painter.drawImage(self.rect(), self.image)
        if self.place:
            self._paint_mark(painter)
        painter.end()

    def _paint_mark(self, painter: QPainter) -> None:
        x, y = (part * (side - 1) for part, side in
                zip(self.place, (self.width(), self.height()), strict=True))  # fmt: skip
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for colour, width in (("#000000", 3.5), ("#ffffff", 1.5)):
            painter.setPen(QPen(QColor(colour), width))
            painter.drawEllipse(QPointF(x, y), 5, 5)


class _Strip(_Picker):
    def __init__(self) -> None:
        super().__init__("Hue")
        self.setFixedWidth(_STRIP)
        self.image = QImage(1, _HUES, QImage.Format.Format_RGB32)
        for y in range(_HUES):
            self.image.setPixel(0, y, qRgb(*to_rgb(from_hsv(y / _HUES, 1, 1))))

    def _paint_mark(self, painter: QPainter) -> None:
        y = round(self.place[1] * (self.height() - 1))
        area = QRect(1, y - 3, self.width() - 3, 6)
        for colour, width in (("#000000", 3), ("#ffffff", 1)):
            painter.setPen(QPen(QColor(colour), width))
            painter.drawRect(area)


class ColourMixer(QWidget):
    edited = Signal(int)
    """The new colour."""
    finished = Signal()
    """The next change is a new step."""

    def __init__(self) -> None:
        super().__init__()
        self.value = 0
        self._hue = self._strength = self._bright = 0.0
        self._painted = -1.0
        self.field, self.strip = _Picker("How strong and how bright"), _Strip()
        self.field.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.code = QLineEdit(maxLength=7)
        self.code.setToolTip("The code of the colour, as other programs write it")
        self.code.setAccessibleName("Code")
        self.spins: list[QSpinBox] = []
        top = set_margins(QHBoxLayout(), 0, M)
        top.addWidget(self.field, 1)
        top.addWidget(self.strip)
        grid = set_margins(QGridLayout(), 0, M)
        grid.setVerticalSpacing(S)
        for column, name in enumerate(("Red", "Green", "Blue")):
            spin = QSpinBox(maximum=MOST, toolTip=f"{name}, from 0 to {MOST}")
            spin.setAccessibleName(name)
            spin.setMinimumWidth(72)
            spin.valueChanged.connect(self._typed)
            spin.editingFinished.connect(self.finished)
            grid.addWidget(mark(QLabel(name), role="hint"), 0, column)
            grid.addWidget(spin, 1, column)
            self.spins.append(spin)
        grid.addWidget(mark(QLabel("Code"), role="hint"), 2, 0)
        grid.addWidget(self.code, 3, 0, 1, 2)
        layout = set_margins(QVBoxLayout(self), 0, L)
        layout.addLayout(top)
        layout.addLayout(grid)
        self.field.moved.connect(self._moved)
        self.strip.moved.connect(lambda _, y: self._turned(y))
        self.field.finished.connect(self.finished)
        self.strip.finished.connect(self.finished)
        self.code.editingFinished.connect(self._coded)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(240, super().sizeHint().height())

    def show_value(self, value: int, usable: bool) -> None:
        value &= 0x7FFF
        if value != from_hsv(self._hue, self._strength, self._bright):
            hue, self._strength, self._bright = to_hsv(value)
            # Grey has no hue of its own, so the strip stays where it was.
            self._hue = hue if self._strength else self._hue
        self.value = value
        for spin, part in zip(self.spins, split(value), strict=True):
            with QSignalBlocker(spin):
                spin.setValue(part)
        self.code.setText(code(value))
        for widget in (self.field, self.strip, self.code, *self.spins):
            widget.setEnabled(usable)
        self._paint_field()
        self.field.show_place(self._strength, 1 - self._bright)
        self.strip.show_place(0, self._hue)

    def _paint_field(self) -> None:
        if self._hue == self._painted:
            return
        self._painted = self._hue
        image = QImage(_STEPS, _STEPS, QImage.Format.Format_RGB32)
        for y in range(_STEPS):
            for x in range(_STEPS):
                value = from_hsv(self._hue, x / (_STEPS - 1), 1 - y / (_STEPS - 1))
                image.setPixel(x, y, qRgb(*to_rgb(value)))
        self.field.image = image

    def _set(self, value: int) -> None:
        if value != self.value:
            self.edited.emit(value)
        # The place under the mouse stays, even if the console has no colour exactly there.
        self.show_value(value, True)

    def _moved(self, x: float, y: float) -> None:
        self._strength, self._bright = x, 1 - y
        self._set(from_hsv(self._hue, self._strength, self._bright))

    def _turned(self, y: float) -> None:
        self._hue = min(y, 1 - 1 / _HUES)
        self._set(from_hsv(self._hue, self._strength, self._bright))

    def _typed(self) -> None:
        self._set(join(*(spin.value() for spin in self.spins)))

    def _coded(self) -> None:
        value = from_code(self.code.text())
        if value is None:
            self.code.setText(code(self.value))
        elif value != self.value:
            self.finished.emit()
            self._set(value)
            self.finished.emit()
