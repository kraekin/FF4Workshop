"""Opens the window for building tilesets, and keeps it and the others up to date."""

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from ff4workshop.model.data_refs import DataRef
from ff4workshop.services.pictures.pages import IN_GAME
from ff4workshop.ui.build_window import BuildWindow
from ff4workshop.ui.map_view import MapView
from ff4workshop.ui.picture_tool import PictureTool


class BuildTool(QObject):
    edited = Signal()

    def __init__(self, window: QWidget, view: MapView, pictures: PictureTool) -> None:
        super().__init__(window)
        self._owner, self._view, self._pictures = window, view, pictures
        self.window: BuildWindow | None = None
        for other in (view, pictures):
            other.edited.connect(self.refresh)
        view.build_wanted.connect(lambda: self.open(for_map=True))

    @property
    def is_open(self) -> bool:
        return self.window is not None and self.window.isVisible()

    def open(self, for_map: bool = False) -> None:
        """For the map, show its tileset. Otherwise go on where the window was."""
        new = self.window is None
        if new:
            view = self._view
            self.window = window = BuildWindow(view.maps, self._owner, view.script_place.shortcuts)
            window.open_map = self._open_map
            window.edited.connect(self._edited)
            window.draw_wanted.connect(self._draw)
        self.window.refresh()
        if new or for_map:
            self.window.start(for_map)
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def _open_map(self) -> tuple[int, int, int] | None:
        here = self._view.scene.map
        return (here.number, here.graphics, here.palette) if here.world is None else None

    def _draw(self, ref: DataRef, tile: int) -> None:
        self._pictures.open_part(ref, IN_GAME, f"Tile {tile}")

    def _edited(self) -> None:
        self._view.reload()
        self._pictures.refresh()
        self.edited.emit()

    def refresh(self) -> None:
        if self.is_open:
            self.window.refresh()

    def close(self) -> None:
        if self.window is not None:
            self.window.close()
            self.window.deleteLater()
            self.window = None
