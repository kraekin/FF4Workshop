"""Own sprites of characters: copies, empty ones, and choosing them in the windows."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from dataclasses import replace

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QInputDialog, QMessageBox

from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import SPRITE_PICTURE, DataRef
from ff4workshop.model.maps import Facing, Npc
from ff4workshop.project.session import Session
from ff4workshop.services.characters import Characters
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom, fits, rom_size, space_report
from ff4workshop.services.extra_fields import LOOK, with_fitting_colours
from ff4workshop.services.maps import Maps
from ff4workshop.services.own_graphics import SPRITE, TILESET, OwnGraphics, sprite_numbers
from ff4workshop.services.own_sprites import events_with
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.pictures.parts import parts_of
from ff4workshop.services.pictures.previews import preview_of
from ff4workshop.services.sprites import Sprites, own_colours
from ff4workshop.services.step_fields import Context
from ff4workshop.ui import own_button
from ff4workshop.ui.main_window import MainWindow
from ff4workshop.ui.map_view import OBJECTS

BARON, SOLDIER, MAN, PALADIN = 0, 24, 17, 9
GUARD, WALKER = 147, 47


@pytest.fixture
def maps(rom) -> Maps:
    return Maps(Session.new(rom, "Test"))


@pytest.fixture
def own(maps) -> OwnGraphics:
    return OwnGraphics(maps.session)


def someone(maps: Maps, number: int) -> Npc:
    return next(npc for npc in maps.characters(BARON) if npc.number == number)


def test_copies_look_like_the_original(maps, own):
    """On the map, in all directions and steps."""
    npc = replace(someone(maps, GUARD), wanders=False, animated=True)
    copies = {}
    for sprite in range(0, 107, 2):
        copies[sprite] = own.copy(SPRITE, sprite, f"Mine {sprite}", [])
    sprites = Sprites(maps.session)
    for sprite, copy in copies.items():
        for facing in Facing:
            for time in range(0, 64, 8):
                old, new = (
                    sprites.draw(replace(npc, sprite=one, facing=facing), time)
                    for one in (sprite, copy)
                )
                assert old.pixels == new.pixels, sprite


def test_pages_and_previews(maps, own):
    copies = {like: own.copy(SPRITE, like, f"Mine {like}", []) for like in (0, 17, 46, 48, 80)}
    book = PictureBook(maps, Catalog(maps.session, maps.labels))
    for like, copy in copies.items():
        old, new = (book.pages[DataRef(SPRITE_PICTURE, number)] for number in (like, copy))
        assert new.name == f"Mine {like}" and new.group == old.group
        assert new.colours[0].places == old.colours[0].places
        before, after = (parts_of(page, 0) for page in (old, new))
        if before:
            names = [part.name for part in before.parts]
            assert [part.name for part in after.parts][: len(names)] == names
        shown = [
            [m.name for m in preview_of(maps.session, page, 0, None).motions] for page in (old, new)
        ]
        assert shown[0] == shown[1]
    names = [p.name for p in parts_of(book.pages[DataRef(SPRITE_PICTURE, copies[17])], 0).parts]
    assert names[0] == "Down" and names[-1] == "Lies on the ground" and len(names) == 8
    assert not {row.ref.index for row in book.rows() if row.ref.kind == SPRITE_PICTURE
                and row.ref.index >= 128 and not row.changed}  # fmt: skip


def test_a_copy_changes_alone(maps, own):
    session = maps.session
    copy = own.copy(SPRITE, SOLDIER, "Captain", [GUARD])
    assert rom_size(session) == 3 and not fits(session, expanded=False)
    book = PictureBook(maps, Catalog(session, maps.labels))
    page = book.pages[DataRef(SPRITE_PICTURE, copy)]
    drawing = book.drawing(page, 0)
    drawing.put(3, 3, 5)
    drawing.put(60, 20, 6)
    book.save(page, drawing)
    assert (
        session.entries("mapSpriteGraphics")[SOLDIER]
        == (session.original("mapSpriteGraphics")[SOLDIER])
    )
    assert book.drawing(book.pages[page.ref], 0).colour_at(60, 20) == 6
    assert "Own sprites of characters" in {use.name for use in space_report(session)}
    assert maps.npc_name(GUARD).startswith("Soldier 1")
    second = own.copy(SPRITE, copy, "Second", [])
    entries = session.entries("mapSpriteGraphics")
    assert entries[second] == entries[copy]


def test_party_copies_keep_their_colours(maps, own):
    copy = own.copy(SPRITE, PALADIN, "Twin", [GUARD])
    empty = own.copy(SPRITE, PALADIN, "Drawn", [WALKER], empty=True)
    assert own_colours(maps.session, copy) == own_colours(maps.session, PALADIN) is not None
    assert own_colours(maps.session, empty) is None and own.began_empty(SPRITE, empty)
    assert not own.began_empty(SPRITE, copy)
    context = Context(Events(maps), BARON)
    names, values = LOOK[1].names(context, bytes(5))
    assert names[values.index(copy)] == "Twin" and len(values) == 109
    data = with_fitting_colours(context, bytes((0xFC, 9, 0, copy, 5)))
    assert data[4] == 3 and with_fitting_colours(context, data[:3] + bytes((empty, 3)))[4] == 4


def test_deleting_one_that_events_show(maps, own):
    session = maps.session
    session.set_expanded(True)
    twin = own.copy(SPRITE, PALADIN, "Twin", [GUARD])
    other = own.copy(SPRITE, MAN, "Other", [])
    data = bytes.fromhex(f"FC 09 01 {twin:02X} 03 E9 {twin:02X} FC 09 02 {other:02X} 05 FF")
    session.set_entry("moreEvents", 44, data)
    assert events_with(session, twin) == events_with(session, other) == 1
    own.delete(SPRITE, twin)
    wanted = bytes.fromhex(f"FC 09 01 09 03 E9 {twin:02X} FC 09 02 {other:02X} 05 FF")
    assert session.entries("moreEvents")[44] == wanted
    assert someone(maps, GUARD).sprite == PALADIN and twin not in sprite_numbers(session)
    session.undo()
    assert session.entries("moreEvents")[44] == data and someone(maps, GUARD).sprite == twin
    with pytest.raises(DataError, match="original"):
        own.delete(SPRITE, MAN)


def test_all_places(maps, own):
    numbers = [own.copy(SPRITE, i, f"Mine {i}", []) for i in range(64)]
    assert numbers == list(range(128, 192)) and own.why_full(SPRITE)
    with pytest.raises(DataError, match="taken"):
        own.copy(SPRITE, 1, "One more", [])
    assert len(build_rom(maps.session)) == 0x300000


def test_only_real_sprites_can_be_chosen(maps, own):
    people = Characters(maps, Events(maps))
    for wrong in (107, 127, 128, 191):
        with pytest.raises(DataError):
            people.set_sprite(GUARD, wrong)
    people.set_sprite(GUARD, own.copy(SPRITE, MAN, "Mine", []))


def test_a_project_keeps_them(maps, own, tmp_path):
    session = maps.session
    own.copy(SPRITE, SOLDIER, "Captain", [GUARD])
    own.copy(SPRITE, MAN, "", [WALKER], empty=True)
    session.project.rom_path = tmp_path / "game.sfc"
    session.project.rom_path.write_bytes(session.rom.data)
    session.save(tmp_path / "game.ff4proj")
    again = Session.open(tmp_path / "game.ff4proj")
    assert build_rom(again) == build_rom(session)
    names = Characters(Maps(again), Events(Maps(again))).sprite_names()
    assert (names[128], names[129]) == ("Captain", "Own 2")
    while session.undo_name:
        session.undo()
    assert build_rom(session) == session.rom.data


# In the windows


@pytest.fixture
def window(app, rom, tmp_path):
    copy = tmp_path / "game.sfc"
    copy.write_bytes(bytes(rom.data))
    window = MainWindow()
    window.show()
    assert window.open_path(copy, BARON)
    window.animate.setChecked(False)
    yield window
    window.session = None
    window.close()


@pytest.fixture
def answer(monkeypatch):
    """Answer the question for a copy, and keep what it said."""
    seen = []

    def give(name: str, which: int = 0, empty: bool = False):
        def run(dialog):
            seen.append([button.text().replace("&", "") for button in dialog.buttons])
            dialog.name.setText(name)
            dialog.buttons[which].setChecked(True)
            dialog.empty.setChecked(empty)
            seen.append(dialog.make.text())
            return 1

        monkeypatch.setattr(own_button.CopyDialog, "exec", run)
        return seen

    return give


def form_of(window, number: int):
    window.modes.actions()[OBJECTS].setChecked(True)
    window.view.show_object(someone(window.view.maps, number))
    return window.view.bottom.object_form.npc


def confirm(monkeypatch) -> list[str]:
    asked = []

    def delete(box):
        asked.append(box.informativeText())
        box.clickedButton = lambda: next(b for b in box.buttons() if b.text() == "Delete")

    monkeypatch.setattr(QMessageBox, "exec", delete)
    return asked


def test_on_the_page_of_a_character(window, answer, monkeypatch):
    form = form_of(window, GUARD)
    before = [sprite.pixels for sprite in window.view.scene.sprites]
    seen = answer("Captain")
    form.own.click()
    assert seen[0][0] == "Only this character gets it"
    assert seen[0][1].startswith("All ") and seen[0][1].endswith("that look like Soldier get it")
    assert form.look.currentText() == "Captain" and form.own.text() == "Your sprite"
    assert someone(window.view.maps, GUARD).sprite == 128 and form.colours.isEnabled()
    assert [sprite.pixels for sprite in window.view.scene.sprites] == before
    form.draw.click()
    pictures = window.pictures.window
    assert pictures.ref == DataRef(SPRITE_PICTURE, 128) and pictures.page.name == "Captain"
    assert pictures.own.buttons[SPRITE].isVisible()
    assert not pictures.own.buttons[TILESET].isVisible()
    book = pictures.book
    for index, changes in ((SOLDIER, False), (128, True)):
        page = book.pages[DataRef(SPRITE_PICTURE, index)]
        drawing = book.drawing(page, 0)
        for x in range(64):
            drawing.put(x, 8, 5)
        book.save(page, drawing)
        pictures.edited.emit()
        QTest.qWait(400)  # the map follows a moment later, so that drawing stays quick
        assert (someone_pixels(window, GUARD) not in before) == changes, "only its own one"
    form_of(window, GUARD)
    monkeypatch.setattr(QInputDialog, "getText", lambda *_, **__: ("Major", True))
    form.own.rename.trigger()
    assert form.look.currentText() == "Major" and pictures.page.name == "Major"
    asked = confirm(monkeypatch)
    form.own.remove.trigger()
    assert asked == ["This character gets Soldier back. You can undo this."]
    assert form.look.currentText() == "Soldier" and form.look.findText("Major") < 0
    window.undo.trigger()
    form_of(window, GUARD)
    assert form.look.currentText() == "Major"


def test_an_empty_one_for_the_party_colours(window, answer):
    form = form_of(window, GUARD)
    seen = answer("Drawn", empty=True)
    form.own.click()
    assert seen[1] == "Make an empty one"
    assert not any(someone_pixels(window, GUARD))
    form.look.setCurrentIndex(form.look.findData(PALADIN))
    form.look.activated.emit(form.look.currentIndex())
    assert not form.colours.isEnabled()
    answer("Twin")
    form.own.click()
    assert form.look.currentText() == "Twin" and not form.colours.isEnabled()


def someone_pixels(window, number: int) -> bytes:
    return next(s.pixels for s in window.view.scene.sprites if s.npc.number == number)


def test_in_the_graphics_window(window, answer, monkeypatch):
    view, tool = window.view, window.pictures
    form_of(window, GUARD)
    tool.open(DataRef(SPRITE_PICTURE, SOLDIER))
    pictures = tool.window
    seen = answer("Spare", 1)
    pictures.own.buttons[SPRITE].click()
    assert seen[0][0].startswith("Only Soldier 1") and "Looks like" in seen[0][1]
    assert pictures.ref == DataRef(SPRITE_PICTURE, 128) and pictures.page.name == "Spare"
    assert someone(view.maps, GUARD).sprite == SOLDIER
    drawing = pictures.book.drawing(pictures.page, 0)
    assert drawing.colour_at(8, 8) is not None
    asked = confirm(monkeypatch)
    pictures.own.buttons[SPRITE].remove.trigger()
    assert asked == ["No character uses it. You can undo this."]
    assert pictures.ref == DataRef(SPRITE_PICTURE, SOLDIER)
    window.undo.trigger()
    assert pictures.ref == DataRef(SPRITE_PICTURE, 128)
    while window.session.undo_name:
        window.undo.trigger()
    assert DataRef(SPRITE_PICTURE, 128) not in pictures.book.pages
