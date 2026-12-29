"""The list of all pictures or animations, with a search and groups."""

from collections.abc import Iterable
from typing import Protocol

from PySide6.QtCore import QSignalBlocker, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (
    QComboBox,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.model.data_refs import DataRef
from ff4workshop.services.data.books import Row
from ff4workshop.ui.kit import ACCENT, M, S, set_margins

_DATA = Qt.ItemDataRole.UserRole
ALL, CHANGED = "All", "Changed"


class Book(Protocol):
    """Everything that a window can show."""

    def rows(self) -> list[Row]: ...
    def groups(self) -> Iterable[str]: ...


class Pictures(Protocol):
    """Small pictures for the names. Making one takes a moment."""

    def ready(self, ref: DataRef) -> QIcon | None: ...
    def is_fresh(self, ref: DataRef) -> bool: ...
    def of(self, ref: DataRef) -> QIcon: ...


class PictureList(QWidget):
    chosen = Signal()

    def __init__(self, book: Book, pictures: Pictures | None = None, size: QSize | None = None):
        super().__init__()
        self._book, self._pictures = book, pictures
        self._later = QTimer(self, singleShot=True, interval=0)
        self._later.timeout.connect(self._make_picture)
        self.search = QLineEdit(placeholderText="Find by name", clearButtonEnabled=True)
        self.group = QComboBox(toolTip="Which ones to list")
        self.group.addItems([ALL, *book.groups(), CHANGED])
        self.group.setMaxVisibleItems(20)
        self.list = QListWidget(uniformItemSizes=True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        if pictures:
            self.list.setIconSize(size)
            self._row = QSize(0, size.height() + 2 * S)
            self.list.verticalScrollBar().valueChanged.connect(lambda: self._later.start())
        layout = set_margins(QVBoxLayout(self), 0, M)
        layout.addWidget(self.search)
        layout.addWidget(self.group)
        layout.addWidget(self.list, 1)
        self.search.textChanged.connect(lambda: self.fill(self.ref))
        self.group.activated.connect(lambda: self.fill(self.ref))
        self.list.currentItemChanged.connect(lambda: self.chosen.emit())

    @property
    def ref(self) -> DataRef | None:
        item = self.list.currentItem()
        return item.data(_DATA) if item else None

    def show_one(self, ref: DataRef) -> None:
        with QSignalBlocker(self.search):
            self.search.clear()
        self.group.setCurrentText(next(r.group for r in self._book.rows() if r.ref == ref))
        self.fill(ref)

    def show_group(self, group: str) -> None:
        with QSignalBlocker(self.search):
            self.search.clear()
        self.group.setCurrentText(group)
        self.fill()

    def fill(self, chosen: DataRef | None = None) -> None:
        """List what fits the search, and choose one of them."""
        words, group = self.search.text().casefold().split(), self.group.currentText()
        with QSignalBlocker(self.list):
            place = self.list.verticalScrollBar().value()
            self.list.clear()
            for row in self._book.rows():
                fits = all(word in row.name.casefold() for word in words)
                in_group = group in (ALL, row.group) or (group == CHANGED and row.changed)
                if not (fits and in_group):
                    continue
                item = QListWidgetItem(row.name, self.list)
                item.setData(_DATA, row.ref)
                if self._pictures:
                    item.setSizeHint(self._row)
                    if ready := self._pictures.ready(row.ref):
                        item.setIcon(ready)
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
        self._later.start()
        self.chosen.emit()

    def _make_picture(self) -> None:
        """Make one missing picture that can be seen, and come back for the next."""
        if not self._pictures or not self.isVisible():
            return
        area = self.list.viewport().rect()
        first = self.list.indexAt(area.topLeft()).row()
        for index in range(max(first, 0), self.list.count()):
            item = self.list.item(index)
            if self.list.visualItemRect(item).top() > area.bottom():
                return
            if not self._pictures.is_fresh(item.data(_DATA)):
                item.setIcon(self._pictures.of(item.data(_DATA)))
                self._later.start()
                return

    def renew_pictures(self) -> None:
        """Make the pictures again, after an edit."""
        self._later.start()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._later.start()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._later.start()

    def show_changed(self) -> None:
        """Only colour the names again, after an edit."""
        changed = {row.ref: row.changed for row in self._book.rows()}
        for index in range(self.list.count()):
            item = self.list.item(index)
            on = changed.get(item.data(_DATA), False)
            item.setData(Qt.ItemDataRole.ForegroundRole, QColor(ACCENT) if on else None)
            item.setToolTip(f"{item.text()}, changed" if on else item.text())
