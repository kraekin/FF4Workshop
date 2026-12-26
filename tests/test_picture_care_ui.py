"""Cases in the graphics window that once changed the wrong thing or failed."""

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QImage, QKeySequence
from PySide6.QtTest import QTest
from test_data_ui import window  # noqa: F401
from test_picture_ui import IMP, LEFT, click, drag
from test_picture_work_ui import (  # noqa: F401
    CECIL,
    CTRL,
    KEYS,
    held,
    key,
    pictures,
    pixels,
)

from ff4workshop.model.data_refs import BATTLER, LIGHTS, SPRITE_PICTURE, TILE_PICTURE, DataRef
from ff4workshop.services.pictures.patches import Patch
from ff4workshop.services.pictures.tile_pieces import TilePieces


def test_choosing_all_colours_keeps_the_one_that_is_mixed(window, pictures):  # noqa: F811
    pictures.colouring.pick(5)
    swatches, before = pictures.colours.swatches, pictures.colouring.values
    QTest.keyClick(swatches, KEYS.Key_A, CTRL)
    assert swatches.number == 5 and len(swatches.numbers) == swatches.shown * swatches.rows
    red = pictures.colours.mixer.spins[0]
    red.setValue((red.value() + 9) % 32)
    after = pictures.colouring.values
    assert [i for i, value in enumerate(after) if value != before[i]] == [5]


def test_pictures_with_the_same_name_outside(window, pictures, monkeypatch):  # noqa: F811
    outside, book = pictures.exchange.outside, pictures.book
    monkeypatch.setattr(outside, "start", lambda program, path: None)
    first, second = DataRef(SPRITE_PICTURE, 88), DataRef(SPRITE_PICTURE, 102)
    assert book.pages[first].name == book.pages[second].name
    paths = []
    for ref in (first, second):
        pictures.show_one(ref)
        paths.append(pictures.exchange.hand_over("paint.exe"))
    assert paths[0] != paths[1]
    QImage(str(paths[0])).flipped(Qt.Orientation.Horizontal).save(str(paths[0]))
    outside._look()
    assert book.is_picture_changed(first) and not book.is_picture_changed(second)


def test_the_colours_stay_when_maps_change_theirs(window, pictures, monkeypatch):  # noqa: F811
    pictures.show_one(DataRef(TILE_PICTURE, 3))
    session, outside = window.session, pictures.exchange.outside
    monkeypatch.setattr(outside, "start", lambda program, path: None)
    names = [colours.number for colours in pictures.page.colours]
    pictures.colouring.choose_colours(names.index(21))
    path = pictures.exchange.hand_over("paint.exe")
    fields = window.view.maps.map_fields
    with session.step("Other colours"):
        for number, data in enumerate(session.entries("mapProperties")):
            if fields["graphics"].read(data) == 3:
                session.set_entry("mapProperties", number, fields["palette"].write(data, 21))
    pictures.refresh()
    assert [colours.number for colours in pictures.page.colours] != names
    assert pictures.colouring.palette.number == 21
    before = session.entries("mapPalettes")
    pictures.colouring.pick(10)
    pictures.colours.mixer.spins[0].setValue(pictures.colours.mixer.spins[0].value() ^ 1)
    after = session.entries("mapPalettes")
    assert [i for i in range(len(before)) if before[i] != after[i]] == [21]
    QImage(str(path)).flipped(Qt.Orientation.Horizontal).save(str(path))
    outside._look()
    assert session.undo_name == "Edit in another program"


def test_pieces_that_are_never_loaded_are_not_copied(window):  # noqa: F811
    pieces, ref = TilePieces(window.session), DataRef(TILE_PICTURE, 9)
    assert min(pieces.corners(ref, 13)) >= 384
    assert pieces.shared(ref, 13) == [] and pieces.why_no_copy(ref, 13)


def test_nothing_fails_without_a_picture(window, pictures):  # noqa: F811
    left_out = pictures.acts.back, pictures.acts.forward, pictures.acts.program

    def try_everything():
        for action in pictures.actions():
            own = action.parent() in (pictures, pictures.column)
            if own and action not in left_out:
                action.trigger()

    pictures.show_one(CECIL)
    pictures.choose_part(1)
    pictures.show_one(DataRef(LIGHTS, 0))
    acts = pictures.acts
    drawing = (acts.all, acts.one, acts.paste, acts.export, acts.import_, acts.outside, acts.cut)
    assert not any(action.isEnabled() for action in drawing)
    try_everything()
    pictures.show_one(CECIL)
    assert acts.all.isEnabled() and acts.one.isEnabled() and acts.export.isEnabled()
    pictures.choose_part(1)
    pictures.pictures.search.setText("qqqq")
    assert pictures.ref is None and pictures.part is None
    try_everything()
    pictures.reject()
    pictures.pictures.search.setText("")
    assert not window.session.is_dirty


def test_the_key_for_where_a_colour_is_used(pictures):  # noqa: F811
    only = pictures.colours.only
    pictures.colouring.pick(3)
    found = [a for a in pictures.actions() if QKeySequence("U") in a.shortcuts()]
    assert len(found) == 1 and not only.isChecked()
    key(pictures, KEYS.Key_U)
    assert only.isChecked()


def test_escape_keeps_what_is_below_a_pasted_part(window, pictures):  # noqa: F811
    clean = pixels(pictures)
    pictures.tools.paste(Patch(8, 8, (3,) * 64, (0x1F,) * 64), (8, 8))
    pasted = pixels(pictures)
    canvas = pictures.canvas
    canvas.pressed.emit(10, 10)
    canvas.dragged.emit(14, 12)
    assert pixels(pictures) != pasted
    pictures.tools.escape()
    assert pixels(pictures) == pasted
    pictures.tools.cut()
    assert pixels(pictures) == clean


def test_poses_of_other_shapes_fit(pictures):  # noqa: F811
    pictures.show_one(DataRef(BATTLER, 0))
    canvas = pictures.canvas
    for name in ("Fallen", "Standing", "Fallen"):
        pictures.choose_part(pictures.parts.find(name))
        assert canvas.fitted and canvas.zoom == canvas.best_zoom()
    canvas.zoom_to(4)
    pictures.choose_part(pictures.parts.find("Standing"))
    assert canvas.zoom == 4


def test_back_to_the_last_colour_after_another_row(pictures):  # noqa: F811
    pictures.show_one(DataRef(TILE_PICTURE, 3))
    colouring, drawing = pictures.colouring, pictures.canvas.drawing
    size = pictures.page.row_size
    row = colouring.number // size
    x, y = next(
        (x, y) for y in range(0, drawing.picture.height, 8)
        for x in range(0, drawing.picture.width, 8)
        if drawing.row_at(x, y) not in (None, row) and drawing.can_change(x, y)
    )  # fmt: skip
    colouring.pick(row * size + 3)
    colouring.pick(row * size + 5)
    click(pictures.canvas, (x, y))
    assert colouring.number // size != row and colouring.number % size == 5
    key(pictures, KEYS.Key_X)
    assert colouring.number % size == 3


def test_ways_to_change_a_colour_are_steps_of_their_own(window, pictures):  # noqa: F811
    mixer, values = pictures.colours.mixer, pictures.colouring.values
    pictures.colouring.pick(4)
    mixer.spins[0].setValue(values[4] % 32 ^ 1)
    typed = pictures.colouring.values
    QTest.mousePress(mixer.field, LEFT, pos=QPointF(20, 20).toPoint())
    QTest.mouseRelease(mixer.field, LEFT, pos=QPointF(20, 20).toPoint())
    dragged = pictures.colouring.values
    mixer.code.setText("#00ff00")
    mixer.code.editingFinished.emit()
    assert len({values[4], typed[4], dragged[4], pictures.colouring.values[4]}) == 4
    for expected in (dragged, typed, values):
        window.undo.trigger()
        assert pictures.colouring.values == expected


def test_colours_that_a_piece_cannot_have(window, pictures):  # noqa: F811
    # Only a tile can have pieces of another form: the moving ones.
    pictures.show_one(DataRef(TILE_PICTURE, 15))
    picture = pictures.page.views[0].picture
    cell = next(i for i, c in enumerate(picture.cells) if c and picture.size_of(c) == 8)
    pictures.choose_view(0)
    pictures.choose_part(pictures.parts.all.by_cell[cell])
    drawing = pictures.canvas.drawing
    picture = drawing.picture
    index = next(
        i for i, cell in enumerate(picture.cells)
        if cell and picture.size_of(cell) == 8 and drawing.can_change(*place(picture, i))
    )  # fmt: skip
    at = place(picture, index)
    row, before = drawing.row_at(*at), pixels(pictures)
    pictures.colouring.pick(row * picture.row_size + 12)
    pictures.tools._show_ghost(at)
    assert set(pictures.canvas.ghost.colours.values()) == {None}
    click(pictures.canvas, at)
    assert pixels(pictures) == before and "first 8 colours" in pictures.sharing.text()


def place(picture, index):
    return index % picture.columns * 8, index // picture.columns * 8


def test_moving_there_and_back_leaves_no_step(window, pictures):  # noqa: F811
    pictures.tools.set_tool(pictures.tools.tool.SELECT)
    drag(pictures.canvas, (4, 4), (11, 11))
    QTest.keyClick(pictures.canvas, KEYS.Key_Right)
    assert window.session.undo_name == "Move a part"
    QTest.keyClick(pictures.canvas, KEYS.Key_Left)
    assert window.session.undo_name is None and not window.session.is_dirty


def test_only_what_is_in_the_picture_is_pasted(pictures):  # noqa: F811
    pictures.show_one(IMP)
    side = 40
    patch = Patch(side, side, tuple(i % 7 + 1 for i in range(side * side)), (0x1F,) * side * side)
    pictures.tools.paste(patch, (0, 0), by_number=True)
    drawing = pictures.canvas.drawing
    for x, y in ((-9, -5), (5, 7)):
        pictures.tools._put_lift(x, y)
        for px, py in ((0, 0), (9, 11), (drawing.picture.width - 1, drawing.picture.height - 1)):
            across, down = px - x, py - y
            if 0 <= across < side and 0 <= down < side and drawing.can_change(px, py):
                assert drawing.colour_at(px, py) == (down * side + across) % 7 + 1
