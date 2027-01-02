"""Going back to maps that were open before, as in a web browser."""

from collections.abc import Callable

from PySide6.QtCore import QObject, QSize, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QHBoxLayout, QMenu, QSizePolicy, QToolButton, QWidget

from ff4workshop.ui.icons import icon
from ff4workshop.ui.kit import S, set_margins

_MOST_RECENT = 12
_MOST_KEPT = 200


class MapHistory(QObject):
    changed = Signal()

    def __init__(self, open_map: Callable[[int], None], parent: QObject) -> None:
        super().__init__(parent)
        self._open = open_map
        self._visited: list[int] = []
        self._at = -1
        self.recent: list[int] = []
        """Maps that were open, the last one first."""
        self._going = False

    def forget(self) -> None:
        self._visited, self._at, self.recent = [], -1, []
        self.changed.emit()

    def visit(self, number: int) -> None:
        """A map was opened. One that was opened by going back stays where it is in the list."""
        if not self._going:
            self._visited = [*self._visited[: self._at + 1], number][-_MOST_KEPT:]
            self._at = len(self._visited) - 1
        self.recent = [number, *(n for n in self.recent if n != number)][: _MOST_RECENT + 1]
        self.changed.emit()

    def target(self, step: int) -> int | None:
        """The map that is one step back (-1) or forward (1)."""
        at = self._at + step
        return self._visited[at] if 0 <= at < len(self._visited) else None

    def go(self, step: int) -> None:
        number = self.target(step)
        if number is None:
            return
        self._at += step
        self._going = True
        try:
            self._open(number)
        finally:
            self._going = False


class HistoryButtons(QWidget):
    """Back, forward and the maps that were open last, above the list of maps."""

    def __init__(self, history: MapHistory, name_of: Callable[[int], str]) -> None:
        super().__init__()
        self._history, self._name = history, name_of
        self._open = history._open
        self.back, self.forward = (
            self._action(name, key, lambda step=step: history.go(step))
            for name, key, step in (("Back", "Alt+Left", -1), ("Forward", "Alt+Right", 1))
        )
        row = set_margins(QHBoxLayout(self), 0, S)
        for action in (self.back, self.forward):
            button = QToolButton()
            button.setDefaultAction(action)
            button.setIconSize(QSize(18, 18))
            row.addWidget(button)
        self.recent = QToolButton(text="Recent maps")
        self.recent.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.recent.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu = QMenu("&Recent maps", self)
        self.menu.aboutToShow.connect(self._fill)
        self.recent.setMenu(self.menu)
        row.addWidget(self.recent, 1)
        history.changed.connect(self.refresh)
        self.refresh()

    def _action(self, name: str, key: str, slot: Callable[[], None]) -> QAction:
        action = QAction(icon(name.lower()), name, self)
        action.setShortcut(key)
        action.triggered.connect(lambda: slot())
        return action

    def refresh(self) -> None:
        for action, step, key in ((self.back, -1, "Alt+Left"), (self.forward, 1, "Alt+Right")):
            number = self._history.target(step)
            action.setEnabled(number is not None)
            where = "No map to go to" if number is None else self._name(number)
            action.setToolTip(f"{action.text()} ({key}). {where}")
        some = len(self._history.recent) > 1
        self.recent.setEnabled(some)
        self.menu.setEnabled(some)
        self.recent.setToolTip("" if some else "Open another map first")

    def _fill(self) -> None:
        self.menu.clear()
        for number in self._history.recent[1:]:
            action = self.menu.addAction(self._name(number).replace("&", "&&"))
            action.triggered.connect(lambda _=False, number=number: self._open(number))
