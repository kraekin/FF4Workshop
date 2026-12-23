"""Shows a recording or an instrument as a wave, with the part that repeats."""

from collections.abc import Sequence

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QSizePolicy, QWidget

from ff4workshop.ui.kit import ACCENT, COLORS, M


class WaveView(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._values: Sequence[float] = ()
        self._most = 1.0
        self._part: tuple[int, int] | None = None
        self._loop: tuple[int, int] | None = None
        self.setMinimumSize(200, 100)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(600, 240)

    def show_wave(self, values: Sequence[float], loop: tuple[int, int] | None = None,
                  part: tuple[int, int] | None = None) -> None:  # fmt: skip
        """Show the values. Only the part is used, and the loop repeats."""
        self._values, self._loop, self._part = values, loop, part
        self._most = max(map(abs, values), default=0) or 1.0
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(COLORS["field"]))
        count = len(self._values)
        if not count:
            painter.end()
            return
        width, middle = self.width(), self.height() / 2
        room = middle - M
        if self._loop:
            left, right = (at * width / count for at in self._loop)
            shade = QColor(ACCENT)
            shade.setAlpha(45)
            painter.fillRect(QRectF(left, 0, max(1.0, right - left), self.height()), shade)
        painter.fillRect(QRectF(0, middle, width, 1), QColor(COLORS["border_hi"]))
        used, unused = QColor(ACCENT), QColor(COLORS["text_off"])
        for x in range(width):
            start = x * count // width
            part = self._values[start : max(start + 1, (x + 1) * count // width)]
            # A few values of a long recording are enough for its shape.
            part = part[:: max(1, len(part) // 64)]
            high, low = max(part), min(part)
            top = middle - max(high, 0) * room / self._most
            bottom = middle - min(low, 0) * room / self._most
            inside = self._part is None or self._part[0] <= start < self._part[1]
            painter.fillRect(QRectF(x, top, 1, max(1.0, bottom - top)), used if inside else unused)
        if self._loop:
            self._label(painter, "Repeats", self._loop[0] * width / count)
        painter.end()

    def _label(self, painter: QPainter, text: str, at: float) -> None:
        """A label at the bottom that can be read on top of the wave."""
        size = painter.fontMetrics().size(0, text)
        wide, high = size.width() + 2 * M, size.height() + M // 2
        box = QRectF(max(0, min(at, self.width() - wide)), self.height() - high, wide, high)
        painter.fillRect(box, QColor(COLORS["field"]))
        painter.setPen(QColor(COLORS["text_dim"]))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
