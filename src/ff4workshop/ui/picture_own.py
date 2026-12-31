"""Making tilesets and sprites of one's own in the graphics window, and naming and deleting them."""

from collections.abc import Callable
from typing import TYPE_CHECKING

from ff4workshop.model.data_refs import SPRITE_PICTURE, TILE_PICTURE, DataRef
from ff4workshop.services.own_graphics import SPRITE, TILESET
from ff4workshop.ui.own_button import OwnButton

if TYPE_CHECKING:
    from ff4workshop.ui.picture_window import PictureWindow


class OwnPictures:
    """The button under the list. It is only there for map tiles and for characters on maps."""

    def __init__(self, window: "PictureWindow") -> None:
        self._window = window
        self.open_map: Callable[[], int | None] = lambda: None
        """The map in the main window, which can get a new tileset at once."""
        self.open_character: Callable[[], int | None] = lambda: None
        """The character that is selected there."""
        self.button = OwnButton(
            TILESET, lambda work: self._change(TILE_PICTURE, work), "New tileset from this one..."
        )
        self.sprite_button = OwnButton(
            SPRITE, lambda work: self._change(SPRITE_PICTURE, work), "New sprite from this one..."
        )
        for button in (self.button, self.sprite_button):
            button.setAutoDefault(False)
            window.left.addWidget(button)

    def load(self) -> None:
        ref, maps = self._window.ref, self._window.book.maps
        for button, kind, here in (
            (self.button, TILE_PICTURE, self.open_map),
            (self.sprite_button, SPRITE_PICTURE, self.open_character),
        ):
            on = ref is not None and ref.kind == kind
            button.setVisible(on)
            if on:
                button.load(maps, ref.index, ref, here(), by_name=True)

    def _change(self, kind: str, work: Callable[[], int]) -> None:
        """Do it, and show what there is afterwards."""
        window, found = self._window, []
        window.tools.cancel()
        if window.attempt(lambda: found.append(work())):
            window.thumbnails.forget()
            window.pictures.show_one(DataRef(kind, found[0]))
            window.edited.emit()
