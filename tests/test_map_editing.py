"""Editing maps, checked against the game's own layout loader."""

import random

import pytest
from cpu import Cpu

from ff4workshop.errors import DataError, ExportError
from ff4workshop.model.maps import Npc
from ff4workshop.project.session import Session
from ff4workshop.rom.space import POOLS
from ff4workshop.services.checks import Checks
from ff4workshop.services.export import build_rom, pool_use, space_report
from ff4workshop.services.map_choices import MOTIONS, motion_choice, options
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.scene import Scene

LOAD_LAYOUT = 0x00FC32
LAYOUT_RAM = 0x15C71


@pytest.fixture
def maps(rom) -> Maps:
    return Maps(Session.new(rom, "Test"))


@pytest.fixture
def editor(maps) -> MapEditor:
    return MapEditor(maps)


def in_game(rom: bytes, layout: int, high: bool) -> bytes:
    """Unpack a layout with the game's own code."""
    cpu = Cpu(rom)
    cpu.e, cpu.p, cpu.d, cpu.db = False, 0x20, 0x600, 0
    cpu.ram[0x1701] = int(high)
    cpu.a = layout
    cpu.call(LOAD_LAYOUT)
    rows = range(LAYOUT_RAM, LAYOUT_RAM + 32 * 256, 256)
    return b"".join(bytes(cpu.ram[row : row + 32]) for row in rows)


def test_the_game_reads_edited_layouts(maps, editor):
    """Edited layouts, and all the ones that moved because of them."""
    rng = random.Random(4)
    wanted = {}
    for number in (0, 44, 265, 370):
        tiles = bytearray(editor.layers(number)[0])
        for cell in rng.sample(range(1024), 12):
            tiles[cell] = rng.randrange(128)
        # Free some room, so that the edits fit.
        tiles[:128] = bytes([tiles[0]]) * 128
        editor.set_layers(number, {0: bytes(tiles)})
        wanted[number] = bytes(tiles)
    built = build_rom(maps.session)
    for number, tiles in wanted.items():
        layout = editor.property(number, "layout1")
        assert in_game(built, layout, number >= 256) == tiles
    for number in (1, 60, 150, 254, 256, 300, 382):
        for layer, tiles in editor.layers(number).items():
            high = editor.layout_of(number, layer)[0] == "mapLayouts2"
            layout = editor.property(number, f"layout{layer + 1}")
            assert in_game(built, layout, high) == tiles


def test_painting_back_restores_the_original_bytes(maps, editor):
    session = maps.session
    before = editor.layers(0)
    changed = bytes([before[0][0] ^ 1]) + before[0][1:]
    editor.set_layers(0, {0: changed})
    assert session.is_dirty and maps.get(0).layer1 == changed
    editor.set_layers(0, {0: before[0]})
    assert not session.is_dirty
    assert build_rom(session) == session.rom.data


def test_undo_says_which_map_changed(maps, editor):
    session = maps.session
    editor.set_property(44, "song", 3)
    assert session.undo_name == "Change song"
    assert session.undo() == 44
    assert session.redo() == 44
    assert editor.property(44, "song") == 3


def test_a_separate_copy_leaves_other_maps_alone(maps, editor):
    number = next(n for n in range(256) if maps.is_used(n) and len(editor.uses(n, 1)) > 50)
    uses = editor.uses(number, 1)
    other = next(use for use in uses if use.map != number)
    table, _ = editor.layout_of(number, 1)
    slot, before = editor.free_slot(table), editor.layers(number)[1]
    cost = editor.separate_cost(number, 1)
    free = space_report(maps.session)[0].free
    unused = [n for n in range(maps.count) if not maps.is_used(n)]
    editor.separate(number, 1)
    assert editor.layout_of(number, 1) == (table, slot)
    assert space_report(maps.session)[0].free == free - cost
    assert len(editor.uses(number, 1)) == 1
    assert [n for n in range(maps.count) if not maps.is_used(n)] == unused
    editor.set_layers(number, {1: bytes([9]) * 1024})
    assert maps.get(other.map).layer2 == before
    built = build_rom(maps.session)
    assert in_game(built, slot, number >= 256) == bytes([9]) * 1024
    maps.session.undo()
    maps.session.undo()
    assert editor.uses(number, 1) == uses


def test_free_slots_run_out_with_a_clear_message(maps, editor):
    made = 0
    with pytest.raises(DataError, match="no unused layout"):
        for number in range(256, maps.count):
            if maps.is_used(number) and len(editor.uses(number, 1)) > 1:
                editor.separate(number, 1)
                made += 1
    assert made == 7


def test_the_space_meter_matches_the_export(maps, editor):
    session = maps.session
    pool = POOLS[0]
    editor.set_layers(0, {0: bytes([5]) * 1024})
    use = pool_use(session, pool)
    built = build_rom(session)
    start = session.table("mapLayouts1").offset
    end = start + use.used
    assert built[end : pool.end] == bytes([0xFF]) * (pool.end - end)
    rng = random.Random(1)
    for number in (0, 44, 60):
        editor.set_layers(number, {0: bytes(rng.randrange(128) for _ in range(1024))})
    assert space_report(session)[0].free < 0
    with pytest.raises(ExportError, match="too many"):
        build_rom(session)


def test_a_map_without_layer_2_can_get_one(maps, editor):
    number = next(n for n in range(maps.count) if maps.is_used(n) and not maps.get(n).layer2)
    editor.add_layer2(number, 3)
    assert maps.get(number).layer2 == bytes([3]) * 1024


def test_layer_2_movement(maps, editor):
    assert len({value for _, value in MOTIONS}) == len(MOTIONS)
    before = maps.get(0).properties
    for place, (_, bits) in enumerate(MOTIONS):
        editor.set_motion(0, bits)
        now = maps.get(0)
        assert now.layer2_motion == bits
        assert motion_choice(now.layer2_motion) == place
        assert now.properties[9] & 1 == before[9] & 1
    for number in range(maps.count):
        assert 0 <= motion_choice(maps.get(number).layer2_motion) < len(MOTIONS)


def test_every_choice_has_a_name(maps):
    for key in ("title", "song", "graphics", "palette", "battleBackground"):
        names = options(maps, key)
        assert names and all(names.values())


def test_tile_properties_change_only_their_bit(maps, editor):
    graphics = maps.get(0).graphics
    before = maps.session.entries("mapTileProperties")[graphics]
    editor.set_tile_flag(graphics, 5, 14, not maps.tile_flags(graphics)[5].battles, 0)
    after = maps.session.entries("mapTileProperties")[graphics]
    assert [i for i in range(256) if before[i] != after[i]] == [11]
    assert before[11] ^ after[11] == 0x40
    assert maps.session.undo() == 0


def test_changing_how_a_tile_looks(maps, editor):
    game_map = maps.get(0)
    word = editor.tile_words(game_map.graphics, 20)[2]
    editor.set_tile_word(game_map.graphics, 20, 2, word ^ 0x4000, 0)
    old, new = Scene(maps, game_map), None
    assert editor.tile_words(game_map.graphics, 20)[2] == word ^ 0x4000
    maps.session.undo()
    new = Scene(maps, game_map)
    parts = [scene.tiles.behind[20][8:] + scene.tiles.front[20][8:] for scene in (old, new)]
    # The lower left quarter is mirrored, and nothing else is different.
    for mirrored, plain in zip(*parts, strict=True):
        assert mirrored[:8] == plain[:8][::-1]
        assert mirrored[8:] == plain[8:]
    assert old.tiles.behind[19] == new.tiles.behind[19]
    with pytest.raises(DataError):
        editor.set_tile_word(0, 128, 0, 0, 0)


def test_trigger_tiles_without_a_trigger_are_found(maps, editor, rom):
    checks = Checks(maps, Maps(Session.new(rom, "Original")))
    assert checks.all() == []
    game_map = maps.get(0)
    trigger = next(i for i, f in enumerate(maps.tile_flags(game_map.graphics)) if f.trigger)
    used = {(o.x, o.y) for o in game_map.objects if not isinstance(o, Npc)}
    cell = next(c for c in range(500, 1024) if (c % 32, c // 32) not in used)
    tiles = bytearray(game_map.layer1)
    tiles[cell] = trigger
    editor.set_layers(0, {0: bytes(tiles)})
    found = checks.all()
    assert (0, cell % 32, cell // 32) in {(p.map, p.x, p.y) for p in found}
    assert found == [p for p in found if p.map in {u.map for u in editor.uses(0, 0)}]
    maps.session.undo()
    assert checks.all() == []


def test_drifting_goes_the_way_its_name_says(maps, editor):
    ways = {"up": (0, -1), "right": (1, 0), "down": (0, 1), "left": (-1, 0)}
    for name, bits in MOTIONS[4:]:
        editor.set_motion(2, bits)
        scene = Scene(maps, maps.get(2))
        scene.advance(8)
        moved = tuple((step + 256) % 512 - 256 for step in scene.layer2_offset())
        way = ways[name.split()[1]]
        assert tuple((step > 0) - (step < 0) for step in moved) == way, name
