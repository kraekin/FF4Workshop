"""Makes an instrument from a recording: its note, its size and the part that repeats."""

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.errors import WorkshopError
from ff4workshop.project.session import Session
from ff4workshop.services.sound.instruments import MIDDLE_A, Sample, sample_piece
from ff4workshop.services.sound.memory import EFFECT_ROOM
from ff4workshop.services.sound.recording import (
    SPEEDS,
    Plan,
    find_loop,
    find_note,
    make_sample,
    size_of,
)
from ff4workshop.services.sound.wav import Recording
from ff4workshop.ui.entry_fields import new_form
from ff4workshop.ui.fields import SearchCombo, narrow_combo
from ff4workshop.ui.kit import XL, L, M, Worker, mark, run_in_thread, set_margins
from ff4workshop.ui.listening import listener, play_icon
from ff4workshop.ui.roll_picture import pitch_name
from ff4workshop.ui.wave_view import WaveView

_WIDE = 340


class InstrumentDialog(QDialog):
    def __init__(
        self, parent: QWidget, session: Session, recording: Recording, name: str, *, add: bool
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add an instrument" if add else "Replace an instrument")
        self._session, self._recording = session, recording
        self._worker: Worker | None = None
        self._made: tuple[Plan, Sample] | None = None
        self._closed = False
        self.sample: Sample | None = None
        self.wave = WaveView()
        self.name = QLineEdit(name)
        self.note = SearchCombo()
        self.note.set_names([pitch_name(i) for i in range(12, 120)], list(range(12, 120)))
        self.note.setToolTip("The note that is heard in the recording")
        self.cents = QSpinBox(minimum=-50, maximum=50, suffix=" cents")
        self.cents.setToolTip("If the recording is a little higher or lower than the note")
        self.size_choice = narrow_combo()
        self.size_choice.setToolTip("Higher quality sounds clearer, but needs more space")
        self.loops = QCheckBox("Goes on while a note is held")
        self.loops.setToolTip("Repeats a part of the recording. Leave it off for drums")
        self.start = QSpinBox(keyboardTracking=False)
        self.end = QSpinBox(keyboardTracking=False)
        self.first = QSpinBox(keyboardTracking=False)
        self.last = QSpinBox(keyboardTracking=False)
        self.find_button = QPushButton("Find a good part", autoDefault=False)
        self.loud = QCheckBox("As loud as possible", checked=True)
        self.listen = QPushButton("Listen", autoDefault=False)
        self._icons = play_icon(False), play_icon(True)
        self.room = QLabel()
        self.problem = mark(QLabel(wordWrap=True), role="error")
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.accept_button = self.buttons.addButton(
            "Add instrument" if add else "Replace instrument",
            QDialogButtonBox.ButtonRole.AcceptRole,
        )
        self.accept_button.setDefault(True)
        self.accept_button.setMinimumWidth(170)
        self._timer = QTimer(self, singleShot=True, interval=60)
        self._timer.timeout.connect(self._show)
        self._build(add=add)
        self._fill()
        self._connect()
        self._show()

    def _build(self, *, add: bool) -> None:
        form = new_form()
        if add:
            form.addRow("Name", self.name)
        note = set_margins(QHBoxLayout(), 0, M)
        note.addWidget(self.note, 1)
        note.addWidget(self.cents)
        form.addRow("Recorded note", note)
        form.addRow("Quality", self.size_choice)
        part = set_margins(QHBoxLayout(), 0, M)
        part.addWidget(self.start, 1)
        part.addWidget(QLabel("to"))
        part.addWidget(self.end, 1)
        form.addRow("Use from", part)
        form.addRow("", self.loops)
        repeat = set_margins(QHBoxLayout(), 0, M)
        repeat.addWidget(self.first, 1)
        repeat.addWidget(QLabel("to"))
        repeat.addWidget(self.last, 1)
        form.addRow("Repeats", repeat)
        find = set_margins(QHBoxLayout(), 0, M)
        find.addWidget(self.find_button)
        find.addStretch(1)
        form.addRow("", find)
        form.addRow("", self.loud)
        for field in (self.name, self.size_choice):
            field.setMaximumWidth(_WIDE)
        row = set_margins(QHBoxLayout(), 0, M)
        row.addWidget(self.listen)
        row.addWidget(self.room, 1)
        layout = set_margins(QVBoxLayout(self), XL, L)
        layout.addWidget(self.wave, 1)
        layout.addLayout(form)
        layout.addLayout(row)
        layout.addWidget(self.problem)
        layout.addWidget(self.buttons)
        self.setMinimumSize(520, 600)
        self.resize(720, 680)

    def _fill(self) -> None:
        """Start with what the file knows, or what can be heard in it."""
        recording, count = self._recording, len(self._recording.values)
        found = recording.note if recording.note is not None else find_note(recording)
        note = found if found is not None else MIDDLE_A
        self.note.show_value(max(12, min(119, round(note))))
        self.cents.setValue(round(100 * (note - round(note))))
        for spin in (self.start, self.end, self.first, self.last):
            spin.setRange(0, count)
            spin.setSingleStep(max(1, count // 200))
            spin.setToolTip(f"The recording has {count:,} samples, {recording.rate:,} per second")
        self.end.setValue(count)
        if recording.loop:
            self.loops.setChecked(True)
            self.first.setValue(recording.loop[0])
            self.last.setValue(recording.loop[1])
        for name, speed in SPEEDS:
            self.size_choice.addItem(name, speed)
        self.size_choice.setCurrentIndex(1)

    def _connect(self) -> None:
        later = self._timer.start
        self.note.activated.connect(lambda: later())
        self.size_choice.activated.connect(lambda: later())
        for spin in (self.cents, self.start, self.end, self.first, self.last):
            spin.valueChanged.connect(lambda: later())
        self.loud.toggled.connect(lambda: later())
        self.loops.clicked.connect(self._switch_loop)
        self.find_button.clicked.connect(self._find)
        self.listen.clicked.connect(self._listen)
        listener().changed.connect(self._show_listen)
        self.buttons.rejected.connect(self.reject)
        self.buttons.accepted.connect(self._accept)

    # Showing

    @property
    def plan(self) -> Plan:
        loop = (self.first.value(), self.last.value()) if self.loops.isChecked() else None
        note = self.note.currentData() if self.note.currentData() is not None else MIDDLE_A
        return Plan(note + self.cents.value() / 100, self.size_choice.currentData(), loop,
                    self.start.value(), self.end.value(), self.loud.isChecked())  # fmt: skip

    def _show(self) -> None:
        plan, on = self.plan, self.loops.isChecked()
        for widget in (self.first, self.last, self.find_button):
            widget.setEnabled(on)
        self.end.setEnabled(not on)
        self.end.setToolTip("It ends with the part that repeats" if on else self.start.toolTip())
        end = plan.loop[1] if plan.loop else plan.end
        self.wave.show_wave(self._recording.values, plan.loop, (plan.start, end))
        problem = ""
        try:
            size = size_of(self._recording, plan)
            self.room.setText(
                f"{size:,} bytes. All instruments of a song can have {EFFECT_ROOM:,} together."
            )
            if size > EFFECT_ROOM:
                problem = (
                    "This is too large for the sound chip. Use a shorter part or a lower quality."
                )
        except WorkshopError as error:
            self.room.setText("")
            problem = f"{error}."
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        self._show_listen()

    def _show_listen(self) -> None:
        busy, why = self._worker is not None, listener().why_not
        on = listener().is_playing(self)
        ready = not self.problem.text() and not busy
        self.listen.setText("Stop" if on else "Listen")
        self.listen.setIcon(self._icons[on])
        self.listen.setEnabled(ready and not why)
        self.listen.setToolTip(why or "Play the note A as the game will")
        self.accept_button.setEnabled(ready)

    def _switch_loop(self, on: bool) -> None:
        if on and self.last.value() <= self.first.value():
            self._find()
        self._show()

    def _find(self) -> None:
        note = self.note.currentData() + self.cents.value() / 100
        loop = find_loop(self._recording, note)
        if loop:
            self.first.setValue(loop[0])
            self.last.setValue(loop[1])

    # Making it

    def _make(self, then) -> None:
        """Packing a long recording takes a second or two."""
        plan = self.plan
        if self._made and self._made[0] == plan:
            then(self._made[1])
            return

        def done(sample: Sample) -> None:
            if self._closed:
                return
            self._made = plan, sample
            finish()
            then(sample)

        def failed(error: str) -> None:
            if self._closed:
                return
            finish()
            self.problem.setText(error.splitlines()[0] + ".")
            self.problem.show()

        def finish() -> None:
            self._worker = None
            self.unsetCursor()
            self._show_listen()

        self.setCursor(self.cursor().shape().WaitCursor)
        self._worker = run_in_thread(
            lambda: make_sample(self._recording, plan), on_result=done, on_error=failed
        )
        self._show_listen()

    def _listen(self) -> None:
        if listener().is_playing(self):
            listener().stop()
            return
        self._make(lambda sample: listener().play(sample_piece(self._session, sample), self))

    def _accept(self) -> None:
        def done(sample: Sample) -> None:
            self.sample = sample
            self.accept()

        self._make(done)

    def done(self, result: int) -> None:
        self._closed = True
        listener().stop(self)
        super().done(result)
