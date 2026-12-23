"""The spells of a list, with the level each is learned at."""

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QHBoxLayout,
    QListWidget,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.services.data.magic import SpellList
from ff4workshop.ui.fields import SearchCombo
from ff4workshop.ui.kit import L, M, set_margins

_HEIGHT = 230


class SpellTable(QWidget):
    wanted = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self._list: SpellList | None = None
        self._rows: list[tuple[int, int]] = []
        self.spells = QListWidget(uniformItemSizes=True)
        self.spells.setFixedHeight(_HEIGHT)
        self.level = QSpinBox(minimum=0, maximum=99, keyboardTracking=False)
        self.level.setSpecialValueText("From the start")
        self.level.setMaximumWidth(130)
        self.spell = SearchCombo()
        self.add = QPushButton("Add a spell", autoDefault=False)
        self.remove = QPushButton("Remove", autoDefault=False)
        side = set_margins(QVBoxLayout(), 0, L)
        form = set_margins(QFormLayout(), 0, M)
        form.setHorizontalSpacing(L)
        form.addRow("Level", self.level)
        form.addRow("Spell", self.spell)
        side.addLayout(form)
        buttons = set_margins(QHBoxLayout(), 0, M)
        buttons.addWidget(self.add)
        buttons.addWidget(self.remove)
        buttons.addStretch(1)
        side.addLayout(buttons)
        side.addStretch(1)
        row = set_margins(QHBoxLayout(self), 0, L)
        row.addWidget(self.spells, 1)
        row.addLayout(side, 1)
        self.spells.currentRowChanged.connect(self._show)
        self.level.valueChanged.connect(self._change)
        self.spell.activated.connect(self._change)
        self.add.clicked.connect(self._add)
        self.remove.clicked.connect(self._remove)

    def load(self, spells: SpellList) -> None:
        """Keep the chosen spell, even if it has moved to another place."""
        at = self.spells.currentRow()
        chosen = self._rows[at][1] if 0 <= at < len(self._rows) else None
        self._list, self._rows = spells, spells.rows()
        choices = spells.choices()
        known = {spell for _, spell in self._rows}
        choices += [(spell, spells.name(spell)) for spell in known - {i for i, _ in choices}]
        self.spell.set_names([name for _, name in choices], [spell for spell, _ in choices])
        with QSignalBlocker(self.spells):
            self.spells.clear()
            for level, spell in self._rows:
                when = f"Level {level}" if level else "From the start"
                self.spells.addItem(f"{when}: {spells.name(spell)}")
            places = [i for i, (_, spell) in enumerate(self._rows) if spell == chosen]
            nearest = min(max(at, 0), len(self._rows) - 1)
            self.spells.setCurrentRow(places[0] if places else nearest)
        self._show()

    def _show(self) -> None:
        at = self.spells.currentRow()
        there = 0 <= at < len(self._rows)
        for widget in (self.level, self.spell, self.remove):
            widget.setEnabled(there)
        known = {spell for _, spell in self._rows}
        new = any(spell not in known for spell, _ in self._list.choices())
        self.add.setEnabled(new)
        self.add.setToolTip("" if new else "Every spell of this kind is in the list")
        if there:
            with QSignalBlocker(self.level):
                self.level.setValue(self._rows[at][0])
            self.spell.show_value(self._rows[at][1])

    def _change(self) -> None:
        at, spell = self.spells.currentRow(), self.spell.currentData()
        new = (self.level.value(), spell)
        if at >= 0 and spell is not None and new != self._rows[at]:
            spells = self._list
            self.wanted.emit(lambda: spells.change(at, *new))
            self._choose(spell)

    def _add(self) -> None:
        """Add the first spell that is not known, to be changed to the right one."""
        at, spells = self.spells.currentRow(), self._list
        level = self._rows[at][0] if at >= 0 else 0
        known = {spell for _, spell in self._rows}
        spell = next(spell for spell, _ in spells.choices() if spell not in known)
        self.wanted.emit(lambda: spells.add(level, spell))
        self._choose(spell)
        self.spells.setFocus(Qt.FocusReason.OtherFocusReason)

    def _choose(self, spell: int) -> None:
        for place, (_, known) in enumerate(self._rows):
            if known == spell:
                self.spells.setCurrentRow(place)

    def _remove(self) -> None:
        at, spells = self.spells.currentRow(), self._list
        self.wanted.emit(lambda: spells.remove(at))
