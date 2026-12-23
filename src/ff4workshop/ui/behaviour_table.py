"""The script of a monster: a tree of cases, and the values of the chosen line below it."""

from PySide6.QtCore import QSignalBlocker, Qt, Signal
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

from ff4workshop.services.data.script_lines import CASE, STEP, Line, ScriptLines, Spot
from ff4workshop.ui.entry_fields import EntryForm
from ff4workshop.ui.kit import COLORS, L, M, mark, set_margins

_SPOT = Qt.ItemDataRole.UserRole
_ROW, _LEAST, _MOST = 24, 3, 14
"""The height of a line, and how many lines are shown without scrolling."""
_NOTHING = "It does nothing then."
_BUTTONS = (
    ("case", "Add case", "A case has conditions, and what the monster does if they are true"),
    ("when", "Add condition", "All conditions of a case have to be true"),
    ("step", "Add step", "Add a step after the chosen one"),
    ("remove", "Remove", "Remove the chosen line. For a case, that is everything in it"),
    ("up", "Up", "Move the chosen line up"),
    ("down", "Down", "Move the chosen line down"),
)


class BehaviourTable(QWidget):
    wanted = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self._script: ScriptLines | None = None
        self._next: Spot | None = None
        self.tree = QTreeWidget(headerHidden=True, indentation=18, uniformRowHeights=True)
        self.tree.setHorizontalScrollMode(QTreeWidget.ScrollMode.ScrollPerPixel)
        self.buttons: dict[str, QPushButton] = {}
        row = set_margins(QHBoxLayout(), 0, M)
        for action, text, _ in _BUTTONS:
            button = self.buttons[action] = QPushButton(text, autoDefault=False)
            button.clicked.connect(lambda _=False, a=action: self._act(a))
            if action == "remove":
                row.addStretch(1)
            row.addWidget(button)
        self.note = mark(QLabel(wordWrap=True), role="hint")
        self.form = EntryForm()
        self.form.wanted.connect(self.wanted)
        column = set_margins(QVBoxLayout(self), 0, M)
        column.addWidget(self.tree)
        column.addLayout(row)
        column.addWidget(self.note)
        column.addWidget(self.form)
        column.addSpacing(L)
        self.tree.currentItemChanged.connect(lambda: self._show())

    # Showing

    def load(self, script: ScriptLines) -> None:
        """Show a script. The chosen line stays, or the one that a button has made."""
        chosen, self._next = self._next or self.spot, None
        self._script = script
        with QSignalBlocker(self.tree):
            self.tree.clear()
            for case, parts in script.lines():
                top = self._item(self.tree, case)
                for line in parts:
                    self._item(top, line)
                top.setExpanded(True)
            if script.is_empty:
                item = QTreeWidgetItem(self.tree, [_NOTHING])
                item.setForeground(0, QColor(COLORS["text_dim"]))
            self.choose(chosen)
        lines = sum(1 + len(parts) for _, parts in script.lines())
        self.tree.setFixedHeight(max(_LEAST, min(_MOST, lines)) * _ROW + M)
        self.note.setText(script.note())
        self.note.setVisible(bool(script.note()))
        self._show()

    @staticmethod
    def _item(parent: QTreeWidget | QTreeWidgetItem, line: Line) -> QTreeWidgetItem:
        item = QTreeWidgetItem(parent, [line.text])
        item.setData(0, _SPOT, line.spot)
        item.setToolTip(0, line.text)
        if line.spot.part != STEP:
            item.setForeground(0, QColor(COLORS["text_dim"]))
        return item

    @property
    def spot(self) -> Spot | None:
        item = self.tree.currentItem()
        return item.data(0, _SPOT) if item else None

    def choose(self, spot: Spot | None) -> None:
        """Choose a line, or the one nearest to where it was."""
        if spot is None or self._script is None or self._script.is_empty:
            return
        top = self.tree.topLevelItem(min(spot.case, self.tree.topLevelItemCount() - 1))
        found = [top.child(i) for i in range(top.childCount())]
        same = [item for item in found if item.data(0, _SPOT) == spot]
        near = [item for item in found if item.data(0, _SPOT).part == spot.part]
        item = top if spot.part == CASE else (same or near[-1:] or [top])[0]
        self.tree.setCurrentItem(item)
        self.tree.scrollToItem(item)

    def _show(self) -> None:
        spot = self.spot
        for action, _, tip in _BUTTONS:
            why = self._script.why_not(action, spot)
            self.buttons[action].setEnabled(not why)
            self.buttons[action].setToolTip(why or tip)
        self.form.show_entries(self._script.entries(spot) if spot else [])

    # Changing

    def _act(self, action: str) -> None:
        script, spot = self._script, self.spot

        def work() -> None:
            if action == "case":
                self._next = script.add_case(spot)
            elif action == "when":
                self._next = script.add_condition(spot)
            elif action == "step":
                self._next = script.add_step(spot)
            elif action == "remove":
                self._next = script.remove(spot)
            else:
                self._next = script.move(spot, action)

        self.wanted.emit(work)
