"""The two stacked panels on the right, which change with the mode."""

from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QScrollArea, QStackedWidget, QTabWidget, QVBoxLayout, QWidget

from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.scene import Scene
from ff4workshop.services.stamps import StampLibrary
from ff4workshop.ui.kit import M, set_margins
from ff4workshop.ui.map_form import Apply, MapForm
from ff4workshop.ui.side_panels import DetailsPanel, ObjectList, ScriptList
from ff4workshop.ui.stamp_list import StampList
from ff4workshop.ui.tile_form import TileForm
from ff4workshop.ui.tile_palette import TilePalette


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
        self.stamps = StampList()
        self.stamps.set_library(StampLibrary(Path(QSettings().fileName()).parent / "stamps.json"))
        self.tabs = QTabWidget()
        self.tabs.addTab(holder, "Tiles")
        self.tabs.addTab(self.stamps, "Stamps")
        self.objects = ObjectList()
        self.scripts = ScriptList()
        for widget in (self.tabs, self.objects, self.scripts):
            self.addWidget(widget)


class BottomPanel(QStackedWidget):
    """The map's and tile's properties, or details of the chosen object."""

    def __init__(self, apply: Apply) -> None:
        super().__init__()
        self.map_form = MapForm(apply)
        self.tile_form = TileForm(apply)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.map_form, "Map")
        self.tabs.addTab(self.tile_form, "Tile")
        self.details = DetailsPanel()
        self.addWidget(self.tabs)
        self.addWidget(self.details)
        self._scene: Scene | None = None

    def set_project(self, maps: Maps, editor: MapEditor) -> None:
        self._scene = None
        self.map_form.set_project(maps, editor)
        self.tile_form.set_project(maps, editor)

    def set_tiles(self, on: bool) -> None:
        self.setCurrentWidget(self.tabs if on else self.details)

    def load(self, scene: Scene, problems: int) -> None:
        self._scene = scene
        self.map_form.load(scene.map)
        self.map_form.show_problems(problems)
        self.tile_form.load(scene, self.tile_form.tile or 0)

    def show_map(self) -> None:
        self.tabs.setCurrentWidget(self.map_form)

    def show_tile(self, tile: int) -> None:
        self.tile_form.load(self._scene, tile)
        self.tabs.setCurrentWidget(self.tile_form)
