"""Own battle backgrounds: copies, where battles have them, and choosing them in the windows."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QInputDialog, QMessageBox

from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import BACKDROP as PICTURE
from ff4workshop.model.data_refs import TERRAIN, DataRef
from ff4workshop.project.session import Session
from ff4workshop.rom import graphics as places
from ff4workshop.services.data.books import DataBooks
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom, rom_size, space_report
from ff4workshop.services.map_choices import options
from ff4workshop.services.map_editing import MapEditor
from ff4workshop.services.maps import Maps
from ff4workshop.services.new_rooms import NewRooms
from ff4workshop.services.object_editing import ObjectEditor
from ff4workshop.services.own_backdrops import BACKDROP, COLOURS, FINAL, GROUND, grounds_with
from ff4workshop.services.own_graphics import TILESET, OwnGraphics
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.ui import own_button
from ff4workshop.ui.main_window import MainWindow

CAVE, CASTLE, MOON_CAVE = 4, 3, 13
BARON, MISTY = 0, 108


@pytest.fixture
def maps(rom) -> Maps:
    return Maps(Session.new(rom, "Test"))


@pytest.fixture
def own(maps) -> OwnGraphics:
    return OwnGraphics(maps.session)


def book_of(maps: Maps) -> PictureBook:
    return PictureBook(maps, Catalog(maps.session, maps.labels))


def look(book: PictureBook, number: int) -> list:
    """The picture as in the game, in each of its own sets of colours."""
    page = book.pages[DataRef(PICTURE, number)]
    drawing = book.drawing(page, 0)
    pixels = [drawing.colour_at(x, y) for y in range(144) for x in range(256)]
    return [pixels, *(book.colour_values(c) for c in page.colours[: page.used])]


def test_copies_look_like_the_original(maps, own):
    for i in range(15):
        own.copy(BACKDROP, i, f"Mine {i}", [])
    book = book_of(maps)
    for i in range(15):
        assert look(book, i) == look(book, 17 + i), i
        assert book.pages[DataRef(PICTURE, 17 + i)].name == f"Mine {i}"


def test_a_copy_changes_alone(maps, own):
    copy = own.copy(BACKDROP, CAVE, "Mine", [MISTY])
    book = book_of(maps)
    before = look(book, CAVE)
    page = book.pages[DataRef(PICTURE, copy)]
    drawing = book.drawing(page, 1)
    drawing.put(3, 3, (drawing.colour_at(3, 3) + 1) % 8)
    book.save(page, drawing)
    maps.session.set_entry(COLOURS, 32, bytes(32))
    book = book_of(maps)
    assert look(book, CAVE) == before != look(book, copy)


def test_maps_get_it_and_lose_it(maps, own):
    editor, session = MapEditor(maps), maps.session
    assert editor.property(MISTY, BACKDROP) == CAVE
    users = own.users_of(BACKDROP, CAVE)
    copy = own.copy(BACKDROP, CAVE, "Mine", [MISTY])
    assert editor.property(MISTY, BACKDROP) == copy == 17
    assert own.users_of(BACKDROP, copy) == [MISTY]
    assert own.users_of(BACKDROP, CAVE) == [n for n in users if n != MISTY]
    editor.set_property(MISTY, BACKDROP, CASTLE)
    assert editor.property(MISTY, BACKDROP) == CASTLE and not own.users_of(BACKDROP, copy)
    editor.set_property(MISTY, BACKDROP, copy)
    session.set_entry(GROUND, 2, bytes([copy]))
    assert grounds_with(session, copy) == [2]
    own.delete(BACKDROP, copy)
    assert editor.property(MISTY, BACKDROP) == CAVE
    assert session.entries(GROUND)[2] == bytes([CAVE]) and rom_size(session) == 2
    session.undo()
    assert editor.property(MISTY, BACKDROP) == copy and grounds_with(session, copy) == [2]
    while session.undo_name:
        session.undo()
    assert build_rom(session) == session.rom.data


def test_the_final_one_can_only_be_copied(maps, own):
    assert FINAL not in options(maps, BACKDROP)
    copy = own.copy(BACKDROP, FINAL, "Mine", [BARON])
    again = own.copy(BACKDROP, copy, "Mine too", [])
    assert set(options(maps, BACKDROP)) == {*range(16), copy, again}
    book = book_of(maps)
    assert look(book, FINAL) == look(book, copy) == look(book, again)
    own.delete(BACKDROP, copy)
    assert MapEditor(maps).property(BARON, BACKDROP) == MOON_CAVE
    assert own.copy(BACKDROP, 0, "", []) == copy


def test_all_places(maps, own):
    numbers = [own.copy(BACKDROP, i, "", []) for i in range(15)]
    assert numbers == list(range(17, 32)) and own.why_full(BACKDROP)
    with pytest.raises(DataError, match="taken"):
        own.copy(BACKDROP, 1, "One more", [])
    assert len(build_rom(maps.session)) == 0x300000
    report = {use.name: use for use in space_report(maps.session)}
    assert "Own battle backgrounds" in report


def test_a_project_keeps_them(maps, own, tmp_path):
    session = maps.session
    own.copy(BACKDROP, CAVE, "Deep", [MISTY])
    session.project.rom_path = tmp_path / "game.sfc"
    session.project.rom_path.write_bytes(session.rom.data)
    session.save(tmp_path / "game.ff4proj")
    again = Session.open(tmp_path / "game.ff4proj")
    assert build_rom(again) == build_rom(session)
    assert MapEditor(Maps(again)).property(MISTY, BACKDROP) == 17
    assert options(Maps(again), BACKDROP)[17] == "Deep"


def test_a_copy_of_a_room_has_it_too(maps, own):
    own.copy(BACKDROP, CAVE, "Deep", [MISTY])
    editor = MapEditor(maps)
    rooms = NewRooms(editor, ObjectEditor(maps, Events(maps), editor))
    rooms.make(27, MISTY)
    assert editor.property(27, BACKDROP) == 17


def test_the_world_maps_can_have_it(maps, own):
    copy = own.copy(BACKDROP, 0, "Evening", [])
    books = DataBooks(Events(maps))
    entry = books.sections(DataRef(TERRAIN, 0))[0].entries[0]
    assert dict(entry.choices)[copy] == "Evening" and FINAL not in dict(entry.choices)
    entry.set(copy)
    assert grounds_with(maps.session, copy) == [0] and entry.get() == copy


def test_the_patch_knows_the_same_places():
    from importlib import resources
    from re import MULTILINE, findall

    text = resources.files("ff4workshop.patches").joinpath("graphics.asm").read_text("utf-8")
    value = dict(findall(r"^!(\w+) = (\$?[0-9A-F]+)\b", text, MULTILINE))
    for name, offset in (
        ("Rooms", places.ROOM_BACKDROPS), ("Layouts", places.LAYOUTS),
        ("OtherColours", places.OTHER_COLOURS), ("Darken", places.DARKEN),
        ("BackdropColours", places.COLOURS_OF_BACKDROPS),
    ):  # fmt: skip
        cpu = int(value[name][1:], 16)
        assert (cpu >> 16) * 0x8000 + (cpu & 0x7FFF) == offset, name
    assert int(value["BackdropBank"][1:], 16) * 0x8000 == places.backdrop_place(0)
    assert int(value["FirstBackdrop"]) == places.FIRST_BACKDROP


# In the windows


@pytest.fixture
def window(app, rom, tmp_path):
    copy = tmp_path / "game.sfc"
    copy.write_bytes(bytes(rom.data))
    window = MainWindow()
    window.show()
    assert window.open_path(copy, MISTY)
    window.animate.setChecked(False)
    yield window
    window.session = None
    window.close()


def test_in_the_windows(window, monkeypatch):
    form, seen = window.view.bottom.map_form, []

    def run(dialog):
        seen.append([button.text().replace("&", "") for button in dialog.buttons])
        dialog.name.setText("Deep")
        return 1

    def delete(box):
        seen.append(box.informativeText())
        box.clickedButton = lambda: next(b for b in box.buttons() if b.text() == "Delete")

    monkeypatch.setattr(own_button.CopyDialog, "exec", run)
    monkeypatch.setattr(QMessageBox, "exec", delete)
    form.own[BACKDROP].click()
    combo = form.combos[BACKDROP]
    assert seen[0][0] == "Only this map gets it" and seen[0][1].endswith("maps with Cave get it")
    assert combo.currentText() == "Deep" and form.own[BACKDROP].text() == "Your background"
    form.edit_backdrop.click()
    pictures = window.pictures.window
    assert pictures.ref == DataRef(PICTURE, 17) and pictures.page.name == "Deep"
    assert pictures.own.buttons[BACKDROP].isVisible()
    assert not pictures.own.buttons[TILESET].isVisible()
    monkeypatch.setattr(QInputDialog, "getText", lambda *_, **__: ("Deeper", True))
    form.own[BACKDROP].rename.trigger()
    assert combo.currentText() == "Deeper" == pictures.page.name
    window.session.set_entry(GROUND, 0, b"\x11")
    pictures.own.buttons[BACKDROP].remove.trigger()
    QTest.qWait(400)  # the main window follows a moment later
    assert seen[-1] == (
        "One map gets Cave back. Battles on the world maps that have it get Cave too. "
        "You can undo this."
    )
    assert combo.currentText() == "Cave" and combo.findText("Deeper") < 0
    assert pictures.ref.index < 17
    window.undo.trigger()
    assert combo.currentText() == "Deeper"
