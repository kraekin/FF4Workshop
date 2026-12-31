"""Editing a map's own properties, and which layouts it shares."""

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.model.data_refs import GROUP, SONG, TILE_PICTURE, DataRef
from ff4workshop.model.maps import GameMap
from ff4workshop.model.texts import TextRef
from ff4workshop.services.checks import BARE, Problem
from ff4workshop.services.details import describe_map
from ff4workshop.services.extras import (
    CHANGES,
    change_of,
    has_own_mist,
    set_change,
    set_weather,
    weather_of,
)
from ff4workshop.services.map_choices import MOTIONS, motion_choice, options
from ff4workshop.services.map_editing import LAYER_NAMES, MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.new_rooms import why_no_room
from ff4workshop.services.own_graphics import COLOURS, SOURCES, TILESET
from ff4workshop.services.painting import LAYER1, LAYER2
from ff4workshop.services.random_battles import RandomBattles
from ff4workshop.services.records import HALF
from ff4workshop.services.sound.player import Piece
from ff4workshop.services.sound.tune import song_piece
from ff4workshop.services.weather import WEATHER
from ff4workshop.ui.event_questions import ask_expand_for_steps
from ff4workshop.ui.fields import SearchCombo, fill_combo, narrow_combo, show_number
from ff4workshop.ui.kit import L, M, mark, set_margins
from ff4workshop.ui.listening import ListenButton, beside
from ff4workshop.ui.own_button import OwnButton
from ff4workshop.ui.side_panels import Technical

Apply = Callable[[Callable[[], None]], None]
_COMBOS = (
    ("title", "Title"),
    ("song", "Music"),
    ("graphics", "Tileset"),
    ("palette", "Colours"),
    ("battleBackground", "Battle scene"),
)
_CHECKS = (
    # Key, bit within the value, text, on when the bit is 0.
    ("hideTitle", 0, "Show the title on arrival", True),
    ("spellFlags", 0, "Warp spell works", False),
    ("spellFlags", 1, "Exit spell works", False),
    ("addition", 0, "Layer 2 is see-through", False),
    ("passableFill", 0, "Block walking off the map", False),
    ("battleBackgroundPalette", 0, "Other battle colours", False),
    ("magnetic", 0, "Magnetic, as in Cave Magnes", False),
)
_TIPS = {
    "magnetic": "Whoever wears metal cannot act in battle. If that is everyone, the battle is "
    "lost at once.\nThis ends when the Dark Elf is beaten, except for chests with a battle.",
}


def problem_text(problems: list[Problem]) -> str:
    """What the red marks on a map mean."""
    count = sum(problem.text == BARE for problem in problems)
    texts = [p.text + "." for p in problems if p.text != BARE]
    if count:
        some = "A tile runs" if count == 1 else f"{count} tiles run"
        texts.insert(
            0,
            f"{some} a door, chest or event that is not there. The game would run "
            "the wrong one. Paint another tile, add something there, or undo.",
        )
    return "Marked in red: " + "\n".join(dict.fromkeys(texts))


class LayoutRow(QWidget):
    """Says who else uses a layout, and offers a separate copy."""

    separate = Signal(int)
    open_map = Signal(int)

    def __init__(self, layer: int) -> None:
        super().__init__()
        self._layer = layer
        self.uses = QToolButton(popupMode=QToolButton.ToolButtonPopupMode.InstantPopup)
        self.uses.setMenu(QMenu(self.uses))
        self.button = QPushButton()
        self.button.clicked.connect(lambda: self.separate.emit(self._layer))
        row = set_margins(QHBoxLayout(self), 0, M)
        row.addWidget(self.uses)
        row.addWidget(self.button)
        row.addStretch(1)

    def load(self, maps: Maps, editor: MapEditor, game_map: GameMap, present: bool) -> None:
        uses = editor.uses(game_map.number, self._layer) if present else []
        others = [use for use in uses if (use.map, use.layer) != (game_map.number, self._layer)]
        self.uses.setVisible(bool(others))
        self.uses.setText(f"Shared by {len(uses)}")
        self.uses.setToolTip("Painting on this layer changes all of these. Click to see them.")
        menu = self.uses.menu()
        menu.clear()
        for use in others:
            action = menu.addAction(f"{maps.name(use.map)}, {LAYER_NAMES[use.layer]}")
            action.triggered.connect(lambda _, number=use.map: self.open_map.emit(number))
        self.button.setText("Separate copy" if present else "Add layer")
        self.button.setEnabled(bool(others) or not present)
        self.button.setToolTip(
            "Only this map uses this layout"
            if present and not others
            else "Give this map its own copy, so that painting changes no other map"
            if present
            else "Give this map a layer 2, filled with the first tile"
        )


class MapForm(QScrollArea):
    open_map = Signal(int)
    room_wanted = Signal()
    text_wanted = Signal(object)
    data_wanted = Signal(object)

    def __init__(self, apply: Apply) -> None:
        super().__init__()
        self._apply = apply
        self._maps: Maps | None = None
        self._editor: MapEditor | None = None
        self._map: GameMap | None = None
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._build()

    def _build(self) -> None:
        body = QWidget()
        page = set_margins(QVBoxLayout(body), L, L)
        self.name = mark(QLabel(wordWrap=True), role="heading")
        self.name.setTextFormat(Qt.TextFormat.PlainText)
        self.problems = mark(QLabel(wordWrap=True), role="error")
        page.addWidget(self.name)
        page.addWidget(self.problems)
        self.unused = mark(QLabel(wordWrap=True), role="hint")
        page.addWidget(self.unused)
        self.new_room = QPushButton("Make a new room here...")
        self.new_room.clicked.connect(self.room_wanted)
        page.addWidget(self.new_room, 0, Qt.AlignmentFlag.AlignLeft)
        # Without layouts there is nothing to show, so the rest has no use yet.
        self.properties = QWidget()
        page.addWidget(self.properties)
        page.addStretch(1)
        layout = set_margins(QVBoxLayout(self.properties), 0, L)
        form = set_margins(QFormLayout(), 0, M)
        form.setHorizontalSpacing(L)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.edit_title = QPushButton("Edit title...")
        self.edit_title.clicked.connect(self._edit_title)
        self.edit_graphics = QPushButton("Edit graphics")
        self.edit_graphics.setToolTip("Draw on this tileset, and change its colours")
        self.edit_graphics.clicked.connect(
            lambda: self.data_wanted.emit(DataRef(TILE_PICTURE, self._map.graphics))
        )
        self.edit_song = QPushButton("Edit song")
        self.edit_song.setToolTip("Show it in the window for music")
        self.edit_song.clicked.connect(
            lambda: self.data_wanted.emit(DataRef(SONG, self.combos["song"].currentIndex()))
        )
        self.combos: dict[str, QComboBox] = {}
        self.own = {what: OwnButton(what, self._apply) for what in (TILESET, COLOURS)}
        self._own_from: tuple = ()
        for key, name in _COMBOS:
            self.combos[key] = combo = narrow_combo()
            combo.activated.connect(lambda _, key=key: self._set(key))
            if key == "song":
                combo.listen = ListenButton(self._music)
                form.addRow(name, beside(combo, combo.listen))
                form.addRow("", self.edit_song)
                continue
            form.addRow(name, combo)
            if key == "title":
                form.addRow("", self.edit_title)
            if key in self.own:
                form.addRow("", self.own[key])
            if key == "palette":
                form.addRow("", self.edit_graphics)
        self.motion = narrow_combo()
        self.motion.addItems([name for name, _ in MOTIONS])
        self.motion.activated.connect(self._set_motion)
        form.addRow("Layer 2", self.motion)
        self.weather, self.change = narrow_combo(), narrow_combo()
        self.weather.addItems(WEATHER)
        self.weather.activated.connect(lambda kind: self._set_extra("Weather", kind))
        self.change.addItems(CHANGES)
        self.change.setToolTip(
            "How the screen changes when the party arrives here, and when it comes back"
        )
        self.change.activated.connect(lambda kind: self._set_extra("Another screen change", kind))
        form.addRow("Weather", self.weather)
        form.addRow("Arriving", self.change)
        self.rate = QSpinBox(maximum=255, keyboardTracking=False)
        self.rate.setSpecialValueText("Never")
        self.rate.setSuffix(" in 256 steps")
        self.rate.setToolTip(
            "How often a battle starts, on tiles that allow random battles. Most maps use 7 to 10."
        )
        self.rate.valueChanged.connect(self._set_rate)
        form.addRow("Battles", self.rate)
        self.group = SearchCombo()
        self.group.activated.connect(self._set_group)
        form.addRow("Monsters", self.group)
        self.open_group = QPushButton("Open the battles")
        self.open_group.setToolTip("Show this list in the window for battles")
        self.open_group.clicked.connect(
            lambda: self.data_wanted.emit(DataRef(GROUP, self._battles.group(self._map.number)))
        )
        form.addRow("", self.open_group)
        self.fill = QPushButton()
        self.fill.clicked.connect(self._set_fill)
        form.addRow("Border tile", self.fill)
        layout.addLayout(form)
        checks = set_margins(QVBoxLayout(), 0, M)
        self.checks: list[QCheckBox] = []
        for place, (key, _, text, _) in enumerate(_CHECKS):
            box = QCheckBox(text)
            box.setToolTip(_TIPS.get(key, ""))
            box.clicked.connect(lambda on, place=place: self._set_check(place, on))
            self.checks.append(box)
            checks.addWidget(box)
        layout.addLayout(checks)
        rows = set_margins(QFormLayout(), 0, M)
        self.layouts = {}
        for layer, name in ((LAYER1, "Layer 1"), (LAYER2, "Layer 2")):
            self.layouts[layer] = row = LayoutRow(layer)
            row.separate.connect(self._separate)
            row.open_map.connect(self.open_map)
            rows.addRow(name, row)
        layout.addWidget(mark(QLabel("Layouts"), role="heading"))
        layout.addLayout(rows)
        self.technical = Technical()
        layout.addWidget(self.technical)
        self.setWidget(body)
        self.set_brush_tile(None)

    def _music(self) -> Piece | None:
        number = self.combos["song"].currentIndex()
        return song_piece(self._maps.session, number) if number > 0 else None

    def set_project(self, maps: Maps, editor: MapEditor) -> None:
        self._maps, self._editor = maps, editor
        self._battles = RandomBattles(maps)
        self.refresh_names()

    def refresh_names(self) -> None:
        """Fill the lists again, after titles or monsters got other names."""
        self._groups = {high: self._battles.group_names(high) for high in (False, True)}
        for key, combo in self.combos.items():
            fill_combo(combo, options(self._maps, key))
        self._own_from = self._own_now()

    def _own_now(self) -> tuple:
        return tuple(map(self._maps.session.entries, SOURCES))

    def load(self, game_map: GameMap) -> None:
        self._map = game_map
        number, editor = game_map.number, self._editor
        self.name.setText(game_map.name)
        if any(a is not b for a, b in zip(self._own_now(), self._own_from, strict=True)):
            self.refresh_names()
        for key, combo in self.combos.items():
            value = editor.property(number, key)
            # A few empty maps have a title number past the end of the list.
            combo.setCurrentIndex(combo.findData(value))
            if key in self.own:
                self.own[key].load(self._maps, value, number, number)
        listed = self.combos["title"].currentIndex() >= 0
        self.edit_title.setEnabled(listed)
        self.edit_title.setToolTip(
            "Change the name itself. Other maps with this title change too."
            if listed
            else "This map shows no title"
        )
        bits = editor.property(number, "layer2Scroll") << 1
        bits |= editor.property(number, "parallaxType") << 6
        bits |= editor.property(number, "scrollDirection") << 4
        self.motion.setCurrentIndex(motion_choice(bits))
        self.motion.setEnabled(game_map.layer2 is not None)
        self.motion.setToolTip("" if game_map.layer2 else "This map has no layer 2")
        session = self._maps.session
        self.weather.setCurrentIndex(weather_of(session, number))
        self.change.setCurrentIndex(change_of(session, number))
        self.weather.setToolTip(
            "Fog cannot be seen here, because this map has mist of its own"
            if has_own_mist(session, game_map)
            else "It stops inside of the menu and in battles"
        )
        self._load_battles(number)
        self.fill.setText(f"Tile {game_map.fill_tile}")
        for box, (key, bit, _, inverted) in zip(self.checks, _CHECKS, strict=True):
            box.setChecked(bool(editor.property(number, key) >> bit & 1) != inverted)
        self.layouts[LAYER1].load(self._maps, editor, game_map, True)
        self.layouts[LAYER2].load(self._maps, editor, game_map, game_map.layer2 is not None)
        self.technical.set_rows(describe_map(self._maps, game_map).technical)
        used, why = game_map.layer1 is not None, why_no_room(self._maps, number)
        self.properties.setVisible(used)
        self.unused.setVisible(not used)
        self.unused.setText(
            f"{why}." if why else "This map is empty: the game has no tiles for it."
        )
        self.new_room.setVisible(not used and not why)

    def _load_battles(self, number: int) -> None:
        rate, group, high = self._battles.rate(number), self._battles.group(number), number >= HALF
        show_number(self.rate, rate)
        self.group.set_names(self._groups[high])
        self.group.show_value(group)
        self.group.setEnabled(rate > 0)
        lines = [
            f"{name}: {chance / 2.56:.0f}%" for name, chance in self._battles.battles(group, high)
        ]
        self.group.setToolTip("\n".join(lines) if rate else "No battles start on this map")

    def show_problems(self, problems: list[Problem]) -> None:
        self.problems.setVisible(bool(problems))
        self.problems.setText(problem_text(problems))

    # Changing

    def _set(self, key: str, value: int | None = None) -> None:
        number = self._map.number
        value = self.combos[key].currentData() if value is None else value
        if value != self._editor.property(number, key):
            self._apply(lambda: self._editor.choose(number, key, value))

    def _edit_title(self) -> None:
        self.text_wanted.emit(TextRef("mapTitle", self.combos["title"].currentIndex()))

    def _set_rate(self, rate: int) -> None:
        self._apply(lambda: self._battles.set_rate(self._map.number, rate))

    def _set_group(self) -> None:
        group = self.group.currentData()
        if group is not None and group != self._battles.group(self._map.number):
            self._apply(lambda: self._battles.set_group(self._map.number, group))

    def _set_motion(self, index: int) -> None:
        self._apply(lambda: self._editor.set_motion(self._map.number, MOTIONS[index][1]))

    def _set_extra(self, what: str, kind: int) -> None:
        """The original game has no room for these, so the ROM may have to grow."""
        session, number = self._maps.session, self._map.number
        weather = what == "Weather"
        if kind == (weather_of if weather else change_of)(session, number):
            return
        if not session.expanded and not ask_expand_for_steps(self.window(), what):
            self.load(self._map)
            return

        def work() -> None:
            with session.step("Change the weather" if weather else "Change how a map appears"):
                session.set_expanded(True)
                (set_weather if weather else set_change)(session, number, kind)

        self._apply(work)

    def set_brush_tile(self, tile: int | None) -> None:
        """The tile to paint with. None if there are several."""
        self._brush_tile = tile
        self.fill.setEnabled(tile is not None)
        self.fill.setToolTip(
            "The tile that fills the space around the map. "
            + ("Click to use the tile you paint with." if tile is not None
               else "To change it, choose a single tile to paint with first.")
        )  # fmt: skip

    def _set_fill(self) -> None:
        self._set("fill", self._brush_tile)

    def _set_check(self, place: int, on: bool) -> None:
        key, bit, _, inverted = _CHECKS[place]
        value = self._editor.property(self._map.number, key) & ~(1 << bit)
        self._set(key, value | (on != inverted) << bit)

    def _separate(self, layer: int) -> None:
        number = self._map.number
        if layer == LAYER2 and self._map.layer2 is None:
            self._apply(lambda: self._editor.add_layer2(number))
        else:
            self._apply(lambda: self._editor.separate(number, layer))
