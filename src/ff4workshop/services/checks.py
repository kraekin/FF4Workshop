"""Finding edits that would go wrong in the game."""

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass

from ff4workshop.model.maps import (
    FIRST_WORLD_MAP,
    Chest,
    Door,
    EventTrigger,
    GameMap,
    MapObject,
    Npc,
    world_of,
)
from ff4workshop.services.chest_numbers import ChestNumbers
from ff4workshop.services.events import Events
from ff4workshop.services.maps import WORLD_LAYOUTS, Maps
from ff4workshop.services.ways_out import Entrance, leads_elsewhere

_NAMES = {Chest: "chest", Door: "door"}
_TABLES = (
    "mapProperties", "mapLayouts1", "mapLayouts2", "mapTileProperties",
    "mapTriggers1", "mapTriggers2", "npcProperties", "worldTileProperties", "worldTriggers",
    *WORLD_LAYOUTS,
)  # fmt: skip
NEEDS_ROOM = (
    "This event shows text or starts a battle, which the game can only do inside a room. "
    "Choose another event"
)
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
            for number in self._maps.numbers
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
    marks = game_map.layer1.translate(bytes(tile in runs for tile in range(256)))
    cell = marks.find(1)
    while cell >= 0:
        place = game_map.grid.place(cell)
        if place not in count:
            yield Problem(game_map.number, *place, BARE)
        cell = marks.find(1, cell + 1)
    for item in things:
        text = _wrong_place(game_map, item, runs, count)
        if text is None and isinstance(item, Door):
            text = _wrong_door(maps, item)
            if text is None and not maps.session.expanded:
                text = about_way_out(maps, game_map.number, item) or None
        if text:
            yield Problem(game_map.number, item.x, item.y, text)
    if game_map.world is not None:
        yield from _wrong_events(maps, game_map)


def _wrong_place(game_map: GameMap, item: MapObject, runs: set[int], count: Counter) -> str | None:
    name = _NAMES.get(type(item), "event")
    if not game_map.grid.contains(item.x, item.y):
        return f"This {name} is not on the map"
    if game_map.layer1[game_map.grid.cell(item.x, item.y)] not in runs:
        return f"This {name} does nothing, because the tile under it does not run anything"
    if count[item.x, item.y] > 1:
        return "Two things are on this tile. The game only finds the first one"
    return None


def _wrong_events(maps: Maps, game_map: GameMap) -> Iterator[Problem]:
    """Events of a world map that would leave a broken picture behind."""
    if not any(isinstance(item, EventTrigger) for item in game_map.objects):
        return
    events = Events(maps)
    for script in events.on_map(game_map):
        if any(events.needs_room(clause.event) for clause in script.clauses):
            yield Problem(game_map.number, script.source.x, script.source.y, NEEDS_ROOM)


def about_way_out(maps: Maps, number: int, door: Door) -> str:
    """What to know about leaving a room, if its doors lead to another entrance than this one."""
    world = world_of(number)
    if world is None or door.to_map is None:
        return ""
    place = leads_elsewhere(maps.session, Entrance((world, door.x, door.y), door.to_map))
    if place is None:
        return ""
    room = f"The way out of {maps.name(door.to_map)} leads to {place[1]}, {place[2]}"
    if maps.session.expanded:
        return f"{room}, but whoever comes in here comes out here again."
    return (
        f"{room}, not back here. The expanded 2 MB ROM solves this. See File > ROM size and "
        "free space"
    )


def _wrong_door(maps: Maps, door: Door) -> str | None:
    number = door.to_map if door.to_world is None else FIRST_WORLD_MAP + door.to_world
    if not maps.exists(number) or not maps.is_used(number):
        return "This door leads to a map that has no layout"
    target = maps.get(number)
    if not target.grid.contains(door.to_x, door.to_y):
        return "This door leads to a place that is not on the map"
    tile = target.layer1[target.grid.cell(door.to_x, door.to_y)]
    if not maps.tile_flags(target.graphics)[tile].walkable:
        return "This door leads into a wall"
    return None
