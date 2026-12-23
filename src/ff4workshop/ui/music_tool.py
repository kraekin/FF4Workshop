"""Opens the window for music and sound, and keeps it up to date with the others."""

from operator import is_not

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from ff4workshop.model.data_refs import MUSIC, DataRef
from ff4workshop.services.data.books import DataBooks
from ff4workshop.services.sound.book import SoundBook
from ff4workshop.ui.data_tool import DataTool
from ff4workshop.ui.listening import listener
from ff4workshop.ui.map_view import MapView
from ff4workshop.ui.music_window import MusicWindow
from ff4workshop.ui.switch_tool import SwitchTool

_NAMES = ("songNames", "soundNames", "sampleNames")


class MusicTool(QObject):
    edited = Signal()
    names_changed = Signal()

    def __init__(self, window: QWidget, view: MapView, data: DataTool, events: SwitchTool) -> None:
        super().__init__(window)
        self._owner, self._view = window, view
        self._data, self._events = data, events
        self.window: MusicWindow | None = None
        self._names: list = []
        data.music_wanted.connect(self.open)
        for other in (view, data):
            other.edited.connect(self.refresh)

    @property
    def is_open(self) -> bool:
        return self.window is not None and self.window.isVisible()

    def open(self, ref: DataRef | None = None, group: str | None = None) -> None:
        if self.window is None:
            book = SoundBook(DataBooks(self._view.events))
            keys = self._view.script_place.shortcuts
            self.window = window = MusicWindow(book, self._owner, keys)
            window.edited.connect(self._edited)
            self._names = self._name_tables()
            window.show_data.connect(self._data.show_one)
            window.uses.follow.connect(self._events.go_to)
            window.uses.open_event.connect(self._events.open_event)
        elif not self.window.isVisible():
            self.window.refresh()
        if ref is not None:
            self.window.show_one(ref)
        elif group is not None:
            self.window.list.show_group(group)
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def _name_tables(self) -> list:
        session = self._view.maps.session
        return [session.entries(table) for table in _NAMES]

    def _edited(self) -> None:
        self._show_names()
        self.edited.emit()

    def _show_names(self) -> None:
        """Filling the lists of all windows again takes a moment."""
        names = self._name_tables()
        if any(map(is_not, names, self._names)):
            self._names = names
            self.names_changed.emit()

    def refresh(self) -> None:
        if self.is_open:
            self.window.refresh()

    def show_place(self, place: object) -> bool:
        """After undo, show what changed. False if it was something else."""
        if not isinstance(place, DataRef) or place.kind not in MUSIC:
            return False
        if self.window is not None:
            self._show_names()
        if self.is_open:
            self.window.refresh()
            if self.window.ref != place:
                self.window.show_one(place)
        return True

    def close(self) -> None:
        listener().stop()
        if self.window is not None:
            self.window.close()
            self.window.deleteLater()
            self.window = None
