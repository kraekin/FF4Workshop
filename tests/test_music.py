"""Changing songs, sounds and instruments, without a window."""

import math

import pytest
from test_sound_loading import WithSound, check

from ff4workshop.codecs import brr
from ff4workshop.codecs.song import (
    AGAIN,
    INSTRUMENT,
    TEMPO,
    VOLUME,
    Change,
    Channel,
    Note,
    read_channel,
    write_channel,
)
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import INSTRUMENT as INSTRUMENTS
from ff4workshop.model.data_refs import MUSIC_PLACES, SONG, SOUND, DataRef
from ff4workshop.rom.space import SAMPLE_COUNT
from ff4workshop.services.data.books import DataBooks
from ff4workshop.services.events import Events
from ff4workshop.services.export import build_rom
from ff4workshop.services.maps import Maps
from ff4workshop.services.sound import score
from ff4workshop.services.sound.book import SoundBook
from ff4workshop.services.sound.changes import bpm, tempo_for
from ff4workshop.services.sound.instruments import speed_of
from ff4workshop.services.sound.memory import OWN_SAMPLE, base_memory
from ff4workshop.services.sound.recording import (
    SPEEDS,
    Plan,
    find_loop,
    find_note,
    make_sample,
    save_sample,
    size_of,
)
from ff4workshop.services.sound.tune import Tune
from ff4workshop.services.sound.wav import Recording, read_recording


@pytest.fixture
def book(session) -> SoundBook:
    return SoundBook(DataBooks(Events(Maps(session))))


def fixed(count: int, length: int = 48) -> Channel:
    return Channel(tuple(Note(length * i, length, 60 + i) for i in range(count)), (),
                   count * length)  # fmt: skip


def voice(note: float = 60, seconds: float = 1.0, rate: int = 44100) -> Recording:
    """A steady tone with three parts, which begins softly."""
    speed = 2 * math.pi * 440 * 2 ** ((note - 69) / 12) / rate
    return Recording(tuple(
        0.4 * min(1, i / 2000) * (math.sin(speed * i) + 0.4 * math.sin(2 * speed * i)
                                  + 0.2 * math.sin(3 * speed * i))
        for i in range(int(seconds * rate))
    ), rate)  # fmt: skip


# Changing a channel


def test_new_notes_push_others_away():
    channel = score.put_notes(fixed(4), (), [Note(72, 48, 90)])
    assert [(n.at, n.length) for n in channel.notes] == [(0, 48), (48, 24), (72, 48), (144, 48)]
    longer = score.put_notes(fixed(2), (), [Note(96, 96, 70)])
    assert longer.length == 192


def test_every_result_can_be_played():
    """Whatever is put into a channel, the game can wait for all of its times."""
    channel = fixed(4)
    for at in range(0, 40):
        for length in (3, 4, 5, 7, 11):
            new = score.put_notes(channel, (), [Note(at, length, 80)])
            assert read_channel(write_channel(new, 0x2010), 0x2010, 0x2010) == new


def test_commands_stay_in_order():
    channel = fixed(4)
    for at, value in ((96, 1), (0, 2), (96, 3)):
        channel, place = score.add_change(channel, Change(at, INSTRUMENT, bytes((value,))))
        assert channel.changes[place].values[0] == value
    assert [c.values[0] for c in channel.changes] == [2, 1, 3]
    channel, place = score.put_change(channel, 0, Change(144, INSTRUMENT, bytes((2,))))
    assert place == 2 and [c.values[0] for c in channel.changes] == [1, 3, 2]
    assert len(score.remove_change(channel, 1).changes) == 2


def test_length_and_repeat():
    channel = score.set_again(fixed(4), 96)
    assert channel.again == 96
    assert score.set_again(channel, 100).again == 96, "not from the middle of a note"
    short = score.set_length(channel, 72)
    assert short.length == 72 and short.again == 0 and len(short.notes) == 2
    assert score.set_again(channel, None).again is None
    with pytest.raises(DataError):
        score.set_again(channel, 192)
    seen = [note.at for note in score.repeated(channel, 0, 400)]
    assert seen == [192, 240, 288, 336, 384], "only what is heard again"
    assert score.real_time(channel, 200) == 104


# Songs and sounds


def test_changing_a_song(book, session):
    tune = Tune(session, DataRef(SONG, 13))
    channel = tune.channels[0]
    new = score.put_notes(channel, (), [Note(0, 96, 72)])
    tune.write_channel(0, new, "Draw")
    assert tune.channels[0] == new and tune.is_changed and book.is_changed(tune.ref)
    tune.write_channel(7, None, "Remove a channel")
    assert tune.channels[7] is None
    tune.write_channel(7, tune.new_channel(), "Add a channel")
    longest = max(filter(None, tune.channels), key=lambda channel: channel.length)
    assert tune.channels[7].again == longest.again
    tune.restore()
    assert not tune.is_changed
    while session.undo_name:
        session.undo()
    assert not session.is_dirty


def test_clearing(session):
    tune = Tune(session, DataRef(SONG, 13))
    tune.clear()
    assert tune.channels[0].notes == () and not any(tune.channels[1:])
    assert any(c.code == TEMPO for c in tune.channels[0].changes)
    sound = Tune(session, DataRef(SOUND, 20))
    sound.clear()
    assert sound.channels[0].notes == () and sound.channels[1] is None


def test_other_sounds_stay_when_one_grows(session):
    before = [Tune(session, DataRef(SOUND, i)).channels for i in range(128)]
    tune = Tune(session, DataRef(SOUND, 20))
    tune.write_channel(0, score.put_notes(tune.channels[0], (), [Note(0, 12, 70)]), "Draw")
    after = [Tune(session, DataRef(SOUND, i)).channels for i in range(128)]
    assert [i for i in range(128) if before[i] != after[i]] == [20]
    assert [i for i in range(128) if Tune(session, DataRef(SOUND, i)).is_changed] == [20]
    tune.restore()
    assert not session.changed_tables()


def test_too_long_a_sound(session):
    tune = Tune(session, DataRef(SOUND, 20))
    notes = tuple(Note(12 * i, 12, 30 + pow(3, i, 7919) % 60) for i in range(400))
    with pytest.raises(DataError, match="room"):
        tune.write_channel(0, Channel(notes, (), 4800), "Draw")
    assert not session.is_dirty


def test_a_changed_project_exports(rom, session, book):
    """Songs, sounds, instruments and music in the program all reach the new ROM."""
    tune = Tune(session, DataRef(SONG, 13))
    tune.write_channel(1, None, "Remove a channel")
    sound = Tune(session, DataRef(SOUND, 20))
    sound.write_channel(1, None, "Remove a channel")
    recording = voice()
    book.instruments.put(4, make_sample(recording, Plan(60, 0.25)))
    entry = book.places.sections(1)[0].entries[0]
    entry.set(7)
    data = build_rom(session)
    assert len(data) == len(rom.data)
    console = WithSound(data, bytes(base_memory(session)))
    console.play(13)
    check(console, session, 13)
    assert data != rom.data and entry.get() == 7


# Names, places and uses


def test_the_list(book):
    rows = book.rows()
    kinds = [row.ref.kind for row in rows]
    assert kinds.count(INSTRUMENTS) == SAMPLE_COUNT and kinds.count(MUSIC_PLACES) == 3
    assert not any(row.changed for row in rows)
    for row in rows:
        page = book.page(row.ref)
        assert page.name and page.sections
        for entry in (entry for section in page.sections for entry in section.entries):
            entry.get()
        book.technical(row.ref)


def test_own_names_are_seen_everywhere(book, session):
    song, sound = DataRef(SONG, 13), DataRef(SOUND, 20)
    book.rename(song, "Walking")
    book.rename(sound, "Pop")
    book.instruments.rename(1, "Violins")
    assert book.labels.song(13) == "Walking" and "Pop" in book.name(sound)
    assert book.instruments.name(1) == "Violins"
    assert (13, "Walking") in book.places.songs()
    book.rename(song, book.labels.default_song(13))
    assert not session.entries("songNames")[13]


def test_uses(book):
    assert "On maps" in book.uses(DataRef(SONG, 13))
    assert "Attacks and spells" in book.uses(DataRef(SOUND, 20))
    in_songs = book.uses(DataRef(INSTRUMENTS, 1))["In songs"]
    assert {use.data.kind for use in in_songs} == {SONG}


def test_music_in_the_program(book, session):
    for page in range(3):
        for section in book.places.sections(page):
            for entry in section.entries:
                before = entry.get()
                assert before in dict(entry.choices)
                entry.set(5 if before != 5 else 6)
                assert entry.get() == (5 if before != 5 else 6)
        assert book.places.is_changed(page)
        book.restore(DataRef(MUSIC_PLACES, page))
        assert not book.places.is_changed(page)


# Instruments


def test_instruments_of_a_song(book, session):
    tune = Tune(session, DataRef(SONG, 13))
    slots = book.instruments.slots(13)
    with pytest.raises(DataError, match="use this instrument"):
        book.instruments.replace_slot(tune, 0, 0)
    book.instruments.replace_slot(tune, 0, 8)
    assert book.instruments.slots(13) == [8, *slots[1:]]
    book.instruments.replace_slot(tune, len(slots), 11)
    assert book.instruments.slot_for(tune, 11) == OWN_SAMPLE + len(slots)
    book.instruments.replace_slot(tune, len(slots), 0)
    assert len(book.instruments.slots(13)) == len(slots)


def test_too_many_instruments(book, session):
    tune = Tune(session, DataRef(SONG, 13))
    with pytest.raises(DataError, match="has room for 33,536"):
        for number in range(1, 15):
            book.instruments.slot_for(tune, number)


def test_a_new_instrument(book, session):
    sample = make_sample(voice(), Plan(60, 0.25))
    with pytest.raises(DataError):
        book.instruments.add(sample, "Mine")
    session.set_expanded(True)
    number = book.instruments.add(sample, "Mine")
    assert number == SAMPLE_COUNT + 1 and book.instruments.name(number) == "Mine"
    assert book.instruments.sample(number) == sample
    tune = Tune(session, DataRef(SONG, 20))
    book.instruments.slot_for(tune, number)
    with pytest.raises(DataError):
        book.instruments.remove(number)
    tune.restore()
    book.instruments.remove(number)
    assert book.instruments.numbers[-1] == SAMPLE_COUNT


# Recordings


@pytest.mark.parametrize("note", [45, 57.3, 60, 72, 81])
def test_finds_the_note(note):
    assert find_note(voice(note, 0.5)) == pytest.approx(note, abs=0.1)


@pytest.mark.parametrize("speed", [speed for _, speed in SPEEDS])
def test_a_recording_becomes_an_instrument(speed):
    recording = voice(55)
    loop = find_loop(recording, 55)
    plan = Plan(55, speed, loop)
    sample = make_sample(recording, plan)
    assert len(sample.data) == size_of(recording, plan) and brr.repeats(sample.data)
    values = brr.decode(sample.data)
    again = values[sample.loop // brr.BLOCK * brr.VALUES :]
    # Where it goes back, it jumps no further than from one value to the next elsewhere.
    steps = [abs(a - b) for a, b in zip(again, again[1:], strict=False)]
    assert abs(again[0] - again[-1]) <= 1.1 * max(steps)
    # The note A sounds as an A.
    rate = round(32000 * speed_of(sample.tuning))
    heard = Recording(tuple(v / 16384 for v in values), rate, (len(values) - len(again),
                                                              len(values)))  # fmt: skip
    assert find_note(heard) == pytest.approx(69, abs=0.1)


def test_a_part_of_a_recording():
    recording = voice()
    whole = size_of(recording, Plan(60, 0.5))
    assert size_of(recording, Plan(60, 0.5, start=11025, end=33075)) == pytest.approx(
        whole / 2, abs=18
    )
    with pytest.raises(DataError):
        make_sample(recording, Plan(60, 0.5, start=400, end=400))


def test_an_instrument_as_a_file(book, tmp_path):
    for number in (1, 4):
        path = tmp_path / f"{number}.wav"
        sample = book.instruments.sample(number)
        save_sample(path, sample)
        recording = read_recording(path)
        assert len(recording.values) == len(sample.data) // brr.BLOCK * brr.VALUES
        assert (recording.loop is not None) == brr.repeats(sample.data)


def test_tempo_in_beats():
    for tempo in range(30, 256):
        assert tempo_for(bpm(tempo), tempo) == tempo
    assert bpm(tempo_for(120, 0)) == 120


def test_repeat_is_not_a_command(session):
    """The place that a channel repeats from is not lost when commands move over it."""
    tune = Tune(session, DataRef(SONG, 13))
    channel = tune.channels[0]
    volume = next(i for i, c in enumerate(channel.changes) if c.code == VOLUME)
    moved, _ = score.put_change(channel, volume, Change(1000, VOLUME, bytes((0, 0, 9))))
    assert sum(c.code == AGAIN for c in moved.changes) == 1 and moved.again == channel.again
