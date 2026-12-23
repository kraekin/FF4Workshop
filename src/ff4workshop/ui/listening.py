"""Playing songs and sounds from any window. Only one thing plays at a time."""

from collections.abc import Callable

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QPolygonF
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QToolButton, QWidget

from ff4workshop.errors import WorkshopError
from ff4workshop.services.sound.player import Piece, Player
from ff4workshop.ui.kit import COLORS, S, WindowState, set_margins

_TICK = 30
_LOUDEST = 100


class Listener(QObject):
    """The speakers. Whoever starts something is its owner, so that only their button shows it."""

    changed = Signal()
    """Something else plays now, or nothing."""
    ticked = Signal(int)
    """Where in the song the speakers are."""

    def __init__(self, player: Player) -> None:
        super().__init__()
        self.player = player
        self.owner: object = None
        self._state = WindowState("listening")
        self.set_volume(self._state.value("volume", 80, int), save=False)
        self._timer = QTimer(self)
        self._timer.setInterval(_TICK)
        self._timer.timeout.connect(self._look)

    @property
    def why_not(self) -> str:
        return self.player.blocked

    @property
    def volume(self) -> int:
        return round((self.player.volume**0.5) * _LOUDEST)

    def set_volume(self, percent: int, *, save: bool = True) -> None:
        # The square is closer to how loud it sounds.
        self.player.volume = (percent / _LOUDEST) ** 2
        if save:
            self._state.set_value("volume", percent)

    def play(self, piece: Piece, owner: object) -> None:
        self.player.play(piece)
        self.owner = owner if not self.player.blocked else None
        self._timer.start()
        self.changed.emit()

    def stop(self, owner: object = None) -> None:
        """Stop, or only stop what this owner has started."""
        if owner is not None and self.owner is not owner:
            return
        self.player.stop()
        self._ended()

    def is_playing(self, owner: object) -> bool:
        return self.owner is owner and self.player.is_playing

    def toggle(self, make: Callable[[], Piece | None], owner: object) -> None:
        if self.is_playing(owner):
            self.stop()
        elif (piece := make()) is not None:
            self.play(piece, owner)

    def _look(self) -> None:
        if not self.player.is_playing:
            self._ended()
        elif (tick := self.player.tick) is not None:
            self.ticked.emit(tick)

    def _ended(self) -> None:
        self._timer.stop()
        self.owner = None
        self.changed.emit()


_listener: Listener | None = None


def listener() -> Listener:
    global _listener
    if _listener is None:
        _listener = Listener(Player())
    return _listener


def use_player(player: Player) -> Listener:
    """Play with other speakers. For tests."""
    global _listener
    _listener = Listener(player)
    return _listener


def play_icon(stop: bool, size: int = 16) -> QIcon:
    icon = QIcon()
    for mode, colour in ((QIcon.Mode.Normal, "text"), (QIcon.Mode.Disabled, "text_off")):
        picture = QPixmap(size * 2, size * 2)
        picture.setDevicePixelRatio(2)
        picture.fill(Qt.GlobalColor.transparent)
        painter = QPainter(picture)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(COLORS[colour]))
        if stop:
            painter.drawRoundedRect(QRectF(4, 4, size - 8, size - 8), 1, 1)
        else:
            points = QPointF(5, 3), QPointF(size - 3, size / 2), QPointF(5, size - 3)
            painter.drawPolygon(QPolygonF(points))
        painter.end()
        icon.addPixmap(picture, mode)
    return icon


def beside(field: QWidget, button: QWidget) -> QWidget:
    """A field with a button at its right."""
    if isinstance(field, QComboBox):
        # The button needs some of the room of a narrow panel.
        field.setMinimumContentsLength(4)
    both = QWidget()
    row = set_margins(QHBoxLayout(both), 0, S)
    row.addWidget(field, 1)
    row.addWidget(button)
    return both


class ListenButton(QToolButton):
    """Plays something, and stops it with the next click."""

    def __init__(self, make: Callable[[], Piece | None], what: str = "Listen to it") -> None:
        super().__init__()
        self._make, self._what = make, what
        self.setAccessibleName("Listen")
        self._icons = play_icon(False), play_icon(True)
        self.clicked.connect(self._toggle)
        listener().changed.connect(self._show)
        self._show()

    def _toggle(self) -> None:
        def make() -> Piece | None:
            try:
                return self._make()
            except WorkshopError:
                return None

        listener().toggle(make, self)

    def _show(self) -> None:
        on = listener().is_playing(self)
        self.setIcon(self._icons[on])
        why = listener().why_not
        self.setEnabled(not why)
        self.setToolTip(why or ("Stop" if on else self._what))

    def hideEvent(self, event) -> None:  # noqa: N802
        listener().stop(self)
        super().hideEvent(event)
