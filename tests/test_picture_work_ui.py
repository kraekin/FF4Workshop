"""Drawing, selecting, single poses, colours and files in the graphics window."""

import pytest
from PySide6.QtCore import QEvent, QKeyCombination, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QGuiApplication, QImage, QKeyEvent, QKeySequence, QWheelEvent, qRgb
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog
from test_data_ui import window  # noqa: F401
from test_picture_ui import IMP, LEFT, click, drag, shown

from ff4workshop.errors import WorkshopError
from ff4workshop.model.data_refs import (
    ATTACK_PICTURE,
    BACKDROP,
    BATTLER,
    MONSTER_PICTURE,
    MOVING_PICTURE,
    SMALL_PICTURE,
    SPRITE_PICTURE,
    SUMMON_PICTURE,
    TILE_PICTURE,
    WEAPON_PICTURE,
    WORLD_PICTURE,
    DataRef,
)
from ff4workshop.model.maps import FIRST_WORLD_MAP
from ff4workshop.services.pictures.pages import IN_GAME, PIECES
from ff4workshop.services.pictures.patches import Patch
from ff4workshop.ui.colour_adjust import AdjustDialog
from ff4workshop.ui.picture_exchange import from_mime, to_mime
from ff4workshop.ui.picture_files import ImportDialog, write_png
from ff4workshop.ui.pixel_tools import Tool

KEYS, CTRL, SHIFT = Qt.Key, Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier
CECIL = DataRef(SPRITE_PICTURE, 0)


class Clipboard:
    """Instead of the one of Windows, which other programs and the user need."""

    def __init__(self):
        self.data = QMimeData()

    def mimeData(self):  # noqa: N802
        return self.data

    def setMimeData(self, data):  # noqa: N802
        self.data = data

    def setText(self, text):  # noqa: N802
        self.data = QMimeData()
        self.data.setText(text)

    def text(self):
        return self.data.text()


@pytest.fixture
def pictures(window, monkeypatch):  # noqa: F811
    clipboard = Clipboard()
    monkeypatch.setattr(QGuiApplication, "clipboard", staticmethod(lambda: clipboard))
    return shown(window, IMP)


def pixels(pictures):
    return bytes(pictures.canvas.drawing.pixels)


def grid(pictures, x, y, width, height):
    """The colours of an area, row by row."""
    colour = pictures.canvas.drawing.colour_at
    return [[colour(a, b) for a in range(x, x + width)] for b in range(y, y + height)]


def key(pictures, which, keys=Qt.KeyboardModifier.NoModifier):
    """Press a key. Windows only sends shortcuts to the window in front, so run their action."""
    pressed = QKeySequence(QKeyCombination(keys, which))
    for action in pictures.actions():
        if pressed in action.shortcuts():
            action.trigger()
            return
    QTest.keyClick(pictures.canvas, which, keys)


@pytest.fixture
def held(monkeypatch):
    """Keys that are held while the mouse is used. Test events do not set them."""

    def hold(keys):
        monkeypatch.setattr(QApplication, "keyboardModifiers", staticmethod(lambda: keys))

    return hold


# Drawing


def test_eraser_line_and_shapes(window, pictures, held):  # noqa: F811
    clean = pixels(pictures)
    pictures.colouring.pick(6)
    key(pictures, KEYS.Key_L)
    drag(pictures.canvas, (2, 2), (12, 7))
    assert pictures.canvas.drawing.colour_at(2, 2) == pictures.canvas.drawing.colour_at(12, 7) == 6
    assert window.session.undo_name == "Line"
    window.undo.trigger()
    held(SHIFT)
    drag(pictures.canvas, (2, 2), (12, 4))
    assert grid(pictures, 2, 2, 11, 1) == [[6] * 11]
    held(Qt.KeyboardModifier.NoModifier)
    window.undo.trigger()
    assert pixels(pictures) == clean
    key(pictures, KEYS.Key_R)
    pictures.acts.filled.trigger()
    drag(pictures.canvas, (3, 4), (8, 9))
    assert grid(pictures, 3, 4, 6, 6) == [[6] * 6] * 6
    key(pictures, KEYS.Key_E)
    key(pictures, KEYS.Key_BracketRight)
    key(pictures, KEYS.Key_BracketRight)
    assert pictures.tools.size == 3 and pictures.bar.size_.currentText() == "3"
    click(pictures.canvas, (5, 6))
    assert grid(pictures, 4, 5, 3, 3) == [[0] * 3] * 3
    assert pictures.canvas.drawing.colour_at(3, 5) == 6
    for _ in range(2):
        window.undo.trigger()
    assert pixels(pictures) == clean and not window.session.is_dirty


def test_a_shape_only_leaves_its_last_form(window, pictures):  # noqa: F811
    pictures.colouring.pick(6)
    key(pictures, KEYS.Key_R)
    before, view = pixels(pictures), pictures.canvas.viewport()
    QTest.mousePress(view, LEFT, pos=pictures.canvas.show_point((1, 1)))
    QTest.mouseMove(view, pictures.canvas.show_point((25, 25)))
    QTest.mouseMove(view, pictures.canvas.show_point((1, 1)))
    QTest.mouseRelease(view, LEFT, pos=pictures.canvas.show_point((1, 1)))
    changed = [i for i, (a, b) in enumerate(zip(before, pixels(pictures), strict=True)) if a != b]
    assert changed in ([], [33])


def test_mirrored_drawing_and_replacing(window, pictures):  # noqa: F811
    pictures.colouring.pick(5)
    pictures.acts.mirror_x.trigger()
    click(pictures.canvas, (1, 3))
    assert pictures.canvas.drawing.colour_at(1, 3) == pictures.canvas.drawing.colour_at(30, 3) == 5
    pictures.acts.mirror_x.trigger()
    five = pixels(pictures).count(5)
    pictures.colouring.pick(2)
    two = pixels(pictures).count(2)
    key(pictures, KEYS.Key_H)
    click(pictures.canvas, (1, 3))
    assert pixels(pictures).count(5) == 0 and pixels(pictures).count(2) == two + five


def test_escape_takes_back_a_stroke_and_never_closes(window, pictures):  # noqa: F811
    before, view = pixels(pictures), pictures.canvas.viewport()
    QTest.mousePress(view, LEFT, pos=pictures.canvas.show_point((1, 1)))
    QTest.mouseMove(view, pictures.canvas.show_point((20, 1)))
    assert pixels(pictures) != before
    key(pictures, KEYS.Key_Escape)
    assert pixels(pictures) == before
    QTest.mouseRelease(view, LEFT, pos=pictures.canvas.show_point((20, 1)))
    assert not window.session.is_dirty
    for _ in range(3):
        key(pictures, KEYS.Key_Escape)
    assert pictures.isVisible()


def test_keys_of_the_tools_can_be_typed_in_the_search(pictures):
    pictures.pictures.search.setFocus()
    QTest.keyClicks(pictures.pictures.search, "ea")
    assert pictures.pictures.search.text() == "ea" and pictures.tools.tool is Tool.PENCIL


def test_undo_in_the_middle_of_a_stroke(window, pictures):  # noqa: F811
    pictures.colouring.pick(5)
    clean = pixels(pictures)
    click(pictures.canvas, (1, 1))
    view = pictures.canvas.viewport()
    QTest.mousePress(view, LEFT, pos=pictures.canvas.show_point((3, 3)))
    window.undo.trigger()
    assert pixels(pictures) == clean
    QTest.mouseMove(view, pictures.canvas.show_point((9, 3)))
    QTest.mouseRelease(view, LEFT, pos=pictures.canvas.show_point((9, 3)))
    assert pixels(pictures) == clean and not window.session.is_dirty


# Selecting


def test_moving_a_part(window, pictures, held):  # noqa: F811
    before = grid(pictures, 10, 10, 6, 5)
    clean = pixels(pictures)
    key(pictures, KEYS.Key_S)
    drag(pictures.canvas, (10, 10), (15, 14))
    assert pictures.tools.selection == (10, 10, 6, 5)
    drag(pictures.canvas, (12, 12), (2, 3))
    assert pictures.tools.selection == (0, 1, 6, 5)
    assert grid(pictures, 0, 1, 6, 5) == before
    assert grid(pictures, 10, 10, 6, 5) == [[0] * 6] * 5
    # Moving on puts back what was below it.
    drag(pictures.canvas, (1, 2), (11, 11))
    assert pixels(pictures) == clean
    for _ in range(2):
        window.undo.trigger()
    assert pixels(pictures) == clean and not window.session.is_dirty
    drag(pictures.canvas, (10, 10), (15, 14))
    held(CTRL)
    drag(pictures.canvas, (12, 12), (2, 3))
    assert grid(pictures, 0, 1, 6, 5) == before == grid(pictures, 10, 10, 6, 5)


def test_what_is_behind_a_part(window, pictures):  # noqa: F811
    clean, empty = pixels(pictures), Patch(6, 1, (0,) * 6, (-1,) * 6)
    pictures.exchange.put(empty)
    assert pixels(pictures) == clean and not window.session.is_dirty
    pictures.tools.deselect()
    pictures.tools.paste(empty, (13, 13))
    assert grid(pictures, 13, 13, 6, 1) != [[0] * 6]
    pictures.acts.behind.trigger()
    assert grid(pictures, 13, 13, 6, 1) == [[0] * 6]
    window.undo.trigger()
    assert pixels(pictures) == clean and not window.session.is_dirty


def test_arrow_keys_are_one_step(window, pictures):  # noqa: F811
    before = pixels(pictures)
    key(pictures, KEYS.Key_S)
    drag(pictures.canvas, (10, 10), (15, 14))
    part = grid(pictures, 10, 10, 6, 5)
    for _ in range(3):
        key(pictures, KEYS.Key_Right)
    key(pictures, KEYS.Key_Down)
    assert pictures.tools.selection == (13, 11, 6, 5) and grid(pictures, 13, 11, 6, 5) == part
    window.undo.trigger()
    assert pixels(pictures) == before and not window.session.is_dirty


def test_copy_and_paste_between_pictures(window, pictures):  # noqa: F811
    pictures.acts.behind.trigger()
    key(pictures, KEYS.Key_S)
    drag(pictures.canvas, (8, 8), (15, 15))
    part = grid(pictures, 8, 8, 8, 8)
    key(pictures, KEYS.Key_C, CTRL)
    assert QGuiApplication.clipboard().mimeData().hasImage()
    # A click moves the box, and then paste puts it there.
    click(pictures.canvas, (20, 22))
    assert pictures.tools.selection == (20, 22, 8, 8)
    key(pictures, KEYS.Key_V, CTRL)
    assert grid(pictures, 20, 22, 8, 8) == part
    window.undo.trigger()
    assert not window.session.is_dirty
    pictures.show_one(DataRef(IMP.kind, 1))
    assert pictures.tools.selection is None
    clean = pixels(pictures)
    key(pictures, KEYS.Key_V, CTRL | SHIFT)
    assert grid(pictures, 0, 0, 8, 8) == part
    assert window.session.undo_name == "Paste a part"
    key(pictures, KEYS.Key_X, CTRL)
    # What was pasted is still loose, so what was below it comes back.
    assert pixels(pictures) == clean
    key(pictures, KEYS.Key_Escape)
    assert pictures.tools.selection is None


def test_flipping_and_turning(window, pictures):  # noqa: F811
    before = grid(pictures, 0, 0, 32, 32)
    pictures.acts.flip_x.trigger()
    assert grid(pictures, 0, 0, 32, 32) == [row[::-1] for row in before]
    pictures.acts.flip_x.trigger()
    assert grid(pictures, 0, 0, 32, 32) == before
    pictures.acts.turn.trigger()
    assert grid(pictures, 0, 0, 32, 32) == [list(row) for row in zip(*before[::-1], strict=True)]
    assert pictures.tools.selection is None
    pictures.show_one(CECIL)
    assert (
        not pictures.acts.flip_x.isEnabled() and "one at a time" in pictures.acts.flip_x.toolTip()
    )
    pictures.choose_part(1)
    assert pictures.acts.flip_x.isEnabled()


# One at a time


def test_a_single_pose(window, pictures):  # noqa: F811
    pictures.show_one(CECIL)
    canvas = pictures.canvas
    whole = pixels(pictures)
    canvas.double_clicked.emit(20, 3)
    assert pictures.part is None
    pictures.tools.set_tool(Tool.SELECT)
    canvas.double_clicked.emit(20, 3)
    assert pictures.part.name == "Up" and pictures.part_bar.isVisible()
    assert (canvas.drawing.picture.width, canvas.drawing.picture.height) == (16, 16)
    assert canvas.zoom >= 24
    key(pictures, KEYS.Key_B)
    pictures.colouring.pick(3)
    click(canvas, (0, 0))
    assert window.session.undo_name == "Draw" and pictures.part.name == "Up"
    key(pictures, KEYS.Key_Escape)
    assert pictures.part is None and canvas.drawing.colour_at(16, 0) == 3
    window.undo.trigger()
    assert pixels(pictures) == whole


def test_fill_stays_inside_a_pose(pictures):
    pictures.show_one(CECIL)
    drawing = pictures.canvas.drawing
    assert drawing.colour_at(15, 0) == drawing.colour_at(16, 0) == 0
    other = grid(pictures, 16, 0, 16, 16)
    pictures.colouring.pick(4)
    key(pictures, KEYS.Key_F)
    click(pictures.canvas, (15, 0))
    assert pictures.canvas.drawing.colour_at(15, 0) == 4
    assert grid(pictures, 16, 0, 16, 16) == other


def test_a_tile_gets_its_own_copy(window, pictures):  # noqa: F811
    ref = DataRef(TILE_PICTURE, 3)
    pictures.show_one(ref)
    pieces = window.view.editor.pieces
    tile = next(t for t in range(1, 128) if not pieces.why_no_copy(ref, t))
    pictures.show_one(ref, view=IN_GAME, part=f"Tile {tile}")
    assert pictures.part.name == f"Tile {tile}" and pictures.parts.tile == tile
    bar, look = pictures.part_bar, pixels(pictures)
    assert "also changes" in bar.about.text() and bar.own.isEnabled()
    bar.own.click()
    assert pictures.part.name == f"Tile {tile}" and pixels(pictures) == look
    assert not bar.own.isEnabled() and "No other tile" in bar.own.toolTip()
    others = [scene_tile(pictures, t) for t in range(128) if t != tile]
    pictures.colouring.pick(2)
    drag(pictures.canvas, (0, 0), (15, 15))
    assert others == [scene_tile(pictures, t) for t in range(128) if t != tile]
    window.undo.trigger()
    window.undo.trigger()
    assert not window.session.is_dirty and bar.own.isEnabled()


def scene_tile(pictures, tile):
    parts = pictures.parts.all
    return bytes(pictures.book.drawing(pictures.page, 0, parts.parts[tile]).pixels)


def test_from_a_tile_of_the_map(window):  # noqa: F811
    view = window.view
    view.open_map(2)
    view.bottom.show_tile(20)
    view.bottom.tile_form.head.picture_button.click()
    pictures = window.pictures.window
    ref = DataRef(TILE_PICTURE, view.scene.map.graphics)
    assert pictures.ref == ref and pictures.part.name == "Tile 20"
    assert pictures.colouring.palette.number == view.scene.map.palette
    view.tilesets.open(20)
    dialog = view.tilesets.dialog
    assert dialog.graphics.marked and dialog.draw.isEnabled()
    dialog.draw.click()
    assert pictures.part.name == f"Piece {dialog._piece}"
    assert (pictures.canvas.drawing.picture.width) == 8
    view.open_map(FIRST_WORLD_MAP + 1)
    view.bottom.show_tile(9)
    view.bottom.world_tile_form.head.picture_button.click()
    assert pictures.ref == DataRef(WORLD_PICTURE, 1) and pictures.part.name == "Tile 9"


# Only for looking


def test_the_game_view_is_only_for_looking(window, pictures):  # noqa: F811
    ref, canvas = DataRef(TILE_PICTURE, 4), pictures.canvas
    pictures.show_one(ref)
    assert pictures.page.views[pictures.view_number].name == PIECES and not canvas.looking
    assert not pictures.preview.isVisible() and pictures.column.isEnabled()
    pictures.choose_view(0)
    assert canvas.looking and pictures.acts.export.isEnabled()
    for widget in (pictures.column, pictures.bar.size_, pictures.acts.paste, pictures.acts.flip_x):
        assert not widget.isEnabled()
    assert "Click a tile" in pictures.sharing.text()
    canvas.hovered.emit((40, 20))
    assert canvas.frame == (32, 16, 16, 16)
    with pytest.raises(WorkshopError, match="only for looking"):
        pictures.exchange.put(Patch(1, 1, (1,), (1,)))
    # The second click of a double click must not draw on the tile that the first one opened.
    QTest.mouseClick(canvas.viewport(), LEFT, pos=canvas.show_point((40, 20)))
    assert pictures.part.name == "Tile 18" and not canvas.looking and canvas.frame is None
    QTest.mouseDClick(canvas.viewport(), LEFT, pos=canvas.show_point((8, 8)))
    assert not window.session.is_dirty
    click(canvas, (8, 8))
    assert window.session.undo_name == "Draw" and pictures.column.isEnabled()
    key(pictures, KEYS.Key_Escape)
    assert canvas.looking


def test_drawing_on_a_whole_background(window, pictures, monkeypatch, tmp_path):  # noqa: F811
    """Every place with the same piece changes, without frames around them."""
    pictures.show_one(DataRef(BACKDROP, 4))
    assert pictures.page.views[pictures.view_number].name == PIECES
    assert pictures.preview.isVisible() and pictures.canvas.mark_copies
    pictures.choose_view(0)
    canvas = pictures.canvas
    assert not canvas.looking and not canvas.mark_copies and pictures.column.isEnabled()
    assert "draw on the whole background" in pictures.sharing.text()
    drawing = canvas.drawing
    before, same = bytes(drawing.pixels), drawing.users[drawing.picture.cells[5].at]
    new = (drawing.colour_at(42, 2) + 1) % 8
    pictures.colouring.pick(drawing.row_at(42, 2) * 8 + new)
    click(canvas, (42, 2))
    assert window.session.undo_name == "Draw" and len(same) > 1
    after = canvas.drawing
    for cell in same:
        x, y = cell % 32 * 8 + 2, cell // 32 * 8
        flipped = after.picture.cells[cell].flip >> 1 & 1
        assert after.colour_at(x, y + (5 if flipped else 2)) == new
    window.undo.trigger()
    assert bytes(canvas.drawing.pixels) == before
    # A file of the whole picture can come back with changes.
    path, drawing = tmp_path / "whole.png", canvas.drawing
    write_png(path, drawing, pictures.colouring.values)
    image = QImage(str(path)).convertToFormat(QImage.Format.Format_ARGB32)
    other = next(
        (x, y) for y in range(144) for x in range(256)
        if drawing.row_at(x, y) == drawing.row_at(40, 0)
        and drawing.colour_at(x, y) not in (0, drawing.colour_at(40, 0))
    )  # fmt: skip
    wanted = drawing.colour_at(*other)
    for cell in same:
        down = 7 if drawing.picture.cells[cell].flip else 0
        image.setPixel(cell % 32 * 8, cell // 32 * 8 + down, image.pixel(*other))
    image.save(str(path))
    monkeypatch.setattr(ImportDialog, "exec", lambda _: QDialog.DialogCode.Accepted)
    pictures.exchange.import_file(path)
    assert canvas.drawing.colour_at(40, 0) == wanted


def test_fighters_open_with_a_pose(pictures):
    pictures.show_one(DataRef(BATTLER, 0))
    assert pictures.part.name == "Standing" and not pictures.canvas.looking
    key(pictures, KEYS.Key_Escape)
    assert pictures.canvas.looking and "Click a pose" in pictures.sharing.text()


# Whole tiles


@pytest.fixture
def tiles(pictures):
    """The pieces of a town, with the tool that selects."""
    pictures.show_one(DataRef(TILE_PICTURE, 4))
    key(pictures, KEYS.Key_S)
    return pictures


def test_selecting_tiles(tiles, held):
    canvas, tools = tiles.canvas, tiles.tools
    click(canvas, (12, 20))
    assert tools.selection == (8, 16, 8, 8) and tools.tiles == {(8, 16)}
    drag(canvas, (30, 5), (45, 10))
    assert tools.selection == (24, 0, 24, 16) and len(tools.tiles) == 6
    held(CTRL)
    click(canvas, (60, 60))
    assert len(tools.tiles) == 7 and tools.selection == (24, 0, 40, 64)
    click(canvas, (26, 2))
    assert len(tools.tiles) == 6 and (24, 0) not in tools.tiles
    drag(canvas, (64, 56), (79, 56))
    assert len(tools.tiles) == 8
    held(Qt.KeyboardModifier.NoModifier)
    click(canvas, (60, 60))
    assert tools.tiles == {(56, 56)}
    held(CTRL)
    click(canvas, (60, 60))
    assert tools.selection is None and tools.tiles is None


def test_moving_and_copying_several_tiles(window, tiles, held):  # noqa: F811
    canvas, tools, clean = tiles.canvas, tiles.tools, pixels(tiles)
    # These two rows of the sheet have the same colours.
    tiles.acts.behind.trigger()
    key(tiles, KEYS.Key_S)
    first, between_, second = (grid(tiles, x, 48, 8, 8) for x in (0, 8, 16))
    click(canvas, (2, 50))
    held(CTRL)
    click(canvas, (18, 50))
    held(Qt.KeyboardModifier.NoModifier)
    there = grid(tiles, 8, 56, 8, 8)
    drag(canvas, (3, 50), (5, 61))
    assert tools.tiles == {(0, 56), (16, 56)}
    assert (grid(tiles, 0, 56, 8, 8), grid(tiles, 16, 56, 8, 8)) == (first, second)
    assert grid(tiles, 8, 56, 8, 8) == there and grid(tiles, 8, 48, 8, 8) == between_
    key(tiles, KEYS.Key_Right)
    assert tools.tiles == {(8, 56), (24, 56)} and grid(tiles, 8, 56, 8, 8) == first
    window.undo.trigger()
    window.undo.trigger()
    assert pixels(tiles) == clean and not window.session.is_dirty
    click(canvas, (2, 50))
    held(CTRL)
    click(canvas, (18, 50))
    held(Qt.KeyboardModifier.NoModifier)
    key(tiles, KEYS.Key_C, CTRL)
    click(canvas, (35, 61))
    assert tools.tiles == {(32, 56), (48, 56)}
    key(tiles, KEYS.Key_V, CTRL)
    assert grid(tiles, 32, 56, 8, 8) == first and grid(tiles, 48, 56, 8, 8) == second
    window.undo.trigger()
    assert pixels(tiles) == clean


def test_escape_while_moving_tiles(window, tiles):  # noqa: F811
    canvas, clean = tiles.canvas, pixels(tiles)
    click(canvas, (12, 20))
    QTest.mousePress(canvas.viewport(), LEFT, pos=canvas.show_point((12, 20)))
    QTest.mouseMove(canvas.viewport(), canvas.show_point((50, 50)))
    assert pixels(tiles) != clean
    key(tiles, KEYS.Key_Escape)
    assert pixels(tiles) == clean and tiles.tools.tiles == {(8, 16)}
    tiles.acts.turn.trigger()
    assert tiles.tools.tiles == {(8, 16)}
    tiles.acts.delete.trigger()
    window.undo.trigger()
    window.undo.trigger()
    assert pixels(tiles) == clean and not window.session.is_dirty


def test_other_pictures_still_have_free_selection(pictures):
    pictures.show_one(DataRef(MOVING_PICTURE, 0))
    assert pictures.tools.by_tiles
    pictures.show_one(IMP)
    key(pictures, KEYS.Key_S)
    drag(pictures.canvas, (3, 3), (9, 6))
    assert pictures.tools.selection == (3, 3, 7, 4) and pictures.tools.tiles is None


# Looking


def test_zoom_and_place_are_kept(pictures):
    canvas = pictures.canvas
    fitted = canvas.zoom
    canvas.zoom_to(24)
    canvas.horizontalScrollBar().setValue(100)
    look = canvas.look
    pictures.show_one(DataRef(TILE_PICTURE, 2))
    assert canvas.zoom != 24
    pictures.show_one(IMP)
    assert canvas.look == look
    canvas.fit()
    assert canvas.zoom == fitted and pictures.bar.zoom.currentText() == f"{fitted * 100}%"


def test_moving_the_picture_with_the_mouse(pictures):
    canvas = pictures.canvas
    canvas.zoom_to(48)
    before, view = pixels(pictures), canvas.viewport()
    bars = canvas.horizontalScrollBar(), canvas.verticalScrollBar()
    start = [bar.value() for bar in bars]
    middle = Qt.MouseButton.MiddleButton
    QTest.mousePress(view, middle, pos=QPoint(300, 300))
    QTest.mouseMove(view, QPoint(250, 260))
    QTest.mouseRelease(view, middle, pos=QPoint(250, 260))
    assert [bar.value() for bar in bars] == [start[0] + 50, start[1] + 40]
    QTest.keyPress(canvas, KEYS.Key_Space)
    QTest.mousePress(view, LEFT, pos=QPoint(250, 260))
    QTest.mouseMove(view, QPoint(300, 300))
    QTest.mouseRelease(view, LEFT, pos=QPoint(300, 300))
    QTest.keyRelease(canvas, KEYS.Key_Space)
    assert [bar.value() for bar in bars] == start and pixels(pictures) == before


def test_back_and_forward(pictures):
    pictures.show_one(CECIL)
    pictures.choose_part(2)
    pictures.show_one(DataRef(TILE_PICTURE, 2))
    pictures.acts.back.trigger()
    assert pictures.ref == CECIL and pictures.parts.number == 2
    pictures.acts.back.trigger()
    assert pictures.ref == IMP and not pictures.acts.back.isEnabled()
    pictures.acts.forward.trigger()
    pictures.acts.forward.trigger()
    assert pictures.ref == DataRef(TILE_PICTURE, 2) and not pictures.acts.forward.isEnabled()
    pictures.acts.back.trigger()
    pictures.show_one(IMP)
    assert not pictures.acts.forward.isEnabled()


def test_the_preview_follows_a_stroke(pictures):
    pictures.show_one(DataRef(BATTLER, 0))
    pictures.choose_part(0)
    QTest.qWait(80)
    preview = pictures.preview
    assert preview.motion.count() > 1 and preview.back.isVisible()
    assert not preview.stage.back.isNull()
    before = preview._images[0].copy()
    pictures.colouring.pick(3)
    QTest.mousePress(pictures.canvas.viewport(), LEFT, pos=pictures.canvas.show_point((1, 1)))
    QTest.qWait(80)
    assert preview._images[0] != before
    pictures.tools.cancel()
    QTest.qWait(80)
    assert preview._images[0] == before


def test_the_list_has_pictures(pictures):
    QTest.qWait(700)
    shown_ = pictures.pictures.list
    assert not shown_.item(0).icon().isNull() and shown_.item(shown_.count() - 1).icon().isNull()


def test_the_pictures_come_as_fast_at_the_end_of_the_list(pictures):
    """The place of the scroll bar was once taken for a time to wait before each picture."""
    pictures.pictures.show_group("Monsters")
    shown_ = pictures.pictures.list
    shown_.verticalScrollBar().setValue(shown_.verticalScrollBar().maximum())
    assert shown_.verticalScrollBar().value() > 100
    assert pictures.pictures._later.interval() == 0
    last = shown_.item(shown_.count() - 1)
    QTest.qWait(700)
    assert not last.icon().isNull()


# Colours


def test_blending_and_swapping(window, pictures):  # noqa: F811
    panel, colouring = pictures.colours, pictures.colouring
    colouring.pick(1)
    assert not panel.blend.isEnabled()
    panel.swatches._stretch(2)
    first, second = colouring.values[1:3]
    panel.swap.click()
    assert colouring.values[1:3] == [second, first]
    colouring.pick(1)
    panel.swatches._stretch(5)
    panel.blend.click()
    values = colouring.values[1:6]
    assert values[0] == second and len(set(values)) > 2
    assert window.session.undo_name == "Blend colours"
    window.undo.trigger()
    window.undo.trigger()
    assert not window.session.is_dirty


def test_copied_colours(window, pictures):  # noqa: F811
    panel, colouring = pictures.colours, pictures.colouring
    colouring.pick(1)
    panel.swatches._stretch(3)
    values = colouring.values[1:4]
    panel.swatches.setFocus()
    QTest.keyClick(panel.swatches, KEYS.Key_C, CTRL)
    assert QGuiApplication.clipboard().text().count("#") == 3
    colouring.pick(4)
    QTest.keyClick(panel.swatches, KEYS.Key_V, CTRL)
    assert colouring.values[4:7] == values
    window.undo.trigger()
    QGuiApplication.clipboard().setText("no colours")
    panel.paste()
    assert not window.session.is_dirty


def test_the_code_and_the_field(window, pictures):  # noqa: F811
    mixer = pictures.colours.mixer
    pictures.colouring.pick(2)
    mixer.code.setText("#ff0000")
    mixer.code.editingFinished.emit()
    assert pictures.colouring.values[2] == 31
    mixer.strip.moved.emit(0, 1 / 3)
    red, green, blue = (spin.value() for spin in mixer.spins)
    assert green == 31 and red < 3 and blue < 3
    mixer.field.moved.emit(0, 0)
    assert pictures.colouring.values[2] == 0x7FFF
    mixer.code.setText("what")
    mixer.code.editingFinished.emit()
    assert mixer.code.text().lower() == "#ffffff"


def test_adjusting_colours(window, pictures, monkeypatch):  # noqa: F811
    before = pictures.colouring.values
    seen = []

    def run(dialog, answer):
        dialog.preview.connect(seen.append)
        dialog.sliders[2].setValue(-50)
        return answer

    monkeypatch.setattr(AdjustDialog, "exec", lambda d: run(d, QDialog.DialogCode.Rejected))
    pictures.colours.adjust.click()
    assert seen and pictures.colouring.values == before and not window.session.is_dirty
    monkeypatch.setattr(AdjustDialog, "exec", lambda d: run(d, QDialog.DialogCode.Accepted))
    pictures.colours.adjust.click()
    assert sum(pictures.colouring.values) != sum(before)
    assert window.session.undo_name == "Adjust colours"
    window.undo.trigger()
    assert not window.session.is_dirty


def test_showing_where_a_colour_is_used(pictures):
    pictures.colouring.pick(4)
    count = pixels(pictures).count(4)
    assert f"({count} pixel" in pictures.colours.only.text()
    pictures.colours.only.click()
    assert pictures.colours.only.isChecked() and pictures.canvas.isVisible()


def test_colour_keys(pictures):
    colouring = pictures.colouring
    colouring.pick(3)
    key(pictures, KEYS.Key_Period)
    assert colouring.number == 4
    key(pictures, KEYS.Key_X)
    assert colouring.number == 3
    key(pictures, KEYS.Key_6)
    assert colouring.number == 6 == pictures.tools.colour


# Other programs


def test_the_clipboard_keeps_colour_numbers():
    patch = Patch(2, 1, (3, -1), (0x1F, -1))
    assert from_mime(to_mime(patch)) == patch
    foreign, image = QMimeData(), QImage(3, 2, QImage.Format.Format_RGB32)
    image.fill(qRgb(255, 0, 0))
    foreign.setImageData(image)
    found = from_mime(foreign)
    assert (found.width, found.height) == (3, 2) and set(found.values) == {31}
    assert from_mime(QMimeData()) is None
    broken = QMimeData()
    broken.setData("application/x-ff4workshop-part", b"")
    with pytest.raises(WorkshopError, match="clipboard"):
        from_mime(broken)


def test_a_dropped_file_becomes_a_part(window, pictures, tmp_path):  # noqa: F811
    image = QImage(5, 4, QImage.Format.Format_RGB32)
    image.fill(qRgb(0, 0, 0))
    path = tmp_path / "part.png"
    image.save(str(path))
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(path))])
    assert from_mime(data).width == 5
    pictures.exchange.take_file(path)
    assert pictures.tools.selection[2:] == (5, 4)
    assert window.session.undo_name == "Paste a part"
    assert "Drag it" in pictures.sharing.text()


def test_only_one_pose_is_imported(window, pictures, tmp_path, monkeypatch):  # noqa: F811
    pictures.show_one(CECIL)
    pictures.choose_part(1)
    path = tmp_path / "pose.png"
    others = grid_of_all(pictures)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(path), ""))
    pictures.acts.export.trigger()
    image = QImage(str(path))
    assert (image.width(), image.height()) == (16, 16)
    image.flipped(Qt.Orientation.Horizontal).save(str(path))
    now = grid(pictures, 0, 0, 16, 16)
    monkeypatch.setattr("ff4workshop.ui.picture_files.ImportDialog.exec",
                        lambda _: QDialog.DialogCode.Accepted)  # fmt: skip
    pictures.exchange.take_file(path)
    assert grid(pictures, 0, 0, 16, 16) == [row[::-1] for row in now]
    assert pictures.part.name == "Up"
    after = grid_of_all(pictures)
    assert [a for i, a in enumerate(after) if i != 1] == [b for i, b in enumerate(others) if i != 1]


def grid_of_all(pictures):
    parts = pictures.parts.all.parts
    return [bytes(pictures.book.drawing(pictures.page, 0, part).pixels) for part in parts]


def test_another_program_saves(window, pictures, monkeypatch):  # noqa: F811
    outside = pictures.exchange.outside
    started = []
    monkeypatch.setattr(outside, "start", lambda program, path: started.append(path))
    before = pixels(pictures)
    path = pictures.exchange.hand_over("paint.exe")
    assert started == [path] and path.is_file()
    pictures.show_one(CECIL)
    image = QImage(str(path)).flipped(Qt.Orientation.Horizontal)
    path.unlink()  # Many programs make a new file.
    image.save(str(path))
    outside._look()
    assert window.session.undo_name == "Edit in another program"
    outside._look()
    pictures.show_one(IMP)
    assert pixels(pictures) != before
    window.undo.trigger()
    assert pixels(pictures) == before and not window.session.is_dirty
    pictures.close()
    assert not path.exists()


def test_the_wheel_zooms_with_ctrl(pictures):
    canvas = pictures.canvas
    before = canvas.zoom
    wheel = QWheelEvent(
        QPointF(200, 200), QPointF(200, 200), QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton,
        CTRL, Qt.ScrollPhase.NoScrollPhase, False,
    )  # fmt: skip
    QApplication.sendEvent(canvas.viewport(), wheel)
    assert canvas.zoom > before


def test_restoring_one_pose(window, pictures):  # noqa: F811
    pictures.show_one(CECIL)
    clean = grid_of_all(pictures)
    pictures.colouring.pick(3)
    click(pictures.canvas, (0, 0))
    click(pictures.canvas, (16, 0))
    pictures.choose_part(0)
    assert pictures.acts.restore_part.isEnabled()
    pictures.acts.restore_part.trigger()
    now = grid_of_all(pictures)
    assert now[0] == clean[0] and now[1] != clean[1]
    assert not pictures.acts.restore_part.isEnabled() and pictures.acts.restore.isEnabled()


def test_space_in_the_canvas_is_not_a_click(pictures):
    before = pixels(pictures)
    press = QKeyEvent(QEvent.Type.KeyPress, KEYS.Key_Space, Qt.KeyboardModifier.NoModifier, " ")
    QApplication.sendEvent(pictures.canvas, press)
    assert pixels(pictures) == before


def test_sheets_have_no_preview_of_themselves(pictures):
    sheets = [(WEAPON_PICTURE, 0), (ATTACK_PICTURE, 0), (ATTACK_PICTURE, 255), (SMALL_PICTURE, 0)]
    for ref in sheets:
        pictures.show_one(DataRef(*ref))
        assert pictures.preview.isHidden()
    for ref in ((SUMMON_PICTURE, 0), (SMALL_PICTURE, 3), (BATTLER, 0)):
        pictures.show_one(DataRef(*ref))
        assert not pictures.preview.isHidden()


def test_the_preview_never_cuts_a_picture_off(pictures):
    stage, pages = pictures.preview.stage, pictures.book.pages.values()
    kinds = (MONSTER_PICTURE, SUMMON_PICTURE, BATTLER)
    for size in (1, 3):
        pictures.preview.size_.setCurrentIndex(size)
        pictures.preview.size_.activated.emit(size)
        for page in pages:
            if page.ref.kind in kinds:
                pictures.show_one(page.ref)
                pictures.parts._show_preview()
                area = stage.area
                assert area.width() >= stage.image.width(), page.name
                assert stage.rect().contains(area), page.name
                small = max(stage.image.width() / 5, stage.image.height() / 3) <= 32
                assert not small or area.height() >= stage.image.height() * 2, page.name


def test_the_preview_goes_from_any_picture_to_any_other(pictures):
    """A picture with fewer steps once followed one that was at its last step."""
    preview, seen = pictures.preview, set()
    order = [page.ref for page in pictures.book.pages.values() if page.views]
    for ref in [*order, *reversed(order)]:
        pictures.show_one(ref)
        pictures.parts._show_preview()
        for number in range(preview.motion.count()):
            preview.motion.setCurrentIndex(number)
            preview.motion.activated.emit(number)
            steps = len(preview._motion.frames)
            seen.add(steps)
            assert len(preview._images) == steps
            for _ in range(steps - 1):
                preview._step()
            assert preview._at == steps - 1
    assert len(seen) > 2


def test_the_preview_grows_with_the_window(pictures):
    pictures.resize(1300, 700)
    low = pictures.preview.stage.height()
    pictures.resize(1300, 1100)
    assert low < pictures.preview.stage.height()


def test_a_called_monster_opens_with_its_first_pose(pictures):
    odin = DataRef(SUMMON_PICTURE, 11)
    pictures.show_one(odin)
    assert pictures.part.name == "Pose 1" and len(pictures.parts.all.parts) == 3
    pictures.colouring.pick(3)
    before = pixels(pictures)
    click(pictures.canvas, (30, 70))
    assert pixels(pictures) != before and pictures.canvas.drawing.colour_at(30, 70) == 3
    pictures.choose_part(1)
    # The horse is in all three poses.
    assert pictures.canvas.drawing.colour_at(30, 70) == 3
