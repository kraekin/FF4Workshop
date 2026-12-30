"""The row at the bottom of the cutscene window: what is wrong, undo, and the original version."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from ff4workshop.services.cutscenes.book import CutsceneBook
from ff4workshop.ui.kit import M, mark, set_margins


class ActionButton(QPushButton):
    """Does the same as an entry of a menu, and says in its tooltip what that would be now."""

    def __init__(self, name: str, action: QAction) -> None:
        super().__init__(name, autoDefault=False)
        self._name, self._action = name, action
        self.clicked.connect(action.trigger)
        action.changed.connect(self._follow)
        self._follow()

    def _follow(self) -> None:
        action = self._action
        self.setEnabled(action.isEnabled())
        what = action.text().replace("&", "")
        if not action.isEnabled():
            what = f"Nothing to {self._name.lower()}"
        key = action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
        self.setToolTip(f"{what} ({key})" if action.isEnabled() else what)


class CutsceneFooter(QWidget):
    def __init__(self, book: CutsceneBook, undo: QAction, redo: QAction) -> None:
        super().__init__()
        self._book = book
        self.problem = mark(QLabel(wordWrap=True), role="error")
        self.undo, self.redo = ActionButton("Undo", undo), ActionButton("Redo", redo)
        self.restore = QPushButton("Restore original", autoDefault=False)
        self.try_it = QPushButton("Test in the game", autoDefault=False)
        self.try_it.setToolTip("Start the game right before this cutscene")
        row = set_margins(QHBoxLayout(self), 0, M)
        row.addWidget(self.problem, 1)
        for button in (self.undo, self.redo, self.restore, self.try_it):
            row.addWidget(button, 0, Qt.AlignmentFlag.AlignBottom)

    def show_state(self, number: int) -> None:
        original, changed = self._book.is_original(number), self._book.is_changed(number)
        self.restore.setEnabled(changed)
        self.restore.setToolTip(
            "Make everything in this cutscene as in the original game again" if changed
            else "It is as in the original game" if original
            else "This is a new cutscene, which the original game does not have"
        )  # fmt: skip
