"""The searchable list of maps, grouped by area."""

from collections.abc import Iterable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QLineEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from ff4workshop.model.maps import world_of
from ff4workshop.services.maps import EMPTY_MAPS, NEW_ROOMS, OTHER_MAPS, WORLD_MAPS, Maps
from ff4workshop.services.new_rooms import shown_maps
from ff4workshop.ui.kit import COLORS, M, set_margins

_NUMBER = Qt.ItemDataRole.UserRole


class MapList(QWidget):
    chosen = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.search = QLineEdit(placeholderText="Find a map", clearButtonEnabled=True)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._choose_first)
        self.tree = QTreeWidget(headerHidden=True, uniformRowHeights=True, indentation=14)
        self.tree.currentItemChanged.connect(self._changed)
        layout = QVBoxLayout(self)
        set_margins(layout, 0, M)
        layout.addWidget(self.search)
        layout.addWidget(self.tree, 1)
        self._items: dict[int, QTreeWidgetItem] = {}
        self._groups: dict[int, str] = {}

    def load(self, maps: Maps, numbers: Iterable[int] | None = None) -> None:
        self.tree.blockSignals(True)
        self.tree.clear()
        self._items.clear()
        groups: dict[str, list[int]] = {}
        for number in shown_maps(maps) if numbers is None else numbers:
            groups.setdefault(maps.group(number), []).append(number)
        for name in (NEW_ROOMS, OTHER_MAPS, EMPTY_MAPS):
            if name in groups:
                groups[name] = groups.pop(name)
        self._groups = {number: name for name, found in groups.items() for number in found}
        for name, numbers in groups.items():
            parent: QTreeWidget | QTreeWidgetItem = self.tree
            if len(numbers) > 1:
                parent = QTreeWidgetItem(self.tree, [name])
                parent.setFlags(Qt.ItemFlag.ItemIsEnabled)
                parent.setExpanded(name == WORLD_MAPS)
            for number in numbers:
                text = maps.name(number)
                short = text.removeprefix(f"{name}: ") if parent is not self.tree else text
                item = QTreeWidgetItem(parent, [short])
                item.setData(0, _NUMBER, number)
                item.setToolTip(0, _tip(text, number))
                if name == EMPTY_MAPS:
                    item.setForeground(0, QColor(COLORS["text_off"]))
                self._items[number] = item
        if self.search.text():
            self._filter(self.search.text())
        self.tree.blockSignals(False)

    def refresh(self, maps: Maps, number: int) -> None:
        """Show a map that is open now under its new title, or in another group."""
        if number not in self._items:
            return
        if self._groups.get(number) != maps.group(number):
            self.load(maps)
            self.select(number)
        if world_of(number) is None and not maps.labels.has("mapProperties", number):
            name = maps.name(number)
            self._items[number].setText(0, name)
            self._items[number].setToolTip(0, _tip(name, number))

    def select(self, number: int) -> None:
        item = self._items.get(number)
        if item is None:
            self.tree.setCurrentItem(None)
        elif item is not self.tree.currentItem():
            if item.isHidden():
                self.search.clear()
            self.tree.setCurrentItem(item)
            self.tree.scrollToItem(item)

    def _changed(self, item: QTreeWidgetItem | None) -> None:
        number = item.data(0, _NUMBER) if item else None
        if number is not None:
            self.chosen.emit(number)

    def _filter(self, text: str) -> None:
        words = text.lower().split()
        for number, item in self._items.items():
            name = f"{item.toolTip(0)} {number}".lower()
            item.setHidden(not all(word in name for word in words))
        for i in range(self.tree.topLevelItemCount()):
            group = self.tree.topLevelItem(i)
            if group.childCount():
                shown = any(not group.child(c).isHidden() for c in range(group.childCount()))
                group.setHidden(not shown)
                group.setExpanded(shown and (bool(words) or group.text(0) == WORLD_MAPS))
        current = self.tree.currentItem()
        if current and not words:
            self.tree.scrollToItem(current)

    def _choose_first(self) -> None:
        for item in self._items.values():
            if not item.isHidden():
                self.tree.setCurrentItem(item)
                return


def _tip(name: str, number: int) -> str:
    return name if world_of(number) is not None else f"{name}\nMap {number}"
