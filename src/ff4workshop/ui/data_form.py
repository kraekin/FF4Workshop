"""Shows sections of values as a form. It works for every kind of thing in the data windows."""

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QGridLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.services.data.forms import (
    CHECK,
    CHOICE,
    FLAGS,
    NUMBER,
    PRICE,
    TEXT,
    Entry,
    Section,
)  # fmt: skip
from ff4workshop.ui.fields import GpSpin, SearchCombo, narrow_combo
from ff4workshop.ui.kit import XL, L, M, S, mark, set_margins
from ff4workshop.ui.level_table import LevelTable
from ff4workshop.ui.side_panels import Technical
from ff4workshop.ui.spell_table import SpellTable

_SHORT = 12
"""Longer lists can be searched by typing."""
_WIDE, _NARROW = 340, 130
_LABELS = 170
"""Every section starts its fields at the same place."""
_COLUMNS = 3
_SHAPES = {"levels": LevelTable, "spells": SpellTable}


class DataForm(QScrollArea):
    wanted = Signal(object)
    """Something that changes the project, to be run by the window."""

    def __init__(self) -> None:
        super().__init__(widgetResizable=True)
        self.setFrameShape(self.Shape.NoFrame)
        self._key: object = None
        self._fields: list[QWidget] = []
        self._entries: list[Entry] = []
        self._tables: list[QWidget] = []
        self.technical = Technical()

    def show_sections(self, ref: object, sections: list[Section], numbers: list) -> None:
        """Show the values. Fields that are there already stay, and so do focus and place."""
        key = ref, tuple(map(_look_of, sections))
        self._entries = [entry for section in sections for entry in section.entries]
        if key != self._key:
            same = self._key is not None and self._key[0] == ref
            place = self.verticalScrollBar().value() if same else 0
            self._key = key
            self._build(sections)
            self.verticalScrollBar().setValue(place)
        for entry, field in zip(self._entries, self._fields, strict=True):
            _show(field, entry)
        tables = [section.data for section in sections if section.shape in _SHAPES]
        for table, data in zip(self._tables, tables, strict=True):
            table.load(data)
        self.technical.set_rows(tuple(numbers))

    def field(self, name: str, title: str | None = None) -> QWidget:
        """The field of a value. For tests."""
        return next(
            field for field, entry in zip(self._fields, self._entries, strict=True)
            if entry.name == name and title in (None, field.property("section"))
        )  # fmt: skip

    def table(self, number: int = 0) -> QWidget:
        return self._tables[number]

    def _build(self, sections: list[Section]) -> None:
        self._fields, self._tables = [], []
        body = QWidget()
        column = set_margins(QVBoxLayout(body), 0, L)
        column.setContentsMargins(0, 0, L, 0)
        for section in sections:
            part = set_margins(QVBoxLayout(), 0, M)
            part.addWidget(mark(QLabel(section.title), role="heading"))
            if section.note:
                note = mark(QLabel(section.note, wordWrap=True), role="hint")
                note.setTextFormat(Qt.TextFormat.PlainText)
                part.addWidget(note)
            if section.shape in _SHAPES:
                table = _SHAPES[section.shape]()
                table.wanted.connect(self.wanted)
                self._tables.append(table)
                part.addWidget(table)
            if section.entries:
                part.addLayout(self._form(section))
            column.addLayout(part)
            column.addSpacing(S)
        self.technical = Technical()
        column.addWidget(self.technical)
        column.addStretch(1)
        self.setWidget(body)

    def _form(self, section: Section) -> QFormLayout:
        form = set_margins(QFormLayout(), 0, M)
        form.setHorizontalSpacing(XL)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        for entry in section.entries:
            place = len(self._fields)
            field = _field(entry, lambda value, p=place: self._put(p, value))
            field.setToolTip(entry.tip)
            field.setProperty("section", section.title)
            self._fields.append(field)
            if entry.shape == CHECK:
                form.addRow(_label(None), field)
            else:
                form.addRow(_label(entry), field)
        return form

    def _put(self, place: int, value: Any) -> None:
        entry = self._entries[place]
        if value is not None and value != entry.get():
            self.wanted.emit(lambda: entry.set(value))


def _look_of(section: Section) -> tuple:
    entries = tuple((entry.name, entry.shape, entry.least, entry.most) for entry in section.entries)
    return section.title, section.note, section.shape, entries


def _label(entry: Entry | None) -> QLabel:
    label = QLabel(entry.name if entry else "")
    label.setMinimumWidth(_LABELS)
    if entry and entry.shape == FLAGS:
        label.setAlignment(Qt.AlignmentFlag.AlignTop)
    return label


def _field(entry: Entry, put: Callable[[Any], None]) -> QWidget:
    if entry.shape in (NUMBER, PRICE):
        spin = QSpinBox(keyboardTracking=False) if entry.shape == NUMBER else GpSpin()
        if entry.shape == NUMBER:
            spin.setRange(entry.least, entry.most)
            spin.setSuffix(entry.suffix)
        spin.setMaximumWidth(_NARROW)
        spin.valueChanged.connect(put)
        return spin
    if entry.shape == CHOICE:
        combo = SearchCombo() if len(entry.choices) > _SHORT else narrow_combo()
        combo.setMaximumWidth(_WIDE)
        combo.activated.connect(lambda: put(combo.currentData()))
        return combo
    if entry.shape == CHECK:
        box = QCheckBox(entry.name)
        box.clicked.connect(lambda on: put(int(on)))
        return box
    if entry.shape == TEXT:
        line = QLineEdit()
        line.setMaximumWidth(_WIDE)
        line.editingFinished.connect(lambda: put(line.text()))
        return line
    return FlagGrid(entry, put)


class FlagGrid(QWidget):
    """Check boxes for values that can be combined."""

    def __init__(self, entry: Entry, put: Callable[[Any], None]) -> None:
        super().__init__()
        grid = set_margins(QGridLayout(self), 0, M)
        grid.setVerticalSpacing(S)
        grid.setHorizontalSpacing(L)
        self.boxes: dict[int, QCheckBox] = {}
        for place, (bit, name) in enumerate(entry.choices):
            box = self.boxes[bit] = QCheckBox(name)
            box.clicked.connect(lambda: put(self.value))
            grid.addWidget(box, place // _COLUMNS, place % _COLUMNS)
        for column in range(_COLUMNS):
            grid.setColumnStretch(column, 1)

    @property
    def value(self) -> int:
        return sum(bit for bit, box in self.boxes.items() if box.isChecked())

    def show_value(self, value: int) -> None:
        for bit, box in self.boxes.items():
            box.setChecked(bool(value & bit))


def _show(field: QWidget, entry: Entry) -> None:
    value = entry.get()
    if isinstance(field, FlagGrid):
        field.show_value(value)
        return
    with QSignalBlocker(field):
        if isinstance(field, QSpinBox):
            field.setValue(value)
        elif isinstance(field, QCheckBox):
            field.setChecked(bool(value))
        elif isinstance(field, QLineEdit):
            if field.text() != value:
                field.setText(value)
        elif isinstance(field, SearchCombo):
            values, names = zip(*entry.choices, strict=True)
            field.set_names(list(names), list(values))
            field.show_value(value)
        else:
            if [field.itemText(i) for i in range(field.count())] != [n for _, n in entry.choices]:
                field.clear()
                for number, name in entry.choices:
                    field.addItem(name, number)
            field.setCurrentIndex(field.findData(value))
