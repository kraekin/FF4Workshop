"""Where the script drawer is: under the map, or in a window of its own."""

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject
from PySide6.QtGui import QAction

from ff4workshop.ui.event_panel import EventPanel
from ff4workshop.ui.script_window import ScriptWindow

if TYPE_CHECKING:
    from ff4workshop.ui.map_view import MapView


class ScriptPlace(QObject):
    def __init__(self, view: "MapView", panel: EventPanel) -> None:
        super().__init__(view)
        self._view, self._panel = view, panel
        self.window: ScriptWindow | None = None
        self.shortcuts: list[QAction] = []
        """Actions of the main window whose keys must work in the other window too."""
        self._height = 0

    def toggle(self) -> None:
        if self.window:
            self.window.close()
        else:
            self._move_out()

    def _move_out(self) -> None:
        view = self._view
        self._height = view.drawer.height()
        view.bottom.take_events()
        self.window = ScriptWindow(view.window(), view.drawer, self._panel)
        self.window.addActions(self.shortcuts)
        self.window.closed.connect(self.move_back)
        view.drawer.own_window.setText("Put back")
        view.drawer.own_window.setToolTip("Show the steps under the map again")
        self._panel.show()
        self.window.show()

    def move_back(self) -> None:
        """Put the drawer under the map again."""
        if self.window is None:
            return
        view, window = self._view, self.window
        self.window = None
        view.middle.addWidget(view.drawer)
        view.bottom.add_events(self._panel)
        view.drawer.own_window.setText("Pop out")
        view.drawer.own_window.setToolTip(
            "Show the steps in a window of their own, for long scripts"
        )
        if self._height:
            total = sum(view.middle.sizes()) or view.middle.height()
            view.middle.setSizes([total - self._height, self._height])
        window.deleteLater()
        self.show(self._shown)
        view.show_steps()

    _shown = False

    def show(self, on: bool) -> None:
        """Only Events mode shows scripts."""
        self._shown = on
        if self.window:
            self.window.setVisible(on)
        else:
            self._view.drawer.setVisible(on)
