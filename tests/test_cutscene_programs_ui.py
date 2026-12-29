"""The cutscene window with those that have no timeline."""

from threading import current_thread, main_thread

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from test_cutscene_ui import cutscenes, wait  # noqa: F401
from test_data_ui import window  # noqa: F401

from ff4workshop.model.data_refs import CUTSCENE, DataRef
from ff4workshop.services.cutscenes import setting_list as those
from ff4workshop.services.testing import Testing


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
        assert not cutscenes.delete.isEnabled() and cutscenes.delete.text() == "Put back"


def test_changing_one(shown, window, app):  # noqa: F811
    cutscenes = shown(those.TELESCOPE)  # noqa: F811
    film, before = cutscenes.film, picture(cutscenes)
    assert film.player.time == 100 and film.slider.value() == 100
    cutscenes.form.field("From the left").setValue(30)
    assert cutscenes.book.settings["moon_x"] == 30
    wait(app, lambda: not film.is_recording)
    after = picture(cutscenes)
    assert after != before and film.player.time == 100
    assert cutscenes.delete.isEnabled() and cutscenes.list.items.currentItem().toolTip().endswith(
        "changed"
    )
    window._undo()
    wait(app, lambda: not film.is_recording)
    assert picture(cutscenes) == before and not cutscenes.delete.isEnabled()
    window._redo()
    cutscenes.delete.click()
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
    player.play.click()
    assert player.time < 5
    player.set_playing(False)
    cutscenes.film.slider.setValue(150)
    player.play.click()
    assert player.time >= 150


def test_choosing_a_place(shown):
    cutscenes = shown(those.NEAR_BARON)  # noqa: F811
    small = cutscenes.form.table()
    QTest.mouseClick(small, Qt.MouseButton.LeftButton, pos=QPoint(144, 72))
    settings = cutscenes.book.settings
    assert settings["baron_place"] == those.place(128, 64)
    assert cutscenes.form.field("Across").value() == 128
    world = cutscenes.form.field("World")
    world.setCurrentIndex(1)
    world.activated.emit(1)
    assert settings["baron_place"] == those.place(128, 64, 1)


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
