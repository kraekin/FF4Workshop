"""The About window, with and without a ROM."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ff4workshop import __version__
from ff4workshop.errors import DataError
from ff4workshop.model.maps import Facing
from ff4workshop.services.flight import (
    PAGES,
    ROUTE,
    START,
    STEERING,
    WORLD_SIZE,
    Course,
    Flight,
    letter_count,
)
from ff4workshop.services.text_layout import COLUMNS, ROWS
from ff4workshop.ui.about_stage import FlightStage, NightStage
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


def test_the_pages_fit_the_window():
    for page in (*PAGES, STEERING):
        assert len(page) <= ROWS and all(len(row) <= COLUMNS for row in page)


def test_the_route_comes_back_to_where_it_began():
    course = Course()
    course.advance(sum(tiles for _, tiles in ROUTE) * 16)
    assert (course.x, course.y) == START and course.facing is ROUTE[0][0]


def test_steering_leaves_the_route_and_goes_around_the_world():
    course = Course()
    course.steer(Facing.LEFT)
    course.advance(WORLD_SIZE // 2)
    assert (course.x, course.y) == START and course.facing is Facing.LEFT
    course.advance(START[0])
    assert 0 <= course.x < WORLD_SIZE and course.y == START[1]


def test_the_ship_turns_with_its_course(session):
    flight = Flight(session)
    ships = {}
    for facing in Facing:
        flight.course.steer(facing)
        ships[facing] = flight.ship(0)
        assert len(ships[facing]) == 256 and any(ships[facing])
        assert flight.ship(4) != ships[facing] == flight.ship(8)
    assert len(set(ships.values())) == 4
    rows = [ships[Facing.LEFT][at : at + 16][::-1] for at in range(0, 256, 16)]
    assert ships[Facing.RIGHT] == b"".join(rows)


def test_the_window_fills_letter_by_letter(session):
    flight = Flight(session)
    for page in (*PAGES, STEERING):
        full = letter_count(page)
        seen = [flight.window(page, count)[0] for count in range(full + 2)]
        assert len(set(seen)) == full + 1 and seen[-1] == seen[-2]


def test_without_a_rom_it_shows_the_night(opened):
    window = opened()
    assert isinstance(window.stage, NightStage)
    window.stage.advance(30)
    assert not window.grab().isNull()


def test_everyone_is_credited(opened):
    window = opened()
    said = window.stage.accessibleDescription()
    assert "everything8215" in said and "ff4kster" in said and "pinkpuff" in said
    for link in ("everything8215/ff4", "pinkpuff/ff4kster", "gpl-3.0"):
        assert link in window.links.text()
    labels = " ".join(label.text() for label in window.findChildren(type(window.links)))
    assert __version__ in labels and "Square Enix" in labels


def test_with_a_rom_the_arrow_keys_fly_the_ship(opened, session):
    window = opened(session)
    stage = window.stage
    assert isinstance(stage, FlightStage) and STEERING in stage.pages
    QTest.keyClick(stage, Qt.Key.Key_Right)
    course = stage.flight.course
    before = course.x
    stage.advance(5)
    assert course.steered and course.facing is Facing.RIGHT and course.x == before + 10
    course.x = course.y = 0
    assert not stage.grab().isNull()


def test_a_click_shows_the_rest_and_then_the_next_page(opened):
    stage = opened().stage
    stage.show_page(0)
    QTest.mouseClick(stage, Qt.MouseButton.LeftButton)
    assert stage.page == 0 and stage.letters == letter_count(PAGES[0])
    QTest.mouseClick(stage, Qt.MouseButton.LeftButton)
    assert stage.page == 1
    stage.show_page(len(PAGES))
    assert stage.page == 0


def test_closing_stops_the_flight_and_the_song(opened, session):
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

    monkeypatch.setattr(Flight, "__init__", broken)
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
