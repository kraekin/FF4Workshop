"""Finding the way into a map, so that its exits lead somewhere sensible."""

from collections import deque
from collections.abc import Iterator
from operator import is_

from ff4workshop.model.maps import Door, Facing, GameMap
from ff4workshop.services.events import Events
from ff4workshop.services.maps import Maps

FIRST_WORLD = 0xFB
_HALF = 256
_FIRST_MOON_MAP = 352
_SOURCES = (
    "mapProperties", "mapTriggers1", "mapTriggers2", "worldTriggers1", "worldTriggers2",
    "worldTriggers3", "npcProperties", "npcScript", "triggerScript", "eventScript",
)  # fmt: skip
_AROUND = (
    (0, 1, Facing.UP),
    (-1, 0, Facing.RIGHT),
    (1, 0, Facing.LEFT),
    (0, -1, Facing.DOWN),
)


Way = tuple[tuple[int, int, int], ...]


class Routes:
    def __init__(self, maps: Maps, events: Events) -> None:
        self._maps = maps
        self._events = events
        self._found: dict[int, Way] | None = None
        self._read_from: tuple = ()

    @property
    def _ways(self) -> dict[int, Way]:
        """The ways to every map. An edit makes new entries, so old ways are noticed."""
        source = tuple(self._maps.session.entries(key) for key in _SOURCES)
        if self._found is None or not all(map(is_, source, self._read_from)):
            self._found, self._read_from = self._find_ways(), source
        return self._found

    def _find_ways(self) -> dict[int, Way]:
        """For each map that can be reached, the doors taken to get there.

        Doors come first. A map with no door to it is entered by an event instead.
        """
        ways: dict[int, Way] = {}
        by_door: deque[int] = deque()
        by_event: deque[int] = deque()

        def reach(target: int, way: Way) -> None:
            if target < self._maps.count and target not in ways:
                ways[target] = way
                by_door.append(target)

        session = self._maps.session
        for world, key in enumerate(("worldTriggers1", "worldTriggers2", "worldTriggers3")):
            table = session.entries(key)
            for index in range(len(table)):
                x, y, target, _, _ = table[index]
                if target < FIRST_WORLD:
                    reach(target + (_HALF if world else 0), ((FIRST_WORLD + world, x, y),))
        # What is left is entered only by cutscenes. Start with maps no door leads to.
        doors = {number: self._doors(number) for number in range(self._maps.count)}
        targets = {target for found in doors.values() for _, _, target in found}
        rest = deque(sorted(filter(self._maps.is_used, doors), key=targets.__contains__))
        while by_door or by_event or rest:
            if by_door:
                number = by_door.popleft()
                by_event.append(number)
                for x, y, target in doors[number]:
                    reach(target, (*ways[number], (number & 0xFF, x, y)))
            elif by_event:
                number = by_event.popleft()
                for x, y, target in self._event_targets(number):
                    reach(target, (*ways[number], (number & 0xFF, x, y)))
            else:
                number = rest.popleft()
                reach(number, (self._outside(number),))  # Does nothing if already reached.
        return ways

    def _doors(self, number: int) -> list[tuple[int, int, int]]:
        objects = self._maps.get(number).objects
        return [
            (item.x, item.y, item.to_map)
            for item in objects
            if isinstance(item, Door) and item.to_map is not None
        ]

    def _outside(self, number: int) -> tuple[int, int, int]:
        """The first way into any map of the same world."""
        world = 0 if number < _HALF else 1 if number < _FIRST_MOON_MAP else 2
        table = self._maps.session.entries(f"worldTriggers{world + 1}")
        x, y = next(table[i][:2] for i in range(len(table)) if table[i][2] < FIRST_WORLD)
        return FIRST_WORLD + world, x, y

    def _event_targets(self, number: int) -> Iterator[tuple[int, int, int]]:
        for script in self._events.on_map(self._maps.get(number)):
            for clause in script.clauses:
                for command in self._events.commands(clause.event):
                    if command.key == "map" and command.data[1] < FIRST_WORLD:
                        high = _HALF if command.data[4] & 0x80 else 0
                        yield script.source.x, script.source.y, command.data[1] + high

    def way_out(self, number: int) -> Way:
        return self._ways.get(number) or (self._outside(number),)


def beside(
    maps: Maps, game_map: GameMap, x: int, y: int, avoid: set[tuple[int, int]]
) -> tuple[int, int, Facing]:
    """A walkable tile next to another, and the direction to face it."""
    flags = maps.tile_flags(game_map.graphics)
    for allow_level in ("upper", "lower"):
        for dx, dy, facing in _AROUND:
            nx, ny = x + dx, y + dy
            if not (0 <= nx < 32 and 0 <= ny < 32) or (nx, ny) in avoid:
                continue
            tile = flags[game_map.layer1[ny * 32 + nx]]
            if getattr(tile, allow_level) and not tile.trigger:
                return nx, ny, facing
    # Shop keepers stand behind a counter, two tiles away.
    for dx, dy, facing in _AROUND:
        nx, ny = x + dx * 2, y + dy * 2
        if 0 <= nx < 32 and 0 <= ny < 32 and flags[game_map.layer1[ny * 32 + nx]].walkable:
            between = flags[game_map.layer1[(y + dy) * 32 + x + dx]]
            if between.through:
                return nx, ny, facing
    return x, y, Facing.DOWN
