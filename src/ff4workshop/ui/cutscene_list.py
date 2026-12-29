"""The list of all cutscenes: new ones, and those of the original game."""

from collections.abc import Iterable

from PySide6.QtCore import QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.services.cutscenes.book import CutsceneBook
from ff4workshop.ui.kit import ACCENT, COLORS, M, set_margins

_NUMBER = Qt.ItemDataRole.UserRole
_ANY_WIDTH = QSize(10, 24)
"""Long names are cut short and do not make the list wider."""


class CutsceneList(QWidget):
    chosen = Signal(object)
    """The number of a cutscene."""

    def __init__(self, book: CutsceneBook) -> None:
        super().__init__()
        self._book = book
        self.items = QListWidget(textElideMode=Qt.TextElideMode.ElideRight)
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.new = QPushButton("New", autoDefault=False)
        self.copy = QPushButton("Copy", autoDefault=False)
        self.delete = QPushButton("Put back", autoDefault=False)
        self.new.setToolTip("Make a new cutscene")
        self.copy.setToolTip("Make a new cutscene that is the same as this one")
        column = set_margins(QVBoxLayout(self), 0, M)
        column.addWidget(self.items, 1)
        row = set_margins(QHBoxLayout(), 0, M)
        for button in (self.new, self.copy, self.delete):
            row.addWidget(button)
        column.addLayout(row)
        self.items.currentItemChanged.connect(self._choose)

    def numbers(self) -> list[int]:
        return [*self._book.numbers(), *self._book.originals]

    def show_all(self, wanted: int) -> None:
        """List them again, and mark the one that is open."""
        book = self._book
        with QSignalBlocker(self.items):
            place = self.items.verticalScrollBar().value()
            self.items.clear()
            self._add_group("New", book.numbers(), wanted)
            self._add_group("Original", book.originals, wanted)
            self.items.verticalScrollBar().setValue(place)
            if self.items.currentItem():
                self.items.scrollToItem(self.items.currentItem())
        original = book.is_original(wanted)
        self.delete.setText("Put back" if original else "Delete")
        self.delete.setEnabled(not original or book.is_changed(wanted))
        self.delete.setToolTip(
            "Delete this cutscene" if not original
            else "Make it as in the original game again" if book.is_changed(wanted)
            else "It is as in the original game"
        )  # fmt: skip

    def _add_group(self, name: str, numbers: Iterable[int], wanted: int) -> None:
        head = QListWidgetItem(name, self.items)
        head.setFlags(Qt.ItemFlag.NoItemFlags)
        head.setForeground(QColor(COLORS["text_dim"]))
        font = head.font()
        font.setBold(True)
        head.setFont(font)
        empty = True
        for number in numbers:
            empty = False
            item = QListWidgetItem(self._book.title(number), self.items)
            item.setSizeHint(_ANY_WIDTH)
            item.setData(_NUMBER, number)
            changed = self._book.is_changed(number)
            item.setToolTip(f"{item.text()}, changed" if changed else item.text())
            if changed:
                item.setForeground(QColor(ACCENT))
            if number == wanted:
                self.items.setCurrentItem(item)
        if empty:
            note = QListWidgetItem("None yet", self.items)
            note.setFlags(Qt.ItemFlag.NoItemFlags)

    def _choose(self) -> None:
        if item := self.items.currentItem():
            self.chosen.emit(item.data(_NUMBER))
