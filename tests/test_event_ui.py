"""The script drawer, its forms, its own window and the switch browser."""

import pytest
from PySide6.QtWidgets import QInputDialog, QMessageBox, QSpinBox

from ff4workshop.model.maps import FIRST_WORLD_MAP, EventTrigger, GameTrigger, Npc
from ff4workshop.model.scripts import Choice
from ff4workshop.model.texts import TextRef
from ff4workshop.services.step_kinds import KINDS
from ff4workshop.services.switch_list import CHARACTERS, EVENTS, SWITCHES
from ff4workshop.ui import event_tools, map_view
from ff4workshop.ui.main_window import MainWindow
from ff4workshop.ui.shared_question import EVERYWHERE, SEPARATE

BARON, SALOON = 0, 34


@pytest.fixture
def window(app, rom, monkeypatch):
    errors = []
    monkeypatch.setattr("sys.excepthook", lambda *error: errors.append(error))
    monkeypatch.setattr(QMessageBox, "exec", lambda box: pytest.fail(box.text()))
    monkeypatch.setattr(event_tools, "ask_shared_event", lambda *_, **__: EVERYWHERE)
    monkeypatch.setattr(event_tools, "ask_shared_choices", lambda *_, **__: EVERYWHERE)
    window = MainWindow()
    window.show()
    assert window.open_path(rom.path, BARON)
    window.modes.actions()[map_view.EVENTS].setChecked(True)
    yield window
    window.session = None
    window.close()
    assert not errors


def someone(window, test=lambda script: True):
    """Choose a character of this map, and the first step of what they do."""
    view = window.view
    script = next(
        s for s in view.events.on_map(view.scene.map)
        if isinstance(s.source, Npc) and s.clauses and s.clauses[0].event and test(s)
    )  # fmt: skip
    view.show_object(script.source)
    view.scripts.choose(0, ((0, 0),))
    return script


def open_shared(window):
    """Choose a character that is on one map only, but whose event runs in other places too."""
    view, editor = window.view, window.view.scripts.editor
    for number in range(256):
        if not view.maps.is_used(number):
            continue
        for script in view.events.on_map(view.maps.get(number)):
            item = script.source
            if not isinstance(item, Npc) or editor.sharers(number, item) or not script.clauses:
                continue
            event = script.clauses[0].event
            if event and editor.others_that_run(event, number, item):
                view.open_map(number)
                view.show_object(item)
                view.scripts.choose(0, ((0, 0),))
                return script
    raise AssertionError("There is no such character")


def texts(tree):
    found, rows = [], [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
    while rows:
        row = rows.pop(0)
        found.append(row.text(0))
        rows = [row.child(i) for i in range(row.childCount())] + rows
    return found


def kind(name):
    return next(kind for kind in KINDS if kind.id == name)


def data(window):
    return window.session.entries("eventScript")[window.view.scripts.event]


def test_adding_changing_and_undoing(window):
    tools, drawer, form = window.view.scripts, window.view.drawer, window.view.event_panel.step
    someone(window)
    before = data(window)
    tools.add(kind("wait"))
    assert len(data(window)) == len(before) + 2 and tools.spots == ((0, 1),)
    assert form.isVisible() and form.name.text() == kind("wait").name
    assert any("Wait" in text for text in texts(drawer.tree))
    drawer.up.click()
    assert tools.spots == ((0, 0),) and not drawer.up.isEnabled()
    drawer.delete.click()
    assert data(window) == before
    window.undo.trigger()
    window.undo.trigger()
    window.undo.trigger()
    assert data(window) == before and not window.undo.isEnabled()
    assert window.view.scripts.source is not None


def test_every_kind_of_step_can_be_added_and_shown(window, monkeypatch):
    monkeypatch.setattr(event_tools.EventTools, "_ask_place", lambda self, data: data)
    monkeypatch.setattr(event_tools, "ask_expand_for_steps", lambda *_: True)
    tools, form = window.view.scripts, window.view.event_panel.step
    someone(window)
    for each in KINDS:
        if each.id == "unknown":
            continue
        tools.add(each)
        assert form.isVisible() and form.name.text() == each.name, each.id
    count = len(window.session.undo_name or "")
    assert count
    while window.undo.isEnabled():
        window.undo.trigger()


def test_copy_and_paste_between_scripts(window):
    tools = window.view.scripts
    first = someone(window)
    tools.choose(0, ((0, 0),))
    tools.copy()
    size = tools.clipboard[0].data
    second = someone(window, lambda s: s.source.number != first.source.number)
    assert second.source != first.source
    before = data(window)
    tools.paste()
    assert len(data(window)) == len(before) + len(size)
    tools.duplicate()
    assert len(data(window)) == len(before) + 2 * len(size)


def test_a_copy_only_for_this_one(window, monkeypatch):
    """Changing a shared event for one character only leaves the others alone."""
    monkeypatch.setattr(event_tools, "ask_shared_event", lambda *_, **__: SEPARATE)
    tools = window.view.scripts
    script = open_shared(window)
    old, before = tools.event, data(window)
    tools.add(kind("wait"))
    assert tools.event != old and window.session.entries("eventScript")[old] == before
    assert tools.event in (64, 75, 76)
    window.undo.trigger()
    assert tools.event == old and tools.source.number == script.source.number


def test_cancel_changes_nothing(window, monkeypatch):
    monkeypatch.setattr(event_tools, "ask_shared_event", lambda *_, **__: None)
    tools = window.view.scripts
    open_shared(window)
    tools.add(kind("wait"))
    assert not window.undo.isEnabled()


def test_conditions(window):
    tools, form = window.view.scripts, window.view.event_panel.clause
    script = someone(window, lambda s: len(s.clauses) == 1)
    number = script.source.number
    tools.choose(0, ())
    form.add_case.click()
    read = tools.editor.choices
    assert len(read(tools.source)) == 2 and read(tools.source)[0].conditions
    form.add.click()
    assert len(read(tools.source)[0].conditions) == 2
    tools.set_conditions([(5, True)])
    assert read(tools.source)[0].conditions == ((5, True),)
    assert "Obtained Key to Baron is on" in texts(window.view.drawer.tree)[0]
    tools.delete_case()
    assert len(read(tools.source)) == 1 and tools.source.number == number


def test_what_the_game_runs_by_itself(window, browser):
    """It has no place on a map, but its conditions, cases and events can all be changed."""
    view, tools = window.view, window.view.scripts
    browser.show_one(EVENTS, 139)
    browser.uses.setCurrentItem(None)
    browser.go.click()
    assert view.scene.map.number == FIRST_WORLD_MAP + 1 and tools.source == GameTrigger(47)
    form, drawer = view.event_panel.clause, view.drawer
    assert tools.event == 139 and len(form.rows) == 2 and not drawer.beside.isVisible()
    assert view.top.scripts.currentItem().text(0) == "Flying over the underground"
    form.rows[1].remove.click()
    assert tools.editor.choices(tools.source)[0] == Choice(139, ((7, False),))
    form.add_case.click()
    tools.set_event(5)
    tools.choose(1, ())
    form.copy.click()
    tools.add(kind("wait"))
    assert [c.event == 139 for c in tools.editor.choices(tools.source)] == [False] * 3
    assert tools.source == GameTrigger(47) and len(view.top.scripts.selectedItems()) == 1
    while window.undo.isEnabled():
        window.undo.trigger()
    assert not window.session.is_dirty and tools.source == GameTrigger(47)
    for number, count in ((FIRST_WORLD_MAP, 3), (FIRST_WORLD_MAP + 2, 2), (BARON, 0)):
        view.open_map(number)
        assert len(view.events.by_the_game(number)) == count
        assert ("Run by the game itself" in texts(view.top.scripts)) == bool(count)
    view.open_map(FIRST_WORLD_MAP)
    window.switches.open_event(228)
    assert tools.source == GameTrigger(82) and "Runs when the Big Whale lands." in form.when.text()


def test_another_event_and_names(window, monkeypatch):
    tools = window.view.scripts
    someone(window)
    tools.choose(0, ())
    tools.set_event(5)
    assert tools.event == 5
    monkeypatch.setattr(QInputDialog, "exec", lambda self: self.setTextValue("Lost cat") or 1)
    tools.rename()
    assert any("Lost cat" in text for text in texts(window.view.drawer.tree))
    assert window.view.event_panel.clause.name.text() == "Lost cat"
    window.undo.trigger()
    assert not any("Lost cat" in text for text in texts(window.view.drawer.tree))


def test_a_new_event_can_need_the_big_rom(window, monkeypatch):
    asked = []
    monkeypatch.setattr(event_tools, "ask_expand", lambda *_, **__: asked.append(1) or True)
    tools = window.view.scripts
    someone(window)
    tools.choose(0, ())
    for _ in range(4):
        tools.add_case()
        tools.new_event()
        tools.add(kind("wait"))
        tools.choose(tools.clause, ())
    assert asked == [1] and window.session.expanded and tools.event == 256


def test_the_path_on_the_map(window):
    view, tools = window.view, window.view.scripts
    script = someone(window)
    tools.add(kind("action"))
    (walk,) = tools.walks()
    assert view.canvas._walks == (walk,) or list(view.canvas._walks) == [walk]
    assert view.canvas.selected_object == tools.source and script.source.number
    window.modes.actions()[map_view.TILES].setChecked(True)
    assert not view.drawer.isVisible() and not view.event_panel.isVisible()
    window.modes.actions()[map_view.EVENTS].setChecked(True)
    assert view.drawer.isVisible()


def test_its_own_window(window):
    view = window.view
    someone(window)
    view.drawer.own_window.click()
    other = view.script_place.window
    assert view.drawer.window() is other and view.event_panel.window() is other
    assert other.isVisible() and view.event_panel.isVisible() and view.details.isVisible()
    before = data(window)
    view.scripts.add(kind("wait"))
    assert data(window) != before and window.undo in other.actions()
    window.modes.actions()[map_view.TILES].setChecked(True)
    assert not other.isVisible()
    window.modes.actions()[map_view.EVENTS].setChecked(True)
    assert other.isVisible()
    assert not view.event_panel.step.isVisible()
    someone(window)
    assert view.event_panel.step.isVisible()
    other.close()
    assert view.script_place.window is None
    assert view.drawer.window() is window and view.event_panel.window() is window
    assert view.bottom.currentWidget() is view.event_panel and view.event_panel.isVisible()
    assert view.drawer.isVisible()


@pytest.fixture
def browser(window):
    window.switches.open()
    return window.switches.window


def test_finding_a_switch(window, browser):
    browser.search.setText("key baron")
    assert browser.list.count() == 1 and browser.number == 5
    rows = texts(browser.uses)
    assert "Turned on by" in rows and "Decides" in rows
    group = browser.uses.topLevelItem(0)
    browser.uses.setCurrentItem(group.child(0))
    assert browser.go.isEnabled()
    browser.go.click()
    view = window.view
    assert view.scripts.script is not None and view.scripts.event
    places = [use.place for use in window.view.scripts.editor.uses.of_switch(5).on]
    assert (view.scene.map.number, view.scripts.source.x, view.scripts.source.y) in places


def test_naming_and_starting(window, browser):
    browser.show_one(SWITCHES, 200)
    assert browser.number == 200
    browser.name.setText("Found the cat")
    browser.name.editingFinished.emit()
    assert browser.list.currentItem().text() == "Found the cat"
    assert not browser.start.isChecked()
    browser.start.click()
    assert window.view.scripts.editor.is_on_at_start(200)
    window.undo.trigger()
    window.undo.trigger()
    assert browser.number == 200 and browser.name.text() == "Switch 200"
    assert not browser.start.isChecked() and not window.undo.isEnabled()


def test_characters_and_events(window, browser):
    rows = window.view.scripts.editor
    npc = next(o for o in window.view.scene.map.objects if isinstance(o, Npc))
    browser.show_one(CHARACTERS, npc.number)
    shown = rows.is_shown_at_start(npc.number)
    assert browser.start.isChecked() == shown
    browser.start.click()
    assert rows.is_shown_at_start(npc.number) != shown
    browser.show_one(EVENTS, 16)
    assert not browser.start.isVisible()
    browser.uses.setCurrentItem(None)
    browser.go.click()
    tools = window.view.scripts
    assert tools.event == 16 and tools.source is None
    before = data(window)
    tools.choose(0, ((0, 0),))
    tools.add(kind("wait"))
    assert data(window) != before and tools.source is None and tools.event == 16
    window.undo.trigger()
    assert data(window) == before


def test_a_tile_without_an_event_can_get_one(window):
    view = window.view
    item = view.objects.editor.add(BARON, EventTrigger, 5, 5)
    view.reload()
    view.show_object(view.objects.editor.find(BARON, item) or item)
    tools = view.scripts
    tools.choose(0, ())
    tools.set_event(5)
    assert tools.editor.choices(tools.source) == (Choice(5),)


def test_deleting_one_of_two_movements(window):
    """The other one is chosen then. The case is not marked while the panel shows a step."""
    from ff4workshop.services.step_kinds import kind_named

    someone(window)
    tools, drawer = window.view.scripts, window.view.drawer
    tools.add(kind_named("action"))
    tools.add(kind_named("action"))
    tools.choose(0, ((0, 1), (0, 2)))
    drawer.actions_["Do these at the same time"].trigger()
    group = drawer.tree.topLevelItem(0).child(1)
    assert group.childCount() == 2
    drawer.tree.setCurrentItem(group.child(1))
    drawer.delete.click()
    left = drawer.tree.topLevelItem(0).child(1)
    assert tools.spots == ((0, 1),) and drawer.tree.selectedItems() == [left]


def test_an_amount_that_is_not_possible(window):
    """Amounts of GP are in hundreds. The field shows what the step gives."""
    someone(window)
    tools = window.view.scripts
    tools.add(next(kind for kind in KINDS if kind.id == "gp"))
    spin = next(w for w in window.view.event_panel.step.findChildren(QSpinBox) if w.isVisible())
    for typed in (120, 1290, 1270):
        spin.lineEdit().setText(str(typed))
        spin.lineEdit().returnPressed.emit()
        spin.interpretText()
        assert spin.value() == tools.steps.command(tools.spots[0]).data[1] * 100
        assert abs(spin.value() - typed) <= 50


def test_the_browser_follows_new_names(window):
    """It names the maps and events that were renamed in other windows."""
    view = window.view
    npc = next(o for o in view.maps.get(SALOON).objects if isinstance(o, Npc))
    window.switches.open(CHARACTERS, npc.number)
    title = view.maps.map_fields["title"].read(window.session.entries("mapProperties")[SALOON])
    window.texts.open(TextRef("mapTitle", title))
    field = window.texts.window.pane.field
    field.selectAll()
    field.insertPlainText("Lost City")
    window.texts.finish_typing()
    assert any("Lost City" in text for text in texts(window.switches.window.uses))
