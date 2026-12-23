"""Opens the window for battle animations, and keeps it up to date with the others."""

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from ff4workshop.model.data_refs import ANIMATIONS, DataRef
from ff4workshop.services.animations.book import AnimationBook
from ff4workshop.services.animations.stage import Stage
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.testing import Testing
from ff4workshop.ui.animation_window import AnimationWindow
from ff4workshop.ui.data_tool import DataTool
from ff4workshop.ui.map_view import MapView
from ff4workshop.ui.picture_tool import PictureTool


class AnimationTool(QObject):
    edited = Signal()

    def __init__(
        self, window: QWidget, view: MapView, data: DataTool, pictures: PictureTool
    ) -> None:
        super().__init__(window)
        self._owner, self._view = window, view
        self._data, self._pictures = data, pictures
        self.window: AnimationWindow | None = None
        for other in (view, data, pictures):
            other.edited.connect(self.refresh)
        data.animation_wanted.connect(self.open)

    @property
    def is_open(self) -> bool:
        return self.window is not None and self.window.isVisible()

    def open(self, ref: DataRef | None = None) -> None:
        if self.window is None:
            view = self._view
            catalog = Catalog(view.maps.session, view.maps.labels)
            book = AnimationBook(catalog, PictureBook(view.maps, catalog))
            stage = Stage(Testing(view.maps, view.events))
            keys = view.script_place.shortcuts
            self.window = window = AnimationWindow(book, stage, self._owner, keys)
            window.edited.connect(self._edited)
            window.show_data.connect(self._data.show_one)
            window.show_picture.connect(self._pictures.open_in)
        elif not self.window.isVisible():
            self.window.refresh()
        if ref is not None:
            self.window.show_one(ref)
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def _edited(self) -> None:
        self._data.refresh()
        self._pictures.refresh()
        self.edited.emit()

    def refresh(self) -> None:
        if self.is_open:
            self.window.refresh()

    def show_place(self, place: object) -> bool:
        """After undo, show what changed. False if it was something else."""
        if not isinstance(place, DataRef) or place.kind not in ANIMATIONS:
            return False
        self._data.refresh()
        self._pictures.refresh()
        if self.is_open:
            self.window.refresh()
            if self.window.ref != place:
                self.window.show_one(place)
        return True

    def close(self) -> None:
        if self.window is not None:
            self.window.close()
            self.window.deleteLater()
            self.window = None
