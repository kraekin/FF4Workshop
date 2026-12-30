"""The window that shows where every story switch, character and event is used."""

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QAction, QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFormLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTabBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.errors import WorkshopError
from ff4workshop.services.event_editing import NAME_LENGTH
from ff4workshop.services.switch_list import (
    CHARACTERS,
    COUNTERS,
    EVENTS,
    SCOPES,
    SWITCHES,
    SwitchList,
)
from ff4workshop.services.use import Use
from ff4workshop.ui.kit import COLORS, XL, L, M, WindowState, mark, set_margins

_DATA = Qt.ItemDataRole.UserRole
_ABOUT = {
    SWITCHES: "A story switch remembers that something has happened. Events turn it on or off, "
    "and what characters and tiles do can depend on it.",
    COUNTERS: "A counter is a number from 0 to 254 that the game saves. Every counter is 0 when "
    "the game starts. Events change them, and an if can look at them. Counters need the 2 MB ROM.",
    CHARACTERS: "Every character can be shown or hidden by events. This affects every "
    "map with that character, from the next time a map is entered.",
    EVENTS: "Everything that happens in the game is an event. Several characters and tiles can "
    "run the same one.",
}
_START = {SWITCHES: "On when the game starts", CHARACTERS: "Visible when the game starts"}


class SwitchWindow(QDialog):
    edited = Signal()
    follow = Signal(int, int, int, object)
    """Go to a map and tile, and to an event there."""
    open_event = Signal(int)

    def __init__(self, rows: SwitchList, parent: QWidget, shortcuts: list[QAction]) -> None:
        super().__init__(parent)
        self._rows = rows
        self._state = WindowState("switches")
        self.setWindowTitle("Switches and events")
        self.addActions(shortcuts)
        self.tabs = QTabBar()
        for scope in SCOPES:
            self.tabs.addTab(scope)
        self.about = mark(QLabel(wordWrap=True), role="hint")
        self.search = QLineEdit(placeholderText="Find by name", clearButtonEnabled=True)
        self.unused = QCheckBox("Show unused ones")
        self.list = QListWidget(uniformItemSizes=True)
        self.name = QLineEdit(maxLength=NAME_LENGTH)
        self.name.setToolTip("Only shown in FF4Workshop. Clear it to get the old name back")
        self.start = QCheckBox()
        self.uses = QTreeWidget(headerHidden=True, indentation=16, uniformRowHeights=True)
        self.uses.setHorizontalScrollMode(QTreeWidget.ScrollMode.ScrollPerPixel)
        self.go = QPushButton("Go there")
        self._build()
        self._connect()
        self._state.restore(self, [self.split])
        self._fill()

    def _build(self) -> None:
        left, right = QWidget(), QWidget()
        column = set_margins(QVBoxLayout(left), 0, M)
        column.addWidget(self.search)
        column.addWidget(self.list, 1)
        column.addWidget(self.unused)
        column = set_margins(QVBoxLayout(right), 0, M)
        column.setContentsMargins(M, 0, 0, 0)
        form = set_margins(QFormLayout(), 0, M)
        form.setHorizontalSpacing(L)
        form.addRow("Name", self.name)
        column.addLayout(form)
        column.addWidget(self.start)
        column.addWidget(self.uses, 1)
        column.addWidget(self.go, 0, Qt.AlignmentFlag.AlignLeft)
        self.split = QSplitter(Qt.Orientation.Horizontal, childrenCollapsible=False)
        self.split.addWidget(left)
        self.split.addWidget(right)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([320, 520])
        layout = set_margins(QVBoxLayout(self), XL, L)
        layout.addWidget(self.tabs)
        layout.addWidget(self.about)
        layout.addWidget(self.split, 1)
        self.go.setAutoDefault(False)
        self.setMinimumSize(700, 460)
        self.resize(900, 640)

    def _connect(self) -> None:
        self.tabs.currentChanged.connect(self._tab_changed)
        self.search.textChanged.connect(lambda: self._fill(self.number))
        self.unused.toggled.connect(lambda: self._fill(self.number))
        self.list.currentItemChanged.connect(lambda: self._show())
        self.name.editingFinished.connect(self._rename)
        self.start.clicked.connect(self._set_start)
        self.uses.itemDoubleClicked.connect(lambda: self._go())
        self.uses.currentItemChanged.connect(lambda: self._show_go())
        self.go.clicked.connect(self._go)

    # Showing

    @property
    def scope(self) -> str:
        return SCOPES[self.tabs.currentIndex()]

    @property
    def number(self) -> int | None:
        item = self.list.currentItem()
        return item.data(_DATA) if item else None

    def show_one(self, scope: str, number: int) -> None:
        with QSignalBlocker(self.search):
            self.search.clear()
        self.tabs.setCurrentIndex(SCOPES.index(scope))
        self._fill(number)

    def _tab_changed(self) -> None:
        # Clicking a tab does not take the focus from a name that is still being typed.
        self._rename()
        self._fill()

    def refresh(self) -> None:
        """Show the project as it is now, after undo or a change in another window."""
        self._fill(self.number)

    def _fill(self, chosen: int | None = None) -> None:
        """List what fits the search, and choose one of them."""
        words = self.search.text().casefold().split()
        dim = QColor(COLORS["text_dim"])
        with QSignalBlocker(self.list):
            self.list.clear()
            for row in self._rows.rows(self.scope):
                if not (row.used or self.unused.isChecked() or row.number == chosen):
                    continue
                if not all(word in row.name.casefold() for word in words):
                    continue
                item = QListWidgetItem(row.name, self.list)
                item.setData(_DATA, row.number)
                if not row.used:
                    item.setForeground(dim)
                if row.number == chosen:
                    self.list.setCurrentItem(item)
            if self.list.currentItem() is None and self.list.count():
                self.list.setCurrentRow(0)
        self.about.setText(_ABOUT[self.scope])
        if self.list.currentItem():
            self.list.scrollToItem(self.list.currentItem())
        self._show()

    def _show(self) -> None:
        number, scope = self.number, self.scope
        self.uses.clear()
        for widget in (self.name, self.start, self.uses):
            widget.setEnabled(number is not None)
        self.start.setVisible(scope in _START)
        self.start.setText(_START.get(scope, ""))
        self._named = None
        if number is None:
            self.name.clear()
            QTreeWidgetItem(self.uses, ["Nothing fits the search."])
            self._show_go()
            return
        self._named = scope, number, self.list.currentItem().text()
        self.name.setText(self._named[2])
        self.start.setChecked(bool(self._rows.at_start(scope, number)))
        for group in self._rows.groups(scope, number):
            top = QTreeWidgetItem(self.uses, [group.title if group.uses else group.empty])
            if not group.uses:
                top.setForeground(0, QColor(COLORS["text_dim"]))
            for use in group.uses:
                row = QTreeWidgetItem(top, [use.text])
                row.setToolTip(0, use.text)
                row.setData(0, _DATA, use)
            top.setExpanded(True)
        self._show_go()

    @property
    def _use(self) -> Use | None:
        item = self.uses.currentItem()
        return item.data(0, _DATA) if item else None

    def _show_go(self) -> None:
        use = self._use
        event = self.scope == EVENTS and self.number is not None
        if event and not (use and use.place):
            self.go.setText("Open this event")
            self.go.setEnabled(True)
            self.go.setToolTip("Show its steps in the main window")
            return
        ready = use is not None and (use.place is not None or bool(use.event))
        self.go.setText("Go there")
        self.go.setEnabled(ready)
        self.go.setToolTip(
            "Show it in the main window. A double-click does the same" if ready
            else "Choose a place above first"
        )  # fmt: skip

    def _go(self) -> None:
        use = self._use
        if use and use.place:
            self.follow.emit(*use.place, use.event)
        elif use and use.event:
            self.open_event.emit(use.event)
        elif self.scope == EVENTS and self.number is not None:
            self.open_event.emit(self.number)

    # Changing

    def _rename(self) -> None:
        if self._named is None:
            return
        name, (scope, number, before) = " ".join(self.name.text().split()), self._named
        if name != before:
            self._do(lambda: self._rows.rename(scope, number, name))

    def _set_start(self, on: bool) -> None:
        number = self.number
        self._do(lambda: self._rows.set_at_start(self.scope, number, on))

    def _do(self, work) -> None:
        try:
            work()
        except WorkshopError as error:
            box = QMessageBox(
                QMessageBox.Icon.Warning, "FF4Workshop", "That did not work.", parent=self
            )
            box.setInformativeText(str(error))
            box.exec()
        self.refresh()
        self.edited.emit()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._state.save(self, [self.split])
        event.accept()

    def reject(self) -> None:
        """Esc closes the window the same way as its button."""
        self.close()
