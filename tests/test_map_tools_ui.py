"""Getting around maps, moving selected tiles, drawing rooms, and several things at once."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QInputDialog, QMenu, QMessageBox

from ff4workshop.model.maps import Chest, Npc
from ff4workshop.services.painting import LAYER1, LAYER2, Pattern
from ff4workshop.ui import new_room_dialog, object_tools
from ff4workshop.ui.main_window import MainWindow
from ff4workshop.ui.map_view import EVENTS, OBJECTS, TILES
from ff4workshop.ui.painter import Tool
from ff4workshop.ui.shared_question import EVERYWHERE, SEPARATE

MIST, BARON, INN, ROSA, EBLAN, OVERWORLD, FREE, FREE_HIGH = 1, 0, 11, 14, 94, 512, 27, 297
WATERY_PASS, ANTLION = 113, 120
NONE, CTRL, SHIFT = (
    Qt.KeyboardModifier.NoModifier,
    Qt.KeyboardModifier.ControlModifier,
    Qt.KeyboardModifier.ShiftModifier,
)
LEFT = Qt.MouseButton.LeftButton


@pytest.fixture
def window(app, rom, monkeypatch):
    errors = []
    monkeypatch.setattr("sys.excepthook", lambda *error: errors.append(error))
    monkeypatch.setattr(QMessageBox, "exec", lambda box: pytest.fail(box.informativeText()))
    window = MainWindow()
    window.show()
    assert window.open_path(rom.path, ROSA)
    window.activateWindow()
    QApplication.processEvents()
    yield window
    window.session = None
    window.close()
    assert not errors


def at(window, cell) -> QPoint:
    return window.view.canvas.cell_rect(*cell).center().toPoint()


def drag(window, *cells, mod=NONE, end=True):
    """Drag with real mouse events. end=False leaves the button down."""
    canvas = window.view.canvas
    canvas.set_zoom(1)
    target = canvas.viewport()
    QTest.mousePress(target, LEFT, mod, at(window, cells[0]))
    for cell in cells[1:]:
        QTest.mouseMove(target, at(window, cell))
        QApplication.processEvents()
    if end:
        QTest.mouseRelease(target, LEFT, mod, at(window, cells[-1]))


def key(window, code, mod=NONE):
    target = window.view.canvas if mod == NONE else window
    window.view.canvas.setFocus()
    QTest.keyClick(target, code, mod)
    QApplication.processEvents()


def tiles(window, number=None, layer=LAYER1):
    number = window.view.scene.map.number if number is None else number
    return window.view.editor.layers(number)[layer]


def block(layer, x, y, width, height):
    return [layer[row * 32 + x : row * 32 + x + width] for row in range(y, y + height)]


def objects_mode(window, number):
    window.view.open_map(number)
    window.modes.actions()[OBJECTS].setChecked(True)


def places(window):
    return sorted((type(item).__name__, item.x, item.y) for item in window.view.objects.chosen)


# Getting around


def test_a_map_opens_on_its_room(window):
    canvas = window.view.canvas
    canvas.centre_on(31, 31)
    window.view.open_map(EBLAN)
    assert canvas.viewport().rect().contains(at(window, (0, 0)))
    # A map that was open before keeps its place.
    canvas.centre_on(31, 31)
    left = canvas.centre_cell()
    window.view.open_map(ROSA)
    window.view.open_map(EBLAN)
    assert canvas.centre_cell() == left


def test_back_and_forward(window):
    view, history = window.view, window.view.history
    assert not view.places.back.isEnabled() and not view.places.forward.isEnabled()
    for number in (INN, EBLAN, OVERWORLD):
        view.open_map(number)
    key(window, Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier)
    key(window, Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier)
    assert view.scene.map.number == INN
    key(window, Qt.Key.Key_Right, Qt.KeyboardModifier.AltModifier)
    assert view.scene.map.number == EBLAN
    view.open_map(BARON)
    assert not view.places.forward.isEnabled()
    assert history.recent == [BARON, EBLAN, INN, OVERWORLD, ROSA]
    view.canvas.side_button.emit(-1)
    assert view.scene.map.number == EBLAN


def test_fitting_the_map_to_the_window(window):
    canvas = window.view.canvas
    window.view.open_map(BARON)
    key(window, Qt.Key.Key_0, CTRL)
    assert window.zoom.currentText().startswith("Fit")
    assert 32 * 16 * canvas.zoom <= min(canvas.viewport().width(), canvas.viewport().height())
    before = canvas.zoom
    window.resize(window.width() + 60, window.height() + 200)
    QApplication.processEvents()
    assert canvas.zoom > before
    window.view.open_map(OVERWORLD)
    assert canvas.fitting and 256 * 16 * canvas.zoom <= canvas.viewport().width()
    window.view.open_map(BARON)
    canvas.step_zoom(-1)
    assert not canvas.fitting and not window.zoom.currentText().startswith("Fit")


def test_dragging_to_the_edge_scrolls(window):
    canvas = window.view.canvas
    canvas.set_zoom(3)
    canvas.centre_on(0, 0)
    target, bar = canvas.viewport(), canvas.horizontalScrollBar()
    QTest.mousePress(target, LEFT, NONE, at(window, (1, 1)))
    QTest.mouseMove(target, QPoint(target.width() + 60, 100))
    for _ in range(100):
        QTest.qWait(20)
        if bar.value() > 60:
            break
    assert bar.value() > 60
    QTest.mouseRelease(target, LEFT, NONE, QPoint(target.width() + 60, 100))
    there = bar.value()
    QTest.qWait(150)
    assert bar.value() == there
    assert window.view.painter.selection[2] > 2


# Moving tiles


def test_dragging_a_selection_moves_it(window):
    before = tiles(window)
    drag(window, (2, 5), (4, 7))
    table = block(before, 2, 5, 3, 3)
    drag(window, (3, 6), (8, 8), (18, 20))
    after = tiles(window)
    assert window.view.painter.selection == (17, 19, 3, 3)
    assert block(after, 17, 19, 3, 3) == table
    # The floor around it closes the hole.
    assert block(after, 2, 5, 3, 3) == [bytes([1]) * 3] * 3
    assert sum(a != b for a, b in zip(before, after, strict=True)) <= 18
    # What was under it comes back when it moves on.
    drag(window, (18, 20), (18, 21))
    assert block(tiles(window), 17, 19, 3, 1) == block(before, 17, 19, 3, 1)
    window.undo.trigger()
    assert tiles(window) == after and window.view.painter.selection == (17, 19, 3, 3)
    window.undo.trigger()
    assert tiles(window) == before and window.view.painter.selection == (2, 5, 3, 3)


def test_dragging_with_ctrl_copies(window):
    before = tiles(window)
    drag(window, (2, 5), (4, 7))
    drag(window, (3, 6), (18, 20), mod=CTRL)
    after = tiles(window)
    assert block(after, 17, 19, 3, 3) == block(before, 2, 5, 3, 3) == block(after, 2, 5, 3, 3)


def test_escape_puts_dragged_tiles_back(window):
    before = tiles(window)
    drag(window, (2, 5), (4, 7))
    drag(window, (3, 6), (18, 20), end=False)
    assert window.view.scene.map.layer1 != before
    key(window, Qt.Key.Key_Escape)
    assert window.view.scene.map.layer1 == before == tiles(window)
    assert window.view.painter.selection == (2, 5, 3, 3) and not window.undo.isEnabled()


def test_arrow_keys_move_tiles_in_one_step(window):
    before = tiles(window)
    drag(window, (2, 5), (4, 7))
    for code in (Qt.Key.Key_Down, Qt.Key.Key_Down, Qt.Key.Key_Right):
        key(window, code)
    assert window.view.painter.selection == (3, 7, 3, 3)
    assert block(tiles(window), 3, 7, 3, 3) == block(before, 2, 5, 3, 3)
    window.undo.trigger()
    assert tiles(window) == before and not window.undo.isEnabled()


def test_cutting_and_clearing(window):
    before = tiles(window)
    drag(window, (2, 5), (4, 7))
    key(window, Qt.Key.Key_X, CTRL)
    assert block(tiles(window), 2, 5, 3, 3) == [bytes([1]) * 3] * 3
    drag(window, (20, 20))
    assert block(tiles(window), 20, 20, 3, 3) == block(before, 2, 5, 3, 3)
    window.undo.trigger()
    window.undo.trigger()
    assert tiles(window) == before
    drag(window, (2, 5), (4, 7))
    key(window, Qt.Key.Key_Delete)
    assert block(tiles(window), 2, 5, 3, 3) != block(before, 2, 5, 3, 3)
    assert "clear tiles" in window.undo.text()


@pytest.mark.parametrize("answer", (EVERYWHERE, SEPARATE, None))
def test_tiles_for_another_tileset(window, monkeypatch, answer):
    asked = []
    view = window.view
    monkeypatch.setattr(
        "ff4workshop.ui.map_view.ask_other_tiles", lambda *a: asked.append(a) or answer
    )
    wanted = []
    view.build_wanted.disconnect()
    view.build_wanted.connect(lambda: wanted.append(1))
    drag(window, (2, 5), (4, 7))
    key(window, Qt.Key.Key_C, CTRL)
    copied = block(tiles(window), 2, 5, 3, 3)
    view.open_map(INN)
    drag(window, (22, 3))
    assert not asked, "The inn has the same tileset"
    window.undo.trigger()
    view.open_map(MIST)
    before = tiles(window)
    key(window, Qt.Key.Key_V, CTRL)
    drag(window, (20, 20))
    assert len(asked) == 1 and len(wanted) == (answer == SEPARATE)
    if answer == EVERYWHERE:
        assert block(tiles(window), 20, 20, 3, 3) == copied
        key(window, Qt.Key.Key_V, CTRL)
        drag(window, (4, 4))
        assert len(asked) == 1, "It asks once"
    else:
        assert tiles(window) == before


# Rooms


def test_drawing_a_room(window):
    view, before = window.view, tiles(window)
    window.paint_bar.tools[Tool.ROOM].trigger()
    assert view.top.tabs.currentWidget() is view.top.rooms and view.painter.room.name == "House"
    drag(window, (16, 14), (18, 16), (25, 24))
    after = tiles(window)
    wall, face, floor = 0x41, 0x40, 0x01
    side = bytes([wall, *[floor] * 8, wall])
    assert block(after, 16, 14, 10, 11) == [
        bytes([wall] * 10), *[bytes([wall, *[face] * 8, wall])] * 2, *[side] * 5,
        bytes([wall] * 10), *[bytes([face] * 10)] * 2,
    ]  # fmt: skip
    assert "paint room" in window.undo.text()
    window.undo.trigger()
    assert tiles(window) == before and not window.undo.isEnabled()
    window.paint_bar.tools[Tool.PENCIL].trigger()
    assert view.top.tabs.currentIndex() == 0


def test_taking_a_room_from_the_map(window, monkeypatch):
    view = window.view
    rooms = view.top.rooms
    ready = [stamp.name for stamp in rooms._ready_made()]
    assert not rooms.save.isEnabled() and rooms.save.toolTip()
    drag(window, (0, 0), (12, 10))
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Rosa", True))
    rooms.save.click()
    room = view.painter.room
    assert view.painter.tool is Tool.ROOM and room.name == "Rosa" and not room.ready
    # The same as the ready-made one, although this room is full of furniture.
    assert (room.pattern, room.border) == (
        rooms._ready_made()[0].pattern, rooms._ready_made()[0].border,
    )  # fmt: skip
    # Each tileset keeps its own room.
    view.open_map(MIST)
    assert view.painter.room.name != "Rosa"
    view.open_map(INN)
    assert view.painter.room.name == "Rosa" and rooms.rename.isEnabled()
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Yes)
    rooms.remove.click()
    assert [rooms.stamps.item(i).text().split("\n")[0] for i in range(1, rooms.stamps.count())] == (
        ready
    )
    assert view.painter.room.name == ready[0]


def test_a_cave_with_water_brings_its_water(window, monkeypatch):
    """It is on layer 2, which many maps share. If it is there already, there is nothing to ask."""
    asked = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: asked.append(box.text()))
    view, rooms = window.view, window.view.top.rooms
    for number, questions in ((WATERY_PASS, 0), (ANTLION, 1)):
        view.open_map(number)
        window.paint_bar.tools[Tool.ROOM].trigger()
        names = [rooms.stamps.item(i).text().split("\n")[0] for i in range(rooms.stamps.count())]
        rooms.stamps.itemClicked.emit(rooms.stamps.item(names.index("Cave with water")))
        assert view.painter.room.name == "Cave with water"
        before, behind = tiles(window), tiles(window, layer=LAYER2)
        drag(window, (3, 3), (12, 12))
        assert len(asked) == questions
        # The question is answered with Cancel, and then nothing may change.
        assert (tiles(window) == before) == bool(questions)
        assert tiles(window, layer=LAYER2) == behind


def test_ready_made_things_stay_as_they_are(window):
    stamps = window.view.top.stamps
    assert stamps.stamps.item(0).text() == "Ready-made"
    stamps.stamps.itemClicked.emit(stamps.stamps.item(0))
    stamps.stamps.setCurrentRow(1)
    assert not stamps.rename.isEnabled() and stamps.rename.toolTip()
    assert not stamps.remove.isEnabled() and stamps.remove.toolTip()


def test_maps_without_rooms_say_so(window):
    window.view.open_map(OVERWORLD)
    window.paint_bar.tools[Tool.ROOM].trigger()
    drag(window, (5, 5))
    assert "no room" in window.statusBar().currentMessage()
    assert not window.undo.isEnabled()


# The right mouse button


def right_click(window, cell, mod=NONE, reason=QContextMenuEvent.Reason.Mouse):
    window.view.canvas.set_zoom(1)
    place = at(window, cell)
    event = QContextMenuEvent(reason, place, window.view.canvas.mapToGlobal(place), mod)
    QApplication.sendEvent(window.view.canvas.viewport(), event)


@pytest.fixture
def menus(window, monkeypatch):
    """Where a menu would have opened."""
    seen = []
    window.view.menu_wanted.disconnect()
    window.view.menu_wanted.connect(lambda x, y, place: seen.append((x, y)))
    return seen


@pytest.mark.parametrize("tool", list(Tool))
def test_a_right_click_takes_the_tile(window, menus, tool):
    painter, before = window.view.painter, tiles(window)
    window.paint_bar.tools[tool].trigger()
    right_click(window, (3, 4))
    assert painter.pattern == Pattern.single(before[4 * 32 + 3])
    # Tools that do not paint with a tile make place for the pencil.
    keeps = tool in (Tool.PENCIL, Tool.RECTANGLE, Tool.FILL)
    assert painter.tool is (tool if keeps else Tool.PENCIL)
    assert window.view.last_cell == (3, 4) and not menus
    assert tiles(window) == before and not window.undo.isEnabled()


def test_a_right_click_ends_a_stroke(window, menus):
    window.paint_bar.tools[Tool.PENCIL].trigger()
    window.view.painter.set_pattern(Pattern.single(9))
    drag(window, (3, 5), (6, 5), end=False)
    right_click(window, (2, 5))
    assert block(tiles(window), 3, 5, 4, 1) == [bytes([9] * 4)]
    assert window.undo.isEnabled() and not menus


def test_the_menu_still_opens(window, menus):
    pattern = window.view.painter.pattern
    right_click(window, (3, 4), CTRL)
    right_click(window, (4, 4), SHIFT)
    right_click(window, (5, 4), reason=QContextMenuEvent.Reason.Keyboard)
    assert menus == [(3, 4), (4, 4), (5, 4)] and window.view.painter.pattern == pattern
    for mode in (OBJECTS, EVENTS):
        window.modes.actions()[mode].setChecked(True)
        right_click(window, (3, 4))
        assert len(menus) == 4 + (mode == EVENTS)


# New rooms


def make_room(window, monkeypatch, choose):
    """Use the button, and choose in the real dialog."""

    def run(dialog):
        choose(dialog)
        return QDialog.DialogCode.Accepted if dialog.make.isEnabled() else 0

    monkeypatch.setattr(new_room_dialog.NewRoomDialog, "exec", run)
    window.view.new_room.click()


def test_the_button_finds_a_free_map(window, monkeypatch):
    view = window.view
    make_room(window, monkeypatch, lambda dialog: None)
    assert view.scene.map.number == FREE and view.scene.map.layer1
    make_room(window, monkeypatch, lambda dialog: dialog.side.setCurrentIndex(1))
    assert view.scene.map.number == FREE_HIGH
    # It begins with the side of the open map.
    sides = []
    make_room(window, monkeypatch, lambda dialog: sides.append(dialog.side.currentIndex()))
    assert sides == [1] and view.scene.map.number == FREE_HIGH + 1


def test_a_copy_can_keep_what_is_on_the_map(window, monkeypatch):
    view = window.view

    def choose(dialog):
        dialog.tabs.setCurrentWidget(dialog.copy)
        dialog.copy.list.select(300)
        dialog.copy.things.setChecked(True)
        assert not dialog.copy.things.isEnabled() and dialog.copy.things.toolTip()
        assert dialog.wanted.things is False
        dialog.copy.list.select(MIST)
        assert dialog.copy.things.isEnabled() and dialog.wanted.things is True

    make_room(window, monkeypatch, choose)
    room, source = view.scene.map, view.maps.get(MIST)
    assert room.number == FREE and len(room.objects) == len(source.objects) > 10
    window.undo.trigger()
    assert not window.session.changed_tables()


# Several things


def test_shift_keeps_the_tool_for_adding(window):
    objects_mode(window, EBLAN)
    add, count = window.object_bar.add[Chest], len(window.view.scene.map.objects)
    add.trigger()
    drag(window, (7, 9), mod=SHIFT)
    drag(window, (8, 9), mod=SHIFT)
    assert add.isChecked()
    drag(window, (7, 10))
    assert not add.isChecked() and len(window.view.scene.map.objects) == count + 3


def test_choosing_several_things(window):
    objects_mode(window, MIST)
    view = window.view
    drag(window, (27, 19), (30, 21))
    assert places(window) == [("Chest", 28, 20), ("Chest", 29, 20)]
    assert view.canvas._selection is None and view.canvas.selected_object is None
    assert view.bottom.details.isVisible()
    drag(window, (21, 8), mod=CTRL)
    assert len(places(window)) == 3
    drag(window, (28, 20), mod=CTRL)
    assert places(window) == [("Chest", 21, 8), ("Chest", 29, 20)]
    drag(window, (29, 20))
    assert places(window) == [("Chest", 29, 20)] and view.canvas.selected_object
    drag(window, (25, 22))
    assert places(window) == []
    key(window, Qt.Key.Key_A, CTRL)
    assert len(places(window)) == len(view.scene.map.objects)


def test_moving_several_things(window):
    objects_mode(window, MIST)
    before = window.view.scene.map
    drag(window, (21, 8))
    drag(window, (28, 20), mod=CTRL)
    drag(window, (21, 8), (22, 9), (23, 10))
    assert places(window) == [("Chest", 23, 10), ("Chest", 30, 22)]
    assert "move 2 chests" in window.undo.text()
    window.undo.trigger()
    assert window.view.scene.map == before and not window.undo.isEnabled()


def test_arrow_keys_move_things_in_one_step(window):
    objects_mode(window, MIST)
    before = window.view.maps.get(MIST)
    drag(window, (21, 8))
    for code in (Qt.Key.Key_Right, Qt.Key.Key_Right, Qt.Key.Key_Down):
        key(window, code)
    assert places(window) == [("Chest", 23, 9)]
    for code in (Qt.Key.Key_Left, Qt.Key.Key_Left, Qt.Key.Key_Up):
        key(window, code)
    assert window.view.maps.get(MIST) == before and not window.undo.isEnabled()
    for _ in range(40):
        key(window, Qt.Key.Key_Left)
    assert places(window) == [("Chest", 0, 8)]
    window.undo.trigger()
    assert window.view.maps.get(MIST) == before


def test_moved_things_leave_no_trail(window):
    """An arrow key moves a chest over other tiles. They look as before afterwards."""
    objects_mode(window, EBLAN)
    before = window.view.maps.get(EBLAN)
    chest = next(item for item in before.objects if isinstance(item, Chest))
    drag(window, (chest.x, chest.y))
    for _ in range(5):
        key(window, Qt.Key.Key_Left)
    after = window.view.maps.get(EBLAN)
    changed = [i for i in range(1024) if before.layer1[i] != after.layer1[i]]
    cells = {chest.y * 32 + chest.x, chest.y * 32 + chest.x - 5}
    assert set(changed) <= cells


def test_copying_and_deleting_several_things(window, monkeypatch):
    monkeypatch.setattr(object_tools.QMessageBox, "question", lambda *a: QMessageBox.Yes)
    objects_mode(window, MIST)
    view = window.view
    before = view.maps.get(MIST)
    npc = next(item for item in before.objects if isinstance(item, Npc) and item.x == 11)
    drag(window, (21, 8))
    drag(window, (npc.x, npc.y), mod=CTRL)
    key(window, Qt.Key.Key_C, CTRL)
    drag(window, (14, 18))
    key(window, Qt.Key.Key_V, CTRL)
    assert places(window) == [("Chest", 24, 18), ("Npc", 14, 20)]
    assert len(view.scene.map.objects) == len(before.objects) + 2
    key(window, Qt.Key.Key_Delete)
    left = view.maps.get(MIST)
    assert left.objects == before.objects and "delete 2 things" in window.undo.text()
    window.undo.trigger()
    window.undo.trigger()
    assert view.maps.get(MIST) == before and not window.undo.isEnabled()


def test_the_right_click_menu_names_the_group(window):
    objects_mode(window, MIST)
    drag(window, (27, 19), (30, 21))
    menu = QMenu()
    window.view.objects.fill_menu(menu, 28, 20)
    words = [action.text() for action in menu.actions()]
    assert any("2 chests" in word for word in words)


def test_leaving_objects_mode_forgets_the_group(window):
    objects_mode(window, MIST)
    key(window, Qt.Key.Key_A, CTRL)
    window.modes.actions()[TILES].setChecked(True)
    before = tiles(window)
    key(window, Qt.Key.Key_Delete)
    assert tiles(window) == before and not window.undo.isEnabled()
