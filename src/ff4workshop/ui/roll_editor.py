"""The piano roll with its tools: the channels, drawing, the grid and how full the song is."""

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.codecs.song import Channel
from ff4workshop.services.sound.changes import clock_text
from ff4workshop.ui.fields import ElidedLabel
from ff4workshop.ui.kit import COLORS, L, M, S, WindowState, mark, set_margins
from ff4workshop.ui.piano_roll import DRAW, SELECT, PianoRoll
from ff4workshop.ui.roll_picture import COLOURS

_SNAPS = (
    ("Quarter notes", 48), ("Eighth notes", 24), ("16th notes", 12), ("32nd notes", 6),
    ("Triplets of a half", 32), ("Triplets of a quarter", 16), ("Triplets of an eighth", 8),
    ("Triplets of a 16th", 4), ("Smallest", 3),
)  # fmt: skip
_CHANNELS, _BEATS = 8, 4


class RollEditor(QWidget):
    channel_chosen = Signal(int)
    channel_added = Signal(int)
    channel_removed = Signal(int)
    silent_changed = Signal(int)
    """The channels that should not be heard, one bit each."""
    beats_changed = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self._state = WindowState("roll")
        self.roll = PianoRoll()
        self.buttons: list[QToolButton] = []
        self.checks: list[QCheckBox] = []
        self._cells: list[QWidget] = []
        self._group = QButtonGroup(self)
        # These two are shown with the settings of the channel.
        self.only = QPushButton("Hear only this", autoDefault=False)
        self.only.setToolTip("Turn all other channels off, or all of them on again")
        self.unused = QPushButton("Remove channel", autoDefault=False)
        self.select = QPushButton("Select", autoDefault=False, checkable=True, checked=True)
        self.select.setToolTip(
            "Choose and move notes, or drag around several (V). Their right end stretches them"
        )
        self.draw = QPushButton("Draw", autoDefault=False, checkable=True)
        self.draw.setToolTip("Click to add a note, and drag to make it longer (B)")
        self.grid = QComboBox(toolTip="Notes start and end on this grid")
        for name, ticks in _SNAPS:
            self.grid.addItem(name, ticks)
        self.beats = QSpinBox(minimum=1, maximum=16, value=4)
        self.beats.setSuffix(" beats")
        self.beats.setToolTip("Quarter notes in a measure. This is only for the lines here")
        self.others = QCheckBox("Other channels", checked=True)
        self.others.setToolTip("Also show the notes of the other channels")
        self.out = QToolButton(text="−", toolTip="Zoom out (Ctrl+wheel)")
        self.into = QToolButton(text="+", toolTip="Zoom in (Ctrl+wheel)")
        self.measures = QPushButton("Measures", autoDefault=False)
        self.measures.setToolTip("Copy, insert or remove measures in all channels at once")
        self.meter = QProgressBar(textVisible=False)
        self.meter.setMaximumWidth(120)
        self.room = mark(QLabel(), role="hint")
        self.hint = mark(ElidedLabel(), role="hint")
        self._build()
        self._connect()

    def _build(self) -> None:
        channels = set_margins(QHBoxLayout(), 0, S)
        for number in range(_CHANNELS):
            cell = QWidget()
            row = set_margins(QHBoxLayout(cell), 0, S)
            button = QToolButton(checkable=True)
            button.setIconSize(QSize(18, 18))
            button.setAccessibleName(f"Channel {number + 1}")
            check = QCheckBox(checked=True, toolTip="Hear this channel")
            check.setAccessibleName(f"Hear channel {number + 1}")
            row.addWidget(button)
            row.addWidget(check)
            channels.addWidget(cell)
            self._group.addButton(button, number)
            self.buttons.append(button)
            self.checks.append(check)
            self._cells.append(cell)
        channels.addStretch(1)
        channels.addWidget(self.measures)
        tools = set_margins(QHBoxLayout(), 0, M)
        group = QButtonGroup(self)
        for button in (self.select, self.draw):
            group.addButton(button)
            tools.addWidget(button)
        for widget in (self.grid, self.beats, self.others):
            tools.addWidget(widget)
        tools.addStretch(1)
        tools.addWidget(self.out)
        tools.addWidget(self.into)
        below = set_margins(QHBoxLayout(), 0, M)
        below.addWidget(self.hint, 1)
        below.addWidget(self.room)
        below.addWidget(self.meter)
        column = set_margins(QVBoxLayout(self), 0, M)
        column.addLayout(channels)
        column.addLayout(tools)
        column.addWidget(self.roll, 1)
        column.addLayout(below)
        column.setSpacing(M)
        tools.setContentsMargins(0, 0, 0, L - M)

    def _connect(self) -> None:
        self._group.idClicked.connect(self._choose)
        self.roll.channel_wanted.connect(self._choose)
        for check in self.checks:
            check.clicked.connect(lambda: self.silent_changed.emit(self.silent))
        self.only.clicked.connect(self._hear_only)
        self.unused.clicked.connect(self._add_or_remove)
        self.select.toggled.connect(self._show_tool)
        self.grid.activated.connect(self._set_grid)
        self.beats.valueChanged.connect(self._set_beats)
        self.others.toggled.connect(self.roll.set_others)
        self.out.clicked.connect(lambda: self.roll.zoom(-1))
        self.into.clicked.connect(lambda: self.roll.zoom(1))
        self.roll.selected.connect(self._show_hint)
        self.roll.left_out.connect(self._say_left_out)
        self.grid.setCurrentIndex(self.grid.findData(self._state.value("grid", 24, int)))
        self._set_grid()
        self._show_hint()

    # Showing

    @property
    def active(self) -> int:
        return self.roll.state.active

    @property
    def silent(self) -> int:
        return sum(1 << i for i, check in enumerate(self.checks) if not check.isChecked())

    @property
    def view(self) -> tuple:
        """Everything about how a song is shown, to show it like that again."""
        state = self.roll.state
        return (state.zoom, state.left, state.top, state.active, state.cursor, state.beats,
                self.silent)  # fmt: skip

    def set_view(self, view: tuple) -> None:
        zoom, left, top, active, cursor, beats, silent = view
        self.roll.set_active(active)
        self.buttons[active].setChecked(True)
        self.beats.setValue(beats)
        for number, check in enumerate(self.checks):
            check.setChecked(not silent >> number & 1)
        self.roll.set_zoom(zoom)
        self.roll.horizontalScrollBar().setValue(left)
        self.roll.verticalScrollBar().setValue(top)
        self.roll.set_cursor(cursor)
        self._show_channel()

    def show_tune(self, channels: tuple, names: list[str], room: tuple[int, int], *, song: bool,
                  new: bool, blank: Channel | None = None) -> None:  # fmt: skip
        """Show the channels, their instruments, and how many bytes there are."""
        self.roll.blank = blank
        self.roll.show_channels(channels, new=new)
        if new:
            for check in self.checks:
                check.setChecked(True)
            self.beats.setValue(_BEATS)
        for number, cell in enumerate(self._cells):
            there = number < len(channels)
            cell.setVisible(there)
            if there:
                used = channels[number] is not None
                self.checks[number].setEnabled(used)
                self.buttons[number].setIcon(_badge(number, used))
                self.buttons[number].setToolTip(f"Channel {number + 1}: {names[number]}")
        self.buttons[self.active].setChecked(True)
        used, most = room
        self.meter.setRange(0, most)
        self.meter.setValue(min(used, most))
        self.room.setText(f"{'Song' if song else 'All sounds'}: {used:,} of {most:,} bytes")
        self._show_channel()

    def _choose(self, number: int) -> None:
        self.buttons[number].setChecked(True)
        self.roll.set_active(number)
        self.roll.show_notes()
        self._show_channel()
        self.channel_chosen.emit(number)

    def _show_channel(self) -> None:
        used = self.roll.state.channel is not None
        self.unused.setText("Remove channel" if used else "Add channel")
        others = sum(one is not None for one in self.roll.state.channels)
        self.unused.setEnabled(not used or others > 1)
        self.unused.setToolTip(
            "Remove this channel with its notes" if self.unused.isEnabled() and used
            else "It is the only one" if used
            else "Use this channel too"
        )  # fmt: skip
        self.only.setEnabled(used)
        self._show_hint()

    def _add_or_remove(self) -> None:
        used = self.roll.state.channel is not None
        (self.channel_removed if used else self.channel_added).emit(self.active)

    def _hear_only(self) -> None:
        alone = all(c.isChecked() == (i == self.active) for i, c in enumerate(self.checks))
        for number, check in enumerate(self.checks):
            check.setChecked(alone or number == self.active)
        self.silent_changed.emit(self.silent)

    def set_tool(self, tool: int) -> None:
        (self.draw if tool == DRAW else self.select).setChecked(True)

    def _show_tool(self) -> None:
        self.roll.tool = SELECT if self.select.isChecked() else DRAW
        self._show_hint()

    def _show_hint(self) -> None:
        state = self.roll.state
        count = len(state.selection)
        if state.part:
            first, last = (clock_text(at, state.beats) for at in state.part)
            text = f"{first} to {last} in all channels. Ctrl+C copies, Measures has more."
        elif state.channel is None and self.roll.tool == DRAW:
            text = "This channel is not used yet. Click to write in it."
        elif state.channel is None:
            text = "This channel is not used yet. Choose Draw to write in it."
        elif count:
            notes = "1 note" if count == 1 else f"{count} notes"
            text = f"{notes} chosen. Arrow keys move, Del removes, Ctrl+C and Ctrl+V copy."
        elif self.roll.tool == DRAW:
            text = "Click to add a note. A right-click removes one."
        else:
            text = "Drag around notes, or along the numbers to choose measures."
        mark(self.hint, role="hint")
        self.hint.setText(text)

    def _say_left_out(self, count: int, total: int) -> None:
        notes = "1 note" if count == 1 else f"{count} of {total} notes"
        mark(self.hint, role="error")
        self.hint.setText(f"{notes} left out, after the end. Add measures first.")

    def _set_grid(self) -> None:
        self.roll.set_grid(snap=self.grid.currentData())
        self._state.set_value("grid", self.grid.currentData())

    def _set_beats(self, beats: int) -> None:
        self.roll.set_grid(beats=beats)
        self.beats_changed.emit(beats)


def _badge(number: int, used: bool) -> QIcon:
    """The number of a channel on its colour. An unused one has no colour."""
    size = 18
    picture = QPixmap(size * 2, size * 2)
    picture.setDevicePixelRatio(2)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen if used else QColor(COLORS["border_hi"]))
    if used:
        painter.setBrush(QColor(COLOURS[number]))
    painter.drawRoundedRect(QRectF(0.5, 0.5, size - 1, size - 1), 3, 3)
    painter.setPen(QColor("#16181b" if used else COLORS["text_dim"]))
    font = painter.font()
    font.setPixelSize(13)
    font.setBold(used)
    painter.setFont(font)
    painter.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, str(number + 1))
    painter.end()
    return QIcon(picture)
