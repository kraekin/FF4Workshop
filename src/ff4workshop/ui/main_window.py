"""The main window: menus, toolbar, status bar, and opening and saving."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QSizePolicy,
    QStackedWidget,
    QToolBar,
    QWidget,
)

from ff4workshop import __version__
from ff4workshop.errors import WorkshopError
from ff4workshop.project.document import SUFFIX
from ff4workshop.project.session import Session
from ff4workshop.rom.image import RomImage
from ff4workshop.services.export import export_patch, export_rom
from ff4workshop.ui.export_question import may_export
from ff4workshop.ui.kit import M, WindowState
from ff4workshop.ui.map_canvas import ZOOMS
from ff4workshop.ui.map_view import EVENTS, OBJECTS, TILES, MapView
from ff4workshop.ui.object_bar import ObjectBar
from ff4workshop.ui.paint_bar import PaintBar
from ff4workshop.ui.room import RoomButton, RoomDialog, make_room
from ff4workshop.ui.start_page import StartPage
from ff4workshop.ui.test_menu import TestMenu
from ff4workshop.ui.tester import Tester

_ROM_FILES = "SNES ROM (*.sfc *.smc);;All files (*)"
_PROJECT_FILES = f"FF4Workshop project (*{SUFFIX})"
_LATER = "Not made yet. It comes in a later version."


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.session: Session | None = None
        self.state = WindowState("main")
        self.view = MapView()
        self.tester = Tester(self)
        self.start = StartPage()
        self.pages = QStackedWidget()
        self.pages.addWidget(self.start)
        self.pages.addWidget(self.view)
        self.setCentralWidget(self.pages)
        self._needs_rom: list[QAction | QWidget] = []
        self._build_menus()
        self._build_toolbar()
        self._build_paint_bar()
        self._build_status()
        self.start.open_rom.connect(self.choose_rom)
        self.start.open_project.connect(self.choose_project)
        self.view.map_opened.connect(self._map_opened)
        self.view.status.connect(self.position.setText)
        self.setMinimumSize(940, 600)
        self.resize(1360, 860)
        self.state.restore(self, self.view.splitters)
        self._update()

    # Building

    def _action(self, text, slot=None, key=None, *, rom=True, check=None) -> QAction:
        action = QAction(text, self)
        if key:
            action.setShortcut(key)
        if check is not None:
            action.setCheckable(True)
            action.setChecked(check)
            if slot:
                action.toggled.connect(slot)
        elif slot:
            action.triggered.connect(lambda: slot())
        if slot is None:
            action.setEnabled(False)
            action.setToolTip(_LATER)
        elif rom:
            self._needs_rom.append(action)
        return action

    def _build_menus(self) -> None:
        keys = QKeySequence.StandardKey
        file = self.menuBar().addMenu("&File")
        file.addAction(
            self._action("&New project from ROM...", self.choose_rom, keys.New, rom=False)
        )
        file.addAction(self._action("&Open project...", self.choose_project, keys.Open, rom=False))
        file.addSeparator()
        file.addAction(self._action("&Save project", self.save, keys.Save))
        file.addAction(self._action("Save project &as...", self.save_as, "Ctrl+Shift+S"))
        file.addSeparator()
        file.addAction(self._action("&Export ROM...", self.export_as_rom, "Ctrl+E"))
        file.addAction(self._action("Export &patch...", self.export_as_patch))
        file.addAction(self._action("&Room in the ROM...", self.show_room))
        file.addSeparator()
        file.addAction(self._action("E&xit", self.close, "Ctrl+Q", rom=False))

        self.edit_menu = edit = self.menuBar().addMenu("&Edit")
        self.undo = self._action("&Undo", self._undo, keys.Undo, rom=False)
        self.redo = self._action("&Redo", self._redo, keys.Redo, rom=False)
        edit.addActions([self.undo, self.redo])

        self.view_menu = self.menuBar().addMenu("&View")
        data = self.menuBar().addMenu("&Game data")
        for name in ("Monsters", "Items", "Spells", "Shops", "Characters", "Battle formations"):
            data.addAction(self._action(f"{name}..."))
        data.setToolTipsVisible(True)
        self.tests = TestMenu(self, self.tester, self.view)
        self.menuBar().addMenu(self.tests)
        self._needs_rom += self.tests.actions()
        about = self.menuBar().addMenu("&Help")
        about.addAction(self._action("&About FF4Workshop", self._about, rom=False))

    def _build_toolbar(self) -> None:
        bar = QToolBar("Main")
        bar.setObjectName("main_toolbar")
        bar.setMovable(False)
        bar.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        self.addToolBar(bar)
        canvas = self.view.canvas

        self.modes = QActionGroup(self)
        for mode, name, tip in (
            (TILES, "Tiles", "Paint the map, and change its properties"),
            (OBJECTS, "Objects", "Chests, doors, events and characters"),
            (EVENTS, "Events", "The scripts used on this map"),
        ):
            action = self._action(
                name,
                lambda on, m=mode: on and self._set_mode(m),
                f"F{mode + 1}",
                check=mode == TILES,
            )
            action.setToolTip(f"{tip} (F{mode + 1})")
            self.modes.addAction(action)
            bar.addAction(action)
            self.view_menu.addAction(action)
        bar.addSeparator()
        self.view_menu.addSeparator()

        self.markers = self._action("Markers", canvas.set_markers, "M", check=False)
        self.markers.setToolTip("Outline chests, doors, events and characters (M)")
        self.animate = self._action("Animate", canvas.set_animated, "A", check=True)
        self.animate.setToolTip("Play water, lights and characters (A)")
        option = canvas.set_option
        toggles = [
            ("Layer 1", lambda on: option("show_layer1", on), "1", True, "Show layer 1 (1)"),
            ("Layer 2", lambda on: option("show_layer2", on), "2", True, "Show layer 2 (2)"),
            ("Characters", lambda on: option("show_characters", on), "3", True,
             "Show characters (3)"),
            None,
            self.markers,
            ("Walkable", canvas.set_walking, "W", False,
             "Red tiles cannot be walked on. Blue ones only at the lower level (W)"),
            ("Grid", canvas.set_grid, "G", False, "Show the tile grid (G)"),
            self.animate,
        ]  # fmt: skip
        self.layer_toggles: list[QAction] = []
        label = QLabel("Show")
        label.setContentsMargins(M, 0, M, 0)
        bar.addWidget(label)
        for item in toggles:
            if item is None:
                bar.addSeparator()
                self.view_menu.addSeparator()
                continue
            if isinstance(item, tuple):
                name, slot, key, on, tip = item
                item = self._action(name, slot, key, check=on)
                item.setToolTip(tip)
                if name.startswith("Layer"):
                    self.layer_toggles.append(item)
            bar.addAction(item)
            self.view_menu.addAction(item)
        hidden = self._action(
            "Characters hidden at game start", lambda on: option("show_hidden", on), check=False
        )
        self.view_menu.addAction(hidden)

        self.view_menu.addSeparator()
        zoom_in = self._action(
            "Zoom in", lambda: canvas.step_zoom(1), QKeySequence.StandardKey.ZoomIn
        )
        zoom_out = self._action(
            "Zoom out", lambda: canvas.step_zoom(-1), QKeySequence.StandardKey.ZoomOut
        )
        self.view_menu.addActions([zoom_in, zoom_out])

        gap = QWidget()
        gap.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bar.addWidget(gap)
        self.zoom = QComboBox(toolTip="Zoom (Ctrl+wheel on the map)")
        self.zoom.addItems([f"{zoom * 100}%" for zoom in ZOOMS])
        self.zoom.setCurrentIndex(ZOOMS.index(canvas.zoom))
        self.zoom.activated.connect(lambda index: canvas.set_zoom(ZOOMS[index]))
        canvas.zoom_changed.connect(lambda zoom: self.zoom.setCurrentIndex(ZOOMS.index(zoom)))
        bar.addWidget(self.zoom)
        self._needs_rom.append(self.zoom)

    def _build_paint_bar(self) -> None:
        self.addToolBarBreak()
        self.paint_bar = PaintBar(self.view.painter, self)
        self.addToolBar(self.paint_bar)
        self.edit_menu.addSeparator()
        self.edit_menu.addActions(
            [
                self.paint_bar.copy,
                self.paint_bar.paste,
                self.paint_bar.select_all,
                self.paint_bar.deselect,
            ]
        )
        self.object_bar = ObjectBar(self.view.objects, self)
        self.addToolBar(self.object_bar)
        self.edit_menu.addActions(self.object_bar.edit_actions)
        self.view.objects.hint.connect(lambda text: self.statusBar().showMessage(text, 8000))
        self.view.edited.connect(self._update)
        self.view.painter.hint.connect(lambda text: self.statusBar().showMessage(text, 6000))
        self.view.layer_needed.connect(self._show_layer)

    def _show_layer(self, layer: int) -> None:
        self.layer_toggles[layer].setChecked(True)

    def _build_status(self) -> None:
        self.position = QLabel()
        self.space = RoomButton()
        self.space.clicked.connect(self.show_room)
        self._needs_rom.append(self.space)
        self.testing_as = QLabel()
        for label in (self.position, self.testing_as):
            label.setContentsMargins(M, 0, M, 0)
        self.tester.changed.connect(self._update)
        self.tester.started.connect(
            lambda name: self.statusBar().showMessage(f"Test started: {name}", 5000)
        )
        self.statusBar().setSizeGripEnabled(False)
        self.statusBar().addWidget(self.position, 1)
        self.statusBar().addPermanentWidget(self.testing_as)
        self.statusBar().addPermanentWidget(self.space)

    # State

    def _update(self) -> None:
        ready = self.session is not None
        for item in self._needs_rom:
            item.setEnabled(ready)
        undo, redo = (self.session.undo_name, self.session.redo_name) if ready else (None, None)
        self.undo.setEnabled(bool(undo))
        self.undo.setText(f"&Undo {undo.lower()}" if undo else "&Undo")
        self.redo.setEnabled(bool(redo))
        self.redo.setText(f"&Redo {redo.lower()}" if redo else "&Redo")
        self.view.canvas.set_animated(ready and self.animate.isChecked())
        name = "FF4Workshop"
        if ready:
            name = f"{self.session.project.name}[*] - {name}"
            self.testing_as.setText(f"Tests start at: {self.tester.point.name}")
            self.space.show_room(self.session, self.view.map_room())
        self.paint_bar.set_active(ready and self.view.mode == TILES)
        self.object_bar.set_active(ready and self.view.mode == OBJECTS)
        self.setWindowTitle(name)
        self.setWindowModified(ready and self.session.is_dirty)

    def _set_mode(self, mode: int) -> None:
        self.view.set_mode(mode)
        self.paint_bar.set_active(mode == TILES and self.session is not None)
        self.object_bar.set_active(mode == OBJECTS and self.session is not None)
        self.markers.setChecked(mode != TILES)

    def _map_opened(self, number: int) -> None:
        self.state.set_value("map", number)
        self._update()

    def _undo(self) -> None:
        self.view.painter.cancel()
        self.view.reload(self.session.undo())
        self._update()

    def _redo(self) -> None:
        self.view.painter.cancel()
        self.view.reload(self.session.redo())
        self._update()

    def show_room(self) -> None:
        RoomDialog(self, self.session).exec()
        self._update()

    # Files

    def open_path(self, path: Path, first_map: int | None = None) -> bool:
        """Open a project, or start a new one from a ROM."""
        try:
            if path.suffix.lower() == SUFFIX:
                session = Session.open(path)
            else:
                session = Session.new(RomImage.load(path), "Untitled")
        except WorkshopError as error:
            self._problem("This file cannot be opened.", error)
            return False
        self.view.close_windows()
        self.session = session
        self.state.set_value("last", str(path.resolve()))
        self.view.load(session)
        self.tests.close_windows()
        self.tester.load(self.view.maps, self.view.events)
        self.pages.setCurrentWidget(self.view)
        number = first_map if first_map is not None else self.state.value("map", 0, int)
        self.view.open_map(number if 0 <= number < self.view.maps.count else 0)
        self.view.canvas.setFocus()
        self._update()
        return True

    def open_last(self) -> None:
        last = self.state.value("last", "", str)
        if last and Path(last).is_file():
            self.open_path(Path(last))

    def choose_rom(self) -> None:
        if self._may_close():
            name, _ = QFileDialog.getOpenFileName(self, "Choose ROM", self._folder(), _ROM_FILES)
            if name:
                self.open_path(Path(name))

    def choose_project(self) -> None:
        if self._may_close():
            name, _ = QFileDialog.getOpenFileName(
                self, "Open project", self._folder(), _PROJECT_FILES
            )
            if name:
                self.open_path(Path(name))

    def save(self) -> bool:
        if self.session.project.path is None:
            return self.save_as()
        return self._try("The project could not be saved.", self.session.save)

    def save_as(self) -> bool:
        name = self._ask_save("Save project", "", _PROJECT_FILES, SUFFIX)
        if not name:
            return False
        self.session.project.name = name.stem
        done = self._try("The project could not be saved.", lambda: self.session.save(name))
        if done:
            self.state.set_value("last", str(name))
        return done

    def export_as_rom(self) -> None:
        self._export("Export ROM", " (edited)", "SNES ROM (*.sfc)", ".sfc", export_rom)

    def export_as_patch(self) -> None:
        self._export("Export patch", "", "BPS patch (*.bps)", ".bps", export_patch)

    def _export(self, title: str, extra: str, files: str, suffix: str, work) -> None:
        if not may_export(self, self.view.checks, self.view.maps):
            return
        if not make_room(self, self.session):
            return
        self._update()
        name = self._ask_save(title, extra, files, suffix)
        if name and self._try("Export failed.", lambda: work(self.session, name)):
            self.statusBar().showMessage(f"Exported {name.name}", 5000)

    def _ask_save(self, title: str, extra: str, files: str, suffix: str) -> Path | None:
        suggested = Path(self._folder()) / f"{self.session.project.name}{extra}{suffix}"
        name, _ = QFileDialog.getSaveFileName(self, title, str(suggested), files)
        if not name:
            return None
        path = Path(name)
        return path if path.suffix.lower() == suffix else path.with_name(path.name + suffix)

    def _folder(self) -> str:
        last = self.state.value("last", "", str)
        return str(Path(last).parent) if last else str(Path.home())

    def _try(self, problem: str, work) -> bool:
        try:
            work()
        except (WorkshopError, OSError) as error:
            self._problem(problem, error)
            return False
        self.view.canvas.setFocus()
        self._update()
        return True

    def _problem(self, summary: str, error: Exception) -> None:
        box = QMessageBox(QMessageBox.Icon.Warning, "FF4Workshop", summary, parent=self)
        box.setInformativeText(str(error))
        box.exec()

    def _may_close(self) -> bool:
        if not self.session or not self.session.is_dirty:
            return True
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self,
            "FF4Workshop",
            f"Save the changes to {self.session.project.name}?",
            buttons.Save | buttons.Discard | buttons.Cancel,
        )
        return self.save() if answer == buttons.Save else answer == buttons.Discard

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if not self._may_close():
            event.ignore()
            return
        self.tests.close_windows()
        self.view.close_windows()
        self.state.save(self, self.view.splitters)
        event.accept()

    def _about(self) -> None:
        QMessageBox.about(
            self,
            "About FF4Workshop",
            f"<b>FF4Workshop {__version__}</b><p>An editor for Final Fantasy IV on the SNES.</p>"
            "<p>Its data definitions come from the everything8215/ff4 disassembly. "
            "FF4Workshop is free software under the GPL, version 3.</p>",
        )
