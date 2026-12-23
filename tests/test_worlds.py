"""World maps, compared with what the game's own code does in the simulator."""

import random

import pytest
from test_expansion import ready
from test_testing import boot

from ff4workshop.errors import DataError, ExportError
from ff4workshop.model.maps import (
    FIRST_WORLD_MAP,
    WORLD_GRIDS,
    Chest,
    Door,
    EventTrigger,
    Facing,
    Npc,
)
from ff4workshop.project.session import Session
from ff4workshop.rom.space import pool_of
from ff4workshop.services import records
from ff4workshop.services.checks import BARE, NEEDS_ROOM, Checks
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import WORLD_LAYOUTS, Maps
from ff4workshop.services.object_editing import ObjectEditor
from ff4workshop.services.object_tiles import ObjectTiles
from ff4workshop.services.scene import open_scene
from ff4workshop.services.testing import Options, Testing
from ff4workshop.services.tiles import TILE_COUNT
from ff4workshop.services.world_battles import WorldBattles
from ff4workshop.services.world_rules import Vehicle, can_cross
from ff4workshop.services.world_tiles import WorldTileSet

DECODE, ROW_RAM = 0x00FA95, 0x15C71
WATER, LAVA, MOVING_ROWS, MOVING_COLUMNS = 0x008D83, 0x008CC5, 0x15800, 0x15900
MOVE, UPDATE_TILES, CHANGE_VEHICLE, POISON = 0x00A966, 0x009D4E, 0x009C1D, 0x009595
BLOCKED_BY_VEHICLE, DECODE_NEXT, SCROLL = 0x00AA5F, 0x00FA98, 0x00F3AB
FIND_TRIGGER, RUN_TRIGGER = 0x009B63, 0x00EFA5
CHECK_BATTLE = 0x00891E
BOARD = 0x009CB7
OVERWORLD, UNDERGROUND, MOON = (FIRST_WORLD_MAP + world for world in range(3))


@pytest.fixture
def maps(session) -> Maps:
    return Maps(session)


@pytest.fixture
def editor(maps) -> MapEditor:
    return MapEditor(maps)


@pytest.fixture
def things(maps, editor) -> ObjectEditor:
    return ObjectEditor(maps, Events(maps), editor)


def on_world(rom: bytes, world: int):
    cpu = ready(rom)
    cpu.ram[0x1700] = cpu.ram[0x1701] = cpu.ram[0x6FA] = world
    return cpu


def in_game(cpu, world: int, row: int) -> bytes:
    """A row of a world map, unpacked by the game while the party walks down."""
    height = WORLD_GRIDS[world].height
    cpu.ram[0x6AB], cpu.ram[0x70A] = 2, (row - 32) % height
    cpu.ram[0x1286] = 1  # Without this the game covers the hole at Agart.
    cpu.call(DECODE)
    at = ROW_RAM + (row & 63) * 256
    return bytes(cpu.ram[at : at + WORLD_GRIDS[world].width])


# Reading


def test_the_game_reads_the_same_tiles(rom, maps):
    for world, grid in enumerate(WORLD_GRIDS):
        cpu, tiles = on_world(rom.data, world), maps.world_tiles(world)
        assert len(tiles) == grid.width * grid.height
        for row in range(0, grid.height, 5):
            start = row * grid.width
            assert in_game(cpu, world, row) == tiles[start : start + grid.width], (world, row)


def test_every_row_packs_to_its_original_bytes(session, maps, editor):
    for world, table in enumerate(WORLD_LAYOUTS):
        tiles, original = editor.worlds.tiles(world), session.original(table)
        editor.worlds.set_tiles(world, bytes(len(tiles)))
        assert editor.worlds.tiles(world) == bytes(len(tiles))
        editor.worlds.set_tiles(world, tiles)
        assert [session.entries(table)[i] for i in range(len(original))] == [
            original[i] for i in range(len(original))
        ]
    assert not session.is_dirty
    assert build_rom(session) == session.rom.data


def test_water_and_lava_move_as_in_the_game(rom, session):
    for world, routine, first in ((0, WATER, 128), (1, LAVA, 224)):
        cpu, tiles = ready(rom.data), WorldTileSet(session, world)
        groups = [(MOVING_ROWS, first), (MOVING_COLUMNS, 122)][: 2 - world]
        for at, number in groups:
            cpu.ram[at : at + 256] = b"".join(tiles._pixels[number : number + 4])
        for time in range(1, 200):
            if world == 0:
                cpu.call(routine)
            else:
                cpu.ram[0x67C] = time - 1
                cpu.call(routine)
            if time % 13 == 0 or time < 40:
                assert tiles.advance(time) or world == 1
                for at, number in groups:
                    ours = b"".join(tiles._pixels[number : number + 4])
                    assert bytes(cpu.ram[at : at + 256]) == ours, (world, time)
        tiles.advance(512)
        still = WorldTileSet(session, world)
        assert tiles._pixels == still._pixels and tiles.behind == still.behind


def test_scenes(maps):
    for number in (OVERWORLD, UNDERGROUND, MOON):
        scene = open_scene(maps, maps.get(number))
        assert scene.layer(0) == maps.get(number).layer1 and scene.layer(1) is None
        assert scene.advance(32) == (number != MOON)
        assert scene.floor(-1, 0) is None and scene.floor(63, 63)
        scene.paint(0, {5: 9})
        assert scene.map.layer1[5] == 9 and maps.get(number).layer1[5] != 9


# Rules


def test_the_game_lets_the_same_vehicles_through(rom, maps):
    """Runs the movement check for every tile and vehicle."""
    cpu = ready(rom.data)
    for hook in (UPDATE_TILES, CHANGE_VEHICLE, POISON, BLOCKED_BY_VEHICLE, SCROLL):
        cpu.hooks[hook] = lambda cpu: cpu._rts("-", 0)
    cpu.hooks[DECODE] = lambda cpu: cpu._rts("-", 0)
    for world in range(3):
        for flags in maps.tile_flags(16 + world):
            for vehicle in Vehicle:
                cpu.ram[0x1700] = world
                cpu.ram[0x1704] = vehicle.value
                cpu.ram[0x6D5], cpu.ram[0x603], cpu.ram[0x60A] = 1, 1, 0  # Press right.
                cpu.ram[0x6A1] = 0x41
                cpu.ram[0x6A5] = flags.raw[0]
                cpu.call(MOVE)
                assert bool(cpu.ram[0x6AB]) == can_cross(flags, vehicle), (world, flags, vehicle)


def test_battles_are_the_ones_the_game_picks(rom, maps):
    battles = WorldBattles(maps)
    for world, grid in enumerate(WORLD_GRIDS):
        for area in battles.areas(world):
            x, y, width, height = area.tiles
            assert battles.area_at(world, x + width - 1, y + height - 1) == area
            cpu = on_world(rom.data, world)
            cpu.ram[0x1706], cpu.ram[0x1707] = x + 5, y + height - 1
            cpu.ram[0x6A2], cpu.ram[0x6AB], cpu.ram[0x6D5] = 0x40, 1, 1
            cpu.ram[0x17EF] = -rom.data[0xA6E01] & 0xFF  # Makes the random number 0.
            cpu.call(CHECK_BATTLE)
            table = maps.session.table("worldBattleProbability")
            read = [i for i in range(66) if cpu.seen[table.offset + i]]
            assert read == [battles._rate_index(area)]
            assert cpu.ram[0x685] == 1
            group = maps.session.entries("battleGroupWorld")[battles.group(area)]
            assert cpu.ram[0x1800] in group
        assert battles.area_at(world, grid.width, 0) is None
    assert battles.area_at(1, 130, 5) is None


# Editing


def test_the_game_reads_edited_worlds(maps, editor):
    """On the expanded ROM, where there is room for anything."""
    rng, wanted = random.Random(7), {}
    editor.expand()
    for world, number in enumerate((OVERWORLD, UNDERGROUND, MOON)):
        tiles = bytearray(editor.layers(number)[0])
        for cell in rng.sample(range(len(tiles)), len(tiles) // 20):
            tiles[cell] = rng.randrange(TILE_COUNT)
        editor.set_layers(number, {0: bytes(tiles)})
        wanted[world] = bytes(tiles)
        assert maps.get(number).layer1 == wanted[world]
    built = build_rom(maps.session)
    for world, tiles in wanted.items():
        width, cpu = WORLD_GRIDS[world].width, on_world(built, world)
        for row in range(0, WORLD_GRIDS[world].height, 7):
            assert in_game(cpu, world, row) == tiles[row * width : (row + 1) * width]


def test_a_changed_coast_fits_in_the_original_size(maps, editor):
    tiles = bytearray(editor.layers(OVERWORLD)[0])
    for row in range(150, 156):
        tiles[row * 256 + 108 : row * 256 + 114] = b"\x11" * 6
    editor.set_layers(OVERWORLD, {0: bytes(tiles)})
    built = build_rom(maps.session)
    assert len(built) == len(maps.session.rom.data)
    cpu = on_world(built, 0)
    assert in_game(cpu, 0, 152) == bytes(tiles[152 * 256 : 153 * 256])
    assert maps.session.undo() == OVERWORLD
    assert not maps.session.is_dirty


def test_too_much_is_refused_until_expanded(maps, editor):
    rng = random.Random(3)
    noise = bytes(rng.randrange(TILE_COUNT) for _ in range(14000))
    tiles = editor.layers(OVERWORLD)[0][:51536] + noise
    editor.set_layers(OVERWORLD, {0: tiles})
    with pytest.raises(ExportError, match="Overworld map"):
        build_rom(maps.session)
    editor.expand()
    assert in_game(on_world(build_rom(maps.session), 0), 0, 200) == tiles[51200:51456]
    assert pool_of(True, "worldLayout1", 0).name == "Overworld map"


def test_tile_properties_and_looks(maps, editor):
    worlds = editor.worlds
    worlds.set_tile_flag(0, 0x21, 4, True)
    assert can_cross(maps.tile_flags(16)[0x21], Vehicle.HOVERCRAFT)
    worlds.set_background(0, 0x21, 2)
    assert worlds.background(0, 0x21) == 2
    with pytest.raises(DataError):
        worlds.set_background(0, 0x21, 6)
    worlds.set_corner(0, 0x21, 1, 200)
    assert worlds.corners(0, 0x21)[1] == 200 and 0x21 in worlds.tiles_with(0, 200)
    worlds.set_colours(0, 200, 3)
    assert WorldTileSet(maps.session, 0).colour_sets[200] == 3
    with pytest.raises(DataError):
        worlds.set_colours(0, 200, 4)
    battles = WorldBattles(maps)
    area = battles.area_at(0, 100, 150)
    battles.set_rate(area, 40)
    battles.set_group(area, 3)
    assert (battles.rate(area), battles.group(area)) == (40, 3)
    for _ in range(6):
        maps.session.undo()
    assert not maps.session.is_dirty


# Entrances and events


def step_on(built: bytes, number: int, x: int, y: int):
    cpu, scripts = on_world(built, number - FIRST_WORLD_MAP), []
    cpu.hooks[RUN_TRIGGER] = lambda cpu: (scripts.append(cpu.a & 0xFF), cpu._rts("-", 0))
    for routine in (0x9021, 0x8B2B):
        cpu.hooks[routine] = lambda cpu: cpu._rts("-", 0)
    cpu.ram[0x6A2], cpu.ram[0x6D6] = 0x80, 1
    cpu.ram[0x1706], cpu.ram[0x1707] = x, y
    cpu.call(FIND_TRIGGER)
    place = cpu.ram[0x1702] + (256 if cpu.ram[0x1701] else 0)
    way_back = bytes(cpu.ram[0x172E:0x1731])
    return scripts, (place, cpu.ram[0x1706], cpu.ram[0x1707], cpu.ram[0x1705]), way_back


def test_original_entrances(rom, maps):
    for number in (OVERWORLD, UNDERGROUND, MOON):
        for item in maps.get(number).objects[::4]:
            scripts, place, back = step_on(rom.data, number, item.x, item.y)
            if isinstance(item, EventTrigger):
                assert scripts == [item.script]
            else:
                assert place == (item.to_map, item.to_x, item.to_y, item.facing.value)
                assert back == bytes((0xFB + number - FIRST_WORLD_MAP, item.x, item.y))


def test_a_new_entrance_works(maps, editor, things):
    session, tiles = maps.session, ObjectTiles(maps)
    cells = tiles.placing(maps.get(OVERWORLD), Door, 108, 160)
    assert list(cells.values()) == [0x40]
    things.set_tiles(OVERWORLD, cells)
    door = things.add(OVERWORLD, Door, 108, 160)
    record = records.door(108, 160, OVERWORLD, 2, 15, 30, Facing.UP)
    things.change(OVERWORLD, door, record)
    checks = Checks(maps, Maps(Session.new(session.rom, "Original")))
    # Kaipo has another entrance, which its way out belongs to.
    assert [(p.x, p.y) for p in checks.all()] == [(108, 160)]
    with pytest.raises(ExportError, match="World map entrances"):
        build_rom(session)
    editor.expand()
    assert checks.all() == []
    built = build_rom(session)
    assert step_on(built, OVERWORLD, 108, 160)[1] == (2, 15, 30, 0)
    assert step_on(built, OVERWORLD, 101, 156)[1][:3] == (36, 16, 30)
    # Taking it away again leaves the ground that is around it.
    door = things.find(OVERWORLD, door)
    cells = tiles.removing(maps.get(OVERWORLD), door)
    assert cells and not maps.tile_flags(16)[next(iter(cells.values()))].trigger


def test_moving_an_entrance_takes_its_picture_along(maps, things):
    tiles, game_map = ObjectTiles(maps), maps.get(OVERWORLD)
    town = next(o for o in game_map.objects if isinstance(o, Door) and (o.x, o.y) == (125, 104))
    old = game_map.layer1[104 * 256 + 125]
    cells = tiles.moving(game_map, town, 128, 112)
    assert cells[112 * 256 + 128] == old
    assert not maps.tile_flags(16)[cells[104 * 256 + 125]].trigger
    things.set_tiles(OVERWORLD, cells)
    things.move(OVERWORLD, town, 128, 112)
    assert Checks(maps, Maps(Session.new(maps.session.rom, "Original"))).all() == []


def test_a_bare_entrance_tile_is_reported(maps, editor):
    editor.set_cells(OVERWORLD, 0, {160 * 256 + 108: 0x40})
    problems = Checks(maps, Maps(Session.new(maps.session.rom, "Original"))).all()
    assert [(p.map, p.x, p.y, p.text) for p in problems] == [(OVERWORLD, 108, 160, BARE)]


def test_events_that_need_a_room(rom, maps, editor, things):
    """After a battle the game always loads a room, and text goes where the picture is."""
    # EventCmd_ec ends in ReloadSubMap, which turns the screen mode for rooms on.
    battle, reload = 0x6394, 0x0452
    assert rom.data[battle:].startswith(bytes.fromhex("8d0018ad0117f002a9018d011864e4"))
    assert rom.data[battle + 0x37 :].startswith(b"\x20" + (0x8000 + reload).to_bytes(2, "little"))
    assert rom.data[reload + 8 :].startswith(bytes.fromhex("a9098d0521"))
    events, original = Events(maps), Maps(Session.new(rom, "Original"))
    for number in (OVERWORLD, UNDERGROUND, MOON):
        for script in events.on_map(maps.get(number)):
            assert not any(events.needs_room(clause.event) for clause in script.clauses)
    shop, heal, tower = 0x26, 0x7D, 0x06
    assert [events.needs_room(event) for event in (0, shop, heal, tower)] == [0, 0, 1, 0]
    offered = events.choices(OVERWORLD, lines=False)[1]
    assert shop in offered and heal not in offered
    assert heal in events.choices(2, lines=False)[1]
    editor.expand()
    things.set_tiles(
        OVERWORLD, ObjectTiles(maps).placing(maps.get(OVERWORLD), EventTrigger, 101, 160)
    )
    trigger = things.add(OVERWORLD, EventTrigger, 101, 160)
    for event, text in ((heal, [NEEDS_ROOM]), (shop, [])):
        record = records.run_event(trigger.raw, things.script_for(event))
        things.change(OVERWORLD, trigger, record)
        trigger = things.find(OVERWORLD, trigger)
        assert [problem.text for problem in Checks(maps, original).all()] == text


def test_what_a_world_cannot_have(maps, things):
    for kind in (Chest, Npc):
        with pytest.raises(DataError, match="world map"):
            things.add(OVERWORLD, kind, 5, 5)
    exit_door = Door(0, 1, 1, None, 0, 5, 5, None, bytes((1, 1, 0xFB, 5, 5)))
    with pytest.raises(DataError, match="cannot lead to a world map"):
        things.paste(OVERWORLD, exit_door, 0, 5, 5)
    with pytest.raises(DataError, match="not on the map"):
        things.add(MOON, Door, 64, 3)


# Test starts


@pytest.mark.parametrize("vehicle", list(Vehicle))
def test_starting_on_a_world(maps, vehicle):
    testing = Testing(maps, Events(maps))
    point = testing.story.points[8]
    number = UNDERGROUND if vehicle is Vehicle.FALCON else OVERWORLD
    x, y = (100, 85) if number == UNDERGROUND else (105, 160)
    cpu = boot(testing.on_tile(Options(point), number, x, y, vehicle))
    world = number - FIRST_WORLD_MAP
    assert list(cpu.ram[0x1700:0x1702]) == [world, world]
    assert (cpu.ram[0x1704], cpu.ram[0x1706], cpu.ram[0x1707]) == (0, x, y)
    assert cpu.ram[0x172C] == 0
    if vehicle is Vehicle.FOOT:
        return
    shown = {1: 0x170F, 2: 0x1712, 3: 0x1718, 4: 0x171C, 5: 0x1720, 6: 0x1724}[vehicle.value]
    assert list(cpu.ram[shown : shown + 3]) == [1, x, y]
    if vehicle is not Vehicle.WHALE:  # Its door leads to a map inside it.
        cpu.push(0xFFFF, 2)
        cpu.pc, cpu.ram[0x6AB] = BOARD, 0
        cpu.run(lambda cpu: cpu.ram[0x1704] == vehicle.value, 20_000)


def test_battles_cannot_start_on_a_world(maps):
    testing = Testing(maps, Events(maps))
    assert testing.battle_map(3, OVERWORLD) == 0
    assert testing.battle_map(420, MOON) == 265, "nothing in the game starts this one"
