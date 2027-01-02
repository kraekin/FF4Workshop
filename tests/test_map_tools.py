"""The parts behind the map tools: rooms of any size, ready-made things, groups and copies."""

import json
import random
from collections import defaultdict
from importlib import resources

import pytest

from ff4workshop.errors import DataError
from ff4workshop.model.maps import FIELD, Chest, Npc
from ff4workshop.project.session import Session
from ff4workshop.services import painting
from ff4workshop.services.carrying import Carried
from ff4workshop.services.checks import Checks
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom
from ff4workshop.services.map_areas import room_area, tile_around
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.new_rooms import HALF, NewRooms, free_rooms, why_no_things
from ff4workshop.services.object_editing import ObjectEditor
from ff4workshop.services.object_groups import count_of, in_order, kept_on_map, moved
from ff4workshop.services.object_tiles import ObjectTiles
from ff4workshop.services.painting import LAYER1, LAYER2, Pattern
from ff4workshop.services.ready_made import ReadyMade
from ff4workshop.services.room_styles import check, dragged, learn, sized
from ff4workshop.services.stamps import StampLibrary

MIST, TOWER, EBLAN, FREE, FREE_HIGH = 1, 53, 94, 27, 297
SAMPLE = Pattern(4, 3, ((None, bytes(range(12))),))
BORDER = (1, 1, 2, 1)


@pytest.fixture
def maps(rom):
    return Maps(Session.new(rom, "Test"))


@pytest.fixture
def objects(maps):
    return ObjectEditor(maps, Events(maps), MapEditor(maps))


# Rooms of any size


def test_a_room_repeats_its_walls_and_floor():
    assert sized(SAMPLE, BORDER, 4, 3) == SAMPLE
    room = sized(SAMPLE, BORDER, 6, 5).layers[0][1]
    assert [list(room[row * 6 : row * 6 + 6]) for row in range(5)] == [
        [0, 1, 1, 1, 2, 3], *[[4, 5, 5, 5, 6, 7]] * 3, [8, 9, 9, 9, 10, 11],
    ]  # fmt: skip


@pytest.mark.parametrize("border", ((1, 1, 1, 1), (-1, 1, 4, 1), (1, 1, 2, 2)))
def test_walls_that_do_not_fit_are_refused(border):
    with pytest.raises(DataError):
        check(SAMPLE, border)


def test_a_dragged_room_is_never_too_small_and_stays_on_the_map():
    assert dragged((5, 5), (5, 5), SAMPLE, FIELD) == (5, 5, 4, 3)
    assert dragged((5, 5), (14, 9), SAMPLE, FIELD) == (5, 5, 10, 5)
    assert dragged((14, 9), (5, 5), SAMPLE, FIELD) == (5, 5, 10, 5)
    assert dragged((31, 31), (31, 31), SAMPLE, FIELD) == (28, 29, 4, 3)
    assert dragged((0, 0), (0, 0), SAMPLE, FIELD) == (0, 0, 4, 3)


def test_learning_a_room_that_has_furniture():
    rng = random.Random(4)
    for _ in range(50):
        walls = tuple(rng.randrange(0, 4) for _ in range(4))
        left, top, right, bottom = walls
        size = left + 1 + right, top + 1 + bottom
        # Each tile of the walls is another one. The floor is 127.
        tiles = bytearray(range(size[0] * size[1]))
        tiles[top * size[0] + left] = 127
        sample = Pattern(*size, ((None, bytes(tiles)),))
        width, height = size[0] + 7, size[1] + 7
        room = bytearray(sized(sample, walls, width, height).layers[0][1])
        # A table in the middle, and a door in each wall.
        for x in range(2):
            room[(top + 3) * width + left + 3 + x] = 120
        if top:
            room[left + 2] = 121
        layer = painting.paint(
            {LAYER1: bytes(1024)}, Pattern(width, height, ((None, bytes(room)),)), LAYER1,
            painting.block(3, 2, width, height), (3, 2),
        )  # fmt: skip
        found = learn(layer, (3, 2, width, height), LAYER1, False, lambda t: t == 127, (121,))
        assert found == (sample, walls)


def test_something_without_floor_is_not_a_room():
    with pytest.raises(DataError):
        learn({LAYER1: bytes(1024)}, (0, 0, 5, 5), LAYER1, False, lambda _: False, ())


# What comes with the program


def ready_made_list() -> dict:
    text = resources.files("ff4workshop.data").joinpath("ready_made.json").read_text("utf-8")
    return json.loads(text)


SOLID = {"Castle wall with two towers", "Rock block"}
"""These stand in the way. They are not for walking on."""


def test_every_ready_made_thing_can_be_read(maps):
    data, ready = ready_made_list(), ReadyMade(maps)
    for key, items in data["stamps"].items():
        stamps = ready.stamps(int(key))
        assert [stamp.name for stamp in stamps] == [item["name"] for item in items]
        assert len({stamp.name for stamp in stamps}) == len(stamps)
        for stamp, item in zip(stamps, items, strict=True):
            game_map, (x, y, width, height) = maps.get(item["map"]), item["area"]
            assert game_map.graphics == int(key) and stamp.ready and stamp.border is None
            assert game_map.grid.contains(x, y)
            assert game_map.grid.contains(x + width - 1, y + height - 1)
            assert (stamp.pattern.width, stamp.pattern.height) == (width, height)
    for key in data["rooms"]:
        flags = maps.tile_flags(int(key))
        for room in ready.rooms(int(key)):
            check(room.pattern, room.border)
            left, top = room.border[:2]
            tiles = room.pattern.layers[0][1]
            assert room.ready and not any(flags[tile].trigger for tile in tiles)
            if room.name not in SOLID:
                assert flags[tiles[top * room.pattern.width + left]].walkable, room.name
        assert len({room.name for room in ready.rooms(int(key))}) == len(data["rooms"][key])
    assert ready.stamps(99) == ready.rooms(99) == []


def test_the_tiles_of_ready_made_rooms_fit_together(maps):
    """Any two tiles that touch in a room also touch on a map of the original game."""
    data, ready = ready_made_list(), ReadyMade(maps)
    across, down = defaultdict(set), defaultdict(set)
    for game_map in (maps.get(number) for number in range(maps.count) if maps.is_used(number)):
        tiles, key = game_map.layer1, game_map.graphics
        across[key].update((tiles[i], tiles[i + 1]) for i in range(1023) if i % 32 < 31)
        down[key].update(zip(tiles, tiles[32:], strict=False))
    for key in map(int, data["rooms"]):
        for room in ready.rooms(key):
            if room.name in {"Chamber", "Moon cave"}:
                continue  # Put together from tiles that the game only has in smaller walls.
            width, height = room.pattern.width + 3, room.pattern.height + 2
            tiles = sized(room.pattern, room.border, width, height).layers[0][1]
            beside = {(tiles[i], tiles[i + 1]) for i in range(len(tiles) - 1) if (i + 1) % width}
            assert beside <= across[key], room.name
            assert set(zip(tiles, tiles[width:], strict=False)) <= down[key], room.name


def test_water_in_a_cave_is_on_layer_2(maps):
    """The tile of layer 1 is a hole. The original maps with water have the same tile behind it."""
    behind = {maps.get(number).layer2[0] for number in (58, 111, 113, 131)}
    rooms = {room.name: room for room in ReadyMade(maps).rooms(14)}
    for name in ("Cave with water", "Island"):
        (first, _), (second, tiles) = rooms[name].pattern.layers
        assert (first, second, set(tiles)) == (LAYER1, LAYER2, behind)


def test_ready_made_things_have_no_tiles_of_the_game_in_the_file():
    """The file only says where the tiles of stamps are."""
    for items in ready_made_list()["stamps"].values():
        assert all(set(item) == {"name", "map", "area"} for item in items)


def test_rooms_are_kept_in_a_file(tmp_path):
    library = StampLibrary(tmp_path / "rooms.json")
    room = library.add("Inn", 5, SAMPLE, BORDER)
    stamp = library.add("Table", 5, SAMPLE)
    assert StampLibrary(tmp_path / "rooms.json").for_tileset(5) == [room, stamp]
    library.rename(room, "House")
    assert library.all()[0].border == BORDER and library.all()[0].name == "House"
    text = (tmp_path / "rooms.json").read_text("utf-8")
    (tmp_path / "rooms.json").write_text(text.replace("2", "3"), "utf-8")
    with pytest.raises(DataError):
        library.all()


# Areas and moving tiles


def test_where_the_room_is_on_a_map(maps):
    assert room_area(maps.get(EBLAN)) == (0, 0, 15, 16)
    assert room_area(maps.get(512)) == (0, 0, 256, 256)
    assert room_area(maps.get(FREE)) == (0, 0, 32, 32)


def test_the_tile_for_a_hole():
    tiles = bytearray(1024)
    for cell in painting.block(4, 4, 6, 6):
        tiles[cell] = 9
    assert tile_around(tiles, (5, 5, 2, 2), FIELD, 3) == 9
    assert tile_around(tiles, (5, 5, 2, 2), FIELD, 3, {9}) == 3
    assert tile_around(tiles, (0, 0, 32, 32), FIELD, 3) == 3


def test_what_is_under_moved_tiles_comes_back():
    rng = random.Random(6)
    under = {LAYER1: bytes(rng.randrange(128) for _ in range(1024))}
    block = Pattern(3, 2, ((None, bytes(6)),))
    carried = Carried(block, LAYER1, under, under, (4, 4, 3, 2))
    places = []
    for _ in range(30):
        layers, area = carried.at(rng.randrange(-5, 40), rng.randrange(-5, 40), FIELD)
        x, y, width, height = area
        assert (width, height) == (3, 2) and FIELD.contains(x, y)
        assert FIELD.contains(x + 2, y + 1)
        cells = painting.block(*area)
        assert all(
            layers[LAYER1][c] == (0 if c in cells else under[LAYER1][c]) for c in range(1024)
        )
        carried.put_down(layers, area)
        places.append((layers, area))
    for layers, area in reversed(places):
        assert carried.find(layers) and carried.area == area
    assert not carried.find({LAYER1: bytes([5]) * 1024})


# Several things


def test_things_move_together_and_stay_on_the_map(maps):
    game_map = maps.get(MIST)
    items = [item for item in game_map.objects if (item.x, item.y) != (0, 0)][:6]
    across, down = kept_on_map(game_map, items, 99, -99)
    assert max(item.x for item in items) + across == 31
    assert min(item.y for item in items) + down == 0
    now, cells, places = moved(ObjectTiles(maps), game_map, items, 1, 0)
    assert [(p.x, p.y) for p in places] == [(i.x + 1, i.y) for i in items]
    assert {cell: now.layer1[cell] for cell in cells} == cells
    assert len(now.objects) == len(game_map.objects)
    back, _, _ = moved(ObjectTiles(maps), game_map, items, 0, 0)
    assert back == game_map


def test_two_chests_in_a_row_do_not_cover_each_other(maps):
    """They are next to each other. One moves onto the place of the other."""
    game_map = maps.get(TOWER)
    pair = [item for item in game_map.objects if isinstance(item, Chest) and item.y == 4][:2]
    assert sorted(item.x for item in pair) == [1, 2]
    assert [item.x for item in in_order(pair, 1, 0)] == [2, 1]
    assert [item.x for item in in_order(pair, -1, 0)] == [1, 2]
    now, _, _ = moved(ObjectTiles(maps), game_map, pair, 1, 0)
    flags = maps.tile_flags(game_map.graphics)
    row = [flags[tile].trigger for tile in now.layer1[4 * 32 : 4 * 32 + 5]]
    assert row == [False, False, True, True, False]


def test_how_many_things(maps):
    things = maps.get(MIST).objects
    chests = [item for item in things if isinstance(item, Chest)]
    assert count_of(chests) == "3 chests" and count_of(chests[:1]) == "1 chest"
    assert count_of(things) == f"{len(things)} things"


# New rooms


def test_free_rooms_are_on_the_right_side(maps):
    low, high = free_rooms(maps, False), free_rooms(maps, True)
    assert low[0] == FREE and high[0] == FREE_HIGH and len(low) + len(high) == 17
    assert max(low) < HALF <= min(high)


@pytest.mark.parametrize("part", range(3))
def test_copying_a_map_with_everything_on_it(maps, objects, part):
    """The copy has the same things, and no problems that the original does not have."""
    rooms = NewRooms(objects._editor, objects)
    original = Maps(Session.new(maps.session.rom, "Original"))
    checks, full, worse = Checks(maps, original), 0, []
    free = {high: free_rooms(maps, high)[0] for high in (False, True)}
    for like in range(part, maps.count, 3):
        if not maps.is_used(like):
            continue
        number = free[like >= HALF]
        try:
            rooms.make(number, like, things=True)
        except DataError as error:
            assert "256 chests" in str(error)
            assert not maps.session.changed_tables()
            full += 1
            continue
        before, room = original.get(like), maps.get(number)
        assert [item.raw for item in room.objects] == [item.raw for item in before.objects]
        assert [(i.x, i.y) for i in room.objects] == [(i.x, i.y) for i in before.objects]
        assert maps.get(like) == before or any(isinstance(i, Chest) for i in before.objects)
        if checks.on_map(room) and not _wrong_already(original, before):
            worse.append(like)
        maps.session.undo()
        assert not maps.session.changed_tables()
    assert full <= 4 and worse == []


def _wrong_already(maps, game_map) -> bool:
    """Things of the original that do nothing, because of the tile under them."""
    flags, grid = maps.tile_flags(game_map.graphics), game_map.grid
    return any(
        not flags[game_map.layer1[grid.cell(item.x, item.y)]].trigger
        for item in game_map.objects if not isinstance(item, Npc)
    )  # fmt: skip


def test_a_copy_belongs_to_itself(maps, objects):
    rooms = NewRooms(objects._editor, objects)
    maps.session.set_expanded(True)
    rooms.make(FREE, MIST, things=True)
    assert objects.list_users(FREE) == [FREE] and objects.list_users(MIST) == [MIST]
    before = maps.get(MIST)
    chest = next(item for item in maps.get(FREE).objects if isinstance(item, Chest))
    objects.delete(FREE, chest)
    assert maps.get(MIST) == before
    build_rom(maps.session)


def test_things_cannot_go_to_the_other_side(maps, objects):
    assert why_no_things(FREE, FREE_HIGH) and not why_no_things(FREE, MIST)
    with pytest.raises(DataError):
        NewRooms(objects._editor, objects).make(FREE_HIGH, MIST, things=True)
    assert not maps.session.changed_tables()


def test_both_layers_of_a_room(maps):
    """Library rooms use both layers."""
    library = ReadyMade(maps).rooms(9)[0]
    assert library.pattern.targets(LAYER2) == {LAYER1, LAYER2}
