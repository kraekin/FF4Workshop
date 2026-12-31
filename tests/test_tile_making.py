"""New tiles, and choosing the row of colours of tiles and pieces."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from test_picture_ui import click, drag, shown, window  # noqa: F401
from test_picture_work_ui import key

from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import MONSTER_PICTURE, TILE_PICTURE, WORLD_PICTURE, DataRef
from ff4workshop.project.session import Session
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.own_graphics import TILESET, OwnGraphics
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.pictures.pages import IN_GAME, PIECES
from ff4workshop.services.pictures.tile_making import TileMaker
from ff4workshop.services.pictures.tile_pieces import TilePieces
from ff4workshop.services.tiles import TileSet
from ff4workshop.ui.pixel_tools import Tool

HOUSE, CASTLE = 5, 6
OWN = DataRef(TILE_PICTURE, 32)


@pytest.fixture
def maps(rom) -> Maps:
    return Maps(Session.new(rom, "Test"))


@pytest.fixture
def maker(maps) -> TileMaker:
    OwnGraphics(maps.session).copy(TILESET, HOUSE, "Mine", [])
    return TileMaker(maps)


def on_maps(maps: Maps, tileset: int) -> set[int]:
    editor, found = MapEditor(maps), set()
    for number in editor.maps_with(tileset):
        found.update(*editor.layers(number).values())
    return found


@pytest.mark.parametrize("tileset", range(16))
def test_new_tiles_never_take_one_that_is_needed(maps, tileset):
    ref, maker = DataRef(TILE_PICTURE, tileset), TileMaker(maps)
    unused = maker.unused(ref)
    assert not on_maps(maps, tileset) & set(unused)
    assert not {96, 100, 101, 102, 103, 111, 119, 120} & set(unused)  # Doors and chests.
    before = [TileSet(maps.session, tileset, 1).behind[tile] for tile in on_maps(maps, tileset)]
    for number in range(maker.room(ref)):
        assert maker.new_tile(ref, 1) == unused[number]
    with pytest.raises(DataError):
        maker.new_tile(ref, 1)
    after = [TileSet(maps.session, tileset, 1).behind[tile] for tile in on_maps(maps, tileset)]
    assert before == after


def test_every_new_tile_is_its_own(maps, maker):
    pieces = TilePieces(maps.session)
    made = [maker.new_tile(OWN, 7) for _ in range(maker.room(OWN))]
    assert len(made) == len(set(made)) == 22
    for tile in made:
        assert all(pieces.users(OWN, piece) == {(OWN, tile)} for piece in pieces.corners(OWN, tile))
        assert [maker.tile_row(OWN, tile, corner) for corner in range(4)] == [7] * 4
        assert maps.session.entries("mapTileProperties")[32][tile * 2 : tile * 2 + 2] == b"\1\0"
    assert "128" in maker.why_no_tile(OWN)
    while maps.session.undo_name != "Copy a tileset":
        maps.session.undo()
    assert maker.room(OWN) == 22


def test_a_drawn_tile_or_piece_is_not_taken(maps, maker):
    first = maker.unused(OWN)[0]
    MapEditor(maps).set_tile_flag(32, first, 3, True, None)
    assert maker.unused(OWN)[0] != first
    pieces, book = TilePieces(maps.session), PictureBook(maps, Catalog(maps.session, maps.labels))
    free = pieces.free(OWN)
    tile = maker.new_tile(OWN, 1)
    corner = pieces.corners(OWN, tile)[0]
    page = book.pages[OWN]
    drawing, view = book.drawing(page, 1), page.views[1]
    at = next(i for i in range(len(view.picture.cells)) if view.piece_at(i) == corner)
    drawing.put(at % 16 * 8, at // 16 * 8, 3)
    book.save(page, drawing)
    # Without the tile, the piece is free but has something on it, so it comes last.
    maker.set_tile_rows(OWN, tile, {0: 2})
    editor = MapEditor(maps)
    editor.set_tile_word(32, tile, 0, editor.tile_words(32, 0)[0], None)
    assert corner in free and pieces.free(OWN)[-1] == corner


def test_rows_of_pieces(maps, maker):
    pieces = TilePieces(maps.session)
    piece, users = next(
        (one, users) for one in range(200)
        if len(users := [t for ref, t in pieces.users(OWN, one) if ref == OWN]) == 2
    )  # fmt: skip
    page = PictureBook(maps, Catalog(maps.session, maps.labels)).pages[OWN]
    cells = page.views[1].picture.cells
    old = next(cell.row for i, cell in enumerate(cells) if page.views[1].piece_at(i) == piece)
    maker.set_piece_row(OWN, piece, old, 7 if old != 7 else 6)
    rows = {
        maker.tile_row(OWN, tile, corner)
        for tile in users for corner, one in enumerate(pieces.corners(OWN, tile)) if one == piece
    }  # fmt: skip
    assert rows == {7 if old != 7 else 6}
    with pytest.raises(DataError, match="No tile"):
        maker.set_piece_row(OWN, pieces.free(OWN)[0], 1, 2)
    with pytest.raises(DataError):
        maker.set_piece_row(OWN, piece, rows.pop(), 8)


# In the window


@pytest.fixture
def mine(window):  # noqa: F811
    OwnGraphics(window.session).copy(TILESET, HOUSE, "Mine", [])
    return shown(window, OWN)


def pick(pictures, row, colour):
    pictures.colouring.pick(row * pictures.page.row_size + colour)


def test_only_pieces_that_can_be_seen_are_there(mine):
    names = [view.name for view in mine.page.views]
    mine.choose_view(names.index(PIECES))
    pieces, view = TilePieces(mine.book.session), mine.page.views[1]
    used = {piece for tile in range(128) for piece in pieces.corners(OWN, tile)}
    store = mine.book.store
    numbers = [view.piece_at(i) for i in range(len(view.picture.cells))]
    # No row is empty, and the moving pieces keep their number.
    assert len(numbers) == 256 and numbers[-16] == 288
    assert mine.parts.all.parts[-1].name in {f"Piece {i}" for i in range(288, 304)}
    for number, cell in zip(numbers, view.picture.cells, strict=True):
        if cell and number not in used:
            assert any(store.read(cell.at, 24))
        assert cell or number not in used
    assert "put together from these pieces. To draw a tile" in mine.sharing.text()


def test_drawing_a_new_tile_in_any_row(window, mine):  # noqa: F811
    pick(mine, 5, 2)
    assert mine.top.new_tile.isVisible() and mine.acts.new_tile.isEnabled()
    assert "room for 22" in mine.acts.new_tile.toolTip()
    key(mine, Qt.Key.Key_N)
    steps = len(window.session._undo)
    tile = mine.parts.tile
    assert mine.part.name == f"Tile {tile}" and "still empty" in mine.sharing.text()
    assert not any(mine.canvas.drawing.pixels) and mine.colouring.number == 5 * 8 + 2
    # Another row works too, as long as nothing is drawn. The stroke goes through two corners.
    pick(mine, 7, 3)
    drag(mine.canvas, (1, 1), (14, 1))
    assert mine.colouring.number == 7 * 8 + 3
    pixels = mine.canvas.drawing.pixels
    assert pixels[17] == pixels[30] == 7 * 8 + 3
    assert len(window.session._undo) == steps + 1
    # Now the upper corners have a row, but the lower ones are still empty.
    pick(mine, 3, 4)
    click(mine.canvas, (3, 3))
    assert mine.colouring.number == 7 * 8 + 4 and "Colour row" in mine.sharing.text()
    pick(mine, 3, 4)
    click(mine.canvas, (3, 12))
    assert mine.canvas.drawing.pixels[12 * 16 + 3] == 3 * 8 + 4
    assert mine.canvas.drawing.pixels[17] == 7 * 8 + 3
    window.undo.trigger()
    window.undo.trigger()
    window.undo.trigger()
    assert not any(mine.canvas.drawing.pixels)
    window.undo.trigger()
    assert OWN in mine.book.pages and mine.parts.tile in (tile, None)


def test_two_quick_dots_on_an_empty_tile(mine):
    pick(mine, 5, 2)
    key(mine, Qt.Key.Key_N)
    pick(mine, 7, 3)
    view, left = mine.canvas.viewport(), Qt.MouseButton.LeftButton
    QTest.mouseClick(view, left, pos=mine.canvas.show_point((2, 2)))
    QTest.mouseDClick(view, left, pos=mine.canvas.show_point((5, 5)))
    pixels = mine.canvas.drawing.pixels
    assert pixels[2 * 16 + 2] == pixels[5 * 16 + 5] == 7 * 8 + 3


def test_the_tool_for_rows(window, mine):  # noqa: F811
    canvas = mine.canvas
    mine.choose_view(0)
    whole = mine.page.views[0].picture.cells
    number = next(i for i, part in enumerate(mine.parts.all.parts)
                  if i and all(whole[cell] for cell in part.cells))  # fmt: skip
    mine.choose_part(number)
    tile = mine.parts.tile
    before, rows = bytes(canvas.drawing.pixels), {c.row for c in canvas.drawing.picture.cells}
    new = 7 if rows != {7} else 6
    pick(mine, new, 1)
    key(mine, Qt.Key.Key_C)
    assert mine.tools.tool is Tool.ROW
    click(canvas, (12, 3))
    cells = canvas.drawing.picture.cells
    assert cells[1].row == new and cells[0].row in rows and cells[2].row in rows
    assert [p % 8 for p in canvas.drawing.pixels] == [p % 8 for p in before]
    click(canvas, (12, 3))
    assert "already" in mine.sharing.text()
    assert MapEditor(window.view.maps).tile_words(HOUSE, tile)[1] >> 10 & 7 != new
    window.undo.trigger()
    assert bytes(canvas.drawing.pixels) == before
    # All tiles with a piece at once.
    mine.choose_view([view.name for view in mine.page.views].index(PIECES))
    mine.choose_part(None)
    pick(mine, new, 1)
    click(canvas, (4, 4))
    assert canvas.drawing.picture.cells[0].row == new


def test_rows_elsewhere(window):  # noqa: F811
    pictures = shown(window, DataRef(WORLD_PICTURE, 0))
    assert not pictures.top.new_tile.isVisible()
    pictures.choose_view([view.name for view in pictures.page.views].index(PIECES))
    pictures.tools.set_tool(Tool.ROW)
    old = pictures.canvas.drawing.picture.cells[5].row
    pick(pictures, (old + 1) % 4, 1)
    click(pictures.canvas, (5 * 8 + 2, 2))
    assert pictures.canvas.drawing.picture.cells[5].row == (old + 1) % 4
    window.undo.trigger()
    assert pictures.canvas.drawing.picture.cells[5].row == old
    pictures = shown(window, DataRef(MONSTER_PICTURE, 0))
    assert pictures.tools.tool is Tool.PENCIL
    assert not pictures.column.actions_[Tool.ROW].isEnabled()
    assert not pictures.acts.new_tile.isEnabled() and not pictures.top.new_tile.isVisible()


def test_a_full_tileset_says_what_to_do(window):  # noqa: F811
    pictures = shown(window, DataRef(TILE_PICTURE, 4))
    assert not pictures.acts.new_tile.isEnabled()
    assert "New tileset from this one" in pictures.acts.new_tile.toolTip()
    assert pictures.page.views[0].name == IN_GAME
