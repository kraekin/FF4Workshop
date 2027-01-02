"""The window for music and sound, used the way a person does."""

import time

import pytest
from midi_file import midi_file, note, track
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from test_data_ui import opened, window  # noqa: F401
from test_music import voice

from ff4workshop.codecs.song import INSTRUMENT as USES
from ff4workshop.codecs.song import SUSTAIN, VOLUME
from ff4workshop.model.data_refs import (
    INSTRUMENT,
    LOOK,
    MUSIC_PLACES,
    SONG,
    SOUND,
    DataRef,
)
from ff4workshop.rom.space import SAMPLE_COUNT
from ff4workshop.services.sound.changes import kind_of
from ff4workshop.services.sound.midi import read_midi
from ff4workshop.ui.instrument_dialog import InstrumentDialog
from ff4workshop.ui.listening import listener
from ff4workshop.ui.midi_dialog import MidiDialog
from ff4workshop.ui.piano_roll import DRAW, SELECT

THEME, POP = DataRef(SONG, 13), DataRef(SOUND, 20)
LEFT, RIGHT = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
NONE = Qt.KeyboardModifier.NoModifier


def shown(window, ref):  # noqa: F811
    window.music.open(ref)
    return window.music.window


def wait(app, ready, seconds=20):
    end = time.monotonic() + seconds
    while not ready():
        assert time.monotonic() < end, "took too long"
        app.processEvents()
        time.sleep(0.005)


def spot(roll, tick, pitch):
    """The middle of a square of the roll."""
    state = roll.state
    return QPoint(round(state.x(tick)) + 2, round((state.y(pitch) + state.y(pitch - 1)) / 2))


def drag(roll, start, end, button=LEFT):
    view = roll.viewport()
    QTest.mousePress(view, button, NONE, start)
    QTest.mouseMove(view, (start + end) / 2)
    QTest.mouseMove(view, end)
    QTest.mouseRelease(view, button, NONE, end)


def entry(music, name):
    return music.panel.values.field(name)


@pytest.mark.parametrize("part", range(4))
def test_every_page_opens(window, part):  # noqa: F811
    music = shown(window, THEME)
    for row in music.book.rows()[part::4]:
        music.show_one(row.ref)
        kind = row.ref.kind
        assert music.ref == row.ref
        assert music.editor.isVisible() == music.panel.isVisible() == (kind in (SONG, SOUND))
        assert music.wave.isVisible() == (kind == INSTRUMENT)
        assert music.player.isVisible() == (kind != MUSIC_PLACES)
        assert not music.restore.isEnabled()
    assert not window.session.is_dirty


def test_playing(app, window):  # noqa: F811
    music = shown(window, THEME)
    music.playing.toggle()
    assert music.player.play.text() == "Stop"
    wait(app, lambda: (music.roll.state.playhead or 0) > 100)
    music.playing.toggle()
    assert music.player.play.text() == "Play" and music.roll.state.playhead is None
    music.roll.set_cursor(960)
    music.playing.toggle()
    wait(app, lambda: (music.roll.state.playhead or 0) >= 960)
    # Another page stops it, and so does closing the window.
    music.show_one(POP)
    assert not listener().player.is_playing
    music.playing.toggle()
    music.close()
    assert not listener().player.is_playing


def test_channels_that_are_off(window):  # noqa: F811
    music = shown(window, THEME)
    music.editor.only.click()
    assert music.editor.silent == 0b11111110
    music.editor.only.click()
    assert music.editor.silent == 0


def test_drawing_notes(window):  # noqa: F811
    music = shown(window, THEME)
    roll, tune = music.roll, music.page.tune
    before = tune.channels[0]
    music.editor.set_tool(DRAW)
    roll.length = 24
    # The first two measures of the melody are silent.
    pitch = roll.state.pitch(roll.viewport().height() // 2)
    QTest.mouseClick(roll.viewport(), LEFT, NONE, spot(roll, 48, pitch))
    made = [n for n in tune.channels[0].notes if n not in before.notes]
    assert [(n.at, n.length, n.pitch) for n in made] == [(48, 24, pitch)]
    assert roll.state.selection == frozenset(made)
    # Dragging draws a longer one.
    drag(roll, spot(roll, 120, pitch), spot(roll, 210, pitch))
    assert next(n for n in tune.channels[0].notes if n.at == 120).length == 96
    # The right button removes it.
    QTest.mouseClick(roll.viewport(), RIGHT, NONE, spot(roll, 130, pitch))
    assert not any(n.at == 120 for n in tune.channels[0].notes)
    window.undo.trigger()
    window.undo.trigger()
    window.undo.trigger()
    assert tune.channels[0] == before and not window.session.is_dirty


def test_moving_and_copying_notes(window):  # noqa: F811
    music = shown(window, THEME)
    roll, tune = music.roll, music.page.tune
    first = tune.channels[0].notes[0]
    middle = spot(roll, first.at + 30, first.pitch)
    drag(roll, middle, middle + spot(roll, 48, first.pitch + 2) - spot(roll, 0, first.pitch))
    moved = tune.channels[0].notes[0]
    assert (moved.at, moved.pitch) == (first.at + 48, first.pitch + 2)
    QTest.keyClick(roll, Qt.Key.Key_Down)
    assert tune.channels[0].notes[0].pitch == first.pitch + 1
    QTest.keyClick(roll, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    # A click puts the mark there, and that is where it is pasted.
    QTest.mouseClick(roll.viewport(), LEFT, NONE, spot(roll, 96, first.pitch + 9))
    assert roll.state.cursor == 96 and not roll.state.selection
    QTest.keyClick(roll, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
    assert tune.channels[0].notes[0].at == 96
    QTest.keyClick(roll, Qt.Key.Key_Delete)
    assert tune.channels[0].notes[0].at == first.at + 48


def test_a_click_on_another_channel(window):  # noqa: F811
    music = shown(window, THEME)
    other = music.page.tune.channels[1]
    one = next(n for n in other.notes if n.at < 300)
    QTest.mouseClick(music.roll.viewport(), LEFT, NONE, spot(music.roll, one.at + 2, one.pitch))
    assert music.editor.active == 1


def test_commands(window):  # noqa: F811
    music = shown(window, THEME)
    tune, panel = music.page.tune, music.panel
    count = len(tune.channels[0].changes)
    music.roll.set_cursor(480)
    panel.add_kind(kind_of(SUSTAIN))
    assert len(tune.channels[0].changes) == count + 1
    assert tune.channels[0].changes[panel.at].at == 480
    entry(music, "At").setValue(960)
    assert tune.channels[0].changes[panel.at].at == 960
    panel.remove.click()
    assert len(tune.channels[0].changes) == count
    place = next(i for i, c in enumerate(tune.channels[0].changes) if c.code == USES)
    panel.list.setCurrentRow(place)
    assert music.roll.state.chosen == place
    combo = panel.values.fields[0]
    combo.setCurrentIndex(1)
    combo.activated.emit(1)
    assert tune.channels[0].changes[place].values[0] == combo.currentData()


def test_channels_come_and_go(window):  # noqa: F811
    music = shown(window, THEME)
    tune = music.page.tune
    music.editor.unused.click()
    assert tune.channels[0] is None and music.editor.unused.text().startswith("Add")
    music.editor.unused.click()
    assert tune.channels[0].notes == ()
    window.undo.trigger()
    window.undo.trigger()
    assert not tune.is_changed
    music.clear.click()
    assert sum(channel is not None for channel in tune.channels) == 1
    music.restore.click()
    assert not tune.is_changed and not music.restore.isEnabled()


def test_a_name_is_shown_in_other_windows(window):  # noqa: F811
    music = shown(window, THEME)
    music.book.rename(THEME, "Walking about")
    music.do(lambda: music.book.rename(THEME, "Walking"))
    combo = window.view.bottom.map_form.combos["song"]
    assert combo.itemText(13) == "Walking"
    window.undo.trigger()
    window.undo.trigger()
    assert combo.itemText(13) == "Main Theme"


def test_a_change_that_does_not_work(window, monkeypatch):  # noqa: F811
    music = shown(window, THEME)
    said = []
    monkeypatch.setattr(music, "warn", said.append)
    slots = len(music.book.instruments.slots(13))
    form = music.form
    for number in range(1, 15):
        music.do(lambda n=number: music.book.instruments.slot_for(music.page.tune, n))
    assert said and "has room for" in str(said[0])
    assert len(music.book.instruments.slots(13)) > slots and form.isVisible()


def test_midi(app, window):  # noqa: F811
    music = shown(window, THEME)
    melody = [e for i in range(32) for e in note(i * 240, 200, 60 + i % 12)]
    bass = [e for i in range(8) for e in note(i * 960, 900, 36, 1)]
    midi = read_midi(midi_file(track(melody, "Tune"), track(bass)))
    dialog = MidiDialog(music, music.book.instruments, midi, "Mine")
    dialog.show()
    wait(app, lambda: dialog.accept_button.isEnabled())
    assert dialog.rows[0].name.text() == "Tune"
    dialog.rows[1].used.click()
    assert not dialog.accept_button.isEnabled()
    wait(app, lambda: dialog.accept_button.isEnabled())
    dialog.listen.click()
    assert listener().player.is_playing and dialog.listen.text() == "Stop"
    dialog.accept_button.click()
    assert not listener().player.is_playing
    music.files.put_song(dialog.result_song, dialog.name.text())
    tune = music.page.tune
    assert [len(c.notes) for c in tune.channels if c] == [32]
    assert music.page.name == "Mine"
    window.undo.trigger()
    assert not window.session.is_dirty


def test_an_instrument_from_a_recording(app, window):  # noqa: F811
    music = shown(window, DataRef(INSTRUMENT, 4))
    dialog = InstrumentDialog(music, window.session, voice(57), "Tone", add=False)
    dialog.show()
    assert dialog.note.currentData() == 57 and dialog.accept_button.isEnabled()
    dialog.loops.click()
    assert dialog.last.value() > dialog.first.value() > 0
    dialog.listen.click()
    wait(app, lambda: listener().is_playing(dialog))
    dialog.accept_button.click()
    wait(app, lambda: dialog.sample is not None)
    music.files.put_instrument(dialog.sample)
    assert music.book.instruments.sample(4) == dialog.sample and music.restore.isEnabled()
    assert not music.new.isEnabled(), "there is no room for more in the original size"
    window.session.set_expanded(True)
    music.refresh()
    music.files.put_instrument(dialog.sample, "Tone")
    assert music.ref == DataRef(INSTRUMENT, SAMPLE_COUNT + 1)
    assert music.restore.text() == "Remove"
    music.restore.click()
    assert DataRef(INSTRUMENT, SAMPLE_COUNT + 1) not in [row.ref for row in music.book.rows()]


def test_links_from_other_windows(window):  # noqa: F811
    form = window.view.bottom.map_form
    form.edit_song.click()
    music = window.music.window
    assert music.ref == DataRef(SONG, form.combos["song"].currentIndex())
    form.combos["song"].listen.click()
    assert listener().is_playing(form.combos["song"].listen)
    form.combos["song"].listen.click()
    assert not listener().player.is_playing
    # From an instrument to a song that uses it.
    music.show_one(DataRef(INSTRUMENT, 1))
    songs = music.uses.topLevelItem(0)
    music.uses.setCurrentItem(songs.child(0))
    music.uses.go.click()
    assert music.ref.kind == SONG
    window.data.show_one(POP)
    assert music.ref == POP


def test_sound_of_an_animation(app, window):  # noqa: F811
    window.animations.open(DataRef(LOOK, 29))
    animations = window.animations.window
    player = animations.player
    player.play.click()
    wait(app, lambda: player.whole and player.playing, 60)
    assert any(shot.sounds for shot in player.shots)
    wait(app, lambda: listener().is_playing(player), 10)
    assert [cue.effect for cue in listener().player.piece.cues] == [13]
    player.set_playing(False)
    assert not listener().player.is_playing
    # It does not interrupt what plays elsewhere.
    music = shown(window, THEME)
    music.playing.toggle()
    player.set_playing(True)
    at = time.monotonic() + 3
    wait(app, lambda: time.monotonic() > at)
    assert listener().is_playing(music)
    animations.close()


def test_tools(window):  # noqa: F811
    music = shown(window, POP)
    for key, tool in (("B", DRAW), ("V", SELECT)):
        next(a for a in music.actions() if a.shortcut().toString() == key).trigger()
        assert music.roll.tool == tool


def volumes(tune, number=0):
    return [change.at for change in tune.channels[number].changes if change.code == VOLUME]


def test_the_mark_of_a_new_page(window):  # noqa: F811
    """Commands are added at the mark that is shown."""
    music = shown(window, THEME)
    music.roll.set_cursor(1920)
    music.show_one(DataRef(SONG, 20))
    assert music.roll.state.cursor == 0
    before = volumes(music.page.tune)
    music.panel.add_kind(kind_of(VOLUME))
    assert volumes(music.page.tune).count(0) == before.count(0) + 1


def test_each_moved_command_is_one_undo(window):  # noqa: F811
    music = shown(window, THEME)
    roll, tune = music.roll, music.page.tune
    for at in (480, 960):
        roll.set_cursor(at)
        music.panel.add_kind(kind_of(VOLUME))
    first = volumes(tune)
    for start, end in ((480, 576), (960, 1056)):
        drag(roll, QPoint(round(roll.state.x(start)), 30), QPoint(round(roll.state.x(end)), 30))
    assert volumes(tune) != first and 576 in volumes(tune) and 1056 in volumes(tune)
    window.undo.trigger()
    assert 576 in volumes(tune) and 960 in volumes(tune)
    window.undo.trigger()
    assert volumes(tune) == first
    # Steps in the field still belong together.
    for _ in range(3):
        entry(music, "At").stepUp()
    window.undo.trigger()
    assert volumes(tune) == first


def test_the_field_for_the_repeat(window):  # noqa: F811
    music = shown(window, THEME)
    field = music.panel.form.field
    seen = [field("Repeats from").value()]
    for _ in range(4):
        field("Repeats from").stepUp()
        seen.append(field("Repeats from").value())
    assert seen == sorted(set(seen))
    for _ in range(4):
        field("Repeats from").stepDown()
    assert field("Repeats from").value() < seen[-1]


def test_a_paste_in_the_repeated_part(window):  # noqa: F811
    music = shown(window, THEME)
    roll, tune = music.roll, music.page.tune
    channel = tune.channels[0]
    roll.state.selection = frozenset(channel.notes[:1])
    roll.copy()
    roll.set_cursor(channel.length + 96)
    roll.paste()
    new = [note for note in tune.channels[0].notes if note not in channel.notes]
    assert [note.at for note in new if note.pitch == channel.notes[0].pitch] == [
        channel.again + 96 + channel.notes[0].at % roll.state.snap
    ]
    assert roll.state.cursor > channel.length + 96


def test_a_part_without_notes_can_be_listened_to(app, window):  # noqa: F811
    music = shown(window, THEME)
    tune = track([e for i in range(16) for e in note(i * 480, 400, 60 + i)], "Tune")
    late = track(note(4 * 1920 - 480, 400, 40, 1), "Late")
    dialog = MidiDialog(music, music.book.instruments, read_midi(midi_file(tune, late)), "x")
    dialog.show()
    wait(app, dialog.accept_button.isEnabled)
    dialog.last.setValue(2)
    wait(app, dialog.accept_button.isEnabled)
    dialog.rows[1].listen.click()
    assert "no notes" in dialog.problem.text() and dialog.accept_button.isEnabled()
    dialog.rows[0].listen.click()
    assert not dialog.problem.isVisible()
    # A song without notes cannot be imported.
    dialog.rows[0].used.setChecked(False)
    wait(app, lambda: dialog.is_ready)
    assert dialog.problem.isVisible() and not dialog.accept_button.isEnabled()
    dialog.reject()


def test_closing_a_dialog_before_it_plays(app, window):  # noqa: F811
    music = shown(window, DataRef(INSTRUMENT, 4))
    dialog = InstrumentDialog(music, window.session, voice(57), "T", add=False)
    dialog.show()
    dialog.listen.click()
    worker = dialog._worker
    dialog.reject()
    assert worker is not None
    end = time.monotonic() + 4
    while time.monotonic() < end:
        app.processEvents()
        assert not listener().player.is_playing
        time.sleep(0.01)


def test_instruments_that_do_not_fit(window, monkeypatch):  # noqa: F811
    """A song that cannot be played says so."""
    music = shown(window, THEME)
    said = []
    monkeypatch.setattr(music, "warn", lambda error: said.append(str(error)))
    block = window.session.entries("brrSamples")[0][2:11]
    for number in music.book.instruments.slots(13)[:2]:
        data = block * 2500
        entry_data = len(data).to_bytes(2, "little") + data
        window.session.set_entry("brrSamples", number - 1, entry_data)
    music.player.play.click()
    assert said == ["The instruments do not fit in the sound chip"]
    assert not listener().player.is_playing


def test_a_renamed_map_in_the_uses(window):  # noqa: F811
    maps = window.view.maps
    music = shown(window, THEME)
    number, song = 198, 6
    music.show_one(DataRef(SONG, song))
    old = maps.name(number)
    title = maps.map_fields["title"].read(window.session.entries("mapProperties")[number])
    entries = window.session.entries("mapTitle")
    window.session.set_entry("mapTitle", title, entries[title + 1])
    music.refresh()
    uses = [use.text for found in music.book.uses(DataRef(SONG, song)).values() for use in found]
    assert maps.name(number) != old and maps.name(number) in uses and old not in uses
