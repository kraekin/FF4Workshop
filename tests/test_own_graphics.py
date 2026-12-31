"""Own tilesets and colours for maps: copies, what they change, and the 3 MB ROM."""

import re
from importlib import resources
from itertools import pairwise

import pytest

from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import MOVING_PICTURE, TILE_PICTURE, DataRef
from ff4workshop.patches import load_patch
from ff4workshop.project.session import Session
from ff4workshop.rom import graphics as places
from ff4workshop.rom.checksum import SIZE_2MB, SIZE_3MB, SIZE_BYTE, has_valid_checksum
from ff4workshop.rom.space import EXPANDED_SIZE, LARGE_SIZE
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.export import build_rom, fits, rom_size, space_report
from ff4workshop.services.map_choices import options
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.new_rooms import usual_room
from ff4workshop.services.own_data import graphics_data
from ff4workshop.services.own_graphics import (
    COLOURS,
    TILESET,
    OwnGraphics,
    stamp_keys,
)
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.pictures.pages import PIECES
from ff4workshop.services.stamps import StampLibrary
from ff4workshop.services.tiles import TileSet

TOWN, HOUSE = 4, 5
BARON = 1
TIMES = 0, 9, 40, 123


@pytest.fixture
def maps(rom) -> Maps:
    return Maps(Session.new(rom, "Test"))


@pytest.fixture
def own(maps) -> OwnGraphics:
    return OwnGraphics(maps.session)


def look(session: Session, graphics: int, palette: int) -> list:
    tiles = TileSet(session, graphics, palette)
    result = []
    for time in TIMES:
        tiles.advance(time)
        result.append((list(tiles.behind), list(tiles.front), tiles.colours(time)))
    return result


@pytest.mark.parametrize("graphics", range(16))
def test_a_copy_looks_like_the_original(maps, own, graphics):
    palette = usual_room(maps, graphics).palette
    copy = own.copy(TILESET, graphics, "Mine", [])
    colours = own.copy(COLOURS, palette, "Mine", [])
    before, after = (look(maps.session, *one) for one in ((graphics, palette), (copy, colours)))
    # The rows of colours that the original has are the same. All others are in the game too.
    assert before == after
    assert maps.tile_flags(copy) == maps.tile_flags(graphics)
    assert usual_room(maps, copy).palette == palette


def test_a_copy_changes_alone(maps, own):
    session, editor = maps.session, MapEditor(maps)
    originals = {
        key: tuple(session.original(key))[:16] for key in ("mapTilesets", "mapTileProperties")
    }
    copy = own.copy(TILESET, TOWN, "My town", [BARON])
    colours = own.copy(COLOURS, maps.get(BARON).palette, "My colours", [BARON])
    book = PictureBook(maps, Catalog(maps.session, maps.labels))
    page = book.pages[DataRef(TILE_PICTURE, copy)]
    cell = page.views[1].picture.cells[3]
    with session.step("Draw"):
        book.store.write({cell.at: b"\x55" * 24})
        book.store.write({page.colours[0].places[17]: b"\x1f\x00"})
        moving = book.pages[DataRef(MOVING_PICTURE, copy)].views[0].picture.cells[5]
        book.store.write({moving.at: b"\x77" * 24})
    editor.set_tile_flag(copy, 9, 14, True, BARON)
    editor.set_tile_word(copy, 9, 0, 0x1234, BARON)
    editor.pieces.own_copy(DataRef(TILE_PICTURE, copy), 1, BARON)
    assert session.entries("tilesetPieces")[copy - 32][72:96] == b"\x55" * 24
    assert session.entries("tilesetMoving")[copy - 32][120:144] == b"\x77" * 24
    assert session.entries("mapPalettes")[colours][:] != session.original("mapPalettes")[colours]
    for key, before in originals.items():
        assert tuple(session.entries(key))[:16] == before
    assert not {key for key in session.changed_tables() if key.startswith("mapGraphics")}
    assert (
        TileSet(session, TOWN, TOWN).behind
        == TileSet(Session.new(session.rom, "Clean"), TOWN, TOWN).behind
    )


def test_the_rom_grows_and_shrinks(maps, own, rom):
    session = maps.session
    assert rom_size(session) == 1 and build_rom(session) == rom.data
    copy = own.copy(TILESET, HOUSE, "Mine", [7])
    built = build_rom(session)
    assert rom_size(session) == 3 and len(built) == LARGE_SIZE
    assert built[SIZE_BYTE] == SIZE_3MB and has_valid_checksum(built)
    assert {use.name for use in space_report(session)} >= {"Own tilesets", "Own colours of maps"}
    own.delete(TILESET, copy, 7)
    assert maps.get(7).graphics == HOUSE
    built = build_rom(session)
    assert rom_size(session) == 2 and len(built) == EXPANDED_SIZE and built[SIZE_BYTE] == SIZE_2MB
    for _ in range(2):
        session.undo()
    assert not session.expanded and build_rom(session) == rom.data


def test_a_smaller_rom_has_no_room_for_them(maps, own):
    own.copy(COLOURS, 4, "Mine", [])
    assert fits(maps.session) and not fits(maps.session, expanded=False)


def test_a_project_keeps_them(maps, own, tmp_path):
    session = maps.session
    copy = own.copy(TILESET, 14, "Wet cave", [BARON])
    own.copy(COLOURS, 14, "Wet", [BARON])
    session.project.rom_path = tmp_path / "game.sfc"
    session.project.rom_path.write_bytes(session.rom.data)
    session.save(tmp_path / "game.ff4proj")
    again = Session.open(tmp_path / "game.ff4proj")
    assert build_rom(again) == build_rom(session)
    assert options(Maps(again), "graphics")[copy] == "Wet cave"


def test_they_can_all_be_taken(maps, own):
    for what, most in ((TILESET, places.OWN_TILESETS), (COLOURS, places.OWN_PALETTES)):
        numbers = [own.copy(what, i % 16, f"Mine {i}", []) for i in range(most)]
        assert numbers == list(range(32, 64)) and own.why_full(what)
        with pytest.raises(DataError, match="taken"):
            own.copy(what, 1, "One more", [])
    assert len(build_rom(maps.session)) == LARGE_SIZE
    own.delete(TILESET, 40)
    assert own.copy(TILESET, 41, "Mine again", []) == 40


def test_originals_cannot_be_deleted(own):
    with pytest.raises(DataError, match="original"):
        own.delete(TILESET, TOWN)


def test_stamps_go_with_a_tileset(maps, own, tmp_path):
    from ff4workshop.services.painting import Pattern

    copy, other = (own.copy(TILESET, TOWN, name, []) for name in "ab")
    library = StampLibrary(tmp_path / "stamps.json")
    library.add("Original", TOWN, Pattern.single(1))
    library.add("Own", stamp_keys(maps.session, copy)[0], Pattern.single(2))
    names = {
        number: [s.name for s in library.for_tileset(*stamp_keys(maps.session, number))]
        for number in (TOWN, copy, other)
    }
    assert names == {TOWN: ["Original"], copy: ["Original", "Own"], other: ["Original"]}


def test_nothing_in_the_third_megabyte_overlaps(maps, own):
    for i in range(32):
        own.copy(TILESET, i % 16, "", [])
        own.copy(COLOURS, i, "", [])
    found = [(at, at + len(data)) for at, data, _ in graphics_data(maps.session)]
    found += [
        (change.offset, change.offset + len(change.after))
        for change in load_patch("graphics")
        if change.offset >= EXPANDED_SIZE
    ]
    found.sort()
    assert found[0][0] >= EXPANDED_SIZE and found[-1][1] <= LARGE_SIZE
    assert all(before[1] <= after[0] for before, after in pairwise(found))


def test_the_patch_knows_the_same_places():
    text = resources.files("ff4workshop.patches").joinpath("graphics.asm").read_text("utf-8")
    found = dict(re.findall(r"^!(\w+) = (\$?[0-9A-F]+)\b", text, re.MULTILINE))
    value = {k: int(v[1:], 16) if v.startswith("$") else int(v) for k, v in found.items()}
    for name, offset in (
        ("Properties", places.PROPERTIES), ("Palettes", places.PALETTES),
        ("Halves", places.HALVES), ("ActsLike", places.TILESETS_LIKE),
        ("ColoursLike", places.COLOURS_LIKE), ("SpriteMoves", places.SPRITE_MOVES),
        ("SpriteColours", places.SPRITE_COLOURS),
    ):  # fmt: skip
        cpu = value[name]
        assert (cpu >> 16) * 0x8000 + (cpu & 0x7FFF) == offset, name
    assert value["OwnBank"] * 0x8000 == places.tileset_place(0)
    assert value["FirstOwn"] == places.FIRST_TILESET
    more = resources.files("ff4workshop.patches").joinpath("extras.asm").read_text("utf-8")
    for name in ("SpriteMoves", "SpriteBank", "FirstSprite"):
        assert (
            re.search(rf"^!{name} = (\$?[0-9A-F]+)", more, re.MULTILINE)[1]
            == re.search(rf"^!{name} = (\$?[0-9A-F]+)", text, re.MULTILINE)[1]
        )
    assert value["SpriteBank"] * 0x8000 == places.sprite_place(0)
    assert value["FirstSprite"] == places.FIRST_SPRITE
    assert value["Tiles"] == places.PIECES and value["Moving"] == places.PIECES + places.TILES


@pytest.mark.parametrize("number", range(16))
def test_a_copy_shows_the_same_pieces(rom, number):
    """Both pages have all pieces that the game loads for it, in the same places and colours."""
    maps = Maps(Session.new(rom, "Test"))
    OwnGraphics(maps.session).copy(TILESET, number, "Mine", [])
    book = PictureBook(maps, Catalog(maps.session, maps.labels))
    old, new = (book.pages[DataRef(TILE_PICTURE, i)] for i in (number, 32))
    pictures = []
    for page in (old, new):
        view = next(i for i, view in enumerate(page.views) if view.name == PIECES)
        pictures.append((page.views[view].picture, book.drawing(page, view)))
    (before, drawn), (after, copied) = pictures
    assert len(before.cells) <= len(after.cells) and before.columns == after.columns
    for at, cell in enumerate(before.cells):
        x, y = at % 16 * 8 + 3, at // 16 * 8 + 4
        if cell:
            assert after.cells[at].row == cell.row, at
            assert copied.colour_at(x, y) == drawn.colour_at(x, y), at


def test_pieces_are_not_shown_in_the_colours_of_unused_tiles(rom):
    """The chair in houses. The original fills unused tiles with it, in blue."""
    maps = Maps(Session.new(rom, "Test"))
    page = PictureBook(maps, Catalog(maps.session, maps.labels)).pages[DataRef(TILE_PICTURE, 5)]
    assert [page.views[page.start].picture.cells[i].row for i in (184, 185)] == [1, 1]
