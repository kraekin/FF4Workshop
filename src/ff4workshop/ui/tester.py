"""Starting tests: the chosen story point, the options, and the emulator."""

from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QStandardPaths, Signal
from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget

from ff4workshop.errors import WorkshopError
from ff4workshop.model.texts import TextRef
from ff4workshop.services.cutscenes.names import title
from ff4workshop.services.emulator import launch
from ff4workshop.services.events import Clause, Events, Script
from ff4workshop.services.maps import Maps
from ff4workshop.services.saves import SavedGame, SaveLibrary
from ff4workshop.services.story import StoryPoint
from ff4workshop.services.test_sheet import Check, build
from ff4workshop.services.testing import Options, Testing
from ff4workshop.services.world_rules import NAMES, Vehicle
from ff4workshop.ui.fields import finish_typing
from ff4workshop.ui.kit import WindowState
from ff4workshop.ui.room import make_room

_PROGRAMS = "Programs (*.exe);;All files (*)"
WORKS, PROBLEM = "works", "problem"


class Tester(QObject):
    changed = Signal()
    """The story point or an option has changed."""
    started = Signal(str)

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self._window = window
        self._state = WindowState("test")
        self.service: Testing | None = None
        self.library = SaveLibrary(Path(QSettings().fileName()).parent / "saves")
        self.random_battles = self._state.value("random_battles", False, bool)
        self.strong_party = self._state.value("strong_party", False, bool)

    def load(self, maps: Maps, events: Events) -> None:
        self.service = Testing(maps, events)
        self.changed.emit()

    # Story points

    def points(self) -> list[StoryPoint | SavedGame]:
        return [*self.service.story.points, *self.library.all()]

    @property
    def point(self) -> StoryPoint | SavedGame:
        name = self._state.value("point", "", str)
        points = self.points()
        return next((point for point in points if point.name == name), points[0])

    def use(self, point: StoryPoint | SavedGame) -> None:
        self._state.set_value("point", point.name)
        self.changed.emit()

    def set_random_battles(self, on: bool) -> None:
        self.random_battles = on
        self._state.set_value("random_battles", on)

    def set_strong_party(self, on: bool) -> None:
        self.strong_party = on
        self._state.set_value("strong_party", on)

    def _options(self, point: StoryPoint | SavedGame | None = None) -> Options:
        return Options(point or self.point, self.random_battles, self.strong_party)

    # Starting

    def on_tile(self, number: int, x: int, y: int, vehicle: Vehicle = Vehicle.FOOT) -> bool:
        name = f"{self.service.map_name(number)}, {x}, {y}"
        if vehicle is not Vehicle.FOOT:
            name += f", {NAMES[vehicle]}. Press A to get in"
        return self._start(
            name, lambda: self.service.on_tile(self._options(), number, x, y, vehicle)
        )

    def script(self, number: int, script: Script, clause: Clause, run: bool) -> bool:
        return self._start(
            clause.event_name,
            lambda: self.service.script(self._options(), number, script, clause, run),
        )

    def text(self, ref: TextRef, number: int) -> bool:
        return self._start("Dialogue", lambda: self.service.text(self._options(), ref, number))

    def cutscene(self, cutscene: int, number: int) -> bool:
        name = title(self.service.session, cutscene)
        return self._start(name, lambda: self.service.cutscene(self._options(), cutscene, number))

    def battle(self, battle: int, number: int) -> bool:
        name = self.service.battles()[battle]
        return self._start(name, lambda: self.service.battle(self._options(), battle, number))

    def story_point(self, point: StoryPoint | SavedGame) -> bool:
        return self._start(point.name, lambda: self.service.story_point(self._options(point)))

    def check(self, check: Check) -> bool:
        ready_made = "edit" in check.start
        return self._start(check.name, lambda: build(self.service, check), own=not ready_made)

    def _start(self, name: str, make, *, own: bool = True) -> bool:
        """Build and start a test. own means it uses the user's project."""
        finish_typing()
        emulator = self.emulator or self.choose_emulator()
        if not emulator:
            return False
        if own:
            session, expanded = self.service.session, self.service.session.expanded
            if not make_room(self._window.window(), session):
                return False
            if session.expanded != expanded:
                self.changed.emit()
        try:
            launch(emulator, self.folder, make())
        except WorkshopError as error:
            box = QMessageBox(
                QMessageBox.Icon.Warning,
                "FF4Workshop",
                "The test could not be started.",
                parent=self._window.window(),
            )
            box.setInformativeText(str(error))
            box.exec()
            return False
        self.started.emit(name)
        return True

    # Emulator

    @property
    def folder(self) -> Path:
        location = QStandardPaths.StandardLocation.TempLocation
        return Path(QStandardPaths.writableLocation(location)) / "FF4Workshop"

    @property
    def emulator(self) -> Path | None:
        name = self._state.value("emulator", "", str)
        return Path(name) if name and Path(name).is_file() else None

    def choose_emulator(self) -> Path | None:
        now = self.emulator
        name, _ = QFileDialog.getOpenFileName(
            self._window,
            "Choose the emulator to test with, such as Mesen",
            str(now or Path.home()),
            _PROGRAMS,
        )
        if not name:
            return None
        self._state.set_value("emulator", name)
        self.changed.emit()
        return Path(name)

    # Results of the test sheets

    def result(self, check: str) -> str:
        return self._state.value(f"result/{check}", "", str)

    def set_result(self, check: str, result: str) -> None:
        self._state.set_value(f"result/{check}", result)

    def note(self, check: str) -> str:
        return self._state.value(f"note/{check}", "", str)

    def set_note(self, check: str, note: str) -> None:
        self._state.set_value(f"note/{check}", note)
