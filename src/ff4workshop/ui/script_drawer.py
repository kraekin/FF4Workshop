"""The drawer under the map that shows a script's steps, with the buttons to change them."""

from collections.abc import Callable

from PySide6.QtCore import QItemSelectionModel, QPoint, Qt, Signal
from PySide6.QtGui import QAction, QColor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QMenu,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.model.maps import GameTrigger
from ff4workshop.model.scripts import Spot
from ff4workshop.services.step_kinds import GROUPS, KINDS
from ff4workshop.services.step_text import Step
from ff4workshop.ui.event_tools import EventTools
from ff4workshop.ui.fields import ElidedLabel, finish_typing
from ff4workshop.ui.kit import COLORS, M, S, mark, set_margins

_STEP = Qt.ItemDataRole.UserRole
_HINT = "Choose an event on the right"
_NOTHING_HERE = "Nothing happens here."


class ScriptDrawer(QWidget):
    test_wanted = Signal(object, object, bool)
    """A script and one of its events. True means run it at once."""
    text_wanted = Signal(object)
    window_wanted = Signal()
    """Move to a window of its own, or back."""

    def __init__(self, tools: EventTools) -> None:
        super().__init__()
        self._tools = tools
        self.title = mark(ElidedLabel(_HINT), role="hint")
        self.tree = QTreeWidget(headerHidden=True, indentation=18, uniformRowHeights=True)
        self.tree.setHorizontalScrollMode(QTreeWidget.ScrollMode.ScrollPerPixel)
        self.tree.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_menu)
        self.tree.itemSelectionChanged.connect(self._changed)
        self.tree.itemDoubleClicked.connect(self._edit_text)
        self._build_buttons()
        self._build_actions()
        top = set_margins(QHBoxLayout(), 0, M)
        top.addWidget(self.title, 1)
        for button in (self.beside, self.run):
            top.addWidget(button)
        edit = set_margins(QHBoxLayout(), 0, M)
        for button in (self.add, self.delete, self.up, self.down, self.more):
            edit.addWidget(button)
        edit.addStretch(1)
        edit.addWidget(self.own_window)
        layout = set_margins(QVBoxLayout(self), 0, S)
        layout.addLayout(top)
        layout.addLayout(edit)
        layout.addWidget(self.tree, 1)
        tools.opened.connect(self.refresh)
        tools.chosen.connect(self._show_chosen)
        self.refresh()

    # Building

    def _build_buttons(self) -> None:
        tools = self._tools
        self.beside, self.run = QPushButton("Start beside it"), QPushButton("Run it now")
        self.beside.clicked.connect(lambda: self._test(False))
        self.run.clicked.connect(lambda: self._test(True))
        self.own_window = QPushButton("Pop out")
        self.own_window.setToolTip("Show the steps in a window of their own, for long events")
        self.own_window.clicked.connect(self.window_wanted)
        self.add = QPushButton("Add step")
        self.add.setMenu(self._kinds_menu(self.add))
        self.delete = QPushButton("Delete")
        self.delete.clicked.connect(tools.delete)
        self.up, self.down = QPushButton("Up"), QPushButton("Down")
        self.up.clicked.connect(lambda: tools.move(-1))
        self.down.clicked.connect(lambda: tools.move(1))
        self.more = QPushButton("More")

    def _kinds_menu(self, parent: QWidget) -> QMenu:
        menu = QMenu(parent)
        for group in GROUPS:
            under = menu.addMenu(group)
            under.setToolTipsVisible(True)
            for kind in KINDS:
                if kind.group == group:
                    action = under.addAction(kind.name)
                    action.setToolTip(kind.note)
                    action.triggered.connect(lambda _=False, kind=kind: self._tools.add(kind))
        return menu

    def _build_actions(self) -> None:
        tools = self._tools
        self.actions_: dict[str, QAction] = {}
        rows: tuple[tuple[str, str, Callable[[], None]] | None, ...] = (
            ("Copy", "Ctrl+C", tools.copy),
            ("Cut", "Ctrl+X", tools.cut),
            ("Paste after", "Ctrl+V", tools.paste),
            ("Duplicate", "Ctrl+D", tools.duplicate),
            None,
            ("Do these at the same time", "", tools.join),
            ("Do these one after the other", "", tools.split),
            None,
            ("Add case", "", tools.add_case),
        )
        menu = QMenu(self.more)
        menu.setToolTipsVisible(True)
        for row in rows:
            if row is None:
                menu.addSeparator()
                continue
            name, key, slot = row
            action = menu.addAction(name)
            action.triggered.connect(lambda _=False, slot=slot: slot())
            self._listen(action, key)
            self.actions_[name] = action
        self.more.setMenu(menu)
        for key, slot in (
            ("Del", tools.delete), ("Alt+Up", lambda: tools.move(-1)),
            ("Alt+Down", lambda: tools.move(1)),
        ):  # fmt: skip
            action = QAction(self)
            action.triggered.connect(lambda _=False, slot=slot: slot())
            self._listen(action, key)
        self.up.setToolTip("Move up (Alt+Up)")
        self.down.setToolTip("Move down (Alt+Down)")

    def _listen(self, action: QAction, key: str) -> None:
        """Make a key work while the steps have the focus, and only then."""
        if key:
            action.setShortcut(key)
            action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.tree.addAction(action)

    # Showing

    def refresh(self) -> None:
        """Fill the list again, after another script was opened or this one changed."""
        script = self._tools.script
        bar = self.tree.verticalScrollBar().value()
        self.tree.blockSignals(True)
        self.tree.clear()
        mark(self.title, role="heading" if script else "hint")
        self.title.setText(script.name if script else _HINT)
        if script and not script.clauses:
            row = QTreeWidgetItem(self.tree, [_NOTHING_HERE])
            row.setForeground(0, QColor(COLORS["text_dim"]))
        for clause in script.clauses if script else ():
            name = clause.event_name
            top = QTreeWidgetItem(self.tree, [f"{clause.text}: {name}" if script.source else name])
            font = top.font(0)
            font.setBold(True)
            top.setFont(0, font)
            game_map = self._tools.editor.maps.get(self._tools.number)
            steps = self._tools.editor.events.steps(clause.event, game_map, script.lines)
            problems = self._tools.problems(clause)
            for step in steps if clause.event else ():
                self._add(top, step, problems)
            top.setExpanded(True)
        self.tree.blockSignals(False)
        self.tree.verticalScrollBar().setValue(bar)

    def _add(self, parent: QTreeWidgetItem, step: Step, problems: dict[Spot, str]) -> None:
        row = QTreeWidgetItem(parent, [step.text])
        row.setData(0, _STEP, step)
        problem = problems.get(step.spot, "")
        row.setToolTip(0, f"{step.text}\n{problem}" if problem else step.text)
        if problem:
            row.setForeground(0, QColor(COLORS["danger"]))
        for child in step.children:
            self._add(row, child, problems)
        row.setExpanded(True)

    def _show_chosen(self) -> None:
        """Mark the steps that are chosen, without announcing it."""
        tools, wanted = self._tools, set(self._tools.spots)
        if tools.script and tools.script.clauses:
            top = self.tree.topLevelItem(tools.clause)
            rows = [row for row in _under(top) if row.data(0, _STEP).spot in wanted] or [top]
            if set(rows) != set(self.tree.selectedItems()):
                self.tree.blockSignals(True)
                self.tree.setCurrentItem(rows[0], 0, QItemSelectionModel.SelectionFlag.Clear)
                for row in rows:
                    row.setSelected(True)
                self.tree.blockSignals(False)
                self.tree.scrollToItem(rows[-1])
        self._show_buttons()

    def _changed(self) -> None:
        """The user chose other rows. Those of one event count, and it is the current one."""
        rows = self.tree.selectedItems()
        if not rows or not self._tools.script or not self._tools.script.clauses:
            return
        current = self.tree.currentItem()
        top = _top(current if current in rows else rows[0])
        spots = [
            row.data(0, _STEP).spot
            for row in rows
            if _top(row) is top and row.data(0, _STEP) and row.data(0, _STEP).spot
        ]
        whole = {spot for spot in spots if len(spot) == 2}
        spots = sorted(spot for spot in spots if len(spot) != 3 or spot[:2] not in whole)
        self._tools.choose(self.tree.indexOfTopLevelItem(top), spots)

    # Buttons

    def _show_buttons(self) -> None:
        tools = self._tools
        some = tools.current is not None
        steps = bool(tools.real_spots) and tools.steps is not None
        broken = some and bool(tools.event) and tools.steps is None
        first = "Choose an event first" if not tools.script else _NOTHING_HERE
        for button, tip in (
            (self.beside, "Test with the switches set for this event, standing next to it"),
            (self.run, "Test with this event running as soon as the map appears"),
        ):
            button.setEnabled(some)
            button.setToolTip(tip if some else first)
        placed = tools.source is not None and not isinstance(tools.source, GameTrigger)
        self.beside.setVisible(not tools.script or placed)
        may_add = some and not broken and bool(tools.source or tools.event)
        self.add.setEnabled(may_add)
        self.add.setToolTip(
            "Add a step after the chosen one, or at the end" if may_add
            else "This event cannot be read" if broken else first
        )  # fmt: skip
        may_delete = steps or tools.may_delete_case()
        self.delete.setEnabled(may_delete)
        self.delete.setToolTip(
            "Delete (Del)" if may_delete
            else "The last case always stays, but it can do nothing" if some
            else first
        )  # fmt: skip
        for button, by in ((self.up, -1), (self.down, 1)):
            button.setEnabled(some and not broken and tools.may_move(by))
        self.more.setEnabled(some)
        self.more.setToolTip("" if some else first)
        for name, on, why in (
            ("Copy", steps, "Choose a step first"),
            ("Cut", steps, "Choose a step first"),
            ("Duplicate", steps, "Choose a step first"),
            ("Paste after", bool(tools.clipboard) and may_add, "Copy a step first"),
            ("Do these at the same time", steps and tools.may_join(),
             "Choose two or more movements right below each other"),
            ("Do these one after the other", steps and tools.may_split(),
             "Choose movements that happen at the same time"),
            ("Add case", some and tools.source is not None,
             "The game runs this event by itself, whatever the switches are"),
        ):  # fmt: skip
            self.actions_[name].setEnabled(on)
            self.actions_[name].setToolTip("" if on else why)

    def current_step(self) -> Step | None:
        """The chosen step, if it is only one."""
        rows = self.tree.selectedItems()
        return rows[0].data(0, _STEP) if len(rows) == 1 else None

    def _show_menu(self, place: QPoint) -> None:
        if self._tools.current is None:
            return
        menu = QMenu(self)
        add = self._kinds_menu(menu)
        add.setTitle("Add step")
        menu.addMenu(add).setEnabled(self.add.isEnabled())
        step = self.current_step()
        text = menu.addAction("Edit text...")
        text.setEnabled(step is not None and step.says is not None)
        text.triggered.connect(lambda: self._edit_text())
        for name, button in (("Delete", self.delete), ("Move up", self.up),
                             ("Move down", self.down)):  # fmt: skip
            action = menu.addAction(name)
            action.setEnabled(button.isEnabled())
            action.triggered.connect(lambda _=False, button=button: button.click())
        menu.addSeparator()
        menu.addActions(self.more.menu().actions())
        menu.exec(self.tree.viewport().mapToGlobal(place))
        menu.deleteLater()

    def _test(self, run: bool) -> None:
        finish_typing()
        self.test_wanted.emit(self._tools.script, self._tools.current, run)

    def _edit_text(self) -> None:
        step = self.current_step()
        if step is not None and step.says is not None:
            self.text_wanted.emit(step.says)


def _top(row: QTreeWidgetItem) -> QTreeWidgetItem:
    while row.parent():
        row = row.parent()
    return row


def _under(row: QTreeWidgetItem) -> list[QTreeWidgetItem]:
    result = []
    for place in range(row.childCount()):
        result += [row.child(place), *_under(row.child(place))]
    return result
