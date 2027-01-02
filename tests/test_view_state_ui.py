"""The map view after undo, after opening other maps, and with map numbers without a map."""

from itertools import combinations

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_ui import window  # noqa: F401

from ff4workshop.model.maps import FIRST_WORLD_MAP, Chest, Door, EventTrigger, Npc
from ff4workshop.services.painting import LAYER1, LAYER2, Pattern
from ff4workshop.services.world_rules import Vehicle
from ff4workshop.ui import event_tools, map_opening, map_view, room, shared_question
from ff4workshop.ui.main_window import MainWindow
from ff4workshop.ui.map_list import MapList
from ff4workshop.ui.map_picture import walking_image
from ff4workshop.ui.map_view import EVENTS, OBJECTS, TILES
from ff4workshop.ui.new_room_dialog import Wanted
from ff4workshop.ui.painter import Tool
from ff4workshop.ui.shared_question import SEPARATE

UNUSED, ONE_LAYER = 27, 176
LEFT = Qt.MouseButton.LeftButton


@pytest.fixture
def view(window, monkeypatch):  # noqa: F811
    errors = []
    monkeypatch.setattr("sys.excepthook", lambda *error: errors.append(error))
    monkeypatch.setattr(MainWindow, "_may_close", lambda _: True)
    window.view.window_ = window
    window.view.said = []
    monkeypatch.setattr(window.view, "_failed", window.view.said.append)
    yield window.view
    assert not errors


def mode(view, which: int) -> None:
    view.window_.modes.actions()[which].trigger()


def undo(view) -> None:
    view.window_.undo.trigger()


def with_neighbour(view):
    """A map with an event tile that shares its script and has a door behind it in the list."""
    for number in view.maps.numbers:
        if not view.maps.is_used(number):
            continue
        found = [o for o in view.maps.get(number).objects if not isinstance(o, Npc)]
        for one, two in zip(found, found[1:], strict=False):
            if isinstance(one, EventTrigger) and isinstance(two, Door):
                return number, one
    raise AssertionError("There is no such map")


def test_a_deleted_event_does_not_stay_open(view):
    number, tile = with_neighbour(view)
    view.open_map(number)
    mode(view, OBJECTS)
    view.show_object(tile)
    view.window_.object_bar.delete.trigger()
    undo(view)
    mode(view, EVENTS)
    view.show_object(tile)
    assert view.scripts.source == tile
    view.window_.redo.trigger()
    assert view.scripts.script is None and view.canvas.selected_object is None
    undo(view)
    assert view.scripts.script is None


@pytest.mark.parametrize("kind", [Npc, EventTrigger])
def test_undo_of_change_only_this_one(view, monkeypatch, kind):
    """The drawer goes back to what the character or tile runs now, and edits reach that."""
    monkeypatch.setattr(event_tools, "ask_shared_choices", lambda *_, **__: SEPARATE)
    number, item = next(
        (n, s.source) for n in view.maps.numbers if view.maps.is_used(n)
        for s in view.events.on_map(view.maps.get(n))
        if isinstance(s.source, kind) and view.scripts.editor.sharers(n, s.source)
    )  # fmt: skip
    view.open_map(number)
    mode(view, EVENTS)
    view.show_object(item)
    view.scripts.choose(0, ())
    before = view.scripts.event
    view.scripts.set_event(5)
    assert view.scripts.source != item and view.scripts.event == 5
    undo(view)
    assert view.scripts.source == item == view.canvas.selected_object
    assert view.scripts.event == before
    view.scripts.set_event(7)
    assert view.events.script_of(view.scripts.source).clauses[0].event == 7
    assert view.scripts.source in view.scene.map.objects


def test_a_change_of_looks_keeps_the_script_right(view, monkeypatch):
    """Undo can draw the whole map again."""
    mode(view, EVENTS)
    item = next(s.source for s in view.events.on_map(view.scene.map))
    view.show_object(item)
    tileset = view.scene.map.graphics
    view.editor.set_tile_flag(tileset, 3, 3, True, view.scene.map.number)
    view.reload()
    assert view.scripts.source == item == view.canvas.selected_object


def test_nothing_is_pasted_on_an_unused_number(view, monkeypatch):
    monkeypatch.setattr(shared_question, "ask_shared", lambda *_: pytest.fail("Asked"))
    bar, painter = view.window_.paint_bar, view.painter
    painter.press(3, 3)
    painter.drag(9, 9)
    painter.release()
    bar.copy.trigger()
    for layer in (LAYER1, LAYER2):
        view.open_map(2)
        assert bar.paste.isEnabled() and bar.select_all.isEnabled()
        painter.set_layer(layer)
        view.open_map(UNUSED)
        assert not bar.paste.isEnabled() and "empty" in bar.paste.toolTip()
        assert not bar.select_all.isEnabled()
        painter.select_all()
        painter.paste()
        assert painter.selection is None and not view.maps.session.edits()


def test_a_map_with_one_layer(view, monkeypatch):
    """Everything goes to layer 1, and the button for layer 2 says why."""
    monkeypatch.setattr(map_view.SharedLayouts, "may_paint", lambda *_: (True, False))
    bar, painter = view.window_.paint_bar, view.painter
    bar.layers[LAYER2].trigger()
    view.open_map(ONE_LAYER)
    assert painter.active == LAYER1 and not bar.layers[LAYER2].isEnabled()
    assert bar.layers[LAYER2].toolTip() == "This map has no layer 2"
    painter.press(4, 4)
    painter.drag(7, 7)
    painter.release()
    bar.copy.trigger()
    assert (painter.clipboard.width, painter.clipboard.height) == (4, 4)
    view.open_map(2)
    assert painter.active == LAYER2 and bar.layers[LAYER2].isEnabled()


def test_a_character_cannot_go_on_a_world_map(view, monkeypatch):
    monkeypatch.setattr(view.objects, "_ask_about_list", lambda: pytest.fail("Asked"))
    mode(view, OBJECTS)
    view.objects.clipboard = ((view.maps.characters(2)[0],), 2)
    view.open_map(FIRST_WORLD_MAP)
    view.last_cell = (100, 100)
    view.window_.object_bar.paste.trigger()
    assert view.said == ["The game cannot have a character on a world map"]


def test_the_menu_ends_a_stroke(view, monkeypatch):
    monkeypatch.setattr(map_view.SharedLayouts, "may_paint", lambda *_: (True, False))
    canvas = view.canvas
    view.painter.set_pattern(Pattern.single(5))
    canvas.show_cell(5, 5)

    def at(x, y) -> QPoint:
        size = canvas.cell_size
        return canvas.origin() + QPoint(x * size + size // 2, y * size + size // 2)

    before = view.maps.get(0).layer1
    QTest.mousePress(canvas.viewport(), LEFT, pos=at(5, 5))
    view.painter.drag(8, 5)
    event = QContextMenuEvent(
        QContextMenuEvent.Reason.Mouse, at(8, 5), QPoint(), Qt.KeyboardModifier.ControlModifier
    )
    monkeypatch.setattr(view.window_.tests, "_menu", lambda *_: None, raising=False)
    canvas.menu_wanted.disconnect()
    canvas.menu_wanted.connect(view._menu_wanted)
    view.menu_wanted.disconnect()
    QApplication.sendEvent(canvas.viewport(), event)
    after = view.maps.get(0).layer1
    assert after == view.scene.map.layer1 != before
    assert view.window_.undo.isEnabled()
    # The button is let go later, and nothing more happens.
    QTest.mouseRelease(canvas.viewport(), LEFT, pos=at(8, 5))
    assert view.maps.get(0).layer1 == after


def test_the_tile_window_follows_the_map(view):
    view.open_map(2)
    view.tilesets.open(5)
    view.open_map(7)
    dialog, session = view.tilesets.dialog, view.maps.session
    assert dialog._scene is view.scene
    before = session.entries("mapTilesets")
    dialog.graphics.picked.emit(dialog.graphics.selected + 1)
    after = session.entries("mapTilesets")
    changed = [i for i in range(16) if before[i] != after[i]]
    assert changed == [view.scene.map.graphics]
    view.open_map(UNUSED)
    view.open_map(FIRST_WORLD_MAP)
    assert view.tilesets.dialog is None
    view.tilesets.open(5)
    view.open_map(FIRST_WORLD_MAP + 1)
    assert view.tilesets.dialog._scene.map.world == 1


def test_a_brush_only_shows_in_tiles_mode(view):
    view.painter.press(4, 4)
    view.painter.drag(6, 6)
    view.painter.release()
    area = view.canvas._selection
    mode(view, OBJECTS)
    view.editor.set_tile_flag(view.scene.map.graphics, 3, 3, True, view.scene.map.number)
    view.reload()
    assert view.canvas._selection is None
    mode(view, TILES)
    assert view.canvas._selection == area
    view.painter.set_tool(Tool.PENCIL)
    mode(view, OBJECTS)
    view.open_map(8)
    assert not view.canvas._show_brush
    mode(view, TILES)
    assert view.canvas._show_brush


def rows(tree) -> list:
    """Every name with its group, and whether it is grey."""
    found = []
    for i in range(tree.topLevelItemCount()):
        top = tree.topLevelItem(i)
        for row in [top.child(k) for k in range(top.childCount())] or [top]:
            found.append((top.text(0), row.text(0), row.foreground(0).style()))
    return found


def test_the_map_list_after_undo_from_another_map(view, monkeypatch):
    monkeypatch.setattr(map_opening, "choose_room", lambda *_: Wanted(27, 2))
    fresh = MapList()

    def check():
        fresh.load(view.maps)
        assert rows(view.list.tree) == rows(fresh.tree)
        assert view.list.tree.currentItem() is view.list._items[view.scene.map.number]

    view.open_map(UNUSED)
    view.make_room_here()
    check()
    for step in (view.window_.undo, view.window_.redo):
        view.open_map(5)
        step.trigger()
        assert view.scene.map.number == UNUSED
        check()
    view.open_map(34)
    view.bottom.map_form._set("title", 40)
    check()
    view.open_map(5)
    undo(view)
    check()


def test_hidden_layers_stay_hidden(view):
    first, second = view.window_.layer_toggles
    first.setChecked(False)
    view.open_map(UNUSED)
    second.setChecked(False)
    view.open_map(3)
    picture = view.canvas.picture
    assert not picture.show_layer1 and not picture.show_layer2 and picture.show_characters
    first.setChecked(True)
    view.open_map(FIRST_WORLD_MAP)
    view.open_map(3)
    assert view.canvas.picture.show_layer1 and not view.canvas.picture.show_layer2


def test_rooms_are_walked_through_on_foot(view):
    view.canvas.set_walking(True)
    view.open_map(FIRST_WORLD_MAP)
    view.canvas.set_vehicle(Vehicle.HOVERCRAFT)
    view.canvas.grab()
    assert view.canvas._walking == walking_image(view.scene, Vehicle.HOVERCRAFT)
    view.open_map(3)
    view.canvas.grab()
    assert view.canvas._walking == walking_image(view.scene, Vehicle.FOOT)


def test_expanding_the_rom_removes_the_mark(view, monkeypatch):
    view.open_map(FIRST_WORLD_MAP)
    mode(view, OBJECTS)
    door = next(o for o in view.scene.map.objects if isinstance(o, Door) and o.to_map == 111)
    view.objects.clipboard = ((door,), FIRST_WORLD_MAP)
    view.last_cell = (door.x + 20, door.y + 5)
    view.objects.paste()
    assert view.canvas._problems
    monkeypatch.setattr(room.RoomDialog, "exec", lambda dialog: dialog.expanded.click())
    view.window_.space.click()
    assert view.maps.session.expanded and not view.canvas._problems
    undo(view)
    assert view.canvas._problems


def test_the_tile_outside_needs_one_tile(view):
    form = view.bottom.map_form
    view.painter.set_pattern(Pattern(2, 1, ((None, b"\5\6"),)))
    assert not form.fill.isEnabled() and "single tile" in form.fill.toolTip()
    view.painter.set_pattern(Pattern.single(33))
    assert form.fill.isEnabled()
    form.fill.click()
    assert view.scene.map.fill_tile == 33


def test_a_chest_is_refused_the_same_way(view):
    mode(view, OBJECTS)
    number, chest = next(
        (n, o) for n in range(256) if view.maps.is_used(n)
        for o in view.maps.get(n).objects if isinstance(o, Chest)
    )  # fmt: skip
    view.objects.clipboard = ((chest,), number)
    view.open_map(FIRST_WORLD_MAP)
    view.last_cell = (100, 100)
    view.objects.paste()
    assert view.said == ["The game cannot have a chest on a world map"]


def test_a_pasted_chest_tells_about_another_guard(view, monkeypatch):
    """Guards have other numbers underground, so the same chest means another battle there."""
    monkeypatch.setattr(shared_question, "ask_shared", lambda *_: SEPARATE)
    chests = {
        number: next(
            (c for c in view.maps.get(number).objects
             if isinstance(c, Chest) and c.battle is not None), None
        )
        for number in range(256) if view.maps.is_used(number)
    }  # fmt: skip
    number, chest = next((n, c) for n, c in chests.items() if c)
    hints = []
    view.objects.hint.connect(hints.append)
    view.open_map(number)
    mode(view, OBJECTS)
    view.show_object(chest)
    view.objects.copy()
    for other, told in ((number, False), (300, True)):
        view.open_map(other)
        view.last_cell = (10, 10)
        view.objects.paste()
        pasted = view.objects.selected
        assert isinstance(pasted, Chest) and (pasted.x, pasted.y) == (10, 10)
        assert (pasted.battle != chest.battle) == told
        told_now = [hint for hint in hints if "is guarded by" in hint]
        assert len(told_now) == told
    labels = view.maps.labels
    assert all(labels.battle(c.battle) in told_now[0] for c in (pasted, chest))


def test_twins_are_asked_about(view, monkeypatch):
    """Changing a character that is on the map several times asks first, and says where."""
    asked = []
    monkeypatch.setattr(
        event_tools, "ask_shared_choices", lambda _, what, others: asked.append(others)
    )
    number, npc = next(
        (n, one) for n in range(256) if view.maps.is_used(n)
        for one, two in combinations(view.maps.characters(n), 2) if one.number == two.number
        and view.events.script_of(one).clauses
        and not [u for u in view.scripts.editor.sharers(n, one) if u.place[0] != n]
    )  # fmt: skip
    view.open_map(number)
    mode(view, EVENTS)
    view.show_object(npc)
    view.scripts.choose(0, ())
    assert "is also here" in view.event_panel.clause.uses.text()
    before = view.scripts.event
    view.scripts.set_event(5)
    assert len(asked) == 1 and all(use.place[0] == number for use in asked[0])
    assert view.scripts.event == before, "nothing changes until the user has answered"


def test_the_list_has_no_maps_that_nothing_can_be_done_with(app, rom, tmp_path, monkeypatch):
    monkeypatch.setenv("FF4WORKSHOP_SETTINGS", str(tmp_path / "settings"))
    copy = tmp_path / "game.sfc"
    copy.write_bytes(bytes(rom.data))
    main = MainWindow()
    main.state.set_value("map", 254)  # It was open last time, before it was hidden.
    try:
        assert main.open_path(copy)
        assert main.view.scene.map.number == 0
        listed, maps = set(main.view.list._items), main.view.maps
        assert set(maps.numbers) - listed == set(range(251, 256))
        assert not any(map(maps.is_used, range(251, 256)))
        assert 250 in listed and not maps.is_used(250)  # Empty, but it can be a room.
        main.view.open_map(254)  # Nothing may break if something else opens it.
        main.view.reload()
        assert main.view.list.tree.currentItem() is None
    finally:
        main.session = None
        main.close()
