"""The map editing area: map list, canvas, script drawer and the two right panels."""

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import QSplitter, QVBoxLayout, QWidget

from ff4workshop.model.maps import EventTrigger, MapObject, Npc
from ff4workshop.project.session import Session
from ff4workshop.services.details import Details, describe, describe_map, describe_tile
from ff4workshop.services.events import Events, Script, Step
from ff4workshop.services.maps import Maps
from ff4workshop.services.scene import CELLS, Scene
from ff4workshop.ui.kit import M
from ff4workshop.ui.map_canvas import MapCanvas
from ff4workshop.ui.map_list import MapList
from ff4workshop.ui.script_drawer import ScriptDrawer
from ff4workshop.ui.side_panels import DetailsPanel, TopPanel

TILES, OBJECTS, EVENTS = range(3)


class MapView(QWidget):
    map_opened = Signal(int)
    status = Signal(str)
    menu_wanted = Signal(int, int, QPoint)
    test_script = Signal(object, object, bool)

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
        self.details = DetailsPanel()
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
        self.right.addWidget(self.details)
        self.right.setSizes([480, 320])
        self.across = QSplitter(Qt.Orientation.Horizontal, childrenCollapsible=False)
        for widget, width in ((self.list, 170), (self.middle, 320), (self.right, 230)):
            widget.setMinimumWidth(width)
            self.across.addWidget(widget)
        self.across.setStretchFactor(1, 1)
        self.across.setSizes([240, 800, 290])
        self.drawer.setMinimumHeight(110)
        self.top.setMinimumHeight(120)
        self.details.setMinimumHeight(120)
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
        self.canvas.double_clicked.connect(self._cell_double_clicked)
        self.canvas.hovered.connect(self._hovered)
        self.top.palette_view.picked.connect(self._show_tile)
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
        self.scene = None
        self.list.load(self.maps)

    def open_map(self, number: int) -> None:
        if self.scene and self.scene.map.number == number:
            return
        game_map = self.maps.get(number)
        self.scene = Scene(self.maps, game_map)
        self.last_cell = None
        if game_map.layer1 is None:
            message = "This map number has no layout. The game never uses it."
            self.canvas.set_scene(None, message)
        else:
            self.canvas.set_scene(self.scene)
        self.top.palette_view.set_scene(self.scene)
        self.top.palette_view.select(None)
        self.top.objects.load(self.maps, game_map.objects)
        self.top.scripts.load(self.events.on_map(game_map))
        self.drawer.clear()
        self.details.show_details(describe_map(self.maps, game_map))
        self.list.select(number)
        self.map_opened.emit(number)

    def go_to(self, number: int, x: int, y: int) -> None:
        self.open_map(number)
        self.last_cell = (x, y)
        self.canvas.select_cell(x, y)
        self.canvas.show_cell(x, y)

    def set_mode(self, mode: int) -> None:
        self.mode = mode
        self.top.setCurrentIndex(mode)
        self.drawer.setVisible(mode == EVENTS)
        if self.scene:
            self._clear_selection()

    # Selecting

    def _clear_selection(self) -> None:
        self.canvas.select_object(None)
        self.top.palette_view.select(None)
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
            self._show_tile(self.scene.map.layer1[y * CELLS + x])
            self.canvas.select_cell(x, y)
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
        if self.mode == TILES:
            self._cell_clicked(x, y)
        self.menu_wanted.emit(x, y, place)

    def _cell_double_clicked(self, x: int, y: int) -> None:
        for item in self._objects_at(x, y):
            target = describe(self.maps, item).target
            if target:
                self.go_to(*target)
                return

    def _show_tile(self, tile: int) -> None:
        self.canvas.select_object(None)
        self.top.palette_view.select(tile)
        self.details.show_details(describe_tile(tile, self.scene.flags[tile]))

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
        if x < 0 or not self.scene:
            self.status.emit("")
            return
        names = [describe(self.maps, item).title for item in self._objects_at(x, y)]
        tile = self.scene.map.layer1[y * CELLS + x]
        self.status.emit("    ".join([f"{x}, {y}", f"Tile {tile}", *names[:3]]))
