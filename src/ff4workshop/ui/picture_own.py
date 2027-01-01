"""Making own tilesets, sprites, battle backgrounds and pictures of weapons and magic in the
graphics window, and deleting them."""

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from ff4workshop.model.data_refs import (
    ATTACK_PICTURE,
    SPRITE_PICTURE,
    TILE_PICTURE,
    WEAPON_PICTURE,
    DataRef,
)
from ff4workshop.model.data_refs import BACKDROP as BACKDROP_PICTURE
from ff4workshop.services.own_backdrops import BACKDROP
from ff4workshop.services.own_effects import EFFECT_COLOURS, MAGIC, WEAPON, OwnEffects
from ff4workshop.services.own_graphics import SPRITE, TILESET
from ff4workshop.services.pictures.effect_pages import SHEET
from ff4workshop.ui.own_button import OwnButton

if TYPE_CHECKING:
    from ff4workshop.ui.picture_window import PictureWindow

_KINDS = (
    (TILESET, TILE_PICTURE, "New tileset from this one..."),
    (SPRITE, SPRITE_PICTURE, "New sprite from this one..."),
    (BACKDROP, BACKDROP_PICTURE, "New background from this one..."),
    (WEAPON, WEAPON_PICTURE, "New picture from this one..."),
    (MAGIC, ATTACK_PICTURE, "New picture from this one..."),
)
_EFFECTS = {WEAPON_PICTURE: WEAPON, ATTACK_PICTURE: MAGIC}


class OwnPictures:
    """The button under the list, and the one under the colours of weapons and magic. They are
    only there for what can have a copy."""

    def __init__(self, window: "PictureWindow") -> None:
        self._window = window
        self.open_map: Callable[[], int | None] = lambda: None
        """The map in the main window, which can get a new tileset at once."""
        self.open_character: Callable[[], int | None] = lambda: None
        """The character that is selected there."""
        self.buttons: dict[str, OwnButton] = {}
        for what, kind, text in _KINDS:
            button = OwnButton(what, lambda work, kind=kind: self._change(kind, work), text)
            button.setAutoDefault(False)
            window.left.addWidget(button)
            self.buttons[what] = button
        self.colours = OwnButton(EFFECT_COLOURS, self._change_colours, "New colours from these...")
        self.colours.setAutoDefault(False)
        window.colours.add_below_choice(self.colours)

    def load(self) -> None:
        ref, maps = self._window.ref, self._window.book.maps
        here: dict[str, Callable[[], Any]] = {
            TILESET: self.open_map, SPRITE: self.open_character, BACKDROP: self.open_map,
        }  # fmt: skip
        for what, kind, _ in _KINDS:
            button = self.buttons[what]
            on = ref is not None and ref.kind == kind and (what in here or ref.index != SHEET)
            button.setVisible(on)
            if on:
                used_by = here[what]() if what in here else None
                button.load(maps, ref.index, ref, used_by, by_name=True)

    def load_colours(self) -> None:
        """The button for the colours that are chosen."""
        ref, maps = self._window.ref, self._window.book.maps
        on = ref is not None and ref.kind in _EFFECTS and ref.index != SHEET
        self.colours.setVisible(on)
        if on:
            number = self._window.colouring.palette.number
            near = OwnEffects(maps.session).users_of(_EFFECTS[ref.kind], ref.index)
            self.colours.load(maps, number, ref, None, by_name=True, near=near)

    def _change(self, kind: str, work: Callable[[], int]) -> None:
        """Do it, and show what there is afterwards."""
        window, found = self._window, []
        window.tools.cancel()
        if window.attempt(lambda: found.append(work())):
            window.thumbnails.forget()
            window.pictures.show_one(DataRef(kind, found[0]))
            window.edited.emit()

    def _change_colours(self, work: Callable[[], int]) -> None:
        window, found = self._window, []
        window.tools.cancel()
        if window.attempt(lambda: found.append(work())):
            window.refresh()
            window.show_one(window.ref, found[0])
            window.edited.emit()
