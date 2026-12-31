"""Graphics and colours: what the pages show, drawing, sharing, and PNG files."""

import random

import pytest

from ff4workshop.codecs.graphics import to_rgb
from ff4workshop.errors import DataError, WorkshopError
from ff4workshop.model.data_refs import (
    BACKDROP,
    LIGHTS,
    MONSTER,
    MONSTER_PICTURE,
    PORTRAIT,
    SCREEN_PICTURE,
    SPELL,
    SPRITE_PICTURE,
    SUMMON_PICTURE,
    TILE_PICTURE,
    WORLD_PICTURE,
    DataRef,
)  # fmt: skip
from ff4workshop.model.pictures import FLIP_X, FLIP_Y, Cell, Colours, Form, Picture
from ff4workshop.project.session import Session
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.export import build_rom
from ff4workshop.services.maps import Maps
from ff4workshop.services.monster_pictures import MonsterPictures
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.pictures.drawing import Drawing, pack, unpack
from ff4workshop.services.pictures.exchange import Image, import_image
from ff4workshop.services.pictures.links import PictureLinks
from ff4workshop.services.pictures.store import GRAPHICS, TABLES, Store
from ff4workshop.services.scene import Scene
from ff4workshop.services.tiles import TileSet
from ff4workshop.services.world_tiles import WorldTileSet


class _Memory:
    """A store without a game."""

    def __init__(self, data: bytes, own: int | None = None) -> None:
        self.data, self.own = data, len(data) if own is None else own

    def read(self, start: int, length: int) -> bytes:
        return self.data[start : start + length]

    def is_stored(self, at: int, size: int) -> bool:
        return at + size <= self.own


def _colours(count: int = 8) -> tuple[Colours, list[int]]:
    values = [i * 0x421 for i in range(count)]
    return Colours("Greys", tuple(range(0, count * 2, 2))), values


def _image(drawing: Drawing, values: list[int], change=None) -> Image:
    """What another program would give back, without the list of colours."""
    pixels = [(*to_rgb(values[p]), 255) if p else (0, 0, 0, 0) for p in drawing.pixels]
    for at, colour in (change or {}).items():
        pixels[at] = (*to_rgb(colour), 255) if colour is not None else (9, 9, 9, 0)
    picture = drawing.picture
    return Image(picture.width, picture.height, bytes(v for pixel in pixels for v in pixel))


@pytest.fixture
def book(rom) -> PictureBook:
    maps = Maps(Session.new(rom, "Test"))
    return PictureBook(maps, Catalog(maps.session, maps.labels))


# Drawing, without a ROM


@pytest.mark.parametrize("form", list(Form))
def test_pieces_survive_a_round_trip(form):
    data = random.Random(1).randbytes(form.size * 20)
    assert pack(form, unpack(form, data)) == data


def test_a_piece_changes_everywhere_it_is_shown():
    data = pack(Form.THREE_BITS, bytes(128))
    cells = (Cell(0), Cell(0, FLIP_X), Cell(0, FLIP_Y, 1), Cell(24))
    drawing = Drawing(_Memory(data), Picture(Form.THREE_BITS, 2, cells, 8))
    assert drawing.put(1, 0, 5) == [0, 1, 2]
    assert drawing.pixels[1] == 5
    assert drawing.pixels[14] == 5
    assert drawing.pixels[15 * 16 + 1] == 8 + 5
    assert list(drawing.changes()) == [0]
    assert unpack(Form.THREE_BITS, drawing.changes()[0])[1] == 5


def test_drawing_through_a_mirrored_piece():
    drawing = Drawing(
        _Memory(bytes(24)), Picture(Form.THREE_BITS, 1, (Cell(0, FLIP_X | FLIP_Y),), 8)
    )
    drawing.put(0, 0, 3)
    assert drawing.pixels[0] == 3
    assert drawing.piece(0)[63] == 3


def test_what_cannot_be_drawn_on():
    picture = Picture(Form.THREE_BITS, 3, (Cell(0), None, Cell(24)), 8)
    drawing = Drawing(_Memory(bytes(48), own=24), picture)
    assert drawing.put(9, 0, 1) == []
    assert drawing.put(17, 0, 1) == []
    assert drawing.put(0, 0, 8) == []
    assert drawing.put(-1, 0, 1) == []
    assert drawing.changes() == {}


def test_filling_stays_within_a_colour_and_row():
    cells = (Cell(0, 0, 0), Cell(24, 0, 0), Cell(48, 0, 1))
    drawing = Drawing(_Memory(bytes(72)), Picture(Form.THREE_BITS, 3, cells, 8))
    assert len(drawing.area(3, 3)) == 128
    for y in range(8):
        drawing.put(10, y, 2)
    assert len(drawing.area(3, 3)) == 80


# PNG files, without a ROM


_CELLS = Cell(0), Cell(24)


def _drawing(cells=_CELLS, own=None) -> Drawing:
    data = pack(Form.THREE_BITS, bytes(i % 8 for i in range(128)))
    return Drawing(_Memory(data, own), Picture(Form.THREE_BITS, 2, cells, 8))


def test_an_unchanged_image_changes_nothing():
    colours, values = _colours()
    values[5] = values[4]
    drawing = _drawing()
    result = import_image(drawing, colours, values, _image(drawing, values), adapt=False)
    assert result.is_empty and not result.unknown


def test_the_unused_bit_of_a_colour_does_not_count():
    """The game has it set in some colours, and a file cannot have it."""
    colours, values = _colours()
    values[5] = values[4]
    marked = [value | 0x8000 if number % 3 else value for number, value in enumerate(values)]
    drawing = _drawing()
    result = import_image(drawing, colours, marked, _image(drawing, marked), adapt=False)
    assert result.is_empty and not result.unknown


def test_an_image_of_the_wrong_size():
    colours, values = _colours()
    with pytest.raises(WorkshopError, match="16 by 8 pixels, but it is 8 by 8"):
        import_image(_drawing(), colours, values, Image(8, 8, bytes(256)), adapt=False)


def test_an_unknown_colour_becomes_the_nearest_one():
    colours, values = _colours()
    drawing = _drawing()
    image = _image(drawing, values, {1: 0x421 * 3 + 1, 2: None})
    result = import_image(drawing, colours, values, image, adapt=False)
    assert (result.unknown, result.squeezed, result.new_colours) == (1, 1, {})
    assert drawing.pixels[1] == 3
    assert drawing.pixels[2] == 0


def test_an_unknown_colour_takes_the_place_of_an_unused_one():
    colours, values = _colours()
    drawing = Drawing(_Memory(bytes(24)), Picture(Form.THREE_BITS, 1, (Cell(0),), 8))
    values[7] = values[2]
    image = _image(drawing, values, {0: 0x1F, 1: values[2]})
    result = import_image(drawing, colours, values, image, adapt=True)
    assert result.new_colours == {1: 0x1F}
    assert result.squeezed == 0
    assert list(drawing.pixels[:2]) == [1, 2]


def test_more_colours_than_fit():
    colours, values = _colours()
    drawing = _drawing()
    image = _image(drawing, values, {i: 0x1F - i for i in range(16)})
    result = import_image(drawing, colours, values, image, adapt=True)
    assert result.unknown == 16
    assert result.squeezed == 16 and not result.new_colours


def test_copies_that_were_drawn_differently():
    colours, values = _colours()
    drawing = _drawing((Cell(0), Cell(0)))
    image = _image(drawing, values, {0: values[1], 8: values[2]})
    assert import_image(drawing, colours, values, image, adapt=False).unlike == 1
    drawing = _drawing((Cell(0), Cell(0)))
    image = _image(drawing, values, {8: values[2]})
    result = import_image(drawing, colours, values, image, adapt=False)
    assert result.unlike == 0
    assert drawing.pixels[0] == drawing.pixels[8] == 2


def test_pieces_of_something_else_stay():
    colours, values = _colours()
    drawing = _drawing(own=24)
    image = _image(drawing, values, {8: values[2]})
    result = import_image(drawing, colours, values, image, adapt=False)
    assert result.foreign == 1 and result.is_empty


def test_a_list_of_colours_keeps_the_numbers():
    """Two equal colours can only be told apart by their numbers."""
    colours, values = _colours()
    values[5] = values[4]
    drawing = _drawing()
    numbers = bytearray(drawing.pixels)
    numbers[0] = 5
    image = _image(drawing, values, {0: values[5]})
    table = tuple(map(to_rgb, values))
    image = Image(image.width, image.height, image.rgba, bytes(numbers), table)
    import_image(drawing, colours, values, image, adapt=False)
    assert drawing.pixels[0] == 5


# With the game


def test_every_page_can_be_drawn_and_stored_again(book):
    """Storing all pieces of all pages gives the original bytes."""
    seen = set()
    for page in book.pages.values():
        for view in range(len(page.views)):
            drawing = book.drawing(page, view)
            for at, form in drawing.picture.pieces().items():
                if (at, form) not in seen:
                    seen.add((at, form))
                    assert pack(form, drawing.piece(at)) == book.store.read(at, form.size)
        for colours in page.colours:
            rows = {cell.row for view in page.views for cell in view.picture.cells if cell}
            assert len(colours.places) >= (max(rows, default=0) + 1) * page.row_size or not rows


def test_the_pages_show_all_graphics(book):
    """Every byte of the graphics is on some page, except those listed here, and empty pieces of
    tilesets that no tile shows."""
    session, shown = book.session, bytearray(len(book.session.rom.data))
    for page in book.pages.values():
        for view in page.views:
            for at, form in view.picture.pieces().items():
                shown[at : at + form.size] = b"\1" * form.size
    hidden = {}
    for key in GRAPHICS:
        table = session.table(key)
        rest = shown[table.offset : table.end].count(0)
        if key.startswith("mapGraphics"):
            size = 32 if key in ("mapGraphics0", "mapGraphics15") else 24
            for at in range(table.offset, table.end - size + 1, size):
                if not any(shown[at : at + size]) and not any(session.rom.data[at : at + size]):
                    rest -= size
        # Some tables end with a few bytes that are not enough for a piece.
        if rest >= 16 + 1:
            hidden[key] = rest
    assert hidden.pop("solarSystemGraphics") == 1024
    # Moving pieces always take the places of 16, and 8 of the towers are past what is loaded.
    assert hidden.pop("mapGraphics1") == 2 * 24
    assert hidden.pop("mapGraphics8") == (12 + 8) * 24
    assert hidden == {}


def test_every_colour_can_be_changed_somewhere(book):
    places = {
        at for page in book.pages.values() for colours in page.colours for at in colours.places
    }
    missing = {}
    for key in TABLES[len(GRAPHICS) :]:
        table = book.session.table(key)
        rest = [at for at in range(table.offset, table.end, 2) if at not in places]
        if rest:
            missing[key] = len(rest)
    # The first row of a map's colours is never loaded, and the program replaces the others.
    assert missing == {"mapPalettes": 256, "windowPalette": 4, "worldPalettes": 10}


def test_a_drawing_is_exported(book):
    page = book.pages[DataRef(PORTRAIT, 1)]
    drawing = book.drawing(page, 0)
    drawing.put(3, 4, 6)
    book.save(page, drawing)
    session = book.session
    assert session.undo_name == "Draw"
    data = build_rom(session)
    at = page.views[0].picture.cells[0].at
    assert unpack(Form.THREE_BITS, data[at : at + 24])[4 * 8 + 3] == 6
    changed = [i for i, (a, b) in enumerate(zip(data, session.rom.data, strict=True)) if a != b]
    assert all(at <= i < at + 24 or 0x7FDC <= i < 0x7FE0 for i in changed)
    assert [row.name for row in book.rows() if row.changed] == ["Kain"]
    book.restore_picture(page)
    assert not any(row.changed for row in book.rows())
    assert build_rom(session) == session.rom.data
    assert session.undo() == page.ref
    assert book.is_picture_changed(page.ref)


def test_colours_are_changed_and_kept_apart(book):
    page = book.pages[DataRef(MONSTER_PICTURE, 0)]
    colours = page.colours[0]
    before = book.colour_values(colours)
    book.set_colours(page, colours, {3: 0x7C1F}, merge="same")
    book.set_colours(page, colours, {3: 0x7C00}, merge="same")
    assert book.colour_values(colours) == [*before[:3], 0x7C00, *before[4:]]
    assert book.are_colours_changed(colours)
    assert not book.are_colours_changed(page.colours[1])
    book.session.undo()
    assert book.colour_values(colours) == before
    assert book.session.undo_name is None


def test_the_unused_bit_of_a_colour_stays(book):
    store = book.store
    for page in book.pages.values():
        for colours in page.colours[:1]:
            for number, at in enumerate(colours.places):
                if at is not None and store.colour(at) & 0x8000:
                    book.set_colours(page, colours, {number: 5})
                    assert store.colour(at) == 0x8005
                    return
    pytest.skip("No colour has it")


def test_colours_of_the_program_cannot_be_changed(book):
    page = book.pages[DataRef(TILE_PICTURE, 1)]
    colours = page.colours[0]
    assert colours.places[1] is None and "Custom" in colours.notes[1]
    book.set_colours(page, colours, {1: 5})
    assert book.session.undo_name is None


def test_writing_only_reaches_graphics(book):
    with pytest.raises(DataError):
        book.store.write({0x8000: b"\0"})
    assert not book.store.is_stored(0x8000, 8)
    assert not book.session.is_dirty


def test_what_shares_pieces_and_colours(book):
    pages = book.pages
    names = {page.name: page.ref for page in pages.values() if page.ref.kind == MONSTER_PICTURE}
    assert "TinyMage" in book.also_shown(names["Imp"]) or book.also_shown(names["Imp"])
    assert "Eagle" not in book.also_shown(names["Imp"])
    assert book.sharing(names["Imp"]).startswith("Drawing here also changes: ")
    imp = pages[names["Imp"]]
    assert "Egg" in book.also_coloured(imp.ref, imp.colours[0], [3])
    assert book.also_coloured(imp.ref, imp.colours[2], [3]) == ["Eagle"]
    town = pages[DataRef(TILE_PICTURE, 4)]
    assert book.sharing(DataRef(SCREEN_PICTURE, 0)) == ""
    assert town.used == 4 and town.colours[0].name == "Town Exterior"


def test_lights_have_no_picture(book):
    page = book.pages[DataRef(LIGHTS, 0)]
    assert not book.has_picture(page) and page.views == ()
    book.set_colours(page, page.colours[0], {0: 0x1F})
    assert book.session.entries("towerBlueLight") != book.session.original("towerBlueLight")


def test_pages_follow_other_edits(book):
    """A monster with other colours is shown in them."""
    before = book.pages[DataRef(MONSTER_PICTURE, 0)].colours[0]
    looks = book.session.entries("monsterGraphicsProperties")[0]
    book.session.set_entry("monsterGraphicsProperties", 0, bytes((looks[0], 9, *looks[2:])))
    after = book.pages[DataRef(MONSTER_PICTURE, 0)].colours[0]
    assert (before.number, after.number) == (0, 9)


# The pages agree with what the rest of the program draws


def test_monsters_look_the_same_as_in_the_battle_window(book):
    pictures = MonsterPictures(book.session)
    for i in range(224):
        page, there = book.pages[DataRef(MONSTER_PICTURE, i)], pictures.get(i)
        drawing = book.drawing(page, 0)
        assert (drawing.picture.width, drawing.picture.height) == (there.width, there.height)
        size = max(page.row_size, 8)
        colours = [to_rgb(value) for value in book.colour_values(page.colours[0])]
        for mine, other in zip(drawing.pixels, there.pixels, strict=True):
            assert bool(mine) == bool(other)
            assert not mine or colours[mine % size] == there.colours[other]


@pytest.mark.parametrize("number", range(16))
def test_tiles_look_the_same_as_on_the_map(book, number):
    page = book.pages[DataRef(TILE_PICTURE, number)]
    for colours in page.colours[: page.used]:
        tiles = TileSet(book.session, number, colours.number)
        drawing, there = book.drawing(page, 0), tiles.colours(0)
        mine = [to_rgb(value) for value in book.colour_values(colours)]
        lit = {at for at in colours.notes if "all the time" in colours.notes[at]}
        size, width = page.row_size, drawing.picture.width
        for tile in range(128):
            left, top = tile % 16 * 16, tile // 16 * 16
            for y in range(16):
                for x in range(16):
                    a = drawing.pixels[(top + y) * width + left + x]
                    b = tiles.front[tile][y][x] or tiles.behind[tile][y][x]
                    if a not in lit and drawing.cell_at(left + x, top + y) is not None:
                        assert bool(a) == bool(b)
                        assert not a or mine[a] == there[b], (tile, x, y, a, b, size)


@pytest.mark.parametrize("world", range(3))
def test_world_tiles_look_the_same_as_on_the_map(book, world):
    page = book.pages[DataRef(WORLD_PICTURE, world)]
    tiles, drawing = WorldTileSet(book.session, world), book.drawing(page, 0)
    there, mine = tiles.colours(0), [to_rgb(v) for v in book.colour_values(page.colours[0])]
    lit = {at for at, text in page.colours[0].notes.items() if "all the time" in text}
    for tile in range(128):
        left, top = tile % 16 * 16, tile // 16 * 16
        for y in range(16):
            for x in range(16):
                a = drawing.pixels[(top + y) * 256 + left + x]
                b = tiles.behind[tile][y][x]
                if a not in lit:
                    assert not (a or b) or mine[a] == there[b]


# What else shows the graphics


def test_a_map_is_drawn_again(book):
    maps = Maps(book.session)
    scene = Scene(maps, maps.get(0))
    page = book.pages[DataRef(TILE_PICTURE, scene.map.graphics)]
    assert scene.is_current()
    monster = book.pages[DataRef(MONSTER_PICTURE, 0)]
    book.set_colours(monster, monster.colours[0], {1: 5})
    assert scene.is_current()
    book.set_colours(page, page.colours[0], {page.row_size + 2: 5})
    assert not scene.is_current()


def test_edits_past_the_end_of_a_table_are_seen(book):
    """A tileset goes on into the graphics that are stored after it."""
    session = book.session
    table = session.table("mapGraphics4")
    piece = (table.end - table.offset) // 24
    assert TileSet(session, 4, 0).graphic_count > piece
    before = TileSet(session, 4, 0).graphic(piece, 1)
    Store(session).write({table.end: b"\xff" * 24})
    assert session.changed_tables() == ["mapGraphics5"]
    assert TileSet(session, 4, 0).graphic(piece, 1) != before


def test_links_lead_there_and_back(book):
    links = PictureLinks(Maps(book.session))
    picture = links.picture_of(DataRef(MONSTER, 7))
    assert picture in book.pages
    assert links.home_of(picture).data == DataRef(MONSTER, 7)
    names = Catalog(book.session, Maps(book.session).labels)
    for spell, name in ((0x31, "Imp"), (0x36, "Shiva"), (0x3E, "Asura"), (0x3F, "Bahamut")):
        picture = links.picture_of(DataRef(SPELL, spell))
        assert book.pages[picture].name == name
        assert links.home_of(picture).data.index == spell, names.spell(spell)
    assert links.home_of(DataRef(SUMMON_PICTURE, 15)).data.index == 0x3E
    assert links.home_of(DataRef(TILE_PICTURE, 4)).place[0] < 512
    assert links.home_of(DataRef(WORLD_PICTURE, 1)).place[0] == 513
    assert links.home_of(DataRef(SPRITE_PICTURE, 17)) is not None
    assert links.home_of(DataRef(BACKDROP, 0)) is None
