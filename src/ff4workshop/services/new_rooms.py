"""Turning a map number that the game never uses into a new room."""

from ff4workshop.codecs.tilemap import pack
from ff4workshop.errors import DataError
from ff4workshop.services.extras import EXTRAS
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.object_editing import ObjectEditor
from ff4workshop.services.object_tiles import ObjectTiles
from ff4workshop.services.painting import LAYER1, LAYER2
from ff4workshop.services.random_battles import RandomBattles
from ff4workshop.services.records import FIRST_WORLD, HALF

_KEPT = 12
"""The number of the first chest, which goes with the map number."""


def why_no_room(maps: Maps, number: int) -> str:
    """Why a map number cannot be a new room, or nothing."""
    if maps.is_used(number):
        return "This map number is already used"
    if number % HALF >= FIRST_WORLD:
        return "No door can lead to this map, so it cannot be a new room"
    return ""


def shown_maps(maps: Maps) -> list[int]:
    """All maps but the empty ones that cannot even be a new room."""
    return [n for n in maps.numbers if maps.is_used(n) or not why_no_room(maps, n)]


class NewRooms:
    def __init__(self, editor: MapEditor, objects: ObjectEditor) -> None:
        self._maps = objects.maps
        self._session = objects.session
        self._editor = editor
        self._objects = objects
        self._tiles = ObjectTiles(objects.maps)
        self._battles = RandomBattles(objects.maps)

    def make(self, number: int, like: int) -> None:
        """Copy the tiles, properties and weather of a map, but none of the things on it."""
        if why := why_no_room(self._maps, number):
            raise DataError(why)
        layers = self._editor.layers(like)
        if LAYER1 not in layers:
            raise DataError("That map has no layout to copy")
        layers[LAYER1] = self._without_things(like)
        with self._session.step("Make a new room", number):
            self._copy_properties(number, like)
            self._session.set_entry(EXTRAS, number, self._session.entries(EXTRAS)[like])
            table = "mapLayouts2" if number >= HALF else "mapLayouts1"
            for layer, key in ((LAYER1, "layout1"), (LAYER2, "layout2")):
                slot = self._editor.free_slot(table)
                if slot is None:
                    raise DataError("This part of the game has no unused layout left")
                if layer in layers:
                    self._session.set_entry(table, slot, pack(layers[layer]))
                self._editor.set_property(number, key, slot)
            self._objects.clear(number)
            self._battles.set_rate(number, self._battles.rate(like))
            self._battles.set_group(number, self._battles.group(like))

    def _copy_properties(self, number: int, like: int) -> None:
        entries = self._session.entries("mapProperties")
        data = entries[like][:_KEPT] + entries[number][_KEPT:]
        self._session.set_entry("mapProperties", number, data)
        for key in ("layoutMSB", "npcMSB"):
            self._editor.set_property(number, key, int(number >= HALF))

    def _without_things(self, like: int) -> bytes:
        """The first layer, with tiles that run nothing where doors and chests were."""
        game_map = self._maps.get(like)
        tiles = bytearray(game_map.layer1)
        for cell, tile in self._tiles.emptying(game_map).items():
            tiles[cell] = tile
        return bytes(tiles)
