"""What a piano roll shows, and moving around in it. Editing is in piano_roll.py."""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPaintEvent, QResizeEvent, QWheelEvent
from PySide6.QtWidgets import QAbstractScrollArea

from ff4workshop.codecs.song import QUARTER, Channel
from ff4workshop.ui.roll_picture import KEYS, PITCHES, TOP, RollState, paint

_ZOOMS = (0.08, 0.12, 0.18, 0.27, 0.4, 0.6, 0.9, 1.35, 2.0, 3.0, 4.5)
_AFTER = 4 * 4 * QUARTER
"""Empty time that is shown after the end."""
_Held = Qt.KeyboardModifier


class RollView(QAbstractScrollArea):
    selected = Signal()
    cursor_moved = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self.state = RollState()
        self._drag: str | None = None
        self.setFrameShape(self.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(320, TOP + 120)
        self.horizontalScrollBar().valueChanged.connect(self._scrolled)
        self.verticalScrollBar().valueChanged.connect(self._scrolled)

    def _drop_drag(self) -> None:
        state = self.state
        self._drag = None
        state.moved, state.dragged, state.band = None, None, None

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(760, 440)

    # Showing

    def show_channels(self, channels: tuple[Channel | None, ...], *, new: bool = False) -> None:
        """Show a tune. The selection stays if its notes are still there."""
        state = self.state
        state.show(channels)
        if new:
            state.selection, state.cursor, state.playhead = frozenset(), 0, None
            state.part = None
            state.active = next((i for i, one in enumerate(channels) if one), 0)
            state.zoom = 2.0 if 0 < state.length < 2 * QUARTER * 4 else 0.6
        self._keep_selection()
        self._drop_drag()
        self._set_bars()
        if new:
            self.horizontalScrollBar().setValue(0)
            self.show_notes()
            self.cursor_moved.emit(state.cursor)
        self.viewport().update()

    def set_active(self, number: int) -> None:
        if number != self.state.active:
            self.state.active, self.state.chosen = number, None
            self.state.selection = frozenset()
            self._drop_drag()
            self.viewport().update()
            self.selected.emit()

    def _keep_selection(self) -> None:
        channel = self.state.channel
        self.state.selection &= frozenset(channel.notes if channel else ())

    def show_notes(self) -> None:
        """Scroll up or down to where the active channel plays."""
        channel = self.state.channel
        pitches = sorted(note.pitch for note in channel.notes) if channel else []
        middle = pitches[len(pitches) // 2] if pitches else 66
        room = self.viewport().height() - TOP
        self.verticalScrollBar().setValue(
            (PITCHES - middle) * self.state.row - self.state.row // 2 - room // 2
        )

    def _set_bars(self) -> None:
        state, port = self.state, self.viewport()
        width = int((state.length + _AFTER) * state.zoom)
        across, down = self.horizontalScrollBar(), self.verticalScrollBar()
        across.setPageStep(port.width() - KEYS)
        across.setSingleStep(40)
        across.setRange(0, max(0, width - (port.width() - KEYS)))
        down.setPageStep(port.height() - TOP)
        down.setSingleStep(state.row * 3)
        down.setRange(0, max(0, PITCHES * state.row - (port.height() - TOP)))

    def _scrolled(self) -> None:
        self.state.left = self.horizontalScrollBar().value()
        self.state.top = self.verticalScrollBar().value()
        self.viewport().update()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        self._set_bars()
        self._scrolled()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self.viewport())
        paint(painter, self.state, event.rect(), self.viewport().rect())
        painter.end()

    def _in_view(self, tick: int) -> bool:
        return KEYS <= self.state.x(tick) < self.viewport().width() - 20

    def set_playhead(self, tick: int | None) -> None:
        """Show what is heard now. The view goes along, unless the user has scrolled away from it.

        It goes along again once the playhead is in view.
        """
        state, port, bar = self.state, self.viewport(), self.horizontalScrollBar()
        if tick == state.playhead:
            return
        follow = state.playhead is None or self._in_view(state.playhead)
        for one in (state.playhead, tick):
            if one is not None:
                port.update(int(state.x(one)) - 2, 0, 6, port.height())
        state.playhead = tick
        busy = self._drag is not None or bar.isSliderDown()
        if tick is not None and follow and not busy and not self._in_view(tick):
            bar.setValue(bar.value() + int(state.x(tick)) - KEYS - 20)

    def set_cursor(self, tick: int) -> None:
        self.state.cursor = max(0, tick)
        self.viewport().update()
        self.cursor_moved.emit(self.state.cursor)

    def set_part(self, part: tuple[int, int] | None) -> None:
        """Choose a part of the song in all channels."""
        if part != self.state.part:
            self.state.part = part
            self.viewport().update()
            self.selected.emit()

    def set_zoom(self, zoom: float) -> None:
        self.state.zoom = zoom
        self._set_bars()
        self.viewport().update()

    def set_grid(self, *, snap: int | None = None, beats: int | None = None) -> None:
        if snap:
            self.state.snap = snap
        if beats:
            self.state.beats = beats
        self.viewport().update()

    def set_others(self, on: bool) -> None:
        self.state.others = on
        self.viewport().update()

    def choose_change(self, place: int | None) -> None:
        self.state.chosen = place
        self.viewport().update()

    def zoom(self, steps: int, around: float | None = None) -> None:
        state = self.state
        near = min(range(len(_ZOOMS)), key=lambda i: abs(_ZOOMS[i] - state.zoom))
        around = around if around is not None else state.x(state.cursor)
        if not KEYS <= around <= self.viewport().width():
            around = (KEYS + self.viewport().width()) / 2
        tick = state.tick(around)
        state.zoom = _ZOOMS[max(0, min(len(_ZOOMS) - 1, near + steps))]
        self._set_bars()
        self.horizontalScrollBar().setValue(round(tick * state.zoom - around + KEYS))
        self.viewport().update()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        turn = event.angleDelta().y() or event.angleDelta().x()
        if event.modifiers() & _Held.ControlModifier:
            self.zoom(1 if turn > 0 else -1, event.position().x())
        elif event.modifiers() & _Held.ShiftModifier:
            bar = self.horizontalScrollBar()
            bar.setValue(bar.value() - turn)
        else:
            super().wheelEvent(event)
