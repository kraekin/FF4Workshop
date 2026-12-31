"""The window for building tilesets: tiles of any tileset go into one of the project's own."""

from collections.abc import Callable

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.errors import WorkshopError
from ff4workshop.model.data_refs import TILE_PICTURE, DataRef
from ff4workshop.rom.graphics import FIRST_PALETTE
from ff4workshop.services.maps import Maps
from ff4workshop.services.own_graphics import (
    COLOURS,
    TILESET,
    OwnGraphics,
    has_own_graphics,
    is_own_tileset,
    tileset_numbers,
)
from ff4workshop.services.pictures.tile_making import PLACED_BY_THE_GAME
from ff4workshop.services.pictures.tile_taking import ACROSS, TileTaker
from ff4workshop.services.pictures.tileset_work import Taken
from ff4workshop.services.tiles import TILE_COUNT
from ff4workshop.ui.kit import XL, L, M, WindowState, mark, set_margins
from ff4workshop.ui.own_button import LARGER, OwnButton
from ff4workshop.ui.room import make_room
from ff4workshop.ui.tile_sheet import TileSheet
from ff4workshop.ui.tileset_pane import TilesetPane

_NOT_OWN = "The game's tilesets cannot be changed here. Make your own copy, or a new empty one."
_LEGEND = "Tiles with a white corner are on a map. Double-click a tile to draw on it."
_HOW = "Choose tiles, then add them or drag them to a place in your tileset."
_BRING = "Bring their colours along"
_BRING_TIP = (
    "If your tileset has a free row of colours, the tiles bring theirs. Otherwise they get the "
    "nearest colours that are there"
)
_NO_BRING = "Only your own colours can change. Make your own copy of the colours on the left"


def _count(number: int, word: str = "tile") -> str:
    return f"{number} {word}{'s' * (number != 1)}"


class BuildWindow(QDialog):
    edited = Signal()
    draw_wanted = Signal(object, int)
    """A page of the graphics window, and a tile."""

    def __init__(self, maps: Maps, parent: QWidget, shortcuts: list[QAction]) -> None:
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.setWindowTitle("Build tilesets")
        self.addActions(shortcuts)
        self._maps, self._session = maps, maps.session
        self.taker = TileTaker(maps)
        self._state = WindowState("tilesets")
        self.open_map: Callable[[], tuple[int, int, int] | None] = lambda: None
        """The number, tileset and colours of the map in the main window."""
        self.own = {
            what: OwnButton(what, lambda work, what=what: self._make_own(what, work))
            for what in (TILESET, COLOURS)
        }
        target, source = TileSheet("Your tileset"), TileSheet("Tiles to take", drags=True)
        self.target = TilesetPane("Your tileset", target, list(self.own.values()))
        self.source = TilesetPane("Take tiles from", source)
        self.empty = QPushButton("New empty tileset...")
        self.clear = QPushButton("Clear")
        self.tidy = QPushButton("Clear unused")
        self.draw = QPushButton("Draw")
        self.draw.setToolTip("Open the tile in the graphics window")
        self.add = mark(QPushButton("Add"), primary=True)
        self.bring = QCheckBox(_BRING, checked=True)
        self.room = QLabel()
        self.message = mark(QLabel(wordWrap=True), role="hint")
        self._build()
        self._connect()
        self.source.fill(maps)
        self.target.fill(maps)
        self._state.restore(self)

    def _build(self) -> None:
        for button in (*self.own.values(), self.empty, self.clear, self.tidy, self.draw, self.add):
            button.setAutoDefault(False)
        width = max(button.sizeHint().width() for button in self.own.values())
        for button in self.own.values():
            button.setMinimumWidth(width)
        actions = set_margins(QHBoxLayout(), 0, M)
        for button in (self.draw, self.clear, self.tidy):
            actions.addWidget(button)
        actions.addStretch(1)
        actions.addWidget(self.empty)
        self.legend = mark(QLabel(_LEGEND, wordWrap=True), role="hint")
        self.target.column.addWidget(self.room)
        self.target.column.addLayout(actions)
        self.target.column.addWidget(self.legend)
        adding = set_margins(QHBoxLayout(), 0, L)
        adding.addWidget(self.add)
        adding.addWidget(self.bring)
        adding.addStretch(1)
        self.source.column.addWidget(QLabel(_HOW))
        self.source.column.addLayout(adding)
        self.source.column.addWidget(self.message)
        halves = set_margins(QHBoxLayout(), 0, 2 * XL)
        halves.addWidget(self.target, 1)
        halves.addWidget(self.source, 1)
        set_margins(QVBoxLayout(self), XL, L).addLayout(halves)
        self.setMinimumSize(980, 660)
        self.resize(1080, 930)

    def _connect(self) -> None:
        for pane in (self.target, self.source):
            pane.changed.connect(self._show)
            pane.sheet.chosen.connect(self._show_buttons)
        self.target.sheet.describe = self._describe
        self.source.sheet.describe = lambda tile: f"Tile {tile}{self._special(tile)}"
        self.target.sheet.opened.connect(self._draw)
        self.source.sheet.opened.connect(lambda tile: self._add([tile]))
        self.source.sheet.dragged.connect(self._drag)
        self.source.sheet.dropped.connect(self._drop)
        self.add.clicked.connect(lambda: self._add(self.source.sheet.selected))
        self.draw.clicked.connect(lambda: self._draw(min(self.target.sheet.selected)))
        self.clear.clicked.connect(lambda: self._clear(self.target.sheet.selected))
        self.tidy.clicked.connect(self._tidy)
        self.empty.clicked.connect(self._make_empty)
        delete = QAction(self)
        delete.setShortcut("Delete")
        delete.triggered.connect(self.clear.click)
        self.addAction(delete)

    # Showing

    def start(self, for_map: bool) -> None:
        """Show the tileset of the open map, or else one of the project's own if there is one."""
        here = self.open_map()
        own = list(filter(is_own_tileset, tileset_numbers(self._session)))
        tileset = here[1] if here else 0
        if own and tileset not in own and not for_map:
            tileset = own[0]
        self.target.choose(tileset, here[2] if here and here[1] == tileset else None)
        if self.source.tileset == tileset:
            self.source.choose(0 if tileset else 1)
        self._say("")
        self._show()

    def refresh(self) -> None:
        """Show the project as it is now, after undo or a change in another window."""
        for pane in (self.target, self.source):
            pane.fill(self._maps)
        self._show()

    def _show(self) -> None:
        target, here = self.target, self.open_map()
        ref = DataRef(TILE_PICTURE, target.tileset)
        for what, number in ((TILESET, target.tileset), (COLOURS, target.colours)):
            self.own[what].load(self._maps, number, ref, here and here[0], by_name=True)
        maker = self.taker.maker
        empty = [tile for tile in range(TILE_COUNT) if maker.is_empty(ref, tile)]
        target.show_tiles(maker.on_maps(target.tileset), empty)
        self.source.show_tiles()
        self._show_room()
        self._show_buttons()

    def _show_room(self) -> None:
        room = self.taker.room(self.target.tileset, self.target.colours)
        parts = [
            ("Tiles", room.tiles, room.most_tiles), ("Graphics", room.pieces, room.most_pieces),
            ("Moving", room.moving, room.most_moving), ("Colours", room.rows, room.most_rows),
        ]  # fmt: skip
        texts = [f"{name} {now} of {most}" for name, now, most in parts if most]
        self.room.setText("     ".join(texts))
        self.room.setToolTip(
            "What the tileset uses now, and the most there can be: tiles, pieces of 8 by 8 "
            "pixels, groups of moving pieces, and rows of colours"
        )

    def _show_buttons(self) -> None:
        tileset, tiles = self.target.tileset, self.target.sheet.selected
        why, taken = self.taker.why_not(tileset), self.source.sheet.selected
        self.add.setText(f"Add {_count(len(taken))}" if taken else "Add")
        self.add.setEnabled(bool(taken) and not why)
        self.add.setToolTip(why or ("They go to places that are not used" if taken else
                                    "Choose tiles first"))  # fmt: skip
        self.clear.setEnabled(bool(tiles) and not why)
        self.clear.setToolTip(
            why or ("Make the chosen tiles empty (Del)" if tiles else "Choose tiles first")
        )
        unused = [] if why else self.taker.not_needed(tileset)
        on_maps = bool(self.taker.maker.on_maps(tileset))
        self.tidy.setEnabled(bool(unused) and on_maps)
        self.tidy.setToolTip(
            why or ("No map has this tileset yet, so this would clear all of it" if not on_maps
                    else f"Make room: clear {_count(len(unused))} that no map has" if unused
                    else "Maps have all of these tiles")
        )  # fmt: skip
        self.draw.setEnabled(len(tiles) == 1)
        own = self.target.colours >= FIRST_PALETTE
        self.bring.setEnabled(own and not why)
        self.bring.setToolTip(why or (_BRING_TIP if own else _NO_BRING))
        self.legend.setText(_NOT_OWN if why else _LEGEND)

    def _say(self, text: str) -> None:
        self.message.setText(text)

    def _special(self, tile: int) -> str:
        name = PLACED_BY_THE_GAME.get(tile)
        return f": {name}. The game looks for it at this place" if name else ""

    def _describe(self, tile: int) -> str:
        tileset = self.target.tileset
        flags = self._maps.tile_flags(tileset)[tile]
        lines = [f"Tile {tile}{self._special(tile)}"]
        if self.taker.maker.is_empty(DataRef(TILE_PICTURE, tileset), tile):
            lines.append("Empty")
        else:
            lines.append("Can be walked on" if flags.walkable else "Cannot be walked on")
        if tile in self.taker.maker.on_maps(tileset):
            lines.append("On a map")
        return "\n".join(lines)

    # Taking tiles

    def _places_at(self, point: QPoint) -> dict[int, int]:
        """Where the dragged tiles would go. Empty if they do not fit there."""
        target, source = self.target.sheet, self.source.sheet
        tile = target.tile_at(target.mapFromGlobal(point))
        if tile is None or source.grabbed is None or self.taker.why_not(self.target.tileset):
            return {}
        right = tile % ACROSS - source.grabbed % ACROSS
        down = tile // ACROSS - source.grabbed // ACROSS
        found = {}
        for one in source.selected:
            x, y = one % ACROSS + right, one // ACROSS + down
            if not (0 <= x < ACROSS and 0 <= y < TILE_COUNT // ACROSS):
                return {}
            found[y * ACROSS + x] = one
        return found

    def _drag(self, point: QPoint) -> None:
        source = self.source.sheet
        places = self._places_at(point)
        self.target.sheet.show_ghost({to: source.tile_image(t) for to, t in places.items()})

    def _drop(self, point: QPoint) -> None:
        places = self._places_at(point)
        self.target.sheet.show_ghost({})
        if places:
            self._take(places)

    def _add(self, tiles) -> None:
        if not self.taker.why_not(self.target.tileset):
            self._attempt(lambda: self._take(self.taker.places(self.target.tileset, tiles)))

    def _take(self, places: dict[int, int]) -> None:
        used = self.taker.maker.on_maps(self.target.tileset) & places.keys()
        if used and not self._sure(
            f"Replace {_count(len(used))} that maps have?",
            "The maps with this tileset will show the new tiles there.", "Replace",
        ):  # fmt: skip
            return
        target, source = self.target, self.source
        found: list[Taken] = []
        bring = self.bring.isChecked()
        if self._do(lambda: found.append(self.taker.take(
            target.tileset, target.colours, source.tileset, source.colours, places, bring
        ))):  # fmt: skip
            target.sheet.select(found[0].tiles)
            self._say(self._report(found[0]))

    def _report(self, taken: Taken) -> str:
        texts = [f"{_count(len(taken.tiles))} added."]
        if rows := len(taken.rows):
            texts.append(f"{_count(rows, 'row')} of colours came along.")
        if taken.matched:
            texts.append(f"{_count(taken.matched)} got the nearest colours that are here.")
        if taken.still:
            texts.append(f"{_count(taken.still)} will not move or light up here.")
        return " ".join(texts)

    # Other changes

    def _clear(self, tiles: set[int]) -> None:
        used = self.taker.maker.on_maps(self.target.tileset) & tiles
        if used and not self._sure(
            f"Clear {_count(len(used))} that maps have?",
            "The maps with this tileset will have holes there.", "Clear",
        ):  # fmt: skip
            return
        if self._do(lambda: self.taker.clear(self.target.tileset, tiles)):
            self._say(f"{_count(len(tiles))} cleared.")

    def _tidy(self) -> None:
        self._clear(set(self.taker.not_needed(self.target.tileset)))

    def _make_empty(self) -> None:
        first = not has_own_graphics(self._session)
        label = f"{LARGER}\n\nName" if first else "Name"
        name, ok = QInputDialog.getText(self, "New empty tileset", label, text="New tileset")
        found: list[int] = []
        make = OwnGraphics(self._session).make_empty
        place = DataRef(TILE_PICTURE, self.target.tileset)
        if ok and name.strip() and self._do(lambda: found.append(make(name, place))):
            self.target.choose(found[0])
            self._show()
            self._say("Now choose tiles on this side, and add them to your new tileset.")

    def _make_own(self, what: str, work: Callable[[], int]) -> None:
        """Copy, name or delete. Copied colours belong to the tileset from then on."""
        target, found = self.target, []
        before = [target.combos[what].itemData(i) for i in range(target.combos[what].count())]

        def change() -> None:
            tileset = target.tileset
            place = DataRef(TILE_PICTURE, tileset)
            with self._session.step("Change your own colours", place):
                found.append(work())
                if found[0] not in before and is_own_tileset(tileset):
                    OwnGraphics(self._session).set_colours_for(tileset, found[0], place)

        if self._do(change if what == COLOURS else lambda: found.append(work())):
            if what == COLOURS:
                target.choose_colours(found[0])
            elif found[0] != target.tileset:
                target.choose(found[0])
            self._show()

    def _draw(self, tile: int) -> None:
        self.draw_wanted.emit(DataRef(TILE_PICTURE, self.target.tileset), tile)

    def _attempt(self, work: Callable[[], None]) -> bool:
        try:
            work()
        except (WorkshopError, OSError) as error:
            box = QMessageBox(QMessageBox.Icon.Warning, "FF4Workshop", "That did not work.",
                              parent=self)  # fmt: skip
            box.setInformativeText(f"{error}.")
            box.exec()
            return False
        return True

    def _do(self, work: Callable[[], None]) -> bool:
        if done := self._attempt(work):
            make_room(self, self._session)
        self.refresh()
        self.edited.emit()
        return done

    def _sure(self, question: str, text: str, yes: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, "FF4Workshop", question, parent=self)
        box.setInformativeText(f"{text} You can undo this.")
        button = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        return box.clickedButton() is button

    def closeEvent(self, event) -> None:  # noqa: N802
        self._state.save(self)
        event.accept()

    def reject(self) -> None:
        """Esc lets go of dragged tiles first."""
        if self.source.sheet.stop_drag():
            self.target.sheet.show_ghost({})
        else:
            self.close()
