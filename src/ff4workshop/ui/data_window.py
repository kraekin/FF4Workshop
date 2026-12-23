"""The window for items, magic, shops, characters, monsters or battles.

They only differ in what they list."""

from dataclasses import dataclass

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QAction, QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.errors import WorkshopError
from ff4workshop.model.data_refs import DataRef
from ff4workshop.services.data.books import DataBooks
from ff4workshop.services.use import Use
from ff4workshop.ui.data_form import DataForm
from ff4workshop.ui.kit import ACCENT, COLORS, XL, L, M, WindowState, set_margins

_DATA = Qt.ItemDataRole.UserRole
_ALL, _CHANGED = "All", "Changed"


@dataclass(frozen=True)
class Kind:
    key: str
    title: str
    kinds: tuple[str, ...]


class DataWindow(QDialog):
    edited = Signal()
    follow = Signal(int, int, int, object)
    """Go to a map and tile, and to an event there."""
    open_event = Signal(int)
    show_data = Signal(object)
    test_battle = Signal(int)
    show_picture = Signal(object)
    show_animation = Signal(object)

    def __init__(
        self, books: DataBooks, kind: Kind, parent: QWidget, shortcuts: list[QAction]
    ) -> None:
        super().__init__(parent)
        self._books = books
        self._kind = kind
        self._state = WindowState(kind.key)
        self.setWindowTitle(kind.title)
        self.addActions(shortcuts)
        self.search = QLineEdit(placeholderText="Find by name", clearButtonEnabled=True)
        self.group = QComboBox()
        self.list = QListWidget(uniformItemSizes=True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.form = DataForm()
        self.uses = QTreeWidget(headerHidden=True, indentation=16, uniformRowHeights=True)
        self.uses.setHorizontalScrollMode(QTreeWidget.ScrollMode.ScrollPerPixel)
        self.go = QPushButton("Go there", autoDefault=False)
        self.test = QPushButton("Test battle", autoDefault=False)
        self.test.setToolTip("Start the game in this battle")
        self.picture = QPushButton("Edit graphics", autoDefault=False)
        self.picture.setToolTip("Show how it looks in the window for graphics and colours")
        self.animation = QPushButton("Edit animation", autoDefault=False)
        self.animation.setToolTip("Play it in the window for battle animations")
        self.restore = QPushButton("Restore original", autoDefault=False)
        self.restore.setToolTip("Give everything on this page the value of the original game")
        self._build()
        self._connect()
        self._state.restore(self, [self.split, self.parts])
        self._fill()

    def _build(self) -> None:
        left, right = QWidget(), QWidget()
        column = set_margins(QVBoxLayout(left), 0, M)
        column.addWidget(self.search)
        column.addWidget(self.group)
        column.addWidget(self.list, 1)
        groups = dict.fromkeys(row.group for row in self._books.rows(self._kind.kinds))
        self.group.addItems([_ALL, *(groups if len(groups) > 1 else ()), _CHANGED])
        self.group.setToolTip("Which ones to list")
        self.parts = QSplitter(Qt.Orientation.Vertical, childrenCollapsible=False)
        self.parts.addWidget(self.form)
        self.parts.addWidget(self.uses)
        self.parts.setStretchFactor(0, 1)
        self.parts.setSizes([500, 150])
        self.uses.setMinimumHeight(70)
        column = set_margins(QVBoxLayout(right), 0, L)
        column.setContentsMargins(M, 0, 0, 0)
        column.addWidget(self.parts, 1)
        buttons = set_margins(QHBoxLayout(), 0, M)
        buttons.addWidget(self.go)
        buttons.addWidget(self.test)
        buttons.addWidget(self.picture)
        buttons.addWidget(self.animation)
        buttons.addStretch(1)
        buttons.addWidget(self.restore)
        column.addLayout(buttons)
        self.split = QSplitter(Qt.Orientation.Horizontal, childrenCollapsible=False)
        self.split.addWidget(left)
        self.split.addWidget(right)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([270, 650])
        layout = set_margins(QVBoxLayout(self), XL, L)
        layout.addWidget(self.split)
        self.setMinimumSize(940, 520)
        self.resize(1000, 780)

    def _connect(self) -> None:
        self.search.textChanged.connect(lambda: self._fill(self.ref))
        self.group.activated.connect(lambda: self._fill(self.ref))
        self.list.currentItemChanged.connect(lambda: self._show())
        self.uses.itemDoubleClicked.connect(lambda: self._go())
        self.uses.currentItemChanged.connect(lambda: self._show_go())
        self.go.clicked.connect(self._go)
        self.test.clicked.connect(self._test)
        self.picture.clicked.connect(lambda: self.show_picture.emit(self._books.picture(self.ref)))
        self.animation.clicked.connect(
            lambda: self.show_animation.emit(self._books.animation(self.ref))
        )
        self.restore.clicked.connect(self._restore)
        self.form.wanted.connect(self._do)

    # Showing

    @property
    def ref(self) -> DataRef | None:
        item = self.list.currentItem()
        return item.data(_DATA) if item else None

    def show_one(self, ref: DataRef) -> None:
        with QSignalBlocker(self.search):
            self.search.clear()
        self.group.setCurrentIndex(0)
        self._fill(ref)

    def refresh(self) -> None:
        """Show the project as it is now, after undo or a change in another window."""
        self._fill(self.ref)

    def _fill(self, chosen: DataRef | None = None) -> None:
        """List what fits the search, and choose one of them."""
        words, group = self.search.text().casefold().split(), self.group.currentText()
        with QSignalBlocker(self.list):
            place = self.list.verticalScrollBar().value()
            self.list.clear()
            for row in self._books.rows(self._kind.kinds):
                fits = all(word in row.name.casefold() for word in words)
                in_group = group in (_ALL, row.group) or (group == _CHANGED and row.changed)
                # The chosen one stays, or its page would close while it is edited.
                if not (fits and in_group) and (row.ref != chosen or words):
                    continue
                item = QListWidgetItem(row.name, self.list)
                item.setData(_DATA, row.ref)
                item.setToolTip(f"{row.name}, changed" if row.changed else row.name)
                if row.changed:
                    item.setForeground(QColor(ACCENT))
                if row.ref == chosen:
                    self.list.setCurrentItem(item)
            if self.list.currentItem() is None and self.list.count():
                self.list.setCurrentRow(0)
            self.list.verticalScrollBar().setValue(place)
        if self.list.currentItem():
            self.list.scrollToItem(self.list.currentItem())
        self._show()

    def _show(self) -> None:
        ref = self.ref
        self.uses.clear()
        self.parts.setVisible(ref is not None)
        self.restore.setEnabled(ref is not None and self._books.is_changed(ref))
        self.test.setVisible(ref is not None and self._books.battle(ref) is not None)
        self.picture.setVisible(ref is not None and self._books.picture(ref) is not None)
        self.animation.setVisible(ref is not None and self._books.animation(ref) is not None)
        if ref is None:
            self._show_go()
            return
        self.form.show_sections(ref, self._books.sections(ref), self._books.technical(ref))
        found = self._books.uses(ref)
        for title, uses in found.items():
            top = QTreeWidgetItem(self.uses, [title])
            for use in uses:
                item = QTreeWidgetItem(top, [use.text])
                item.setToolTip(0, use.text)
                item.setData(0, _DATA, use)
            top.setExpanded(True)
        if not found:
            top = QTreeWidgetItem(self.uses, ["Nothing in the game uses it."])
            top.setForeground(0, QColor(COLORS["text_dim"]))
        self.uses.setVisible(self._books.has_uses(ref))
        self.go.setVisible(self._books.has_uses(ref))
        self._show_go()

    @property
    def _use(self) -> Use | None:
        item = self.uses.currentItem()
        return item.data(0, _DATA) if item else None

    def _show_go(self) -> None:
        use = self._use
        ready = use is not None and bool(use.place or use.event or use.data)
        self.go.setEnabled(ready)
        self.go.setToolTip(
            "Show it. A double-click does the same" if ready
            else "This window comes later" if use
            else "Choose a place above first"
        )  # fmt: skip

    def _test(self) -> None:
        self.finish_typing()
        self.test_battle.emit(self._books.battle(self.ref))

    def _go(self) -> None:
        use = self._use
        if use is None:
            return
        if use.data:
            self.show_data.emit(use.data)
        elif use.place:
            self.follow.emit(*use.place, use.event)
        elif use.event:
            self.open_event.emit(use.event)

    # Changing

    def finish_typing(self) -> None:
        """Take over a name that is still being typed."""
        if isinstance(self.focusWidget(), QLineEdit) and self.focusWidget() is not self.search:
            self.setFocus()

    def _restore(self) -> None:
        self._do(lambda: self._books.restore(self.ref))

    def _do(self, work) -> None:
        try:
            work()
        except WorkshopError as error:
            box = QMessageBox(
                QMessageBox.Icon.Warning, "FF4Workshop", "That did not work.", parent=self
            )
            box.setInformativeText(f"{error}.")
            box.exec()
        self.refresh()
        self.edited.emit()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.finish_typing()
        self._state.save(self, [self.split, self.parts])
        event.accept()

    def reject(self) -> None:
        """Esc closes the window the same way as its button."""
        self.close()
