"""The cutscene window with those that have no timeline."""

import os
from threading import current_thread, main_thread

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from test_cutscene_ui import cutscenes, wait  # noqa: F401
from test_data_ui import window  # noqa: F401

from ff4workshop.model.data_refs import CUTSCENE, DataRef
from ff4workshop.services.cutscenes import setting_list as those
from ff4workshop.services.testing import Testing
from ff4workshop.ui.spot_dialog import SpotDialog


@pytest.fixture
def shown(cutscenes, app):  # noqa: F811
    def show(number: int):
        cutscenes.refresh(number)
        wait(app, lambda: not cutscenes.film.is_recording)
        return cutscenes

    return show


def picture(cutscenes) -> bytes:  # noqa: F811
    return bytes(cutscenes.film.view.image.constBits())


def test_all_are_in_the_list(cutscenes):  # noqa: F811
    assert sorted(cutscenes.list.numbers()) == list(range(65))
    for number in range(65):
        cutscenes.show_one(DataRef(CUTSCENE, number))
        assert cutscenes.number == number
        assert cutscenes.has_timeline == (cutscenes.pages.currentWidget() is cutscenes.centre)
        assert cutscenes.copy.isEnabled() == cutscenes.has_timeline
        assert not cutscenes.delete.isEnabled() and not cutscenes.restore.isEnabled()


def test_changing_one(shown, window, app):  # noqa: F811
    cutscenes = shown(those.TELESCOPE)  # noqa: F811
    film = cutscenes.film
    assert film.player.time == 0 == film.slider.value()
    film.slider.setValue(100)
    before = picture(cutscenes)
    cutscenes.form.field("From the left").setValue(30)
    assert cutscenes.book.settings["moon_x"] == 30
    wait(app, lambda: not film.is_recording)
    after = picture(cutscenes)
    assert after != before and film.player.time == 100
    assert cutscenes.restore.isEnabled() and cutscenes.list.items.currentItem().toolTip().endswith(
        "changed"
    )
    window._undo()
    wait(app, lambda: not film.is_recording)
    assert picture(cutscenes) == before and not cutscenes.restore.isEnabled()
    window._redo()
    cutscenes.restore.click()
    assert not cutscenes.book.is_changed(those.TELESCOPE)
    wait(app, lambda: not film.is_recording)
    assert picture(cutscenes) == before


def test_playing_and_keys(shown, app):
    cutscenes = shown(those.TELESCOPE)  # noqa: F811
    player = cutscenes.film.player
    QTest.keyClick(cutscenes, Qt.Key.Key_Home)
    assert player.time == 0
    QTest.keyClick(cutscenes, Qt.Key.Key_Period)
    assert player.time == 1 == cutscenes.film.slider.value()
    QTest.keyClick(cutscenes, Qt.Key.Key_Space)
    assert player.playing and not cutscenes.player.playing
    wait(app, lambda: player.time > 20)
    # The keys for objects have nothing to do here.
    QTest.keyClick(cutscenes, Qt.Key.Key_Delete)
    QTest.keyClick(cutscenes, Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier)
    assert not cutscenes.book.session.changed_tables()
    cutscenes.refresh(0)
    assert not player.playing and cutscenes.film.view is not None


def test_play_begins_at_the_start(shown, app):
    cutscenes = shown(those.TELESCOPE)  # noqa: F811
    player = cutscenes.film.player
    assert player.time == 0
    cutscenes.film.slider.setValue(150)
    player.play.click()
    assert player.time >= 150


def answer(monkeypatch, work) -> None:
    """Do something in the large map instead of waiting for a person."""

    def shown_for_a_test(dialog) -> int:
        dialog.show()
        return work(dialog)

    monkeypatch.setattr(SpotDialog, "exec", shown_for_a_test)


def click(canvas, x: int, y: int) -> None:
    point = canvas.cell_rect(x, y).center().toPoint()
    QTest.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=point)


def test_choosing_a_place(shown, monkeypatch):
    cutscenes = shown(those.NEAR_BARON)  # noqa: F811
    small = cutscenes.form.table()

    def choose(dialog) -> int:
        # The large map opens where the small one was clicked.
        assert dialog.canvas.centre_cell() == pytest.approx((128, 64), abs=1)
        assert dialog.place == (102, 158)
        click(dialog.canvas, 128, 64)
        assert "128 across, 64 down" in dialog.where.text()
        return dialog.DialogCode.Accepted

    answer(monkeypatch, choose)
    QTest.mouseClick(small, Qt.MouseButton.LeftButton, pos=QPoint(144, 72))
    settings = cutscenes.book.settings
    assert settings["baron_place"] == those.place(128, 64)
    assert cutscenes.form.field("Across").value() == 128
    world = cutscenes.form.field("World")
    world.setCurrentIndex(1)
    world.activated.emit(1)
    assert settings["baron_place"] == those.place(128, 64, 1)

    def other_world(dialog) -> int:
        assert dialog.world == 1
        dialog.worlds.setCurrentIndex(0)
        dialog.worlds.activated.emit(0)
        return dialog.DialogCode.Accepted

    answer(monkeypatch, other_world)
    cutscenes.form.table().button.click()
    assert settings["baron_place"] == those.place(128, 64, 0)
    answer(monkeypatch, lambda dialog: click(dialog.canvas, 129, 64) or 0)
    cutscenes.form.table().button.click()
    assert settings["baron_place"] == those.place(128, 64, 0)


def test_looking_around_on_the_large_map(shown, monkeypatch):
    cutscenes = shown(those.WHALE_TO_MOON)  # noqa: F811
    seen = []

    def look(dialog) -> int:
        canvas, view = dialog.canvas, dialog.canvas.viewport()
        assert canvas.zoom == 2 and canvas.picture.scene.map.world == 2
        before = canvas.horizontalScrollBar().value()
        middle = view.rect().center()
        QTest.mousePress(view, Qt.MouseButton.LeftButton, pos=middle)
        QTest.mouseMove(view, middle - QPoint(60, 0))
        QTest.mouseRelease(view, Qt.MouseButton.LeftButton, pos=middle - QPoint(60, 0))
        assert canvas.horizontalScrollBar().value() == before + 60
        assert dialog.place == (19, 39)
        QTest.mouseClick(dialog.overview, Qt.MouseButton.LeftButton, pos=QPoint(144, 144))
        assert canvas.centre_cell() == pytest.approx((32, 32), abs=1)
        for button, last in ((dialog.closer, 4), (dialog.farther, 0.25)):
            while button.isEnabled():
                button.click()
            assert canvas.zoom == last
        dialog.back.click()
        seen.append(dialog.grab())
        return dialog.DialogCode.Accepted

    answer(monkeypatch, look)
    cutscenes.form.table().button.click()
    assert seen and not cutscenes.book.session.changed_tables()


def ctrl_z(app) -> None:
    QTest.keyClick(app.focusWidget(), Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)


def test_undo_right_after_changing_a_number(shown, app):
    """The field still has the focus then, and must not keep the keys for itself."""
    cutscenes = shown(those.WALLS_1)  # noqa: F811
    cutscenes.activateWindow()
    settings, field = cutscenes.book.settings, cutscenes.form.field("From the left")
    field.setFocus()
    for text in ("32", "64"):
        field.selectAll()
        QTest.keyClicks(field, text)
        QTest.keyClick(field, Qt.Key.Key_Return)
    QTest.keyClick(field, Qt.Key.Key_Up)
    assert settings["walls_1_x"] == 80 and app.focusWidget() is field
    values = []
    while cutscenes.book.is_changed(cutscenes.number):
        ctrl_z(app)
        values.append(settings["walls_1_x"])
    assert values == [64, 32, 0] and field.value() == 0
    cutscenes.footer.redo.click()
    assert settings["walls_1_x"] == 32 and "Ctrl+Z" in cutscenes.footer.undo.toolTip()
    # Letters that are still being typed are undone by the field.
    field.setFocus()
    field.selectAll()
    QTest.keyClicks(field, "7")
    ctrl_z(app)
    assert settings["walls_1_x"] == 32


def test_going_back_to_one_original_value(shown):
    cutscenes = shown(those.WALLS_2)  # noqa: F811
    form, settings = cutscenes.form, cutscenes.book.settings
    before = {entry.name: entry.get() for entry in form._entries}
    assert all(field.reset.isHidden() for field in form._fields)
    for name in ("From the left", "From the top"):
        form.field(name).setValue(form.field(name).value() + 32)
    across = form.field("From the left")
    assert not across.reset.isHidden() and str(before["From the left"]) in across.reset.toolTip()
    across.reset.click()
    now = {entry.name: entry.get() for entry in form._entries}
    assert now == before | {"From the top": before["From the top"] + 32}
    assert across.reset.isHidden() and not form.field("From the top").reset.isHidden()
    cutscenes.footer.undo.click()
    assert settings["walls_2_x"] == before["From the left"] + 32
    cutscenes.restore.click()
    assert {entry.name: entry.get() for entry in form._entries} == before
    cutscenes.footer.undo.click()
    assert settings["walls_2_x"] == before["From the left"] + 32


def test_every_value_can_go_back(cutscenes):  # noqa: F811
    book = cutscenes.book
    for number in (*book.full_screen, *book.others):
        cutscenes.refresh(number)
        for entry in cutscenes.form._entries:
            assert entry.original == entry.get(), (number, entry.name)


def test_angles(shown):
    cutscenes = shown(those.PLANETS_2)  # noqa: F811
    field = cutscenes.form.field("Starts at", "The Earth")
    assert field.value() == 180
    seen = []
    for _ in range(4):
        field.stepUp()
        seen.append(field.value())
    assert seen == sorted(set(seen)) and seen[0] > 180
    field.setValue(359)
    assert cutscenes.book.settings["earth_start"] % 4 == 0


def test_every_form(cutscenes):  # noqa: F811
    """All values are inside of what their fields can show."""
    book = cutscenes.book
    for number in (*book.full_screen, *book.others):
        cutscenes.refresh(number)
        for entry, field in zip(cutscenes.form._entries, cutscenes.form._fields, strict=True):
            value = getattr(field, "value", getattr(field, "currentData", None))
            if entry.shape in ("number", "choice"):
                assert value() == entry.get(), (number, entry.name)
    assert not book.session.changed_tables()


def test_ones_without_a_picture(shown):
    cutscenes = shown(those.QUIETER)  # noqa: F811
    assert "no picture" in cutscenes.film.view.text
    assert not cutscenes.film.player.isVisible() and cutscenes.try_it.isEnabled()


def test_clicking_does_not_move_the_list(cutscenes, app):  # noqa: F811
    items = cutscenes.list.items
    bar = items.verticalScrollBar()
    app.processEvents()
    for place in (0, bar.maximum() // 3, bar.maximum()):
        bar.setValue(place)
        app.processEvents()
        for y in (60, 150, 90):
            number = items.itemAt(QPoint(40, y)).data(Qt.ItemDataRole.UserRole)
            QTest.mouseClick(items.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(40, y))
            app.processEvents()
            assert bar.value() == place
            if number is not None:
                assert items.itemAt(QPoint(40, y)) is items.currentItem()
                assert cutscenes.number == number


def test_a_new_one_leaves_the_list_where_it_is(cutscenes, app):  # noqa: F811
    items = cutscenes.list.items
    bar = items.verticalScrollBar()
    cutscenes.refresh(those.CREDITS)
    app.processEvents()
    place = bar.value()
    assert place > 0
    cutscenes.book.new()
    cutscenes.refresh()
    app.processEvents()
    assert bar.value() == place and items.currentItem().text() == "The end credits"


def test_clicking_fast_does_not_wait_for_previews(shown, app, monkeypatch):
    """Only the last one is made, and not by the thread that draws the window."""
    cutscenes = shown(those.TELESCOPE)  # noqa: F811
    made, build = [], Testing.cutscene

    def watched(self, options, number, *rest):
        made.append((number, current_thread() is main_thread()))
        return build(self, options, number, *rest)

    monkeypatch.setattr(Testing, "cutscene", watched)
    rows = cutscenes.list._rows
    for number in (those.TENT, those.PROPHECY, 3, those.SHIP, those.NEAR_BARON):
        cutscenes.list.items.setCurrentItem(rows[number])
        app.processEvents()
    wait(app, lambda: not cutscenes.film.is_recording)
    assert made == [(those.NEAR_BARON, False)]
    assert cutscenes.film.view.image.width() and cutscenes.number == those.NEAR_BARON
    # One that was made already is there at once, and an edit makes a new one.
    cutscenes.refresh(those.TELESCOPE)
    wait(app, lambda: not cutscenes.film.is_recording)
    assert len(made) == 1 and picture(cutscenes)
    cutscenes.form.field("From the left").setValue(30)
    wait(app, lambda: not cutscenes.film.is_recording)
    assert made[1:] == [(those.TELESCOPE, False)]
