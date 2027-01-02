"""Tiles mode, driven with real mouse and key events."""

import os
import random

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

from ff4workshop.services.export import space_report
from ff4workshop.services.painting import LAYER1, LAYER2, Pattern
from ff4workshop.ui import export_question, shared_question
from ff4workshop.ui.main_window import MainWindow
from ff4workshop.ui.map_picture import MapPicture
from ff4workshop.ui.painter import Tool
from ff4workshop.ui.shared_question import EVERYWHERE, SEPARATE

LEFT = Qt.MouseButton.LeftButton
OWN = 2
"""A map whose layer 1 is its own and whose layer 2 is shared."""


@pytest.fixture
def window(app, rom, tmp_path, monkeypatch):
    copy = tmp_path / "game.sfc"
    copy.write_bytes(bytes(rom.data))
    window = MainWindow()
    window.show()
    assert window.open_path(copy, OWN)
    window.view.canvas.set_animated(False)
    monkeypatch.setattr(
        shared_question, "ask_shared", lambda *args: pytest.fail("Asked about sharing")
    )
    yield window
    window.session = None
    window.close()


def point(window, x, y) -> QPoint:
    canvas = window.view.canvas
    canvas.show_cell(min(x, 31), min(y, 31))
    size = 16 * canvas.zoom
    return canvas.origin() + QPoint(x * size + size // 2, y * size + size // 2)


def drag(window, *cells, key=Qt.KeyboardModifier.NoModifier):
    target = window.view.canvas.viewport()
    window.view.canvas.set_zoom(1)
    QTest.mousePress(target, LEFT, key, point(window, *cells[0]))
    for cell in cells[1:]:
        QTest.mouseMove(target, point(window, *cell))
        QApplication.processEvents()
    QTest.mouseRelease(target, LEFT, key, point(window, *cells[-1]))


def layer(window, number=OWN, which=LAYER1) -> bytes:
    """What the project holds, not what the window shows."""
    return window.view.editor.layers(number)[which]


def assert_shown(window) -> None:
    """The picture on screen is the same as drawing the project from the start."""
    view = window.view
    assert view.scene.map == view.maps.get(view.scene.map.number)
    assert view.canvas.picture.image == MapPicture(view.scene).draw()


def test_a_stroke_is_one_undo_step(window):
    before = layer(window)
    window.view.painter.set_pattern(Pattern.single(5))
    assert window.view.painter.tool is Tool.PENCIL
    drag(window, (2, 2), (8, 2), (8, 6))
    after = layer(window)
    painted = {c for c in range(1024) if after[c] == 5 and before[c] != 5}
    assert painted <= {*range(66, 73), *(y * 32 + 8 for y in range(2, 7))}
    assert all(after[c] == 5 for c in (66, 69, 72, 6 * 32 + 8))
    assert window.isWindowModified()
    assert "paint tiles" in window.undo.text()
    assert_shown(window)
    window.undo.trigger()
    assert layer(window) == before and not window.undo.isEnabled()
    assert_shown(window)
    window.redo.trigger()
    assert layer(window) == after
    assert_shown(window)


def test_rectangles_and_leaving_the_map(window):
    window.view.painter.set_pattern(Pattern.single(6))
    window.view.painter.set_tool(Tool.RECTANGLE)
    drag(window, (28, 28), (20, 20), (33, 34))
    after = layer(window)
    assert all(after[y * 32 + x] == 6 for y in range(28, 32) for x in range(28, 32))
    assert_shown(window)


def test_the_rectangle_follows_the_mouse(window):
    before = layer(window)
    window.view.painter.set_pattern(Pattern.single(6))
    window.view.painter.set_tool(Tool.RECTANGLE)
    drag(window, (4, 4), (12, 12), (5, 5))
    after = layer(window)
    changed = {c for c in range(1024) if after[c] != before[c]}
    assert changed <= {4 * 32 + 4, 4 * 32 + 5, 5 * 32 + 4, 5 * 32 + 5}


def test_escape_takes_back_an_unfinished_stroke(window):
    before = layer(window)
    painter = window.view.painter
    painter.set_pattern(Pattern.single(7))
    painter.press(3, 3)
    painter.drag(9, 9)
    assert window.view.scene.map.layer1 != before
    painter.escape()
    assert window.view.scene.map.layer1 == before == layer(window)
    painter.release()
    assert not window.undo.isEnabled()


def key(window, *args):
    """Press a key as the user would, through the window's shortcuts."""
    window.activateWindow()
    QTest.keyClick(window, *args)
    QApplication.processEvents()


def assert_pasted(before: bytes, after: bytes, source, target, size) -> None:
    (sx, sy), (tx, ty), (width, height) = source, target, size
    expected = bytearray(before)
    for row in range(height):
        start = (sy + row) * 32 + sx
        at = (ty + row) * 32 + tx
        expected[at : at + width] = before[start : start + width]
    assert after == expected


def test_copied_tiles_follow_the_mouse_until_a_click(window):
    painter, control = window.view.painter, Qt.KeyboardModifier.ControlModifier
    drag(window, (7, 9), (10, 12))
    assert painter.selection == (7, 9, 4, 4)
    before = layer(window)
    key(window, Qt.Key.Key_C, control)
    assert "Copied 4 by 4" in window.statusBar().currentMessage()
    assert painter.placing and window.view.canvas._brush is not None
    drag(window, (20, 20))
    assert painter.selection == (20, 20, 4, 4) and not painter.placing
    assert painter.tool is Tool.SELECT
    once = layer(window)
    assert_pasted(before, once, (7, 9), (20, 20), (4, 4))
    assert_shown(window)
    # Ctrl+V takes them up again. Near the edge they stay whole.
    window.paint_bar.paste.trigger()
    assert painter.placing and layer(window) == once
    drag(window, (31, 2))
    assert painter.selection == (28, 2, 4, 4)
    assert layer(window) != once
    window.undo.trigger()
    assert layer(window) == once
    window.undo.trigger()
    assert layer(window) == before
    assert_shown(window)


def test_dragging_after_a_copy_selects_a_new_area(window):
    painter = window.view.painter
    drag(window, (7, 9), (10, 12))
    window.paint_bar.copy.trigger()
    drag(window, (2, 2), (3, 6))
    assert painter.selection == (2, 2, 2, 5)
    drag(window, (12, 12))
    assert painter.selection == (12, 12, 1, 1)
    # Pasting into a single tile starts there, and shows what was filled.
    window.paint_bar.paste.trigger()
    assert painter.selection == (12, 12, 4, 4)


def test_pasting_on_another_map(window):
    painter, other = window.view.painter, 1
    drag(window, (7, 9), (10, 12))
    copied = painter.selected_pattern().layers[0][1]
    window.paint_bar.copy.trigger()
    window.view.open_map(other)
    assert painter.selection is None
    # The tiles still follow the mouse here.
    drag(window, (3, 3))
    tiles = layer(window, other)
    assert b"".join(tiles[y * 32 + 3 : y * 32 + 7] for y in range(3, 7)) == copied


def test_pasting_both_layers_asks_about_the_shared_one(window, monkeypatch):
    monkeypatch.setattr(shared_question, "ask_shared", lambda *args: None)
    drag(window, (7, 9), (10, 12))
    window.paint_bar.both.setChecked(True)
    window.paint_bar.copy.trigger()
    before = window.view.editor.layers(OWN)
    drag(window, (20, 20))
    assert window.view.editor.layers(OWN) == before
    monkeypatch.setattr(shared_question, "ask_shared", lambda *args: SEPARATE)
    window.paint_bar.paste.trigger()
    drag(window, (20, 20))
    assert_pasted(before[LAYER1], layer(window), (7, 9), (20, 20), (4, 4))
    assert_pasted(before[LAYER2], layer(window, which=LAYER2), (7, 9), (20, 20), (4, 4))
    assert_shown(window)


def test_pasting_with_the_pencil(window):
    painter = window.view.painter
    drag(window, (7, 9), (10, 12))
    before = layer(window)
    window.paint_bar.copy.trigger()
    painter.set_tool(Tool.PENCIL)
    window.paint_bar.paste.trigger()
    assert layer(window) == before
    drag(window, (20, 20))
    assert_pasted(before, layer(window), (7, 9), (20, 20), (4, 4))


@pytest.mark.parametrize("way", ("button", "ctrl+d", "escape", "outside"))
def test_deselecting(window, way):
    painter, bar = window.view.painter, window.paint_bar
    assert not bar.deselect.isEnabled()
    drag(window, (7, 9), (10, 12))
    bar.copy.trigger()
    assert bar.deselect.isEnabled()
    if way == "button":
        bar.widgetForAction(bar.deselect).click()
    elif way == "ctrl+d":
        key(window, Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier)
    elif way == "escape":
        key(window, Qt.Key.Key_Escape)
    else:
        canvas = window.view.canvas
        canvas.set_zoom(1)
        QTest.mouseClick(canvas.viewport(), LEFT, pos=canvas.origin() - QPoint(5, 5))
    assert painter.selection is None and window.view.canvas._selection is None
    assert not bar.deselect.isEnabled() and not bar.copy.isEnabled()
    # The next click selects one tile again.
    drag(window, (5, 5))
    assert painter.selection == (5, 5, 1, 1)


def test_picking_and_filling(window):
    painter = window.view.painter
    painter.set_tool(Tool.PICK)
    drag(window, (8, 10))
    tile = layer(window)[10 * 32 + 8]
    assert painter.pattern.tile == tile == window.view.top.palette_view.selected
    assert painter.tool is Tool.PENCIL
    painter.set_tool(Tool.FILL)
    painter.set_pattern(Pattern.single((tile + 1) % 128))
    drag(window, (8, 10))
    assert layer(window)[10 * 32 + 8] == (tile + 1) % 128
    assert_shown(window)


@pytest.mark.parametrize("answer", (SEPARATE, EVERYWHERE, None))
def test_painting_on_a_shared_layer_asks_once(window, monkeypatch, answer):
    view = window.view
    asked = []
    monkeypatch.setattr(shared_question, "ask_shared", lambda *args: asked.append(args) or answer)
    uses = view.editor.uses(OWN, LAYER2)
    assert len(uses) > 1
    other = next(use for use in uses if use.map != OWN)
    before = layer(window, which=LAYER2)
    wanted = (before[0] + 1) % 128
    view.painter.set_layer(LAYER2)
    view.painter.set_pattern(Pattern.single(wanted))
    drag(window, (0, 0))
    assert len(asked) == 1
    assert layer(window, which=LAYER2)[0] == (before[0] if answer is None else wanted)
    theirs = layer(window, other.map, other.layer)
    assert theirs[0] == (wanted if answer == EVERYWHERE else before[0])
    if answer:
        drag(window, (1, 0))
        assert len(asked) == 1
    assert_shown(window)


def test_painting_shows_a_hidden_layer(window):
    window.layer_toggles[0].setChecked(False)
    window.view.painter.set_pattern(Pattern.single(3))
    drag(window, (3, 3))
    assert window.layer_toggles[0].isChecked()


def test_the_room_left_is_shown(window):
    free = space_report(window.session)[0].free
    assert f"{free:,} bytes" in window.space.text()
    rng = random.Random(2)
    tiles = bytes(rng.randrange(128) for _ in range(1024))
    window.view.edit(lambda: window.view.editor.set_layers(OWN, {LAYER1: tiles}))
    free = space_report(window.session)[0].free
    assert free < 0 and window.space.text() == f"Map layouts: {-free:,} bytes too many"
    window.undo.trigger()
    assert "Free space for maps" in window.space.text()


def test_undo_opens_the_changed_map(window):
    window.view.painter.set_pattern(Pattern.single(9))
    drag(window, (3, 3))
    window.view.open_map(13)
    window.undo.trigger()
    assert window.view.scene.map.number == OWN


def test_map_properties(window):
    view = window.view
    form = view.bottom.map_form
    old = view.scene.map
    combo = form.combos["palette"]
    combo.setCurrentIndex((old.palette + 1) % combo.count())
    combo.activated.emit(combo.currentIndex())
    assert view.scene.map.palette == combo.currentIndex() != old.palette
    form.checks[0].click()
    assert view.maps.get(OWN).title_hidden != old.title_hidden
    form.motion.activated.emit(4)
    assert view.maps.get(OWN).layer2_motion == 0x40
    view.painter.set_pattern(Pattern.single(33))
    form.fill.click()
    assert view.maps.get(OWN).fill_tile == 33 and form.fill.text() == "Tile 33"
    for _ in range(4):
        window.undo.trigger()
    assert view.scene.map == old and not window.session.is_dirty


def test_changing_a_tile_updates_the_map(window):
    view = window.view
    view.painter.set_tool(Tool.SELECT)
    drag(window, (8, 10))
    form = view.bottom.tile_form
    assert form.isVisible()
    tile, upper = form.tile, view.scene.flags[form.tile].upper
    form.boxes[0].click()
    assert view.scene.flags[tile].upper != upper
    form.head.look.click()
    dialog = view.tilesets.dialog
    dialog.corners.picked.emit(3)
    before = view.canvas.picture.image.copy()
    dialog.graphics.picked.emit((dialog.graphics.selected + 40) % 288)
    assert view.canvas.picture.image != before
    assert view.painter.selection == (8, 10, 1, 1)
    assert_shown(window)
    window.undo.trigger()
    window.undo.trigger()
    assert not window.session.is_dirty


def test_stamps(window, monkeypatch):
    view = window.view
    stamps = view.top.stamps
    assert not stamps.save.isEnabled() and stamps.save.toolTip()
    view.painter.set_tool(Tool.SELECT)
    drag(window, (4, 4), (6, 5))
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kw: ("Corner", True))
    ready = stamps.stamps.count()
    stamps.save.click()
    # Below a heading of its own.
    assert stamps.stamps.count() == ready + 2
    stamps.stamps.itemClicked.emit(stamps.stamps.item(1))
    assert (view.painter.pattern.width, view.painter.pattern.height) == (3, 2)
    stamps.stamps.setCurrentRow(1)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Yes)
    stamps.remove.click()
    assert stamps.stamps.count() == ready


def test_lost_triggers_are_marked_and_stop_the_export(window, monkeypatch):
    view = window.view
    trigger = next(i for i, flag in enumerate(view.scene.flags) if flag.trigger)
    view.painter.set_pattern(Pattern.single(trigger))
    used = {(item.x, item.y) for item in view.scene.map.objects}
    assert (1, 30) not in used
    drag(window, (1, 30))
    assert view.canvas._problems == [(1, 30)]
    assert not view.bottom.map_form.problems.isHidden()
    monkeypatch.setattr(QMessageBox, "exec", lambda box: 0)
    assert not export_question.may_export(window, view.checks, view.maps)
    window.undo.trigger()
    assert view.canvas._problems == [] and view.bottom.map_form.problems.isHidden()
    assert export_question.may_export(window, view.checks, view.maps)


def test_other_modes_do_not_paint(window):
    before = layer(window)
    window.view.painter.set_pattern(Pattern.single(8))
    window.modes.actions()[1].setChecked(True)
    assert window.paint_bar.isHidden()
    assert not window.paint_bar.tools[Tool.PENCIL].isEnabled()
    drag(window, (3, 3), (9, 9))
    assert layer(window) == before
    window.modes.actions()[0].setChecked(True)
    assert not window.paint_bar.isHidden()


def test_every_map_shows_its_properties(window):
    view = window.view
    for number in range(0, view.maps.count, 3):
        view.open_map(number)
        assert view.bottom.map_form.combos["song"].currentIndex() >= 0
        assert view.canvas._problems == []
