"""Opens the switch browser, and keeps it and the main window up to date with each other."""

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from ff4workshop.model.maps import EventTrigger, Npc
from ff4workshop.services.switch_list import SwitchList
from ff4workshop.ui.map_view import MapView
from ff4workshop.ui.switch_window import SwitchWindow


class SwitchTool(QObject):
    edited = Signal()
    events_wanted = Signal()
    """The main window should show scripts."""

    def __init__(self, window: QWidget, view: MapView) -> None:
        super().__init__(window)
        self._owner, self._view = window, view
        self.window: SwitchWindow | None = None
        view.edited.connect(self.refresh)

    def open(self, scope: str | None = None, number: int = 0) -> None:
        if self.window is None:
            rows, keys = SwitchList(self._view.scripts.editor), self._view.script_place.shortcuts
            self.window = window = SwitchWindow(rows, self._owner, keys)
            window.edited.connect(self._edited)
            window.follow.connect(self._go_to)
            window.open_event.connect(self._open_event)
        elif not self.window.isVisible():
            self.window.refresh()
        if scope:
            self.window.show_one(scope, number)
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def _edited(self) -> None:
        self._view.reload()
        self.edited.emit()

    def _go_to(self, number: int, x: int, y: int, event: int | None) -> None:
        """Show a place, and choose the event there."""
        view = self._view
        self.events_wanted.emit()
        view.go_to(number, x, y)
        for script in view.events.on_map(view.scene.map):
            item = script.source
            if not isinstance(item, EventTrigger | Npc) or (item.x, item.y) != (x, y):
                continue
            events = [clause.event for clause in script.clauses]
            if event is None or event in events:
                view.show_object(item)
                view.scripts.choose(events.index(event) if event in events else 0, ())
                return

    def _open_event(self, event: int) -> None:
        self.events_wanted.emit()
        self._view.show_object(None)
        self._view.open_event(event)

    def refresh(self) -> None:
        if self.window and self.window.isVisible():
            self.window.refresh()

    def close(self) -> None:
        if self.window:
            self.window.close()
            self.window.deleteLater()
            self.window = None
