"""Turning a map number that the game never uses into a new room: an empty one, or a copy."""

from collections import Counter
from dataclasses import dataclass, replace

from ff4workshop.codecs.tilemap import FIELD_SIZE, pack
from ff4workshop.errors import DataError
from ff4workshop.model.maps import GameMap, Npc
from ff4workshop.services.extras import EXTRAS
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.object_editing import ObjectEditor
from ff4workshop.services.object_tiles import ObjectTiles
from ff4workshop.services.own_backdrops import ROOMS
from ff4workshop.services.own_graphics import colours_made_for, is_empty_kind, tileset_like
from ff4workshop.services.painting import LAYER1, LAYER2, Layers
from ff4workshop.services.random_battles import RandomBattles
from ff4workshop.services.records import FIRST_WORLD, HALF
from ff4workshop.services.scene import Scene

_KEPT = 12
"""The number of the first chest, which goes with the map number."""
_MOVES_ALONG = 0x86
"""Layer 2 moves with layer 1, as in most rooms."""


@dataclass(frozen=True)
class EmptyRoom:
    """What an empty room needs. The rest can be changed on the map's page afterwards."""

    title: int | None
    graphics: int
    palette: int
    song: int
    battle_scene: int
    tile: int
    """Fills the room and the space around it."""


def why_no_room(maps: Maps, number: int) -> str:
    """Why a map number cannot be a new room, or nothing."""
    if maps.is_used(number):
        return "This map number is already used"
    if number % HALF >= FIRST_WORLD:
        return "No door can lead to this map, so it cannot be a new room"
    return ""


def free_rooms(maps: Maps, high: bool) -> list[int]:
    """The map numbers that can become a room, on the side of the overworld or the other one."""
    side = range(HALF, maps.count) if high else range(HALF)
    return [number for number in side if not why_no_room(maps, number)]


def why_no_things(number: int, like: int) -> str:
    """Why the things of a map cannot be copied to another number, or nothing."""
    if (number >= HALF) == (like >= HALF):
        return ""
    return (
        "Doors, chests and characters of overworld maps mean something else in the underground "
        "and on the moon, and the other way round"
    )


def shown_maps(maps: Maps) -> list[int]:
    """All maps but the empty ones that cannot even be a new room."""
    return [n for n in maps.numbers if maps.is_used(n) or not why_no_room(maps, n)]


def usual_room(maps: Maps, graphics: int) -> EmptyRoom:
    """What most maps with a tileset have. None of them has everything, but it goes together."""
    like = _maps_with(maps, graphics)
    fields = maps.map_fields

    def most(key: str) -> int:
        found = Counter(fields[key].read(game_map.properties) for game_map in like)
        return found.most_common(1)[0][0] if found else 0

    fills = Counter(game_map.fill_tile for game_map in like)
    plain = [tile for tile, _ in fills.most_common() if not why_no_fill(maps, graphics, tile)]
    if is_empty_kind(maps.session, graphics) and like[0].graphics != graphics:
        # Its tiles have nothing in common with those of other maps.
        flags = maps.tile_flags(graphics)
        plain = [t for t, flag in enumerate(flags)
                 if flag.walkable and not why_no_fill(maps, graphics, t)]  # fmt: skip
    made_for = colours_made_for(maps.session, graphics)
    palette = most("palette") if made_for is None else made_for
    return EmptyRoom(
        None, graphics, palette, most("song"), most("battleBackground"), (*plain, 0)[0]
    )


def why_no_fill(maps: Maps, graphics: int, tile: int) -> str:
    """Why a room cannot be full of a tile, or nothing."""
    flags = maps.tile_flags(graphics)[tile]
    if flags.trigger:
        return "This tile runs a door, chest or event, and there is none yet. Choose another"
    if flags.exit:
        return "This tile is an exit, so the party would leave at once. Choose another"
    return ""


def picture_of(maps: Maps, room: EmptyRoom) -> Scene:
    """The tileset of a room in its colours."""
    any_map = replace(maps.get(0), graphics=room.graphics, palette=room.palette)
    tiles = bytes([room.tile]) * FIELD_SIZE
    return Scene(maps, replace(any_map, layer1=tiles, layer2=None, objects=()))


def _maps_with(maps: Maps, graphics: int) -> list[GameMap]:
    """The maps with a tileset. An own one that has none yet is like the one it began as."""
    numbers = (n for n in range(maps.count) if maps.is_used(n))
    found = list(map(maps.get, numbers))
    like = tileset_like(maps.session, graphics)
    same = [game_map for game_map in found if game_map.graphics == graphics]
    return same or [game_map for game_map in found if game_map.graphics == like]


def _behind(maps: Maps, graphics: int) -> bytes:
    """A layer 2 of the tile that most maps with a tileset have there.

    The game needs one: without it, it shows the layer of another map. (Simulator)
    """
    found = Counter()
    for game_map in _maps_with(maps, graphics):
        found.update(game_map.layer2 or b"")
    return bytes([found.most_common(1)[0][0] if found else 0]) * FIELD_SIZE


class NewRooms:
    def __init__(self, editor: MapEditor, objects: ObjectEditor) -> None:
        self._maps = objects.maps
        self._session = objects.session
        self._editor = editor
        self._objects = objects
        self._tiles = ObjectTiles(objects.maps)
        self._battles = RandomBattles(objects.maps)

    def make(self, number: int, like: int, *, things: bool = False) -> None:
        """Copy the tiles, properties and weather of a map, and the things on it if wanted."""
        self._check(number)
        if things and (why := why_no_things(number, like)):
            raise DataError(why)
        layers = self._editor.layers(like)
        if LAYER1 not in layers:
            raise DataError("That map has no layout to copy")
        layers[LAYER1] = self._without_things(like, keep=things)
        layers.setdefault(LAYER2, _behind(self._maps, self._maps.get(like).graphics))
        with self._session.step("Make a new room", number):
            self._begin(number, self._session.entries("mapProperties")[like], layers)
            if things:
                self._objects.copy_all(number, like)
            else:
                self._objects.clear(number)
            for table in (EXTRAS, ROOMS):
                self._session.set_entry(table, number, self._session.entries(table)[like])
            self._battles.set_rate(number, self._battles.rate(like))
            self._battles.set_group(number, self._battles.group(like))

    def make_empty(self, number: int, room: EmptyRoom) -> None:
        """Fill a map with one tile, without anything on it and without random battles."""
        self._check(number)
        if why := why_no_fill(self._maps, room.graphics, room.tile):
            raise DataError(why)
        values = {
            "title": room.title or 0, "hideTitle": room.title is None,
            "graphics": room.graphics, "palette": room.palette, "song": room.song,
            "battleBackground": room.battle_scene, "fill": room.tile, "passableFill": 1,
            "npcPalette2": 1,
        }  # fmt: skip
        layers = {
            LAYER1: bytes([room.tile]) * FIELD_SIZE,
            LAYER2: _behind(self._maps, room.graphics),
        }
        with self._session.step("Make a new room", number):
            self._begin(number, bytes(_KEPT + 1), layers)
            self._objects.clear(number)
            for key, value in values.items():
                self._editor.set_property(number, key, int(value))
            self._editor.set_motion(number, _MOVES_ALONG)
            self._session.set_entry(EXTRAS, number, b"\0")
            self._battles.set_rate(number, 0)
            self._battles.set_group(number, 0)

    def _check(self, number: int) -> None:
        if why := why_no_room(self._maps, number):
            raise DataError(why)

    def _begin(self, number: int, properties: bytes, layers: Layers) -> None:
        """Give a map its properties and layouts of its own."""
        kept = self._session.entries("mapProperties")[number][_KEPT:]
        self._session.set_entry("mapProperties", number, properties[:_KEPT] + kept)
        for key in ("layoutMSB", "npcMSB"):
            self._editor.set_property(number, key, int(number >= HALF))
        table = "mapLayouts2" if number >= HALF else "mapLayouts1"
        for layer, key in ((LAYER1, "layout1"), (LAYER2, "layout2")):
            slot = self._editor.free_slot(table)
            if slot is None:
                raise DataError("This part of the game has no unused layout left")
            self._session.set_entry(table, slot, pack(layers[layer]))
            self._editor.set_property(number, key, slot)

    def _without_things(self, like: int, *, keep: bool) -> bytes:
        """The first layer, with tiles that run nothing where there is no door or chest."""
        game_map = self._maps.get(like)
        tiles, kept = bytearray(game_map.layer1), set()
        if keep:
            things = (item for item in game_map.objects if not isinstance(item, Npc))
            kept = {(item.x, item.y) for item in things}
        for cell, tile in self._tiles.emptying(game_map).items():
            if game_map.grid.place(cell) not in kept:
                tiles[cell] = tile
        return bytes(tiles)
