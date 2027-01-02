"""The piano roll: notes of a song or sound, to draw, move and stretch."""

from dataclasses import replace

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import (
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
)

from ff4workshop.codecs.song import AGAIN, QUARTER, Note
from ff4workshop.services.sound.score import SHORTEST, put_notes, real_time
from ff4workshop.ui.roll_drag import DragRoll
from ff4workshop.ui.roll_picture import KEYS, PITCHES, RULER, TOP, change_at

SELECT, DRAW = range(2)
_EDGE = 6
"""Pixels at the end of a note that stretch it."""
_KEYS = QKeySequence.StandardKey
_Button, _Held = Qt.MouseButton, Qt.KeyboardModifier


class PianoRoll(DragRoll):
    edited = Signal(object, str)
    """The active channel as it should be, and a name for undo."""
    heard = Signal(int, int)
    """A note to let the user hear, and when it is in the channel."""
    left_out = Signal(int, int)
    """How many of the pasted notes did not fit, and how many there are."""
    measures_wanted = Signal(str)
    """Copy, paste or clear, for all channels."""
    channel_wanted = Signal(int)
    change_chosen = Signal(object)
    change_moved = Signal(int, int)

    def __init__(self) -> None:
        super().__init__()
        self.tool = SELECT
        self.length = 24
        """Ticks of the next note that is drawn."""
        self._copied: tuple[Note, ...] = ()
        self._from = (0, 0)
        self._kept: frozenset[Note] = frozenset()
        self._before: tuple[Note, ...] = ()
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)

    def set_grid(self, *, snap: int | None = None, beats: int | None = None) -> None:
        self.length = snap or self.length
        super().set_grid(snap=snap, beats=beats)

    # The mouse

    def _snapped(self, tick: float, *, down: bool = False) -> int:
        snap = self.state.snap
        return max(0, int(tick // snap if down else tick / snap + 0.5) * snap)

    def _note_at(self, number: int, tick: float, pitch: int) -> Note | None:
        if self.state.channels[number] is None:
            return None
        return next((n for n in self.state.seen(number, tick, tick + 1) if n.pitch == pitch), None)

    def _place(self, position: QPoint) -> tuple[float, int]:
        """The time and note at a place. A repeated part gives the place that it repeats."""
        state = self.state
        return state.tick(position.x()) - state.shift, state.pitch(position.y())

    def _find_shift(self, position: QPoint) -> None:
        state = self.state
        tick = int(max(0, state.tick(position.x())))
        real = real_time(state.channel, tick) if state.channel else None
        state.shift = 0 if real is None else tick - real

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        spot, state = event.position().toPoint(), self.state
        if self._drag or not state.channels:
            return
        self._pressed = spot
        if spot.x() < KEYS:
            if spot.y() >= TOP:
                at = real_time(state.channel, state.cursor) if state.channel else None
                self.heard.emit(state.pitch(spot.y()), at or 0)
            return
        if spot.y() < RULER:
            self._drag = "cursor"
            self.set_part(None)
            self.set_cursor(self._snapped(state.tick(spot.x())))
            return
        if spot.y() < TOP:
            self._press_lane(spot)
            return
        self.set_part(None)
        self._find_shift(spot)
        tick, pitch = self._place(spot)
        note = self._note_at(state.active, tick, pitch) if state.channel else None
        if event.button() == _Button.RightButton:
            if note:
                notes = state.selection if note in state.selection else {note}
                self._put(notes, (), "Remove notes")
            return
        if event.button() != _Button.LeftButton:
            return
        adding = bool(event.modifiers() & (_Held.ControlModifier | _Held.ShiftModifier))
        if note:
            self._press_note(note, spot, adding)
        elif self.tool == DRAW:
            self._start_note(tick, pitch)
        else:
            self._press_nothing(tick, pitch, adding)
        self.viewport().update()

    def _press_note(self, note: Note, spot: QPoint, adding: bool) -> None:
        state = self.state
        if adding:
            state.selection ^= {note}
        elif note not in state.selection:
            state.selection = frozenset({note})
        self.selected.emit()
        self.heard.emit(note.pitch, note.at)
        if note not in state.selection:
            return
        end = state.x(note.end + state.shift)
        wide = note.length * state.zoom >= 3 * _EDGE
        self._drag = "size" if wide and end - spot.x() <= _EDGE else "move"
        self._from = note.at, note.pitch
        self._before = tuple(sorted(state.selection))
        self.length = note.length

    def _start_note(self, tick: float, pitch: int) -> None:
        state = self.state
        if self.channel_to_draw is None:
            return
        note = Note(self._snapped(tick, down=True), max(SHORTEST, self.length), pitch)
        self._drag, self._from = "draw", (note.at, pitch)
        state.selection, state.moved = frozenset(), (note,)
        self.heard.emit(pitch, note.at)

    def _press_nothing(self, tick: float, pitch: int, adding: bool) -> None:
        state = self.state
        if not adding:
            for number, channel in enumerate(state.channels):
                there = tick + state.shift
                if channel and state.others and self._note_at(number, there, pitch):
                    self.channel_wanted.emit(number)
                    return
        self._drag = "band"
        self._kept = state.selection if adding else frozenset()
        state.selection = self._kept
        self.selected.emit()

    def _press_lane(self, spot: QPoint) -> None:
        state = self.state
        if state.channel is None:
            return
        place = change_at(state.channel.changes, state, spot.x(), state.chosen)
        state.chosen = place
        if place is not None and state.channel.changes[place].code != AGAIN:
            self._drag = "change"
        self.change_chosen.emit(place)
        self.viewport().update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        spot = event.position().toPoint()
        if self._drag:
            self._follow(spot)
        else:
            self._show_shape(spot)

    def _drag_to(self, spot: QPoint) -> None:
        state = self.state
        if self._drag in ("cursor", "range"):
            self._drag_part(spot)
            return
        if self._drag == "change":
            if state.dragged is not None or abs(spot.x() - self._pressed.x()) > 3:
                limit = max(0, state.channel.length)
                state.dragged = min(limit, self._snapped(state.tick(spot.x())))
        elif self._drag == "band":
            state.band = QRect(self._pressed, spot).normalized()
            state.selection = self._kept | self._in_band(state.band)
        else:
            self._drag_notes(spot)
        self.viewport().update()

    def _drag_part(self, spot: QPoint) -> None:
        """Along the ruler. This chooses whole beats in all channels."""
        if self._drag == "cursor" and abs(spot.x() - self._pressed.x()) < 5:
            return
        self._drag = "range"
        places = sorted(max(0.0, self.state.tick(x)) for x in (self._pressed.x(), spot.x()))
        start, end = int(places[0] // QUARTER) * QUARTER, -int(-places[1] // QUARTER) * QUARTER
        self.state.selection = frozenset()
        self.set_cursor(start)
        self.set_part((start, max(end, start + QUARTER)))

    def _drag_notes(self, spot: QPoint) -> None:
        state = self.state
        tick, pitch = self._place(spot)
        if self._drag == "draw":
            note = state.moved[0]
            if abs(spot.x() - self._pressed.x()) > 4:
                end = max(note.at + state.snap, self._snapped(tick))
                note = replace(note, length=end - note.at)
            state.moved = (replace(note, pitch=max(0, min(PITCHES - 1, pitch))),)
            return
        if state.moved is None and (spot - self._pressed).manhattanLength() < 4:
            return
        away = tick - (state.tick(self._pressed.x()) - state.shift)
        steps = round(away / state.snap) * state.snap
        if self._drag == "size":
            state.moved = tuple(
                replace(n, length=max(SHORTEST, n.length + steps)) for n in self._before
            )
            return
        steps = max(steps, -self._before[0].at)
        if state.channel.again is not None:
            # A channel that repeats does not get longer, so notes would be lost after its end.
            room = state.channel.length - max(note.end for note in self._before)
            steps = min(steps, max(0, room) // state.snap * state.snap)
        up = pitch - self._from[1]
        pitches = [note.pitch for note in self._before]
        up = max(-min(pitches), min(PITCHES - 1 - max(pitches), up))
        state.moved = tuple(
            replace(note, at=note.at + steps, pitch=note.pitch + up) for note in self._before
        )

    def _in_band(self, band: QRect) -> frozenset[Note]:
        state = self.state
        if state.channel is None:
            return frozenset()
        start, end = state.tick(band.left()) - state.shift, state.tick(band.right()) - state.shift
        low, high = state.pitch(band.bottom()), state.pitch(band.top())
        notes = state.seen(state.active, start, max(end, start + 1))
        return frozenset(note for note in notes if low <= note.pitch <= high)

    def _show_shape(self, spot: QPoint) -> None:
        state, shape = self.state, Qt.CursorShape.ArrowCursor
        if spot.x() >= KEYS and spot.y() >= TOP and state.channel:
            self._find_shift(spot)
            tick, pitch = self._place(spot)
            note = self._note_at(state.active, tick, pitch)
            if note:
                near = state.x(note.end + state.shift) - spot.x() <= _EDGE
                wide = note.length * state.zoom >= 3 * _EDGE
                shapes = Qt.CursorShape
                shape = shapes.SizeHorCursor if near and wide else shapes.SizeAllCursor
            elif self.tool == DRAW:
                shape = Qt.CursorShape.CrossCursor
        self.viewport().setCursor(shape)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        drag, state = self._drag, self.state
        moved, dragged = state.moved, state.dragged
        band = state.band
        self._drop_drag()
        if drag == "band" and band is None:
            # A click puts the mark there, and that is where notes are pasted.
            self.set_cursor(self._snapped(state.tick(self._pressed.x()), down=True))
        elif drag == "band":
            self.selected.emit()
        elif drag == "change" and dragged is not None:
            self.change_moved.emit(state.chosen, dragged)
        elif drag == "draw" and moved:
            self.length = moved[0].length
            self._put((), moved, "Draw a note")
        elif drag in ("move", "size") and moved is not None and moved != self._before:
            name = "Move notes" if drag == "move" else "Change the length of notes"
            self._put(self._before, moved, name)
        self.viewport().update()

    # Changing

    def _put(self, old, new, name: str) -> None:
        """Ask for a change, with the new notes selected once it is made."""
        state, channel = self.state, self.channel_to_draw
        changed = put_notes(channel, set(old), new)
        if changed == channel:
            return
        now = frozenset(new)
        state.selection = frozenset(n for n in changed.notes if n in now or (n.at, n.pitch) in
                                    {(one.at, one.pitch) for one in now})  # fmt: skip
        self.edited.emit(changed, name)
        self.selected.emit()

    def remove_notes(self) -> None:
        if self.state.part:
            self.measures_wanted.emit("clear")
        elif self.state.selection:
            self._put(self.state.selection, (), "Remove notes")

    def select_all(self) -> None:
        self.state.part = None
        self.state.selection = frozenset(self.state.channel.notes if self.state.channel else ())
        self.viewport().update()
        self.selected.emit()

    def copy(self) -> None:
        if self.state.part:
            self._copied = ()
            self.measures_wanted.emit("copy")
        elif self.state.selection:
            self._copied = tuple(sorted(self.state.selection))

    @property
    def can_paste(self) -> bool:
        return bool(self._copied) and self.channel_to_draw is not None

    def paste(self) -> None:
        """Put the copied notes at the mark, and the mark after them.

        In a part that is heard again they go to the place that it repeats.
        """
        if not self._copied:
            self.measures_wanted.emit("paste")
        if not self.can_paste:
            return
        channel = self.channel_to_draw
        first = self._copied[0].at // self.state.snap * self.state.snap
        cursor = self.state.cursor
        real = real_time(channel, cursor)
        away = 0 if real is None else cursor - real
        shift = cursor - away - first
        new = [replace(note, at=note.at + shift) for note in self._copied]
        last = channel.length - SHORTEST
        fits = [n for n in new if channel.again is None or n.at <= last]
        self._put((), fits, "Paste notes")
        if fits:
            self.set_cursor(self._snapped(max(note.end for note in fits) + away))
        if len(fits) < len(new):
            self.left_out.emit(len(new) - len(fits), len(new))

    def shift_notes(self, ticks: int, pitches: int) -> None:
        notes = self.state.selection
        if not notes:
            return
        new = [replace(n, at=n.at + ticks, pitch=n.pitch + pitches) for n in notes]
        channel = self.state.channel
        end = None if channel.again is None else channel.length
        if all(n.at >= 0 and 0 <= n.pitch < PITCHES and (end is None or n.end <= end) for n in new):
            self._put(notes, new, "Move notes")

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        far = bool(event.modifiers() & (_Held.ControlModifier | _Held.ShiftModifier))
        steps = {
            Qt.Key.Key_Up: (0, 12 if far else 1), Qt.Key.Key_Down: (0, -12 if far else -1),
            Qt.Key.Key_Left: (-self.state.snap, 0), Qt.Key.Key_Right: (self.state.snap, 0),
        }  # fmt: skip
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.remove_notes()
        elif event.key() == Qt.Key.Key_Escape and (
            self.state.selection or self.state.part or self._drag
        ):
            self.state.selection, self.state.part = frozenset(), None
            self._drop_drag()
            self.viewport().update()
            self.selected.emit()
        elif event.matches(_KEYS.SelectAll):
            self.select_all()
        elif event.matches(_KEYS.Copy):
            self.copy()
        elif event.matches(_KEYS.Cut):
            self.copy()
            self.remove_notes()
        elif event.matches(_KEYS.Paste):
            self.paste()
        elif event.key() in steps and self.state.selection:
            self.shift_notes(*steps[event.key()])
        else:
            super().keyPressEvent(event)
