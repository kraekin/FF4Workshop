"""The text window, and how it works together with the main window."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox
from test_ui import window  # noqa: F401

from ff4workshop.model.maps import Npc
from ff4workshop.model.texts import TextRef
from ff4workshop.services.characters import SAYS_LINE
from ff4workshop.services.texts import KINDS
from ff4workshop.ui import text_window
from ff4workshop.ui.main_window import MainWindow
from ff4workshop.ui.map_view import EVENTS, OBJECTS
from ff4workshop.ui.text_list import CHANGED, SCOPES
from ff4workshop.ui.text_window import TextWindow

MAY_CLOSE = TextWindow.may_close

FIRST, STORY, TITLE = (
    TextRef("mapDialog", 0, 0),
    TextRef("eventDialog1", 54),
    TextRef("mapTitle", 32),
)


@pytest.fixture(autouse=True)
def no_question(monkeypatch):
    """The window asks about changes when it closes. Nobody is here to answer."""
    monkeypatch.setattr(MainWindow, "_may_close", lambda _: True)
    monkeypatch.setattr(TextWindow, "may_close", lambda _: True)


@pytest.fixture
def texts(window):  # noqa: F811
    window.texts.open()
    return window.texts.window


@pytest.fixture
def answers(monkeypatch):
    """Answers questions with the button that has this text. Collects what was said."""
    said, wanted = [], []

    def answer(box):
        said.append(f"{box.text()} {box.informativeText()}")
        for button in box.buttons():
            if wanted and button.text() == wanted[0]:
                wanted.pop(0)
                monkeypatch.setattr(box, "clickedButton", lambda b=button: b, raising=False)
        return 0

    monkeypatch.setattr(QMessageBox, "exec", answer)
    return said, wanted


def type_text(texts, text):
    texts.pane.field.selectAll()
    texts.pane.field.insertPlainText(text)


def test_opens_at_the_lines_of_the_map(window, texts):  # noqa: F811
    assert texts.list.current == texts.pane.ref == FIRST
    assert texts.pane.field.toPlainText().startswith("{Cecil} of the Red Wing!")
    assert "Baron" in texts.pane.used.item(0).text()
    assert texts.pane.preview.number.text() == "Page 1 of 1" and not texts.pane.message.text()


def test_every_kind_can_be_shown(texts):
    for row, kind in enumerate(SCOPES):
        texts.kinds.setCurrentRow(row)
        if kind == CHANGED:
            assert not texts.list.model.refs and texts.pane.ref is None
            assert texts.list.found.text() == "Nothing has been changed yet"
            continue
        assert texts.pane.ref == texts.list.model.refs[0]
        assert texts.pane.used.count()
        texts.grab()
    assert texts.kinds.count() == len(KINDS) + 2


def test_typing_changes_the_project(window, texts):  # noqa: F811
    session = window.session
    QTest.keyClicks(texts.pane.field, "Hey. ")
    text = texts.pane.field.toPlainText()
    assert text.startswith("Hey. {Cecil}") and texts._texts.get(FIRST) == text
    QTest.keyClick(texts.pane.field, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert not session.changed_tables()
    assert texts.pane.field.toPlainText().startswith("{Cecil} of the Red Wing!")
    window.redo.trigger()
    assert texts.pane.field.toPlainText() == text
    window._update()
    assert window.undo.text() == "&Undo change text"


def test_a_mistake_is_kept_until_it_is_right(window, texts, answers, monkeypatch):  # noqa: F811
    monkeypatch.setattr(TextWindow, "may_close", MAY_CLOSE)
    said, wanted = answers
    before = texts._texts.get(FIRST)
    type_text(texts, "Hello {Ceci")
    type_text(texts, "Hello {Ceci}!")
    assert "{Ceci} is not a known text code" in texts.pane.message.text()
    assert texts._texts.get(FIRST) != "Hello {Ceci}!" and not said
    texts.list.select(TextRef("mapDialog", 0, 1))
    texts.list.select(FIRST)
    assert texts.pane.field.toPlainText() == "Hello {Ceci}!"
    wanted.append("Go on editing")
    texts.close()
    assert texts.isVisible() and "Town of Baron, line 1" in said[0]
    texts.pane.restore.click()
    assert texts._texts.get(FIRST) == before and not texts.pane.drafts
    texts.close()
    assert not texts.isVisible() and len(said) == 1


def test_long_rows_can_be_fixed(texts):
    texts.show_text(STORY)
    type_text(texts, "This sentence is a lot longer than one row of the window.")
    assert "a word is split" in texts.pane.message.text() and texts.pane.wrap.isEnabled()
    texts.pane.wrap.click()
    assert texts.pane.field.toPlainText().count("\n") == 2
    assert not texts.pane.message.text() and not texts.pane.wrap.isEnabled()


def test_insert_menu(texts):
    texts.show_text(STORY)
    type_text(texts, "One")
    menu = texts.pane.insert.menu()
    menu.page_wanted.emit()
    assert texts.pane.preview.page == 0
    QTest.keyClicks(texts.pane.field, "Two")
    assert texts.pane.preview.number.text() == "Page 2 of 2"
    menu.chosen.emit("{wait:15}")
    assert "After 2.0 seconds, the window closes" in texts.pane.preview.note.text()
    codes = []
    menu.chosen.disconnect()
    menu.chosen.connect(codes.append)
    actions = [
        a for m in [menu, *(a.menu() for a in menu.actions() if a.menu())] for a in m.actions()
    ]
    for action in actions:
        if not action.menu() and action.text() != "New &page":
            action.trigger()
    assert len(codes) > 90
    for code in codes:
        texts._texts.encode(STORY, code)
    for ref in (TextRef("battleMessage", 0), TITLE):
        texts.show_text(ref)
        codes.clear()
        menu = texts.pane.insert.menu()
        menu.chosen.disconnect()
        menu.chosen.connect(codes.append)
        for part in [menu, *(a.menu() for a in menu.actions() if a.menu())]:
            for action in part.actions():
                if not action.menu():
                    action.trigger()
        for code in codes:
            texts._texts.encode(ref, code)


def test_a_new_name_shows_everywhere(window, texts):  # noqa: F811
    view = window.view
    number = next(
        n for n in range(view.maps.count) if view.maps.is_used(n) and view.maps.title(n) == "Baron"
    )
    view.open_map(number)
    form = view.bottom.map_form
    form.edit_title.click()
    assert texts.pane.ref == TITLE
    type_text(texts, "Castle")
    texts.finish_typing()
    assert form.combos["title"].currentText() == "Castle"
    assert view.scene.map.number == number and "Castle" in texts.list.model.data(
        texts.list.model.index(32, 1)
    )
    window.undo.trigger()
    assert form.combos["title"].currentText() == "Baron"


def test_room(window, texts, monkeypatch):  # noqa: F811
    texts.show_text(TITLE)
    assert texts.make_room.isHidden() and "Map names: 0 bytes free" in texts.room.text()
    type_text(texts, "Castle Baron")
    assert not texts.make_room.isHidden() and "too many" in texts.room.text()

    def expand(parent, session):
        session.set_expanded(True)
        return True

    monkeypatch.setattr(text_window, "make_room", expand)
    texts.make_room.click()
    assert texts.make_room.isHidden() and "bytes free" in texts.room.text()


def test_search_and_replace(window, texts, answers):  # noqa: F811
    said, _ = answers
    texts.kinds.setCurrentRow(0)
    texts.list.search.setText("Baron")
    texts.list.match_case.setChecked(True)
    texts.list.whole_words.setChecked(True)
    count = len(texts.list.model.refs)
    assert count > 50
    texts.list.new.setText("Damcyan")
    first = texts.pane.ref
    while "Baron" not in texts._texts.get(texts.pane.ref):
        texts.list.view.setCurrentIndex(texts.list.view.indexBelow(texts.list.view.currentIndex()))
        first = texts.pane.ref
    texts.list.replace.click()
    assert "Damcyan" in texts._texts.get(first) and not said
    texts.list.replace_all.click()
    assert said[0].startswith("Replaced ")
    assert "Baron" not in texts._texts.get(TITLE)
    window.undo.trigger()
    window.undo.trigger()
    assert not window.session.changed_tables()
    texts.list.search.setText("no such words")
    assert texts.pane.ref is None and not texts.list.replace_all.isEnabled()
    window.texts.open(STORY)
    assert texts.pane.ref == STORY


def test_lines_of_a_map(window, texts, answers):  # noqa: F811
    said, wanted = answers
    count = len(window.view.events.map_lines(0))
    texts.add.click()
    assert texts.pane.ref == TextRef("mapDialog", 0, count)
    texts.remove.click()
    assert not window.session.changed_tables() and not said
    assert texts.pane.ref == TextRef("mapDialog", 0, count - 1)


def test_a_character_gets_a_new_line(window):  # noqa: F811
    view = window.view
    window.modes.actions()[OBJECTS].trigger()
    npc = next(o for o in view.scene.map.objects if isinstance(o, Npc))
    view.show_object(npc)
    form = view.bottom.object_form.npc
    people = view.objects.editor.characters
    people.set_talk(npc.number, SAYS_LINE, 0)
    view.reload()
    view.show_object(npc)
    before = window.session.undo_name
    form.add.click()
    pane = window.texts.window.pane
    count = len(view.events.map_lines(0))
    assert pane.ref == TextRef("mapDialog", 0, count - 1)
    assert people.talk(npc.number) == (SAYS_LINE, count - 1)
    assert window.session.undo_name != before
    window.texts.window.close()
    form.edit.click()
    assert window.texts.is_open and pane.ref.line == count - 1


def test_from_a_script_to_its_text(window):  # noqa: F811
    view = window.view
    window.modes.actions()[EVENTS].trigger()
    drawer = view.drawer
    edit = view.event_panel.step.edit
    for script in view.events.on_map(view.scene.map):
        view.show_object(script.source)
        clause = drawer.tree.topLevelItem(0)
        for row in range(clause.childCount() if clause else 0):
            drawer.tree.setCurrentItem(clause.child(row))
            step = drawer.current_step()
            assert (edit.isVisible() and edit.isEnabled()) == (step.says is not None)
            if step.says:
                edit.click()
                assert window.texts.window.pane.ref == step.says
                shown = window.texts.window._texts.codes.plain(
                    window.texts.window._texts.get(step.says)
                )
                assert shown[:10] in step.text
    assert window.texts.is_open


def test_starting_a_test(window, texts, monkeypatch):  # noqa: F811
    started = []
    monkeypatch.setattr(window.tester, "text", lambda *a: started.append(a))
    texts.show_text(STORY)
    texts.test.click()
    assert started == [(STORY, 0)]
    texts.show_text(TITLE)
    assert not texts.test.isEnabled() and "start a test" in texts.test.toolTip()


def test_follows_edits_in_the_main_window(window, texts):  # noqa: F811
    window.view.editor.set_property(0, "title", 5)
    window.view._edited()
    QApplication.processEvents()
    texts.show_text(TextRef("mapTitle", 5))
    names = [texts.pane.used.item(i).text() for i in range(texts.pane.used.count())]
    assert "Town of Baron" in names
