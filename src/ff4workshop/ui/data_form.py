"""Shows sections of values as a form. It works for every kind of thing in the data windows."""

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QFormLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.services.data.forms import (
    Entry,
    Section,
)  # fmt: skip
from ff4workshop.ui.behaviour_table import BehaviourTable
from ff4workshop.ui.camera_map import CameraMap, PlaceMap, SpotMap
from ff4workshop.ui.entry_fields import LABELS, add_field, look_of, new_form, show_entry
from ff4workshop.ui.formation_view import FormationView, MonsterView
from ff4workshop.ui.kit import L, M, S, mark, set_margins
from ff4workshop.ui.level_table import LevelTable
from ff4workshop.ui.side_panels import Technical
from ff4workshop.ui.spell_table import SpellTable
from ff4workshop.ui.tile_chooser import TileChooser

_SHAPES = {
    "levels": LevelTable, "spells": SpellTable, "picture": MonsterView,
    "formation": FormationView, "behaviour": BehaviourTable, "camera map": CameraMap,
    "spot": SpotMap,
    "tiles": TileChooser,
}  # fmt: skip


class DataForm(QScrollArea):
    wanted = Signal(object)
    """Something that changes the project, to be run by the window."""
    settled = Signal()
    """The next change is a new step to undo, even if it is to the same value."""

    def __init__(self, labels: int = LABELS) -> None:
        super().__init__(widgetResizable=True)
        self._labels = labels
        self.setFrameShape(self.Shape.NoFrame)
        self._key: object = None
        self._fields: list[QWidget] = []
        self._entries: list[Entry] = []
        self._tables: list[QWidget] = []
        self._heads: list[tuple[QLabel, QLabel]] = []
        """The title and the note of each section."""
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
        for section, (title, note) in zip(sections, self._heads, strict=True):
            title.setText(section.title)
            note.setText(section.note)
            note.setVisible(bool(section.note))
        for entry, field in zip(self._entries, self._fields, strict=True):
            show_entry(field, entry)
        tables = [section.data for section in sections if section.shape in _SHAPES]
        for table, data in zip(self._tables, tables, strict=True):
            table.load(data)
        self.technical.set_rows(tuple(numbers))
        self.technical.setVisible(bool(numbers))

    def field(self, name: str, title: str | None = None) -> QWidget:
        """The field of a value. For tests."""
        return next(
            field for field, entry in zip(self._fields, self._entries, strict=True)
            if entry.name == name and title in (None, field.property("section"))
        )  # fmt: skip

    def table(self, number: int = 0) -> QWidget:
        return self._tables[number]

    def _build(self, sections: list[Section]) -> None:
        self._fields, self._tables, self._heads = [], [], []
        body = QWidget()
        column = set_margins(QVBoxLayout(body), 0, L)
        column.setContentsMargins(0, 0, L, 0)
        for section in sections:
            part = set_margins(QVBoxLayout(), 0, M)
            title = mark(QLabel(), role="heading")
            note = mark(QLabel(wordWrap=True), role="hint")
            note.setTextFormat(Qt.TextFormat.PlainText)
            part.addWidget(title)
            part.addWidget(note)
            self._heads.append((title, note))
            if section.shape in _SHAPES:
                table = _SHAPES[section.shape]()
                table.wanted.connect(self.wanted)
                if isinstance(table, PlaceMap):
                    table.settled.connect(self.settled)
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
        form = new_form()
        for entry in section.entries:
            place = len(self._fields)
            field = add_field(
                form, entry, lambda value, p=place: self._put(p, value), self._labels,
                lambda *_, p=place: self._reset(p), self.wanted.emit,
            )  # fmt: skip
            if isinstance(field, QAbstractSpinBox):
                field.editingFinished.connect(self.settled)
            field.setProperty("section", section.title)
            self._fields.append(field)
        return form

    def _put(self, place: int, value: Any) -> None:
        entry = self._entries[place]
        if value is not None and value != entry.get():
            self.wanted.emit(lambda: entry.set(value))

    def _reset(self, place: int) -> None:
        self.settled.emit()
        self._put(place, self._entries[place].original)
        self.settled.emit()


def _look_of(section: Section) -> tuple:
    entries = tuple(map(look_of, section.entries))
    return section.shape, entries
