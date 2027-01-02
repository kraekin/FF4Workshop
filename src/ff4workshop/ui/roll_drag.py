"""A piano roll that scrolls by itself while something is dragged past its edge."""

from PySide6.QtCore import QPoint, QTimer

from ff4workshop.codecs.song import Channel
from ff4workshop.ui.roll_picture import KEYS, TOP
from ff4workshop.ui.roll_view import RollView

_OFTEN = 30
_MOST = 24
"""Pixels that it scrolls at once."""


def _past(place: int, first: int, last: int) -> int:
    """How far a place is outside, as a speed."""
    away = min(0, place - first) or max(0, place - last)
    return max(-_MOST, min(_MOST, away // 2 or (away > 0) - (away < 0)))


class DragRoll(RollView):
    def __init__(self) -> None:
        super().__init__()
        self._pressed = QPoint()
        self._spot = QPoint()
        self.blank: Channel | None = None
        """What the chosen channel gets if it is not used yet, and somebody writes in it."""
        self._creep = QTimer(self, interval=_OFTEN)
        self._creep.timeout.connect(self._go_on)

    @property
    def channel_to_draw(self) -> Channel | None:
        return self.state.channel or self.blank

    def _follow(self, spot: QPoint) -> None:
        """Go on with what is dragged, and scroll if it is outside."""
        self._spot = spot
        across, down = self._speed()
        if across or down:
            if not self._creep.isActive():
                self._creep.start()
        else:
            self._creep.stop()
        self._drag_to(spot)

    def _speed(self) -> tuple[int, int]:
        port, spot = self.viewport(), self._spot
        across = _past(spot.x(), KEYS, port.width() - 1)
        if self._drag in ("cursor", "change", "range"):
            return across, 0
        return across, _past(spot.y(), TOP, port.height() - 1)

    def _go_on(self) -> None:
        across, down = self._speed()
        if self._drag is None or not (across or down):
            self._creep.stop()
            return
        for bar, by in ((self.horizontalScrollBar(), across), (self.verticalScrollBar(), down)):
            bar.setValue(bar.value() + by)
        self._drag_to(self._spot)

    def _scrolled(self) -> None:
        """The place where the mouse was pressed moves with the picture."""
        left, top = self.state.left, self.state.top
        super()._scrolled()
        self._pressed -= QPoint(self.state.left - left, self.state.top - top)

    def _drop_drag(self) -> None:
        super()._drop_drag()
        self._creep.stop()

    def _drag_to(self, spot: QPoint) -> None:
        raise NotImplementedError
