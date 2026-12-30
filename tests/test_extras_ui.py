"""The new steps, the weather of maps and the counters in the windows."""

import pytest
from PySide6.QtWidgets import QComboBox, QDialog, QPushButton
from test_event_ui import kind, someone, texts, window

from ff4workshop.model.branches import branches
from ff4workshop.services.extras import change_of, weather_of
from ff4workshop.services.step_flow import event_of
from ff4workshop.services.switch_list import COUNTERS
from ff4workshop.ui import event_tools, map_form
from ff4workshop.ui.tile_dialog import TileDialog

__all__ = ["window"]
BARON = 0


@pytest.fixture
def big(window, monkeypatch):
    """The window, with a yes to the question about the ROM. It counts the questions."""
    asked = []
    for place in (event_tools, map_form):
        monkeypatch.setattr(
            place, "ask_expand_for_steps", lambda _, what: asked.append(what) or True
        )
    window.asked = asked
    return window


def widgets(window, kind_):
    form = window.view.event_panel.step
    return [widget for widget in form._body.findChildren(kind_) if widget.isVisible()]


def choose(combo, name):
    combo.setCurrentIndex(combo.findText(name))
    combo.activated.emit(combo.currentIndex())


def test_an_if_with_its_marks(big):
    tools, form = big.view.scripts, big.view.event_panel.step
    someone(big)
    tools.add(kind("if"))
    assert big.asked == ["This step"] and big.session.expanded
    assert tools.spots == ((0, 1),) and form.name.text() == "If"
    assert branches(tools.steps.parts[0])[0].otherwise == 2
    tools.add(kind("wait"))
    found = texts(big.view.drawer.tree)
    assert any("Otherwise" in text for text in found)
    tools.choose(0, ((0, 1),))
    assert form.otherwise.isVisible() and form.otherwise.isChecked()
    form.otherwise.click()
    assert branches(tools.steps.parts[0])[0].otherwise is None
    check = widgets(big, QComboBox)[0]
    for number in range(check.count()):
        choose(widgets(big, QComboBox)[0], check.itemText(number))
        assert form.name.text() == "If" and len(widgets(big, QComboBox)) >= 1
    assert big.asked == ["This step"]
    while big.undo.isEnabled():
        big.undo.trigger()
    assert not big.session.expanded


def test_the_end_of_an_if_is_only_copied_with_its_if(big):
    tools = big.view.scripts
    someone(big)
    tools.add(kind("if"))
    tools.add(kind("wait"))
    keys, hints = [block.key for block in tools.steps.parts[0]], []
    tools.hint.connect(hints.append)
    tools.choose(0, ((0, keys.index("endIf")),))
    tools.duplicate()
    tools.copy()
    assert [block.key for block in tools.steps.parts[0]] == keys and not tools.clipboard
    assert len(hints) == 2 and "together with its If" in hints[0]
    tools.choose(0, ((0, keys.index("wait")), (0, keys.index("endIf"))))
    tools.duplicate()
    assert [block.key for block in tools.steps.parts[0]].count("wait") == keys.count("wait") + 1


def test_saying_no_to_the_big_rom(window, monkeypatch):
    monkeypatch.setattr(event_tools, "ask_expand_for_steps", lambda *_: False)
    someone(window)
    window.view.scripts.add(kind("weather"))
    assert not window.undo.isEnabled() and not window.session.expanded


def test_running_a_new_event_and_opening_it(big):
    tools, form = big.view.scripts, big.view.event_panel.step
    someone(big)
    tools.add(kind("runEvent"))
    assert not form.open_event.isEnabled()
    form.new_event.click()
    data = tools.steps.command(tools.spots[0]).data
    event = event_of(data)
    assert event and form.open_event.isEnabled()
    form.open_event.click()
    assert tools.event == event


def test_the_camera_is_chosen_on_the_map(big, monkeypatch):
    tools = big.view.scripts
    someone(big)
    tools.add(kind("camera"))

    def click(dialog):
        dialog.canvas.clicked.emit(5, 6)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(TileDialog, "exec", click)
    widgets(big, QPushButton)[0].click()
    assert tools.steps.command(tools.spots[0]).data[2:4] == bytes((5, 6))


def test_colours_follow_the_picture(big):
    tools = big.view.scripts
    someone(big)
    tools.add(kind("look"))
    tools.change(bytes((0xFC, 9, 0, 0x20, 5)))
    who, sprite, _ = widgets(big, QComboBox)
    choose(sprite, sprite.itemText(3))
    data = tools.steps.command(tools.spots[0]).data
    assert data[3] == 3 and data[4] == big.session.entries("playerPaletteNumbers")[3][0]


def test_weather_and_arriving(big):
    form = big.view.bottom.map_form
    choose(form.weather, "Rain")
    assert big.asked == ["Weather"] and big.session.expanded
    choose(form.change, "Pixelate")
    assert len(big.asked) == 1
    assert (weather_of(big.session, BARON), change_of(big.session, BARON)) == (1, 2)
    big.undo.trigger()
    assert form.change.currentIndex() == 0 and form.weather.currentText() == "Rain"
    big.undo.trigger()
    assert form.weather.currentIndex() == 0 and not big.session.expanded


def test_the_counters_have_a_page(big):
    big.switches.open(COUNTERS)
    browser = big.switches.window
    browser.unused.setChecked(True)
    assert browser.list.count() == 64
    browser.name.setText("Frogs found")
    browser.name.editingFinished.emit()
    assert browser.list.item(0).text() == "Frogs found"
