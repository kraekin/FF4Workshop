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
from ff4workshop.ui.data_tool import SPELLS
from ff4workshop.ui.formation_view import MonsterView
from ff4workshop.ui.picture_files import ImportDialog, read_image, write_png
from ff4workshop.ui.pixel_tools import Tool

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
    for ref in list(pictures.book.pages)[part::4]:
        pictures.show_one(ref)
        assert pictures.ref == ref
        assert pictures.colours.number < len(pictures.colouring.palette.places)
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
    assert pictures.acts.restore.isEnabled()
    window.undo.trigger()
    assert bytes(canvas.drawing.pixels) == before
    assert session.undo_name is None and not pictures.acts.restore.isEnabled()
    window.redo.trigger()
    assert canvas.drawing.colour_at(3, 1) == 5


def test_picking_and_filling(window):  # noqa: F811
    pictures = shown(window, IMP)
    canvas, tools = pictures.canvas, pictures.tools
    at = next((x, y) for y in range(32) for x in range(32) if canvas.drawing.colour_at(x, y) == 4)
    click(canvas, at, RIGHT)
    assert tools.colour == pictures.colours.number == 4
    area = canvas.drawing.area(0, 0)
    pictures.column.actions_[Tool.FILL].trigger()
    assert tools.tool is Tool.FILL
    click(canvas, (0, 0))
    assert all(canvas.drawing.colour_at(*place) == 4 for place in area)
    window.undo.trigger()
    pictures.column.actions_[Tool.PICK].trigger()
    click(canvas, (0, 0))
    assert tools.colour == 0 and tools.tool is Tool.FILL


def test_the_chosen_colour_stays_until_it_is_used(window):  # noqa: F811
    pictures = shown(window, DataRef(TILE_PICTURE, 4))
    canvas = pictures.canvas
    places = {canvas.drawing.row_at(x, 100): (x, 100) for x in range(0, 128, 8)}
    assert len(places) > 1
    pictures.colouring.pick(3)
    for row, at in places.items():
        canvas.hovered.emit(at)
        assert pictures.colours.number == 3
        assert pictures.colours.swatches._marked == row
    row, at = max(places.items())
    click(canvas, at)
    assert pictures.colours.number == row * 8 + 3 and canvas.drawing.colour_at(*at) == 3


def test_mixing_a_colour_is_one_step(window):  # noqa: F811
    pictures = shown(window, IMP)
    session, panel = window.session, pictures.colours
    pictures.colouring.pick(2)
    panel.mixer.spins[0].setValue(3)
    panel.mixer.spins[0].setValue(9)
    panel.mixer.spins[2].setValue(20)
    assert pictures.book.colour(pictures.colouring.palette, 2) & 31 == 9
    assert pictures.book.colour(pictures.colouring.palette, 2) >> 10 == 20
    assert panel.restore.isEnabled()
    panel.restore.click()
    assert session.undo_name == "Restore colours"
    window.undo.trigger()
    window.undo.trigger()
    assert session.undo_name is None


def test_a_colour_of_the_program_is_locked(window):  # noqa: F811
    pictures = shown(window, DataRef(SCREEN_PICTURE, 0))
    pictures.colouring.pick(1)
    assert not pictures.colours.mixer.spins[0].isEnabled()
    assert "Custom" in pictures.colours.note.text()
    pictures.colouring.pick(3)
    assert pictures.colours.mixer.spins[0].isEnabled()


def test_lights_have_colours_only(window):  # noqa: F811
    pictures = shown(window, DataRef(LIGHTS, 0))
    assert not pictures.canvas.isVisible() and not pictures.top.file.isVisible()
    assert pictures.colours.mixer.spins[0].isEnabled()
    pictures.colours.mixer.spins[0].setValue(31)
    assert window.session.changed_tables() == ["towerBlueLight"]


def test_the_map_follows(window):  # noqa: F811
    view = window.view
    view.open_map(0)
    before = view.scene.tiles.colours(0)
    window.pictures.open(DataRef(TILE_PICTURE, view.scene.map.graphics))
    pictures = window.pictures.window
    assert pictures.colouring.palette.number == view.scene.map.palette
    pictures.colouring.pick(9)
    pictures.colours.mixer.spins[0].setValue(31)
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
    pictures.colouring.pick(5)
    pictures.colours.mixer.spins[0].setValue(31)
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
        values = pictures.book.colour_values(pictures.colouring.palette)[1:]
        assert list(map(to_rgb, values)) == window.view.scene.sprite_colours[first : first + 7]


def test_the_list(window):  # noqa: F811
    pictures = shown(window, IMP)
    part = pictures.pictures
    assert part.group.currentText() == "Monsters"
    pictures.colours.mixer.spins[1].setValue(30)
    part.group.setCurrentText("Changed")
    part.fill()
    names = [part.list.item(i).text() for i in range(part.list.count())]
    assert "Imp" in names and len(names) < 5
    part.search.setText("nothing like this")
    assert pictures.ref is None and not pictures.canvas.isEnabled()
    part.search.clear()
    assert pictures.ref is not None
    window.pictures.open(group="Portraits")
    assert part.list.count() == 17


# PNG files


def test_a_png_comes_back_unchanged(window, tmp_path):  # noqa: F811
    pictures = shown(window, IMP)
    for ref in list(pictures.book.pages)[::23]:
        pictures.show_one(ref)
        page = pictures.page
        for view in range(len(page.views)):
            path = tmp_path / "picture.png"
            values = pictures.book.colour_values(pictures.colouring.palette)
            write_png(path, pictures.book.drawing(page, view), values)
            image = read_image(path)
            assert image.numbers
            for numbers in (image.numbers, b""):
                again = type(image)(image.width, image.height, image.rgba, numbers, image.table)
                dialog = ImportDialog(
                    pictures.book, page, view, pictures.colouring.which, again, pictures
                )
                assert dialog.result_.is_empty, (ref, view, bool(numbers))
                assert not dialog.ok.isEnabled()
                dialog.deleteLater()


def test_import_with_new_colours(window, tmp_path):  # noqa: F811
    pictures = shown(window, IMP)
    book, page = pictures.book, pictures.page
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
    assert book.colour(pictures.colouring.palette, colour) == 0x7C1F
    window.session.undo()
    assert not window.session.is_dirty
    dialog.close()


def test_images_that_do_not_fit(window, tmp_path):  # noqa: F811
    pictures = shown(window, IMP)
    path = tmp_path / "small.png"
    QImage(8, 8, QImage.Format.Format_RGB32).save(str(path))
    with pytest.raises(WorkshopError, match="must be 32 by 32"):
        ImportDialog(pictures.book, pictures.page, 0, 0, read_image(path), pictures)
    path.write_bytes(b"nothing")
    with pytest.raises(WorkshopError, match="not an image"):
        read_image(path)


def test_the_list_stays_in_place_after_a_change(window, app):  # noqa: F811
    lists = shown(window, IMP).pictures.list, opened(window, DataRef(SPELL, 1)).list
    for names, again in zip(
        lists, (window.pictures.window, window.data.windows[SPELLS]), strict=True
    ):
        bar = names.verticalScrollBar()
        bar.setValue(bar.maximum() // 2)
        names.setCurrentItem(names.itemAt(20, 80))
        app.processEvents()
        place = bar.value()
        again.refresh()
        app.processEvents()
        assert bar.value() == place > 0
