"""Plays an animation of a battle, while the game's own code still draws the rest of it."""

from collections.abc import Sequence
from dataclasses import replace

from PySide6.QtCore import QElapsedTimer, QRect, QSignalBlocker, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.services.animations.screen import HEIGHT, WIDTH, Shot
from ff4workshop.services.animations.stage import LIVE, Scene, Stage, script_start
from ff4workshop.services.sound.tune import sound_piece
from ff4workshop.ui.kit import COLORS, M, WindowState, Worker, run_in_thread, set_margins
from ff4workshop.ui.listening import listener
from ff4workshop.ui.shot_picture import ShotPicture

_SCREENS = 60
"""The console shows so many in a second."""
_TICK, _WAIT = 15, 250
"""Milliseconds between two looks at the clock, and from a change to a new recording."""
_SPEEDS = (("Full speed", 1.0), ("Half speed", 0.5), ("Quarter speed", 0.25), ("1/10 speed", 0.1))
_STARTING = "Starting a battle..."


class ShotView(QWidget):
    """One screen of the game, as large as it fits."""

    def __init__(self) -> None:
        super().__init__()
        self.image = QImage()
        self.text = ""
        self.setMinimumSize(WIDTH, HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(WIDTH, HEIGHT) * 2

    def show_image(self, image: QImage, text: str = "") -> None:
        self.image, self.text = image, text
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(COLORS["window"]))
        scale = min(self.width() / WIDTH, self.height() / HEIGHT)
        # Whole numbers keep every pixel the same size.
        scale = int(scale) if scale >= 2 else max(scale, 1)
        size = QSize(round(WIDTH * scale), round(HEIGHT * scale))
        place = QRect((self.width() - size.width()) // 2, (self.height() - size.height()) // 2,
                      size.width(), size.height())  # fmt: skip
        painter.fillRect(place, QColor(0, 0, 0))
        if self.text:
            painter.setPen(QColor(COLORS["text_dim"]))
            flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
            painter.drawText(place.adjusted(M, M, -M, -M), flags, self.text)
        elif not self.image.isNull():
            painter.drawImage(place, self.image)
        painter.end()


class ShotPlayer(QWidget):
    step_shown = Signal(object)
    """The step of the script that is on the screen, or None."""

    def __init__(self, stage: Stage) -> None:
        super().__init__()
        self._state = WindowState("animations")
        self._stage = stage
        self._picture = ShotPicture()
        self._scenes: Sequence[tuple[str, Scene]] = ()
        self._casting: int | None = None
        self._script: int | None = None
        self._places: list[int] = []
        self._start = 0
        self._source: list | None = None
        self._worker: Worker | None = None
        self.shots: list[Shot] = []
        self.at = 0
        self._drawn: Shot | None = None
        self._heard = 0
        """The first screen whose sounds have not been played."""
        self._step: int | None = None
        self._wanted: int | None = None
        self._begun = 0.0
        self.playing = True
        self.view = ShotView()
        self.scene = QComboBox(toolTip="Who does it, and to whom")
        self.scene.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.cast = QCheckBox("With casting")
        self.cast.setToolTip("Also show what the attacker does before the spell")
        self.play = QPushButton("Pause", autoDefault=False)
        self.play.setToolTip("Play or pause (Space)")
        self.play.setMinimumWidth(80)
        self.back = QPushButton("Back", autoDefault=False)
        self.back.setToolTip("One screen back (comma)")
        self.next = QPushButton("Next", autoDefault=False)
        self.next.setToolTip("One screen on (period)")
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setAccessibleName("Place in the animation")
        self.count = QLabel()
        self.count.setToolTip("The screen that is shown. There are 60 in a second")
        self.sound = QCheckBox("Sound", checked=self._state.value("sound", True, bool))
        self.sound.setToolTip(listener().why_not or "Also play the sounds of the animation")
        self.sound.setEnabled(not listener().why_not)
        self.speed = QComboBox(toolTip="How fast to play")
        for name, speed in _SPEEDS:
            self.speed.addItem(name, speed)
        self._clock = QElapsedTimer()
        self._timer = QTimer(self, interval=_TICK)
        self._timer.timeout.connect(self._tick)
        self._later = QTimer(self, singleShot=True, interval=_WAIT)
        self._later.timeout.connect(self._record)
        self._build()

    def _build(self) -> None:
        first, second = set_margins(QHBoxLayout(), 0, M), set_margins(QHBoxLayout(), 0, M)
        first.addWidget(self.scene)
        first.addWidget(self.cast)
        first.addStretch(1)
        first.addWidget(self.sound)
        first.addWidget(self.speed)
        for widget in (self.play, self.back, self.next):
            second.addWidget(widget)
        second.addWidget(self.slider, 1)
        second.addWidget(self.count)
        self.count.setMinimumWidth(self.count.fontMetrics().horizontalAdvance("0000 of 0000"))
        self.count.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        column = set_margins(QVBoxLayout(self), 0, M)
        column.addLayout(first)
        column.addWidget(self.view, 1)
        column.addLayout(second)
        self.scene.activated.connect(lambda: self._restart())
        self.cast.clicked.connect(lambda: self._restart())
        self.play.clicked.connect(lambda: self.set_playing(not self.playing))
        self.back.clicked.connect(lambda: self.go(self.at - 1))
        self.next.clicked.connect(lambda: self.go(self.at + 1))
        self.slider.valueChanged.connect(self.go)
        self.sound.toggled.connect(self._switch_sound)
        self.speed.activated.connect(lambda: self._mark_time())

    # What to play

    def show_scenes(
        self, scenes: Sequence[tuple[str, Scene]], casting: int | None, script: int | None,
        places: list[int], *, new: bool,
    ) -> None:  # fmt: skip
        """Play something. If it is not new, stay at the same place and keep the choices."""
        names = [name for name, _ in scenes]
        if new or names != [self.scene.itemText(i) for i in range(self.scene.count())]:
            kept = self.scene.currentText() if not new else ""
            with QSignalBlocker(self.scene):
                self.scene.clear()
                self.scene.addItems(names)
                self.scene.setCurrentIndex(names.index(kept) if kept in names else 0)
        self.scene.setEnabled(len(names) > 1)
        self._scenes, self._casting = scenes, casting
        self._script, self._places = script, places
        self.cast.setVisible(casting is not None)
        if new:
            self.at = self._heard = 0
            listener().stop(self)
            self.playing = True
        self._later.start(0 if new else _WAIT)

    @property
    def over_party(self) -> bool:
        """Whether it happens to the party. Most animations are mirrored there."""
        at = max(self.scene.currentIndex(), 0)
        return at < len(self._scenes) and not self._scenes[at][1].at_monsters

    def refresh(self) -> None:
        """Play it again if the project has changed in a way that can be seen."""
        if self._source is not None and self._source != self._sources():
            self._later.start()

    def _sources(self) -> list:
        session = self._stage.session
        # Entries never change, so it is enough to know which ones they are.
        return [id(session.entries(table)) for table in sorted(LIVE)]

    def _restart(self) -> None:
        self.at = self._heard = 0
        listener().stop(self)
        self._later.start(0)

    # Recording

    def _record(self) -> None:
        if self._worker is not None:
            # Only one can run in the battle. It says when it has stopped.
            self._worker.cancelled = True
            return
        if not self._scenes or not self.isVisible():
            return
        scene = self._scenes[max(self.scene.currentIndex(), 0)][1]
        if self._casting is not None and self.cast.isChecked():
            scene = replace(scene, script=bytes((self._casting,)) + scene.script)
        self._source = self._sources()
        try:
            rom, again = self._stage.build()
        except Exception as error:  # noqa: BLE001 - a project that cannot be built
            self._fail(str(error))
            return
        self._start = script_start(rom, self._script) if self._script is not None else 0
        if again:
            self.view.show_image(QImage(), _STARTING)
        self.shots = shots = []
        self._drawn = None

        def work(worker: Worker) -> None:
            for shot in self._stage.play(rom, scene, lambda: worker.cancelled):
                shots.append(shot)

        self._worker = run_in_thread(work, on_error=self._failed, on_finished=self._recorded)
        self._mark_time()
        self._timer.start()

    @property
    def recording(self) -> bool:
        return self._worker is not None or self._later.isActive()

    def _failed(self, text: str) -> None:
        self._fail(text.splitlines()[0])

    def _fail(self, text: str) -> None:
        self.view.show_image(QImage(), f"This cannot be shown.\n{text}.")

    def _recorded(self) -> None:
        stopped = self._worker is not None and self._worker.cancelled
        self._worker = None
        if stopped:
            self._record()
            return
        self.at = min(self.at, max(len(self.shots) - 1, 0))
        self._wanted = None
        self._tick()

    def stop(self) -> None:
        self._later.stop()
        self._timer.stop()
        listener().stop(self)
        self._scenes = ()
        if self._worker is not None:
            self._worker.cancelled = True

    # Playing

    def set_playing(self, on: bool) -> None:
        self.playing = on
        self._heard = self.at
        if not on:
            listener().stop(self)
        self._mark_time()
        self._show_state()

    def _mark_time(self) -> None:
        """Count the time from the screen that is shown now."""
        self._begun = float(self.at)
        self._clock.start()

    def go(self, at: int) -> None:
        """Show one screen and stay there."""
        self._wanted = None
        if self.shots:
            self.at = max(0, min(at, len(self.shots) - 1))
        self.set_playing(False)
        self._tick()

    def go_to_step(self, step: int) -> None:
        """Show where a step of the script is seen first."""
        self.set_playing(False)
        self._wanted = step
        self._tick()

    def step_of(self, shot: Shot) -> int | None:
        if shot.step is None or self._script is None or shot.step[0] != self._start:
            return None
        return self._places.index(shot.step[1]) if shot.step[1] in self._places else None

    def _tick(self) -> None:
        shots, count = self.shots, len(self.shots)
        if self._wanted is not None:
            found = (i for i, shot in enumerate(shots) if self.step_of(shot) == self._wanted)
            at = next(found, None)
            if at is not None:
                self.at, self._wanted = at, None
        elif self.playing and count:
            passed = self._clock.elapsed() / 1000 * _SCREENS * self.speed.currentData()
            at = int(self._begun + passed)
            self._play_sounds(min(at + 1, count))
            if at >= count:
                # Wait for the rest, or begin again.
                at = count - 1 if self._worker else 0
                if not at:
                    self._heard = 0
                    listener().stop(self)
                self.at = at
                self._mark_time()
            self.at = at
        if self.at < count and shots[self.at] is not self._drawn:
            self._drawn = shots[self.at]
            self.view.show_image(self._picture.draw(self._drawn))
            step = self.step_of(self._drawn)
            if step != self._step:
                self._step = step
                self.step_shown.emit(step)
        self._show_state()
        if not self.playing and self._wanted is None and self._worker is None:
            self._timer.stop()
        elif not self._timer.isActive() and self._scenes:
            self._timer.start()

    def _play_sounds(self, end: int) -> None:
        """Start the last sound since the last look at the clock. In the game, too, a new sound
        ends the one before it."""
        sounds = [one for shot in self.shots[self._heard : end] for one in shot.sounds]
        self._heard = max(self._heard, end)
        if sounds and self.sound.isChecked() and listener().owner in (None, self):
            listener().play(sound_piece(self._stage.session, *sounds[-1]), self)

    def _switch_sound(self, on: bool) -> None:
        self._state.set_value("sound", on)
        if not on:
            listener().stop(self)

    def _show_state(self) -> None:
        count = len(self.shots)
        with QSignalBlocker(self.slider):
            self.slider.setMaximum(max(count - 1, self.at if self._worker else 0))
            self.slider.setValue(self.at)
        self.count.setText(f"{self.at + 1} of {count}" if count else "")
        self.play.setText("Pause" if self.playing else "Play")
        for button in (self.play, self.back, self.next, self.slider):
            button.setEnabled(bool(count))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._scenes and not self.shots:
            self._later.start(0)
