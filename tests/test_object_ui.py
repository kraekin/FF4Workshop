"""Editing chests, doors, events and characters with the mouse, keys and forms."""

from dataclasses import replace

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from ff4workshop.model.maps import Chest, Door, EventTrigger, Facing, Npc
from ff4workshop.services.characters import SAYS_LINE
from ff4workshop.services.new_rooms import EmptyRoom, usual_room
from ff4workshop.services.painting import Pattern
from ff4workshop.ui import export_question, map_opening, object_tools
from ff4workshop.ui.door_dialog import DoorDialog
from ff4workshop.ui.main_window import MainWindow
from ff4workshop.ui.map_view import OBJECTS, TILES
from ff4workshop.ui.new_room_dialog import NewRoomDialog, Wanted
from ff4workshop.ui.shared_question import EVERYWHERE, SEPARATE

KAIPO, INN, MISTY_CAVE, SHARED, OVERWORLD = 2, 14, 108, 207, 512


@pytest.fixture
def window(app, rom, monkeypatch):
    errors = []
    monkeypatch.setattr("sys.excepthook", lambda *error: errors.append(error))
    monkeypatch.setattr(QMessageBox, "exec", lambda box: pytest.fail(box.text()))
    window = MainWindow()
    window.show()
    assert window.open_path(rom.path, MISTY_CAVE)
    window.modes.actions()[OBJECTS].setChecked(True)
    yield window
    window.session = None
    window.close()
    assert not errors


def mouse(window, *cells):
    """Press on the first cell, move over the others, and let go."""
    canvas = window.view.canvas

    def at(cell):
        canvas.show_cell(*cell)
        return canvas.cell_rect(*cell).center().toPoint()

    QTest.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=at(cells[0]))
    for cell in cells[1:]:
        canvas.dragged.emit(*cell)
    canvas._pressed = canvas._pressed or cells[0]
    QTest.mouseRelease(canvas.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(1, 1))


def things(window, kind):
    return [item for item in window.view.scene.map.objects if isinstance(item, kind)]


def tile(window, x, y):
    return window.view.scene.map.layer1[y * 32 + x]


def problems(window):
    return window.view.checks.on_map(window.view.scene.map)


def test_add_a_chest_with_the_toolbar(window):
    before = window.view.scene.map
    window.object_bar.add[Chest].trigger()
    assert window.object_bar.add[Chest].isChecked()
    mouse(window, (12, 20))
    chest = window.view.canvas.selected_object
    assert isinstance(chest, Chest) and (chest.x, chest.y) == (12, 20)
    assert tile(window, 12, 20) == 0x78
    assert not window.object_bar.add[Chest].isChecked()
    assert problems(window) == []
    window.undo.trigger()
    assert window.view.scene.map == before
    assert not window.session.changed_tables()


def test_escape_puts_the_tool_away(window):
    window.object_bar.add[Chest].trigger()
    window.object_bar._escape.trigger()
    mouse(window, (12, 20))
    assert window.view.canvas.selected_object is None
    assert not window.session.changed_tables()


def test_drag_a_chest(window):
    chest = things(window, Chest)[0]
    floor = tile(window, 12, 20)
    old = (chest.x, chest.y)
    mouse(window, old, (12, 20))
    moved = window.view.canvas.selected_object
    assert (moved.x, moved.y) == (12, 20) and moved.index == chest.index
    assert tile(window, 12, 20) == 0x78 and tile(window, *old) != 0x78
    assert problems(window) == [] and floor
    window.undo.trigger()
    assert not window.session.changed_tables()


def test_copy_paste_and_delete(window):
    count = len(things(window, Chest))
    chest = things(window, Chest)[2]
    mouse(window, (chest.x, chest.y))
    window.object_bar.copy.trigger()
    mouse(window, (12, 20))
    assert window.view.canvas.selected_object is None
    window.object_bar.paste.trigger()
    copy = window.view.canvas.selected_object
    assert (copy.x, copy.y, copy.item) == (12, 20, chest.item)
    window.object_bar.delete.trigger()
    assert window.view.canvas.selected_object is None
    assert len(things(window, Chest)) == count
    assert problems(window) == [] and tile(window, 12, 20) != 0x78


def test_keys_belong_to_one_mode(window):
    bars = window.object_bar, window.paint_bar
    assert not bars[0].isHidden() and bars[1].isHidden()
    assert not any(action.isVisible() for action in (bars[1].copy, bars[1].paste))
    window.modes.actions()[TILES].setChecked(True)
    assert bars[0].isHidden() and not bars[1].isHidden()
    assert not any(action.isVisible() for action in bars[0].edit_actions)


def test_chest_form(window):
    chest = things(window, Chest)[0]
    window.view.show_object(chest)
    form = window.view.bottom.object_form.chest
    form.item.setCurrentIndex(form.item.findData(5))
    form.item.activated.emit(0)
    assert things(window, Chest)[0].item == 5
    form.guard.setCurrentIndex(form.guard.findData(3))
    form.guard.activated.emit(0)
    assert things(window, Chest)[0].battle == 451
    form.kind.setCurrentIndex(1)
    form.kind.activated.emit(1)
    form.gp.setValue(1900)
    changed = things(window, Chest)[0]
    assert changed.gp == 2000 and changed.battle is None and form.gp.value() == 2000
    form.kind.setCurrentIndex(0)
    form.kind.activated.emit(0)
    assert things(window, Chest)[0].item
    window.view.bottom.object_form.place_x.setValue(9)
    assert things(window, Chest)[0].x == 9
    assert window.view.canvas.selected_object.x == 9


def test_typing_something_unknown_changes_nothing(window):
    window.view.show_object(things(window, Chest)[0])
    item = window.view.bottom.object_form.chest.item
    name = item.currentText()
    item.lineEdit().setText("no such thing")
    item.lineEdit().editingFinished.emit()
    assert item.currentText() == name
    assert not window.session.changed_tables()


def test_event_form(window):
    window.view.show_object(things(window, EventTrigger)[0])
    form = window.view.bottom.object_form.trigger
    form.runs.setCurrentIndex(form.runs.findData(0))
    form.runs.activated.emit(0)
    trigger = things(window, EventTrigger)[0]
    assert window.view.objects.editor.event_of(trigger.script) == 0


def test_character_form(window):
    window.view.open_map(KAIPO)
    npc = things(window, Npc)[0]
    window.view.show_object(npc)
    form = window.view.bottom.object_form.npc
    assert form.does.currentData() == SAYS_LINE
    form.facing.setCurrentIndex(Facing.LEFT.value)
    form.facing.activated.emit(Facing.LEFT.value)
    form.line.setCurrentIndex(2)
    form.line.activated.emit(2)
    form.look.setCurrentIndex(form.look.findData(3))
    form.look.activated.emit(0)
    form.shown.click()
    changed = things(window, Npc)[0]
    assert (changed.facing, changed.sprite) == (Facing.LEFT, 3)
    assert changed.visible_at_start != npc.visible_at_start
    people = window.view.objects.editor.characters
    assert people.talk(npc.number) == (SAYS_LINE, 2)
    form.new.click()
    new = things(window, Npc)[0]
    assert new.number != npc.number and new.sprite == 3
    assert people.talk(new.number) == (SAYS_LINE, 2)
    for _ in range(5):
        window.undo.trigger()
    assert not window.session.changed_tables()


def test_shared_characters_are_asked_about_once(window, monkeypatch):
    answers = [None, EVERYWHERE, SEPARATE]
    monkeypatch.setattr(object_tools, "ask_shared_characters", lambda *a: answers.pop(0))
    editor = window.view.objects.editor
    window.view.open_map(SHARED)
    before = len(things(window, Npc))
    tools = window.view.objects
    tools.add(Npc, 5, 5)
    assert len(things(window, Npc)) == before
    tools.add(Npc, 5, 5)
    tools.add(Npc, 6, 5)
    assert len(things(window, Npc)) == before + 2 and len(answers) == 1
    assert len(editor.list_users(SHARED)) == 4
    tools._agreed.clear()
    tools.delete()
    assert len(things(window, Npc)) == before + 1
    assert editor.list_users(SHARED) == [SHARED]


def test_a_new_door_asks_where_it_leads(window, monkeypatch):
    window.view.open_map(INN)
    count = len(things(window, Door))
    monkeypatch.setattr(DoorDialog, "exec", lambda dialog: DoorDialog.DialogCode.Rejected)
    window.view.objects.add(Door, 20, 14)
    assert len(things(window, Door)) == count and not window.session.changed_tables()

    def choose(dialog):
        dialog.list.select(KAIPO)
        dialog._clicked(16, 20)
        dialog.want_back.setChecked(True)
        dialog.set_back.setChecked(True)
        dialog._clicked(16, 21)
        return DoorDialog.DialogCode.Accepted

    monkeypatch.setattr(DoorDialog, "exec", choose)
    window.view.objects.add(Door, 20, 14)
    door = window.view.canvas.selected_object
    assert (door.to_map, door.to_x, door.to_y) == (KAIPO, 16, 20)
    window.view.go_to(KAIPO, 16, 21)
    back = things(window, Door)[-1]
    assert (back.x, back.y, back.to_map) == (16, 21, INN)
    assert problems(window) == []
    window.undo.trigger()
    assert not window.session.changed_tables()


def test_a_door_to_a_world_map(window, monkeypatch):
    def choose(dialog):
        dialog.list.select(OVERWORLD)
        # It starts at the way into this map.
        assert dialog.arrival in {
            (item.x, item.y)
            for item in dialog._map.objects
            if isinstance(item, Door) and item.to_map == MISTY_CAVE
        }
        assert not dialog.facing.isVisibleTo(dialog)
        dialog._clicked(100, 50)
        return DoorDialog.DialogCode.Accepted

    monkeypatch.setattr(DoorDialog, "exec", choose)
    window.view.objects.add(Door, 12, 20)
    door = window.view.canvas.selected_object
    assert (door.to_world, door.to_x, door.to_y) == (0, 100, 50)
    form = window.view.bottom.object_form.door
    form.open.click()
    assert window.view.scene.map.number == OVERWORLD


def test_a_tile_that_runs_nothing_can_be_fixed(window):
    trigger = things(window, EventTrigger)[0]
    wall = next(
        cell for cell, t in enumerate(window.view.scene.map.layer1)
        if not window.view.scene.flags[t].walkable
    )  # fmt: skip
    window.view.show_object(trigger)
    window.view.objects.move(wall % 32, wall // 32)
    form = window.view.bottom.object_form
    if form.problem.isHidden():
        pytest.skip("A tile that looks the same was found")
    form.fix.click()
    assert form.problem.isHidden() and problems(window) == []


def test_export_tells_about_moved_chests_once(window, monkeypatch):
    view, told = window.view, []

    def press(box):
        told.append(box.text())
        monkeypatch.setattr(
            QMessageBox, "clickedButton",
            lambda box: next(b for b in box.buttons() if b.text() == "Export"),
        )  # fmt: skip

    monkeypatch.setattr(QMessageBox, "exec", press)
    assert export_question.may_export(window, view.checks, view.maps) and not told
    view.objects.add(Chest, 12, 20)
    assert export_question.may_export(window, view.checks, view.maps)
    assert export_question.may_export(window, view.checks, view.maps)
    assert len(told) == 1 and "chests" in told[0]


def test_right_click_menu(window):
    chest = things(window, Chest)[0]
    window.view._menu_wanted_at = None
    window.view.show_object(chest)
    menu = window.tests.map_menu(chest.x, chest.y)
    names = [action.text() for action in menu.actions() if action.text()]
    assert names[:2] == ["Copy Cure1", "Delete Cure1"]
    assert "Add door here" in names
    menu.deleteLater()


def test_random_battles_of_a_map(window):
    window.modes.actions()[TILES].setChecked(True)
    form = window.view.bottom.map_form
    assert form.rate.value() == 7 and form.group.isEnabled() and "%" in form.group.toolTip()
    form.rate.setValue(20)
    form.group.setCurrentIndex(4)
    form.group.activated.emit(4)
    assert window.session.entries("mapBattleProbability")[MISTY_CAVE] == b"\x14"
    assert window.session.entries("mapBattle")[MISTY_CAVE] == b"\x04"
    form.rate.setValue(0)
    assert not form.group.isEnabled()
    for _ in range(3):
        window.undo.trigger()
    assert not window.session.changed_tables() and form.rate.value() == 7


def test_make_a_new_room(window, monkeypatch):
    view, form = window.view, window.view.bottom.map_form
    window.modes.actions()[TILES].setChecked(True)
    view.open_map(253)
    assert form.new_room.isHidden() and "No door" in form.unused.text()
    view.open_map(27)
    assert not form.new_room.isHidden() and form.properties.isHidden()
    monkeypatch.setattr(map_opening, "choose_room", lambda parent, maps, number: None)
    form.new_room.click()
    assert not window.session.changed_tables()
    monkeypatch.setattr(map_opening, "choose_room", lambda parent, maps, number: Wanted(number, 14))
    form.new_room.click()
    room = view.scene.map
    assert room.number == 27 and room.layer1 and not room.objects
    assert form.new_room.isHidden() and not form.properties.isHidden()
    assert view.list.tree.currentItem().text(0) == "New room (map 27)"
    window.modes.actions()[OBJECTS].setChecked(True)
    window.object_bar.add[Chest].trigger()
    mouse(window, (3, 4))
    assert len(things(window, Chest)) == 1 and problems(window) == []
    window.undo.trigger()
    window.undo.trigger()
    assert view.scene.map.layer1 is None and not form.new_room.isHidden()
    assert not window.session.changed_tables()


def test_choosing_what_a_new_room_starts_from(window):
    dialog = NewRoomDialog(window, window.view.maps, 27)
    dialog.tabs.setCurrentWidget(dialog.copy)
    assert not dialog.make.isEnabled() and dialog.make.toolTip()
    assert 27 not in dialog.copy.list._items
    dialog.copy.list.select(14)
    assert dialog.wanted == Wanted(27, 14) and dialog.make.isEnabled()
    dialog.tabs.setCurrentWidget(dialog.empty)
    assert isinstance(dialog.wanted.room, EmptyRoom)
    dialog.deleteLater()


def test_an_empty_room(window, monkeypatch):
    """A tileset brings its colours. Music stays as soon as the user has chosen some."""
    view = window.view
    dialog = NewRoomDialog(window, view.maps, 27)
    page, combos = dialog.empty, dialog.empty.combos
    assert dialog.wanted.room == usual_room(view.maps, 5) and dialog.make.isEnabled()

    def choose(key, index):
        combos[key].setCurrentIndex(index)
        combos[key].activated.emit(index)

    choose("graphics", 14)
    assert dialog.wanted.room == usual_room(view.maps, 14)
    choose("song", 3)
    choose("title", 2)
    choose("graphics", 6)
    assert dialog.wanted.room == replace(usual_room(view.maps, 6), song=3, title=1)
    door = next(i for i, flags in enumerate(view.maps.tile_flags(6)) if flags.trigger)
    page.tiles.picked.emit(Pattern.single(door))
    assert not dialog.make.isEnabled() and dialog.make.toolTip() and page.problem.text()
    page.tiles.picked.emit(Pattern.single(1))
    assert dialog.make.isEnabled() and not page.problem.text()
    wanted = dialog.wanted
    dialog.deleteLater()
    window.modes.actions()[TILES].setChecked(True)
    view.open_map(27)
    monkeypatch.setattr(map_opening, "choose_room", lambda parent, maps, number: wanted)
    view.bottom.map_form.new_room.click()
    room = view.scene.map
    assert set(room.layer1) == {1} and room.title == "2F" and room.song == 3
    assert view.canvas.picture is not None and problems(window) == []
    window.undo.trigger()
    assert view.scene.map.layer1 is None and not window.session.changed_tables()
