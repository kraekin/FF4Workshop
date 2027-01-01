"""Own battle backgrounds, in the game's own code."""

import pytest
from field_screen import Room
from test_data_game import check_of

from ff4workshop.codecs.graphics import pack_tiles, unpack_tiles
from ff4workshop.project.session import Session
from ff4workshop.services.events import Events
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.own_backdrops import (
    BACKDROP,
    COLOURS,
    OTHERS,
    PIECES,
    layout_of,
    own_colours_of,
)
from ff4workshop.services.own_graphics import OwnGraphics
from ff4workshop.services.sample_edits import sample
from ff4workshop.services.story import load_points
from ff4workshop.services.test_sheet import build
from ff4workshop.services.testing import Options, Testing

BATTLE, BATTLE_LOOP, FIELD_LOOP = 0x038000, 0x0385D9, 0x0080AF
FINAL_BATTLE = 0x1B7
DARKER, LIGHTER, ONE_STEP = 0x02F223, 0x02F276, 0x02F250
SKIPPED = 0x048000, 0x048004, 0x13FF12
CHOSEN, MAGNETIC = 0x1802, 0x352C
SCREENS, TILES = (0xB000, 0xB800), 0x4000
CELLS, PIECE = 32 * 18, 32
CPU_COLOURS = slice(0xED70, 0xEDB0)
LEFT, RIGHT = 0x0200, 0x0100
ROOM = 108
"""The Misty Cave, where battle 0 can happen."""
OTHER = "battleBackgroundPalette"


@pytest.fixture
def maps(rom) -> Maps:
    maps = Maps(Session.new(rom, "Test"))
    maps.session.set_expanded(True)
    return maps


def fight(maps: Maps, number: int = ROOM, battle: int = 0) -> Room:
    point = next(p for p in load_points() if p.name == "Baron as a Paladin")
    cpu = Room(Testing(maps, Events(maps)).battle(Options(point=point), battle, number))
    for address in SKIPPED:
        cpu.hooks[address] = lambda cpu: cpu._rtl("-", 0)
    assert cpu.go(frozenset([BATTLE_LOOP]), 40_000_000), cpu.where()
    return cpu


def picture(cpu: Room) -> list:
    """The background on both of its screens: the piece, mirroring and colours of each cell."""
    found = []
    for screen in SCREENS:
        for at in range(screen, screen + CELLS * 2, 2):
            word = cpu.vram[at] | cpu.vram[at + 1] << 8
            start = TILES + (word & 0x3FF) * PIECE
            found.append((bytes(cpu.vram[start : start + PIECE]), word >> 10))
    return found


@pytest.mark.parametrize("other", [0, 1])
@pytest.mark.parametrize("part", range(4))
def test_copies_look_the_same(maps, part, other):
    editor, own = MapEditor(maps), OwnGraphics(maps.session)
    copies = {like: own.copy(BACKDROP, like, f"Mine {like}", []) for like in range(15)}
    editor.set_property(ROOM, OTHER, other)
    for like in list(copies)[part::4]:
        editor.set_property(ROOM, BACKDROP, like)
        before = fight(maps)
        editor.set_property(ROOM, BACKDROP, copies[like])
        after = fight(maps)
        assert after.ram[CHOSEN] == copies[like] | other << 5
        assert before.ram[CHOSEN] == like | other << 5
        assert picture(before) == picture(after), like
        assert before.colours == after.colours, like


def test_what_was_drawn_is_there(maps):
    session, own = maps.session, OwnGraphics(maps.session)
    for i in range(15):
        last = own.copy(BACKDROP, i, "", [ROOM])
    pieces = bytes((i * 7 + 3) & 255 for i in range(0x3C0))
    session.set_entry(PIECES, last, pieces)
    colours = bytes((i * 5) & 0x7F for i in range(32))
    session.set_entry(COLOURS, own_colours_of(last)[0], colours)
    cpu = fight(maps)
    assert cpu.ram[CHOSEN] == last == 31
    drawn = pack_tiles(unpack_tiles(pieces, 3), 4)
    cells = picture(cpu)[:CELLS]
    for (piece, value), (shown, word) in zip(layout_of(session, last), cells, strict=False):
        assert shown == drawn[piece * PIECE : (piece + 1) * PIECE]
        assert word >> 5 & 1 == value >> 7 and word & 7 == 1 + (value >> 6 & 1)
    assert bytes(cpu.colours[34:48]) == colours[2:16]
    assert bytes(cpu.colours[66:80]) == colours[18:32]


def test_magnetic_maps_stay_magnetic(maps):
    editor = MapEditor(maps)
    OwnGraphics(maps.session).copy(BACKDROP, 8, "Mine", [ROOM])
    for on in (0, 1):
        editor.set_property(ROOM, "magnetic", on)
        assert bool(fight(maps).ram[MAGNETIC]) == bool(on)


def test_a_copy_of_the_final_background(maps):
    """Only a copy of it can be in a room. It does not move there."""
    copy = OwnGraphics(maps.session).copy(BACKDROP, 16, "Mine", [ROOM])
    cpu = fight(maps)
    assert cpu.ram[CHOSEN] == copy
    colours = maps.session.entries(COLOURS)[16]
    assert bytes(cpu.colours[34:48]) == colours[2:16]
    assert maps.session.entries(OTHERS)[copy] == b"\0"


def test_maps_of_the_upper_half(maps):
    """Their numbers need a ninth bit."""
    high = 330
    copy = OwnGraphics(maps.session).copy(BACKDROP, 1, "Mine", [high])
    MapEditor(maps).set_property(high, OTHER, 0)
    testing = Testing(maps, Events(maps))
    battle = next(
        i for i in range(256, 512) if testing.battle_map(i, high) == high
    )  # fmt: skip
    assert fight(maps, high, battle).ram[CHOSEN] & 0x3F == copy


def test_the_final_battle_keeps_its_own(maps):
    """It has a background of its own, wherever it is."""
    testing = Testing(maps, Events(maps))
    number = testing.battle_map(FINAL_BATTLE, None)
    OwnGraphics(maps.session).copy(BACKDROP, 1, "Mine", [number])
    assert fight(maps, number, FINAL_BATTLE).ram[CHOSEN] == 16


def test_spells_make_it_as_dark_as_the_original(maps):
    """Each background gets darker by a number of steps, from a list."""
    copy = OwnGraphics(maps.session).copy(BACKDROP, 16, "Mine", [])
    other = OwnGraphics(maps.session).copy(BACKDROP, 0, "Mine too", [])
    cpu = fight(maps)
    cpu.hooks[ONE_STEP] = lambda cpu: waits.append(1)
    steps = {}
    for number in (0, 16, copy, other):
        waits, cpu.ram[CHOSEN], before = [], number, cpu.ram[CPU_COLOURS]
        cpu.call(DARKER)
        assert cpu.ram[CPU_COLOURS] != before
        cpu.call(LIGHTER)
        assert cpu.ram[CPU_COLOURS] == before
        steps[number] = len(waits)
    assert steps == {0: 6, 16: 31, copy: 31, other: 6}


class Walker(Room):
    held = 0

    def read(self, address: int) -> int:
        if address & 0xFFFF in (0x4218, 0x4219) and address >> 16 not in (0x7E, 0x7F):
            return self.held >> 8 if address & 1 else self.held & 0xFF
        return super().read(address)


@pytest.mark.parametrize("name", ["scenes/cave", "scenes/field"])
def test_the_checks_in_the_game(maps, name):
    """Walk to and fro until a battle starts by itself."""
    testing = Testing(maps, Events(maps))
    check = check_of(testing, name)
    changed = sample(maps.session, check.start["edit"])
    cpu = Walker(build(testing, check))
    for address in SKIPPED:
        cpu.hooks[address] = lambda cpu: cpu._rtl("-", 0)
    assert cpu.go(frozenset([FIELD_LOOP]), 20_000_000)
    for turn in range(80):
        cpu.held = (RIGHT, LEFT)[turn % 2]
        if cpu.go(frozenset([BATTLE]), 400_000):
            break
    else:
        pytest.fail("No battle started")
    cpu.held = 0
    assert cpu.go(frozenset([BATTLE_LOOP]), 40_000_000)
    assert cpu.ram[CHOSEN] & 0x1F == 17
    store = changed.session.entries(PIECES)[17]
    drawn = pack_tiles(unpack_tiles(store, 3), 4)
    cells = picture(cpu)[:CELLS]
    for (piece, _), (shown, _) in zip(layout_of(changed.session, 17), cells, strict=False):
        assert shown == drawn[piece * PIECE : (piece + 1) * PIECE]
