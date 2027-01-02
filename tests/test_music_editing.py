"""Editing in the music window while it plays, in all channels, and across songs."""

from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_data_ui import opened, window  # noqa: F401
from test_music_ui import LEFT, NONE, POP, THEME, drag, shown, spot, wait

from ff4workshop.model.data_refs import INSTRUMENT, SONG, DataRef
from ff4workshop.ui.listening import listener
from ff4workshop.ui.piano_roll import DRAW
from ff4workshop.ui.roll_picture import KEYS, RULER

CTRL = Qt.KeyboardModifier.ControlModifier
MEASURE = 192
FREE = DataRef(SONG, 56)


def choose_part(roll, start, end):
    """Drag along the numbers above the notes."""
    y = RULER // 2
    first, last = (QPoint(round(roll.state.x(tick)), y) for tick in (start, end))
    drag(roll, first + QPoint(3, 0), last - QPoint(3, 0))


def test_an_edit_is_heard_while_it_plays(app, window):  # noqa: F811
    music = shown(window, THEME)
    music.playing.toggle()
    wait(app, lambda: (music.roll.state.playhead or 0) > 100)
    before, at = listener().player.piece, music.roll.state.playhead
    music.roll.state.selection = frozenset(music.page.tune.channels[0].notes[:3])
    music.roll.shift_notes(0, 2)
    wait(app, lambda: listener().player.piece is not before, 5)
    now = listener().player.piece
    assert now.memory != before.memory and now.start >= at
    assert music.player.play.text() == "Stop"
    # Something that is not in the music goes on without a break.
    music.refresh()
    QTest.qWait(300)
    assert listener().player.piece is now
    music.playing.toggle()


def test_scrolling_away_while_it_plays(window):  # noqa: F811
    music = shown(window, THEME)
    roll = music.roll
    bar, width = roll.horizontalScrollBar(), roll.viewport().width()
    roll.set_playhead(100)
    # It goes along at the end of the view, and back to where the song repeats.
    edge = int(roll.state.tick(width - 20))
    roll.set_playhead(edge - 2)
    assert bar.value() == 0
    roll.set_playhead(edge + 2)
    there = bar.value()
    assert there > 0
    # Both ways, the view stays where the user puts it.
    for place in (0, there + 2000):
        bar.setValue(place)
        for tick in range(edge + 3, edge + 60, 3):
            roll.set_playhead(tick)
        assert bar.value() == place
    # The song gets there, and the view goes along again.
    start = int(roll.state.tick(KEYS)) - 2
    for tick in range(start, int(roll.state.tick(width)) + 4, 4):
        roll.set_playhead(tick)
    assert bar.value() > there + 2000
    roll.set_playhead(400)
    assert bar.value() < 400
    # A new start is always shown.
    bar.setValue(3000)
    roll.set_playhead(None)
    roll.set_playhead(0)
    assert bar.value() == 0


def test_a_note_plays_as_the_channel_does_there(window, monkeypatch):  # noqa: F811
    music = shown(window, POP)
    played = []
    monkeypatch.setattr(listener(), "play", lambda piece, owner: played.append((piece, owner)))
    note = next(c for c in music.page.tune.channels if c and c.notes).notes[0]
    music.roll.show_notes()
    QTest.mouseClick(music.roll.viewport(), LEFT, NONE, spot(music.roll, note.at, note.pitch))
    assert [owner for _, owner in played] == ["note"]
    # The keys on the left play it at the mark.
    QTest.mouseClick(music.roll.viewport(), LEFT, NONE, QPoint(KEYS // 2, 120))
    assert len(played) == 2


def test_notes_stay_inside_a_channel_that_repeats(window):  # noqa: F811
    music = shown(window, THEME)
    roll, tune = music.roll, music.page.tune
    channel = tune.channels[0]
    roll.state.selection = frozenset(channel.notes[-1:])
    for _ in range(4):
        roll.shift_notes(MEASURE, 0)
    assert len(tune.channels[0].notes) == len(channel.notes)
    roll.state.selection = frozenset(channel.notes[:16])
    roll.copy()
    roll.set_cursor(channel.length - 48)
    roll.paste()
    assert "left out" in music.editor.hint.text()
    roll.set_cursor(0)
    music.editor._show_hint()
    assert "left out" not in music.editor.hint.text()


def test_drawing_where_there_is_no_channel(window):  # noqa: F811
    music = shown(window, FREE)
    roll, tune = music.roll, music.page.tune
    assert not any(tune.channels)
    music.editor.buttons[2].click()
    music.editor.set_tool(DRAW)
    pitch = roll.state.pitch(roll.viewport().height() // 2)
    QTest.mouseClick(roll.viewport(), LEFT, NONE, spot(roll, 0, pitch))
    made = tune.channels[2]
    assert [note.pitch for note in made.notes] == [pitch]
    assert music.list.ref == FREE and tune.channels[0] is None
    window.undo.trigger()
    assert not any(tune.channels) and not window.session.is_dirty


def test_measures_with_keys_and_menu(window):  # noqa: F811
    music = shown(window, THEME)
    roll, tune, tools = music.roll, music.page.tune, music.measures
    old = tune.channels
    tools._show()
    assert not tools.remove.isEnabled() and "Drag along" in tools.remove.toolTip()
    choose_part(roll, 0, MEASURE)
    assert roll.state.part == (0, MEASURE) and roll.state.cursor == 0
    assert "all channels" in music.editor.hint.text()
    QTest.keyClick(roll, Qt.Key.Key_C, CTRL)
    # A click on the numbers sets the mark and chooses nothing.
    QTest.mouseClick(roll.viewport(), LEFT, NONE, QPoint(round(roll.state.x(MEASURE)), 5))
    assert roll.state.part is None and roll.state.cursor == MEASURE
    tools._show()
    assert tools.paste.isEnabled() and not tools.copy.isEnabled()
    tools.paste_in.trigger()
    assert tune.length == max(c.length for c in old if c) + MEASURE
    window.undo.trigger()
    assert tune.channels == old
    choose_part(roll, 0, MEASURE)
    tools._show()
    tools.remove.trigger()
    assert tune.length == max(c.length for c in old if c) - MEASURE
    assert roll.state.part is None
    window.undo.trigger()
    tools.insert_empty(MEASURE, 2 * MEASURE)
    assert tune.length == max(c.length for c in old if c) + 2 * MEASURE
    window.undo.trigger()
    choose_part(roll, 0, 4 * MEASURE)
    QTest.keyClick(roll, Qt.Key.Key_Delete)
    assert not any(n.at < 4 * MEASURE for c in tune.channels if c for n in c.notes)
    window.undo.trigger()
    assert tune.channels == old and not window.session.is_dirty


def test_copying_notes_after_measures(window):  # noqa: F811
    """Ctrl+V puts in what was copied last."""
    music = shown(window, THEME)
    roll, tune = music.roll, music.page.tune
    choose_part(roll, 0, MEASURE)
    QTest.keyClick(roll, Qt.Key.Key_C, CTRL)
    roll.set_part(None)
    roll.state.selection = frozenset(tune.channels[0].notes[:1])
    QTest.keyClick(roll, Qt.Key.Key_C, CTRL)
    others = tune.channels[1:]
    roll.set_cursor(48)
    QTest.keyClick(roll, Qt.Key.Key_V, CTRL)
    assert tune.channels[1:] == others


def test_a_copied_song(window):  # noqa: F811
    music = shown(window, THEME)
    music.files.copy_to(56)
    assert music.ref == FREE
    assert music.page.tune.channels == music.book.page(THEME).tune.channels
    window.undo.trigger()
    assert not window.session.is_dirty


def test_each_song_is_shown_as_it_was_left(window):  # noqa: F811
    music = shown(window, THEME)
    music.editor.buttons[3].click()
    music.roll.zoom(2)
    music.editor.only.click()
    music.editor.beats.setValue(3)
    zoom, silent = music.roll.state.zoom, music.editor.silent
    music.show_one(DataRef(SONG, 5))
    assert music.editor.silent == 0
    music.show_one(THEME)
    assert music.editor.active == 3 and music.roll.state.zoom == zoom
    assert music.editor.silent == silent and music.editor.beats.value() == 3
    assert music.panel.title.text().startswith("Channel 4")


def test_scrolling_while_dragging(app, window):  # noqa: F811
    music = shown(window, THEME)
    roll = music.roll
    view, y = roll.viewport(), RULER // 2
    bar = roll.horizontalScrollBar()
    bar.setValue(0)
    QTest.mousePress(view, LEFT, NONE, QPoint(KEYS + 20, y))
    QTest.mouseMove(view, QPoint(view.width() - 5, y))
    QTest.mouseMove(view, QPoint(view.width() + 40, y))
    wait(app, lambda: bar.value() > 200)
    QTest.mouseRelease(view, LEFT, NONE, QPoint(view.width() + 40, y))
    start, end = roll.state.part
    assert start == 0 and end > roll.state.tick(view.width()) - 50
    place = bar.value()
    QTest.qWait(150)
    assert bar.value() == place


def test_del_removes_a_command(app, window):  # noqa: F811
    music = shown(window, THEME)
    panel, tune = music.panel, music.page.tune
    count = len(tune.channels[0].changes)
    panel.choose(0)
    music.activateWindow()
    wait(app, music.isActiveWindow)
    panel.list.setFocus()
    app.processEvents()
    QTest.keyClick(panel.list, Qt.Key.Key_Delete)
    assert len(tune.channels[0].changes) == count - 1


def test_the_menu_of_commands_explains_them(window):  # noqa: F811
    music = shown(window, THEME)
    menus = [action.menu() for action in music.panel.menu.actions() if action.menu()]
    assert menus and all(menu.toolTipsVisible() for menu in menus)
    assert all(a.toolTip() for menu in menus for a in menu.actions() if a.text())


@pytest.mark.parametrize("ref", [THEME, DataRef(INSTRUMENT, 4)])
def test_dialogs_are_gone_after_closing(window, monkeypatch, ref):  # noqa: F811
    """They hold a whole recording, or a whole song."""
    from midi_file import midi_file, note, track
    from test_music import voice

    from ff4workshop.services.sound.midi import read_midi
    from ff4workshop.ui.instrument_dialog import InstrumentDialog
    from ff4workshop.ui.midi_dialog import MidiDialog
    from ff4workshop.ui.song_copy import SongCopyDialog

    music = shown(window, ref)
    for dialog in (MidiDialog, InstrumentDialog, SongCopyDialog):
        monkeypatch.setattr(dialog, "exec", lambda self: 0)
    notes = [e for i in range(4) for e in note(i * 480, 400, 60 + i)]
    found = read_midi(midi_file(track(notes, "Tune"))) if ref == THEME else voice(57)
    monkeypatch.setattr(music.files, "_open", lambda *_: (Path("x"), found))
    if ref == THEME:
        music.files.import_song()
        music.files.copy_song()
    else:
        music.files.import_instrument(add=False)
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    kinds = (MidiDialog, InstrumentDialog, SongCopyDialog)
    assert not [child for kind in kinds for child in music.findChildren(kind)]
