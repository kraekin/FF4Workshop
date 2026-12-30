"""Editing one step of an event. The fields come from what kind of step it is."""

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.model.data_refs import (
    BATTLE,
    CUTSCENE,
    ITEM,
    MEMBER,
    SHOP,
    SONG,
    SOUND,
    SPELL,
    DataRef,
)
from ff4workshop.model.maps import HALF, is_high
from ff4workshop.model.scripts import Spot
from ff4workshop.model.texts import TextRef
from ff4workshop.services.cutscenes.names import is_there
from ff4workshop.services.extra_fields import with_fitting_colours
from ff4workshop.services.sound.player import Piece
from ff4workshop.services.step_editing import MOST_TIMES, has_otherwise, times_of
from ff4workshop.services.step_fields import (
    MAP_LINE,
    Amount,
    Context,
    Field,
    Marks,
    Pick,
    Place,
    Tile,
    place_of,
)
from ff4workshop.services.step_flow import event_of
from ff4workshop.services.step_kinds import kind_of
from ff4workshop.services.texts import Texts
from ff4workshop.ui.event_tools import EventTools
from ff4workshop.ui.fields import SearchCombo, narrow_combo
from ff4workshop.ui.kit import L, M, mark, set_margins
from ff4workshop.ui.listening import ListenButton, beside
from ff4workshop.ui.side_panels import Technical

_DATA_OF = {
    "item": ("item", ITEM, 1, 0),
    "itemSelect": ("item", ITEM, 1, 0),
    "shop": ("shop", SHOP, 1, 0),
    "spell": ("spell", SPELL, 2, 0),
    "characterParty": ("character", MEMBER, 1, 1),
    "battle": ("battle", BATTLE, 1, 0),
    "song": ("song", SONG, 1, 0),
    "soundEffect": ("sound", SOUND, 1, 0),
    "cinematic": ("cutscene", CUTSCENE, 1, 0),
}
"""What a kind of step is about: its byte, and the first number of the list."""
_SHORT = 12
"""Longer lists can be searched by typing."""


class StepForm(QWidget):
    def __init__(self, tools: EventTools) -> None:
        super().__init__()
        self._tools = tools
        self._key: object = None
        self._data = b""
        self._context: Context | None = None
        self._fields: list[tuple[Field, QWidget]] = []
        self.name = mark(QLabel(wordWrap=True), role="heading")
        self.name.setTextFormat(Qt.TextFormat.PlainText)
        self.problem = mark(QLabel(wordWrap=True), role="error")
        self.note = mark(QLabel(wordWrap=True), role="hint")
        for label in (self.problem, self.note):
            label.setTextFormat(Qt.TextFormat.PlainText)
        self._body = QWidget()
        self.times = QSpinBox(minimum=1, maximum=MOST_TIMES, keyboardTracking=False)
        self.times.valueChanged.connect(tools.set_times)
        self._times_label = QLabel("Times")
        self._times = QWidget()
        row = set_margins(QHBoxLayout(self._times), 0, L)
        row.addWidget(self._times_label)
        row.addWidget(self.times)
        row.addStretch(1)
        self.edit = QPushButton("Edit text...")
        self.edit.clicked.connect(self._edit_text)
        self.new_line = QPushButton("New line")
        self.new_line.setToolTip("Write a new line for this map, and say it here")
        self.new_line.clicked.connect(self._new_line)
        self._says: TextRef | None = None
        self.show_data = QPushButton()
        self.show_data.clicked.connect(lambda: tools.data_wanted.emit(self._about))
        self._about: DataRef | None = None
        self._texts = QWidget()
        row = set_margins(QHBoxLayout(self._texts), 0, M)
        row.addWidget(self.edit)
        row.addWidget(self.new_line)
        row.addStretch(1)
        self.otherwise = QCheckBox("Other steps if it is not true")
        self.otherwise.setToolTip('Adds or deletes the part of the "if" called Otherwise')
        self.otherwise.clicked.connect(tools.set_otherwise)
        self.open_event = QPushButton("Open this event")
        self.open_event.clicked.connect(lambda: tools.event_wanted.emit(event_of(self._data)))
        self.new_event = QPushButton("New event")
        self.new_event.setToolTip("Make an empty event, and run it here")
        self.new_event.clicked.connect(tools.run_new_event)
        self._events = QWidget()
        row = set_margins(QHBoxLayout(self._events), 0, M)
        row.addWidget(self.open_event)
        row.addWidget(self.new_event)
        row.addStretch(1)
        self.technical = Technical()
        layout = set_margins(QVBoxLayout(self), L, L)
        for widget in (self.name, self.problem, self._body, self.otherwise, self._events,
                       self._texts, self._times, self.note,
                       self.technical):  # fmt: skip
            layout.addWidget(widget)
        layout.insertWidget(layout.indexOf(self._texts), self.show_data)
        layout.setAlignment(self.show_data, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch(1)

    # Showing

    def load(self, spots: tuple[Spot, ...], problem: str, says: TextRef | None) -> None:
        """Show a step, or say what can be done with several."""
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        script = self._tools.steps
        single = len(spots) == 1
        block = script.block(spots[0]) if single else None
        group = single and len(spots[0]) == 2 and len(block.commands) > 1
        if not single or group:
            self._load_several(len(spots), len(block.commands) if group else 0)
            return
        command = script.command(spots[0])
        kind = kind_of(command)
        self._data, self._says = command.data, says
        self._context = self._tools.context(spots[0])
        self.name.setText(kind.name)
        fields = kind.fields_for(command.data)
        self._build((kind.id, tuple(field.label for field in fields)), fields)
        for field, widget in self._fields:
            self._show_field(field, widget)
        self._body.setVisible(bool(fields))
        talks = kind.id in ("say", "dialogYesNo")
        self._texts.setVisible(talks)
        self.edit.setEnabled(says is not None)
        self.edit.setToolTip(
            "Change this text in the text window" if says else "This text does not exist"
        )
        self.new_line.setVisible(kind.id == "say" and command.data[0] == MAP_LINE)
        self._show_link(kind.id)
        self.otherwise.setVisible(kind.id == "if")
        if kind.id == "if":
            self.otherwise.setChecked(has_otherwise(script, spots[0]))
        self._events.setVisible(kind.id == "runEvent")
        if kind.id == "runEvent":
            self.open_event.setEnabled(bool(event_of(command.data)))
        self._show_times(kind.repeats and len(spots[0]) == 2)
        note = kind.note
        if self._context.map != self._tools.number:
            here = self._context.map
            place = (
                "a place that depends on where the party was"
                if here is None
                else (self._context.maps.name(here))
            )
            note = f"Happens in {place}.\n\n{note}".strip()
        self.note.setText(note)
        self.note.setVisible(bool(note))
        self._show_bytes(command.data)

    def _load_several(self, count: int, together: int) -> None:
        self._data, self._says = b"", None
        self._build(None, ())
        self._body.hide()
        for widget in (self._texts, self.show_data, self.otherwise, self._events):
            widget.hide()
        self._show_times(bool(together))
        if together:
            self.name.setText("At the same time")
            self.note.setText(
                f"These {together} movements happen together. Choose one below it to change it. "
                "A movement that you add after one of them joins them."
            )
            self._show_bytes(self._tools.steps.block(self._tools.real_spots[0]).data)
        else:
            self.name.setText(f"{count} steps")
            joined = "Movements below each other can also happen at the same time. See More."
            self.note.setText(f"Move, copy or delete them together. {joined}")
            self.technical.hide()
        self.note.show()

    def _show_link(self, kind: str) -> None:
        """A button that shows what the step is about in its own window."""
        found = _DATA_OF.get(kind)
        self.show_data.setVisible(found is not None)
        if found:
            name, what, at, less = found
            here = self._context.map
            if kind == "battle" and here is not None and is_high(here):
                less -= HALF
            self._about = DataRef(what, self._data[at] - less)
            self.show_data.setText(f"Open the {name}")
            why_not = self._why_no_cutscene() if kind == "cinematic" else ""
            self.show_data.setEnabled(self._about.index >= 0 and not why_not)
            self.show_data.setToolTip(why_not)

    def _why_no_cutscene(self) -> str:
        session = self._context.maps.session
        return "" if is_there(session, self._about.index) else "This cutscene does not exist"

    def _show_bytes(self, data: bytes) -> None:
        self.technical.show()
        self.technical.set_rows((("Bytes", data.hex(" ").upper()),))

    def _show_times(self, on: bool) -> None:
        self._times.setVisible(on)
        if on:
            with QSignalBlocker(self.times):
                self.times.setValue(times_of(self._tools.steps, self._tools.real_spots[0]))

    # Fields

    def _build(self, key: object, fields: tuple[Field, ...]) -> None:
        """Make the fields, unless the last step had the same ones. So they keep the focus."""
        if key == self._key and key is not None:
            self._fields = [
                (field, widget) for field, (_, widget) in zip(fields, self._fields, strict=True)
            ]
            return
        self._key = key
        new = QWidget()
        form = set_margins(QFormLayout(new), 0, M)
        form.setHorizontalSpacing(L)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self._fields = []
        for place, field in enumerate(fields):
            widget = self._widget(place, field)
            widget.setToolTip(field.tip)
            listens = isinstance(field, Pick) and field.listen
            shown = beside(widget, widget.listen) if listens else widget
            form.addRow(field.label, shown)
            self._fields.append((field, widget))
        self.layout().replaceWidget(self._body, new)
        self._body.hide()
        self._body.deleteLater()
        self._body = new

    def _widget(self, place: int, field: Field) -> QWidget:
        if isinstance(field, Pick):
            long = len(field.names(self._context, self._data)[0]) > _SHORT
            combo = SearchCombo() if long else narrow_combo()
            combo.activated.connect(lambda: self._put(place, combo.currentData()))
            if field.listen:
                combo.listen = ListenButton(lambda: self._heard(field, combo.currentData()))
            return combo
        if isinstance(field, Amount):
            whole = float(field.scale).is_integer()
            spin = QSpinBox() if whole else QDoubleSpinBox(decimals=2)
            spin.setKeyboardTracking(False)
            step = int(field.scale) if whole else field.scale
            spin.setRange(field.least * step, field.most * step)
            spin.setSingleStep(step)
            spin.setSuffix(field.suffix)
            if whole:
                spin.setGroupSeparatorShown(True)

            def put(value: float) -> None:
                # Not every amount is possible. The field shows the nearest one then.
                amount = round(value / field.scale)
                with QSignalBlocker(spin):
                    spin.setValue(amount * step)
                self._put(place, amount)

            spin.valueChanged.connect(put)
            return spin
        if isinstance(field, Marks):
            return self._marks(place, field)
        button = QPushButton("Choose...", autoDefault=False)
        button.setSizePolicy(narrow_combo().sizePolicy())
        choose = self._choose_tile if isinstance(field, Tile) else self._tools.choose_place
        button.clicked.connect(lambda: choose(place) if isinstance(field, Tile) else choose())
        return button

    def _choose_tile(self, place: int) -> None:
        chosen = self._tools.choose_tile(self._fields[place][0].get(self._data))
        if chosen is not None:
            self._put(place, chosen)

    def _heard(self, field: Pick, value: int) -> Piece:
        return field.listen(self._context.maps.session, value)

    def _marks(self, place: int, field: Marks) -> QWidget:
        holder = QWidget()
        layout = set_margins(QVBoxLayout(holder), 0, M)
        for name, bit in field.names(self._context):
            box = QCheckBox(name)
            box.setProperty("bit", bit)
            box.clicked.connect(lambda: self._put(place, _marked(holder)))
            layout.addWidget(box)
        return holder

    def _show_field(self, field: Field, widget: QWidget) -> None:
        value = field.get(self._data)
        if isinstance(field, Pick):
            names, values = field.names(self._context, self._data)
            if value not in values:
                names, values = [f"Unknown ({value})", *names], [value, *values]
            if isinstance(widget, SearchCombo):
                widget.set_names(names, values)
                widget.show_value(value)
            else:
                _fill(widget, names, values, value)
        elif isinstance(field, Amount):
            with QSignalBlocker(widget):
                step = int(field.scale) if isinstance(widget, QSpinBox) else field.scale
                widget.setMaximum(max(field.most, value) * step)
                widget.setValue(value * step)
        elif isinstance(field, Marks):
            for box in widget.findChildren(QCheckBox):
                box.setChecked(bool(value & box.property("bit")))
        elif isinstance(field, Tile):
            widget.setText(f"{value[0]}, {value[1]}")
            widget.setToolTip("Click to choose another place")
        elif isinstance(field, Place):
            place = place_of(self._data)
            maps = self._context.maps
            name = maps.name(place[0]) if place and maps.exists(place[0]) else "Unknown place"
            text = f"{name} at {place[1]}, {place[2]}" if place else name
            widget.setText(widget.fontMetrics().elidedText(
                text, Qt.TextElideMode.ElideRight, 190
            ))  # fmt: skip
            widget.setToolTip(f"{text}. Click to choose another place")

    def _put(self, place: int, value: object) -> None:
        field = self._fields[place][0]
        if value is not None and value != field.get(self._data):
            data = field.put(self._data, value)
            looks = kind_of(self._tools.editor.command(data)).id == "look"
            if looks and data[3] != self._data[3]:
                data = with_fitting_colours(self._context, data)
            self._tools.change(data)

    # Texts

    def _edit_text(self) -> None:
        self._tools.text_wanted.emit(self._says)

    def _new_line(self) -> None:
        self._tools.say_new_line(Texts(self._context.maps), self._context.room)


def _fill(combo: QComboBox, names: list[str], values: list[int], value: int) -> None:
    with QSignalBlocker(combo):
        combo.clear()
        for name, each in zip(names, values, strict=True):
            combo.addItem(name, each)
        combo.setCurrentIndex(combo.findData(value))


def _marked(holder: QWidget) -> int:
    return sum(box.property("bit") for box in holder.findChildren(QCheckBox) if box.isChecked())
