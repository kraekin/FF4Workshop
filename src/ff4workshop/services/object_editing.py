"""Adding, moving, copying, changing and deleting the things on a map."""

from ff4workshop.errors import DataError
from ff4workshop.model.maps import (
    FIRST_WORLD_MAP,
    HALF,
    Chest,
    Door,
    EventTrigger,
    Facing,
    MapObject,
    Npc,
    is_high,
    world_of,
)
from ff4workshop.model.scripts import Choice, read_choices, write_choices
from ff4workshop.services import records
from ff4workshop.services.characters import Characters
from ff4workshop.services.chest_numbers import ChestNumbers
from ff4workshop.services.events import Events
from ff4workshop.services.game_triggers import GAME_TRIGGERS
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps, trigger_table
from ff4workshop.services.painting import LAYER1
from ff4workshop.services.records import CHEST, NpcRecord
from ff4workshop.services.routes import beside
from ff4workshop.services.ways_out import Entrance, WayOut, following

MOST_CHARACTERS = 12
"""The game has memory for twelve characters on a map. (InitNPCs, ReloadNPCs)"""
NAMES = {Chest: "chest", Door: "door", EventTrigger: "event", Npc: "character"}
_FIRST_GUARD = 448
"""The battles that guard chests, 32 for each side. (OpenTreasure)"""


class ObjectEditor:
    def __init__(self, maps: Maps, events: Events, editor: MapEditor) -> None:
        self.maps = maps
        self.session = maps.session
        self._editor = editor
        self._events = events
        self.characters = Characters(maps, events)
        self.numbers = ChestNumbers(maps.session)
        self.npc_record = NpcRecord(maps.session.schema)

    def find(self, number: int, like: MapObject) -> MapObject | None:
        """The thing that is now in the place in the list that another one had."""
        same = [o for o in self.maps.get(number).objects if isinstance(o, Npc) == _is_npc(like)]
        return same[like.index] if like.index < len(same) else None

    # Adding and deleting

    def add(self, number: int, kind: type[MapObject], x: int, y: int) -> MapObject:
        """Add something plain, to be changed afterwards."""
        self._check_kind(number, kind)
        if kind is Npc:
            return self._add_npc(number, x, y)
        if kind is Chest:
            record = records.chest(x, y, item=records.FIRST_ITEM)
        elif kind is Door:
            target, to = self.start_of_door(number, x, y)
            record = records.door(x, y, number, target, *to, Facing.DOWN)
        else:
            with self.session.step("Add event", number):
                record = records.event(x, y, self.script_for(0), number)
                return self._add_record(number, record, "event")
        return self._add_record(number, record, NAMES[kind])

    def paste(self, number: int, item: MapObject, from_map: int, x: int, y: int) -> MapObject:
        """Put a copy of something on a map."""
        records.check_place(x, y, number)
        self._check_kind(number, type(item))
        if isinstance(item, Npc):
            if (item.number >= HALF) != (self.maps.npc_list(number) >= HALF):
                raise DataError(
                    "Characters of the overworld maps cannot be used underground or on the moon, "
                    "or the other way round"
                )
            record = self.npc_record.change(item.raw, x=x, y=y)
            return self._add_npc_record(number, record, "Paste character")
        if isinstance(item, Door):
            if item.to_map is None and world_of(number) is not None:
                raise DataError("A door on a world map cannot lead to a world map")
            if item.to_map is not None and is_high(number) != is_high(from_map):
                raise DataError("This door leads to a map that cannot be reached from here")
        record = records.at(item.raw, x, y, number)
        return self._add_record(number, record, NAMES[type(item)], "Paste")

    @staticmethod
    def _check_kind(number: int, kind: type[MapObject]) -> None:
        if world_of(number) is not None and kind in (Chest, Npc):
            raise DataError(f"The game cannot have a {NAMES[kind]} on a world map")

    def start_of_door(self, number: int, x: int, y: int) -> tuple[int, tuple[int, int]]:
        """Where a new door leads, until something else is chosen."""
        if world_of(number) is None:
            return number, (x, y)
        for item in self.maps.get(number).objects:
            if isinstance(item, Door) and item.to_map is not None:
                return item.to_map, (item.to_x, item.to_y)
        return (HALF if is_high(number) else 0), (0, 0)

    def _add_record(self, number: int, record: bytes, what: str, verb: str = "Add") -> MapObject:
        found = self._records(number)
        # Chests come first, because their place in the list is their number.
        place = sum(old[2] == CHEST for old in found) if record[2] == CHEST else len(found)
        found.insert(place, record)
        with self.session.step(f"{verb} {what}", number):
            self._store(number, found)
        return self.maps.get(number).objects[place]

    def delete(self, number: int, item: MapObject) -> None:
        with self.session.step(f"Delete {NAMES[type(item)]}", number):
            if isinstance(item, Npc):
                found = self._npcs(number)
                del found[item.index]
                self._store_npcs(number, found)
            else:
                found = self._records(number)
                del found[item.index]
                self._store(number, found)

    # Changing

    def move(self, number: int, item: MapObject, x: int, y: int) -> list[int]:
        """Move something. Return the maps whose ways out moved along with an entrance."""
        if isinstance(item, Npc):
            self.change(number, item, self.npc_record.change(item.raw, x=x, y=y), "Move")
            return []
        record = records.at(item.raw, x, y, number)
        world, found = world_of(number), []
        if world is not None and isinstance(item, Door):
            found = following(self.session, Entrance((world, item.x, item.y), item.to_map))
        with self.session.step(f"Move {NAMES[type(item)]}", number):
            self.change(number, item, record, "Move")
            for way in found:
                self._lead_out(way, x + way.to[1] - item.x, y + way.to[2] - item.y, (x, y))
        return sorted({way.map for way in found})

    def _lead_out(self, way: WayOut, x: int, y: int, entrance: tuple[int, int]) -> None:
        """Make a way out lead to another place, or onto the entrance if nobody can stand there."""
        world = self.maps.get(FIRST_WORLD_MAP + way.to[0])
        possible = world.grid.contains(x, y)
        if possible:
            flags = self.maps.tile_flags(world.graphics)[world.layer1[world.grid.cell(x, y)]]
            possible = flags.walkable and not flags.trigger
        if not possible:
            x, y = entrance
        found = self._records(way.map)
        found[way.index] = found[way.index][:3] + bytes((x, y))
        self._store(way.map, found)

    def change(self, number: int, item: MapObject, record: bytes, verb: str = "Change") -> None:
        """Replace a record. It keeps its place, so a chest stays a chest."""
        with self.session.step(f"{verb} {NAMES[type(item)]}", number):
            if isinstance(item, Npc):
                found = self._npcs(number)
                found[item.index] = record
                self._store_npcs(number, found)
                return
            found = self._records(number)
            if (found[item.index][2] == CHEST) != (record[2] == CHEST):
                raise DataError("A chest cannot become something else")
            found[item.index] = record
            self._store(number, found)

    def make_someone_new(self, number: int, npc: Npc) -> None:
        """Give a character a number of its own, so that it changes on this map only."""
        with self.session.step("Make a new character", number):
            who = self.characters.make_copy(npc.number, number)
            self.change(number, npc, self.npc_record.of(who, npc.raw))

    def moved_by_events(self, number: int, npc: Npc) -> bool:
        """Whether an event moves this character or a later one by its place in the list."""
        game_map = self.maps.get(number)
        found = (
            step
            for script in self._events.on_map(game_map)
            for clause in script.clauses
            for outer in self._events.steps(clause.event, game_map)
            for step in (outer, *outer.children)
        )
        return any(step.npc is not None and step.npc >= npc.index for step in found)

    def add_way_back(self, door: Door, from_map: int, x: int, y: int) -> MapObject:
        """Add a door at x, y on the map a door leads to, that leads back to it."""
        if (world := world_of(from_map)) is not None:
            # The game itself puts the party back on the entrance.
            record = records.world_door(x, y, world, door.x, door.y)
            return self._add_record(door.to_map, record, "way back")
        target = door.to_map if door.to_world is None else FIRST_WORLD_MAP + door.to_world
        game_map = self.maps.get(from_map)
        npcs = {(npc.x, npc.y) for npc in game_map.objects if isinstance(npc, Npc)}
        to_x, to_y, facing = beside(self.maps, game_map, door.x, door.y, npcs)
        away = Facing((facing.value + 2) % 4)
        record = records.door(x, y, target, from_map, to_x, to_y, away)
        return self._add_record(target, record, "way back")

    # Tiles under things

    def layout_is_own(self, number: int) -> bool:
        """Whether no other map or layer shows this map's first layer."""
        return len(self._editor.uses(number, LAYER1)) == 1

    def set_tiles(self, number: int, cells: dict[int, int]) -> None:
        self._editor.set_cells(number, LAYER1, cells)

    # Events that a trigger runs

    def event_of(self, script: int) -> int | None:
        """The event of a trigger script that always runs the same one, or None."""
        choices = read_choices(self.session.entries("triggerScript")[script])
        return choices[0].event if choices and not choices[0].conditions else None

    def script_for(self, event: int) -> int:
        """A trigger script that always runs an event. Makes one if there is none."""
        return self.script_with(write_choices([Choice(event)]))

    def script_with(self, data: bytes) -> int:
        """A trigger script with this content. Fills an unused one if there is none.

        Those that the program runs by itself stay out of it, or a tile would change with them.
        """
        scripts = self.session.entries("triggerScript")
        free = None
        # The game finds the end of a script by looking at the next one, so the last is no use.
        for index in range(len(scripts) - 1):
            if index in GAME_TRIGGERS:
                continue
            if scripts[index] == data:
                return index
            if not scripts[index] and free is None:
                free = index
        if free is None:
            raise DataError("The game has no unused trigger script left")
        with self.session.step("Add trigger script"):
            self.session.separate("triggerScript", free)
            self.session.set_entry("triggerScript", free, data)
        return free

    # Lists of characters, which maps can share

    def list_users(self, number: int) -> list[int]:
        """The used maps that show the same characters, including this one."""
        wanted = self.maps.npc_list(number)
        return [
            other
            for other in range(self.maps.count)
            if self.maps.npc_list(other) == wanted and (other == number or self.maps.is_used(other))
        ]

    def separate_list(self, number: int) -> None:
        """Give a map its own list of characters."""
        with self.session.step("Separate characters", number):
            data = self.session.entries("npcProperties")[self.maps.npc_list(number)]
            self._take_list(number, data)

    def clear(self, number: int) -> None:
        """Take everything off a map, without changing maps it shares characters with."""
        with self.session.step("Clear map", number):
            self._store(number, [])
            self._take_list(number, b"\0")

    def copy_all(self, number: int, like: int) -> None:
        """Give a map its own copies of everything on another one on the same side."""
        with self.session.step("Copy everything", number):
            self._store(number, self._records(like))
            data = self.session.entries("npcProperties")[self.maps.npc_list(like)]
            high = int(self.maps.npc_list(like) >= HALF)
            self._editor.set_property(number, "npcMSB", high)
            self._take_list(number, data or b"\0")

    def _take_list(self, number: int, data: bytes) -> None:
        """Use a free list of characters for a map, and fill it."""
        taken = {self.maps.npc_list(other) for other in range(self.maps.count)}
        count = len(self.session.entries("npcProperties"))
        side = range(HALF, count) if self.maps.npc_list(number) >= HALF else range(HALF)
        free = next((index for index in side if index not in taken), None)
        if free is None:
            raise DataError("This part of the game has no unused list of characters left")
        self.session.separate("npcProperties", free)
        self.session.set_entry("npcProperties", free, data)
        self._editor.set_property(number, "npc", free % HALF)

    def _add_npc(self, number: int, x: int, y: int) -> MapObject:
        records.check_place(x, y)
        here = self.maps.characters(number)
        self._check_count(here)
        high = self.maps.npc_list(number) >= HALF
        with self.session.step("Add character", number):
            if self.characters.free(high):
                sprite = here[-1].sprite if here else self.characters.sprite(1 + HALF * high)
                who = self.characters.make_new(high, sprite)
            elif here:
                who = here[-1].number
            else:
                who = 1 + HALF * high
            blank = self.npc_record.of(who, bytes(4))
            down = Facing.DOWN.value
            record = self.npc_record.change(blank, x=x, y=y, direction=down, reaction=1, speed=1)
            return self._add_npc_record(number, record, "Add character")

    def _add_npc_record(self, number: int, record: bytes, name: str) -> MapObject:
        found = self._npcs(number)
        self._check_count(found)
        with self.session.step(name, number):
            self._store_npcs(number, [*found, record])
        return self.maps.characters(number)[-1]

    @staticmethod
    def _check_count(found: list) -> None:
        if len(found) >= MOST_CHARACTERS:
            raise DataError(f"A map can have at most {MOST_CHARACTERS} characters")

    # Storing

    def _records(self, number: int) -> list[bytes]:
        table, index = trigger_table(number)
        data = self.session.entries(table)[index]
        return [data[at : at + 5] for at in range(0, len(data) - 4, 5)]

    def _store(self, number: int, found: list[bytes]) -> None:
        table, index = trigger_table(number)
        before = sum(record[2] == CHEST for record in self._records(number))
        self.session.separate(table, index)
        self.session.set_entry(table, index, b"".join(found))
        if sum(record[2] == CHEST for record in found) != before:
            self.numbers.renumber(number >= HALF)

    def _npcs(self, number: int) -> list[bytes]:
        return [npc.raw for npc in self.maps.characters(number)]

    def _store_npcs(self, number: int, found: list[bytes]) -> None:
        index = self.maps.npc_list(number)
        # Lists that look the same can share their bytes without being the same list.
        self.session.separate("npcProperties", index)
        self.session.set_entry("npcProperties", index, b"".join(found) + b"\0")


def _is_npc(item: MapObject) -> bool:
    return isinstance(item, Npc)


def counterpart(
    item: MapObject, before: tuple[MapObject, ...], after: tuple[MapObject, ...]
) -> MapObject | None:
    """What a thing on a map is after a change, or None if it is gone."""
    old, new = ([o for o in all_ if _is_npc(o) == _is_npc(item)] for all_ in (before, after))
    if len(old) == len(new):
        # Nothing was added or removed, so it is still in the same place in the list.
        same = new[item.index]
        return same if type(same) is type(item) else None
    return next((o for o in new if type(o) is type(item) and o.raw == item.raw), None)


def guard_battle(guard: int, high: bool) -> int:
    """The battle that a chest's guard number means."""
    return _FIRST_GUARD + guard + (records.GUARDS if high else 0)
