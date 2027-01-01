"""Plays an animation of a battle.

Nothing plays by itself. Choosing an animation shows its first screen, and pressing Play lets the
game's own code draw all of it, which takes less than a second. Only then it starts, so that the
picture and the sounds can run without a stop.
"""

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
from ff4workshop.services.animations.soundtrack import heard_screen, sounds_of
from ff4workshop.services.animations.stage import Scene, Stage, script_start
from ff4workshop.ui.kit import COLORS, M, WindowState, Worker, run_in_thread, set_margins
from ff4workshop.ui.listening import listener
from ff4workshop.ui.shot_picture import ShotPicture

_SCREENS = 60
"""The console shows so many in a second."""
_LOOK, _WAIT = 8, 250
"""Milliseconds between two looks at the clock, and from a change to a new recording."""
_APART = 3
"""How many screens the picture and the sound may be apart."""
_KEPT = 12
"""How many recordings are kept, to show them again at once."""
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
        self._recordings: dict[tuple[bytes, Scene], list[Shot]] = {}
        """What each scene looked like with a ROM."""
        self._worker: Worker | None = None
        self.shots: list[Shot] = []
        self.whole = False
        """Whether the shots are all of the animation, and not only its first screen."""
        self._needs_all = False
        self.at = 0
        self._drawn: Shot | None = None
        self._step: int | None = None
        self._wanted: int | None = None
        self._begun = 0.0
        self.playing = False
        self.view = ShotView()
        self.scene = QComboBox(toolTip="Who does it, and to whom")
        self.scene.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.cast = QCheckBox("With casting")
        self.cast.setToolTip("Also show what the attacker does before the spell")
        self.play = QPushButton("Play", autoDefault=False)
        self.play.setToolTip("Play or pause (Space)")
        self.play.setMinimumWidth(80)
        self.back = QPushButton("Back", autoDefault=False)
        self.back.setToolTip("One frame back (comma)")
        self.next = QPushButton("Next", autoDefault=False)
        self.next.setToolTip("One frame forward (period)")
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setAccessibleName("Place in the animation")
        self.count = QLabel()
        self.count.setToolTip("The frame that is shown. There are 60 in a second")
        self.repeat = QCheckBox("Repeat", checked=self._state.value("repeat", False, bool))
        self.sound = QCheckBox("Sound", checked=self._state.value("sound", True, bool))
        self.sound.setToolTip(listener().why_not or "Also play the sounds of the animation")
        self.sound.setEnabled(not listener().why_not)
        self.speed = QComboBox(toolTip="How fast to play")
        for name, speed in _SPEEDS:
            self.speed.addItem(name, speed)
        self._clock = QElapsedTimer()
        self._timer = QTimer(self, interval=_LOOK, timerType=Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._later = QTimer(self, singleShot=True, interval=_WAIT)
        self._later.timeout.connect(self._record)
        self._build()

    def _build(self) -> None:
        first, second = set_margins(QHBoxLayout(), 0, M), set_margins(QHBoxLayout(), 0, M)
        first.addWidget(self.scene)
        first.addWidget(self.cast)
        first.addStretch(1)
        for widget in (self.repeat, self.sound, self.speed):
            first.addWidget(widget)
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
        self.scene.activated.connect(lambda: self._begin_anew())
        self.cast.clicked.connect(lambda: self._begin_anew())
        self.play.clicked.connect(lambda: self.set_playing(not self.playing))
        self.back.clicked.connect(lambda: self.go(self.at - 1))
        self.next.clicked.connect(lambda: self.go(self.at + 1))
        self.slider.valueChanged.connect(self.go)
        self.repeat.toggled.connect(lambda on: self._state.set_value("repeat", on))
        self.sound.toggled.connect(self._switch_sound)
        self.speed.activated.connect(lambda: self._run())

    # What to play

    def show_scenes(
        self, scenes: Sequence[tuple[str, Scene]], casting: int | None, script: int | None,
        places: list[int], *, new: bool,
    ) -> None:  # fmt: skip
        """Show something. If it is not new, stay at the same place and keep the choices."""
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
            self._begin_anew()
        else:
            self._needs_all = self._needs_all or self.whole
            self._later.start(_WAIT)

    @property
    def over_party(self) -> bool:
        """Whether it happens to the party. Most animations are mirrored there."""
        at = max(self.scene.currentIndex(), 0)
        return at < len(self._scenes) and not self._scenes[at][1].at_monsters

    def _begin_anew(self) -> None:
        """Show the first screen, and wait there."""
        self._halt()
        self.playing = self.whole = self._needs_all = False
        self.at, self._wanted = 0, None
        self._later.start(0)
        self._show_state()

    # Recording

    def _record(self) -> None:
        self._later.stop()
        if self._worker is not None:
            # Only one can run in the battle. It says when it has stopped.
            self._worker.cancelled = True
            return
        if not self._scenes or not self.isVisible():
            return
        self._halt()
        scene = self._scenes[max(self.scene.currentIndex(), 0)][1]
        if self._casting is not None and self.cast.isChecked():
            scene = replace(scene, script=bytes((self._casting,)) + scene.script)
        try:
            rom, again = self._stage.build()
        except Exception as error:  # noqa: BLE001 - a project that cannot be built
            self._fail(str(error))
            return
        self._start = script_start(rom, self._script) if self._script is not None else 0
        self._drawn = None
        key = rom, scene
        if known := self._recordings.pop(key, None):
            self._recordings[key] = self.shots = known  # It is the newest one now.
            self._recorded()
            return
        if again:
            self.view.show_image(QImage(), _STARTING)
        self.shots = shots = []
        self.whole, needs_all = False, self._needs_all

        def work(worker: Worker) -> None:
            for shot in self._stage.play(rom, scene, lambda: worker.cancelled):
                shots.append(shot)
                if not needs_all:
                    return
            if not worker.cancelled:
                self._keep(key, shots)

        self._worker = run_in_thread(work, on_error=self._failed, on_finished=self._recorded)

    def _keep(self, key: tuple[bytes, Scene], shots: list[Shot]) -> None:
        self._recordings[key] = shots
        while len(self._recordings) > _KEPT:
            del self._recordings[next(iter(self._recordings))]

    @property
    def recording(self) -> bool:
        return self._worker is not None or self._later.isActive()

    def _ask_for_all(self) -> bool:
        """Whether all of it is there. If not, it is recorded now."""
        if not self.whole and not self._needs_all and self._scenes:
            self._needs_all = True
            self._later.start(0)
        return self.whole

    def _failed(self, text: str) -> None:
        self._fail(text.splitlines()[0])

    def _fail(self, text: str) -> None:
        self.shots = []  # The next screen would take the place of the message.
        self.playing = self.whole = self._needs_all = False
        self.view.show_image(QImage(), f"This cannot be shown.\n{text}.")
        self._show_state()

    def _recorded(self) -> None:
        stopped = self._worker is not None and self._worker.cancelled
        self._worker = None
        self.whole = any(self.shots is kept for kept in self._recordings.values())
        if stopped or (self._needs_all and self.shots and not self.whole):
            self._record()
            return
        self._needs_all = False
        self.at = min(self.at, max(len(self.shots) - 1, 0))
        if self._wanted is not None:
            steps = (i for i, shot in enumerate(self.shots) if self.step_of(shot) == self._wanted)
            self.at, self._wanted = next(steps, self.at), None
        self._show()
        self._run()

    def stop(self) -> None:
        self._later.stop()
        self._halt()
        self._scenes = ()
        self.playing = self._needs_all = False
        if self._worker is not None:
            self._worker.cancelled = True

    # Playing

    def set_playing(self, on: bool) -> None:
        self.playing = on and bool(self._scenes)
        if self.playing:
            self._wanted = None
            if self.whole and self.at >= len(self.shots) - 1:
                self.at = 0
            self._ask_for_all()
        self._run()

    def _halt(self) -> None:
        self._timer.stop()
        listener().stop(self)

    def _run(self) -> None:
        """Begin at the screen that is shown now, with the picture and the sound together."""
        self._halt()
        if self.playing and self.whole:
            if self.sound.isChecked() and listener().owner in (None, self):
                track = sounds_of(self._stage.session, self.shots, self.at, self._speed)
                if track is not None:
                    listener().play(track, self)
            self._count_from(self.at)
            self._timer.start()
        self._show_state()

    @property
    def _speed(self) -> float:
        return self.speed.currentData()

    def _count_from(self, screen: float) -> None:
        self._begun = float(screen)
        self._clock.start()

    def go(self, at: int) -> None:
        """Show one screen and stay there."""
        self._wanted = None
        self.at = max(0, at)
        self.set_playing(False)
        if self._ask_for_all():
            self.at = min(self.at, len(self.shots) - 1)
            self._show()

    def go_to_step(self, step: int) -> None:
        """Show where a step of the script is seen first."""
        self.set_playing(False)
        self._wanted = step
        if self._ask_for_all():
            self._recorded()

    def step_of(self, shot: Shot) -> int | None:
        if shot.step is None or self._script is None or shot.step[0] != self._start:
            return None
        return self._places.index(shot.step[1]) if shot.step[1] in self._places else None

    def _tick(self) -> None:
        now = self._begun + self._clock.nsecsElapsed() / 1e9 * _SCREENS * self._speed
        if listener().is_playing(self) and (step := listener().player.tick) is not None:
            heard = heard_screen(step, self._speed)
            if abs(heard - now) > _APART:
                # Speakers need a moment to begin. The picture waits for them.
                now = heard
                self._count_from(heard)
        if now < len(self.shots):
            self.at = max(0, int(now))
        elif self.repeat.isChecked():
            self.at = 0
            self._run()
        else:
            # The last sound may go on.
            self._timer.stop()
            self.at, self.playing = len(self.shots) - 1, False
        self._show()

    def _show(self) -> None:
        """Draw the screen where it is now."""
        if self.at < len(self.shots) and self.shots[self.at] is not self._drawn:
            self._drawn = self.shots[self.at]
            self.view.show_image(self._picture.draw(self._drawn))
            step = self.step_of(self._drawn)
            if step != self._step:
                self._step = step
                self.step_shown.emit(step)
        self._show_state()

    def _switch_sound(self, on: bool) -> None:
        self._state.set_value("sound", on)
        if self.playing:
            self._run()

    def _show_state(self) -> None:
        count = len(self.shots) if self.whole else 0
        with QSignalBlocker(self.slider):
            self.slider.setMaximum(max(count - 1, 0))
            self.slider.setValue(self.at)
        self.slider.setEnabled(bool(count))
        self.count.setText(f"{self.at + 1} of {count}" if count else "")
        self.play.setText("Pause" if self.playing else "Play")
        for button in (self.play, self.back, self.next):
            button.setEnabled(bool(self._scenes) and not self.view.text.startswith("This"))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._scenes and not self.shots:
            self._later.start(0)
