"""The tools of the graphics window: shapes, copies, poses, previews, colours and tile pieces."""

import random
from dataclasses import replace

import pytest
from test_pictures import _colours, _Memory, book  # noqa: F401

from ff4workshop.codecs.graphics import to_rgb
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import (
    BACKDROP,
    BATTLER,
    MONSTER_PICTURE,
    MOVING_PICTURE,
    SPRITE_PICTURE,
    TILE_PICTURE,
    WORLD_PICTURE,
    DataRef,
)
from ff4workshop.model.maps import FIRST_WORLD_MAP, Facing, Npc
from ff4workshop.model.pictures import FLIP_X, Cell, Form, Picture
from ff4workshop.services.pictures import colour_tools, patches, shapes
from ff4workshop.services.pictures.drawing import Drawing
from ff4workshop.services.pictures.pages import PIECES
from ff4workshop.services.pictures.parts import WALKERS, parts_of, picture_of
from ff4workshop.services.pictures.previews import preview_of
from ff4workshop.services.pictures.tile_pieces import TilePieces
from ff4workshop.services.sprites import Sprites
from ff4workshop.services.tiles import TILE_COUNT, TileSet
from ff4workshop.services.world_tiles import WorldTileSet

ALL_COLOURS = tuple(_colours(64)[1])


def drawing(count: int = 4, columns: int = 2, cells=None, **more) -> Drawing:
    cells = cells or tuple(Cell(i * 24) for i in range(count))
    return Drawing(_Memory(bytes(24 * 16)), Picture(Form.THREE_BITS, columns, cells, 8, **more))


def rows(found: Drawing) -> list[str]:
    width = found.picture.width
    return [
        "".join(str(p % 8) for p in found.pixels[at : at + width])
        for at in range(0, len(found.pixels), width)
    ]


def scribbled(seed: int = 1, **more) -> Drawing:
    found, dice = drawing(**more), random.Random(seed)
    found.paint((x, y, dice.randrange(8)) for x in range(16) for y in range(16))
    return found


# Shapes


def test_shapes():
    assert shapes.line((0, 0), (3, 0)) == [(0, 0), (1, 0), (2, 0), (3, 0)]
    assert len(shapes.line((0, 0), (5, -9))) == 10
    assert shapes.between((5, 1), (2, 4)) == (2, 1, 4, 4)
    assert len(shapes.rectangle((0, 0, 4, 5), False)) == 14
    assert len(shapes.rectangle((0, 0, 4, 5), True)) == 20
    assert shapes.straight((0, 0), (9, 2)) == (9, 0)
    assert shapes.straight((0, 0), (-5, 6)) == (-6, 6)
    assert shapes.square((4, 4), (2, 9)) == (-1, 9)


@pytest.mark.parametrize("width", range(1, 12))
@pytest.mark.parametrize("height", (1, 2, 5, 8))
def test_an_ellipse_fills_its_box_and_is_even(width, height):
    solid = set(shapes.ellipse((3, 4, width, height), True))
    assert {x for x, _ in solid} == set(range(3, 3 + width))
    assert {y for _, y in solid} == set(range(4, 4 + height))
    assert shapes.mirrored(solid, (3, 4, width, height), True, True) == solid
    assert set(shapes.ellipse((3, 4, width, height), False)) <= solid


def test_brush_and_mirror():
    assert shapes.brush([(4, 4)], 1) == {(4, 4)}
    assert shapes.brush([(4, 4)], 2) == {(3, 3), (4, 3), (3, 4), (4, 4)}
    assert len(shapes.brush([(4, 4), (5, 4)], 3)) == 12
    assert shapes.mirrored([(0, 1)], (0, 0, 16, 16), True, True) == {
        (0, 1), (15, 1), (0, 14), (15, 14),
    }  # fmt: skip


# Drawing


def test_a_drawing_goes_back_to_how_it_was():
    found = drawing()
    before = found.keep()
    found.paint([(1, 1, 3), (9, 9, 4), (99, 0, 1), (2, 2, 9)])
    assert set(found.changes()) == {0, 72}
    assert found.go_back(before) == {0, 3}
    assert not found.changes() and not any(found.pixels)


def test_fill_can_stay_inside_some_cells():
    found = drawing()
    assert len(found.area(0, 0)) == 256
    assert len(found.area(0, 0, {0, 2})) == 128


# Copies


def test_flipping_and_turning_come_back():
    found = scribbled()
    patch = patches.copy(found, ALL_COLOURS, (2, 3, 5, 4))
    assert patch.flipped(True).flipped(True) == patch != patch.flipped(True)
    assert patch.flipped(False).flipped(False) == patch
    turned = patch.turned()
    assert (turned.width, turned.height) == (4, 5)
    assert turned.turned().turned().turned() == patch
    assert turned.turned() == patch.flipped(True).flipped(False)
    # The left column from below becomes the top row.
    assert turned.numbers[:4] == patch.numbers[15::-5]


def test_moving_gives_back_what_was_below():
    found = scribbled()
    before = rows(found)
    lift = replace(patches.lift(found, ALL_COLOURS, (0, 0, 4, 4)), see_through=False)
    assert rows(found) == before
    lift.put(found, ALL_COLOURS, 8, 8)
    assert [row[8:12] for row in rows(found)[8:12]] == [row[:4] for row in before[:4]]
    assert [row[:4] for row in rows(found)[:4]] == ["0000"] * 4
    lift.put(found, ALL_COLOURS, 0, 0)
    assert rows(found) == before
    # Partly outside, nothing breaks, and it comes back whole.
    lift.put(found, ALL_COLOURS, -2, 14)
    lift.put(found, ALL_COLOURS, 0, 0)
    assert rows(found) == before and not found.changes().keys() - {0, 24, 48, 72}


def test_see_through_pixels_of_a_moved_part():
    found = scribbled()
    before, patch = rows(found), patches.Patch(2, 1, (0, 3), (patches.CLEAR, ALL_COLOURS[3]))
    patches.paste(found, ALL_COLOURS, patch, 1, 1, see_through=True)
    assert rows(found)[1][:3] == before[1][:2] + "3"
    patches.paste(found, ALL_COLOURS, patch, 1, 1)
    assert rows(found)[1][:3] == before[1][0] + "03"


@pytest.mark.parametrize("filled", [False, True])
def test_shapes_keep_to_what_can_be_seen(filled):
    for make in (shapes.rectangle, shapes.ellipse):
        for size in ((31, 24), (1, 9), (40, 2)):
            box, seen = (-9, -7, *size), set(shapes.inside((0, 0, 16, 16)))
            assert set(make(box, filled, (0, 0, 16, 16))) == set(make(box, filled)) & seen


def test_pasting_keeps_the_look_in_other_colours():
    source = scribbled()
    patch = patches.copy(source, ALL_COLOURS, (0, 0, 8, 8))
    target, turned = drawing(), (0, *ALL_COLOURS[7:0:-1])
    patches.paste(target, turned, patch, 0, 0)
    for x in range(8):
        for y in range(8):
            old, new = source.colour_at(x, y), target.colour_at(x, y)
            assert (new == 0) == (old == 0)
            assert not old or turned[new] == ALL_COLOURS[old]
    patches.paste(target, turned, patch, 8, 0, by_number=True)
    assert [row[8:] for row in rows(target)[:8]] == [row[:8] for row in rows(source)[:8]]


def test_an_image_from_elsewhere_takes_the_nearest_colours():
    red, blue = (250, 0, 0, 255), (10, 10, 250, 255)
    patch = patches.from_rgba(3, 1, bytes((*red, *blue, 0, 0, 0, 0)))
    found = drawing()
    values = [0, 0x7FFF, 0x001F, 0x7C00, 0, 0, 0, 0]
    patches.paste(found, values, patch, 4, 4)
    assert rows(found)[4][4:7] == "230"
    assert patch.rgba[-4:] == bytes(4)


def test_places_without_graphics_are_left_out():
    found = drawing(cells=(Cell(0), None, Cell(24), Cell(48)))
    found.paint((x, y, 5) for x in range(16) for y in range(16))
    patch = patches.copy(found, ALL_COLOURS, (4, 0, 8, 8))
    target = scribbled(2)
    before = rows(target)
    patches.paste(target, ALL_COLOURS, patch, 0, 0)
    assert all(new[4:] == old[4:] and new[:4] == "5555"
               for new, old in zip(rows(target)[:8], before[:8], strict=True))  # fmt: skip


def test_pasting_into_a_mirrored_piece():
    found = drawing(cells=(Cell(0, FLIP_X), Cell(24), Cell(48), Cell(72)))
    patch = patches.copy(scribbled(3), ALL_COLOURS, (0, 0, 16, 16))
    patches.paste(found, ALL_COLOURS, patch, 0, 0)
    assert rows(found) == rows(scribbled(3))


# Colours


def test_codes_of_colours():
    assert colour_tools.code(0x001F) == "#FF0000"
    assert colour_tools.from_code(" ff0000") == 0x001F
    assert colour_tools.from_code("#0F0") == 0x03E0
    assert colour_tools.from_code("#12345") is None
    for value in range(0, 0x8000, 37):
        assert colour_tools.from_code(colour_tools.code(value)) == value
        assert colour_tools.from_hsv(*colour_tools.to_hsv(value)) == value


def test_blending():
    values = {1: 0, 2: 0x7FFF, 3: 5, 4: 9, 5: 0x7FFF & 0x001F}
    new = colour_tools.blend(values, range(1, 6))
    assert set(new) == {2, 3, 4}
    assert [colour_tools.split(new[i])[0] for i in (2, 3, 4)] == [8, 16, 23]
    assert colour_tools.blend(values, (1, 2)) == {}


def test_changing_many_colours():
    change = colour_tools.Change
    assert all(change().of(value) == value for value in range(0, 0x8000, 111))
    assert change(hue=120).of(0x001F) == 0x03E0
    assert change(bright=100).of(77) == 0x7FFF and change(bright=-100).of(77) == 0
    red, green, blue = colour_tools.split(change(strength=-100).of(0x1234))
    assert red == green == blue


# Poses and tiles


def test_parts_cover_every_page(book):  # noqa: F811
    for page in book.pages.values():
        for view in range(len(page.views)):
            parts, picture = parts_of(page, view), page.views[view].picture
            if parts is None:
                continue
            assert parts.parts
            for part in parts.parts:
                small = picture_of(picture, part)
                assert small.columns * small.rows == len(small.cells)
                assert any(small.cells), (page.name, part.name)
            shown = {i for part in parts.parts for i in part.cells}
            assert {i for i, cell in enumerate(picture.cells) if cell} <= shown, page.name


def test_the_poses_of_a_fighter(book):  # noqa: F811
    page = book.pages[DataRef(BATTLER, 0)]
    parts = parts_of(page, 0)
    start = page.views[1].picture.cells[0].at
    tiles = {
        part.name: [
            (c.at - start) // 32 for c in picture_of(page.views[0].picture, part).cells if c
        ]
        for part in parts.parts
    }
    # From CharTileTbl.
    assert tiles["Standing"] == [0, 1, 2, 3, 4, 5]
    assert tiles["Running"] == [0, 1, 2, 3, 0xC, 0xD]
    assert tiles["Left arm down"] == [0, 1, 0x16, 0x17, 0x18, 0x19]
    assert tiles["Cheering"] == list(range(0x24, 0x2A))
    assert tiles["Fallen"] == list(range(0x2A, 0x30))
    assert tiles["Casting, second"] == [0x39, 0x3A, 0x3F, 0x3C, 0x3D, 0x3E]
    motions = preview_of(book.session, page, 0, None).motions
    assert "Running" in [motion.name for motion in motions]


def test_people_walk_as_on_the_map(book):  # noqa: F811
    sprites, checked = Sprites(book.session), 0
    for page in book.pages.values():
        if page.ref.kind != SPRITE_PICTURE:
            continue
        sprite, _picture = page.ref.index, page.views[0].picture
        motions = {m.name: m for m in preview_of(
            book.session, page, 0, None).motions}  # fmt: skip
        for facing in Facing if sprite < WALKERS else (Facing.DOWN,):
            name = f"Walking {facing.label.lower()}" if sprite < WALKERS else "Moving"
            for step, frame in enumerate(motions[name].frames):
                npc = _npc(sprite, facing)
                time = step * 16 if sprite < 0x2E or sprite >= 0x46 else step * 64
                shown = sprites.draw(npc, time).pixels
                mine = Drawing(book.store, frame.picture).pixels
                there = bytes(p % 16 for p in shown[frame.down * 16 : (frame.down + 16) * 16])
                assert bytes(mine) == there, (page.name, name, step)
                checked += 1
    assert checked > 300


def _npc(sprite: int, facing: Facing) -> Npc:
    return Npc(0, 0, 0, 0, sprite, facing, 0, 0, False, True, False, True)


def test_moving_tiles_have_four_pictures(book):  # noqa: F811
    page = book.pages[DataRef(MOVING_PICTURE, 0)]
    motion = preview_of(book.session, page, 0, parts_of(page, 0).parts[2]).motions[0]
    assert len({frame.picture.cells for frame in motion.frames}) == 4


def test_every_page_starts_with_something_to_draw_on(book):  # noqa: F811
    """A piece is there only once, or nearly so, unless a single pose is open."""
    for page in book.pages.values():
        if not page.views:
            continue
        if page.by_parts:
            assert page.start == 0 and page.views[0].preview and parts_of(page, 0)
            continue
        view = page.views[page.start]
        shown = [cell.at for cell in view.picture.cells if cell]
        assert not view.preview and len(shown) < len(set(shown)) * 1.4, page.name
        if page.ref.kind in (TILE_PICTURE, WORLD_PICTURE, BACKDROP):
            assert view.name == PIECES and len(shown) == len(set(shown))


def test_loose_pieces_have_the_colours_of_the_game(book):  # noqa: F811
    for kind, most in ((BACKDROP, 17), (TILE_PICTURE, 16)):
        for index in range(most):
            game, pieces = (view.picture for view in book.pages[DataRef(kind, index)].views)
            there = {(cell.at, cell.row) for cell in game.cells if cell}
            known = {at for at, _ in there}
            assert all((c.at, c.row) in there for c in pieces.cells if c and c.at in known)
    page = book.pages[DataRef(BACKDROP, 4)]
    number = book.first_colour(page, page.colours[0])
    assert number in book.drawing(page, 1).pixels


def test_loose_pieces_show_the_whole_picture(book):  # noqa: F811
    page = book.pages[DataRef(BACKDROP, 4)]
    (motion,) = preview_of(book.session, page, 1, None).motions
    assert motion.whole and motion.frames[0].picture == page.views[0].picture
    names = [m.name for m in preview_of(
        book.session, book.pages[DataRef(BATTLER, 0)], 1, None).motions]  # fmt: skip
    assert "Running" in names


def test_only_some_tiles_are_lifted():
    found = scribbled(5)
    tiles = frozenset({(0, 0), (8, 8)})
    before = found.keep()
    part = patches.lift(found, ALL_COLOURS, (0, 0, 16, 16), tiles)
    assert part.patch.tiles(0, 0) == tiles and part.patch.tiles(16, 8) == {(16, 8), (24, 16)}
    assert part.patch.flipped(True).tiles(0, 0) == {(8, 0), (0, 8)}
    assert found.keep() == before
    patches.erase(found, (0, 0, 16, 16), tiles)
    assert not any(found.colour_at(x, y) for x, y in shapes.inside((0, 0, 8, 8)))
    assert any(found.colour_at(x, y) for x, y in shapes.inside((8, 0, 8, 8)))
    assert shapes.around(tiles) == (0, 0, 16, 16) and len(shapes.tiles_in((7, 0, 2, 9))) == 4


def test_a_monster_is_one_thing(book):  # noqa: F811
    page = book.pages[DataRef(MONSTER_PICTURE, 0)]
    assert parts_of(page, 0) is None
    assert preview_of(book.session, page, 0, None).in_battle


# Pieces of tiles


def _looks(book, ref):  # noqa: F811
    if ref.kind == WORLD_PICTURE:
        tiles = WorldTileSet(book.session, ref.index)
    else:
        tiles = TileSet(book.session, ref.index, 3)
    return list(zip(tiles.behind, tiles.front, strict=True))


@pytest.mark.parametrize(
    "ref",
    [DataRef(TILE_PICTURE, i) for i in (0, 2, 8, 9, 14)] + [DataRef(WORLD_PICTURE, 2)],
    ids=str,
)
def test_an_own_copy_looks_the_same_and_changes_alone(book, ref):  # noqa: F811
    pieces, session = TilePieces(book.session), book.session
    everything = {other: _looks(book, other) for other in _others(ref)}
    copied = 0
    for tile in range(TILE_COUNT):
        if pieces.why_no_copy(ref, tile):
            continue
        pieces.own_copy(ref, tile, FIRST_WORLD_MAP)
        copied += 1
        assert not pieces.shared(ref, tile)
        assert {other: _looks(book, other) for other in everything} == everything
        page = book.pages[ref]
        drawing = book.drawing(page, 0)
        x, y = tile % 16 * 16, tile // 16 * 16
        drawing.paint((x + i, y + j, 1 + (i ^ j) % 6) for i in range(16) for j in range(16))
        book.save(page, drawing)
        now = _looks(book, ref)
        assert [t for t in range(TILE_COUNT) if now[t] != everything[ref][t]] == [tile]
        assert all(_looks(book, o) == looks for o, looks in everything.items() if o != ref)
        session.undo()
        if copied == 4:
            break
    assert copied
    while session.undo_name:
        session.undo()
    assert not session.is_dirty


def _others(ref: DataRef) -> list[DataRef]:
    if ref.kind == WORLD_PICTURE:
        return [DataRef(WORLD_PICTURE, i) for i in range(3)]
    return [DataRef(TILE_PICTURE, i) for i in range(16)]


def test_a_full_tileset_says_so(book):  # noqa: F811
    pieces, world = TilePieces(book.session), DataRef(WORLD_PICTURE, 0)
    assert pieces.free(world) == []
    tile = next(t for t in range(TILE_COUNT) if pieces.shared(world, t))
    assert "none is free" in pieces.why_no_copy(world, tile)
    with pytest.raises(DataError):
        pieces.own_copy(world, tile, FIRST_WORLD_MAP)
    assert not book.session.is_dirty


def test_colours_look_the_same_in_a_copy():
    assert [to_rgb(value) for value in ALL_COLOURS[:2]] == [(0, 0, 0), (8, 8, 8)]
