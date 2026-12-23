"""Editing the selected chest, door, event or character."""

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.model.data_refs import BATTLE, ITEM, DataRef
from ff4workshop.model.maps import Chest, Door, EventTrigger, Facing, MapObject, grid_of, is_high
from ff4workshop.services import records
from ff4workshop.services.checks import Problem, about_way_out
from ff4workshop.services.details import describe, title_of
from ff4workshop.services.events import Events
from ff4workshop.services.object_editing import guard_battle
from ff4workshop.services.records import GUARDS
from ff4workshop.ui.fields import GpSpin, SearchCombo, cell_spin, narrow_combo, show_number
from ff4workshop.ui.kit import L, M, S, mark, set_margins
from ff4workshop.ui.npc_form import NpcForm
from ff4workshop.ui.object_tools import ObjectTools
from ff4workshop.ui.side_panels import Technical

_ITEM, _GP = range(2)
_SEVERAL = -1


def form_layout(widget: QWidget) -> QFormLayout:
    form = set_margins(QFormLayout(widget), 0, M)
    form.setHorizontalSpacing(L)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    return form


class ChestForm(QWidget):
    def __init__(self, tools: ObjectTools) -> None:
        super().__init__()
        self._tools = tools
        self._chest: Chest | None = None
        self.kind = QComboBox()
        self.kind.addItems(["An item", "GP"])
        self.item, self.guard, self.gp = SearchCombo(), SearchCombo(), GpSpin()
        self.what = QStackedWidget()
        self.what.addWidget(self.item)
        self.what.addWidget(self.gp)
        self.what.setSizePolicy(self.item.sizePolicy())
        self._form = form_layout(self)
        self._form.addRow("Holds", self.kind)
        self._form.addRow("", self.what)
        self.show_item = QPushButton("Open the item")
        self.show_item.setToolTip("Show it in the window for items")
        self.show_item.clicked.connect(self._show_item)
        self._form.addRow("", self.show_item)
        self._form.addRow("Guarded by", self.guard)
        self.show_battle = QPushButton("Open the battle")
        self.show_battle.setToolTip("Show it in the window for battles")
        self.show_battle.clicked.connect(
            lambda: self._tools.open_data(DataRef(BATTLE, self._chest.battle))
        )
        self._form.addRow("", self.show_battle)
        self.hidden = mark(QLabel(wordWrap=True), role="hint")
        self._form.addRow(self.hidden)
        self.guard.setToolTip("A battle that starts when the chest is opened")
        self.kind.activated.connect(self._change)
        self.item.activated.connect(self._change)
        self.guard.activated.connect(self._change)
        self.gp.valueChanged.connect(self._change)

    def load(self, chest: Chest, events: Events) -> None:
        self._chest = chest
        labels, high = events.labels, is_high(self._tools.number)
        count = len(self._tools.editor.session.entries("itemNames"))
        self.item.set_names([labels.item(i) for i in range(count)])
        first = guard_battle(0, high)
        battles = [labels.battle(first + i) for i in range(GUARDS)]
        self.guard.set_names(["Nobody", *battles], [None, *range(GUARDS)])
        holds_gp = chest.gp is not None
        self.kind.setCurrentIndex(_GP if holds_gp else _ITEM)
        self.what.setCurrentIndex(_GP if holds_gp else _ITEM)
        self.item.show_value(chest.item or 0)
        show_number(self.gp, chest.gp or 0)
        self.guard.show_value(None if chest.battle is None else chest.battle - first)
        self._form.setRowVisible(self.guard, not holds_gp)
        self._form.setRowVisible(self.show_item, not holds_gp)
        self._form.setRowVisible(self.show_battle, chest.battle is not None)
        self.show_item.setEnabled(bool(chest.item))
        drawn, possible = self._tools.chest_picture(chest)
        self.hidden.setText(
            "The tile here is not a chest, so the player only finds this by looking."
            + ("" if possible else " This tileset has no chest tile.")
        )
        self._form.setRowVisible(self.hidden, not drawn)

    def _show_item(self) -> None:
        self._tools.open_data(DataRef(ITEM, self._chest.item))

    def _change(self) -> None:
        if self.kind.currentIndex() == _GP:
            contents = {"gp": records.nearest_gp(self.gp.value())}
        else:
            item = self.item.currentData()
            if self._chest.gp is not None or item is None:
                item = item or records.FIRST_ITEM
            contents = {"item": item, "guard": self.guard.currentData()}
        self._tools.change(records.refill(self._chest.raw, **contents))


class DoorForm(QWidget):
    follow = Signal(int, int, int)

    def __init__(self, tools: ObjectTools) -> None:
        super().__init__()
        self._tools = tools
        self._door: Door | None = None
        self.target, self.arrival = QLabel(wordWrap=True), QLabel()
        self.target.setTextFormat(Qt.TextFormat.PlainText)
        self.facing = narrow_combo()
        self.facing.addItems([facing.label for facing in Facing])
        self.facing.activated.connect(self._turn)
        self.choose = QPushButton("Change...")
        self.choose.setToolTip("Choose the place on that map, and add a door back")
        self.choose.clicked.connect(tools.choose_door)
        self.open = QPushButton("Open that map")
        self.open.clicked.connect(self._open)
        self._form = form_layout(self)
        self._form.addRow("Leads to", self.target)
        self._form.addRow("Arrives at", self.arrival)
        self._form.addRow("Facing", self.facing)
        self.way_out = mark(QLabel(wordWrap=True), role="hint")
        self.way_out.setTextFormat(Qt.TextFormat.PlainText)
        self._form.addRow(self.way_out)
        row = set_margins(QHBoxLayout(), 0, M)
        row.addWidget(self.choose)
        row.addWidget(self.open)
        row.addStretch(1)
        self._form.addRow(row)

    def load(self, door: Door, events: Events) -> None:
        self._door = door
        details = describe(self._tools.editor.maps, door)
        self._target = details.target
        self.target.setText(details.title.removeprefix("To "))
        self.arrival.setText(f"{door.to_x}, {door.to_y}")
        self._form.setRowVisible(self.facing, door.facing is not None)
        if door.facing:
            self.facing.setCurrentIndex(door.facing.value)
        maps = self._tools.editor.maps
        # In the original size this is a problem, which is shown above the form.
        expanded = maps.session.expanded
        way_out = about_way_out(maps, self._tools.number, door) if expanded else ""
        self.way_out.setText(way_out)
        self._form.setRowVisible(self.way_out, bool(way_out))
        self.open.setEnabled(self._target is not None)
        self.open.setToolTip(
            "You can also double-click the door on the map"
            if self._target
            else "That map has no layout"
        )

    def _turn(self, index: int) -> None:
        raw = self._door.raw
        self._tools.change(raw[:3] + bytes((raw[3] & 0x3F | index << 6,)) + raw[4:])

    def _open(self) -> None:
        self.follow.emit(*self._target)


class EventForm(QWidget):
    def __init__(self, tools: ObjectTools) -> None:
        super().__init__()
        self._tools = tools
        self._trigger: EventTrigger | None = None
        self.runs = SearchCombo()
        self.runs.activated.connect(self._change)
        self.hint = mark(QLabel(wordWrap=True), role="hint")
        form = form_layout(self)
        form.addRow("Runs", self.runs)
        form.addRow(self.hint)

    def load(self, trigger: EventTrigger, events: Events) -> None:
        self._trigger = trigger
        event = self._tools.editor.event_of(trigger.script)
        names, values = events.choices(self._tools.number, lines=True)
        if event is None:
            names, values = ["Depends on the story", *names], [_SEVERAL, *values]
        self.runs.set_names(names, values)
        self.runs.show_value(_SEVERAL if event is None else event)
        self.hint.setText(
            "Which event runs depends on the story. The Events mode (F3) shows when. Choosing "
            "one here makes it run every time."
            if event is None
            else "Runs every time someone steps here. The Events mode (F3) can change its steps, "
            "and let it depend on the story."
        )

    def _change(self) -> None:
        event, trigger = self.runs.currentData(), self._trigger
        if event is None or event == _SEVERAL:
            return
        editor, number = self._tools.editor, self._tools.number

        def work() -> None:
            script = editor.script_for(event)
            editor.change(number, trigger, records.run_event(trigger.raw, script))

        self._tools.run("Change event", work)


class ObjectForm(QScrollArea):
    """The page for whatever is selected in Objects mode."""

    follow = Signal(int, int, int)

    def __init__(self, tools: ObjectTools) -> None:
        super().__init__()
        self._tools = tools
        self.item: MapObject | None = None
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        layout = set_margins(QVBoxLayout(body), L, L)
        self.name = mark(QLabel(wordWrap=True), role="heading")
        self.name.setTextFormat(Qt.TextFormat.PlainText)
        self.problem = mark(QLabel(wordWrap=True), role="error")
        self.fix = QPushButton("Use a tile that works")
        self.fix.setToolTip("Changes the floor here to the most alike tile that runs things")
        self.fix.clicked.connect(tools.fix_tile)
        self.place_x, self.place_y = cell_spin("Column"), cell_spin("Row")
        row = set_margins(QHBoxLayout(), 0, S)
        row.addWidget(QLabel("Position"))
        row.addSpacing(M)
        for spin in (self.place_x, self.place_y):
            spin.valueChanged.connect(self._move)
            row.addWidget(spin)
        row.addStretch(1)
        self.chest, self.door = ChestForm(tools), DoorForm(tools)
        self.trigger, self.npc = EventForm(tools), NpcForm(tools)
        self.door.follow.connect(self.follow)
        self._forms: tuple[QWidget, ...] = (self.chest, self.door, self.trigger, self.npc)
        self.technical = Technical()
        for widget in (self.name, self.problem):
            layout.addWidget(widget)
        layout.addWidget(self.fix, 0, Qt.AlignmentFlag.AlignLeft)
        for form in self._forms:
            layout.addWidget(form)
        layout.addLayout(row)
        layout.addWidget(self.technical)
        layout.addStretch(1)
        self.setWidget(body)

    def load(self, item: MapObject, events: Events, problems: list[Problem]) -> None:
        self.item = item
        maps = self._tools.editor.maps
        self.name.setText(title_of(maps, item))
        kinds = (Chest, Door, EventTrigger)
        place = next((i for i, kind in enumerate(kinds) if isinstance(item, kind)), 3)
        for index, form in enumerate(self._forms):
            if index == place:
                form.load(item, events)
            form.setVisible(index == place)
        here = [p.text for p in problems if (p.x, p.y) == (item.x, item.y)] if place < 3 else []
        self.problem.setText("\n".join(here))
        self.problem.setVisible(bool(here))
        self.fix.setVisible(bool(here) and self._tools.can_fix_tile())
        grid = grid_of(self._tools.number)
        for spin, count in ((self.place_x, grid.width), (self.place_y, grid.height)):
            with QSignalBlocker(spin):
                spin.setMaximum(count - 1)
        self.show_place(item.x, item.y)
        rows = list(describe(maps, item).technical)
        if isinstance(item, Chest):
            number = self._tools.editor.numbers.of(self._tools.number, item)
            rows.append(("Chest number", f"{number} (${number:02X})"))
        self.technical.set_rows(tuple(rows))

    def show_place(self, x: int, y: int) -> None:
        show_number(self.place_x, x)
        show_number(self.place_y, y)

    def _move(self) -> None:
        self._tools.move(self.place_x.value(), self.place_y.value())
