"""Editing a character: where it stands, how it looks and what it does."""

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.model.data_refs import SPRITE_PICTURE, DataRef
from ff4workshop.model.maps import Facing, Npc
from ff4workshop.model.texts import TextRef
from ff4workshop.services.characters import SAYS_LINE
from ff4workshop.services.details import SPEEDS
from ff4workshop.services.events import Events
from ff4workshop.services.own_graphics import SPRITE
from ff4workshop.services.records import HALF
from ff4workshop.services.sprites import own_colours
from ff4workshop.services.texts import MAP_LINES, Texts
from ff4workshop.ui.fields import SearchCombo, narrow_combo
from ff4workshop.ui.kit import L, M, mark, set_margins
from ff4workshop.ui.object_tools import ObjectTools
from ff4workshop.ui.own_button import OwnButton

_SEVERAL = -1
_SHOWN = 3
_FLAGS = (
    ("randomMovement", "Walks around", "wanders"),
    ("animated", "Moves its feet while standing", "animated"),
    ("reaction", "Turns to whoever talks to it", "faces_player"),
)


class NpcForm(QWidget):
    def __init__(self, tools: ObjectTools) -> None:
        super().__init__()
        self._tools = tools
        self._npc: Npc | None = None
        self.who, self.look, self.does, self.line = (SearchCombo() for _ in range(4))
        self.facing, self.speed, self.colours = (narrow_combo() for _ in range(3))
        self.facing.addItems([facing.label for facing in Facing])
        self.speed.addItems(SPEEDS)
        self.colours.addItems([f"Colours {i + 1}" for i in range(4)])
        self.shared = mark(QLabel(wordWrap=True), role="hint")
        self.shared.setTextFormat(Qt.TextFormat.PlainText)
        self.new = QPushButton("Make a new character")
        self.new.clicked.connect(self._make_new)
        self.shown = QCheckBox("Visible when the game starts")
        self.shown.setToolTip("Events can show or hide a character later")
        self.shown.clicked.connect(self._show)
        self.draw = QPushButton("Edit graphics")
        self.draw.setToolTip("Draw on this character, and change its colours")
        self.draw.clicked.connect(
            lambda: self._tools.open_data(DataRef(SPRITE_PICTURE, self._npc.sprite))
        )
        self.own = OwnButton(SPRITE, self._change_own)
        self.edit = QPushButton("Edit...")
        self.edit.setToolTip("Change what this line says")
        self.edit.clicked.connect(self._edit_line)
        self.add = QPushButton("New line")
        self.add.setToolTip("Write a new line for this map that only this character says")
        self.add.clicked.connect(self._new_line)
        self._says = QWidget()
        says = set_margins(QVBoxLayout(self._says), 0, M)
        says.addWidget(self.line)
        buttons = set_margins(QHBoxLayout(), 0, M)
        buttons.addWidget(self.edit)
        buttons.addWidget(self.add)
        buttons.addStretch(1)
        says.addLayout(buttons)
        self._form = form = set_margins(QFormLayout(self), 0, M)
        form.setHorizontalSpacing(L)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        for name, field in (
            ("Who", self.who),
            ("Looks like", self.look),
            ("", self.draw),
            ("", self.own),
            ("When talked to", self.does),
            ("Says", self._says),
            ("Facing", self.facing),
            ("Speed", self.speed),
            ("Colours", self.colours),
        ):
            form.addRow(name, field)
        self.flags: dict[str, QCheckBox] = {}
        for key, name, _ in _FLAGS:
            self.flags[key] = box = QCheckBox(name)
            box.clicked.connect(lambda on, key=key: self._set(**{key: int(on)}))
            form.addRow(box)
        form.addRow(self.shown)
        form.addRow(self.shared)
        form.addRow(self.new)
        form.setAlignment(self.new, Qt.AlignmentFlag.AlignLeft)
        self.who.activated.connect(self._change_who)
        self.look.activated.connect(self._change_look)
        self.does.activated.connect(self._change_talk)
        self.line.activated.connect(self._change_line)
        self.facing.activated.connect(lambda index: self._set(direction=index))
        self.speed.activated.connect(lambda index: self._set(speed=index))
        self.colours.activated.connect(lambda index: self._set(palette=index))

    @property
    def _people(self):
        return self._tools.editor.characters

    def load(self, npc: Npc, events: Events) -> None:
        self._npc = npc
        people, high = self._people, npc.number >= HALF
        side = range(high * HALF + 1, high * HALF + HALF)
        self.who.set_names([people.name(who) for who in side], list(side))
        self.who.show_value(npc.number)
        looks = people.sprite_names()
        self.look.set_names(list(looks.values()), list(looks))
        self.look.show_value(npc.sprite)
        self._load_talk(npc, events)
        self.facing.setCurrentIndex(npc.facing.value)
        self.speed.setCurrentIndex(npc.speed)
        self.colours.setCurrentIndex(npc.palette)
        self.own.load(people.maps, npc.sprite, self._tools.number, npc.number)
        own = own_colours(people.maps.session, npc.sprite) is not None
        self.colours.setEnabled(not own)
        self.colours.setToolTip("The game gives party members their own colours" if own else "")
        for key, _, value in _FLAGS:
            self.flags[key].setChecked(getattr(npc, value))
        self.shown.setChecked(npc.visible_at_start)
        self._load_sharing(npc)

    def _load_talk(self, npc: Npc, events: Events) -> None:
        talk = self._people.talk(npc.number)
        lines = events.map_lines(self._tools.number)
        lines = lines if any(lines) else []
        names, values = events.choices(self._tools.number, lines=False)
        if lines:
            names, values = [*names[:1], "Says a line", *names[1:]], [0, SAYS_LINE, *values[1:]]
        event, line = talk if talk else (_SEVERAL, None)
        if event not in values:
            text = "Depends on the story" if talk is None else events.name(event)
            names, values = [text, *names], [event, *values]
        self.does.set_names(names, values)
        self.does.show_value(event)
        self.does.setToolTip(
            "What it does depends on the story. The Events mode (F3) shows when. Choosing "
            "something here makes it do that every time."
            if talk is None
            else "What happens every time someone talks to it"
        )
        self.line.set_names(lines, list(range(len(lines))))
        self.line.show_value(line)
        self.line.setToolTip("The lines of this map")
        self.edit.setEnabled(line is not None and line < len(lines))
        self._form.setRowVisible(self._says, event == SAYS_LINE)

    def _load_sharing(self, npc: Npc) -> None:
        people, maps = self._people, self._tools.editor.maps
        others = [place for place in people.places(npc.number) if place != self._tools.number]
        names = list(dict.fromkeys(maps.name(place) for place in others))
        more = f" and {len(names) - _SHOWN} more" if len(names) > _SHOWN else ""
        self.shared.setText(
            f"Also on {', '.join(names[:_SHOWN])}{more}. How it looks, what it does and whether "
            "it is there at the start change there too."
        )
        free = bool(people.free(npc.number >= HALF))
        self._form.setRowVisible(self.shared, bool(others))
        self._form.setRowVisible(self.new, bool(others) or people.in_events(npc.number))
        self.new.setEnabled(free)
        self.new.setToolTip(
            "Turns this into a separate character, so that changes only affect this map"
            if free
            else "This part of the game has no unused character left"
        )

    # Changing

    def _set(self, **values: int) -> None:
        self._tools.change(self._tools.editor.npc_record.change(self._npc.raw, **values))

    def _change_who(self) -> None:
        who = self.who.currentData()
        if who is not None:
            self._tools.change(self._tools.editor.npc_record.of(who, self._npc.raw))

    def _change_look(self) -> None:
        sprite, who, place = self.look.currentData(), self._npc.number, self._tools.number
        if sprite is not None and sprite != self._npc.sprite:
            self._tools.run(
                "Change how a character looks",
                lambda: self._people.set_sprite(who, sprite, place),
            )

    def _change_own(self, work: Callable[[], int]) -> None:
        """Make, name or delete a sprite."""
        self._tools.run("Change a sprite", work)

    def _change_talk(self) -> None:
        event = self.does.currentData()
        if event is not None and event != _SEVERAL:
            self._talk(event, 0 if event == SAYS_LINE else None)

    def _change_line(self) -> None:
        if self.line.currentData() is not None:
            self._talk(SAYS_LINE, self.line.currentData())

    def _talk(self, event: int, line: int | None) -> None:
        who, place = self._npc.number, self._tools.number
        if self._people.talk(who) != (event, line):
            self._tools.run(
                "Change what a character does",
                lambda: self._people.set_talk(who, event, line, place),
            )

    def _edit_line(self) -> None:
        self._tools.edit_text(TextRef(MAP_LINES, self._tools.number, self.line.currentData()))

    def _new_line(self) -> None:
        who, place, texts = self._npc.number, self._tools.number, Texts(self._tools.editor.maps)
        made: list[TextRef] = []

        def work() -> None:
            made.append(texts.add_line(place))
            self._people.set_talk(who, SAYS_LINE, made[0].line, place)

        self._tools.run("Write a new line", work)
        if made:
            self._tools.edit_text(made[0])

    def _show(self, on: bool) -> None:
        who, place = self._npc.number, self._tools.number
        self._tools.run(
            "Show or hide at game start", lambda: self._people.set_visible(who, on, place)
        )

    def _make_new(self) -> None:
        npc, number = self._npc, self._tools.number
        self._tools.run(
            "Make a new character",
            lambda: self._tools.editor.make_someone_new(number, npc),
            people=True,
        )
