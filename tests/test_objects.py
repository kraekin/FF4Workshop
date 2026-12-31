"""Editing chests, doors, events and characters."""

from dataclasses import replace

import pytest

from ff4workshop.errors import DataError
from ff4workshop.model.maps import Chest, Door, EventTrigger, Facing, Npc
from ff4workshop.project.session import Session
from ff4workshop.services import records
from ff4workshop.services.characters import SAYS_LINE
from ff4workshop.services.checks import Checks
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom
from ff4workshop.services.extras import change_of, set_change, set_weather, weather_of
from ff4workshop.services.map_editing import LAYER1, MapEditor, Use
from ff4workshop.services.maps import Maps
from ff4workshop.services.new_rooms import NewRooms, usual_room
from ff4workshop.services.object_editing import ObjectEditor
from ff4workshop.services.object_tiles import CLOSED_CHEST, ObjectTiles
from ff4workshop.services.random_battles import RandomBattles
from ff4workshop.services.routes import Routes
from ff4workshop.services.weather import RAIN

KAIPO, MISTY_CAVE, DWARF_CASTLE = 2, 108, 265


@pytest.fixture
def maps(rom) -> Maps:
    return Maps(Session.new(rom, "Test"))


@pytest.fixture
def objects(maps) -> ObjectEditor:
    return ObjectEditor(maps, Events(maps), MapEditor(maps))


def of(maps, number, kind):
    return [item for item in maps.get(number).objects if isinstance(item, kind)]


def test_records_match_the_originals(maps):
    """Every original chest, door and event can be written from what the editor shows."""
    seen = set()
    for number in range(maps.count):
        for item in maps.get(number).objects:
            if isinstance(item, Chest):
                if item.gp is not None:
                    made = records.refill(item.raw, gp=item.gp)
                    if item.gp == 1000:
                        made = item.raw  # Stored in two ways.
                else:
                    guard = None if item.battle is None else (item.battle - 448) % 32
                    made = records.refill(item.raw, item=item.item, guard=guard)
                same = made == item.raw
            elif isinstance(item, Door) and item.to_map is None:
                same = item.raw == records.world_door(
                    item.x, item.y, item.to_world, item.to_x, item.to_y
                )
            elif isinstance(item, Door):
                place = (item.to_map, item.to_x, item.to_y, item.facing)
                same = item.raw == records.door(item.x, item.y, number, *place)
            elif isinstance(item, EventTrigger):
                same = item.raw == records.run_event(item.raw, item.script)
            else:
                continue
            seen.add(type(item))
            assert same, (number, item)
    assert seen == {Chest, Door, EventTrigger}


@pytest.mark.parametrize(
    ("asked", "held"),
    [(0, 0), (14, 10), (1270, 1270), (1500, 1270), (1900, 2000), (999999, 127000)],
)
def test_gp_in_chests(asked, held):
    assert records.nearest_gp(asked) == held
    assert records.chest(1, 1, gp=held)


@pytest.mark.parametrize(
    "make",
    [
        lambda: records.chest(1, 1, gp=15),
        lambda: records.chest(32, 1),
        lambda: records.chest(1, 1, guard=32),
        lambda: records.door(1, 1, 0, 256, 1, 1, Facing.UP),
        lambda: records.door(1, 1, 0, 0xFB, 1, 1, Facing.UP),
        lambda: records.world_door(1, 1, 3, 1, 1),
    ],
)
def test_impossible_records_are_refused(make):
    with pytest.raises(DataError):
        make()


@pytest.mark.parametrize("kind", [Chest, Door, EventTrigger, Npc])
@pytest.mark.parametrize("number", [KAIPO, MISTY_CAVE, DWARF_CASTLE])
def test_add_move_delete_and_undo(maps, objects, kind, number):
    before = maps.get(number)
    if kind is Npc and len(of(maps, number, Npc)) >= 12:
        with pytest.raises(DataError, match="12"):
            objects.add(number, kind, 3, 4)
        return
    item = objects.add(number, kind, 3, 4)
    assert isinstance(item, kind) and (item.x, item.y) == (3, 4)
    assert item in maps.get(number).objects
    assert len(maps.get(number).objects) == len(before.objects) + 1
    objects.move(number, item, 7, 8)
    moved = objects.find(number, item)
    assert (moved.x, moved.y) == (7, 8)
    objects.delete(number, moved)
    assert maps.get(number).objects == before.objects
    for _ in range(3):
        maps.session.undo()
    assert maps.get(number) == before
    assert not maps.session.changed_tables()


def test_chests_come_first(maps, objects):
    objects.add(KAIPO, Door, 1, 1)
    objects.add(KAIPO, Chest, 2, 2)
    kinds = [
        isinstance(item, Chest) for item in maps.get(KAIPO).objects if not isinstance(item, Npc)
    ]
    assert kinds == sorted(kinds, reverse=True)


def chest_counts(maps, half):
    """How the game counts chests: the next map's first number, less this one's."""
    first = [maps.session.entries("mapProperties")[n][12] for n in half]
    return [(b - a) % 256 for a, b in zip(first, first[1:], strict=False)]


def test_unedited_numbers_stay_as_they_are(maps, objects):
    for high in (False, True):
        objects.numbers.renumber(high)
    assert not maps.session.changed_tables()


def test_chest_numbers_follow_the_chests(maps, objects):
    was = chest_counts(maps, range(256))
    chest = objects.add(KAIPO, Chest, 2, 2)
    now = chest_counts(maps, range(256))
    assert now[KAIPO] == was[KAIPO] + 1
    assert now[:KAIPO] == was[:KAIPO] and now[KAIPO + 1 :] == was[KAIPO + 1 :]
    assert objects.numbers.of(KAIPO, chest) == sum(now[:KAIPO]) + chest.index
    assert objects.numbers.changed()
    objects.delete(KAIPO, chest)
    assert objects.numbers.changed() == []
    assert not maps.session.changed_tables()


def test_a_reserved_number_is_used_first(maps, objects):
    """Map 0xA6 has two numbers and no chests, so its first chest moves no other number."""
    objects.add(0xA6, Chest, 2, 2)
    assert objects.numbers.changed() == []


def test_too_many_chests(maps, objects):
    for _ in range(256 - 242 + 1):
        try:
            objects.add(KAIPO, Chest, 2, 2)
        except DataError as error:
            assert "256" in str(error)
            break
    else:
        pytest.fail("More chests than the game can remember")
    assert sum(chest_counts(maps, range(256))) < 256 + 1


def test_the_last_map_number_has_no_chests(maps, objects):
    with pytest.raises(DataError):
        objects.add(255, Chest, 1, 1)
    assert not maps.session.changed_tables()


def test_unknown_bits_survive(maps, objects):
    odd = [
        (n, item) for n in range(maps.count) for item in of(maps, n, Chest) if item.raw[3] == 0x10
    ]
    number, chest = odd[0]
    objects.move(number, chest, 5, 5)
    assert objects.find(number, chest).raw[3] == 0x10


def test_new_characters(maps, objects):
    room = next(
        n for n in range(256) if maps.is_used(n) and len(objects.list_users(n)) == 1
        and 0 < len(of(maps, n, Npc)) < 8
    )  # fmt: skip
    free = objects.characters.free(False)
    assert free == [124, 126, 146, 255]
    first = objects.add(room, Npc, 4, 4)
    assert first.number == free[0] and first.visible_at_start
    assert objects.characters.talk(first.number) == (0, None)
    for line, stored in ((2, b"\xff\x29"), (90, b"\xff\x01\x5a")):
        objects.characters.set_talk(first.number, SAYS_LINE, line, room)
        assert maps.session.entries("npcScript")[first.number] == stored
        assert objects.characters.talk(first.number) == (SAYS_LINE, line)
    for _ in free[1:]:
        objects.add(room, Npc, 5, 5)
    # When no number is left, the last character is placed once more.
    last = of(maps, room, Npc)[-1].number
    assert objects.add(room, Npc, 6, 6).number == last
    with pytest.raises(DataError):
        objects.characters.make_new(False, 0)


def test_talk_that_would_break(objects):
    with pytest.raises(DataError):
        objects.characters.set_talk(5, 255)
    with pytest.raises(DataError):
        objects.characters.set_talk(5, SAYS_LINE)


def test_shared_lists(maps, objects):
    assert objects.list_users(207) == [207, 209, 211, 212]
    objects.add(207, Npc, 1, 1)
    assert of(maps, 209, Npc) == of(maps, 207, Npc)
    objects.separate_list(209)
    assert objects.list_users(207) == [207, 211, 212]
    assert of(maps, 209, Npc) == of(maps, 207, Npc)
    objects.delete(209, of(maps, 209, Npc)[0])
    assert len(of(maps, 207, Npc)) == len(of(maps, 209, Npc)) + 1


def test_trigger_scripts_are_reused(maps, objects):
    first = objects.add(KAIPO, EventTrigger, 1, 1)
    second = objects.add(KAIPO, EventTrigger, 2, 1)
    assert first.script == second.script
    assert objects.event_of(first.script) == 0
    with pytest.raises(DataError):
        objects.script_for(255)


def test_paste(maps, objects):
    chest = of(maps, MISTY_CAVE, Chest)[0]
    copy = objects.paste(KAIPO, chest, MISTY_CAVE, 9, 9)
    assert (copy.x, copy.y, copy.item) == (9, 9, chest.item)
    door = next(d for d in of(maps, KAIPO, Door) if d.to_map is not None)
    with pytest.raises(DataError):
        objects.paste(DWARF_CASTLE, door, KAIPO, 1, 1)
    with pytest.raises(DataError):
        objects.paste(DWARF_CASTLE, of(maps, KAIPO, Npc)[0], KAIPO, 1, 1)


def test_way_back(maps, objects):
    door = next(d for d in of(maps, KAIPO, Door) if d.to_map is not None)
    back = objects.add_way_back(door, KAIPO, 10, 10)
    assert back in maps.get(door.to_map).objects
    assert back.to_map == KAIPO
    assert abs(back.to_x - door.x) + abs(back.to_y - door.y) == 1


def test_everything_survives_the_export(maps, objects):
    session = maps.session
    session.set_expanded(True)
    objects.add(KAIPO, Chest, 2, 2)
    objects.add(KAIPO, Door, 3, 2)
    objects.add(DWARF_CASTLE, EventTrigger, 3, 2)
    build_rom(session)  # Reads every table back.


def test_new_rooms(maps, objects):
    rooms = NewRooms(objects._editor, objects)
    before = maps.get(MISTY_CAVE)
    rooms.make(27, MISTY_CAVE)
    room = maps.get(27)
    assert maps.is_used(27) and room.objects == () and room.graphics == before.graphics
    flags = maps.tile_flags(room.graphics)
    assert not any(flags[tile].trigger for tile in room.layer1)
    assert [flags[t].walkable for t in room.layer1] == [
        flags[t].walkable or t == CLOSED_CHEST for t in before.layer1
    ]
    assert room.layer2 == before.layer2
    objects.add(27, Npc, 5, 5)
    assert objects.list_users(27) == [27]
    for _ in range(2):
        maps.session.undo()
    assert not maps.session.changed_tables()
    for number in (MISTY_CAVE, 253):
        with pytest.raises(DataError):
            rooms.make(number, KAIPO)


@pytest.mark.parametrize("number", [27, 297])
def test_empty_rooms(maps, objects, number):
    rooms = NewRooms(objects._editor, objects)
    for graphics in range(16):
        wanted = usual_room(maps, graphics)
        rooms.make_empty(number, wanted)
        room = maps.get(number)
        assert set(room.layer1) == {wanted.tile} == {room.fill_tile} and room.objects == ()
        assert len(set(room.layer2)) == 1 and room.fill_blocked and not room.translucent
        assert (room.graphics, room.palette, room.song) == (graphics, wanted.palette, wanted.song)
        assert room.title_hidden and maps.name(number) == f"New room (map {number})"
        assert RandomBattles(maps).rate(number) == 0
        assert objects._editor.uses(number, LAYER1) == [Use(number, LAYER1)]
        build_rom(maps.session)
        maps.session.undo()
        assert not maps.session.changed_tables()


def test_what_an_empty_room_cannot_be_full_of(maps, objects):
    rooms, usual = NewRooms(objects._editor, objects), usual_room(maps, 6)
    flags = maps.tile_flags(6)
    for what in ("trigger", "exit"):
        tile = next(i for i, one in enumerate(flags) if getattr(one, what))
        with pytest.raises(DataError):
            rooms.make_empty(27, replace(usual, tile=tile))
    with pytest.raises(DataError):
        rooms.make_empty(KAIPO, usual)
    assert not maps.session.changed_tables()


def test_a_new_room_has_the_weather_of_the_other_map(maps, objects):
    maps.session.set_expanded(True)
    set_weather(maps.session, KAIPO, RAIN)
    set_change(maps.session, KAIPO, 2)
    NewRooms(objects._editor, objects).make(27, KAIPO)
    assert (weather_of(maps.session, 27), change_of(maps.session, 27)) == (RAIN, 2)


def test_other_maps_stay_the_same(rom, maps, objects):
    original = Maps(Session.new(rom, "Original"))
    rooms = NewRooms(objects._editor, objects)
    rooms.make(297, KAIPO)
    rooms.make(27, MISTY_CAVE)
    assert maps.is_new(27) and maps.is_new(297) and not maps.is_new(KAIPO)
    objects.add(MISTY_CAVE, Chest, 5, 5)
    objects.add(MISTY_CAVE, Npc, 5, 6)
    for number in set(range(maps.count)) - {27, 297, MISTY_CAVE}:
        new, old = maps.get(number), original.get(number)
        assert (new.objects, new.layer1, new.layer2) == (old.objects, old.layer1, old.layer2)
        assert (new.name, maps.is_used(number)) == (old.name, original.is_used(number))


def test_floor_tiles(maps):
    tiles, cave = ObjectTiles(maps), maps.get(MISTY_CAVE)
    chest = of(maps, MISTY_CAVE, Chest)[0]
    moved = tiles.moving(cave, chest, 12, 20)
    assert moved[20 * 32 + 12] == CLOSED_CHEST
    assert moved[chest.y * 32 + chest.x] not in (CLOSED_CHEST, 0x77)
    assert tiles.moving(cave, chest, chest.x, chest.y) == {}
    flags, floor = maps.tile_flags(cave.graphics), cave.layer1.index(1)
    twin = tiles.placing(cave, EventTrigger, floor % 32, floor // 32)
    assert flags[twin[floor]].trigger
    assert tiles.placing(cave, Npc, 12, 20) == {}


def test_problems(rom, maps, objects):
    checks = Checks(maps, Maps(Session.new(rom, "Original")))
    assert checks.all() == []
    floor = next(
        i for i, t in enumerate(maps.get(KAIPO).layer1)
        if not maps.tile_flags(4)[t].trigger and i > 100
    )  # fmt: skip
    door = objects.add(KAIPO, Door, floor % 32, floor // 32)
    assert ["does nothing" in p.text for p in checks.on_map(maps.get(KAIPO))] == [True]
    real = of(maps, KAIPO, Door)[0]
    objects.move(KAIPO, door, real.x, real.y)
    assert {p.text[:10] for p in checks.on_map(maps.get(KAIPO))} == {"Two things"}
    objects.delete(KAIPO, objects.find(KAIPO, door))
    unused = records.door(real.x, real.y, KAIPO, 27, 1, 1, Facing.UP)
    objects.change(KAIPO, real, unused)
    assert "no layout" in checks.all()[0].text
    layer = maps.get(MISTY_CAVE).layer1
    wall = next(i for i, t in enumerate(layer) if not maps.tile_flags(14)[t].walkable)
    into = records.door(real.x, real.y, KAIPO, MISTY_CAVE, wall % 32, wall // 32, Facing.UP)
    objects.change(KAIPO, real, into)
    assert "into a wall" in checks.all()[0].text


def test_events_that_move_characters(maps, objects):
    dancer = next(npc for npc in of(maps, KAIPO, Npc) if npc.number == 82)
    assert objects.moved_by_events(KAIPO, dancer)
    assert not objects.moved_by_events(6, of(maps, 6, Npc)[7])


def test_ways_follow_new_doors(maps):
    routes = Routes(maps, Events(maps))
    editor = MapEditor(maps)
    objects = ObjectEditor(maps, Events(maps), editor)
    NewRooms(editor, objects).make(27, 14)
    before = routes.way_out(27)
    door = objects.add(KAIPO, Door, 5, 5)
    objects.change(KAIPO, door, records.door(5, 5, KAIPO, 27, 9, 9, Facing.UP))
    after = routes.way_out(27)
    assert after != before and after[-1] == (KAIPO, 5, 5)


def test_random_battles(maps):
    battles = RandomBattles(maps)
    assert battles.rate(KAIPO) == 0 and battles.rate(MISTY_CAVE) == 7
    names = battles.battles(battles.group(MISTY_CAVE), False)
    assert len(names) == 8 and sum(chance for _, chance in names) == 256
    battles.set_rate(MISTY_CAVE, 255)
    battles.set_group(MISTY_CAVE, 79)
    for bad in (lambda: battles.set_rate(0, 256), lambda: battles.set_group(0, 80)):
        with pytest.raises(DataError):
            bad()
    build_rom(maps.session)
