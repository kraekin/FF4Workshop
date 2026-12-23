"""The graphics window, used the way a person does."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, qRgb, qRgba
from PySide6.QtTest import QTest
from test_data_ui import opened, window  # noqa: F401

from ff4workshop.codecs.graphics import to_rgb
from ff4workshop.errors import WorkshopError
from ff4workshop.model.data_refs import (
    LIGHTS,
    MONSTER,
    MONSTER_PICTURE,
    SCREEN_PICTURE,
    SPELL,
    SPRITE_PICTURE,
    TILE_PICTURE,
    WORLD_PICTURE,
    DataRef,
)  # fmt: skip
from ff4workshop.model.maps import Npc
from ff4workshop.ui.formation_view import MonsterView
from ff4workshop.ui.picture_files import ImportDialog, read_image, write_png
from ff4workshop.ui.pixel_canvas import FILL, PICK, line

LEFT, RIGHT = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
IMP = DataRef(MONSTER_PICTURE, 0)


def shown(window, ref):  # noqa: F811
    window.pictures.open(ref)
    return window.pictures.window


def click(canvas, at, button=LEFT):
    QTest.mouseClick(canvas.viewport(), button, pos=canvas.show_point(at))


def drag(canvas, start, end):
    view = canvas.viewport()
    QTest.mousePress(view, LEFT, pos=canvas.show_point(start))
    QTest.mouseMove(view, canvas.show_point(end))
    QTest.mouseRelease(view, LEFT, pos=canvas.show_point(end))


@pytest.mark.parametrize("part", range(4))
def test_every_page_opens(window, part):  # noqa: F811
    pictures = shown(window, IMP)
    for ref in list(pictures._book.pages)[part::4]:
        pictures.show_one(ref)
        assert pictures.ref == ref
        assert pictures.colours.number < len(pictures._palette.places)
        assert pictures.canvas.drawing is None or pictures.canvas.isVisible()
    assert not window.session.is_dirty


def test_one_stroke_is_one_step(window):  # noqa: F811
    pictures = shown(window, IMP)
    canvas, session = pictures.canvas, window.session
    pictures.colours.swatches.chosen.emit(5)
    before = bytes(canvas.drawing.pixels)
    drag(canvas, (1, 1), (6, 1))
    assert [canvas.drawing.colour_at(x, 1) for x in range(1, 7)] == [5] * 6
    assert session.undo_name == "Draw"
    assert pictures.restore.isEnabled()
    window.undo.trigger()
    assert bytes(canvas.drawing.pixels) == before
    assert session.undo_name is None and not pictures.restore.isEnabled()
    window.redo.trigger()
    assert canvas.drawing.colour_at(3, 1) == 5


def test_a_fast_stroke_has_no_gaps():
    assert line((0, 0), (3, 0)) == [(0, 0), (1, 0), (2, 0), (3, 0)]
    assert len(line((0, 0), (5, -9))) == 10
    assert line((2, 2), (2, 2))[0] == (2, 2)


def test_picking_and_filling(window):  # noqa: F811
    pictures = shown(window, IMP)
    canvas = pictures.canvas
    at = next((x, y) for y in range(32) for x in range(32) if canvas.drawing.colour_at(x, y) == 4)
    click(canvas, at, RIGHT)
    assert canvas.colour == pictures.colours.number == 4
    area = canvas.drawing.area(0, 0)
    pictures.tools.actions()[1].trigger()
    assert canvas.tool == FILL
    click(canvas, (0, 0))
    assert all(canvas.drawing.colour_at(*place) == 4 for place in area)
    pictures.tools.actions()[2].trigger()
    assert canvas.tool == PICK
    window.undo.trigger()
    click(canvas, (0, 0))
    assert canvas.colour == 0


def test_the_row_of_colours_follows_the_mouse(window):  # noqa: F811
    pictures = shown(window, DataRef(TILE_PICTURE, 4))
    canvas = pictures.canvas
    places = {canvas.drawing.row_at(x, 100): (x, 100) for x in range(0, 256, 8)}
    assert len(places) > 1
    for row, at in places.items():
        canvas.hovered.emit(at)
        assert pictures.colours.number == row * 8 + canvas.colour


def test_mixing_a_colour_is_one_step(window):  # noqa: F811
    pictures = shown(window, IMP)
    session, panel = window.session, pictures.colours
    pictures._pick_number(2)
    panel.sliders[0].setValue(3)
    panel.sliders[0].setValue(9)
    panel.spins[2].setValue(20)
    assert pictures._book.colour(pictures._palette, 2) & 31 == 9
    assert pictures._book.colour(pictures._palette, 2) >> 10 == 20
    assert panel.restore.isEnabled()
    panel.restore.click()
    assert session.undo_name == "Restore colours"
    window.undo.trigger()
    window.undo.trigger()
    assert session.undo_name is None


def test_a_colour_of_the_program_is_locked(window):  # noqa: F811
    pictures = shown(window, DataRef(SCREEN_PICTURE, 0))
    pictures._pick_number(1)
    assert not pictures.colours.sliders[0].isEnabled()
    assert "Custom" in pictures.colours.note.text()
    pictures._pick_number(3)
    assert pictures.colours.sliders[0].isEnabled()


def test_lights_have_colours_only(window):  # noqa: F811
    pictures = shown(window, DataRef(LIGHTS, 0))
    assert not pictures.canvas.isVisible() and not pictures.export.isVisible()
    assert pictures.colours.sliders[0].isEnabled()
    pictures.colours.sliders[0].setValue(31)
    assert window.session.changed_tables() == ["towerBlueLight"]


def test_the_map_follows(window):  # noqa: F811
    view = window.view
    view.open_map(0)
    before = view.scene.tiles.colours(0)
    window.pictures.open(DataRef(TILE_PICTURE, view.scene.map.graphics))
    pictures = window.pictures.window
    assert pictures._palette.number == view.scene.map.palette
    pictures._pick_number(9)
    pictures.colours.sliders[0].setValue(31)
    QTest.qWait(300)
    assert view.scene.tiles.colours(0) != before
    window.undo.trigger()
    assert view.scene.tiles.colours(0) == before


def test_other_windows_follow(window):  # noqa: F811
    data = opened(window, DataRef(MONSTER, 0))

    def look():
        return next(t for t in data.form._tables if isinstance(t, MonsterView)).pixmap().toImage()

    before = look()
    assert data.picture.isVisible()
    data.picture.click()
    pictures = window.pictures.window
    assert pictures.ref == IMP
    pictures._pick_number(5)
    pictures.colours.sliders[0].setValue(31)
    QTest.qWait(300)
    assert look() != before
    assert pictures.go.text() == "Show the monster"


def test_links_from_a_spell_and_a_world(window):  # noqa: F811
    data = opened(window, DataRef(SPELL, 0x36))
    data.picture.click()
    assert window.pictures.window.page.name == "Shiva"
    window.view.open_map(513)
    window.view.bottom.world_form.edit_graphics.click()
    assert window.pictures.window.ref == DataRef(WORLD_PICTURE, 1)
    window.pictures.window.show_one(DataRef(TILE_PICTURE, 4))
    window.pictures.window.go.click()
    assert window.view.scene.map.graphics == 4


def test_a_character_opens_in_its_own_colours(window):  # noqa: F811
    window.view.open_map(0)
    window.modes.actions()[1].setChecked(True)
    npcs = [item for item in window.view.scene.map.objects if isinstance(item, Npc)]
    for npc in (npc for npc in npcs if npc.sprite >= 14):
        window.view.show_object(npc)
        window.pictures.open(DataRef(SPRITE_PICTURE, npc.sprite))
        pictures = window.pictures.window
        first = (npc.palette + 4) * 16 + 1
        values = pictures._book.colour_values(pictures._palette)[1:]
        assert list(map(to_rgb, values)) == window.view.scene.sprite_colours[first : first + 7]


def test_the_list(window):  # noqa: F811
    pictures = shown(window, IMP)
    part = pictures.pictures
    assert part.group.currentText() == "Monsters"
    pictures.colours.sliders[1].setValue(30)
    part.group.setCurrentText("Changed")
    part.fill()
    names = [part.list.item(i).text() for i in range(part.list.count())]
    assert "Imp" in names and len(names) < 5
    part.search.setText("nothing like this")
    assert pictures.ref is None and not pictures.export.isEnabled()
    part.search.clear()
    assert pictures.ref is not None
    window.pictures.open(group="Portraits")
    assert part.list.count() == 17


# PNG files


def test_a_png_comes_back_unchanged(window, tmp_path):  # noqa: F811
    pictures = shown(window, IMP)
    for ref in list(pictures._book.pages)[::23]:
        pictures.show_one(ref)
        page = pictures.page
        for view in range(len(page.views)):
            path = tmp_path / "picture.png"
            values = pictures._book.colour_values(pictures._palette)
            write_png(path, pictures._book.drawing(page, view), values)
            image = read_image(path)
            assert image.numbers
            for numbers in (image.numbers, b""):
                again = type(image)(image.width, image.height, image.rgba, numbers, image.table)
                dialog = ImportDialog(pictures._book, page, view, pictures._which, again, pictures)
                assert dialog.result_.is_empty, (ref, view, bool(numbers))
                assert not dialog.ok.isEnabled()
                dialog.deleteLater()


def test_import_with_new_colours(window, tmp_path):  # noqa: F811
    pictures = shown(window, IMP)
    book, page = pictures._book, pictures.page
    image = QImage(32, 32, QImage.Format.Format_ARGB32)
    image.fill(qRgba(0, 0, 0, 0))
    for x in range(8):
        for y in range(8):
            image.setPixel(x, y, qRgb(248, 0, 248))
    path = tmp_path / "new.png"
    image.save(str(path))
    dialog = ImportDialog(book, page, 0, 0, read_image(path), pictures)
    dialog.show()
    assert dialog.keep.isVisible() and "nearest" in dialog.text.text()
    dialog.adapt.click()
    assert dialog.result_.new_colours and "will change" in dialog.text.text()
    dialog.save()
    pictures.refresh()
    assert window.session.undo_name == "Import a picture"
    assert pictures.canvas.drawing.colour_at(20, 20) == 0
    colour = pictures.canvas.drawing.colour_at(3, 3)
    assert book.colour(pictures._palette, colour) == 0x7C1F
    window.session.undo()
    assert not window.session.is_dirty
    dialog.close()


def test_images_that_do_not_fit(window, tmp_path):  # noqa: F811
    pictures = shown(window, IMP)
    path = tmp_path / "small.png"
    QImage(8, 8, QImage.Format.Format_RGB32).save(str(path))
    with pytest.raises(WorkshopError, match="must be 32 by 32"):
        ImportDialog(pictures._book, pictures.page, 0, 0, read_image(path), pictures)
    path.write_bytes(b"nothing")
    with pytest.raises(WorkshopError, match="not an image"):
        read_image(path)
