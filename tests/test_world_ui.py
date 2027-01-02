"""World maps in the main window."""

import random

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from ff4workshop.model.maps import Chest, Door, EventTrigger, Npc
from ff4workshop.rom.address import to_offset
from ff4workshop.services.game_state import SIZE, GameState
from ff4workshop.services.painting import LAYER1, LAYER2, Pattern
from ff4workshop.services.world_rules import Vehicle, can_cross, vehicles
from ff4workshop.ui import tester as tester_module
from ff4workshop.ui.door_dialog import DoorDialog
from ff4workshop.ui.main_window import MainWindow
from ff4workshop.ui.map_picture import walking_image
from ff4workshop.ui.map_view import OBJECTS
from ff4workshop.ui.painter import Tool
from ff4workshop.ui.world_tileset_dialog import WorldTilesetDialog
from ff4workshop.ui.zoom_area import WORLD_ZOOMS

LEFT = Qt.MouseButton.LeftButton
OVERWORLD, UNDERGROUND, MOON, KAIPO, BARON = 512, 513, 514, 2, 36
WATER = 0x11


@pytest.fixture
def window(app, rom, tmp_path, monkeypatch):
    window = MainWindow()
    window.roms = []
    monkeypatch.setattr(tester_module, "launch", lambda *args: window.roms.append(args[2]))
    emulator = tmp_path / "emulator.exe"
    emulator.write_bytes(b"")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(emulator), ""))
    monkeypatch.setattr(QMessageBox, "exec", lambda box: pytest.fail(box.text()))
    errors = []
    monkeypatch.setattr("sys.excepthook", lambda *error: errors.append(error))
    copy = tmp_path / "game.sfc"
    copy.write_bytes(bytes(rom.data))
    window.show()
    assert window.open_path(copy, OVERWORLD)
    window.view.canvas.set_animated(False)
    yield window
    window.session = None
    window.close()
    assert not errors


def click(window, x, y):
    canvas = window.view.canvas
    canvas.show_cell(x, y)
    QTest.mouseClick(canvas.viewport(), LEFT, pos=canvas.cell_rect(x, y).center().toPoint())


def tiles(window, number=OVERWORLD) -> bytes:
    return window.view.editor.layers(number)[LAYER1]


def expected(scene, left, top, width, height) -> QImage:
    """The same part of the world, one dot at a time."""
    image = QImage(width * 16, height * 16, QImage.Format.Format_RGB32)
    for y in range(height * 16):
        for x in range(width * 16):
            tile = scene.map.layer1[scene.map.grid.cell(left + x // 16, top + y // 16)]
            colour = scene.colours[scene.tiles.behind[tile][y % 16][x % 16]]
            image.setPixel(x, y, 0xFF000000 | colour[0] << 16 | colour[1] << 8 | colour[2])
    return image


@pytest.mark.parametrize("number", [OVERWORLD, UNDERGROUND, MOON])
def test_the_visible_part_is_drawn_right(window, number):
    window.view.open_map(number)
    picture = window.view.canvas.picture
    width, height = picture.scene.map.grid
    for left, top in ((30, 20), (0, 0), (width - 6, height - 6)):
        image = QImage(96, 96, QImage.Format.Format_RGB32)
        painter = QPainter(image)
        picture.render(painter, QPoint(-left * 16, -top * 16), 1, QRect(0, 0, 96, 96))
        painter.end()
        assert image == expected(picture.scene, left, top, 6, 6)


def test_a_world_opens_at_an_entrance(window):
    canvas, x, y = window.view.canvas, *window.view.canvas.centre_cell()
    assert abs(x - 101) <= 1 and abs(y - 156) <= 1
    canvas.centre_on(60, 60)
    window.view.open_map(KAIPO)
    window.view.open_map(OVERWORLD)
    x, y = canvas.centre_cell()
    assert abs(x - 60) <= 1 and abs(y - 60) <= 1


def test_each_kind_of_map_keeps_its_zoom(window):
    canvas = window.view.canvas
    assert window.zoom.count() == 1 + len(WORLD_ZOOMS) and window.zoom.currentText() == "100%"
    canvas.set_zoom(0.25)
    assert window.zoom.currentText() == "25%"
    window.view.open_map(KAIPO)
    assert window.zoom.currentText() == "200%" and window.zoom.itemText(1) == "100%"
    window.view.open_map(MOON)
    assert canvas.zoom == 0.25 and window.zoom.currentText() == "25%"
    for zoom in WORLD_ZOOMS:
        canvas.set_zoom(zoom)
        assert not window.grab().isNull()


def test_painting_undo_and_the_picture(window):
    view, before = window.view, tiles(window)
    view.painter.set_tool(Tool.PENCIL)
    view.painter.set_pattern(Pattern(2, 1, ((None, bytes((WATER, 0x40))),)))
    click(window, 200, 220)
    after = tiles(window)
    at = 220 * 256 + 200
    assert after[at : at + 2] == bytes((WATER, 0x40))
    assert sum(a != b for a, b in zip(before, after, strict=True)) <= 2
    assert view.scene.map.layer1 == after
    window.undo.trigger()
    assert tiles(window) == before and view.scene.map.layer1 == before


def test_copying_between_a_room_and_a_world(window):
    view = window.view
    view.open_map(KAIPO)
    view.painter.both = True
    view.painter.select((4, 4, 3, 3))
    view.painter.copy()
    assert {layer for layer, _ in view.painter.clipboard.layers} == {LAYER1, LAYER2}
    room = view.editor.layers(KAIPO)[LAYER1]
    view.open_map(OVERWORLD)
    before = tiles(window)
    asked = []
    view.painter.ask_about_tiles = lambda: bool(asked.append(1)) or len(asked) > 1
    view.painter.paste_here(254, 254)
    assert tiles(window) == before
    view.painter.paste_here(254, 254)
    assert len(asked) == 2
    world = tiles(window)
    for row in range(3):
        assert world[(253 + row) * 256 + 253 :][:3] == room[(4 + row) * 32 + 4 :][:3]
    view.painter.select_all()
    assert view.painter.selection == (0, 0, 256, 256)
    view.painter.copy()
    assert len(view.painter.clipboard.layers[0][1]) == 256 * 256


def test_layer_2_is_off_for_worlds(window):
    layer2 = window.paint_bar.layers[LAYER2]
    toggle = next(a for a in window._field_only if a.text() == "Layer 2")
    for action in (layer2, toggle):
        assert not action.isEnabled() and "one layer" in action.toolTip()
    window.view.open_map(KAIPO)
    for action in (layer2, toggle):
        assert action.isEnabled() and "one layer" not in action.toolTip()


def test_walkable_follows_the_vehicle(window):
    view, form = window.view, window.view.bottom.world_form
    ways = [form.vehicle.itemData(i) for i in range(form.vehicle.count())]
    assert ways == list(vehicles(0))
    form.vehicle.setCurrentIndex(ways.index(Vehicle.HOVERCRAFT))
    form.vehicle.activated.emit(0)
    assert view.canvas.vehicle is Vehicle.HOVERCRAFT and "get out" in form.legend.text()
    image, scene = walking_image(view.scene, Vehicle.HOVERCRAFT), view.scene
    for cell in random.Random(1).sample(range(65536), 300):
        x, y = cell % 256, cell // 256
        crossing = can_cross(scene.flags[scene.map.layer1[cell]], Vehicle.HOVERCRAFT)
        colour = image.pixelColor(x, y)
        assert (colour.alpha() > 0 and colour.red() > colour.green()) != crossing
    # The underground has other vehicles, so the choice starts again.
    view.open_map(UNDERGROUND)
    assert view.canvas.vehicle is Vehicle.FOOT


def test_battles_of_an_area(window):
    form = window.view.bottom.world_form
    click(window, 100, 150)
    assert form.area.text().startswith("Columns 96 to 127, rows 128 to 159")
    form.show_areas.setChecked(True)
    assert len(window.view.canvas._areas) == 64
    assert window.view.canvas._chosen_area == (96, 128, 32, 32)
    form.rate.setValue(0)
    assert not form.group.isEnabled()
    window.undo.trigger()
    assert form.rate.value() == 7 and form.group.isEnabled()
    other = form.group.itemData(9)
    form.group.setCurrentIndex(9)
    form.group.activated.emit(9)
    assert form._battles.group(form.chosen_area) == other
    # The underground has areas in one corner only.
    window.view.open_map(UNDERGROUND)
    form.show_tile(200, 200)
    assert not form.rate.isEnabled() and "no battle areas" in form.area.text()


def test_tile_rules_and_looks(window):
    view = window.view
    click(window, 100, 170)
    form = view.bottom.world_tile_form
    tile = form.tile
    assert form.isVisible() and tile == view.scene.map.layer1[170 * 256 + 100]
    bit, box = next(iter(form.boxes[0].items()))
    before = box.isChecked()
    box.click()
    raw = view.scene.flags[tile].raw
    assert bool((raw[0] | raw[1] << 8) >> bit & 1) != before
    form.background.setCurrentIndex(5)
    form.background.activated.emit(5)
    assert view.editor.worlds.background(0, tile) == 5
    form.head.look.click()
    dialog = view.tilesets.dialog
    assert isinstance(dialog, WorldTilesetDialog)
    dialog.graphics.picked.emit((dialog.graphics.selected + 40) % 256)
    dialog.colours.activated.emit((dialog.colours.currentIndex() + 1) % 4)
    for _ in range(4):
        window.undo.trigger()
    assert not window.session.changed_tables()
    # That window cannot show a room.
    view.open_map(KAIPO)
    assert view.tilesets.dialog is None


def test_chests_and_characters_say_why_not(window):
    window.modes.actions()[OBJECTS].setChecked(True)
    adding = window.object_bar.add
    for kind in (Chest, Npc):
        assert not adding[kind].isEnabled() and "world map" in adding[kind].toolTip()
    for kind in (Door, EventTrigger):
        assert adding[kind].isEnabled()


def test_a_new_town_entrance(window, monkeypatch):
    view = window.view
    window.modes.actions()[OBJECTS].setChecked(True)

    def choose(dialog):
        assert not dialog.list._items.keys() & {OVERWORLD, UNDERGROUND, MOON}
        dialog.list.select(KAIPO)
        dialog._clicked(15, 30)
        return DoorDialog.DialogCode.Accepted

    monkeypatch.setattr(DoorDialog, "exec", choose)
    view.objects.add(Door, 95, 165)
    door = view.canvas.selected_object
    assert (door.x, door.y, door.to_map, door.to_x, door.to_y) == (95, 165, KAIPO, 15, 30)
    tile = view.scene.map.layer1[165 * 256 + 95]
    assert view.scene.flags[tile].raw != view.scene.flags[WATER].raw
    form = view.bottom.object_form
    assert form.place_x.maximum() == 255
    form.place_x.setValue(97)
    assert view.canvas.selected_object.x == 97
    # The town has another entrance, and only the larger ROM can tell which one was used.
    assert "not back here" in form.problem.text() and not form.door.way_out.text()
    window.session.set_expanded(True)
    view.objects.move(98, 165)
    assert not form.problem.text() and "comes out here again" in form.door.way_out.text()


def test_dragging_an_entrance(window):
    view = window.view
    window.modes.actions()[OBJECTS].setChecked(True)
    door = next(o for o in view.scene.map.objects if isinstance(o, Door) and o.to_map == KAIPO)
    canvas, target = view.canvas, view.canvas.viewport()
    canvas.centre_on(door.x, door.y)
    at = lambda dx: canvas.cell_rect(door.x + dx, door.y).center().toPoint()  # noqa: E731
    QTest.mousePress(target, LEFT, pos=at(0))
    for step in (1, 2, 3):
        QTest.mouseMove(target, at(step))
        QApplication.processEvents()
        assert canvas.selected_object.x == door.x + step
    QTest.mouseRelease(target, LEFT, pos=at(3))
    assert any((o.x, o.y) == (door.x + 3, door.y) for o in view.scene.map.objects)
    assert window.statusBar().currentMessage() == "The way out moved along: Kaipo"
    assert not view.bottom.object_form.door.way_out.text()
    window.undo.trigger()
    assert not window.session.changed_tables()


@pytest.mark.parametrize("number", [OVERWORLD, UNDERGROUND, MOON])
def test_starting_with_a_vehicle(window, number):
    view = window.view
    view.open_map(number)
    view.last_cell = (30, 40)
    menu = window.tests.map_menu(30, 40)
    ways = next(a.menu() for a in menu.actions() if a.menu() and a.text() == "Test here with")
    assert len(ways.actions()) == len(vehicles(number - OVERWORLD)) - 1
    menu.actions()[0].trigger()
    for action in ways.actions():
        action.trigger()
    assert len(window.roms) == 1 + len(ways.actions())
    for data in window.roms:
        state = GameState(window.session, bytes(data[to_offset(0x3F9000) :][:SIZE]))
        assert state.map == number and state.position == (30, 40)


def test_every_object_of_every_world_can_be_shown(window):
    window.modes.actions()[OBJECTS].setChecked(True)
    for number in (OVERWORLD, UNDERGROUND, MOON):
        window.view.open_map(number)
        for item in window.view.scene.map.objects:
            window.view.show_object(item)
            assert window.view.bottom.object_form.isVisible()
