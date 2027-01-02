"""The window for cutscenes, used the way a person does."""

import time

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox
from test_data_ui import window  # noqa: F401

from ff4workshop.model.cutscene import Kind
from ff4workshop.services.cutscenes.editing import ACTOR, CAMERA, EFFECT, Choice
from ff4workshop.services.cutscenes.motion import place_at
from ff4workshop.services.sample_cutscenes import _SCENES
from ff4workshop.ui.map_view import EVENTS

LEFT = Qt.MouseButton.LeftButton


@pytest.fixture
def cutscenes(window):  # noqa: F811
    window.session.set_expanded(True)
    window.cutscenes.open()
    shown = window.cutscenes.window
    shown.resize(1400, 960)
    return shown


def wait(app, ready, seconds=20):
    end = time.monotonic() + seconds
    while not ready():
        assert time.monotonic() < end, "took too long"
        app.processEvents()
        time.sleep(0.005)


def pull(widget, start: QPoint, *ways: QPoint) -> None:
    QTest.mousePress(widget, LEFT, pos=start)
    for way in ways:
        QTest.mouseMove(widget, start + way)
    QTest.mouseRelease(widget, LEFT, pos=start + ways[-1])


def middle_of(cutscenes, index: int) -> QPoint:
    stage = cutscenes.stage
    box = stage.box_of(index)
    return stage.point_of(box.center().x(), box.center().y()).toPoint()


def test_making_one(cutscenes, window):  # noqa: F811
    assert cutscenes.number == 0 and not cutscenes.delete.isEnabled()
    cutscenes.new.click()
    assert cutscenes.number == 65 and cutscenes.stage.isVisible()
    assert cutscenes.delete.isEnabled() and not cutscenes.restore.isEnabled()
    # An object, which then flies somewhere else.
    cutscenes.put_object(2)
    assert cutscenes.choice == Choice(ACTOR, 0)
    cutscenes.player.go(120)
    scale = cutscenes.stage.scale
    pull(cutscenes.stage, middle_of(cutscenes, 0), QPoint(9, 9), QPoint(90, -60))
    keys = cutscenes.scene.actors[0].keys
    assert [key.time for key in keys] == [0, 120]
    assert abs(keys[1].x - keys[0].x - 90 / scale) <= 1
    assert abs(keys[1].y - keys[0].y + 60 / scale) <= 1
    # All of the pulling is one step.
    window._undo()
    assert len(cutscenes.scene.actors[0].keys) == 1
    window._redo()
    assert len(cutscenes.scene.actors[0].keys) == 2
    window._undo()
    window._undo()
    assert not cutscenes.scene.actors and cutscenes.choice == Choice()


def test_moving_the_camera(cutscenes):
    cutscenes.new.click()
    cutscenes.player.go(100)
    stage = cutscenes.stage
    place = stage.point_of(60, 60).toPoint()
    pull(stage, place, QPoint(20, 0), QPoint(100, 40))
    assert cutscenes.choice == Choice(CAMERA)
    camera = cutscenes.scene.camera
    assert [key.time for key in camera] == [0, 100]
    # Pulling the map to the right looks farther to the left.
    assert camera[1].x < camera[0].x and camera[1].y < camera[0].y
    assert not cutscenes.point.text() != "Remove point"
    cutscenes.point.click()
    assert len(cutscenes.scene.camera) == 1


def test_the_arrow_keys(cutscenes):
    cutscenes.new.click()
    cutscenes.put_object(1)
    before = cutscenes.scene.actors[0].keys[0]
    for _ in range(3):
        QTest.keyClick(cutscenes.stage, Qt.Key.Key_Right)
    QTest.keyClick(cutscenes.stage, Qt.Key.Key_Up, Qt.KeyboardModifier.ShiftModifier)
    after = cutscenes.scene.actors[0].keys[0]
    assert (after.x - before.x, after.y - before.y) == (3, -8)


def _bar(cutscenes, choice: Choice):
    timeline = cutscenes.timeline
    for number, row in enumerate(timeline.rows):
        for bar in row.bars:
            if bar.choice == choice:
                return bar, timeline._row_top(number) + 14
    raise AssertionError(choice)


def test_the_timeline(cutscenes, window):  # noqa: F811
    number = cutscenes.book.new(_SCENES["ambush"](), "Ambush")
    cutscenes.refresh(number)
    timeline = cutscenes.timeline
    view = timeline.viewport()
    # The ruler moves the time.
    QTest.mouseClick(view, LEFT, pos=QPoint(round(timeline.x_of(200)), 6))
    assert abs(cutscenes.player.time - 200) <= 3
    # A point goes to another time, and the picture goes along.
    bar, y = _bar(cutscenes, Choice(ACTOR, 0))
    start = QPoint(round(timeline.x_of(bar.keys[1])), y)
    way = round(timeline.x_of(40) - timeline.x_of(0))
    pull(view, start, QPoint(8, 0), QPoint(way, 0))
    moved = cutscenes.scene.actors[0].keys[1].time
    assert abs(moved - bar.keys[1] - 40) <= 3 and cutscenes.player.time == moved
    # Delete takes away the point that was pulled, and not the ship.
    count = len(cutscenes.scene.actors[0].keys)
    cutscenes._delete_key()
    assert len(cutscenes.scene.actors[0].keys) == count - 1
    # A whole effect
    index = next(i for i, e in enumerate(cutscenes.scene.effects) if e.kind is Kind.SHAKE)
    bar, y = _bar(cutscenes, Choice(EFFECT, index))
    start = QPoint(round(timeline.x_of((bar.start + bar.end) / 2)), y)
    pull(view, start, QPoint(-8, 0), QPoint(-way, 0))
    assert abs(cutscenes.scene.effects[index].start - bar.start + 40) <= 3
    assert cutscenes.scene.effects[index].length == bar.end - bar.start
    # Its end
    bar, y = _bar(cutscenes, Choice(EFFECT, index))
    pull(view, QPoint(round(timeline.x_of(bar.end)) - 2, y), QPoint(8, 0), QPoint(way, 0))
    assert abs(cutscenes.scene.effects[index].length - (bar.end - bar.start) - 40) <= 4
    # Now the whole effect goes.
    effects = len(cutscenes.scene.effects)
    cutscenes._delete_key()
    assert len(cutscenes.scene.effects) == effects - 1 and cutscenes.choice == Choice()
    for _ in range(5):
        window._undo()
    assert cutscenes.scene == _SCENES["ambush"]()


@pytest.mark.parametrize("name", _SCENES)
def test_everything_can_be_chosen(cutscenes, name):
    number = cutscenes.book.new(_SCENES[name](), name)
    cutscenes.refresh(number)
    before = cutscenes.scene
    choices = {bar.choice for row in cutscenes.timeline.rows for bar in row.bars}
    for choice in (Choice(), *choices):
        cutscenes.choose(choice)
        for moment in (0, before.length // 2, before.length - 1):
            cutscenes.player.go(moment)
            assert cutscenes.stage.time == cutscenes.timeline.time == moment
            cutscenes.stage.grab()
            cutscenes.timeline.grab()
    assert cutscenes.scene == before


def test_every_object_and_effect_can_be_added(cutscenes):
    cutscenes.new.click()
    menus = cutscenes.add_object.menu(), cutscenes.add_effect.menu()
    actions = [[one for one in menu.actions() if not one.isSeparator()] for menu in menus]
    for action in (*actions[0], *actions[1]):
        cutscenes.player.go(30)
        action.trigger()
        cutscenes.stage.grab()
        assert cutscenes.remove.isEnabled()
    scene = cutscenes.scene
    assert len(scene.actors) == len(actions[0]) and len(scene.effects) == 2 + len(actions[1])
    # Too many sets of colours at once, which is said below.
    assert "colours" in cutscenes.problem.text()


def test_playing(app, cutscenes):
    number = cutscenes.book.new(_SCENES["giant"](), "Giant")
    cutscenes.refresh(number)
    player = cutscenes.player
    space = next(a for a in cutscenes.actions() if a.shortcut().toString() == "Space")
    space.trigger()
    assert player.playing and not cutscenes.stage.marks
    begun = time.monotonic()
    wait(app, lambda: player.time > 60)
    assert 0.6 < time.monotonic() - begun < 3
    space.trigger()
    assert not player.playing and cutscenes.stage.marks
    # It stops at the end, and begins again from there.
    player.go(cutscenes.scene.length - 20)
    player.set_playing(True)
    wait(app, lambda: not player.playing)
    assert player.time == cutscenes.scene.length - 1
    player.set_playing(True)
    assert player.time < 5
    player.repeat.setChecked(True)
    player.go(cutscenes.scene.length - 10)
    player.set_playing(True)
    wait(app, lambda: player.time < 100)
    assert player.playing
    cutscenes.close()
    assert not player.playing


def test_scrolling_away_while_it_plays(app, cutscenes):
    cutscenes.refresh(cutscenes.book.new(_SCENES["giant"](), "Giant"))
    player, timeline = cutscenes.player, cutscenes.timeline
    timeline.zoom_by(100, 0)
    bar = timeline.horizontalScrollBar()
    assert bar.maximum() > 1000

    def play_on(screens: int) -> None:
        time = player.time
        wait(app, lambda: player.time > time + screens)
        assert player.playing

    # The start of playing brings the moment into view, also when it was elsewhere.
    bar.setValue(bar.maximum())
    player.set_playing(True)
    play_on(5)
    assert bar.value() < 200
    for place in (bar.maximum(), bar.maximum() // 2):
        bar.setValue(place)
        play_on(20)
        assert bar.value() == place
    # Once the moment is in view again, the view goes along.
    bar.setValue(round(timeline.x_of(player.time)) + bar.value() - timeline.viewport().width() + 60)
    before = bar.value()
    play_on(30)
    assert bar.value() > before
    assert timeline._in_view(player.time)


def test_a_change_while_it_plays(app, cutscenes):
    number = cutscenes.book.new(_SCENES["arrival"](), "Arrival")
    cutscenes.refresh(number)
    cutscenes.player.set_playing(True)
    wait(app, lambda: cutscenes.player.time > 10)
    cutscenes.choose(Choice(ACTOR, 1))
    assert not cutscenes.player.playing
    cutscenes._remove()
    assert len(cutscenes.scene.actors) == 4


def test_the_original_size_asks(window, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: asked.append(box.informativeText()))
    window.cutscenes.open()
    window.cutscenes.window.new.click()
    assert "Cutscenes" in asked[0] and "2 MB" in asked[0]
    # The user said no. Nothing is lost.
    assert window.cutscenes.window.number == 65


def test_what_an_event_plays_cannot_be_deleted(cutscenes, window, monkeypatch):  # noqa: F811
    cutscenes.new.click()
    session = window.session
    with session.step("Test"):
        session.separate("eventScript", 48)
        session.set_entry("eventScript", 48, bytes((0xFD, 65, 0xFF)))
    window.cutscenes.refresh()
    assert cutscenes.uses.topLevelItemCount() == 1
    said = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: said.append(box.informativeText()))
    cutscenes.delete.click()
    assert "still plays it" in said[0] and cutscenes.number == 65


def test_the_step_of_an_event(cutscenes, window):  # noqa: F811
    cutscenes.new.click()
    session = window.session
    with session.step("Test"):
        session.separate("eventScript", 48)
        session.set_entry("eventScript", 48, bytes((0xFD, 65, 0xFD, 3, 0xFD, 90, 0xFF)))
    cutscenes.close()
    window.modes.actions()[EVENTS].setChecked(True)
    view = window.view
    view.open_event(48)
    form = view.event_panel.step
    buttons = []
    for step in range(3):
        view.scripts.choose(0, ((0, step),))
        buttons.append((form.show_data.isEnabled(), form.show_data.toolTip()))
    assert buttons[0] == buttons[1] == (True, "") and not buttons[2][0]
    assert "does not exist" in buttons[2][1]
    assert "Cutscene 90" in form.problem.text() or "exist" in form.problem.text()
    view.scripts.choose(0, ((0, 0),))
    form.show_data.click()
    assert cutscenes.isVisible() and cutscenes.number == 65
    # A new name also shows in the event.
    cutscenes.choose(Choice())
    cutscenes.book.rename(65, "Take-off")
    cutscenes.edited.emit()
    names = [form._fields[0][1].itemText(i) for i in range(form._fields[0][1].count())]
    assert names[0] == "Take-off"


def test_undo_shows_what_changed(cutscenes, window):  # noqa: F811
    first = cutscenes.book.new(name="One")
    cutscenes.refresh(first)
    cutscenes.put_object(1)
    second = cutscenes.book.new(name="Two")
    cutscenes.refresh(second)
    window._undo()
    assert cutscenes.number == first and len(cutscenes.scene.actors) == 1


def test_an_object_on_the_ground_follows_the_mouse(cutscenes):
    number = cutscenes.book.new(_SCENES["tanks"](), "Tanks")
    cutscenes.refresh(number)
    cutscenes.player.go(200)
    book, before = cutscenes.book, cutscenes.scene
    place = place_at(book.zoom, before, before.actors[2], 200)
    pull(cutscenes.stage, middle_of(cutscenes, 2), QPoint(20, 0), QPoint(70, 45))
    assert cutscenes.choice == Choice(ACTOR, 2)
    now = place_at(book.zoom, cutscenes.scene, cutscenes.scene.actors[2], 200)
    scale = cutscenes.stage.scale
    assert abs(now.x - place.x - 70 / scale) <= 2 and abs(now.y - place.y - 45 / scale) <= 2


def test_changing_an_original(cutscenes, window):  # noqa: F811
    """The game keeps its own version until something is different, and it can come back."""
    entries = window.session.entries
    cutscenes.refresh(54)
    index = next(
        i for i, effect in enumerate(cutscenes.scene.effects) if effect.kind is Kind.EXPLOSIONS
    )
    cutscenes.choose(Choice(EFFECT, index))
    before = cutscenes.scene
    assert not entries("cutscenes")[54] and not cutscenes.restore.isEnabled()
    spot = cutscenes.stage._spots()[1]
    pull(cutscenes.stage, cutscenes.stage.point_of(spot.x, spot.y).toPoint(),
         QPoint(9, 9), QPoint(60, 40))  # fmt: skip
    assert cutscenes.scene != before and entries("cutscenes")[54]
    assert cutscenes.scene.effects[index].values[:2] == before.effects[index].values[:2]
    assert cutscenes.restore.isEnabled()
    assert cutscenes.list.items.currentItem().toolTip().endswith("changed")
    cutscenes.restore.click()
    assert cutscenes.scene == before and not entries("cutscenes")[54]
    window._undo()
    assert cutscenes.scene != before


def test_choosing_tiles_with_the_mouse(cutscenes):
    cutscenes.refresh(3)
    cutscenes.put_effect(Kind.TILES)
    index = cutscenes.choice.index
    assert cutscenes.scene.effects[index].values[2:4] == (1, 1)
    palette = cutscenes.form.table().palette_view
    size = palette.width() // 8
    pull(palette, QPoint(size // 2, size // 2), QPoint(size // 2, 0), QPoint(size * 2, size))
    assert cutscenes.scene.effects[index].values[2:4] == (3, 2)


def test_a_map_with_rooms(cutscenes):
    cutscenes.refresh(8)
    cutscenes.choose(Choice(CAMERA))
    assert not cutscenes.point.isEnabled()
    before = cutscenes.scene.camera[0]
    stage = cutscenes.stage
    pull(stage, stage.point_of(120, 20).toPoint(), QPoint(0, 10), QPoint(0, 100))
    after = cutscenes.scene.camera[0]
    assert after.y < before.y and after.y % 16 == 0 and len(cutscenes.scene.camera) == 1


def test_what_a_map_cannot_have_is_grey(cutscenes):
    def look(button) -> dict[str, bool]:
        menu = button.menu()
        menu.aboutToShow.emit()
        return {one.text(): one.isEnabled() for one in menu.actions() if not one.isSeparator()}

    cutscenes.refresh(3)
    on_world = look(cutscenes.add_object)
    assert on_world["Enterprise"] and all(on_world.values())
    assert not look(cutscenes.add_effect)["Move map layer 2   (Only on a map with rooms)"]
    cutscenes.refresh(8)
    in_room = look(cutscenes.add_object)
    assert not in_room["Enterprise   (Only on a world map)"] and in_room["Party"]
    assert look(cutscenes.add_effect)["Move map layer 2"]
    # And back.
    cutscenes.refresh(3)
    assert look(cutscenes.add_object) == on_world
