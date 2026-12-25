"""What is still being typed, saving that fails, and the ROM size, in the real windows."""

import json
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
from test_ui import window  # noqa: F401

from ff4workshop.model.data_refs import ITEM, DataRef
from ff4workshop.project.session import Session
from ff4workshop.services.switch_list import EVENTS, SWITCHES
from ff4workshop.ui import project_files, tester
from ff4workshop.ui.main_window import MainWindow

CONTROL = Qt.KeyboardModifier.ControlModifier


@pytest.fixture
def saved(window, tmp_path, monkeypatch):  # noqa: F811
    """The path of the project, which is saved and has no changes."""
    path = tmp_path / "mine.ff4proj"
    window.session.save(path)
    window._update()
    yield path
    monkeypatch.setattr(MainWindow, "_may_close", lambda _: True)


def type_in(field, text: str) -> None:
    field.window().activateWindow()
    field.setFocus()
    QApplication.processEvents()
    assert QApplication.focusWidget() is field
    field.selectAll()
    QTest.keyClicks(field, text)


def map_rate(window):  # noqa: F811
    return window.view.bottom.map_form.rate, "9"


def item_attack(window):  # noqa: F811
    window.data.show_one(DataRef(ITEM, 41))
    (data,) = window.data.windows.values()
    return data.form.field("Attack"), "77"


def switch_name(window):  # noqa: F811
    window.switches.open()
    window.switches.window.show_one(SWITCHES, 200)
    return window.switches.window.name, "Found the cat"


@pytest.mark.parametrize("where", [map_rate, item_attack, switch_name])
def test_save_has_what_is_still_being_typed(window, saved, where):  # noqa: F811
    field, text = where(window)
    type_in(field, text)
    assert not Session.open(saved).edits()
    QTest.keyClick(field, Qt.Key.Key_S, CONTROL)
    assert Session.open(saved).edits() and field.text().startswith(text)
    now = window.session.edits()
    window.view.canvas.setFocus()
    QApplication.processEvents()
    assert window.session.edits() == now == Session.open(saved).edits()
    assert not window.isWindowModified()


def test_closing_asks_about_what_is_still_being_typed(window, saved, monkeypatch):  # noqa: F811
    asked = []
    buttons = QMessageBox.StandardButton
    monkeypatch.setattr(
        QMessageBox, "question", lambda *args: asked.append(args[2]) or buttons.Save
    )
    type_in(*map_rate(window))
    window.close()
    assert asked == ["Save the changes to Untitled?"]
    assert Session.open(saved).entries("mapBattleProbability")[0] == b"\x09"


def test_a_test_has_what_is_still_being_typed(window, monkeypatch):  # noqa: F811
    monkeypatch.setattr(MainWindow, "_may_close", lambda _: True)
    monkeypatch.setattr(tester.Tester, "emulator", property(lambda _: Path(sys.executable)))
    started = []
    monkeypatch.setattr(tester, "launch", lambda *_: started.append(window.session.edits()))
    window.view.last_cell = (5, 5)
    field, text = map_rate(window)
    type_in(field, text)
    QTest.keyClick(field, Qt.Key.Key_F5)
    assert started and "mapBattleProbability" in started[0]


def test_another_tab_keeps_a_typed_name(window, monkeypatch):  # noqa: F811
    monkeypatch.setattr(MainWindow, "_may_close", lambda _: True)
    field, text = switch_name(window)
    type_in(field, text)
    browser = window.switches.window
    tabs = browser.tabs
    place = tabs.tabRect([tabs.tabText(i) for i in range(tabs.count())].index(EVENTS)).center()
    QTest.mouseClick(tabs, Qt.MouseButton.LeftButton, pos=place)
    assert browser.scope == EVENTS and window.view.maps.labels.switch(200) == text
    assert window.undo.text() == "&Undo rename switch"
    browser.show_one(SWITCHES, 200)
    assert browser.name.text() == text


def test_a_failed_save_keeps_the_name(window, saved, tmp_path, monkeypatch):  # noqa: F811
    window.session.project.name = "mine"
    monkeypatch.setattr(MainWindow, "_problem", lambda *_: None)
    # A folder with that name cannot become a file.
    (tmp_path / "other.ff4proj").mkdir()
    for name, done in (("other", False), ("third", True)):
        path = tmp_path / f"{name}.ff4proj"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_, p=path: (str(p), ""))
        assert window.save_as() is done
        assert window.session.project.name == (name if done else "mine")
    assert json.loads((tmp_path / "third.ff4proj").read_text("utf-8"))["name"] == "third"


def test_a_cancelled_export_shows_the_new_size(window, monkeypatch):  # noqa: F811
    monkeypatch.setattr(MainWindow, "_may_close", lambda _: True)

    def expand(_, session):
        session.set_expanded(True)
        return True

    monkeypatch.setattr(project_files, "make_room", expand)
    monkeypatch.setattr(project_files, "may_export", lambda *_: False)
    window.export_as_rom()
    assert "2 MB" in window.space.toolTip() and window.undo.text() == "&Undo expand the rom"
