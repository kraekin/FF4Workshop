"""Own tilesets and colours, in the game's own code. The 3 MB ROM must show the same."""

import pytest
from field_screen import Room
from test_data_game import check_of

from ff4workshop.codecs.graphics import pack_tiles, unpack_tiles
from ff4workshop.project.session import Session
from ff4workshop.rom.checksum import SIZE_3MB, SIZE_BYTE
from ff4workshop.rom.space import LARGE_SIZE
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.own_graphics import (
    COLOURS,
    FOUR_BIT_SETS,
    TILESET,
    OwnGraphics,
    tileset_like,
)
from ff4workshop.services.pictures.store import Store, moving_of, pieces_of
from ff4workshop.services.sample_edits import sample
from ff4workshop.services.story import load_points
from ff4workshop.services.test_sheet import build
from ff4workshop.services.testing import Options, Testing
from ff4workshop.services.tiles import ANIMATED, TileSet

MAIN_LOOP = 0x0080AF
SOUND = 0x048000, 0x048004
COUNTER = 0x067A
"""Goes up with every picture. What moves and lights up follows it."""
TILES, FLAGS = slice(0x14800, 0x14C00), slice(0x0EDB, 0x0FDB)
MOVING = slice(0x15000, 0x15600)
SYLVAN = 15
TOWN, AIRSHIP = 0, 192
UP, DOWN, LEFT, RIGHT = 0x0800, 0x0400, 0x0200, 0x0100
A_BUTTON = 0x0080
BATTLE, TITLE = 0x038000, 0x0085FA
"""The whole battle, from the field."""
PIECE, LOADED = 32, 384


def walkable(maps: Maps, number: int) -> tuple[int, int]:
    """A place where nothing starts by itself."""
    game_map = maps.get(number)
    flags, grid = maps.tile_flags(game_map.graphics), game_map.grid
    return next(
        grid.place(cell)
        for cell, tile in enumerate(game_map.layer1)
        if flags[tile].walkable and not (flags[tile].trigger or flags[tile].exit)
        and 8 < cell % 32 < 24 and 8 < cell // 32 < 24
    )  # fmt: skip


def room(maps: Maps, number: int, at: tuple[int, int]) -> Room:
    point = next(p for p in load_points() if p.name == "Baron as a Paladin")
    cpu = Room(Testing(maps, Events(maps)).on_tile(Options(point=point), number, *at))
    for address in SOUND:
        cpu.hooks[address] = lambda cpu: cpu._rtl("sound", 0)
    assert cpu.go(frozenset([MAIN_LOOP]), 20_000_000)
    return cpu


def seen(cpu: Room, time: int) -> tuple:
    """Everything a tileset decides, at a moment of the animation.

    The game loads more than most tilesets have. What follows them is not in the 2 MB ROM any
    more, and no tile shows it.
    """
    while cpu.ram[COUNTER] != time:
        cpu.next_screen()
    tiles, flags, moving = (bytes(cpu.ram[part]) for part in (TILES, FLAGS, MOVING))
    pieces = {(tiles[i] | tiles[i + 1] << 8) & 0x3FF for i in range(0, len(tiles), 2)}
    shown = [bytes(cpu.vram[i * PIECE : (i + 1) * PIECE]) for i in sorted(pieces)]
    return tiles, flags, moving, shown, bytes(cpu.vram[LOADED * PIECE :]), bytes(cpu.colours)


@pytest.fixture
def maps(rom) -> Maps:
    maps = Maps(Session.new(rom, "Test"))
    maps.session.set_expanded(True)
    return maps


def a_map_with(maps: Maps, graphics: int) -> int:
    fits = {}
    for number in MapEditor(maps).maps_with(graphics):
        try:
            fits[number] = walkable(maps, number)
        except StopIteration:
            continue
        # The Sylvan Cave has lights of its own.
        if graphics != 9 or maps.get(number).palette == SYLVAN:
            return number
    return next(iter(fits))


@pytest.mark.parametrize("graphics", range(16))
def test_a_copy_looks_the_same(maps, graphics):
    number = a_map_with(maps, graphics)
    at = walkable(maps, number)
    before = room(maps, number, at)
    own = OwnGraphics(maps.session)
    own.copy(TILESET, graphics, "Mine", [number])
    own.copy(COLOURS, maps.get(number).palette, "Mine", [number])
    assert maps.get(number).graphics >= 32 <= maps.get(number).palette
    assert len(build_rom(maps.session)) == 0x300000
    after = room(maps, number, at)
    for time in (0, 40, 97):
        assert seen(before, time) == seen(after, time)


class Walker(Room):
    held = 0

    def read(self, address: int) -> int:
        if address & 0xFFFF in (0x4218, 0x4219) and address >> 16 not in (0x7E, 0x7F):
            return self.held >> 8 if address & 1 else self.held & 0xFF
        return super().read(address)

    @property
    def map(self) -> int:
        return self.ram[0x1702]

    def walk(self, button: int, until) -> None:
        self.held = button
        for _ in range(900):
            self.next_screen()
            if until(self):
                break
        else:
            pytest.fail("Nothing happened")
        self.held = 0
        self.next_screen(60)


def the_check(maps: Maps, name: str, tile=None) -> tuple[Maps, Walker]:
    testing = Testing(maps, Events(maps))
    check = check_of(testing, name)
    changed = sample(maps.session, check.start["edit"])
    rom = build(testing, check)
    if tile:
        point = next(p for p in load_points() if p.name == check.start["point"])
        number, *at = tile
        rom = Testing(changed, Events(changed)).on_tile(Options(point=point), number, *at)
    assert len(rom) == LARGE_SIZE and rom[SIZE_BYTE] == SIZE_3MB
    cpu = Walker(rom)
    for address in SOUND:
        cpu.hooks[address] = lambda cpu: cpu._rtl("sound", 0)
    assert cpu.go(frozenset([MAIN_LOOP]), 20_000_000)
    return changed, cpu


def pieces_right(changed: Maps, cpu: Walker, number: int) -> bool:
    """Whether the video memory has the pieces of the tileset that a map has now."""
    graphics = changed.get(number).graphics
    place, store = pieces_of(changed.session, graphics), Store(changed.session)
    if tileset_like(changed.session, graphics) in FOUR_BIT_SETS:
        return bytes(cpu.vram[: 32 * 60]) == store.read(place.start, 32 * 60)
    data = store.read(place.start, 24 * 60)
    return bytes(cpu.vram[: 32 * 60]) == pack_tiles(unpack_tiles(data, 3), 4)


def test_into_a_house_and_out_again(maps):
    changed, cpu = the_check(maps, "own/town", (TOWN, 20, 27))
    first = bytes(cpu.colours[32:256])
    assert pieces_right(changed, cpu, TOWN)
    cpu.walk(UP, lambda cpu: cpu.map != TOWN)
    assert pieces_right(changed, cpu, cpu.map) and not pieces_right(changed, cpu, TOWN)
    cpu.walk(DOWN, lambda cpu: cpu.map == TOWN)
    assert pieces_right(changed, cpu, TOWN) and bytes(cpu.colours[32:256]) == first


def test_a_new_tile(maps):
    """The game loads its pieces, rows of colours and properties, and the party can go on it."""
    changed, cpu = the_check(maps, "own/new")
    tile, tileset = changed.get(TOWN).layer1[26 * 32 + 17], changed.get(TOWN).graphics
    assert tile == changed.get(TOWN).layer1[26 * 32 + 18] == 114 and tileset == 32
    words = MapEditor(changed).tile_words(tileset, tile)
    assert [word >> 10 & 7 for word in words] == [4, 4, 1, 1]
    tiles, flags = bytes(cpu.ram[TILES]), bytes(cpu.ram[FLAGS])
    loaded = [tiles[i] | tiles[i + 1] << 8 for i in range(0, len(tiles), 2)]
    assert loaded[tile::128] == list(words) and flags[tile * 2 : tile * 2 + 2] == b"\1\0"
    for word, colour in zip(words, (5, 5, 6, 6), strict=True):
        piece = word & 0x3FF
        assert (
            unpack_tiles(bytes(cpu.vram[piece * 32 : piece * 32 + 32]), 4) == bytes([colour]) * 64
        )
    assert pieces_right(changed, cpu, TOWN)
    cpu.walk(RIGHT, lambda cpu: cpu.ram[0x1706] == 17)
    cpu.walk(UP, lambda cpu: cpu.ram[0x1707] == 26)


@pytest.mark.parametrize(("name", "number"), [("build/room", 27), ("build/town", TOWN)])
def test_a_built_tileset(maps, name, number):
    """Everything that tiles took along is there in the game, and it moves."""
    changed, cpu = the_check(maps, name)
    here, store = changed.get(number), Store(changed.session)
    entries, own = changed.session.entries, here.graphics
    assert own == 32 == here.palette and cpu.map == number
    assert bytes(cpu.ram[TILES]) == entries("mapTilesets")[own]
    assert bytes(cpu.ram[FLAGS]) == entries("mapTileProperties")[own]
    place, moving = pieces_of(changed.session, own), moving_of(changed.session, own)
    pixels = unpack_tiles(store.read(place.start, place.length), 3)
    video = bytes(cpu.vram[: LOADED * PIECE])
    shown = {word & 0x3FF for t in range(128) for word in MapEditor(changed).tile_words(own, t)}
    for piece in shown - set(ANIMATED):
        at = piece * PIECE
        assert video[at : at + PIECE] == pack_tiles(pixels[piece * 64 : piece * 64 + 64], 4)
    data = pack_tiles(unpack_tiles(store.read(moving.start, moving.length), 3), 4)
    assert bytes(cpu.ram[0x15000:0x15800]) == data
    colours = TileSet(changed.session, own, 32).base_colours[16:]
    loaded = bytes(cpu.colours[32:256])
    for row in range(7):  # The halves that no tile shows can be something else.
        half = [loaded[i] | loaded[i + 1] << 8 for i in range(row * 32, row * 32 + 16, 2)]
        assert half[1:] == colours[row * 16 + 1 : row * 16 + 8]


def test_the_party_walks_in_a_built_room(maps):
    _, cpu = the_check(maps, "build/room")
    cpu.walk(LEFT, lambda cpu: cpu.ram[0x1706] == 11)
    cpu.held = LEFT
    cpu.next_screen(90)
    assert cpu.ram[0x1706] <= 11


def test_after_a_battle(maps):
    changed, cpu = the_check(maps, "own/water")
    fights = []

    def fight(cpu):
        """The battle loads its own graphics over everything."""
        fights.append(cpu.ram[0x1800])
        cpu.vram[:] = b"\xaa" * len(cpu.vram)
        cpu._rtl("battle", 0)

    cpu.hooks[BATTLE] = fight
    cpu.walk(LEFT, lambda cpu: fights or cpu.ram[0x1706] <= 13)
    while not fights:
        cpu.walk(RIGHT, lambda cpu: fights or cpu.ram[0x1706] >= 16)
        cpu.walk(LEFT, lambda cpu: fights or cpu.ram[0x1706] <= 13)
    cpu.next_screen(120)
    assert cpu.map == 111 and pieces_right(changed, cpu, 111)


def test_the_lights_check_starts(maps):
    _, cpu = the_check(maps, "own/lights")
    cpu.next_screen(60)
    assert cpu.go(frozenset([MAIN_LOOP]), 20_000_000)


def test_a_new_game(maps):
    """From power-on over the title screen and the first menu to the scene on the airship."""
    testing = Testing(maps, Events(maps))
    check = check_of(testing, "own/start")
    rom, changed = build(testing, check), sample(maps.session, check.start["edit"])
    assert len(rom) == LARGE_SIZE and rom[SIZE_BYTE] == SIZE_3MB
    cpu, seen = Walker(rom), []
    for address in SOUND:
        cpu.hooks[address] = lambda cpu: cpu._rtl("sound", 0)
    cpu.hooks[TITLE] = lambda cpu: (seen.append("title"), cpu._rts("title", 0))
    for turn in range(30):
        cpu.held = A_BUTTON * (turn % 2)
        cpu.go(frozenset(), 1_000_000)
        if cpu.map == AIRSHIP and pieces_right(changed, cpu, AIRSHIP):
            break
    assert seen == ["title"] and cpu.map == AIRSHIP and pieces_right(changed, cpu, AIRSHIP)
