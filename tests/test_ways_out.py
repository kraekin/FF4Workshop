"""Leaving a room for a world map, with the game's own code for entering and leaving."""

from collections import deque

import pytest
from test_expansion import ready

from ff4workshop.model.maps import FIRST_WORLD_MAP, Chest, Door, Facing
from ff4workshop.project.session import Session
from ff4workshop.rom.space import WAYS_BACK
from ff4workshop.services import records
from ff4workshop.services.checks import Checks, about_way_out
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.object_editing import ObjectEditor
from ff4workshop.services.sample_edits import sample
from ff4workshop.services.test_sheet import load_sheets
from ff4workshop.services.testing import Testing
from ff4workshop.services.ways_out import entrances, is_near, remembered, ways_out

STEP_WORLD, STEP_ROOM = 0x009B63, 0x009A17
OVERWORLD, UNDERGROUND, MOON = (FIRST_WORLD_MAP + world for world in range(3))
KAIPO, BARON, TOROIA, MISTY_CAVE = 2, 0, 5, 108
OLD_KAIPO = (125, 104)


@pytest.fixture
def maps(session) -> Maps:
    return Maps(session)


@pytest.fixture
def things(maps) -> ObjectEditor:
    return ObjectEditor(maps, Events(maps), MapEditor(maps))


def doors(maps, number, to=None) -> list[Door]:
    found = [item for item in maps.get(number).objects if isinstance(item, Door)]
    return [door for door in found if to is None or door.to_map == to]


def entrance(maps, x, y, number=OVERWORLD) -> Door:
    return next(door for door in doors(maps, number) if (door.x, door.y) == (x, y))


def add_entrance(things, number, x, y, to) -> Door:
    door = things.add(number, Door, x, y)
    things.change(number, door, records.door(x, y, number, to, 15, 30, Facing.UP))
    return things.find(number, door)


class Party:
    """Walks through doors in a finished ROM."""

    def __init__(self, built: bytes) -> None:
        self.cpu = ready(built)
        for routine in (0x9021, 0x8B2B):  # The sound and the picture closing
            self.cpu.hooks[routine] = lambda cpu: cpu._rts("-", 0)

    def enter(self, number: int, x: int, y: int) -> int:
        """Step on an entrance of a world map. Return the room."""
        ram = self.cpu.ram
        ram[0x1700] = ram[0x1701] = ram[0x6FA] = number - FIRST_WORLD_MAP
        ram[0x172C] = ram[0x172D] = 0
        return self._step(STEP_WORLD, x, y)

    def door(self, x: int, y: int) -> int:
        """Step on a door in a room. Return the room or world it leads to."""
        return self._step(STEP_ROOM, x, y)

    def _step(self, routine: int, x: int, y: int) -> int:
        ram = self.cpu.ram
        ram[0x6A2], ram[0x6D6] = 0x80, 1
        ram[0x1706], ram[0x1707] = x, y
        self.cpu.call(routine)
        if ram[0x1700] < 3:
            return FIRST_WORLD_MAP + ram[0x1700]
        return ram[0x1702] + (256 if ram[0x1701] else 0)

    @property
    def place(self) -> tuple[int, int]:
        return self.cpu.ram[0x1706], self.cpu.ram[0x1707]


def comes_out(built: bytes, maps: Maps, number: int, x: int, y: int) -> set[tuple]:
    """Go in at an entrance, and out through every door to a world map."""
    party, found = Party(built), set()
    room = entrance(maps, x, y, number).to_map
    for way in doors(maps, room):
        if way.to_world is not None:
            assert party.enter(number, x, y) == room
            found.add((party.door(way.x, way.y), *party.place))
    return found


# The original game


def test_the_original_needs_no_help(session, maps):
    session.set_expanded(True)
    assert remembered(session) == []
    assert build_rom(session)[WAYS_BACK.start : WAYS_BACK.stop] == b"\xff" * len(WAYS_BACK)
    for number in (OVERWORLD, UNDERGROUND, MOON):
        for door in doors(maps, number):
            assert about_way_out(maps, number, door) == ""


# A second entrance


def test_a_second_entrance_leads_back_to_itself(session, maps, things):
    session.set_expanded(True)
    new = add_entrance(things, OVERWORLD, 117, 157, KAIPO)
    assert remembered(session) == [((0, 117, 157), KAIPO)]
    assert "but whoever comes in here comes out here again" in about_way_out(maps, OVERWORLD, new)
    built = build_rom(session)
    assert comes_out(built, maps, OVERWORLD, 117, 157) == {(OVERWORLD, 117, 157)}
    # The old one is as it was.
    old = {(OVERWORLD, 124, 104), (OVERWORLD, 125, 105), (OVERWORLD, 126, 104)}
    assert comes_out(built, maps, OVERWORLD, *OLD_KAIPO) == old
    assert about_way_out(maps, OVERWORLD, entrance(maps, *OLD_KAIPO)) == ""


def test_visiting_a_house_first(session, maps, things):
    session.set_expanded(True)
    add_entrance(things, OVERWORLD, 117, 157, KAIPO)
    party = Party(build_rom(session))
    party.enter(OVERWORLD, 117, 157)
    house = doors(maps, KAIPO)[0]
    assert party.door(house.x, house.y) == house.to_map
    ram = party.cpu.ram
    ram[0x1702], ram[0x172C] = KAIPO, 3  # An exit tile takes the last place off the way back.
    assert party.door(15, 31) == OVERWORLD and party.place == (117, 157)


def test_every_original_door_is_as_it_was(rom, session, maps, things):
    """Also with second entrances in the list, and also in dungeons with two ways out."""
    session.set_expanded(True)
    add_entrance(things, OVERWORLD, 117, 157, KAIPO)
    add_entrance(things, UNDERGROUND, 108, 82, 257)
    assert len(remembered(session)) == 2
    built, done = build_rom(session), 0
    original = Maps(Session.new(rom, "Original"))
    for number in (OVERWORLD, UNDERGROUND, MOON):
        for door in doors(original, number):
            before = comes_out(rom.data, original, number, door.x, door.y)
            assert comes_out(built, maps, number, door.x, door.y) == before, (number, door)
            done += len(before)
    assert done > 50


def test_an_entrance_that_is_made_again_elsewhere(session, maps, things):
    """Its old place is gone, so the doors of the town lead nowhere sensible."""
    session.set_expanded(True)
    things.delete(OVERWORLD, entrance(maps, *OLD_KAIPO))
    add_entrance(things, OVERWORLD, 117, 157, KAIPO)
    built = build_rom(session)
    assert comes_out(built, maps, OVERWORLD, 117, 157) == {(OVERWORLD, 117, 157)}


def test_what_is_left_alone(session, maps, things):
    session.set_expanded(True)
    # A cave to walk through, a town with exit tiles, and more tiles of the same town.
    add_entrance(things, OVERWORLD, 117, 157, MISTY_CAVE)
    add_entrance(things, OVERWORLD, 118, 157, TOROIA)
    add_entrance(things, OVERWORLD, 124, 103, KAIPO)
    assert ways_out(session, MISTY_CAVE) and not ways_out(session, TOROIA)
    assert remembered(session) == []


def test_the_original_size_says_so(session, maps, things):
    mist = doors(maps, OVERWORLD, 1)[0]
    checks = Checks(maps, Maps(Session.new(session.rom, "Original")))
    things.change(OVERWORLD, mist, records.door(mist.x, mist.y, OVERWORLD, 2, 15, 30, Facing.UP))
    problems = checks.all()
    assert [(p.x, p.y) for p in problems] == [(mist.x, mist.y)]
    assert "The way out of Kaipo leads to 124, 104, not back here" in problems[0].text
    session.set_expanded(True)
    assert checks.all() == []


# Moving


def test_the_way_out_moves_along(session, maps, things):
    town = entrance(maps, *OLD_KAIPO)
    assert things.move(OVERWORLD, town, 119, 107) == [KAIPO]
    out = {(OVERWORLD, 118, 107), (OVERWORLD, 119, 108), (OVERWORLD, 120, 107)}
    assert comes_out(build_rom(session), maps, OVERWORLD, 119, 107) == out
    assert session.undo_name == "Move door"
    assert session.undo() == OVERWORLD
    assert not session.is_dirty and session.undo_name is None


def test_nobody_comes_out_in_the_water(session, maps, things):
    grid, tiles = maps.get(OVERWORLD).grid, maps.get(OVERWORLD).layer1
    walkable = [flag.walkable for flag in maps.tile_flags(maps.get(OVERWORLD).graphics)]
    x, y = next(
        (x, y)
        for y in range(100, 200)
        for x in range(10, 200)
        if not any(walkable[tiles[grid.cell(x + dx, y + dy)]] for dx, dy in ((-1, 0), (0, 1)))
    )
    things.move(OVERWORLD, entrance(maps, *OLD_KAIPO), x, y)
    places = [way.to for way in ways_out(session, KAIPO)]
    assert places[:2] == [(0, x, y)] * 2
    # At the edge of the world too.
    things.move(OVERWORLD, entrance(maps, x, y), 0, 255)
    assert all(way.to == (0, 0, 255) for way in ways_out(session, KAIPO))


def test_a_town_of_several_tiles_moves_one_by_one(session, maps, things):
    tiles = [(door.x, door.y) for door in doors(maps, OVERWORLD, BARON)]
    assert len(tiles) == 4
    before = ways_out(session, BARON)
    for x, y in tiles[:-1]:
        assert things.move(OVERWORLD, entrance(maps, x, y), x, y + 20) == []
    assert ways_out(session, BARON) == before
    x, y = tiles[-1]
    assert things.move(OVERWORLD, entrance(maps, x, y), x, y + 20) == [BARON]
    for way in ways_out(session, BARON):
        assert way.to[0] == 0 and is_near(way.to, (0, x, y + 20))


def test_other_things_move_as_before(maps, things):
    chest = next(item for item in maps.get(KAIPO).objects if isinstance(item, Chest))
    assert things.move(KAIPO, chest, 3, 3) == []
    assert things.move(KAIPO, doors(maps, KAIPO)[0], 4, 3) == []


# The test sheet


@pytest.mark.parametrize(
    "name", ["coast", "ship", "move", "second", "underground"]
)  # fmt: skip
def test_the_sheet_says_what_happens(rom, name):
    maps = Maps(Session.new(rom, "Test"))
    sheets = load_sheets(Testing(maps, Events(maps)))
    check = next(c for sheet in sheets for c in sheet.checks if c.id == f"m7/{name}")
    edited = sample(maps.session, check.start["edit"])
    number, *start = check.start["tile"]
    old = {(e.place, e.to_map) for e in entrances(maps.session)}
    new = next(e for e in entrances(edited.session) if (e.place, e.to_map) not in old)
    x, y = new.place[1:]
    found = comes_out(build_rom(edited.session), edited, number, x, y)
    if name == "move":
        assert found == {(number, x - 1, y), (number, x, y + 1), (number, x + 1, y)}
    else:
        assert found == {(number, x, y)}
    if name in ("second", "move"):
        reached = walk(edited, number, tuple(start))
        assert (x, y) in reached
        assert name == "move" or OLD_KAIPO in reached


def walk(maps: Maps, number: int, start: tuple[int, int]) -> set[tuple[int, int]]:
    """Every tile that can be reached on foot within a few steps, without entering anything."""
    game_map = maps.get(number)
    flags, grid = maps.tile_flags(game_map.graphics), game_map.grid
    seen, waiting = {start}, deque([start])
    while waiting:
        x, y = waiting.popleft()
        if flags[game_map.layer1[grid.cell(x, y)]].trigger:
            continue
        for place in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            near = max(abs(place[0] - start[0]), abs(place[1] - start[1])) <= 10
            if near and place not in seen:
                if flags[game_map.layer1[grid.cell(*place)]].walkable:
                    seen.add(place)
                    waiting.append(place)
    return seen
