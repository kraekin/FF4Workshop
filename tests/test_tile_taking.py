"""Building tilesets from the tiles of others."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QInputDialog, QMessageBox

from ff4workshop.codecs.graphics import to_rgb
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import TILE_PICTURE, DataRef
from ff4workshop.model.maps import Chest, Door, EventTrigger
from ff4workshop.project.session import Session
from ff4workshop.services.checks import Checks
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.new_rooms import NewRooms, usual_room
from ff4workshop.services.object_editing import ObjectEditor
from ff4workshop.services.object_tiles import ObjectTiles
from ff4workshop.services.own_graphics import (
    COLOURS,
    TILESET,
    OwnGraphics,
    colours_made_for,
    stamp_keys,
)
from ff4workshop.services.pictures.tile_taking import TileTaker
from ff4workshop.services.tiles import TileSet
from ff4workshop.ui.main_window import MainWindow

TOWN, HOUSE, TOWER, UNDERGROUND, MOUNTAIN, CAVE = 4, 5, 8, 9, 13, 14
OWN, ALL = 32, range(128)


@pytest.fixture
def maps(rom) -> Maps:
    return Maps(Session.new(rom, "Test"))


@pytest.fixture
def taker(maps) -> TileTaker:
    assert OwnGraphics(maps.session).make_empty("Mine") == OWN
    return TileTaker(maps)


def usual(maps: Maps, tileset: int) -> int:
    return usual_room(maps, tileset).palette


def look(maps: Maps, tileset: int, palette: int, tile: int, time: int = 0) -> list:
    """The colours of a tile, behind and in front of people. None is see-through."""
    tiles = TileSet(maps.session, tileset, palette)
    tiles.advance(time)
    colours = [to_rgb(colour) for colour in tiles.base_colours]
    return [
        [colours[c] if c else None for row in sheet[tile] for c in row]
        for sheet in (tiles.behind, tiles.front)
    ]


def fill(maps, taker, source: int, tiles=ALL, **more):
    places = {tile: tile for tile in tiles}
    return taker.take(OWN, OWN, source, usual(maps, source), places, **more)


@pytest.mark.parametrize("source", [n for n in range(16) if n not in (0, 15)])
def test_a_whole_tileset_looks_the_same(maps, taker, source):
    """Seven rows are enough for every tileset with 7 colours for each piece."""
    taken = fill(maps, taker, source)
    assert not taken.matched and taken.tiles == tuple(ALL)
    flags = maps.session.entries("mapTileProperties")
    assert flags[OWN] == flags[source]
    old = TileSet(maps.session, source, usual(maps, source))
    new = TileSet(maps.session, OWN, OWN)
    ours, theirs = ([to_rgb(c) for c in one.base_colours] for one in (new, old))
    far = {
        (a, b): bool(a) != bool(b) or max(abs(x - y) for x, y in zip(one, other, strict=True))
        for a, one in enumerate(ours) for b, other in enumerate(theirs)
    }  # fmt: skip
    for time in (0, 8, 16, 24):
        if source != CAVE:  # Its water flows only there.
            old.advance(time)
            new.advance(time)
        for tile in ALL:
            for a, b in ((old.behind, new.behind), (old.front, new.front)):
                shown = set(zip(b"".join(b[tile]), b"".join(a[tile]), strict=True))
                assert all(not a or far[a, b] in range(10) for a, b in shown)  # One step at most.
                assert all(bool(a) == bool(b) for a, b in shown)


@pytest.mark.parametrize("source", [0, 15])
def test_sets_with_more_colours_come_close(maps, taker, source):
    taken = fill(maps, taker, source)
    assert len(taken.rows) == 7
    wrong = count = 0
    for tile in range(0, 128, 5):
        pairs = zip(look(maps, source, usual(maps, source), tile), look(maps, OWN, OWN, tile),
                    strict=True)  # fmt: skip
        for old, new in pairs:
            assert [c is None for c in old] == [c is None for c in new]
            for a, b in zip(old, new, strict=True):
                if a:
                    wrong += sum(abs(x - y) for x, y in zip(a, b, strict=True))
                    count += 3
    assert wrong / count < 8  # Of 255.


def test_taking_the_same_again_needs_no_room(maps, taker):
    fill(maps, taker, TOWN, range(32))
    before = taker.room(OWN, OWN)
    places = {tile + 64: tile for tile in range(32)}
    taken = taker.take(OWN, OWN, TOWN, usual(maps, TOWN), places)
    after = taker.room(OWN, OWN)
    assert not taken.rows and not taken.matched
    assert after.pieces == before.pieces and after.rows == before.rows
    assert after.tiles > before.tiles


def test_four_groups_move_and_no_more(maps, taker):
    fill(maps, taker, TOWN, (51, 52, 53, 101))
    fill(maps, taker, HOUSE, (23,))
    assert taker.room(OWN, OWN).moving == 4
    before = look(maps, OWN, OWN, 51, 8)
    still = taker.take(OWN, OWN, CAVE, usual(maps, CAVE), {0: 35, 1: 36, 2: 93})
    assert still.still and taker.room(OWN, OWN).moving == 4
    assert look(maps, OWN, OWN, 51, 8) == before != look(maps, OWN, OWN, 51, 0)


def test_lights_stay_where_the_tileset_has_them(maps):
    own = OwnGraphics(maps.session)
    own.copy(TILESET, TOWER, "Mine", [])
    own.copy(COLOURS, usual(maps, TOWER), "Mine", [])
    taker = TileTaker(maps)
    before = TileSet(maps.session, OWN, OWN).corners(5)
    lit = [
        tile for tile in ALL
        if any(word >> 10 & 7 == 7 for word in TileSet(maps.session, TOWER, 0).corners(tile))
    ]  # fmt: skip
    taken = taker.take(OWN, OWN, TOWER, usual(maps, TOWER), {tile: tile for tile in lit})
    assert not taken.still and not taken.matched
    assert TileSet(maps.session, OWN, OWN).corners(5) == before
    # Nothing from elsewhere gets a colour that the game changes.
    taker.take(OWN, OWN, TOWN, usual(maps, TOWN), {tile: tile for tile in range(64)})
    tiles = TileSet(maps.session, OWN, OWN)
    lights = {17, 33, 65, *range(113, 120)}
    shown = {c for tile in range(64) for rows in (tiles.behind[tile], tiles.front[tile])
             for row in rows for c in row}  # fmt: skip
    assert not shown & lights


def test_original_colours_are_never_changed(maps):
    own = OwnGraphics(maps.session)
    own.copy(TILESET, HOUSE, "Mine", [])
    before = maps.session.entries("mapPalettes")
    taken = TileTaker(maps).take(OWN, usual(maps, HOUSE), MOUNTAIN, 0, {0: 0})
    assert not taken.rows and maps.session.entries("mapPalettes") is before
    with pytest.raises(DataError, match="original game"):
        TileTaker(maps).take(HOUSE, 0, MOUNTAIN, 0, {0: 0})


def test_rows_that_other_maps_show_stay(maps):
    """Two tilesets can have the same own colours."""
    own = OwnGraphics(maps.session)
    number = MapEditor(maps).maps_with(TOWN)[0]
    palette = own.copy(COLOURS, maps.get(number).palette, "Mine", [number])
    own.make_empty("Empty")
    taker = TileTaker(maps)
    before = [look(maps, TOWN, palette, tile) for tile in range(0, 128, 9)]
    taken = taker.take(OWN, palette, MOUNTAIN, usual(maps, MOUNTAIN), {t: t for t in range(48)})
    assert not set(taken.rows) & taker.used_rows(TOWN, palette)
    assert [look(maps, TOWN, palette, tile) for tile in range(0, 128, 9)] == before


def test_places(maps, taker):
    # A block keeps its shape, and chests and doors keep their number.
    assert taker.places(OWN, [9, 10, 17, 18]) == {0: 9, 1: 10, 8: 17, 9: 18}
    assert taker.places(OWN, [1, 111, 120]) == {0: 1, 111: 111, 120: 120}
    fill(maps, taker, TOWN, range(16))
    assert set(taker.places(OWN, range(8))) == set(range(16, 24))
    with pytest.raises(DataError, match="There is room for"):
        taker.places(OWN, ALL)


def test_places_of_a_copy(maps):
    OwnGraphics(maps.session).copy(TILESET, HOUSE, "Mine", MapEditor(maps).maps_with(HOUSE)[:3])
    taker = TileTaker(maps)
    on_maps = taker.maker.on_maps(OWN)
    before = [look(maps, OWN, 5, tile) for tile in sorted(on_maps)]
    unused = taker.not_needed(OWN)
    assert len(unused) > 22 and not set(unused) & {111, 119, 120}
    taker.clear(OWN, unused)
    assert not taker.not_needed(OWN)
    places = taker.places(OWN, ALL[: len(taker.empty(OWN)) - 20])
    assert not places.keys() & on_maps
    taker.take(OWN, 5, TOWN, 4, places)
    assert [look(maps, OWN, 5, tile) for tile in sorted(on_maps)] == before


@pytest.mark.parametrize("source", range(16))
def test_a_copy_without_maps_keeps_what_the_originals_maps_have(maps, source):
    """A map can get the copy later. Its black tiles look empty, but it needs them."""
    OwnGraphics(maps.session).copy(TILESET, source, "Mine", [])
    taker = TileTaker(maps)
    on_maps = taker.maker.on_maps(source)
    assert not on_maps & {*taker.empty(OWN), *taker.maker.unused(DataRef(TILE_PICTURE, OWN))}
    one = min(on_maps)
    taker.clear(OWN, [one])
    assert one in taker.empty(OWN)


def test_new_tiles_are_not_taken_before_they_are_drawn(maps, taker):
    ref = DataRef(TILE_PICTURE, OWN)
    first = taker.maker.new_tile(ref, 1)
    assert taker.maker.new_tile(ref, 1) != first not in taker.places(OWN, range(8))


def test_too_many_graphics_change_nothing(maps, taker, monkeypatch):
    monkeypatch.setattr(type(taker.maker.pieces), "usable", lambda *_: set(range(90)))
    fill(maps, taker, TOWN, range(16))
    before = maps.session.entries("mapTilesets"), maps.session.undo_name
    with pytest.raises(DataError, match="no room for more graphics"):
        fill(maps, taker, HOUSE, range(16, 64))
    assert (maps.session.entries("mapTilesets"), maps.session.undo_name) == before


def test_clearing(maps, taker):
    fill(maps, taker, TOWN)
    full = taker.room(OWN, OWN)
    taker.clear(OWN, range(100))
    room = taker.room(OWN, OWN)
    assert room.pieces < full.pieces and room.tiles <= 28
    assert not any(maps.session.entries("mapTileProperties")[OWN][:200])
    taker.clear(OWN, ALL)
    room = taker.room(OWN, OWN)
    assert (room.tiles, room.pieces, room.moving, room.rows) == (0, 1, 0, 0)


def test_an_empty_tileset(maps):
    session, own = maps.session, OwnGraphics(maps.session)
    number = own.make_empty("Mine", DataRef(TILE_PICTURE, 4))
    assert session.expanded and colours_made_for(session, number) == OWN
    assert len(stamp_keys(session, number)) == 1
    assert usual_room(maps, number).palette == OWN
    editor = MapEditor(maps)
    editor.choose(0, "graphics", number)
    assert (maps.get(0).graphics, maps.get(0).palette) == (number, OWN)
    assert len(build_rom(session)) == 0x300000
    session.undo()
    assert (maps.get(0).graphics, maps.get(0).palette) == (4, 4)
    copy = own.copy(TILESET, number, "Another", [])
    assert colours_made_for(session, copy) == OWN
    own.delete(COLOURS, OWN)
    assert colours_made_for(session, number) is None
    own.make_empty("Third")
    assert colours_made_for(session, number) is None
    while session.undo_name:
        session.undo()
    assert colours_made_for(session, number) is None and not session.expanded


def test_a_room_with_a_built_tileset(maps, taker, tmp_path):
    """Its first floor fills the room, and things can be put there. A project keeps all of it."""
    fill(maps, taker, HOUSE, (62, 1, 119, 120))
    room = usual_room(maps, OWN)
    assert (room.tile, room.palette) == (1, OWN)
    events = Events(maps)
    editor, objects = MapEditor(maps), ObjectEditor(maps, events, MapEditor(maps))
    NewRooms(editor, objects).make_empty(27, room)
    tiles = ObjectTiles(maps)
    for kind in (Chest, Door, EventTrigger):
        tiles.placing(maps.get(27), kind, 5, 5)
    Checks(maps, Maps(Session.new(maps.session.rom, "Original"))).on_map(maps.get(27))
    path = tmp_path / "one.ff4proj"
    maps.session.save(path)
    again = Maps(Session.open(path))
    assert colours_made_for(again.session, OWN) == OWN
    assert build_rom(again.session) == build_rom(maps.session)


# In the window


@pytest.fixture
def window(app, rom, tmp_path):
    copy = tmp_path / "game.sfc"
    copy.write_bytes(bytes(rom.data))
    window = MainWindow()
    window.show()
    assert window.open_path(copy, 1)
    window.view.canvas.set_animated(False)
    yield window
    window.session = None
    window.close()


@pytest.fixture
def builder(window, monkeypatch):
    monkeypatch.setattr(QInputDialog, "getText", lambda *_, **__: ("Valley", True))
    window.builder.open()
    builder = window.builder.window
    builder.empty.click()
    assert builder.target.tileset == OWN == builder.target.colours
    return builder


def cell(sheet, tile):
    return sheet.rect_of(tile).center()


def drag(sheet, first, last):
    QTest.mousePress(sheet, Qt.MouseButton.LeftButton, pos=cell(sheet, first))
    QTest.mouseMove(sheet, cell(sheet, last))
    QTest.mouseRelease(sheet, Qt.MouseButton.LeftButton, pos=cell(sheet, last))


def test_an_original_tileset_needs_a_copy(window):
    window.view.top.more_tiles.click()
    builder = window.builder.window
    assert builder.target.tileset == window.view.scene.map.graphics
    builder.source.sheet.select([0, 1])
    assert not builder.add.isEnabled() and "copy" in builder.add.toolTip()
    before = window.session.undo_name
    builder.source.sheet.opened.emit(3)
    assert window.session.undo_name == before


def test_adding_and_dragging(window, builder):
    source, target = builder.source, builder.target
    source.choose(TOWN)
    builder._show()
    drag(source.sheet, 0, 9)
    assert source.sheet.selected == {0, 1, 8, 9} and builder.add.text() == "Add 4 tiles"
    builder.add.click()
    assert target.sheet.selected == {0, 1, 8, 9} and builder.room.text().startswith("Tiles 4 of")
    # From one half to the other.
    there = source.sheet.mapFromGlobal(target.sheet.mapToGlobal(cell(target.sheet, 36)))
    QTest.mousePress(source.sheet, Qt.MouseButton.LeftButton, pos=cell(source.sheet, 9))
    QTest.mouseMove(source.sheet, there)
    assert target.sheet.ghost.keys() == {27, 28, 35, 36}
    QTest.mouseRelease(source.sheet, Qt.MouseButton.LeftButton, pos=there)
    assert not target.sheet.ghost and target.sheet.selected == {27, 28, 35, 36}
    # Outside, nothing happens.
    name = window.session.undo_name
    there = source.sheet.mapFromGlobal(target.sheet.mapToGlobal(cell(target.sheet, 0)))
    QTest.mousePress(source.sheet, Qt.MouseButton.LeftButton, pos=cell(source.sheet, 9))
    QTest.mouseMove(source.sheet, there)
    assert not target.sheet.ghost
    QTest.mouseRelease(source.sheet, Qt.MouseButton.LeftButton, pos=there)
    before = builder.room.text()
    assert window.session.undo_name == name
    builder.clear.click()
    assert builder.room.text() != before
    window.undo.trigger()
    assert builder.room.text() == before
    QTest.mouseClick(
        source.sheet, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier,
        cell(source.sheet, 20),
    )  # fmt: skip
    assert source.sheet.selected == {0, 1, 8, 9, 20}


def test_replacing_what_maps_have_asks_first(window, builder, monkeypatch):
    window.view.editor.choose(1, "graphics", OWN)
    builder.refresh()
    asked = []

    def answer(yes):
        def run(box):
            asked.append(box.text())
            found = next(b for b in box.buttons() if (b.text() in ("Replace", "Clear")) == yes)
            box.clickedButton = lambda: found

        monkeypatch.setattr(QMessageBox, "exec", run)

    used = min(builder.taker.maker.on_maps(OWN))
    answer(False)
    builder._take({used: 3})
    assert len(asked) == 1 and builder.room.text().startswith("Tiles 0")
    answer(True)
    builder._take({used: 3})
    assert len(asked) == 2 and builder.room.text().startswith("Tiles 1")
    builder.target.sheet.select([used])
    builder.clear.click()
    assert len(asked) == 3 and builder.room.text().startswith("Tiles 0")


def test_undoing_everything_with_the_window_open(window, builder):
    builder.source.sheet.select(range(16))
    builder.add.click()
    window.pictures.open(DataRef(TILE_PICTURE, OWN))
    builder._draw(3)
    assert window.pictures.window.part.name == "Tile 3"
    while window.session.undo_name:
        window.undo.trigger()
    assert builder.target.tileset < 16 and not builder.add.isEnabled()
    while window.session.redo_name:
        window.redo.trigger()
    assert OWN in [builder.target.combos[TILESET].itemData(i) for i in range(17)]


def test_own_colours_go_with_the_tileset(window, builder, monkeypatch):
    from ff4workshop.ui import own_button

    def run(dialog):
        dialog.name.setText("Other colours")
        dialog.buttons[-1].setChecked(True)
        return 1

    monkeypatch.setattr(own_button.CopyDialog, "exec", run)
    builder.own[COLOURS].make.trigger()
    assert builder.target.colours == 33 == colours_made_for(window.session, OWN)
    form = window.view.bottom.map_form
    combo = form.combos[TILESET]
    combo.setCurrentIndex(combo.findData(OWN))
    combo.activated.emit(combo.currentIndex())
    here = window.view.scene.map
    assert (here.graphics, here.palette) == (OWN, 33)
