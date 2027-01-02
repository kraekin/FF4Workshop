"""The main window: menus, toolbar, status bar, and opening and saving."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QMainWindow,
    QSizePolicy,
    QStackedWidget,
    QToolBar,
    QWidget,
)

from ff4workshop.errors import WorkshopError
from ff4workshop.project.document import SUFFIX
from ff4workshop.project.session import Session
from ff4workshop.rom.image import RomImage
from ff4workshop.services.new_rooms import shown_maps
from ff4workshop.ui.animation_tool import AnimationTool
from ff4workshop.ui.autosave import Autosave
from ff4workshop.ui.build_tool import BuildTool
from ff4workshop.ui.cutscene_tool import CutsceneTool
from ff4workshop.ui.data_tool import DataTool
from ff4workshop.ui.fields import UndoKeys
from ff4workshop.ui.kit import M, S, WindowState
from ff4workshop.ui.main_menus import MainMenus
from ff4workshop.ui.map_view import EVENTS, OBJECTS, TILES, MapView
from ff4workshop.ui.music_tool import MusicTool
from ff4workshop.ui.object_bar import ObjectBar
from ff4workshop.ui.paint_bar import PaintBar
from ff4workshop.ui.picture_bar import FIT
from ff4workshop.ui.picture_tool import PictureTool
from ff4workshop.ui.project_files import ProjectFiles
from ff4workshop.ui.room import RoomButton, RoomDialog
from ff4workshop.ui.start_page import StartPage
from ff4workshop.ui.switch_tool import SwitchTool
from ff4workshop.ui.tester import Tester
from ff4workshop.ui.text_tool import TextTool

_NOT_ON_WORLDS = "World maps have one layer and no characters"


class MainWindow(ProjectFiles, MainMenus, QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.session: Session | None = None
        self._expanded = False
        """The ROM size that the map view was last drawn for."""
        self.state = WindowState("main")
        self._undo_keys = UndoKeys(self)
        self.autosave = Autosave(self, lambda text: self.statusBar().showMessage(text, 10_000))
        self.view = MapView()
        self.tester = Tester(self)
        self.texts = TextTool(self, self.view, self.tester, self._undo, self._redo)
        self.texts.edited.connect(self._text_edited)
        self.switches = SwitchTool(self, self.view)
        self.switches.edited.connect(self._update)
        self.switches.events_wanted.connect(lambda: self.modes.actions()[EVENTS].setChecked(True))
        self.view.event_wanted.connect(self.switches.open_event)
        self.data = DataTool(self, self.view)
        self.data.edited.connect(self._data_edited)
        self.data.follow.connect(self.switches.go_to)
        self.data.open_event.connect(self.switches.open_event)
        self.data.test_battle.connect(
            lambda battle: self.tester.battle(battle, self.view.scene.map.number)
        )
        self.pictures = PictureTool(self, self.view, self.data)
        self.pictures.edited.connect(self._pictures_edited)
        self.builder = BuildTool(self, self.view, self.pictures)
        self.builder.edited.connect(self._pictures_edited)
        self.animations = AnimationTool(self, self.view, self.data, self.pictures)
        self.animations.edited.connect(self._pictures_edited)
        self.music = MusicTool(self, self.view, self.data, self.switches)
        self.music.edited.connect(self._update)
        self.music.names_changed.connect(self._names_changed)
        self.cutscenes = CutsceneTool(self, self.view, self.data, self.switches, self.tester)
        self.cutscenes.edited.connect(self._update)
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
        self.setMinimumSize(990, 600)
        self.resize(1360, 860)
        self.state.restore(self, self.view.splitters)
        self._update()

    # Building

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
            (EVENTS, "Events", "The events used on this map"),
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
             "Red tiles cannot be walked on. Blue ones only at the lower level. For a world map, "
             "the Map page on the right can show it for vehicles (W)"),
            ("Grid", canvas.set_grid, "G", False, "Show the tile grid (G)"),
            self.animate,
        ]  # fmt: skip
        self.layer_toggles: list[QAction] = []
        self._field_only: dict[QAction, str] = {}
        label = QLabel("Show:")
        label.setProperty("role", "bar")
        label.setContentsMargins(S, 0, S, 0)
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
                if name in ("Layer 2", "Characters"):
                    self._field_only[item] = tip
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
        whole = self._action("Fit the map to the window", canvas.fit, "Ctrl+0")
        self.view_menu.addActions([zoom_in, zoom_out, whole])

        gap = QWidget()
        gap.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bar.addWidget(gap)
        self.zoom = QComboBox(toolTip="Zoom (Ctrl+wheel on the map). Fit shows all of it (Ctrl+0)")
        self.zoom.activated.connect(self._zoom_chosen)
        canvas.zoom_changed.connect(self._show_zoom)
        canvas.fit_changed.connect(self._show_zoom)
        self._show_zoom()
        bar.addWidget(self.zoom)
        self._needs_rom.append(self.zoom)

    def _show_zoom(self) -> None:
        """World maps can be shown smaller than field maps."""
        canvas = self.view.canvas
        names = [FIT, *(f"{zoom * 100:.0f}%" for zoom in canvas.zooms)]
        if names != [self.zoom.itemText(i) for i in range(self.zoom.count())]:
            self.zoom.clear()
            self.zoom.addItems(names)
        fitting = canvas.fitting or canvas.zoom not in canvas.zooms
        self.zoom.setCurrentIndex(0 if fitting else canvas.zooms.index(canvas.zoom) + 1)

    def _zoom_chosen(self, index: int) -> None:
        canvas = self.view.canvas
        if index:
            canvas.set_zoom(canvas.zooms[index - 1])
        else:
            canvas.fit()

    def _build_paint_bar(self) -> None:
        self.addToolBarBreak()
        self.paint_bar = PaintBar(self.view.painter, self)
        self.addToolBar(self.paint_bar)
        self.edit_menu.addSeparator()
        self.edit_menu.addActions(self.paint_bar.edit_actions)
        self.view.tile_actions = self.paint_bar.menu_actions
        self.object_bar = ObjectBar(self.view.objects, self)
        self.addToolBar(self.object_bar)
        self.edit_menu.addActions(self.object_bar.edit_actions)
        self.view.objects.hint.connect(lambda text: self.statusBar().showMessage(text, 8000))
        self.view.scripts.hint.connect(lambda text: self.statusBar().showMessage(text, 6000))
        self.view.script_place.shortcuts = [self.undo, self.redo, self.save_action]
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
        scene = self.view.scene if ready else None
        world = scene is not None and scene.map.world is not None
        for action, tip in self._field_only.items():
            action.setEnabled(ready and not world)
            action.setToolTip(_NOT_ON_WORLDS if world else tip)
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
            if self.session.expanded != self._expanded:
                # Some problems on the map depend on the size.
                self._expanded = self.session.expanded
                self.view.reload()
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
        self._show_change(self.session.undo())
        self.view.painter.follow_undo()

    def _redo(self) -> None:
        self.view.painter.cancel()
        self._show_change(self.session.redo())
        self.view.painter.follow_undo()

    def _show_change(self, place: object) -> None:
        if self.pictures.show_place(place) or self.animations.show_place(place):
            self.texts.refresh()
        elif self.music.show_place(place) or self.cutscenes.show_place(place):
            self.texts.refresh()
        elif self.data.show_place(place):
            self.texts.refresh()
        elif not self.texts.show_place(place):
            self.view.reload(place)
            self.texts.refresh()
            self.data.refresh()
        else:
            self.data.refresh()
        self.switches.refresh()
        self.pictures.refresh()
        self.builder.refresh()
        self.animations.refresh()
        self.music.refresh()
        self.cutscenes.refresh()
        self._update()

    def _text_edited(self) -> None:
        self.data.refresh()
        self.switches.refresh()
        self._update()

    def _data_edited(self) -> None:
        self.texts.refresh()
        self.switches.refresh()
        self._update()

    def _pictures_edited(self) -> None:
        self.texts.refresh()
        self.cutscenes.refresh()
        self._update()

    def _names_changed(self) -> None:
        """Songs and sounds have other names. The other windows show them too."""
        self.view.texts_changed()
        self.data.refresh()
        self.animations.refresh()
        self.cutscenes.refresh()

    def show_room(self) -> None:
        RoomDialog(self, self.session).exec()
        self._update()

    # Opening and closing

    def open_path(self, path: Path, first_map: int | None = None) -> bool:
        """Open a project, or start a new one from a ROM."""
        if not self.texts.close():
            return False
        try:
            if path.suffix.lower() == SUFFIX:
                session = Session.open(path)
            else:
                session = Session.new(RomImage.load(path), "Untitled")
        except WorkshopError as error:
            self._problem("This file cannot be opened.", error)
            return False
        self.show_session(session, first_map)
        self.state.set_value("last", str(path.resolve()))
        return True

    def show_session(self, session: Session, first_map: int | None = None) -> None:
        """Work on another project from now on."""
        self.view.close_windows()
        self.switches.close()
        self.cutscenes.close()
        self.music.close()
        self.animations.close()
        self.builder.close()
        self.pictures.close()
        self.data.close()
        self.session, self._expanded = session, session.expanded
        self.autosave.watch(session)
        if session.project.path:
            self.state.set_value("last", str(session.project.path))
        self.view.load(session)
        self.tests.close_windows()
        self.tester.load(self.view.maps, self.view.events)
        self.pages.setCurrentWidget(self.view)
        number = first_map if first_map is not None else self.state.value("map", 0, int)
        self.view.open_map(number if number in shown_maps(self.view.maps) else 0)
        self.view.canvas.setFocus()
        self._update()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if not self.texts.close() or not self._may_close():
            event.ignore()
            return
        self.autosave.stop()
        self.tests.close_windows()
        self.view.close_windows()
        self.switches.close()
        self.cutscenes.close()
        self.music.close()
        self.animations.close()
        self.builder.close()
        self.pictures.close()
        self.data.close()
        self.state.save(self, self.view.splitters)
        event.accept()
