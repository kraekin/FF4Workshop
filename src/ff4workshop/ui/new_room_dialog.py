"""Choosing how a new room starts: empty, or as a copy of a map."""

from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.services.map_areas import room_area
from ff4workshop.services.map_choices import options
from ff4workshop.services.maps import Maps
from ff4workshop.services.new_rooms import (
    EmptyRoom,
    free_rooms,
    picture_of,
    usual_room,
    why_no_fill,
    why_no_things,
)
from ff4workshop.services.painting import Pattern
from ff4workshop.services.scene import Scene
from ff4workshop.services.sound.player import Piece
from ff4workshop.services.sound.tune import song_piece
from ff4workshop.ui.fields import narrow_combo
from ff4workshop.ui.kit import XL, L, M, mark, set_margins
from ff4workshop.ui.listening import ListenButton, beside
from ff4workshop.ui.map_canvas import MapCanvas
from ff4workshop.ui.map_list import MapList
from ff4workshop.ui.tile_palette import TilePalette

_FIRST_TILESET = 5
"""The inside of a house in a town."""
_COMBOS = (
    ("title", "Title"),
    ("graphics", "Tileset"),
    ("palette", "Colours"),
    ("song", "Music"),
    ("battleBackground", "Battle scene"),
)
_TILE_SIZE = 32
_SIDES = ("The overworld", "The underground or the moon")


@dataclass(frozen=True)
class Wanted:
    """How a new room starts."""

    number: int
    room: EmptyRoom | int
    """What is in an empty one, or the map to copy."""
    things: bool = False
    """Whether a copy also gets the chests, doors, events and characters."""


class EmptyPage(QWidget):
    """What a room from scratch needs. A tileset brings what goes with it."""

    changed = Signal()

    def __init__(self, maps: Maps) -> None:
        super().__init__()
        self._maps = maps
        self._song_chosen = False
        self.combos = {key: narrow_combo() for key, _ in _COMBOS}
        form = set_margins(QFormLayout(), 0, M)
        form.setHorizontalSpacing(L)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        for key, name in _COMBOS:
            combo = self.combos[key]
            if key == "title":
                combo.addItem("No title", -1)
            for value, title in options(maps, key).items():
                combo.addItem(title, value)
            form.addRow(name, beside(combo, ListenButton(self._music)) if key == "song" else combo)
        self.combos["graphics"].activated.connect(self._tileset)
        self.combos["palette"].activated.connect(self._show)
        self.combos["song"].activated.connect(self._song)
        hint = "You can change all of this later on the Map page."
        left = set_margins(QVBoxLayout(), 0, L)
        left.addLayout(form)
        left.addWidget(mark(QLabel(hint, wordWrap=True), role="hint"))
        self.problem = mark(QLabel(wordWrap=True), role="error")
        left.addWidget(self.problem)
        left.addStretch(1)
        self.tiles = TilePalette()
        self.tiles.setToolTip("Click the tile that fills the room at first")
        self.tiles.setFixedSize(8 * _TILE_SIZE, 16 * _TILE_SIZE)
        self.tiles.picked.connect(self._fill)
        area = QScrollArea(widgetResizable=False)
        area.setWidget(self.tiles)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setFixedWidth(8 * _TILE_SIZE + 2 * L)
        right = set_margins(QVBoxLayout(), 0, M)
        right.addWidget(QLabel("Fill the room with"))
        right.addWidget(area, 1)
        row = set_margins(QHBoxLayout(self), L, XL)
        row.addLayout(left, 1)
        row.addLayout(right)
        self.tile = 0
        self.combos["graphics"].setCurrentIndex(_FIRST_TILESET)
        self._tileset()

    @property
    def room(self) -> EmptyRoom:
        value = {key: combo.currentData() for key, combo in self.combos.items()}
        title = value["title"] if value["title"] >= 0 else None
        return EmptyRoom(
            title, value["graphics"], value["palette"], value["song"],
            value["battleBackground"], self.tile,
        )  # fmt: skip

    def _tileset(self) -> None:
        usual = usual_room(self._maps, self.combos["graphics"].currentData())
        self.combos["palette"].setCurrentIndex(self.combos["palette"].findData(usual.palette))
        self.combos["battleBackground"].setCurrentIndex(usual.battle_scene)
        if not self._song_chosen:
            self.combos["song"].setCurrentIndex(usual.song)
        self.tile = usual.tile
        self._show()

    def _song(self) -> None:
        self._song_chosen = True

    def _music(self) -> Piece | None:
        number = self.combos["song"].currentIndex()
        return song_piece(self._maps.session, number) if number > 0 else None

    def _fill(self, pattern: Pattern) -> None:
        self.tile = pattern.layers[0][1][0]
        self._show()

    def _show(self) -> None:
        room = self.room
        self.tiles.set_scene(picture_of(self._maps, room))
        self.tiles.show_pattern(Pattern.single(self.tile))
        why = why_no_fill(self._maps, room.graphics, self.tile)
        self.problem.setText(f"{why}." if why else "")
        self.problem.setVisible(bool(why))
        self.changed.emit()


class CopyPage(QWidget):
    def __init__(self, maps: Maps) -> None:
        super().__init__()
        self._maps = maps
        self.like: int | None = None
        layout = set_margins(QVBoxLayout(self), L, L)
        self.list, self.canvas = MapList(), MapCanvas()
        self.canvas.message = "Choose a map"
        self.canvas.set_zoom(1)
        self.list.setMinimumWidth(170)
        split = QSplitter(Qt.Orientation.Horizontal, childrenCollapsible=False)
        split.addWidget(self.list)
        split.addWidget(self.canvas)
        split.setStretchFactor(1, 1)
        split.setSizes([230, 530])
        layout.addWidget(split, 1)
        self.things = QCheckBox("Copy its chests, doors, events and characters too")
        layout.addWidget(self.things)
        self.hint = mark(QLabel(wordWrap=True), role="hint")
        layout.addWidget(self.hint)
        self.show_things("")
        self.list.load(maps, [n for n in range(maps.count) if maps.is_used(n)])

    def show_map(self, number: int) -> None:
        self.like = number
        game_map = self._maps.get(number)
        self.canvas.set_scene(Scene(self._maps, game_map))
        self.canvas.show_area(room_area(game_map))

    def show_things(self, why_not: str) -> None:
        """Say what a copy gets, and why it cannot have the things on the map."""
        self.things.setEnabled(not why_not)
        self.things.setToolTip(why_not)
        self.hint.setText(
            f"The new room gets its tiles, colours and music. {why_not}." if why_not
            else "The new room gets its tiles, colours and music. Copied chests can be opened on "
            "their own, and copied doors lead to the same places."
        )  # fmt: skip


class NewRoomDialog(QDialog):
    def __init__(
        self, parent: QWidget | None, maps: Maps, number: int | None = None, high: bool = False
    ) -> None:
        """Without a number, the user chooses from where the room can be reached."""
        super().__init__(parent)
        self.setWindowTitle("Make a new room")
        layout = set_margins(QVBoxLayout(self), XL, L)
        self._number = number
        self.side = QComboBox()
        for name, side in zip(_SIDES, (False, True), strict=True):
            left = free_rooms(maps, side)
            self.side.addItem(f"{name} ({len(left)} left)", left[0] if left else None)
        self.side.setCurrentIndex(int(high if self.side.itemData(int(high)) else not high))
        self.side.activated.connect(self._check)
        if number is None:
            row = set_margins(QHBoxLayout(), 0, L)
            row.addWidget(QLabel("Reached from"))
            row.addWidget(self.side)
            row.addStretch(1)
            layout.addLayout(row)
        self.empty, self.copy = EmptyPage(maps), CopyPage(maps)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.empty, "Empty room")
        self.tabs.addTab(self.copy, "Copy of a map")
        layout.addWidget(self.tabs, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.make = buttons.addButton("Make the room", QDialogButtonBox.ButtonRole.AcceptRole)
        self.make.setDefault(True)
        self.make.setMinimumWidth(self.make.sizeHint().width() + 2 * L)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.setMinimumSize(620, 440)
        self.resize(820, 700)
        self.copy.list.chosen.connect(self._choose)
        self.empty.changed.connect(self._check)
        self.tabs.currentChanged.connect(self._check)
        self._check()

    @property
    def number(self) -> int | None:
        """The map number that becomes the room."""
        return self.side.currentData() if self._number is None else self._number

    @property
    def wanted(self) -> Wanted | None:
        if self.number is None:
            return None
        if self.tabs.currentWidget() is self.empty:
            return Wanted(self.number, self.empty.room)
        if self.copy.like is None:
            return None
        things = self.copy.things.isChecked() and self.copy.things.isEnabled()
        return Wanted(self.number, self.copy.like, things)

    def _choose(self, number: int) -> None:
        self.copy.show_map(number)
        self._check()

    def _check(self) -> None:
        like = self.copy.like
        self.copy.show_things(
            "" if like is None or self.number is None else why_no_things(self.number, like)
        )
        if self.number is None:
            why = "No map number is left there"
        elif self.tabs.currentWidget() is self.empty:
            why = "" if self.empty.problem.isHidden() else "Choose another tile first"
        else:
            why = "Choose a map first" if self.copy.like is None else ""
        self.make.setEnabled(not why)
        self.make.setToolTip(why)


def choose_room(
    parent: QWidget, maps: Maps, number: int | None = None, high: bool = False
) -> Wanted | None:
    """Ask how a new room starts. None means the user does not want one."""
    dialog = NewRoomDialog(parent, maps, number, high)
    chosen = dialog.exec() == QDialog.DialogCode.Accepted
    wanted = dialog.wanted if chosen else None
    dialog.deleteLater()
    return wanted
