"""Choosing a battle to test."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.ui.kit import XL, M, WindowState, mark, set_margins
from ff4workshop.ui.tester import Tester

_BATTLE = Qt.ItemDataRole.UserRole


class BattleDialog(QDialog):
    def __init__(self, tester: Tester, number: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tester = tester
        self._map = number
        self._state = WindowState("battle")
        self.setWindowTitle("Test battle")
        self.setMinimumSize(380, 360)
        self.resize(480, 600)
        self.search = QLineEdit(
            placeholderText="Search by monster or number", clearButtonEnabled=True
        )
        self.search.textChanged.connect(self._filter)
        self.battles = QListWidget(uniformItemSizes=True)
        for index, name in enumerate(tester.service.battles()):
            item = QListWidgetItem(f"{index}  {name}", self.battles)
            item.setData(_BATTLE, index)
        self.battles.currentItemChanged.connect(self._chosen)
        self.battles.itemDoubleClicked.connect(self._start)
        self.place = mark(QLabel(wordWrap=True), role="hint")
        self.start = mark(QPushButton("Start battle"), primary=True)
        self.start.setDefault(True)
        self.start.clicked.connect(self._start)
        buttons = set_margins(QHBoxLayout(), 0, M)
        buttons.addWidget(self.place, 1)
        buttons.addWidget(self.start)
        layout = set_margins(QVBoxLayout(self), XL, M)
        layout.addWidget(self.search)
        layout.addWidget(self.battles, 1)
        layout.addLayout(buttons)
        self._state.restore(self)
        self.battles.setCurrentRow(self._state.value("battle", 0, int))
        self.search.setFocus()

    def _filter(self, text: str) -> None:
        words = text.lower().split()
        first = None
        for row in range(self.battles.count()):
            item = self.battles.item(row)
            hidden = not all(word in item.text().lower() for word in words)
            item.setHidden(hidden)
            if not hidden and first is None:
                first = item
        current = self.battles.currentItem()
        if first is None or current is None or current.isHidden():
            self.battles.setCurrentItem(first)
        if self.battles.currentItem():
            self.battles.scrollToItem(self.battles.currentItem())

    def _chosen(self, item: QListWidgetItem | None) -> None:
        self.start.setEnabled(item is not None)
        if item is None:
            self.place.setText("No battle matches the search.")
            return
        battle = item.data(_BATTLE)
        name = self._tester.service.map_name(self._tester.service.battle_map(battle, self._map))
        self.place.setText(f"Fought in {name}")

    def _start(self) -> None:
        item = self.battles.currentItem()
        if item:
            self._state.set_value("battle", item.data(_BATTLE))
            self._tester.battle(item.data(_BATTLE), self._map)

    def done(self, result: int) -> None:
        self._state.save(self)
        super().done(result)
