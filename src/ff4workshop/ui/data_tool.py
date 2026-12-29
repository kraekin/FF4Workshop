"""Opens the data windows, and keeps them and the main window up to date with each other."""

from operator import is_not

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from ff4workshop.model.data_refs import (
    ANIMATIONS,
    ATTACK,
    AUTO,
    BATTLE,
    COMMAND,
    CUTSCENE,
    GROUP,
    INN,
    ITEM,
    MEMBER,
    MONSTER,
    MUSIC,
    PICTURES,
    RULE,
    SHOP,
    SOLO,
    SPEED,
    SPELL,
    TERRAIN,
    WORLD_GROUP,
    DataRef,
)
from ff4workshop.services.data.books import DataBooks
from ff4workshop.ui.data_window import DataWindow, Kind
from ff4workshop.ui.map_view import MapView

ITEMS = Kind("items", "Items", (ITEM, RULE))
SPELLS = Kind("spells", "Spells and commands", (SPELL, ATTACK, COMMAND))
SHOPS = Kind("shops", "Shops and inns", (SHOP, INN))
CHARACTERS = Kind("characters", "Characters", (MEMBER, SPEED))
MONSTERS = Kind("monsters", "Monsters", (MONSTER,))
BATTLES = Kind("battles", "Battles", (BATTLE, GROUP, WORLD_GROUP, AUTO, SOLO, TERRAIN))
_NAMES = (
    "itemNames", "spellNames", "monsterName", "battleProperties", "battleGroup",
    "battleGroupWorld", "innPrices",
)  # fmt: skip
KINDS = (ITEMS, SPELLS, SHOPS, CHARACTERS, MONSTERS, BATTLES)


class DataTool(QObject):
    edited = Signal()
    follow = Signal(int, int, int, object)
    open_event = Signal(int)
    test_battle = Signal(int)
    picture_wanted = Signal(object)
    animation_wanted = Signal(object)
    music_wanted = Signal(object)
    cutscene_wanted = Signal(object)

    def __init__(self, window: QWidget, view: MapView) -> None:
        super().__init__(window)
        self._owner, self._view = window, view
        self._books: DataBooks | None = None
        self._names: list | None = None
        self.windows: dict[Kind, DataWindow] = {}
        view.edited.connect(self.refresh)
        view.data_wanted.connect(self.show_one)

    def open(self, kind: Kind, ref: DataRef | None = None) -> None:
        window = self.windows.get(kind)
        if window is None:
            self._books = self._books or DataBooks(self._view.events)
            keys = self._view.script_place.shortcuts
            window = self.windows[kind] = DataWindow(self._books, kind, self._owner, keys)
            window.edited.connect(lambda: self._edited(window))
            window.follow.connect(self.follow)
            window.open_event.connect(self.open_event)
            window.show_data.connect(self.show_one)
            window.test_battle.connect(self.test_battle)
            window.show_picture.connect(self.picture_wanted)
            window.show_animation.connect(self.animation_wanted)
        elif not window.isVisible():
            window.refresh()
        if ref:
            window.show_one(ref)
        window.show()
        window.raise_()
        window.activateWindow()

    def show_one(self, ref: DataRef) -> None:
        if ref.kind in PICTURES:
            self.picture_wanted.emit(ref)
            return
        if ref.kind in ANIMATIONS:
            self.animation_wanted.emit(ref)
            return
        if ref.kind in MUSIC:
            self.music_wanted.emit(ref)
            return
        if ref.kind == CUTSCENE:
            self.cutscene_wanted.emit(ref)
            return
        self.open(next(kind for kind in KINDS if ref.kind in kind.kinds), ref)

    def _edited(self, changed: DataWindow) -> None:
        for window in self.windows.values():
            if window is not changed and window.isVisible():
                window.refresh()
        self._show_names()
        self.edited.emit()

    def _show_names(self) -> None:
        """The main window only shows names of all this. Filling its lists again takes a moment."""
        session = self._view.maps.session
        names = [session.entries(table) for table in _NAMES]
        if self._names is None or any(map(is_not, names, self._names)):
            self._view.texts_changed()
        self._names = names

    def refresh(self) -> None:
        for window in self.windows.values():
            if window.isVisible():
                window.refresh()

    def show_place(self, place: object) -> bool:
        """After undo, show what changed if its window is open. False if it was something else."""
        if not isinstance(place, DataRef):
            return False
        self._show_names()
        self.refresh()
        for kind, window in self.windows.items():
            if place.kind in kind.kinds and window.isVisible() and window.ref != place:
                window.show_one(place)
        return True

    def close(self) -> None:
        for window in self.windows.values():
            window.close()
            window.deleteLater()
        self.windows, self._books, self._names = {}, None, None
