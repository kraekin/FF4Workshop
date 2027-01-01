"""Input fields for the values of a page, and small forms made of them."""

from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.model.cutscene import SCREENS
from ff4workshop.services.data.forms import (
    CHECK,
    CHOICE,
    FLAGS,
    NUMBER,
    PRICE,
    TEXT,
    TIME,
    Entry,
)
from ff4workshop.ui.fields import GpSpin, SearchCombo, narrow_combo
from ff4workshop.ui.kit import XL, L, M, S, set_margins
from ff4workshop.ui.listening import ListenButton, beside
from ff4workshop.ui.own_button import OwnButton

_SHORT = 12
"""Longer lists can be searched by typing."""
_WIDE, _NARROW = 340, 130
LABELS = 170
"""Every section starts its fields at the same place."""
_COLUMNS = 3


def look_of(entry: Entry) -> tuple:
    """What has to be the same for a field to stay when another value is shown."""
    boxes = entry.choices if entry.shape == FLAGS else ()
    buttons = entry.listen is not None, entry.original is not None
    own = entry.own and entry.own.what
    return entry.name, entry.shape, entry.least, entry.most, boxes, buttons, own


def new_form() -> QFormLayout:
    form = set_margins(QFormLayout(), 0, M)
    form.setHorizontalSpacing(XL)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    return form


def add_field(
    form: QFormLayout, entry: Entry, put: Callable[[Any], None], labels: int = LABELS,
    reset: Callable[[], None] = lambda: None,
    work: Callable[[Callable[[], int]], None] = lambda do: None,
) -> QWidget:  # fmt: skip
    """Put changes the value, and work does something else that changes the project."""
    field = _field(entry, put)
    field.setToolTip(entry.tip)
    shown = field
    if entry.listen:
        field.listen = button = ListenButton(lambda: field.entry.listen(field.currentData()))
        shown = beside(field, button)
        shown.setMaximumWidth(_WIDE)
    if entry.original is not None:
        field.reset = _reset_button(reset)
        shown = beside(field, field.reset)
        shown.layout().addStretch(1)
    form.addRow(_label(None if entry.shape == CHECK else entry, labels), shown)
    if entry.own:
        field.own = OwnButton(entry.own.what, work)
        field.own.setAutoDefault(False)
        form.addRow("", field.own)
    return field


def _reset_button(reset: Callable[[], None]) -> QPushButton:
    """It is only there while the value is changed, but always keeps its room."""
    button = QPushButton("Reset", autoDefault=False)
    room = button.sizePolicy()
    room.setRetainSizeWhenHidden(True)
    button.setSizePolicy(room)
    button.hide()
    button.clicked.connect(reset)
    return button


def _in_words(entry: Entry, value: Any) -> str:
    if entry.shape == CHOICE:
        return dict(entry.choices).get(value, str(value))
    if entry.shape == CHECK:
        return "on" if value else "off"
    return f"{value / SCREENS:.2f} s" if entry.shape == TIME else f"{value}{entry.suffix}"


class EntryForm(QWidget):
    """The values of one line in a list, below that list."""

    wanted = Signal(object)

    def __init__(self, labels: int = LABELS) -> None:
        super().__init__()
        self._labels = labels
        self._look: tuple | None = None
        self._entries: list[Entry] = []
        self.fields: list[QWidget] = []
        self._column = set_margins(QVBoxLayout(self), 0, 0)
        self._body = QWidget()
        self._column.addWidget(self._body)

    def show_entries(self, entries: Sequence[Entry]) -> None:
        self._entries = list(entries)
        self.setVisible(bool(entries))
        look = tuple(map(look_of, entries))
        if look != self._look:
            self._look = look
            self._build()
        for entry, field in zip(self._entries, self.fields, strict=True):
            show_entry(field, entry)

    def field(self, name: str) -> QWidget:
        """The field of a value. For tests."""
        names = [entry.name for entry in self._entries]
        return self.fields[names.index(name)]

    def _build(self) -> None:
        body, form = QWidget(), new_form()
        body.setLayout(form)
        self.fields = [
            add_field(form, entry, lambda value, p=place: self._put(p, value), self._labels)
            for place, entry in enumerate(self._entries)
        ]
        self._column.replaceWidget(self._body, body)
        # The old fields may still be handling the change that led here.
        self._body.hide()
        self._body.deleteLater()
        self._body = body

    def _put(self, place: int, value: Any) -> None:
        if place >= len(self._entries):
            return
        entry = self._entries[place]
        if value is not None and value != entry.get():
            self.wanted.emit(lambda: entry.set(value))


def _label(entry: Entry | None, width: int) -> QLabel:
    label = QLabel(entry.name if entry else "")
    label.setMinimumWidth(width)
    if entry and entry.shape == FLAGS:
        label.setAlignment(Qt.AlignmentFlag.AlignTop)
    return label


def _field(entry: Entry, put: Callable[[Any], None]) -> QWidget:
    if entry.shape in (NUMBER, PRICE):
        spin = QSpinBox(keyboardTracking=False) if entry.shape == NUMBER else GpSpin()
        if entry.shape == NUMBER:
            spin.setRange(entry.least, entry.most)
            spin.setSuffix(entry.suffix)
            spin.setSingleStep(entry.step)
        spin.setMaximumWidth(_NARROW)
        spin.valueChanged.connect(put)
        return spin
    if entry.shape == TIME:
        time = QDoubleSpinBox(decimals=2, keyboardTracking=False)
        time.setRange(entry.least / SCREENS, entry.most / SCREENS)
        time.setSingleStep(0.1)
        time.setSuffix(" s")
        time.setMaximumWidth(_NARROW)
        time.valueChanged.connect(lambda value: put(round(value * SCREENS)))
        return time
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


def show_entry(field: QWidget, entry: Entry) -> None:
    value = entry.get()
    field.entry = entry
    if entry.own:
        field.own.load(entry.own.maps, value, entry.own.user, entry.own.user)
    if entry.original is not None:
        field.reset.setVisible(value != entry.original)
        words = _in_words(entry, entry.original)
        field.reset.setToolTip(f"Go back to the value of the original game: {words}")
    if isinstance(field, FlagGrid):
        field.show_value(value)
        return
    with QSignalBlocker(field):
        if isinstance(field, QSpinBox):
            field.setValue(value)
        elif isinstance(field, QDoubleSpinBox):
            field.setValue(value / SCREENS)
        elif isinstance(field, QCheckBox):
            field.setChecked(bool(value))
        elif isinstance(field, QLineEdit):
            if field.text() != value:
                field.setText(value)
            field.setModified(False)
        elif isinstance(field, SearchCombo):
            values, names = zip(*entry.choices, strict=True)
            field.set_names(list(names), list(values))
            field.show_value(value)
        else:
            shown = [(field.itemData(i), field.itemText(i)) for i in range(field.count())]
            if shown != list(entry.choices):
                field.clear()
                for number, name in entry.choices:
                    field.addItem(name, number)
            field.setCurrentIndex(field.findData(value))
