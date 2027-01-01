"""Own tilesets and colours on the Map page."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QInputDialog, QMessageBox

from ff4workshop.model.data_refs import TILE_PICTURE, DataRef
from ff4workshop.services.export import rom_size
from ff4workshop.services.own_graphics import COLOURS, TILESET
from ff4workshop.ui import own_button
from ff4workshop.ui.main_window import MainWindow
from ff4workshop.ui.new_room_dialog import EmptyPage

MIST, KAIPO = 1, 2


@pytest.fixture
def window(app, rom, tmp_path):
    copy = tmp_path / "game.sfc"
    copy.write_bytes(bytes(rom.data))
    window = MainWindow()
    window.show()
    assert window.open_path(copy, MIST)
    window.view.canvas.set_animated(False)
    yield window
    window.session = None
    window.close()


@pytest.fixture
def answer(monkeypatch):
    """Answer the question for a copy, and keep what it said."""
    seen = []

    def give(name: str, everywhere: bool):
        def run(dialog):
            seen.append(dialog)
            dialog.name.setText(name)
            dialog.buttons[-1 if everywhere else 0].setChecked(True)
            return 1

        monkeypatch.setattr(own_button.CopyDialog, "exec", run)
        return seen

    return give


def test_a_copy_for_one_map(window, answer):
    view = window.view
    form = view.bottom.map_form
    before = [bytes(picture) for picture in view.scene.pictures]
    seen = answer("Autumn", False)
    for what in (TILESET, COLOURS):
        assert "copy" in form.own[what].text() and form.own[what].menu() is None
        form.own[what].click()
        assert form.combos[what].currentText() == "Autumn" and form.combos[what].currentData() == 32
        assert form.own[what].text().startswith("Your") and form.own[what].menu()
    assert [bytes(picture) for picture in view.scene.pictures] == before
    assert "3 MB" in own_button.LARGER and len(seen) == 2
    assert rom_size(window.session) == 3 and "3 MB" in window.space.toolTip()
    assert (view.maps.get(KAIPO).graphics, view.maps.get(KAIPO).palette) == (4, 4)
    form.edit_graphics.click()
    assert window.pictures.window.ref.index == 32
    window.undo.trigger()
    window.undo.trigger()
    assert form.combos[TILESET].currentData() == 4 and form.combos[TILESET].count() == 16
    assert rom_size(window.session) == 1 and not window.isWindowModified()


def test_a_copy_for_all_its_maps(window, answer, monkeypatch):
    view, form = window.view, window.view.bottom.map_form
    towns = view.editor.maps_with(4)
    answer("Towns", True)
    form.own[TILESET].click()
    assert view.editor.maps_with(32) == towns and view.editor.maps_with(4) == []
    monkeypatch.setattr(QInputDialog, "getText", lambda *_, **__: ("Villages", True))
    form.own[TILESET].rename.trigger()
    assert form.combos[TILESET].currentText() == "Villages"
    asked = []

    def delete(box):
        asked.append(box.text() + box.informativeText())
        box.clickedButton = lambda: next(b for b in box.buttons() if b.text() == "Delete")

    monkeypatch.setattr(QMessageBox, "exec", delete)
    form.own[TILESET].remove.trigger()
    assert "Villages" in asked[0] and "Town Exterior" in asked[0]
    assert view.editor.maps_with(4) == towns and rom_size(window.session) == 2


def test_the_name_must_not_be_empty(app, window):
    dialog = own_button.CopyDialog(window, TILESET, "Town", [("One", [1])], True)
    assert dialog.make.isEnabled() and dialog.name.text()
    dialog.name.setText("  ")
    assert not dialog.make.isEnabled()


def test_a_new_room_can_have_them(window, answer):
    form = window.view.bottom.map_form
    answer("Mine", False)
    form.own[TILESET].click()
    form.own[COLOURS].click()
    page = EmptyPage(window.view.maps)
    combo = page.combos["graphics"]
    combo.setCurrentIndex(combo.findText("Mine"))
    page._tileset()
    assert (page.room.graphics, page.room.palette) == (32, 32)
    assert page.room.title is None


def test_making_them_in_the_graphics_window(window, answer, monkeypatch):
    """A new one, first without a map, then for the open map."""
    view, tool = window.view, window.pictures
    tool.open(DataRef(TILE_PICTURE, 4))
    pictures = tool.window
    button = pictures.own.buttons[TILESET]
    seen = answer("Spare", True)
    monkeypatch.setattr(own_button.CopyDialog, "users", property(lambda _: []))
    button.click()
    texts = [each.text().replace("&", "") for each in seen[0].buttons]
    assert texts[0] == "Only Village Mist gets it" and texts[1].startswith("No map yet")
    assert texts[2].startswith("All") and "Town Exterior" in texts[2]
    monkeypatch.undo()
    assert pictures.ref == DataRef(TILE_PICTURE, 32) and pictures.page.name == "Spare"
    assert view.editor.maps_with(32) == [] and button.text() == "Your tileset"
    assert pictures.page.colours[0].name == "Town Exterior"
    tool._draw_others()
    combo = view.bottom.map_form.combos[TILESET]
    assert combo.findText("Spare") >= 0 and combo.currentData() == 4
    window.undo.trigger()
    assert DataRef(TILE_PICTURE, 32) not in pictures.book.pages
    assert pictures.ref == DataRef(TILE_PICTURE, 4)
    window.redo.trigger()
    assert DataRef(TILE_PICTURE, 32) in pictures.book.pages


def test_naming_and_deleting_in_the_graphics_window(window, answer, monkeypatch):
    view, tool = window.view, window.pictures
    tool.open(DataRef(TILE_PICTURE, 4))
    pictures = tool.window
    button = pictures.own.buttons[TILESET]
    answer("Mine", False)
    button.click()
    assert view.maps.get(MIST).graphics == 32 and view.maps.get(KAIPO).graphics == 4
    monkeypatch.setattr(QInputDialog, "getText", lambda *_, **__: ("Better", True))
    button.rename.trigger()
    assert pictures.page.name == "Better"
    assert pictures.pictures.list.currentItem().text() == "Better"
    asked = []

    def delete(box):
        asked.append(box.informativeText())
        box.clickedButton = lambda: next(b for b in box.buttons() if b.text() == "Delete")

    monkeypatch.setattr(QMessageBox, "exec", delete)
    button.remove.trigger()
    assert asked[0].startswith("One map gets Town Exterior back")
    assert pictures.ref == DataRef(TILE_PICTURE, 4) and view.maps.get(MIST).graphics == 4
    window.undo.trigger()
    assert pictures.ref == DataRef(TILE_PICTURE, 32) and view.maps.get(MIST).graphics == 32
    window.redo.trigger()
    assert DataRef(TILE_PICTURE, 32) not in pictures.book.pages and pictures.ref
    pictures.pictures.show_group("Portraits")
    assert not button.isVisible()
