"""The list of all cutscenes: new ones, and those of the original game."""

from collections.abc import Sequence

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
from ff4workshop.ui.lists import back_to

_NUMBER = Qt.ItemDataRole.UserRole
_ANY_WIDTH = QSize(10, 24)
"""Long names are cut short and do not make the list wider."""


class CutsceneList(QWidget):
    chosen = Signal(object)
    """The number of a cutscene."""

    def __init__(self, book: CutsceneBook) -> None:
        super().__init__()
        self._book = book
        self._listed: list[int] = []
        self._rows: dict[int, QListWidgetItem] = {}
        self.items = QListWidget(textElideMode=Qt.TextElideMode.ElideRight)
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.new = QPushButton("New", autoDefault=False)
        self.copy = QPushButton("Copy", autoDefault=False)
        self.delete = QPushButton("Put back", autoDefault=False)
        self.new.setToolTip("Make a new cutscene")
        column = set_margins(QVBoxLayout(self), 0, M)
        column.addWidget(self.items, 1)
        row = set_margins(QHBoxLayout(), 0, M)
        for button in (self.new, self.copy, self.delete):
            row.addWidget(button)
        column.addLayout(row)
        self.items.currentItemChanged.connect(self._choose)

    def numbers(self) -> list[int]:
        book = self._book
        return [*book.numbers(), *book.originals, *book.full_screen, *book.others]

    def show_all(self, wanted: int) -> None:
        """Show the names as they are now, and mark the one that is open."""
        book = self._book
        groups = (
            ("New", book.numbers()),
            ("Original", book.originals),
            ("Original, in full screen", book.full_screen),
            ("Original, others", book.others),
        )
        with QSignalBlocker(self.items):
            # A click must not replace the row that is being clicked.
            if self._listed != self.numbers():
                self._listed = self.numbers()
                place = self.items.verticalScrollBar().value()
                self.items.clear()
                self._rows = {}
                for name, numbers in groups:
                    self._add_group(name, numbers)
                self.items.setCurrentItem(self._rows[wanted])
                back_to(self.items, place)
            for number, item in self._rows.items():
                self._show_row(number, item)
            if self.items.currentItem() is not self._rows[wanted]:
                self.items.setCurrentItem(self._rows[wanted])
                self.items.scrollToItem(self._rows[wanted])
        original, timeline = book.is_original(wanted), book.has_timeline(wanted)
        self.copy.setEnabled(timeline)
        self.copy.setToolTip(
            "Make a new cutscene that is the same as this one" if timeline
            else "This one has no timeline, so there can only be one of it"
        )  # fmt: skip
        self.delete.setText("Put back" if original else "Delete")
        self.delete.setEnabled(not original or book.is_changed(wanted))
        self.delete.setToolTip(
            "Delete this cutscene" if not original
            else "Make it as in the original game again" if book.is_changed(wanted)
            else "It is as in the original game"
        )  # fmt: skip

    def _add_group(self, name: str, numbers: Sequence[int]) -> None:
        head = QListWidgetItem(name, self.items)
        head.setFlags(Qt.ItemFlag.NoItemFlags)
        head.setForeground(QColor(COLORS["text_dim"]))
        font = head.font()
        font.setBold(True)
        head.setFont(font)
        for number in numbers:
            item = QListWidgetItem(self.items)
            item.setSizeHint(_ANY_WIDTH)
            item.setData(_NUMBER, number)
            self._rows[number] = item
        if not numbers:
            note = QListWidgetItem("None yet", self.items)
            note.setFlags(Qt.ItemFlag.NoItemFlags)

    def _show_row(self, number: int, item: QListWidgetItem) -> None:
        name, changed = self._book.title(number), self._book.is_changed(number)
        item.setText(name)
        item.setToolTip(f"{name}, changed" if changed else name)
        item.setData(Qt.ItemDataRole.ForegroundRole, QColor(ACCENT) if changed else None)

    def _choose(self) -> None:
        if item := self.items.currentItem():
            self.chosen.emit(item.data(_NUMBER))
