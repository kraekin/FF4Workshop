"""The steps of an animation, and the values of the chosen one below them."""

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.services.animations.steps import KINDS, Steps
from ff4workshop.ui.entry_fields import EntryForm
from ff4workshop.ui.kit import ACCENT, M, mark, set_margins

_LABELS = 90


class StepTable(QWidget):
    wanted = Signal(object)
    """Something that changes the project, to be run by the window."""
    chosen = Signal(int)
    """The user has chosen a step."""

    def __init__(self) -> None:
        super().__init__()
        self._steps: Steps | None = None
        self._next: int | None = None
        self._running: int | None = None
        self.title = mark(QLabel("Steps"), role="heading")
        self.list = QListWidget(uniformItemSizes=True)
        self.list.setMinimumHeight(120)
        self.add = QPushButton("Add", autoDefault=False)
        self.add.setToolTip("Add a step after the chosen one")
        self.menu = QMenu(self.add)
        for kind, name in KINDS:
            self.menu.addAction(name).triggered.connect(lambda _=False, k=kind: self._add(k))
        self.add.setMenu(self.menu)
        self.copy = QPushButton("Copy picture", autoDefault=False)
        self.copy.setToolTip("Add a step with a copy of this picture, to change it a little")
        self.remove = QPushButton("Remove", autoDefault=False)
        self.up = QPushButton("Up", autoDefault=False)
        self.down = QPushButton("Down", autoDefault=False)
        self.form = EntryForm(_LABELS)
        self._build()

    def _build(self) -> None:
        first, second = set_margins(QHBoxLayout(), 0, M), set_margins(QHBoxLayout(), 0, M)
        for button in (self.add, self.copy):
            first.addWidget(button, 1)
        for button in (self.remove, self.up, self.down):
            second.addWidget(button, 1)
        column = set_margins(QVBoxLayout(self), 0, M)
        column.addWidget(self.title)
        column.addWidget(self.list, 1)
        column.addLayout(first)
        column.addLayout(second)
        column.addWidget(self.form)
        self.list.currentRowChanged.connect(self._choose)
        self.list.itemClicked.connect(lambda: self.chosen.emit(self.at))
        self.copy.clicked.connect(lambda: self._do(lambda s, at: s.copy_picture(at)))
        self.remove.clicked.connect(lambda: self._do(lambda s, at: s.remove(at)))
        self.up.clicked.connect(lambda: self._do(lambda s, at: s.move(at, -1)))
        self.down.clicked.connect(lambda: self._do(lambda s, at: s.move(at, 1)))
        self.form.wanted.connect(self.wanted)

    @property
    def at(self) -> int:
        """The chosen step, or -1."""
        return self.list.currentRow()

    def load(self, steps: Steps, *, new: bool) -> None:
        """Show the steps. The chosen one stays, unless a button has made another one."""
        at = 0 if new else self.at
        if self._next is not None:
            at, self._next = self._next, None
        self._steps = steps
        with QSignalBlocker(self.list):
            self.list.clear()
            for line in steps.lines():
                item = QListWidgetItem(line.text, self.list)
                item.setToolTip(line.text)
            if self.list.count():
                self.list.setCurrentRow(max(0, min(at, self.list.count() - 1)))
        self._running = None
        self._show()

    def show_running(self, step: int | None) -> None:
        """Mark the step that is on the screen."""
        for number, on in ((self._running, False), (step, True)):
            if number is not None and number < self.list.count():
                colour = QColor(ACCENT) if on else None
                self.list.item(number).setData(Qt.ItemDataRole.ForegroundRole, colour)
        self._running = step

    def _choose(self, at: int) -> None:
        self._show()
        self.chosen.emit(at)

    def _show(self) -> None:
        at, lines = self.at, self._steps.lines() if self._steps else []
        there = 0 <= at < len(lines)
        self.copy.setEnabled(there and lines[at].picture is not None)
        self.remove.setEnabled(there)
        self.up.setEnabled(there and at > 0)
        self.down.setEnabled(there and at < len(lines) - 1)
        self.form.show_entries(self._steps.entries(at) if there else [])

    # Changing

    def _add(self, kind: str) -> None:
        def work() -> None:
            self._next = self._steps.add(kind, self.at if self.at >= 0 else None)

        self.wanted.emit(work)

    def _do(self, change) -> None:
        def work() -> None:
            self._next = change(self._steps, self.at)

        self.wanted.emit(work)
