"""Finding edits that would go wrong in the game."""

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass

from ff4workshop.model.maps import Chest, Door, GameMap, MapObject, Npc
from ff4workshop.services.chest_numbers import ChestNumbers
from ff4workshop.services.maps import Maps
from ff4workshop.services.scene import CELLS

_NAMES = {Chest: "chest", Door: "door"}
_TABLES = (
    "mapProperties", "mapLayouts1", "mapLayouts2", "mapTileProperties",
    "mapTriggers1", "mapTriggers2", "npcProperties",
)  # fmt: skip
BARE = "This tile runs a door, chest or event, but there is none here"


@dataclass(frozen=True)
class Problem:
    map: int
    x: int
    y: int
    text: str


class Checks:
    """Compares with the original game, because it has oddities of its own."""

    def __init__(self, maps: Maps, original: Maps) -> None:
        self._maps = maps
        self._original = original
        self._known: dict[int, set[Problem]] = {}
        self.told_about: tuple[int, ...] = ()
        """The maps from moved_chests() that the user knows about."""

    def on_map(self, game_map: GameMap) -> list[Problem]:
        """What is wrong with a map that was not wrong in the original."""
        found = list(_problems(self._maps, game_map))
        if found:
            number = game_map.number
            if number not in self._known:
                self._known[number] = set(_problems(self._original, self._original.get(number)))
            found = [problem for problem in found if problem not in self._known[number]]
        return found

    def all(self) -> list[Problem]:
        """Check every map that is used."""
        if not set(_TABLES) & set(self._maps.session.changed_tables()):
            return []
        return [
            problem
            for number in range(self._maps.count)
            if self._maps.is_used(number)
            for problem in self.on_map(self._maps.get(number))
        ]

    def moved_chests(self) -> list[int]:
        """Maps whose chests have new numbers, so that old saves mix up the opened ones."""
        return ChestNumbers(self._maps.session).changed()


def _problems(maps: Maps, game_map: GameMap) -> Iterator[Problem]:
    if game_map.layer1 is None:
        return
    flags = maps.tile_flags(game_map.graphics)
    runs = {tile for tile, flag in enumerate(flags) if flag.trigger}
    things = [item for item in game_map.objects if not isinstance(item, Npc)]
    count = Counter((item.x, item.y) for item in things)
    for cell, tile in enumerate(game_map.layer1):
        if tile in runs and (cell % CELLS, cell // CELLS) not in count:
            yield Problem(game_map.number, cell % CELLS, cell // CELLS, BARE)
    for item in things:
        text = _wrong_place(game_map, item, runs, count)
        if text is None and isinstance(item, Door) and item.to_map is not None:
            text = _wrong_door(maps, item)
        if text:
            yield Problem(game_map.number, item.x, item.y, text)


def _wrong_place(game_map: GameMap, item: MapObject, runs: set[int], count: Counter) -> str | None:
    name = _NAMES.get(type(item), "event")
    if item.x >= CELLS or item.y >= CELLS:
        return f"This {name} is not on the map"
    if game_map.layer1[item.y * CELLS + item.x] not in runs:
        return f"This {name} does nothing, because the tile under it does not run anything"
    if count[item.x, item.y] > 1:
        return "Two things are on this tile. The game only finds the first one"
    return None


def _wrong_door(maps: Maps, door: Door) -> str | None:
    if door.to_map >= maps.count or not maps.is_used(door.to_map):
        return "This door leads to a map that has no layout"
    target = maps.get(door.to_map)
    if door.to_x >= CELLS or door.to_y >= CELLS:
        return "This door leads to a place that is not on the map"
    tile = target.layer1[door.to_y * CELLS + door.to_x]
    if not maps.tile_flags(target.graphics)[tile].walkable:
        return "This door leads into a wall"
    return None
