"""The drawer under the map that shows a script's steps."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.model.maps import GameMap
from ff4workshop.services.events import Clause, Events, Script, Step
from ff4workshop.ui.kit import COLORS, M, S, mark, set_margins

_STEP = Qt.ItemDataRole.UserRole
_HINT = "Choose a script on the right."


class ScriptDrawer(QWidget):
    picked = Signal(object)
    test_wanted = Signal(object, object, bool)
    """A script and one of its events. True means run it at once."""
    text_wanted = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.title = mark(QLabel(_HINT, wordWrap=True), role="hint")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.tree = QTreeWidget(headerHidden=True, indentation=18, uniformRowHeights=True)
        self.tree.setHorizontalScrollMode(QTreeWidget.ScrollMode.ScrollPerPixel)
        self.tree.currentItemChanged.connect(self._changed)
        self.tree.itemDoubleClicked.connect(self._edit_text)
        self.text = QPushButton("Edit text...")
        self.text.clicked.connect(self._edit_text)
        self.beside = QPushButton("Start beside it")
        self.run = QPushButton("Run it now")
        self.beside.clicked.connect(lambda: self._test(False))
        self.run.clicked.connect(lambda: self._test(True))
        self._script: Script | None = None
        top = set_margins(QHBoxLayout(), 0, M)
        top.addWidget(self.title, 1)
        top.addWidget(self.text)
        top.addWidget(self.beside)
        top.addWidget(self.run)
        layout = QVBoxLayout(self)
        set_margins(layout, 0, S)
        layout.addLayout(top)
        layout.addWidget(self.tree, 1)
        self.clear()

    def clear(self) -> None:
        self.tree.clear()
        mark(self.title, role="hint").setText(_HINT)
        self._set_script(None)

    def _set_script(self, script: Script | None) -> None:
        self._script = script if script and script.clauses else None
        self._show_text_button()
        ready = self._script is not None
        self.beside.setEnabled(ready)
        self.run.setEnabled(ready)
        reason = "This script has no events" if script else "Choose a script first"
        self.beside.setToolTip(
            "Test with the switches set for this event, standing next to it" if ready else reason
        )
        self.run.setToolTip(
            "Test with this event running as soon as the map appears" if ready else reason
        )

    def current_clause(self) -> Clause | None:
        """The event that the selected line belongs to, or the first one."""
        if not self._script:
            return None
        item = self.tree.currentItem() or self.tree.topLevelItem(0)
        while item.parent():
            item = item.parent()
        return self._script.clauses[self.tree.indexOfTopLevelItem(item)]

    def _test(self, run: bool) -> None:
        self.test_wanted.emit(self._script, self.current_clause(), run)

    def load(self, script: Script, events: Events, game_map: GameMap) -> None:
        self.tree.blockSignals(True)
        self.tree.clear()
        mark(self.title, role="heading").setText(script.name)
        self._set_script(script)
        if not script.clauses:
            row = QTreeWidgetItem(self.tree, ["Nothing happens here."])
            row.setForeground(0, QColor(COLORS["text_dim"]))
        for clause in script.clauses:
            top = QTreeWidgetItem(self.tree, [f"{clause.text}: {clause.event_name}"])
            top.setToolTip(0, f"Event {clause.event}")
            font = top.font(0)
            font.setBold(True)
            top.setFont(0, font)
            for step in events.steps(clause.event, game_map, script.lines):
                self._add(top, step)
            top.setExpanded(True)
        self.tree.blockSignals(False)

    def _add(self, parent: QTreeWidgetItem, step: Step) -> None:
        row = QTreeWidgetItem(parent, [step.text])
        row.setData(0, _STEP, step)
        row.setToolTip(0, step.text)
        for child in step.children:
            self._add(row, child)
        row.setExpanded(True)

    def _step(self) -> Step | None:
        item = self.tree.currentItem()
        return item.data(0, _STEP) if item else None

    def _show_text_button(self) -> None:
        step = self._step()
        ready = step is not None and step.says is not None
        self.text.setEnabled(ready)
        self.text.setToolTip(
            "Open this text in the text window" if ready else "Choose a step that says something"
        )

    def _edit_text(self) -> None:
        step = self._step()
        if step is not None and step.says is not None:
            self.text_wanted.emit(step.says)

    def _changed(self) -> None:
        self._show_text_button()
        step = self._step()
        if step is not None:
            self.picked.emit(step)
