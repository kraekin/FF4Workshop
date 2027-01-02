"""Makes a song from a MIDI file: its parts, their instruments, and what is used of it."""

from dataclasses import replace

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.codecs.song import SONG_ROOM
from ff4workshop.services.sound.arrange import (
    GRIDS,
    Choice,
    Plan,
    Result,
    arrange,
    guess_choice,
    guess_grid,
    measures,
)
from ff4workshop.services.sound.instruments import Instruments
from ff4workshop.services.sound.memory import EFFECT_ROOM
from ff4workshop.services.sound.midi import Midi, Part
from ff4workshop.ui.entry_fields import new_form
from ff4workshop.ui.fields import ElidedLabel, SearchCombo, narrow_combo
from ff4workshop.ui.kit import XL, L, M, S, Worker, mark, run_in_thread, set_margins
from ff4workshop.ui.listening import listener, play_icon

_OCTAVES = 4


class _Row:
    """What to do with one part."""

    def __init__(self, part: Part, number: int, choice: Choice, instruments: Instruments) -> None:
        self.is_drums = part.is_drums
        name = part.name or ("Drums" if part.is_drums else f"Part {number + 1}")
        self.used = QCheckBox(checked=True)
        self.used.setAccessibleName(f"Use {name}")
        self.name = ElidedLabel(name)
        self.name.setToolTip(name)
        self.count = mark(QLabel(f"{len(part.notes):,}"), role="hint")
        self.instrument = SearchCombo()
        numbers = instruments.numbers
        self.instrument.set_names([instruments.name(n) for n in numbers], numbers)
        self.instrument.show_value(choice.instrument)
        self.octaves = QSpinBox(minimum=-_OCTAVES, maximum=_OCTAVES)
        self.octaves.setToolTip(
            "Play the part this many octaves higher or lower. Notes that are too high for the "
            "sound chip are played an octave lower"
        )
        self.drums = mark(QLabel("Each drum has its own"), role="hint")
        self.drums.setVisible(part.is_drums)
        self.instrument.setVisible(not part.is_drums)
        self.octaves.setVisible(not part.is_drums)
        self.listen = QPushButton(autoDefault=False)
        self.listen.setToolTip("Hear only this part")
        self.listen.setAccessibleName(f"Hear only {name}")

    @property
    def choice(self) -> Choice:
        number = self.instrument.currentData()
        plain = Choice(self.used.isChecked())
        if self.is_drums or number is None:
            return plain
        return Choice(self.used.isChecked(), number, self.octaves.value())

    def show_used(self) -> None:
        for widget in (self.instrument, self.octaves, self.name, self.drums):
            widget.setEnabled(self.used.isChecked())


class MidiDialog(QDialog):
    def __init__(self, parent: QWidget, instruments: Instruments, midi: Midi, name: str) -> None:
        super().__init__(parent)
        self.setWindowTitle("Import a MIDI file")
        self._instruments, self._midi = instruments, midi
        self._worker: Worker | None = None
        self._closed = False
        self._made: tuple[Plan, Result, str] | None = None
        """What came out, and why the game cannot have it."""
        self.result_song: Result | None = None
        self.name = QLineEdit(name)
        self.rows = [
            _Row(part, i, guess_choice(part), instruments) for i, part in enumerate(midi.parts)
        ]
        self.grid = narrow_combo()
        self.grid.setToolTip("Notes are moved to these times. Finer ones need more room")
        self.first, self.last = QSpinBox(), QSpinBox()
        self.repeat = QCheckBox("Repeats for ever, from measure", checked=True)
        self.again = QSpinBox()
        self.loudness = QCheckBox("Keep how loud each note is", checked=True)
        self.loudness.setToolTip("Without it a part has one volume, and the song needs less room")
        self.listen = QPushButton("Listen", autoDefault=False)
        self._icons = play_icon(False), play_icon(True)
        self.room = QLabel(wordWrap=True)
        self.problem = mark(QLabel(wordWrap=True), role="error")
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        role = QDialogButtonBox.ButtonRole.AcceptRole
        self.accept_button = self.buttons.addButton("Import song", role)
        self.accept_button.setDefault(True)
        self.accept_button.setMinimumWidth(140)
        self._timer = QTimer(self, singleShot=True, interval=150)
        self._timer.timeout.connect(self._make)
        self._fill()
        self._build()
        self._connect()
        self._show()
        self._make()

    def _fill(self) -> None:
        for value, name in GRIDS:
            self.grid.addItem(name, value)
        self.grid.setCurrentIndex(self.grid.findData(guess_grid(self._midi)))
        count = measures(self._midi)
        for spin, value in ((self.first, 1), (self.last, count), (self.again, 1)):
            spin.setRange(1, count)
            spin.setValue(value)
            spin.setKeyboardTracking(False)

    def _build(self) -> None:
        form = new_form()
        form.addRow("Name", self.name)
        form.addRow("Rhythm", self.grid)
        used = set_margins(QHBoxLayout(), 0, M)
        for widget in (self.first, QLabel("to"), self.last):
            used.addWidget(widget)
        used.addStretch(1)
        form.addRow("Measures", used)
        again = set_margins(QHBoxLayout(), 0, M)
        again.addWidget(self.repeat)
        again.addWidget(self.again)
        again.addStretch(1)
        form.addRow("", again)
        form.addRow("", self.loudness)
        row = set_margins(QHBoxLayout(), 0, M)
        row.addWidget(self.listen)
        row.addWidget(self.room, 1)
        layout = set_margins(QVBoxLayout(self), XL, L)
        layout.addWidget(self._build_parts(), 1)
        layout.addLayout(form)
        layout.addLayout(row)
        layout.addWidget(self.problem)
        layout.addWidget(self.buttons)
        self.setMinimumSize(600, 560)
        self.resize(700, 760)

    def _build_parts(self) -> QScrollArea:
        inside = QWidget()
        grid = set_margins(QGridLayout(inside), 0, M)
        grid.setContentsMargins(0, 0, M, S)
        for column, text in enumerate(("Use", "Part", "Notes", "Instrument", "Octaves")):
            grid.addWidget(mark(QLabel(text), role="hint"), 0, column)
        for i, row in enumerate(self.rows, 1):
            grid.addWidget(row.used, i, 0)
            grid.addWidget(row.name, i, 1)
            grid.addWidget(row.count, i, 2)
            grid.addWidget(row.drums, i, 3, 1, 2)
            grid.addWidget(row.instrument, i, 3)
            grid.addWidget(row.octaves, i, 4)
            grid.addWidget(row.listen, i, 5)
        grid.setColumnStretch(1, 2)
        grid.setColumnStretch(3, 3)
        grid.setRowStretch(len(self.rows) + 1, 1)
        area = QScrollArea(widgetResizable=True, frameShape=QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(inside)
        return area

    def _connect(self) -> None:
        for number, row in enumerate(self.rows):
            row.used.toggled.connect(lambda _, row=row: (row.show_used(), self._changed()))
            row.instrument.activated.connect(lambda _: self._changed())
            row.octaves.valueChanged.connect(lambda _: self._changed())
            row.listen.clicked.connect(lambda _, number=number: self._listen(number))
        self.grid.activated.connect(lambda _: self._changed())
        for spin in (self.first, self.last, self.again):
            spin.valueChanged.connect(lambda _: self._changed())
        self.repeat.toggled.connect(lambda _: self._changed())
        self.loudness.toggled.connect(lambda _: self._changed())
        self.listen.clicked.connect(lambda: self._listen(None))
        listener().changed.connect(self._show)
        self.buttons.accepted.connect(self._accept)
        self.buttons.rejected.connect(self.reject)

    # Making it

    @property
    def plan(self) -> Plan:
        choices = tuple(row.choice for row in self.rows)
        first, last = self.first.value(), max(self.first.value(), self.last.value())
        return Plan(choices, self.grid.currentData(), self.repeat.isChecked(),
                    self.again.value(), first, last, self.loudness.isChecked())  # fmt: skip

    @property
    def is_ready(self) -> bool:
        return self._made is not None and self._made[0] == self.plan

    def _changed(self) -> None:
        self.last.setMinimum(self.first.value())
        self.again.setRange(self.first.value(), self.last.value())
        self._timer.start()
        self._show()

    def _make(self) -> None:
        """Packing a long song takes a moment, so the window does not wait for it."""
        if self._worker is not None or self._closed or self.is_ready:
            return
        plan = self.plan

        def work() -> tuple[Result, str]:
            result = arrange(self._midi, plan, self._instruments)
            return result, result.problem(self._instruments.session)

        def done(made: tuple[Result, str]) -> None:
            self._worker = None
            if self._closed:
                return
            self._made = plan, *made
            self._say(*made)
            self._make()

        def failed(error: str) -> None:
            self._worker = None
            if self._closed:
                return
            self._made = None
            self.problem.setText(error.splitlines()[0] + ".")
            self.problem.show()
            if self.plan != plan:
                self._make()

        self._worker = run_in_thread(work, on_result=done, on_error=failed)

    def _say(self, result: Result, problem: str) -> None:
        room = result.room(self._instruments.session)
        text = (
            f"Song: {result.size:,} of {SONG_ROOM:,} bytes. "
            f"Instruments: {room:,} of {EFFECT_ROOM:,} bytes."
        )
        if result.dropped:
            text += (
                f"\n{result.dropped:,} of {result.total:,} notes are left out, "
                "because only eight can sound at once."
            )
        self.room.setText(text)
        self.problem.setText(problem)
        self._show()

    # Showing

    def _show(self) -> None:
        self.problem.setVisible(bool(self.problem.text()))
        self.again.setEnabled(self.repeat.isChecked())
        ready, why = self.is_ready and not self._made[2], listener().why_not
        on = listener().is_playing(self)
        self.listen.setText("Stop" if on else "Listen")
        self.listen.setIcon(self._icons[on])
        self.listen.setEnabled(on or (ready and not why))
        self.listen.setToolTip(why or "Hear the song as the game will play it")
        for row in self.rows:
            row.listen.setIcon(self._icons[listener().is_playing(row)])
            row.listen.setEnabled(not why)
        self.accept_button.setEnabled(ready)

    def _listen(self, number: int | None) -> None:
        owner = self if number is None else self.rows[number]

        def piece():
            if number is None:
                result = self._made[1]
            else:
                plan = self.plan
                only = tuple(
                    replace(one, used=i == number) for i, one in enumerate(plan.choices)
                )  # fmt: skip
                result = arrange(self._midi, replace(plan, choices=only), self._instruments)
            # Something can be wrong with a part alone. The song can still be used.
            problem = result.problem(self._instruments.session)
            self.problem.setText(problem or (self._made[2] if self.is_ready else ""))
            self._show()
            return None if problem else result.piece(self._instruments.session)

        listener().toggle(piece, owner)

    def _accept(self) -> None:
        if self.is_ready:
            self.result_song = self._made[1]
            self.accept()

    def done(self, result: int) -> None:
        self._closed = True
        self._timer.stop()
        if any(listener().is_playing(owner) for owner in (self, *self.rows)):
            listener().stop()
        super().done(result)
