"""Ready-made edits for test sheets. They are made on a copy, never in the user's project."""

from collections.abc import Sequence
from typing import Any

from ff4workshop.errors import DataError
from ff4workshop.project.session import Session
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.painting import Pattern, block, paint


def sample(session: Session, edits: Sequence[Sequence[Any]]) -> Maps:
    """Open the original game again and make some edits to it."""
    maps = Maps(Session.new(session.rom, "Sample"))
    editor = MapEditor(maps)
    for name, *values in edits:
        try:
            _EDITS[name](editor, *values)
        except KeyError:
            raise DataError(f"There is no sample edit called {name}") from None
    return maps


def _paint(editor: MapEditor, number: int, layer: int, tile: int, *area: int) -> None:
    layers = editor.layers(number)
    cells = block(*area)
    editor.set_layers(number, paint(layers, Pattern.single(tile), layer, cells, area[:2]))


def _look(editor: MapEditor, graphics: int, tile: int, source: int, place: int) -> None:
    """Make a tile look like another one."""
    for corner, word in enumerate(editor.tile_words(graphics, source)):
        editor.set_tile_word(graphics, tile, corner, word, place)


_EDITS = {
    "expand": MapEditor.expand,
    "paint": _paint,
    "look": _look,
    "property": MapEditor.set_property,
    "motion": MapEditor.set_motion,
    "flag": MapEditor.set_tile_flag,
    "separate": MapEditor.separate,
}
