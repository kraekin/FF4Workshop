"""The two stacked panels on the right, which change with the mode."""

from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.model.maps import MapObject
from ff4workshop.services.checks import Problem
from ff4workshop.services.details import Details
from ff4workshop.services.events import Events
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.ready_made import ReadyMade
from ff4workshop.services.scene import Scene
from ff4workshop.services.stamps import StampLibrary
from ff4workshop.services.world_scene import WorldScene
from ff4workshop.ui.kit import M, set_margins
from ff4workshop.ui.map_form import Apply, MapForm
from ff4workshop.ui.object_form import ObjectForm
from ff4workshop.ui.object_tools import ObjectTools
from ff4workshop.ui.room_list import RoomList
from ff4workshop.ui.side_panels import DetailsPanel, ObjectList, ScriptList
from ff4workshop.ui.stamp_list import StampList
from ff4workshop.ui.tile_form import TileForm
from ff4workshop.ui.tile_palette import TilePalette
from ff4workshop.ui.world_form import WorldForm
from ff4workshop.ui.world_tile_form import WorldTileForm


class TopPanel(QStackedWidget):
    """The tiles and stamps, object list or script list, depending on the mode."""

    def __init__(self) -> None:
        super().__init__()
        self.palette_view = TilePalette()
        holder = QScrollArea()
        holder.setWidgetResizable(True)
        holder.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        layout = set_margins(QVBoxLayout(inner), 0, M)
        layout.addWidget(self.palette_view)
        layout.addStretch(1)
        holder.setWidget(inner)
        self.more_tiles = QPushButton("Add tiles from other tilesets...")
        self.more_tiles.setToolTip("Build a tileset of your own with tiles of any other one")
        page = QWidget()
        column = set_margins(QVBoxLayout(page), 0, M)
        column.addWidget(holder, 1)
        column.addWidget(self.more_tiles)
        self.stamps, self.rooms = StampList(), RoomList()
        folder = Path(QSettings().fileName()).parent
        self.stamps.set_library(StampLibrary(folder / "stamps.json"))
        self.rooms.set_library(StampLibrary(folder / "rooms.json"))
        self._tiles_page = page
        self.tabs = QTabWidget()
        self.tabs.addTab(page, "Tiles")
        self.tabs.addTab(self.stamps, "Stamps")
        self.tabs.addTab(self.rooms, "Rooms")
        self.objects = ObjectList()
        self.scripts = ScriptList()
        for widget in (self.tabs, self.objects, self.scripts):
            self.addWidget(widget)

    def set_ready(self, ready: ReadyMade) -> None:
        for page in (self.stamps, self.rooms):
            page.set_ready(ready)

    def set_scene(self, scene: Scene | WorldScene) -> None:
        self.palette_view.set_scene(scene)
        self.more_tiles.setVisible(scene.map.world is None)
        self.stamps.set_scene(scene)
        self.rooms.set_scene(scene)

    def set_can_save(self, on: bool) -> None:
        for page in (self.stamps, self.rooms):
            page.set_can_save(on)

    def show_rooms(self, on: bool) -> None:
        """Turn to the page with rooms, or from it back to the tiles."""
        if on:
            self.tabs.setCurrentWidget(self.rooms)
        elif self.tabs.currentWidget() is self.rooms:
            self.tabs.setCurrentWidget(self._tiles_page)


class BottomPanel(QStackedWidget):
    """The map's and tile's properties, or a form or details for what is chosen."""

    def __init__(self, apply: Apply, tools: ObjectTools) -> None:
        super().__init__()
        self.map_form = MapForm(apply)
        self.tile_form = TileForm(apply)
        self.world_form = WorldForm(apply)
        self.world_tile_form = WorldTileForm(apply)
        self._map_pages, self._tile_pages = QStackedWidget(), QStackedWidget()
        for pages, forms in (
            (self._map_pages, (self.map_form, self.world_form)),
            (self._tile_pages, (self.tile_form, self.world_tile_form)),
        ):
            for form in forms:
                pages.addWidget(form)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._map_pages, "Map")
        self.tabs.addTab(self._tile_pages, "Tile")
        self.details = DetailsPanel()
        self.object_form = ObjectForm(tools)
        for widget in (self.tabs, self.details, self.object_form):
            self.addWidget(widget)
        self._scene: Scene | WorldScene | None = None
        self._events: QWidget | None = None

    def set_project(self, maps: Maps, editor: MapEditor) -> None:
        self._scene = None
        self.map_form.set_project(maps, editor)
        self.tile_form.set_project(maps, editor)
        self.world_form.set_project(maps)
        self.world_tile_form.set_project(editor)

    def refresh_names(self) -> None:
        self.map_form.refresh_names()
        self.world_form.refresh_names()

    def set_tiles(self, on: bool) -> None:
        self.setCurrentWidget(self.tabs if on else self.details)

    def add_events(self, panel: QWidget) -> None:
        """Take in the panel for script steps, which can also be in another window."""
        self._events = panel
        self.addWidget(panel)

    def take_events(self) -> None:
        self.show_events(False)
        self.removeWidget(self._events)
        self._events = None

    def show_events(self, on: bool) -> None:
        if self._events is None:
            return
        if on:
            self.setCurrentWidget(self._events)
        elif self.currentWidget() is self._events:
            self.setCurrentWidget(self.details)

    def show_details(self, details: Details) -> None:
        self.details.show_details(details)
        if self.currentWidget() is self.object_form:
            self.setCurrentWidget(self.details)

    def show_object(self, item: MapObject, events: Events, problems: list[Problem]) -> None:
        self.object_form.load(item, events, problems)
        self.setCurrentWidget(self.object_form)

    @property
    def _tile_page(self) -> TileForm | WorldTileForm:
        return self._tile_pages.currentWidget()

    def load(self, scene: Scene | WorldScene, problems: list[Problem]) -> None:
        self._scene = scene
        world = scene.map.world is not None
        self._map_pages.setCurrentIndex(world)
        self._tile_pages.setCurrentIndex(world)
        form = self._map_pages.currentWidget()
        form.load(scene.map)
        form.show_problems(problems)
        self._tile_page.load(scene, self._tile_page.tile or 0)

    def show_map(self) -> None:
        self.tabs.setCurrentWidget(self._map_pages)

    def show_tile(self, tile: int) -> None:
        self._tile_page.load(self._scene, tile)
        self.tabs.setCurrentWidget(self._tile_pages)
