"""The About window, with and without a ROM."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ff4workshop import __version__
from ff4workshop.errors import DataError
from ff4workshop.services.credits import (
    ARRIVING,
    LEAVING,
    PAGES,
    PAUSE,
    SHIPS,
    CreditPictures,
    Parade,
)
from ff4workshop.ui.about_stage import SIZE, ZOOM, DayStage, NightStage
from ff4workshop.ui.about_window import AboutWindow
from ff4workshop.ui.listening import listener
from ff4workshop.ui.main_window import MainWindow


@pytest.fixture
def opened(app):
    windows = []

    def show(session=None):
        windows.append(AboutWindow(session))
        windows[-1].show()
        return windows[-1]

    yield show
    for window in windows:
        window.close()


def test_every_box_comes_in_waits_and_leaves_on_the_other_side():
    parade = Parade()
    for page in range(len(PAGES)):
        assert parade.page == page and abs(parade.place) == 1
        came_from, places = parade.place, []
        for _ in range(ARRIVING + parade.reading + LEAVING):
            places.append(parade.place)
            parade.advance(1)
        assert places == sorted(places, reverse=came_from > 0)
        assert places.count(0) >= parade.reading and parade.place == -came_from
        parade.advance(PAUSE)
    assert parade.page == 0 and parade.place == -1


def test_a_hurry_sends_the_box_away_and_then_brings_the_next():
    parade = Parade()
    for page in range(len(PAGES)):
        parade.advance(ARRIVING // 2)
        parade.hurry()
        assert parade.time == ARRIVING // 2
        parade.advance(ARRIVING)
        parade.hurry()
        assert parade.page == page and parade.place == 0
        parade.advance(1)
        assert parade.place != 0
        parade.hurry()
        assert parade.page == (page + 1) % len(PAGES) and abs(parade.place) == 1


def test_every_page_has_its_own_ship_that_turns(session):
    pictures, seen = CreditPictures(session), set()
    assert len(SHIPS) == len(PAGES)
    for page in range(len(PAGES)):
        right, left = pictures.ship(page, True, 0), pictures.ship(page, False, 0)
        rows = [left.pixels[at : at + left.width] for at in range(0, len(left.pixels), left.width)]
        assert any(left.pixels) and right.pixels == b"".join(row[::-1] for row in rows)
        seen.add((left.pixels, tuple(left.colours)))
    assert len(seen) == len(PAGES)
    assert pictures.ship(0, True, 0) != pictures.ship(0, True, 2)


def test_the_boxes_fit_the_window(session):
    pictures = CreditPictures(session)
    for page in PAGES:
        box = pictures.box(page)
        assert box.width * ZOOM < SIZE.width() and len(box.pixels) == box.width * box.height


def test_without_a_rom_it_shows_the_night(opened):
    window = opened()
    assert isinstance(window.stage, NightStage)
    window.stage.advance(30)
    assert not window.grab().isNull()


def test_with_a_rom_it_shows_the_ships_of_the_game(opened, session):
    stage = opened(session).stage
    assert isinstance(stage, DayStage)
    pictures = []
    for frames in (0, ARRIVING, 40):
        stage.advance(frames)
        pictures.append(stage.grab().toImage())
    assert pictures[0] != pictures[1] != pictures[2]


def test_everyone_is_credited(opened):
    window = opened()
    said = window.stage.accessibleDescription()
    assert "everything8215" in said and "ff4kster" in said and "pinkpuff" in said
    assert "Kraekin" in said
    for link in ("everything8215/ff4", "pinkpuff/ff4kster", "gpl-3.0"):
        assert link in window.links.text()
    labels = " ".join(label.text() for label in window.findChildren(type(window.links)))
    assert __version__ in labels and "Square Enix" in labels


def test_a_click_or_space_sends_the_ship_on(opened):
    stage = opened().stage
    stage.advance(ARRIVING)
    QTest.mouseClick(stage, Qt.MouseButton.LeftButton)
    stage.advance(1)
    QTest.mouseClick(stage, Qt.MouseButton.LeftButton)
    assert stage.parade.page == 1
    stage.advance(ARRIVING)
    QTest.keyClick(stage, Qt.Key.Key_Space)
    stage.advance(1)
    QTest.keyClick(stage, Qt.Key.Key_Space)
    assert stage.parade.page == 2


def test_closing_stops_the_ships_and_the_song(opened, session):
    window = opened(session)
    window.listen.click()
    assert listener().player.is_playing
    window.close()
    QApplication.processEvents()
    time = window.stage.time
    QTest.qWait(60)
    assert window.stage.time == time and not listener().player.is_playing


def test_damaged_graphics_still_open_the_window(opened, session, monkeypatch):
    def broken(self, session):
        raise DataError("damaged")

    monkeypatch.setattr(CreditPictures, "__init__", broken)
    assert isinstance(opened(session).stage, NightStage)


def test_the_help_menu_opens_it(app):
    window, seen = MainWindow(), []

    def look():
        about = QApplication.activeModalWidget()
        seen.append(type(about))
        about.close_.click()

    QTimer.singleShot(50, look)
    window._about()
    assert seen == [AboutWindow]
    window.close()
