"""Editing what decides which event runs: the event itself, and the switches it depends on."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.model.maps import GameTrigger, Npc, Source
from ff4workshop.model.scripts import LAST_SWITCH, NOTHING
from ff4workshop.services.game_triggers import GAME_TRIGGERS
from ff4workshop.services.use import Use
from ff4workshop.ui.event_tools import EventTools
from ff4workshop.ui.fields import SearchCombo, narrow_combo
from ff4workshop.ui.kit import L, M, S, mark, set_margins
from ff4workshop.ui.side_panels import Technical

_SHOWN = 3
_MOST_NEW = 8
"""More conditions than this are never needed, and the form would get very long."""


class ConditionRow(QWidget):
    """One switch that must be on or off."""

    def __init__(self, form: "ClauseForm", place: int) -> None:
        super().__init__()
        self.switch, self.state = SearchCombo(), narrow_combo()
        self.state.addItem("is on", True)
        self.state.addItem("is off", False)
        self.remove = QPushButton("Remove", autoDefault=False)
        self.switch.activated.connect(lambda: form.change_condition(place))
        self.state.activated.connect(lambda: form.change_condition(place))
        self.remove.clicked.connect(lambda: form.remove_condition(place))
        layout = set_margins(QVBoxLayout(self), 0, S)
        layout.addWidget(self.switch)
        row = set_margins(QHBoxLayout(), 0, M)
        row.addWidget(self.state, 1)
        row.addWidget(self.remove)
        layout.addLayout(row)

    def load(self, names: list[str], switch: int, on: bool) -> None:
        self.switch.set_names(names)
        self.switch.show_value(switch)
        self.state.setCurrentIndex(self.state.findData(on))

    @property
    def value(self) -> tuple[int, bool]:
        return self.switch.currentData(), self.state.currentData()


class ClauseForm(QWidget):
    def __init__(self, tools: EventTools) -> None:
        super().__init__()
        self._tools = tools
        self.name = mark(QLabel(wordWrap=True), role="heading")
        self.name.setTextFormat(Qt.TextFormat.PlainText)
        self.runs = SearchCombo()
        self.runs.activated.connect(self._change_event)
        self.new = QPushButton("New")
        self.new.setToolTip("Make an empty event, and run it here")
        self.new.clicked.connect(lambda: tools.new_event())
        self.copy = QPushButton("Copy")
        self.copy.clicked.connect(lambda: tools.new_event(copy=True))
        self.rename = QPushButton("Rename...")
        self.rename.clicked.connect(lambda: tools.rename())
        self._runs = QWidget()
        form = set_margins(QFormLayout(self._runs), 0, M)
        form.setHorizontalSpacing(L)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.addRow("Runs", self.runs)
        buttons = set_margins(QHBoxLayout(), 0, M)
        for button in (self.new, self.copy, self.rename):
            buttons.addWidget(button)
        buttons.addStretch(1)
        self.when = QLabel(wordWrap=True)
        self._conditions = QWidget()
        set_margins(QVBoxLayout(self._conditions), 0, L)
        self.rows: list[ConditionRow] = []
        self.add = QPushButton("Add condition")
        self.add.clicked.connect(self._add_condition)
        self.add_case = QPushButton("Add case")
        self.add_case.setToolTip(
            "Let something else happen while a switch is on. The first case that fits is the one "
            "that runs"
        )
        self.add_case.clicked.connect(lambda: tools.add_case())
        self._more = QWidget()
        more = set_margins(QHBoxLayout(self._more), 0, M)
        more.addWidget(self.add)
        more.addWidget(self.add_case)
        more.addStretch(1)
        self._lines = QWidget()
        self._lines_form = set_margins(QFormLayout(self._lines), 0, M)
        self._lines_form.setHorizontalSpacing(L)
        self.lines: list[SearchCombo] = []
        self.uses = mark(QLabel(wordWrap=True), role="hint")
        self.uses.setTextFormat(Qt.TextFormat.PlainText)
        self.technical = Technical()
        layout = set_margins(QVBoxLayout(self), L, L)
        layout.addWidget(self.name)
        layout.addWidget(self._runs)
        layout.addLayout(buttons)
        for widget in (self.when, self._conditions, self._more, self._lines, self.uses,
                       self.technical):  # fmt: skip
            layout.addWidget(widget)
        layout.addStretch(1)

    # Showing

    def load(self) -> None:
        tools = self._tools
        clause, item, events = tools.current, tools.source, tools.editor.events
        self.name.setText(clause.event_name)
        names, values = events.all_choices(tools.number)
        if clause.event not in values:
            names, values = [clause.event_name, *names], [clause.event, *values]
        self.runs.set_names(names, values)
        self.runs.show_value(clause.event)
        some = clause.event != NOTHING
        for widget in (self._runs, self.new, self.copy, self._more):
            widget.setVisible(item is not None)
        self.copy.setEnabled(some)
        self.copy.setToolTip(
            "Make a copy of this event, and run that here instead" if some
            else "There is no event to copy"
        )  # fmt: skip
        self.rename.setEnabled(some)
        self.rename.setToolTip("" if some else "There is no event to rename")
        self._load_conditions(clause.conditions, item is not None)
        self._load_lines(item)
        self._load_uses(clause.event, item)
        self.technical.set_rows((("Event", f"{clause.event} (${clause.event:02X})"),))

    def _load_conditions(self, conditions: tuple[tuple[int, bool], ...], editable: bool) -> None:
        only = len(self._tools.script.clauses) == 1
        if not editable:
            text = "The game runs this event by itself."
        elif isinstance(self._tools.source, GameTrigger) and conditions:
            text = f"{_when(self._tools.source)}, but only when" + (
                "" if len(conditions) == 1 else " all of these fit"
            )
        elif isinstance(self._tools.source, GameTrigger) and only:
            text = f"{_when(self._tools.source)}."
        elif conditions:
            text = "Runs only when" if len(conditions) == 1 else "Runs only when all of these fit"
        elif only:
            text = "Runs every time."
        else:
            text = "Runs when none of the cases above fits."
        self.when.setText(text)
        while len(self.rows) > len(conditions):
            row = self.rows.pop()
            row.hide()
            row.deleteLater()
        while len(self.rows) < len(conditions):
            row = ConditionRow(self, len(self.rows))
            self.rows.append(row)
            self._conditions.layout().addWidget(row)
        labels = self._tools.editor.events.labels
        names = [labels.switch(i) for i in range(LAST_SWITCH + 1)]
        for row, (switch, on) in zip(self.rows, conditions, strict=True):
            row.load(names, switch, on)
        self._conditions.setVisible(bool(conditions))
        full = len(conditions) >= _MOST_NEW
        self.add.setEnabled(not full)
        self.add.setToolTip(
            "This many conditions are enough" if full
            else "Run this event only while a switch is on or off"
        )  # fmt: skip

    def _load_lines(self, item: Source | None) -> None:
        """The lines that a character has of its own, for events that ask for them."""
        said = self._tools.script.lines if isinstance(item, Npc) else ()
        while len(self.lines) > len(said):
            self._lines_form.removeRow(self.lines.pop())
        while len(self.lines) < len(said):
            combo, place = SearchCombo(), len(self.lines)
            combo.activated.connect(
                lambda _, combo=combo, place=place: self._change_line(place, combo.currentData())
            )
            combo.setToolTip("Some events let each character say something of its own here")
            self._lines_form.addRow(f"Own line {place + 1}", combo)
            self.lines.append(combo)
        texts = self._tools.editor.events.map_lines(self._tools.number)
        for combo, line in zip(self.lines, said, strict=True):
            names, values = list(texts), list(range(len(texts)))
            if line not in values:
                names, values = [f"(line {line + 1} is missing)", *names], [line, *values]
            combo.set_names(names, values)
            combo.show_value(line)
        self._lines.setVisible(bool(said))

    def _load_uses(self, event: int, item: Source | None) -> None:
        editor, text = self._tools.editor, []
        others = editor.others_that_run(event, self._tools.number, item) if event else []
        if others:
            text.append(f"This event also runs here:\n{_some(others)}")
        sharers = editor.sharers(self._tools.number, item) if item else []
        if sharers:
            who = "This character" if isinstance(item, Npc) else "The same choice"
            text.append(f"{who} is also here:\n{_some(sharers)}")
        self.uses.setText("\n\n".join(text))
        self.uses.setVisible(bool(text))

    # Changing

    def _change_event(self) -> None:
        if self.runs.currentData() is not None:
            self._tools.set_event(self.runs.currentData())

    def _change_line(self, place: int, line: int | None) -> None:
        if line is not None:
            self._tools.set_line(place, line)

    def _values(self) -> list[tuple[int, bool]]:
        return list(self._tools.current.conditions)

    def change_condition(self, place: int) -> None:
        values, new = self._values(), self.rows[place].value
        if new[0] is not None and values[place] != new:
            values[place] = new
            self._tools.set_conditions(values)

    def remove_condition(self, place: int) -> None:
        values = self._values()
        del values[place]
        self._tools.set_conditions(values)

    def _add_condition(self) -> None:
        self._tools.set_conditions([*self._values(), (self._tools.free_switch(), True)])


def _when(trigger: GameTrigger) -> str:
    return GAME_TRIGGERS[trigger.script].text


def _some(uses: list[Use]) -> str:
    more = f"\nand {len(uses) - _SHOWN} more" if len(uses) > _SHOWN else ""
    return "\n".join(use.text for use in uses[:_SHOWN]) + more
