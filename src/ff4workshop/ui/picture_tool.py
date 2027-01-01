"""Opens the graphics window, and keeps it and the other windows up to date with each other."""

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QWidget

from ff4workshop.model.data_refs import (
    BACKDROP,
    PICTURES,
    SPRITE_PICTURE,
    TILE_PICTURE,
    DataRef,
)
from ff4workshop.model.maps import Npc
from ff4workshop.services import own_backdrops
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.pictures.links import PictureLinks
from ff4workshop.services.pictures.map_pages import npc_colours
from ff4workshop.services.use import Use
from ff4workshop.ui.data_tool import DataTool
from ff4workshop.ui.map_view import MapView
from ff4workshop.ui.picture_window import PictureWindow

_WAIT = 150
"""Milliseconds. A slider moves faster than a map can be drawn."""


class PictureTool(QObject):
    edited = Signal()

    def __init__(self, window: QWidget, view: MapView, data: DataTool) -> None:
        super().__init__(window)
        self._owner, self._view, self._data = window, view, data
        self.window: PictureWindow | None = None
        self._later = QTimer(self, singleShot=True, interval=_WAIT)
        self._later.timeout.connect(self._draw_others)
        view.edited.connect(self.refresh)
        data.edited.connect(self.refresh)
        data.picture_wanted.connect(self.open)
        view.picture_wanted.connect(self.open_part)

    @property
    def is_open(self) -> bool:
        return self.window is not None and self.window.isVisible()

    def open(self, ref: DataRef | None = None, group: str | None = None) -> None:
        new = self.window is None
        if new:
            view = self._view
            book = PictureBook(view.maps, Catalog(view.maps.session, view.maps.labels))
            keys = view.script_place.shortcuts
            self.window = window = PictureWindow(book, PictureLinks(view.maps), self._owner, keys)
            window.own.open_map = self._open_map
            window.own.open_character = self._open_character
            window.edited.connect(self._edited)
            window.show_use.connect(self._show_use)
        elif not self.window.isVisible():
            self.window.refresh()
        # First, so that the picture is fitted to the size the window really has.
        self.window.show()
        if ref is not None:
            self.window.show_one(ref, self._colours_here(ref))
        elif group is not None:
            self.window.pictures.show_group(group)
        if new:
            self.window.start_here()
        self.window.raise_()
        self.window.activateWindow()

    def open_part(self, ref: DataRef, view: str, part: str) -> None:
        """Open one tile, or one piece of a tileset."""
        self.open(ref)
        self.window.show_one(ref, self._colours_here(ref), view, part)

    def open_in(self, ref: DataRef, colours: int) -> None:
        """Open a picture in some of its colours."""
        self.open(ref)
        self.window.show_one(ref, colours)

    def _open_map(self) -> int | None:
        here = self._view.scene.map
        return here.number if here.world is None else None

    def _open_character(self) -> int | None:
        chosen = self._view.canvas.selected_object
        return chosen.number if isinstance(chosen, Npc) else None

    def _colours_here(self, ref: DataRef) -> int | None:
        """The colours that the open map has for a picture."""
        here = self._view.scene.map
        if ref.kind == BACKDROP and here.world is None:
            return self._backdrop_colours(here.number, ref.index)
        if ref.kind == TILE_PICTURE and here.world is None and here.graphics == ref.index:
            return here.palette
        chosen = self._view.canvas.selected_object
        if ref.kind == SPRITE_PICTURE and isinstance(chosen, Npc) and chosen.sprite == ref.index:
            return npc_colours(self._view.maps.session, here.npc_palettes, chosen)
        return None

    def _backdrop_colours(self, room: int, backdrop: int) -> int | None:
        """The other colours, if battles on the open map have those."""
        editor = self._view.editor
        if editor.property(room, own_backdrops.BACKDROP) != backdrop:
            return None
        if not editor.property(room, "battleBackgroundPalette"):
            return None
        return self._view.maps.session.entries(own_backdrops.OTHERS)[backdrop][0] or None

    def _show_use(self, use: Use) -> None:
        if use.data:
            self._data.show_one(use.data)
        elif use.place and use.place[1:] == (0, 0):
            self._view.open_map(use.place[0])
        elif use.place:
            self._view.go_to(*use.place)

    def _edited(self) -> None:
        self._later.start()
        self.edited.emit()

    def _draw_others(self) -> None:
        """Show the new graphics on the map and in the other windows."""
        if self.window is not None:
            self._view.reload()
            self._data.refresh()

    def refresh(self) -> None:
        if self.is_open:
            self.window.refresh()

    def show_place(self, place: object) -> bool:
        """After undo, show the picture that changed. False if it was something else."""
        if not isinstance(place, DataRef) or place.kind not in PICTURES:
            return False
        self._view.reload()
        self._data.refresh()
        if self.is_open:
            self.window.refresh()
            # After undo, an own picture can be gone.
            if self.window.ref != place and place in self.window.book.pages:
                self.window.show_one(place)
        return True

    def close(self) -> None:
        self._later.stop()
        if self.window is not None:
            self.window.close()
            self.window.deleteLater()
            self.window = None
