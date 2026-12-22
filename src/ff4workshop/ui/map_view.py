"""The map editing area: map list, canvas, script drawer and the two right panels."""

from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import QMessageBox, QSplitter, QVBoxLayout, QWidget

from ff4workshop.errors import WorkshopError
from ff4workshop.model.maps import EventTrigger, GameMap, MapObject, Npc
from ff4workshop.project.session import Session
from ff4workshop.services.checks import Checks
from ff4workshop.services.details import Details, describe, describe_map
from ff4workshop.services.events import Events, Script, Step
from ff4workshop.services.export import PoolUse, room_for
from ff4workshop.services.map_editing import LAYER_NAMES, MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.painting import LAYER2, Pattern, differences
from ff4workshop.services.scene import CELLS, Scene
from ff4workshop.ui.kit import M
from ff4workshop.ui.map_canvas import MapCanvas
from ff4workshop.ui.map_list import MapList
from ff4workshop.ui.painter import Painter
from ff4workshop.ui.panels import BottomPanel, TopPanel
from ff4workshop.ui.script_drawer import ScriptDrawer
from ff4workshop.ui.shared_question import EVERYWHERE, EXPAND, SEPARATE, ask_shared
from ff4workshop.ui.tileset_dialog import TilesetDialog

TILES, OBJECTS, EVENTS = range(3)


class MapView(QWidget):
    map_opened = Signal(int)
    status = Signal(str)
    menu_wanted = Signal(int, int, QPoint)
    test_script = Signal(object, object, bool)
    edited = Signal()
    layer_needed = Signal(int)
    """A hidden layer is about to be painted on."""

    def __init__(self) -> None:
        super().__init__()
        self.maps: Maps | None = None
        self.events: Events | None = None
        self.scene: Scene | None = None
        self.mode = TILES
        self.last_cell: tuple[int, int] | None = None
        """The tile that was clicked last on this map."""
        self.list = MapList()
        self.canvas = MapCanvas()
        self.drawer = ScriptDrawer()
        self.top = TopPanel()
        self.bottom = BottomPanel(self.edit)
        self.details = self.bottom.details
        self.painter = Painter(self.canvas, self._may_edit)
        self.editor: MapEditor | None = None
        self.checks: Checks | None = None
        self.tileset: TilesetDialog | None = None
        self._agreed: set[tuple[str, int]] = set()
        """Shared layouts that the user wants to change everywhere."""
        self._build()
        self._connect()

    def _build(self) -> None:
        self.middle = QSplitter(Qt.Orientation.Vertical, childrenCollapsible=False)
        self.middle.addWidget(self.canvas)
        self.middle.addWidget(self.drawer)
        self.middle.setStretchFactor(0, 1)
        self.middle.setSizes([600, 220])
        self.right = QSplitter(Qt.Orientation.Vertical, childrenCollapsible=False)
        self.right.addWidget(self.top)
        self.right.addWidget(self.bottom)
        self.right.setSizes([460, 340])
        self.across = QSplitter(Qt.Orientation.Horizontal, childrenCollapsible=False)
        for widget, width in ((self.list, 170), (self.middle, 320), (self.right, 230)):
            widget.setMinimumWidth(width)
            self.across.addWidget(widget)
        self.across.setStretchFactor(1, 1)
        self.across.setSizes([240, 800, 290])
        self.drawer.setMinimumHeight(110)
        self.top.setMinimumHeight(120)
        self.bottom.setMinimumHeight(140)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(M, M, M, M)
        layout.addWidget(self.across)
        self.set_mode(TILES)

    @property
    def splitters(self) -> list[QSplitter]:
        return [self.across, self.middle, self.right]

    def _connect(self) -> None:
        self.list.chosen.connect(self.open_map)
        self.canvas.clicked.connect(self._cell_clicked)
        self.canvas.dragged.connect(self._dragged)
        self.canvas.released.connect(self.painter.release)
        self.canvas.clicked_outside.connect(self.painter.deselect)
        self.canvas.double_clicked.connect(self._cell_double_clicked)
        self.painter.changed.connect(self._painter_changed)
        self.painter.edited.connect(self._edited)
        self.painter.picked.connect(self.bottom.show_tile)
        self.painter.failed.connect(self._failed)
        self.canvas.hovered.connect(self._hovered)
        self.top.palette_view.picked.connect(self._palette_picked)
        self.top.stamps.picked.connect(self.painter.set_pattern)
        self.top.stamps.save_wanted.connect(self.save_stamp)
        self.top.stamps.failed.connect(self._failed)
        self.bottom.map_form.open_map.connect(self.open_map)
        self.bottom.tile_form.change_look.connect(self._open_tileset)
        self.top.objects.picked.connect(self._show_object)
        self.top.scripts.picked.connect(self._show_script)
        self.drawer.picked.connect(self._show_step)
        self.drawer.test_wanted.connect(self.test_script)
        self.canvas.menu_wanted.connect(self._menu_wanted)
        self.details.follow.connect(self.go_to)

    # Opening

    def load(self, session: Session) -> None:
        self.maps = Maps(session)
        self.events = Events(self.maps)
        self.editor = MapEditor(self.maps)
        original = Session.new(session.rom, "Original")
        self.checks = Checks(self.maps, Maps(original))
        self.bottom.set_project(self.maps, self.editor)
        self._agreed.clear()
        self.scene = None
        self.list.load(self.maps)

    def open_map(self, number: int) -> None:
        if self.scene and self.scene.map.number == number:
            return
        self.painter.cancel()
        self.last_cell = None
        self._show_scene(self.maps.get(number))
        self.bottom.show_map()
        self.drawer.clear()
        self.list.select(number)
        self.map_opened.emit(number)

    def _show_scene(self, game_map: GameMap) -> None:
        """Draw a map from the start, after opening it or a change to how it looks."""
        time = self.scene.time if self.scene else 0
        self.scene = Scene(self.maps, game_map)
        self.scene.advance(time)
        if game_map.layer1 is None:
            message = "This map number has no layout. The game never uses it."
            self.canvas.set_scene(None, message)
        else:
            self.canvas.set_scene(self.scene)
        self.top.palette_view.set_scene(self.scene)
        self.top.stamps.set_scene(self.scene)
        self.top.objects.load(self.maps, game_map.objects)
        self.top.scripts.load(self.events.on_map(game_map))
        self.details.show_details(describe_map(self.maps, game_map))
        self.painter.load(self.editor, self.scene)
        self._refresh_forms()

    def reload(self, number: int | None = None) -> None:
        """Show the project as it is now, after an edit or undo."""
        self.painter.cancel()
        old = self.scene.map
        if number is not None and number != old.number:
            self.open_map(number)
            return
        new = self.maps.get(old.number)
        same_look = replace(new, layer1=old.layer1, layer2=old.layer2) == old
        same_layers = (new.layer1 is None, new.layer2 is None) == (
            old.layer1 is None,
            old.layer2 is None,
        )
        if not (same_look and same_layers and self.scene.is_current()):
            self._show_scene(new)
            self.list.refresh(self.maps, new.number)
            if self.tileset:
                self.tileset.load(self.scene)
            return
        for layer, tiles in enumerate((new.layer1, new.layer2)):
            now = self.scene.layer(layer)
            if tiles != now:
                self.canvas.paint(layer, differences(now, tiles))
        self._refresh_forms()

    def _refresh_forms(self) -> None:
        problems = self.checks.lost_triggers(self.scene.map)
        self.canvas.set_problems([(item.x, item.y) for item in problems])
        self.bottom.load(self.scene, len(problems))

    # Editing

    def edit(self, work: Callable[[], None]) -> bool:
        """Do something to the project, then show the result."""
        try:
            work()
        except WorkshopError as error:
            self._failed(str(error))
            self.reload()
            return False
        self._edited()
        return True

    def _edited(self) -> None:
        self.reload()
        self.edited.emit()

    def _failed(self, text: str) -> None:
        box = QMessageBox(QMessageBox.Icon.Warning, "FF4Workshop", "That did not work.")
        box.setParent(self.window(), box.windowFlags())
        box.setInformativeText(text)
        box.exec()

    def _may_edit(self, layer: int) -> tuple[bool, bool]:
        """Whether painting on a layer may go on, and whether the user had to be asked."""
        number = self.scene.map.number
        self.layer_needed.emit(layer)
        if layer == LAYER2 and self.scene.map.layer2 is None:
            question = f"This map has no {LAYER_NAMES[layer]}. Add one?"
            answer = QMessageBox.question(self, "FF4Workshop", question)
            yes = answer == QMessageBox.StandardButton.Yes
            return yes and self.edit(lambda: self.editor.add_layer2(number)), True
        layout = self.editor.layout_of(number, layer)
        if layout in self._agreed or len(self.editor.uses(number, layer)) == 1:
            return True, False
        free = self.editor.copy_room(number, layer)
        answer = ask_shared(self, self.maps, self.editor, self.scene.map, layer, free)
        if answer == EVERYWHERE:
            self._agreed.add(layout)
            return True, True
        if answer in (SEPARATE, EXPAND):
            expand = answer == EXPAND
            return self.edit(lambda: self.editor.separate(number, layer, expand=expand)), True
        return False, True

    def map_room(self) -> PoolUse:
        """The room where this map's first layer is stored."""
        number = self.scene.map.number if self.scene else 0
        return room_for(self.maps.session, *self.editor.layout_of(number, 0))

    def _painter_changed(self) -> None:
        pattern = self.painter.pattern
        self.top.palette_view.show_pattern(pattern)
        self.top.stamps.set_can_save(self.painter.selection is not None)
        self.bottom.map_form.brush_tile = pattern.tile

    def _palette_picked(self, pattern: Pattern) -> None:
        self.painter.set_pattern(pattern)
        if pattern.tile is not None:
            self.bottom.show_tile(pattern.tile)

    def save_stamp(self) -> None:
        pattern = self.painter.selected_pattern()
        if pattern:
            self.top.stamps.add(pattern)

    def _open_tileset(self, tile: int) -> None:
        if self.tileset is None:
            self.tileset = TilesetDialog(self.editor, self.edit, self)
        self.tileset.load(self.scene, tile)
        self.tileset.show()
        self.tileset.raise_()

    def close_windows(self) -> None:
        if self.tileset:
            self.tileset.close()
            self.tileset.deleteLater()
            self.tileset = None

    def go_to(self, number: int, x: int, y: int) -> None:
        self.open_map(number)
        self.last_cell = (x, y)
        self.canvas.select_cell(x, y)
        self.canvas.show_cell(x, y)

    def set_mode(self, mode: int) -> None:
        self.painter.cancel()
        self.mode = mode
        self.top.setCurrentIndex(mode)
        self.bottom.set_tiles(mode == TILES)
        self.canvas.set_selection(None)
        if mode != TILES:
            self.canvas.set_brush(None, False)
        elif self.scene:
            self.painter.load(self.editor, self.scene)
        self.drawer.setVisible(mode == EVENTS)
        if self.scene:
            self._clear_selection()

    # Selecting

    def _clear_selection(self) -> None:
        self.canvas.select_object(None)
        self.top.objects.select(None)
        self.top.scripts.select(None)
        self.drawer.clear()
        self.details.show_details(describe_map(self.maps, self.scene.map))

    def _objects_at(self, x: int, y: int) -> list[MapObject]:
        found = [item for item in self.scene.map.objects if (item.x, item.y) == (x, y)]
        if self.mode == EVENTS:
            found = [item for item in found if isinstance(item, EventTrigger | Npc)]
        # Characters who are there when the game starts come first.
        return sorted(found, key=lambda item: isinstance(item, Npc) and not item.visible_at_start)

    def _cell_clicked(self, x: int, y: int) -> None:
        self.last_cell = (x, y)
        if self.mode == TILES:
            self.painter.press(x, y)
            return
        found = self._objects_at(x, y)
        if not found:
            self._clear_selection()
            return
        # Clicking again moves on to the next thing in the same place.
        current = self.canvas.selected_object
        at = found.index(current) + 1 if current in found else 0
        self._show_object(found[at % len(found)])

    def _menu_wanted(self, x: int, y: int, place: QPoint) -> None:
        self.last_cell = (x, y)
        if self.mode != TILES or self.painter.selection is None:
            self.canvas.select_cell(x, y)
        self.menu_wanted.emit(x, y, place)

    def _dragged(self, x: int, y: int) -> None:
        if self.mode == TILES:
            self.painter.drag(x, y)
            self.last_cell = (min(max(x, 0), CELLS - 1), min(max(y, 0), CELLS - 1))

    def _cell_double_clicked(self, x: int, y: int) -> None:
        if self.mode == TILES:
            self._cell_clicked(x, y)
            return
        for item in self._objects_at(x, y):
            target = describe(self.maps, item).target
            if target:
                self.go_to(*target)
                return

    def _show_object(self, item: MapObject) -> None:
        self.canvas.select_object(item)
        self.canvas.show_cell(item.x, item.y)
        self.top.objects.select(item)
        self.details.show_details(describe(self.maps, item))
        if self.mode == EVENTS:
            self.top.scripts.select(item)
            scripts = self.events.on_map(self.scene.map)
            script = next((script for script in scripts if script.source == item), None)
            if script:
                self.drawer.load(script, self.events, self.scene.map)
            else:
                self.drawer.clear()

    def _show_script(self, script: Script) -> None:
        self._show_object(script.source)

    def _show_step(self, step: Step) -> None:
        if step.npc is not None:
            npcs = [item for item in self.scene.map.objects if isinstance(item, Npc)]
            self.canvas.select_object(npcs[step.npc])
            self.canvas.show_cell(npcs[step.npc].x, npcs[step.npc].y)
        rows = (("Does", step.text),)
        technical = (("Bytes", step.data.hex(" ").upper()),)
        self.details.show_details(Details("Script step", rows, technical))

    def _hovered(self, x: int, y: int) -> None:
        if x < 0 or not self.scene or self.scene.map.layer1 is None:
            self.status.emit("")
            return
        names = [describe(self.maps, item).title for item in self._objects_at(x, y)]
        cell = y * CELLS + x
        tiles = f"Tile {self.scene.map.layer1[cell]}"
        if self.scene.map.layer2:
            tiles += f", behind it {self.scene.map.layer2[cell]}"
        area = self.painter.selection
        if self.mode == TILES and area and area[2:] != (1, 1):
            names.insert(0, f"Selected {area[2]} by {area[3]}")
        self.status.emit("    ".join([f"{x}, {y}", tiles, *names[:3]]))
