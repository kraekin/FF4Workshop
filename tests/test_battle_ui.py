"""The windows for monsters and battles, used the way a person does."""

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from test_data_ui import choose, opened, window  # noqa: F401

from ff4workshop.model.data_refs import AUTO, BATTLE, GROUP, MONSTER, SOLO, WORLD_GROUP, DataRef
from ff4workshop.services.data.script_lines import CASE, STEP, WHEN, Spot
from ff4workshop.ui.behaviour_table import BehaviourTable
from ff4workshop.ui.formation_view import FormationView, MonsterView

IMP, TRICKER = 0, 32
LEFT = Qt.MouseButton.LeftButton


def table(data, kind):
    return next(one for one in data.form._tables if isinstance(one, kind))


@pytest.mark.parametrize(
    "refs",
    [
        [DataRef(MONSTER, i) for i in (*range(0, 112, 9), 216, 223)],
        [DataRef(MONSTER, i) for i in range(113, 216, 9)],
        [DataRef(BATTLE, i) for i in (*range(0, 512, 37), 436)],
        [DataRef(k, i) for k in (GROUP, WORLD_GROUP) for i in (0, 9, 15)]
        + [DataRef(k, i) for k in (AUTO, SOLO) for i in (0, 6, 7)],
    ],
    ids=["monsters", "bosses", "battles", "others"],
)
def test_pages_open(window, refs):  # noqa: F811
    for ref in refs:
        data = opened(window, ref)
        assert data.ref == ref
        assert data.test.isVisible() == (ref.kind in (BATTLE, AUTO, SOLO))
    assert not window.view.maps.session.is_dirty


def test_the_picture_of_a_monster(window):  # noqa: F811
    data = opened(window, DataRef(MONSTER, TRICKER))
    assert not table(data, MonsterView).pixmap().isNull()


def test_drag_a_monster(window):  # noqa: F811
    data = opened(window, DataRef(BATTLE, 4))
    view = table(data, FormationView)
    field, session = view.field, window.view.maps.session
    before = field.place_of(3)
    middle = field.area(3).center()
    QTest.mousePress(field, LEFT, pos=middle)
    QTest.mouseMove(field, middle + QPoint(48, -32))
    assert field.place_of(3) == (before[0] + 3, before[1] - 2), "it follows the mouse"
    assert not session.is_dirty, "it is stored when the button is released"
    QTest.mouseRelease(field, LEFT, pos=middle + QPoint(48, -32))
    field = table(data, FormationView).field
    assert field.place_of(3) == (before[0] + 3, before[1] - 2)
    QTest.keyClick(field, Qt.Key.Key_Left)
    assert field.place_of(3) == (before[0] + 2, before[1] - 2)
    session.undo()
    session.undo()
    assert not session.is_dirty


def test_a_boss_cannot_be_dragged(window):  # noqa: F811
    data = opened(window, DataRef(BATTLE, 222))
    field = table(data, FormationView).field
    middle = field.area(0).center()
    QTest.mousePress(field, LEFT, pos=middle)
    QTest.mouseMove(field, middle + QPoint(48, 32))
    QTest.mouseRelease(field, LEFT, pos=middle + QPoint(48, 32))
    assert not window.view.maps.session.is_dirty
    assert "always" in table(data, FormationView).hint.text()


def test_edit_a_script(window):  # noqa: F811
    data = opened(window, DataRef(MONSTER, IMP))
    script = table(data, BehaviourTable)
    count = script.tree.topLevelItemCount()
    assert not script.buttons["remove"].isEnabled()
    assert script.buttons["remove"].toolTip()
    script.buttons["case"].click()
    assert script.tree.topLevelItemCount() == count + 1
    assert script.spot.part == WHEN, "the new condition is chosen"
    script.buttons["step"].click()
    assert script.spot.part == STEP
    combo = script.form.field("Do")
    choose(combo, combo.itemData(combo.findText("Say something")))
    assert script.tree.currentItem().text(0).startswith("Say")
    script.buttons["remove"].click()
    script.choose(Spot(script.spot.case, CASE, 0))
    script.buttons["remove"].click()
    assert script.tree.topLevelItemCount() == count
    assert not data._books.is_changed(DataRef(MONSTER, IMP))


def test_a_new_name_reaches_the_battles(window):  # noqa: F811
    monsters, battles = (opened(window, DataRef(kind, 0)) for kind in (MONSTER, BATTLE))
    form = monsters.form
    name = next(f for e, f in zip(form._entries, form._fields, strict=True) if e.name == "Name")
    name.setText("Goblin")
    name.editingFinished.emit()
    assert "Goblin" in battles.list.item(0).text()


def test_links_from_the_map(window):  # noqa: F811
    view = window.view
    view.open_map(108)
    view.bottom.map_form.open_group.click()
    battles = next(w for k, w in window.data.windows.items() if k.key == "battles")
    assert battles.ref == DataRef(GROUP, view.bottom.map_form._battles.group(108))


def test_test_battle(window, monkeypatch):  # noqa: F811
    started = []
    monkeypatch.setattr(window.tester, "battle", lambda *values: started.append(values[0]))
    opened(window, DataRef(BATTLE, 222)).test.click()
    opened(window, DataRef(SOLO, 3)).test.click()
    assert started == [222, 241]


def test_a_new_monster(window, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr("ff4workshop.ui.data_window.make_room", lambda *_: asked.append(1))
    session = window.view.maps.session
    data = opened(window, DataRef(MONSTER, TRICKER))
    assert not data.remove.isEnabled() and "original game" in data.remove.toolTip()
    count = data.list.count()
    data.add.click()
    new = data.ref
    assert new == DataRef(MONSTER, 224) and data.list.count() == count + 1 and asked
    assert data.group.findText("New monsters") > 0
    assert not data.restore.isEnabled() and "does not have" in data.restore.toolTip()
    data.form.field("Name").setText("Impostor")
    data.form.field("Name").editingFinished.emit()
    choose(data.form.field("Looks like"), IMP)
    battle = opened(window, DataRef(BATTLE, 4))
    choose(battle.form.field("First monster"), 224)
    data.refresh()
    assert not data.remove.isEnabled() and "1 battle" in data.remove.toolTip()
    session.undo()
    data.refresh()
    data.remove.click()
    assert data.list.count() == count and not session.changed_tables()
    assert data.group.findText("New monsters") < 0


def test_a_picture_of_its_own(window):  # noqa: F811
    data = opened(window, DataRef(MONSTER, IMP))
    assert data.form.field("Looks like").currentData() >= 0
    choose(data.form.field("Looks like"), -1)
    assert data.form.field("Looks like").currentData() == -1
    choose(data.form.field("Size"), 4)
    choose(data.form.field("Colours"), -1)
    data.picture.click()
    assert window.pictures.window.isVisible()
    data.restore.click()
    assert not window.view.maps.session.changed_tables()
