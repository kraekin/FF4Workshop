"""The table of what each level brings. Its cells can be edited."""

from dataclasses import replace

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableView, QVBoxLayout, QWidget

from ff4workshop.services.data.levels import ABILITIES, CHANCES, LAST_LEVEL, Growth, Levels
from ff4workshop.ui.kit import set_margins, tidy_table

_EXP, _HP, _MP, _POINTS, _FIRST = range(5)
_HEADERS = ("Exp.", "HP", "MP", "Points", *ABILITIES)
_TIPS = (
    "Experience that it takes to get from the level before to this one",
    "HP that the level brings. The game adds up to an eighth by chance",
    "MP that the level brings. The game adds up to an eighth by chance",
    "Points for each ability with a mark: 0 to 6, or -1",
    *(f"Whether {name.lower()} gets the points" for name in ABILITIES),
)
_KEYS = {_EXP: "exp", _HP: "hp", _MP: "mp", _POINTS: "points"}
_HEIGHT = 330
Index = QModelIndex | QPersistentModelIndex
Role = Qt.ItemDataRole


class LevelModel(QAbstractTableModel):
    wanted = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.levels: Levels | None = None
        self._rows: list[Growth] = []

    def load(self, levels: Levels) -> None:
        rows = [levels.of(level) for level in range(levels.first, LAST_LEVEL + 1)]
        rows += [levels.chance(number) for number in range(CHANCES)]
        if self.levels is None or len(rows) != len(self._rows) or levels.first != self.levels.first:
            self.beginResetModel()
            self.levels, self._rows = levels, rows
            self.endResetModel()
            return
        self.levels, self._rows = levels, rows
        self.dataChanged.emit(self.index(0, 0), self.index(len(rows) - 1, len(_HEADERS) - 1))

    def rowCount(self, parent: Index = QModelIndex()) -> int:  # noqa: B008, N802
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: Index = QModelIndex()) -> int:  # noqa: B008, N802
        return len(_HEADERS)

    def _is_chance(self, row: int) -> bool:
        return row >= len(self._rows) - CHANCES

    def headerData(self, section: int, side: Qt.Orientation, role: int = Role.DisplayRole):  # noqa: N802
        if side == Qt.Orientation.Horizontal:
            if role == Role.ToolTipRole:
                return _TIPS[section]
            return _HEADERS[section] if role == Role.DisplayRole else None
        if self._is_chance(section):
            if role == Role.ToolTipRole:
                return "From level 70 on, one of these eight happens by chance"
            number = section - len(self._rows) + CHANCES + 1
            return f"Over 70, {number}" if role == Role.DisplayRole else None
        return f"Level {self.levels.first + section + 1}" if role == Role.DisplayRole else None

    def data(self, index: Index, role: int = Role.DisplayRole):
        growth, column = self._rows[index.row()], index.column()
        if column >= _FIRST:
            if role == Role.CheckStateRole:
                on = growth.abilities[column - _FIRST]
                return Qt.CheckState.Checked if on else Qt.CheckState.Unchecked
            return None
        if self._is_chance(index.row()) and column != _POINTS:
            return "–" if role == Role.DisplayRole else None
        value = getattr(growth, _KEYS[column])
        if role == Role.EditRole:
            return value
        if role == Role.DisplayRole:
            return f"{value:+d}" if column == _POINTS else f"{value:,}"
        return None

    def flags(self, index: Index) -> Qt.ItemFlag:
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if index.column() >= _FIRST:
            return flags | Qt.ItemFlag.ItemIsUserCheckable
        if self._is_chance(index.row()) and index.column() != _POINTS:
            return Qt.ItemFlag.ItemIsSelectable
        return flags | Qt.ItemFlag.ItemIsEditable

    def setData(self, index: Index, value: object, role: int = Role.EditRole) -> bool:  # noqa: N802
        row, column = index.row(), index.column()
        growth = self._rows[row]
        if role == Role.CheckStateRole:
            abilities = list(growth.abilities)
            abilities[column - _FIRST] = Qt.CheckState(value) == Qt.CheckState.Checked
            new = replace(growth, abilities=tuple(abilities))
        else:
            new = replace(growth, **{_KEYS[column]: int(value)})
        if new == growth:
            return False
        if self._is_chance(row):
            number = row - len(self._rows) + CHANCES
            self.wanted.emit(lambda: self.levels.set_chance(number, new))
        else:
            level = self.levels.first + row
            self.wanted.emit(lambda: self.levels.set(level, new))
        return True


class LevelTable(QWidget):
    wanted = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.model = LevelModel()
        self.model.wanted.connect(self.wanted)
        self.view = QTableView()
        self.view.setModel(self.model)
        tidy_table(self.view, stretch_col=None, row_height=26)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.view.setEditTriggers(QAbstractItemView.EditTrigger.AllEditTriggers)
        side = self.view.verticalHeader()
        side.setVisible(True)
        side.setMinimumWidth(80)
        top = self.view.horizontalHeader()
        top.setMinimumSectionSize(48)
        top.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        top.setStretchLastSection(True)
        self.view.setFixedHeight(_HEIGHT)
        set_margins(QVBoxLayout(self), 0, 0).addWidget(self.view)

    def load(self, levels: Levels) -> None:
        self.model.load(levels)
