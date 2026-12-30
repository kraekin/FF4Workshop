"""The buttons below the picture of a cutscene. They say which moment is shown."""

from PySide6.QtCore import QElapsedTimer, Qt, QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QPushButton, QWidget

from ff4workshop.model.cutscene import SCREENS, Cutscene
from ff4workshop.project.session import Session
from ff4workshop.services.cutscenes.film import Film
from ff4workshop.services.cutscenes.soundtrack import soundtrack, time_of
from ff4workshop.services.sound.player import Track
from ff4workshop.ui.kit import M, WindowState, set_margins
from ff4workshop.ui.listening import listener

_SPEEDS = (("Half", 0.5), ("Normal", 1.0), ("Double", 2.0))
_APART = 3
"""How many screens the picture and the sound may be apart."""


class CutscenePlayer(QWidget):
    moved = Signal()
    """Another moment is to be shown."""
    playing_changed = Signal()

    def __init__(self, session: Session) -> None:
        super().__init__()
        self._session = session
        self._state = WindowState("cutscenes")
        self._scene: Cutscene | Film | None = None
        self.time = 0
        self.playing = False
        self._begun = 0.0
        self._clock = QElapsedTimer()
        self._timer = QTimer(self, interval=8, timerType=Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self.first = QPushButton("Start", autoDefault=False)
        self.first.setToolTip("Go to the start (Home)")
        self.play = QPushButton("Play", autoDefault=False)
        self.play.setMinimumWidth(80)
        self.play.setToolTip("Play or pause (Space)")
        self.back = QPushButton("Back", autoDefault=False)
        self.back.setToolTip("One frame back (comma)")
        self.next = QPushButton("Next", autoDefault=False)
        self.next.setToolTip("One frame forward (period)")
        self.count = QLabel()
        self.count.setToolTip("The moment that is shown, and how long the cutscene is")
        self.repeat = QCheckBox("Repeat", checked=self._state.value("repeat", False, bool))
        self.sound = QCheckBox("Sound", checked=self._state.value("sound", True, bool))
        self.sound.setToolTip(listener().why_not or "Also play the music and sounds")
        self.sound.setEnabled(not listener().why_not)
        self.speed = QComboBox(toolTip="How fast to play. There is only sound at normal speed")
        for name, speed in _SPEEDS:
            self.speed.addItem(name, speed)
        self.speed.setCurrentIndex(1)
        row = set_margins(QHBoxLayout(self), 0, M)
        for widget in (self.first, self.play, self.back, self.next, self.count):
            row.addWidget(widget)
        row.addStretch(1)
        for widget in (self.repeat, self.sound, self.speed):
            row.addWidget(widget)
        self.count.setMinimumWidth(self.count.fontMetrics().horizontalAdvance("000.00 of 000.00 s"))
        self.first.clicked.connect(lambda: self.go(0))
        self.play.clicked.connect(lambda: self.set_playing(not self.playing))
        self.back.clicked.connect(lambda: self.go(self.time - 1))
        self.next.clicked.connect(lambda: self.go(self.time + 1))
        self.speed.activated.connect(self._restart)
        self.sound.toggled.connect(self._switch_sound)
        self.repeat.toggled.connect(lambda on: self._state.set_value("repeat", on))
        self._show()

    def load(self, scene: Cutscene | None) -> None:
        """Play this from now on, at the same moment."""
        changed, self._scene = scene != self._scene, scene
        if scene is None:
            self.set_playing(False)
            self.time = 0
        else:
            self.time = min(self.time, scene.length - 1)
            if changed and self.playing:
                self._restart()
        self._show()

    # Playing

    def set_playing(self, on: bool) -> None:
        on = on and self._scene is not None
        if on == self.playing:
            return
        self.playing = on
        if on:
            if self.time >= self._scene.length - 1:
                self.time = 0
            self._restart()
            self._timer.start()
        else:
            self.stop()
        self._show()
        self.playing_changed.emit()

    def stop(self) -> None:
        """Stop without telling anyone."""
        self.playing = False
        self._timer.stop()
        listener().stop(self)

    def _restart(self) -> None:
        """Count the time from this moment, and begin the sound here."""
        self._begun = float(self.time)
        self._clock.start()
        listener().stop(self)
        if not self.playing or not self.sound.isChecked() or self.speed.currentData() != 1:
            return
        if track := self._track():
            listener().play(track, self)

    def _track(self) -> Track | None:
        """What is heard from this moment on."""
        return soundtrack(self._session, self._scene, self.time)

    @property
    def _is_ready(self) -> bool:
        """Whether all of it can be shown already."""
        return True

    def go(self, time: int) -> None:
        """Show one moment, and stay there."""
        self.set_playing(False)
        if self._scene is not None:
            self.time = max(0, min(time, self._scene.length - 1))
            self._show()
            self.moved.emit()

    def _tick(self) -> None:
        now = self._begun + self._clock.nsecsElapsed() / 1e9 * SCREENS * self.speed.currentData()
        if listener().is_playing(self) and (step := listener().player.tick) is not None:
            heard = time_of(step)
            if abs(heard - now) > _APART:
                # Speakers need a moment to begin. The picture waits for them.
                self._begun, now = heard, heard
                self._clock.start()
        time = int(now)
        if time >= self._scene.length:
            if not self._is_ready:
                self._begun = float(self.time)
                self._clock.start()
                return
            if not self.repeat.isChecked():
                self.go(self._scene.length - 1)
                return
            time = self.time = 0
            self._restart()
        if time != self.time:
            self.time = time
            self.show_count()
            self.moved.emit()

    def _switch_sound(self, on: bool) -> None:
        self._state.set_value("sound", on)
        if self.playing:
            self._restart()

    def _show(self) -> None:
        self.play.setText("Pause" if self.playing else "Play")
        for button in (self.first, self.play, self.back, self.next):
            button.setEnabled(self._scene is not None)
        self.show_count()

    def show_count(self) -> None:
        if self._scene is None:
            self.count.setText("")
            return
        length = self._scene.length / SCREENS
        self.count.setText(f"{self.time / SCREENS:.2f} of {length:.2f} s")
