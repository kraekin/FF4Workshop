"""The window, driven without a screen."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ff4workshop.model.maps import Chest, Door, EventTrigger, Npc
from ff4workshop.services.maps import Maps
from ff4workshop.services.scene import Scene
from ff4workshop.ui.kit import setup_app
from ff4workshop.ui.main_window import MainWindow
from ff4workshop.ui.map_picture import MapPicture
from ff4workshop.ui.map_view import EVENTS, OBJECTS


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    folder = str(tmp_path_factory.mktemp("settings"))
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, folder)
    app = QApplication.instance() or QApplication([])
    setup_app(app, org="Test", name="Test")
    return app


@pytest.fixture
def window(app, rom, tmp_path):
    copy = tmp_path / "game.sfc"
    copy.write_bytes(bytes(rom.data))
    window = MainWindow()
    window.show()
    assert window.open_path(copy, 0)
    window.view.canvas.set_animated(False)
    yield window
    window.close()


def click(window, x, y):
    canvas = window.view.canvas
    canvas.show_cell(x, y)
    size = 16 * canvas.zoom
    point = canvas._origin() + QPoint(x * size + size // 2, y * size + size // 2)
    QTest.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=point)
    QApplication.processEvents()


def test_starts_without_a_rom(app):
    window = MainWindow()
    window.show()
    assert window.pages.currentWidget() is window.start
    assert not window.modes.actions()[0].isEnabled()
    window.close()


def test_every_map_can_be_opened(window):
    view = window.view
    for number in range(view.maps.count):
        view.open_map(number)
        assert view.scene.map.number == number
        assert (view.canvas.picture is not None) == view.maps.is_used(number)
        assert view.list.tree.currentItem() is view.list._items[number]
    view.canvas.grab()


def test_clicking_things_shows_them(window, monkeypatch):
    errors = []
    monkeypatch.setattr("sys.excepthook", lambda *error: errors.append(error))
    view = window.view
    click(window, 6, 11)
    assert view.top.palette_view.selected == view.scene.map.layer1[11 * 32 + 6]
    window.modes.actions()[OBJECTS].setChecked(True)
    click(window, 6, 11)
    assert isinstance(view.canvas.selected_object, Door)
    view._cell_double_clicked(6, 11)
    assert view.scene.map.number == 13
    assert view.canvas.selected_cell == (10, 8)
    view.open_map(44)
    window.modes.actions()[EVENTS].setChecked(True)
    click(window, 8, 3)
    assert isinstance(view.canvas.selected_object, Npc)
    assert view.drawer.tree.topLevelItemCount()
    assert not errors


def test_clicking_again_goes_to_the_next_object(window):
    window.view.open_map(44)
    window.modes.actions()[OBJECTS].setChecked(True)
    seen = []
    for _ in range(4):
        click(window, 8, 11)
        seen.append(window.view.canvas.selected_object)
    assert len(set(seen[:3])) == 3
    assert seen[3] == seen[0]


def test_layers_can_be_hidden(app, session):
    maps = Maps(session)
    picture = MapPicture(Scene(maps, maps.get(0)))
    whole = picture.draw()
    for name in ("show_layer1", "show_layer2", "show_characters"):
        setattr(picture, name, False)
        assert picture.draw() != whole
    blank = picture.draw()
    assert blank.pixelColor(0, 0) == blank.pixelColor(300, 300)


def test_searching_the_map_list(window):
    names = window.view.list
    names.search.setText("cid")
    shown = [number for number, item in names._items.items() if not item.isHidden()]
    assert 13 in shown and len(shown) < 20
    names.search.clear()
    assert not any(item.isHidden() for item in names._items.values())


def test_every_kind_of_object_has_a_marker_colour():
    from ff4workshop.ui.map_canvas import MARKER_COLOURS

    assert set(MARKER_COLOURS) == {Chest, Door, EventTrigger, Npc}
