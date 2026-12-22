"""Things on the map follow the mouse while it drags them."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from test_object_ui import KAIPO, SHARED, mouse, problems, things, tile, window  # noqa: F401

from ff4workshop.model.maps import Chest, Npc
from ff4workshop.ui import object_tools


def hold(window, *cells):  # noqa: F811
    """Press on the first cell and move over the others, without letting go."""
    canvas = window.view.canvas
    canvas.show_cell(*cells[0])
    at = canvas.cell_rect(*cells[0]).center().toPoint()
    QTest.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=at)
    for cell in cells[1:]:
        canvas.dragged.emit(*cell)


def let_go(window):  # noqa: F811
    window.view.canvas._pressed = None
    window.view.canvas.released.emit()


def look(window):  # noqa: F811
    return window.view.canvas.picture.image.copy()


def test_a_chest_follows_the_mouse(window):  # noqa: F811
    before, picture = window.view.scene.map, look(window)
    chest = things(window, Chest)[0]
    form, row = window.view.bottom.object_form, window.view.top.objects
    for place in ((12, 20), (13, 20), (13, 21)):
        hold(window, (chest.x, chest.y), place) if place == (12, 20) else (
            window.view.canvas.dragged.emit(*place)
        )
        shown = things(window, Chest)[0]
        assert (shown.x, shown.y) == place == window.view.canvas.selected_cell
        assert tile(window, *place) == 0x78 and tile(window, chest.x, chest.y) != 0x78
        assert (form.place_x.value(), form.place_y.value()) == place
        assert row.currentItem().text(1) == f"{place[0]}, {place[1]}"
        assert problems(window) == [] and look(window) != picture
        assert not window.session.changed_tables()
    assert tile(window, 12, 20) == before.layer1[20 * 32 + 12]
    assert tile(window, 13, 20) == before.layer1[20 * 32 + 13]
    let_go(window)
    assert (things(window, Chest)[0].x, things(window, Chest)[0].y) == (13, 21)
    window.undo.trigger()
    assert window.view.scene.map == before and look(window) == picture
    assert not window.session.changed_tables()


def test_a_character_follows_the_mouse(window):  # noqa: F811
    window.view.open_map(KAIPO)
    picture = look(window)
    npc = things(window, Npc)[0]
    hold(window, (npc.x, npc.y), (10, 20))
    sprite = next(s for s in window.view.scene.sprites if s.npc.index == npc.index)
    assert (sprite.npc.x, sprite.npc.y) == (10, 20) and look(window) != picture
    let_go(window)
    assert (things(window, Npc)[0].x, things(window, Npc)[0].y) == (10, 20)


@pytest.mark.parametrize("how", ["back", "escape", "mode"])
def test_nothing_changes_when_a_drag_ends_early(window, how):  # noqa: F811
    before, picture = window.view.scene.map, look(window)
    chest = things(window, Chest)[0]
    hold(window, (chest.x, chest.y), (12, 20))
    if how == "back":
        window.view.canvas.dragged.emit(chest.x, chest.y)
    elif how == "escape":
        window.object_bar._escape.trigger()
        window.view.canvas.dragged.emit(14, 20)
    else:
        window.modes.actions()[0].setChecked(True)
    let_go(window)
    assert window.view.scene.map == before and look(window) == picture
    assert not window.session.changed_tables()
    if how != "mode":
        assert window.view.canvas.selected_object == chest


def test_keys_during_a_drag(window):  # noqa: F811
    before = window.view.scene.map
    chest = things(window, Chest)[0]
    window.view.objects.add(Chest, 20, 20)
    hold(window, (chest.x, chest.y), (12, 20))
    window.undo.trigger()
    assert window.view.scene.map == before
    window.view.canvas.dragged.emit(14, 20)
    let_go(window)
    assert window.view.scene.map == before
    hold(window, (chest.x, chest.y), (12, 20))
    window.object_bar.delete.trigger()
    let_go(window)
    assert len(things(window, Chest)) == len([o for o in before.objects if type(o) is Chest]) - 1
    assert tile(window, 12, 20) == before.layer1[20 * 32 + 12] and problems(window) == []


def test_saying_no_to_a_shared_list_puts_it_back(window, monkeypatch):  # noqa: F811
    window.view.open_map(SHARED)
    npc = things(window, Npc)[0]
    npc = window.view.objects_at(npc.x, npc.y)[0]
    # Someone who is hidden at the start is only drawn while selected.
    window.view.show_object(npc)
    before, picture = window.view.scene.map, look(window)
    monkeypatch.setattr(object_tools, "ask_shared_characters", lambda *a: None)
    mouse(window, (npc.x, npc.y), (npc.x, npc.y + 2))
    assert window.view.scene.map == before and look(window) == picture
    assert window.view.canvas.selected_object == npc


def test_pressing_near_the_edge_does_not_scroll(window):  # noqa: F811
    canvas, chest = window.view.canvas, things(window, Chest)[0]
    canvas.set_zoom(6)
    canvas.horizontalScrollBar().setValue(chest.x * 96)
    canvas.verticalScrollBar().setValue(chest.y * 96)
    place = canvas.horizontalScrollBar().value(), canvas.verticalScrollBar().value()
    at = canvas.cell_rect(chest.x, chest.y).center().toPoint()
    QTest.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=at)
    assert canvas.selected_object == chest
    assert place == (canvas.horizontalScrollBar().value(), canvas.verticalScrollBar().value())
    let_go(window)
