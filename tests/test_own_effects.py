"""Own pictures of weapons and magic and their colours: copies, who has them, and the windows."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QInputDialog, QMessageBox

from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import (
    ATTACK_PICTURE,
    ITEM,
    LOOK,
    SWING,
    WEAPON_PICTURE,
    DataRef,
)
from ff4workshop.project.session import Session
from ff4workshop.rom import graphics as places
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.export import build_rom, rom_size, space_report
from ff4workshop.services.maps import Maps
from ff4workshop.services.own_effects import (
    EFFECT_COLOURS,
    LOOKS,
    MAGIC,
    PALETTE,
    SWINGS,
    WEAPON,
    OwnEffects,
    own_effects,
    turned,
)
from ff4workshop.services.pictures.book import PictureBook
from ff4workshop.services.pictures.effect_pages import SHEET
from ff4workshop.services.pictures.links import PictureLinks
from ff4workshop.ui import own_button
from ff4workshop.ui.main_window import MainWindow

FIRE_SWORD, WHIP, FIRE1 = DataRef(SWING, 28), DataRef(SWING, 51), DataRef(LOOK, 29)
PICTURES = {WEAPON: WEAPON_PICTURE, MAGIC: ATTACK_PICTURE}


@pytest.fixture
def maps(rom) -> Maps:
    return Maps(Session.new(rom, "Test"))


@pytest.fixture
def own(maps) -> OwnEffects:
    return OwnEffects(maps.session)


def book_of(maps: Maps) -> PictureBook:
    return PictureBook(maps, Catalog(maps.session, maps.labels))


def pixels(book: PictureBook, kind: str, number: int) -> list:
    drawing = book.drawing(book.pages[DataRef(kind, number)], 0)
    width, height = drawing.picture.width, drawing.picture.height
    return [drawing.colour_at(x, y) for y in range(height) for x in range(width)]


def test_copies_look_like_the_original(maps, own):
    book = book_of(maps)
    weapons = [r.index for r in book.pages if r.kind == WEAPON_PICTURE and r.index < 32]
    magic = [r.index for r in book.pages if r.kind == ATTACK_PICTURE and r.index < 32]
    assert len(weapons) == 17 and len(magic) == 16
    for number in weapons:
        new = own.copy(WEAPON, number, f"Mine {number}", [])
        old, now = pixels(book, WEAPON_PICTURE, number), pixels(book, WEAPON_PICTURE, new)
        assert len(now) == 32 * 16
        if len(old) < len(now):  # A swung weapon has nothing in the second picture.
            assert not any(now[y * 32 + x] for y in range(16) for x in range(16, 32))
            now = [now[y * 32 + x] for y in range(16) for x in range(16)]
        assert old == now, number
    for number in magic:
        new = own.copy(MAGIC, number, f"Mine {number}", [])
        old, now = pixels(book, ATTACK_PICTURE, number), pixels(book, ATTACK_PICTURE, new)
        # The last one is smaller. What follows it in the list belongs to another picture.
        size = 128 * 48 if number == 0x15 else 128 * 64
        assert old[:size] == now[:size] and not any(now[size:]), number
        assert book.pages[DataRef(ATTACK_PICTURE, new)].name == f"Mine {number}"


def test_turning_a_piece():
    piece = bytes(range(1, 25))
    assert turned(turned(piece, True, False), True, False) == piece
    upside = turned(piece, False, True)
    assert upside[:2] == piece[14:16] and upside[16] == piece[23]
    assert turned(bytes([1] * 24), True, False) == bytes([128] * 24)


def test_a_copy_changes_alone(maps, own):
    book = book_of(maps)
    records = maps.session.entries(SWINGS)[FIRE_SWORD.index]
    picture = own.copy(WEAPON, records[1], "Mine", [FIRE_SWORD])
    colours = own.copy(EFFECT_COLOURS, records[0], "Mine too", [FIRE_SWORD])
    assert (picture, colours) == (32, 64)
    assert maps.session.entries(SWINGS)[FIRE_SWORD.index] == bytes([64, 32]) + records[2:]
    before = pixels(book, WEAPON_PICTURE, records[1])
    page = book.pages[DataRef(WEAPON_PICTURE, picture)]
    assert page.colours[0].number == colours and page.used == 1
    drawing = book.drawing(page, 0)
    drawing.put(20, 3, 5)
    book.save(page, drawing)
    book.set_colours(page, page.colours[0], {3: 0x7FFF})
    assert maps.session.entries(PALETTE)[colours][6:8] == b"\xff\x7f"
    now, old = maps.session.entries(PALETTE), maps.session.original(PALETTE)
    assert all(now[i] == old[i] for i in range(64))
    assert pixels(book, WEAPON_PICTURE, records[1]) == before
    assert pixels(book, WEAPON_PICTURE, picture)[3 * 32 + 20] == 5


def test_empty_ones(maps, own):
    book = book_of(maps)
    new = own.copy(MAGIC, 11, "Nothing", [FIRE1], empty=True)
    assert not any(pixels(book, ATTACK_PICTURE, new)) and own.began_empty(MAGIC, new)
    again = own.copy(MAGIC, new, "Still nothing", [])
    assert own.began_empty(MAGIC, again) and own.like(MAGIC, again) == 11
    assert not own.began_empty(MAGIC, own.copy(MAGIC, 11, "", []))


def test_deleting_gives_the_original_back(maps, own):
    session = maps.session
    before = {key: session.entries(key) for key in (SWINGS, LOOKS)}
    sword = before[SWINGS][FIRE_SWORD.index]
    weapon = own.copy(WEAPON, sword[1], "Mine", own.users_of(WEAPON, sword[1]))
    magic = own.copy(MAGIC, 11, "Mine", own.users_of(MAGIC, 11))
    users = own.users_of(EFFECT_COLOURS, 32)
    assert {ref.kind for ref in users} == {SWING, LOOK}
    colours = own.copy(EFFECT_COLOURS, 32, "Mine", users)
    assert own.users_of(EFFECT_COLOURS, colours) == users and rom_size(session) == 3
    for what, number, like in ((WEAPON, weapon, sword[1]), (MAGIC, magic, 11),
                               (EFFECT_COLOURS, colours, 32)):  # fmt: skip
        assert own.delete(what, number) == like and not own_effects(session, what)
    assert rom_size(session) == 2
    assert all(session.entries(key) == entries for key, entries in before.items())
    with pytest.raises(DataError, match="cannot be deleted"):
        own.delete(WEAPON, 4)
    while session.undo_name:
        session.undo()
    assert build_rom(session) == session.rom.data


def test_all_places(maps, own):
    for what, most in ((WEAPON, 64), (MAGIC, 40), (EFFECT_COLOURS, 64)):
        for i in range(most):
            assert not own.why_full(what)
            own.copy(what, i % 8, "", [])
        assert own.why_full(what)
        with pytest.raises(DataError, match="taken"):
            own.copy(what, 1, "One more", [])
    data = build_rom(maps.session)
    assert len(data) == 0x300000
    session = maps.session
    assert data[places.weapon_place(63) :][:192] == session.entries("weaponPictures")[63]
    assert data[places.magic_place(39) :][:3072] == session.entries("magicPictures")[39]
    assert data[places.EFFECT_COLOURS :][:2048] == b"".join(session.entries(PALETTE))
    assert places.EFFECT_COLOURS % 0x8000 + 2048 <= 0x8000
    names = {use.name for use in space_report(session)}
    assert {"Own weapon pictures", "Own magic pictures"} <= names


def test_a_project_keeps_them(maps, own, tmp_path):
    session = maps.session
    own.copy(WEAPON, 4, "Blade", [FIRE_SWORD])
    own.copy(MAGIC, 11, "Flames", [FIRE1])
    own.copy(EFFECT_COLOURS, 26, "Violet", [FIRE1])
    session.project.rom_path = tmp_path / "game.sfc"
    session.project.rom_path.write_bytes(session.rom.data)
    session.save(tmp_path / "game.ff4proj")
    again = Session.open(tmp_path / "game.ff4proj")
    assert build_rom(again) == build_rom(session)
    pages = book_of(Maps(again)).pages
    assert pages[DataRef(WEAPON_PICTURE, 32)].name == "Blade"
    assert pages[DataRef(ATTACK_PICTURE, 32)].colours[0].name == "Violet"


def test_going_from_weapons_to_pictures_and_back(maps, own):
    links = PictureLinks(maps)
    assert links.picture_of(DataRef(ITEM, 28)) == DataRef(WEAPON_PICTURE, 4)
    new = DataRef(WEAPON_PICTURE, own.copy(WEAPON, 4, "Blade", []))
    assert links.home_of(new) is None
    own.copy(WEAPON, 4, "Blade", [FIRE_SWORD])
    home = links.home_of(DataRef(WEAPON_PICTURE, 33))
    assert home.data == FIRE_SWORD
    assert links.home_of(DataRef(WEAPON_PICTURE, SHEET)) is None


def test_the_patch_knows_the_same_places():
    from importlib import resources
    from re import MULTILINE, findall

    text = resources.files("ff4workshop.patches").joinpath("graphics.asm").read_text("utf-8")
    value = dict(findall(r"^!(\w+) = (\$?[0-9A-F]+)\b", text, MULTILINE))
    cpu = int(value["EffectColours"][1:], 16)
    assert (cpu >> 16) * 0x8000 + (cpu & 0x7FFF) == places.EFFECT_COLOURS
    assert int(value["WeaponBank"][1:], 16) * 0x8000 == places.weapon_place(0)
    assert int(value["MagicBank"][1:], 16) * 0x8000 == places.magic_place(0)
    assert int(value["FirstEffect"]) == places.FIRST_EFFECT
    assert places.weapon_place(64) <= places.HALVES - 0x4000
    ends = [places.magic_place(i) % 0x8000 + places.MAGIC_SIZE for i in range(40)]
    assert max(ends) <= 0x8000


# In the windows


@pytest.fixture
def window(app, rom, tmp_path):
    copy = tmp_path / "game.sfc"
    copy.write_bytes(bytes(rom.data))
    window = MainWindow()
    window.show()
    assert window.open_path(copy, 0)
    window.animate.setChecked(False)
    yield window
    window.session = None
    window.close()


@pytest.fixture
def dialogs(monkeypatch) -> list:
    """Answers the questions, and keeps what they said."""
    seen = []

    def run(dialog):
        seen.append([button.text().replace("&", "") for button in dialog.buttons])
        seen.append((dialog.name.text(), dialog.empty.isHidden()))
        dialog.name.setText("Mine")
        return 1

    def delete(box):
        seen.append(box.informativeText())
        box.clickedButton = lambda: next(b for b in box.buttons() if b.text() == "Delete")

    monkeypatch.setattr(own_button.CopyDialog, "exec", run)
    monkeypatch.setattr(QMessageBox, "exec", delete)
    return seen


def test_in_the_window_for_animations(window, dialogs, monkeypatch):
    window.animations.open(FIRE_SWORD)
    animations = window.animations.window
    field = animations.form.field("Weapon")
    assert field.currentText().startswith("4: ")
    field.own.click()
    assert dialogs[0][0] == "Only this weapon gets it"
    assert dialogs[0][1].endswith("weapons with this picture get it")
    assert dialogs[1] == ("Fire (sword) (own)", False)
    field = animations.form.field("Weapon")
    assert field.currentText() == "Mine" and field.own.text() == "Your picture"
    colours = animations.form.field("Colours")
    colours.own.click()
    assert dialogs[2][0] == "Only this animation gets them" and dialogs[3][1]
    assert animations.form.field("Colours").currentText() == "Mine"
    assert window.session.entries(SWINGS)[28][:2] == bytes([64, 32])
    animations.graphics.click()
    pictures = window.pictures.window
    assert pictures.ref == DataRef(WEAPON_PICTURE, 32) and pictures.page.name == "Mine"
    assert pictures.colouring.palette.number == 64
    assert "second picture" in pictures.sharing.text()
    monkeypatch.setattr(QInputDialog, "getText", lambda *_, **__: ("Better", True))
    animations.form.field("Weapon").own.rename.trigger()
    assert animations.form.field("Weapon").currentText() == "Better" == pictures.page.name
    animations.form.field("Weapon").own.remove.trigger()
    assert dialogs[-1] == "This weapon gets the original picture back. You can undo this."
    assert animations.form.field("Weapon").currentText().startswith("4: ")
    window.undo.trigger()
    assert animations.form.field("Weapon").currentText() == "Better"


def test_an_attack_in_the_window_for_animations(window, dialogs):
    window.animations.open(FIRE1)
    animations = window.animations.window
    animations.form.field("Graphics").own.click()
    assert dialogs[0][0] == "Only this attack gets it"
    assert dialogs[1] == ("Fire1 (own)", False)
    assert animations.form.field("Graphics").currentText() == "Mine"
    assert animations.steps.isVisible() and animations.blocks.isVisible()
    window.undo.trigger()
    assert animations.form.field("Graphics").currentText().startswith("11: ")


def test_in_the_graphics_window(window, dialogs):
    window.pictures.open(DataRef(WEAPON_PICTURE, SHEET))
    pictures = window.pictures.window
    weapon, colours = pictures.own.buttons[WEAPON], pictures.own.colours
    assert weapon.isHidden() and colours.isHidden()
    pictures.show_one(DataRef(WEAPON_PICTURE, 4))
    assert weapon.isVisible() and colours.isVisible()
    assert pictures.own.buttons[MAGIC].isHidden()
    weapon.click()
    assert dialogs[0][0] == "No weapon yet. You can choose it in the window for battle "\
        "animations later"  # fmt: skip
    assert pictures.ref == DataRef(WEAPON_PICTURE, 32) and weapon.text() == "Your picture"
    window.session.set_entry(SWINGS, 28, bytes([26, 32, 10, 1]))
    pictures.refresh()
    pictures.show_one(pictures.ref, 26)
    dialogs.clear()
    colours.click()
    assert dialogs[0][0] == "The animation with this picture gets them"
    assert dialogs[1][0] == "Fire (sword) (own)"
    assert pictures.ref == DataRef(WEAPON_PICTURE, 32)
    assert pictures.colouring.palette.number == 64 and colours.text() == "Your colours"
    assert window.session.entries(SWINGS)[28][:2] == bytes([64, 32])
    # The button follows the colours that are chosen.
    other = next(i for i, one in enumerate(pictures.page.colours) if one.number == 30)
    pictures.colouring.choose_colours(other)
    assert colours.text() == "New colours from these..."
    pictures.show_one(pictures.ref, 64)
    colours.remove.trigger()
    assert pictures.ref == DataRef(WEAPON_PICTURE, 32)
    assert window.session.entries(SWINGS)[28][:2] == bytes([26, 32])
    weapon.remove.trigger()
    assert window.session.entries(SWINGS)[28][:2] == bytes([26, 4])
    assert pictures.ref is not None and pictures.ref.index != 32
