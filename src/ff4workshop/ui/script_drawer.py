"""The drawer under the map that shows a script's steps."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QLabel, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from ff4workshop.model.maps import GameMap
from ff4workshop.services.events import Events, Script, Step
from ff4workshop.ui.kit import COLORS, S, mark, set_margins

_STEP = Qt.ItemDataRole.UserRole
_HINT = "Choose a script on the right, or click an event or character on the map."


class ScriptDrawer(QWidget):
    picked = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.title = mark(QLabel(_HINT), role="hint")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.tree = QTreeWidget(headerHidden=True, indentation=18, uniformRowHeights=True)
        self.tree.setHorizontalScrollMode(QTreeWidget.ScrollMode.ScrollPerPixel)
        self.tree.currentItemChanged.connect(self._changed)
        layout = QVBoxLayout(self)
        set_margins(layout, 0, S)
        layout.addWidget(self.title)
        layout.addWidget(self.tree, 1)

    def clear(self) -> None:
        self.tree.clear()
        mark(self.title, role="hint").setText(_HINT)

    def load(self, script: Script, events: Events, game_map: GameMap) -> None:
        self.tree.blockSignals(True)
        self.tree.clear()
        mark(self.title, role="heading").setText(script.name)
        if not script.clauses:
            row = QTreeWidgetItem(self.tree, ["Nothing happens here."])
            row.setForeground(0, QColor(COLORS["text_dim"]))
        for clause in script.clauses:
            top = QTreeWidgetItem(self.tree, [f"{clause.text}: {clause.event_name}"])
            top.setToolTip(0, f"Event {clause.event}")
            font = top.font(0)
            font.setBold(True)
            top.setFont(0, font)
            for step in events.steps(clause.event, game_map, script.dialogue):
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

    def _changed(self, item: QTreeWidgetItem | None) -> None:
        step = item.data(0, _STEP) if item else None
        if step is not None:
            self.picked.emit(step)
