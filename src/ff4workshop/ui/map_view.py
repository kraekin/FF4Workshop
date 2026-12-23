"""The map editing area: map list, canvas, script drawer and the two right panels."""

from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import QMessageBox, QSplitter, QVBoxLayout, QWidget

from ff4workshop.errors import WorkshopError
from ff4workshop.model.maps import GameMap, MapObject
from ff4workshop.project.session import Session
from ff4workshop.services.checks import Checks, Problem
from ff4workshop.services.details import describe, describe_map
from ff4workshop.services.event_editing import EventEditor
from ff4workshop.services.events import Events
from ff4workshop.services.export import PoolUse, room_for
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.new_rooms import NewRooms
from ff4workshop.services.object_editing import ObjectEditor
from ff4workshop.services.painting import Pattern, differences
from ff4workshop.services.scene import Scene, open_scene
from ff4workshop.services.world_rules import PLACES
from ff4workshop.services.world_scene import WorldScene
from ff4workshop.ui.event_panel import EventPanel
from ff4workshop.ui.event_tools import EventTools
from ff4workshop.ui.kit import M
from ff4workshop.ui.map_canvas import MapCanvas
from ff4workshop.ui.map_list import MapList
from ff4workshop.ui.map_mouse import EVENTS, OBJECTS, TILES, MapMouse
from ff4workshop.ui.new_room_dialog import choose_map
from ff4workshop.ui.object_tools import ObjectTools
from ff4workshop.ui.painter import Painter
from ff4workshop.ui.panels import BottomPanel, TopPanel
from ff4workshop.ui.script_drawer import ScriptDrawer
from ff4workshop.ui.script_place import ScriptPlace
from ff4workshop.ui.shared_question import SharedLayouts
from ff4workshop.ui.tileset_windows import TilesetWindows


class MapView(MapMouse, QWidget):
    map_opened = Signal(int)
    status = Signal(str)
    menu_wanted = Signal(int, int, QPoint)
    test_script = Signal(object, object, bool)
    edited = Signal()
    text_wanted = Signal(object)
    data_wanted = Signal(object)
    """An item, spell, shop or character to show in its window."""
    layer_needed = Signal(int)
    """A hidden layer is about to be painted on."""

    def __init__(self) -> None:
        super().__init__()
        self.maps: Maps | None = None
        self.events: Events | None = None
        self.scene: Scene | WorldScene | None = None
        self.mode = TILES
        self.last_cell: tuple[int, int] | None = None
        """The tile that was clicked last on this map."""
        self.list = MapList()
        self.canvas = MapCanvas()
        self.scripts = EventTools(self)
        self.drawer = ScriptDrawer(self.scripts)
        self.top = TopPanel()
        self.painter = Painter(self.canvas, self.may_paint)
        self.objects = ObjectTools(self)
        self.bottom = BottomPanel(self.edit, self.objects)
        self.details = self.bottom.details
        self.event_panel = EventPanel(self.scripts)
        self.bottom.add_events(self.event_panel)
        self.script_place = ScriptPlace(self, self.event_panel)
        self._problems: list[Problem] = []
        self.editor: MapEditor | None = None
        self.checks: Checks | None = None
        self.tilesets = TilesetWindows(self, self.edit)
        self._shared = SharedLayouts(self)
        self._left_at: dict[int, tuple[int, int]] = {}
        """The tile in the middle of the window when each world map was shown last."""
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
        for widget, width in ((self.list, 170), (self.middle, 480), (self.right, 280)):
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
        self.canvas.released.connect(self._released)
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
        self.bottom.map_form.room_wanted.connect(self.make_room_here)
        self.bottom.tile_form.change_look.connect(self.tilesets.open)
        self.bottom.world_tile_form.change_look.connect(self.tilesets.open)
        self.bottom.world_form.vehicle_chosen.connect(self.canvas.set_vehicle)
        self.bottom.world_form.areas_changed.connect(self._show_areas)
        self.top.objects.picked.connect(lambda item: self.show_object(item))
        self.top.scripts.picked.connect(lambda script: self.show_object(script.source))
        self.scripts.chosen.connect(self.show_steps)
        self.scripts.text_wanted.connect(self.text_wanted)
        self.scripts.data_wanted.connect(self.data_wanted)
        self.drawer.window_wanted.connect(self.script_place.toggle)
        self.drawer.test_wanted.connect(self.test_script)
        self.drawer.text_wanted.connect(self.text_wanted)
        self.bottom.map_form.text_wanted.connect(self.text_wanted)
        for form in (self.bottom.map_form, self.bottom.world_form):
            form.data_wanted.connect(self.data_wanted)
        self.canvas.menu_wanted.connect(self._menu_wanted)
        self.details.follow.connect(self.go_to)
        self.bottom.object_form.follow.connect(self.go_to)

    # Opening

    def load(self, session: Session) -> None:
        self.maps = Maps(session)
        self.events = Events(self.maps)
        self.editor = MapEditor(self.maps)
        original = Session.new(session.rom, "Original")
        self.checks = Checks(self.maps, Maps(original))
        self.bottom.set_project(self.maps, self.editor)
        self._shared.forget()
        self._left_at.clear()
        self.scene = None
        self.objects.load(ObjectEditor(self.maps, self.events, self.editor))
        self.scripts.load(EventEditor(self.events, self.objects.editor), Events(Maps(original)))
        self.list.load(self.maps)

    def open_map(self, number: int) -> None:
        if self.scene and self.scene.map.number == number:
            return
        self.painter.cancel()
        self.objects.cancel()
        if self.scene and self.scene.map.world is not None:
            self._left_at[self.scene.map.number] = self.canvas.centre_cell()
        self.last_cell = None
        self._show_scene(self.maps.get(number))
        self.tilesets.map_changed()
        if self.scene.map.world is not None:
            first = next(((o.x, o.y) for o in self.scene.map.objects), (0, 0))
            place = self._left_at.get(number, first)
            self.canvas.centre_on(*place)
            self.bottom.world_form.show_tile(*place)
        self.bottom.show_map()
        self.scripts.open(None)
        self.list.select(number)
        self.map_opened.emit(number)

    def _show_scene(self, game_map: GameMap) -> None:
        """Draw a map from the start, after opening it or a change to how it looks."""
        time = self.scene.time if self.scene else 0
        self.scene = open_scene(self.maps, game_map)
        self.scene.advance(time)
        if game_map.layer1 is None:
            message = "The game never uses this map number"
            self.canvas.set_scene(None, message)
        else:
            self.canvas.set_scene(self.scene)
        if game_map.world is not None:
            places = PLACES[game_map.world]
            self.canvas.set_places([(p.x, p.y, p.width, p.height) for p in places])
        self.top.palette_view.set_scene(self.scene)
        self.top.stamps.set_scene(self.scene)
        self._list_objects()
        self.painter.load(self.editor, self.scene)
        self._refresh_forms()

    def _list_objects(self) -> None:
        """Fill the lists. Nothing is selected afterwards."""
        self.top.objects.load(self.maps, self.scene.map.objects)
        self.top.scripts.load(self.events.on_map(self.scene.map))
        self.bottom.show_details(describe_map(self.maps, self.scene.map))
        self.objects.changed.emit()

    def reload(self, number: int | None = None) -> None:
        """Show the project as it is now, after an edit or undo."""
        self.painter.cancel()
        held = self.objects.drop()
        old = self.scene.map
        if number is not None and number != old.number:
            self.open_map(number)
            return
        new = self.maps.get(old.number)
        # What the properties mean for the look is in the other fields.
        redrawn = ("layer1", "layer2", "objects", "properties")
        same_look = replace(new, **{name: getattr(old, name) for name in redrawn}) == old
        same_layers = (new.layer1 is None, new.layer2 is None) == (
            old.layer1 is None,
            old.layer2 is None,
        )
        if not (same_look and same_layers and self.scene.is_current()):
            self._show_scene(new)
            if (new.layer1 is None) != (old.layer1 is None):
                self.list.load(self.maps)
                self.list.select(new.number)
            self.list.refresh(self.maps, new.number)
            self.tilesets.refresh()
            return
        for layer, tiles in enumerate((new.layer1, new.layer2)):
            now = self.scene.layer(layer)
            if tiles != now:
                self.canvas.paint(layer, differences(now, tiles))
        if self.mode != TILES or new.objects != old.objects:
            # Names, looks and scripts can change without the things themselves changing.
            selected = held or self.canvas.selected_object
            self.scene.show_objects(new)
            self.canvas.show_objects()
            self._list_objects()
            self._refresh_forms()
            if selected in new.objects:
                self.show_object(selected, scroll=self.mode != EVENTS)
            elif self.scripts.script and self.scripts.source is None:
                self.open_event(self.scripts.event)
            return
        self.scene.show_objects(new)
        self._refresh_forms()

    def texts_changed(self) -> None:
        """Names and lines can show anywhere, so fill every list again."""
        self.bottom.refresh_names()
        self.list.load(self.maps)
        self.list.select(self.scene.map.number)
        self.reload()

    def _refresh_forms(self) -> None:
        self._check()
        self.bottom.load(self.scene, self._problems)
        self._show_areas()

    def _show_areas(self) -> None:
        """Show the areas for random battles on a world map, if they are turned on."""
        form = self.bottom.world_form
        areas = form.shown_areas if self.scene.map.world is not None else []
        chosen = form.chosen_area if areas else None
        self.canvas.set_areas([area.tiles for area in areas], chosen and chosen.tiles)

    def _check(self) -> None:
        """Mark what is wrong with the map as it is shown now."""
        self._problems = self.checks.on_map(self.scene.map)
        self.canvas.set_problems(list({(item.x, item.y): 0 for item in self._problems}))

    def show_moved(
        self, item: MapObject, objects: tuple[MapObject, ...], cells: dict[int, int]
    ) -> None:
        """Show something in another place while it is dragged. The project stays as it is."""
        self.canvas.show_moved(item, objects, cells)
        self.top.objects.show_place(item.x, item.y)
        self.bottom.object_form.show_place(item.x, item.y)
        self._check()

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

    def may_paint(self, layer: int) -> tuple[bool, bool]:
        """Whether painting on a layer may go on, and whether the user had to be asked."""
        self.layer_needed.emit(layer)
        return self._shared.may_paint(layer)

    def make_room_here(self) -> None:
        """Turn an unused map number into a room that starts as a copy of another."""
        number, rooms = self.scene.map.number, NewRooms(self.editor, self.objects.editor)
        like = choose_map(self, self.maps)
        if like is not None:
            self.edit(lambda: rooms.make(number, like))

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

    def close_windows(self) -> None:
        self.tilesets.close()
        self.script_place.move_back()

    def go_to(self, number: int, x: int, y: int) -> None:
        self.open_map(number)
        self.last_cell = (x, y)
        self.canvas.select_cell(x, y)
        self.canvas.show_cell(x, y)

    def set_mode(self, mode: int) -> None:
        self.painter.cancel()
        self.objects.cancel()
        self.mode = mode
        self.top.setCurrentIndex(mode)
        self.bottom.set_tiles(mode == TILES)
        self.canvas.set_selection(None)
        if mode != TILES:
            self.canvas.set_brush(None, False)
        elif self.scene:
            self.painter.load(self.editor, self.scene)
        self.script_place.show(mode == EVENTS)
        if self.scene:
            self._list_objects()
            self._clear_selection()

    # Selecting

    def _clear_selection(self) -> None:
        self.canvas.select_object(None)
        self.top.objects.select(None)
        self.top.scripts.select(None)
        self.scripts.open(None)
        self.bottom.show_details(describe_map(self.maps, self.scene.map))
        self.objects.changed.emit()

    def show_object(self, item: MapObject | None, *, scroll: bool = True) -> None:
        """Select something on the map, or nothing."""
        if item is None:
            self._clear_selection()
            if self.last_cell and self.mode != TILES:
                self.canvas.select_cell(*self.last_cell)
            return
        self.canvas.select_object(item)
        if scroll:
            self.canvas.show_cell(item.x, item.y)
        self.top.objects.select(item)
        if self.mode == OBJECTS:
            self.bottom.show_object(item, self.events, self._problems)
        else:
            self.bottom.show_details(describe(self.maps, item))
        self.objects.changed.emit()
        if self.mode == EVENTS:
            self.top.scripts.select(item)
            scripts = self.events.on_map(self.scene.map)
            self.scripts.open(next((script for script in scripts if script.source == item), None))

    def open_event(self, event: int) -> None:
        """Show an event by itself, because nothing on a map runs it."""
        self.scripts.open(self.events.script_alone(event))

    def show_steps(self) -> None:
        """Show what is chosen in the script, and where it moves someone on the map."""
        self.event_panel.refresh()
        self.bottom.show_events(self.scripts.current is not None and self.mode == EVENTS)
        walks = self.scripts.walks() if self.scene else []
        self.canvas.set_walks(walks)
        for walk in walks[-1:]:
            self.canvas.show_cell(*walk.now[0])
