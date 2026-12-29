"""Opens the window for cutscenes, and keeps it up to date with the others."""

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from ff4workshop.model.data_refs import CUTSCENE, DataRef
from ff4workshop.services.cutscenes.book import CutsceneBook
from ff4workshop.ui.cutscene_window import CutsceneWindow
from ff4workshop.ui.data_tool import DataTool
from ff4workshop.ui.map_view import MapView
from ff4workshop.ui.switch_tool import SwitchTool
from ff4workshop.ui.tester import Tester


class CutsceneTool(QObject):
    edited = Signal()

    def __init__(
        self, window: QWidget, view: MapView, data: DataTool, events: SwitchTool, tester: Tester
    ) -> None:
        super().__init__(window)
        self._owner, self._view = window, view
        self._events, self._tester = events, tester
        self.window: CutsceneWindow | None = None
        self._names: list = []
        data.cutscene_wanted.connect(self.open)
        view.edited.connect(self.refresh)

    @property
    def is_open(self) -> bool:
        return self.window is not None and self.window.isVisible()

    def open(self, ref: DataRef | None = None) -> None:
        if self.window is None:
            keys = self._view.script_place.shortcuts
            book = CutsceneBook(self._view.events)
            self.window = window = CutsceneWindow(book, self._owner, keys)
            self._names = self._described()
            window.edited.connect(self._edited)
            window.uses.follow.connect(self._events.go_to)
            window.uses.open_event.connect(self._events.open_event)
            window.test.connect(
                lambda number: self._tester.cutscene(number, self._view.scene.map.number)
            )
        elif not self.window.isVisible():
            self.window.refresh()
        if ref is not None:
            self.window.show_one(ref)
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def _described(self) -> list[tuple[int, str, bool]]:
        """What the steps of events depend on."""
        book = self.window.book
        return [(n, book.title(n), book.scene(n).stays_dark) for n in book.numbers()]

    def _edited(self) -> None:
        self._show_names()
        self.edited.emit()

    def _show_names(self) -> None:
        """Events show the names of cutscenes, and what is wrong with them."""
        names = self._described()
        if names != self._names:
            self._names = names
            self._view.reload()

    def refresh(self) -> None:
        if self.is_open:
            self.window.refresh()
            self.window.timeline.names_changed()

    def show_place(self, place: object) -> bool:
        """After undo, show what changed. False if it was something else."""
        if not isinstance(place, DataRef) or place.kind != CUTSCENE:
            return False
        self._view.reload()
        if self.is_open:
            self.window.refresh(place.index)
        return True

    def close(self) -> None:
        if self.window is not None:
            self.window.close()
            self.window.deleteLater()
            self.window = None
