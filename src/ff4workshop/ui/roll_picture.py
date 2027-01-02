"""Draws a piano roll: the keys, the grid, the notes of all channels and the commands."""

from bisect import bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from PySide6.QtCore import QLineF, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF

from ff4workshop.codecs.song import AGAIN, QUARTER, Change, Channel, Note
from ff4workshop.services.sound.score import repeated
from ff4workshop.ui.kit import ACCENT, COLORS

KEYS, RULER, LANE = 52, 22, 20
TOP = RULER + LANE
PITCHES = 128
COLOURS = ("#5b9bff", "#f0883e", "#3fb950", "#e06ac0", "#d8b93b", "#39c5cf", "#a987ff", "#f1695f")
_BLACK = {1, 3, 6, 8, 10}
_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_CLOSEST = 7
"""Pixels between two lines of the grid."""


def pitch_name(pitch: int) -> str:
    return f"{_NAMES[pitch % 12]}{pitch // 12 - 1}"


@dataclass
class RollState:
    """What a piano roll shows. Times are in ticks."""

    channels: Sequence[Channel | None] = ()
    active: int = 0
    others: bool = True
    selection: frozenset[Note] = frozenset()
    moved: tuple[Note, ...] | None = None
    """The notes that are being dragged, in place of the selection."""
    shift: int = 0
    """How much later the dragged notes are shown too, in a part that repeats."""
    chosen: int | None = None
    """The chosen command."""
    dragged: int | None = None
    """The time that the chosen command is dragged to."""
    cursor: int = 0
    playhead: int | None = None
    snap: int = 24
    beats: int = 4
    zoom: float = 0.75
    row: int = 12
    left: int = 0
    top: int = 0
    band: QRect | None = None
    part: tuple[int, int] | None = None
    """The measures that are chosen in all channels."""
    _starts: dict[int, list[int]] = field(default_factory=dict)

    @property
    def channel(self) -> Channel | None:
        return self.channels[self.active] if self.active < len(self.channels) else None

    @property
    def length(self) -> int:
        return max((channel.length for channel in self.channels if channel), default=0)

    def show(self, channels: Sequence[Channel | None]) -> None:
        self.channels = channels
        self._starts = {}

    def x(self, tick: float) -> float:
        return KEYS + tick * self.zoom - self.left

    def y(self, pitch: int) -> int:
        return TOP + (PITCHES - 1 - pitch) * self.row - self.top

    def tick(self, x: float) -> float:
        return (x - KEYS + self.left) / self.zoom

    def pitch(self, y: float) -> int:
        return PITCHES - 1 - int((y - TOP + self.top) // self.row)

    def seen(self, number: int, start: float, end: float) -> Iterable[Note]:
        """The notes of a channel between two times."""
        notes = self.channels[number].notes
        starts = self._starts.get(number)
        if starts is None:
            starts = self._starts[number] = [note.at for note in notes]
        first = max(0, bisect_right(starts, start) - 1)
        for note in notes[first:]:
            if note.at >= end:
                return
            if note.end > start:
                yield note


def paint(painter: QPainter, state: RollState, area: QRect, size: QRect) -> None:
    """Draw what is in the area. The size is that of the whole view."""
    painter.fillRect(area, QColor(COLORS["field"]))
    inside = QRect(KEYS, TOP, size.width() - KEYS, size.height() - TOP)
    painter.setClipRect(area & inside)
    _grid(painter, state, area & inside)
    _notes(painter, state, area & inside)
    painter.setClipRect(area & QRect(KEYS, 0, size.width() - KEYS, TOP))
    _ruler(painter, state, size)
    _lane(painter, state, size)
    painter.setClipRect(area & QRect(KEYS, 0, size.width() - KEYS, size.height()))
    _marks(painter, state, size)
    painter.setClipRect(area & QRect(0, 0, KEYS, size.height()))
    _keys(painter, state, size)


def _step(state: RollState) -> int:
    """Ticks between two lines, so that they are not too close."""
    step = state.snap
    for wider in (QUARTER, QUARTER * state.beats, QUARTER * state.beats * 4):
        if step * state.zoom >= _CLOSEST:
            break
        step = wider
    return step


def _grid(painter: QPainter, state: RollState, area: QRect) -> None:
    dark, line = QColor(COLORS["window"]), QColor(COLORS["border"])
    first, last = state.pitch(area.bottom()), state.pitch(area.top())
    for pitch in range(max(0, first), min(PITCHES - 1, last) + 1):
        y = state.y(pitch)
        if pitch % 12 in _BLACK:
            painter.fillRect(area.left(), y, area.width(), state.row, dark)
        if pitch % 12 == 0:
            painter.fillRect(area.left(), y + state.row - 1, area.width(), 1, line)
    step, measure = _step(state), QUARTER * state.beats
    tick = max(0, int(state.tick(area.left())) // step * step)
    thin, middle = QColor(COLORS["border"]), QColor(COLORS["border_hi"])
    thin.setAlpha(110)
    while (x := state.x(tick)) <= area.right():
        colour = middle if tick % measure == 0 else line if tick % QUARTER == 0 else thin
        painter.fillRect(QRectF(x, area.top(), 1, area.height()), colour)
        tick += step
    channel = state.channel
    end = state.x(channel.length if channel else 0)
    if end < area.right():
        shade = QColor(COLORS["window"])
        shade.setAlpha(120)
        painter.fillRect(QRectF(end, area.top(), area.right() + 1 - end, area.height()), shade)


def _notes(painter: QPainter, state: RollState, area: QRect) -> None:
    start, end = state.tick(area.left()), state.tick(area.right()) + 1
    if state.others:
        for number, channel in enumerate(state.channels):
            if channel and number != state.active:
                colour = QColor(COLOURS[number])
                colour.setAlpha(80)
                for note in state.seen(number, start, end):
                    _note(painter, state, note, colour)
    channel = state.channel
    if channel is None:
        return
    colour = QColor(COLOURS[state.active])
    ghost = QColor(colour)
    ghost.setAlpha(120)
    for note in repeated(channel, int(start), int(end)):
        _note(painter, state, note, ghost)
    hidden = state.selection if state.moved is not None else ()
    for note in state.seen(state.active, start, end):
        if note not in hidden:
            chosen = note in state.selection
            _note(painter, state, note, colour, edge=True, chosen=chosen)
    for note in state.moved or ():
        for shift in {0, state.shift}:
            shown = Note(note.at + shift, note.length, note.pitch)
            _note(painter, state, shown, colour, edge=True, chosen=True)


def _note(painter: QPainter, state: RollState, note: Note, colour: QColor, *,
          edge: bool = False, chosen: bool = False) -> None:  # fmt: skip
    left = state.x(note.at)
    width = max(2.0, note.length * state.zoom - 1)
    box = QRectF(left + 1, state.y(note.pitch) + 1, width - 0.5, state.row - 2)
    painter.fillRect(box, QColor("#ffffff") if chosen else colour)
    if chosen and width > 5:
        painter.fillRect(box.adjusted(1.5, 1.5, -1.5, -1.5), colour)
    elif edge and width > 8:
        painter.fillRect(QRectF(box.right() - 2, box.top(), 2, box.height()), colour.darker(150))


def _ruler(painter: QPainter, state: RollState, size: QRect) -> None:
    painter.fillRect(KEYS, 0, size.width() - KEYS, RULER, QColor(COLORS["panel"]))
    measure = QUARTER * state.beats
    step = measure
    while step * state.zoom < 34:
        step *= 2
    tick = max(0, int(state.tick(KEYS)) // step * step)
    while (x := state.x(tick)) < size.width():
        painter.fillRect(QRectF(x, 0, 1, RULER), QColor(COLORS["border_hi"]))
        painter.setPen(QColor(COLORS["text_dim"]))
        painter.drawText(QPointF(x + 5, RULER - 7), str(tick // measure + 1))
        tick += step


def _lane(painter: QPainter, state: RollState, size: QRect) -> None:
    painter.fillRect(KEYS, RULER, size.width() - KEYS, LANE, QColor(COLORS["window"]))
    painter.fillRect(KEYS, TOP - 1, size.width() - KEYS, 1, QColor(COLORS["border_hi"]))
    channel = state.channel
    if channel is None:
        return
    last = -100.0
    for place, change in enumerate(channel.changes):
        x = state.x(change.at)
        if x < KEYS - 10 or x > size.width() + 10:
            continue
        if change.code != AGAIN and x - last >= 3:
            _mark(painter, x, QColor(COLORS["text_dim"]))
            last = x
        if place == state.chosen:
            at = state.dragged if state.dragged is not None else change.at
            _mark(painter, state.x(at), QColor(ACCENT))


def _mark(painter: QPainter, x: float, colour: QColor) -> None:
    y = RULER + 4
    shape = [(x, y), (x + 5, y + 5), (x, y + 10), (x - 5, y + 5)]
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(colour)
    painter.drawPolygon(QPolygonF([QPointF(*point) for point in shape]))
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)


def change_at(changes: Sequence[Change], state: RollState, x: float, now: int | None) -> int | None:
    """The command at a place of the lane. Several at one time are reached one after another."""
    near = [i for i, one in enumerate(changes) if abs(state.x(one.at) - x) <= 6]
    if not near:
        return None
    if now in near:
        return near[(near.index(now) + 1) % len(near)]
    return near[0]


def _marks(painter: QPainter, state: RollState, size: QRect) -> None:
    channel = state.channel
    if channel is not None:
        colour = QColor(COLOURS[state.active])
        if channel.again is not None:
            _line(painter, state.x(channel.again), size, colour, "Repeats from here", dashed=True)
        text = "Goes back" if channel.again is not None else "Ends"
        _line(painter, state.x(channel.length), size, colour, text)
    if state.part is not None:
        fill = QColor(ACCENT)
        left, right = map(state.x, state.part)
        for top, height, strength in ((0, RULER, 110), (RULER, size.height() - RULER, 28)):
            fill.setAlpha(strength)
            painter.fillRect(QRectF(left, top, right - left, height), fill)
    cursor = state.x(state.cursor)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(COLORS["text"]))
    painter.drawPolygon(QPolygonF([QPointF(cursor - 5, 0), QPointF(cursor + 6, 0),
                                   QPointF(cursor + 0.5, 7)]))  # fmt: skip
    painter.fillRect(QRectF(cursor, TOP, 1, size.height()), QColor(COLORS["text_dim"]))
    if state.playhead is not None:
        painter.fillRect(QRectF(state.x(state.playhead), 0, 2, size.height()), QColor(ACCENT))
    if state.band is not None:
        fill = QColor(ACCENT)
        fill.setAlpha(50)
        painter.setPen(QColor(ACCENT))
        painter.setBrush(fill)
        painter.drawRect(state.band)


def _line(painter: QPainter, x: float, size: QRect, colour: QColor, text: str, *,
          dashed: bool = False) -> None:  # fmt: skip
    pen = QPen(colour)
    if dashed:
        pen.setStyle(Qt.PenStyle.DashLine)
    painter.setPen(pen)
    painter.drawLine(QLineF(x, RULER, x, size.height()))
    painter.drawText(QPointF(x + 5, size.height() - 6), text)


def _keys(painter: QPainter, state: RollState, size: QRect) -> None:
    painter.fillRect(0, 0, KEYS, size.height(), QColor(COLORS["panel"]))
    first, last = max(0, state.pitch(size.height())), min(PITCHES - 1, state.pitch(TOP))
    for pitch in range(first, last + 1):
        y = max(TOP, state.y(pitch))
        height = state.y(pitch) + state.row - y
        black = pitch % 12 in _BLACK
        width = KEYS * 6 // 10 if black else KEYS - 1
        painter.fillRect(0, y, width, height - 1, QColor("#25282d" if black else "#c9ccd1"))
        if pitch % 12 == 0 and state.y(pitch) >= TOP - 2:
            painter.setPen(QColor("#22252a"))
            box = QRect(0, state.y(pitch) - 2, KEYS - 5, state.row + 3)
            flags = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            painter.drawText(box, flags, pitch_name(pitch))
    painter.fillRect(0, 0, KEYS, TOP, QColor(COLORS["panel"]))
    painter.fillRect(KEYS - 1, 0, 1, size.height(), QColor(COLORS["border_hi"]))
