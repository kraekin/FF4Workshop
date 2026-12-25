"""Reading MIDI files, and making songs from them."""

import random

import pytest
from midi_file import midi_file, note, tempo, track

from ff4workshop.codecs.song import AGAIN, CHANNELS, INSTRUMENT, LONGEST, TEMPO, VOLUME, read_song
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import SONG, DataRef
from ff4workshop.services.labels import Labels
from ff4workshop.services.sound.arrange import (
    Choice,
    Plan,
    arrange,
    guess_choice,
    guess_grid,
    measures,
)
from ff4workshop.services.sound.instruments import Instruments
from ff4workshop.services.sound.midi import read_midi, volume_at
from ff4workshop.services.sound.recording import find_note
from ff4workshop.services.sound.tune import Tune
from ff4workshop.services.sound.wav import read_recording, save_piece


def tune_file() -> bytes:
    """Sixteen measures with a melody, chords, a bass and drums."""
    melody, chords, bass, drums = ([] for _ in range(4))
    for measure in range(16):
        at = measure * 1920
        for i, key in enumerate((72, 74, 76, 79, 76, 74, 72, 67)):
            melody += note(at + i * 240, 230, key + measure % 4, 0, 90 + i)
            drums += note(at + i * 240, 60, 42, 9, 60)
        for key in (60, 64, 67):
            chords += note(at, 1900, key + measure % 4, 1)
        for i in range(4):
            bass += note(at + i * 480, 400, 36 + measure % 4, 2)
            drums += note(at + i * 480, 60, 38 if i % 2 else 36, 9)
    first = [tempo(0, 130), tempo(1920 * 8, 150), (0, b"\xff\x58\x04\x04\x02\x18\x08")]
    return midi_file(
        track(first), track([*melody, (0, b"\xc0\x49")], "Melody"),
        track([*chords, (0, b"\xc1\x30")]), track([*bass, (0, b"\xc2\x20")]), track(drums),
    )  # fmt: skip


@pytest.fixture
def instruments(session) -> Instruments:
    return Instruments(session, Labels(session))


def plan_for(midi, **more) -> Plan:
    return Plan(tuple(guess_choice(part) for part in midi.parts), guess_grid(midi), **more)


def test_reads_parts_and_tempo():
    midi = read_midi(tune_file())
    assert [(p.name, p.channel, p.program, len(p.notes)) for p in midi.parts] == [
        ("Melody", 0, 73, 128), ("", 1, 48, 48), ("", 2, 32, 64), ("", 9, 0, 192),
    ]  # fmt: skip
    assert [(at, round(beats)) for at, beats in midi.tempos] == [(0, 130), (15360, 150)]
    assert midi.beats == 4 and measures(midi) == 16
    assert midi.parts[0].notes[1].length == 230


def test_short_forms_of_events():
    """Events without their first byte, notes that end with speed 0, and system messages."""
    body = [
        (0, b"\xf0\x03\x01\x02\xf7"), (0, bytes((0x90, 60, 100))), (10, bytes((62, 100))),
        (50, bytes((60, 0))), (60, bytes((62, 0))), (70, bytes((0xE0, 0, 64))),
    ]  # fmt: skip
    notes = read_midi(midi_file(track(body), kind=0)).parts[0].notes
    assert [(n.at, n.length, n.key) for n in notes] == [(0, 50, 60), (10, 50, 62)]


def test_pedal_volume_and_notes_that_never_end():
    body = [
        (0, bytes((0xB0, 64, 127))), *note(0, 100, 60), (400, bytes((0xB0, 64, 0))),
        (0, bytes((0xB0, 7, 80))), (200, bytes((0xB0, 11, 64))),
        (500, bytes((0x90, 65, 90))), (700, bytes((0xB0, 1, 0))),
    ]  # fmt: skip
    part = read_midi(midi_file(track(body))).parts[0]
    assert [(n.at, n.length) for n in part.notes] == [(0, 400), (500, 200)]
    assert (volume_at(part, 0), volume_at(part, 300)) == (80, 40)


@pytest.mark.parametrize(
    ("data", "words"),
    [
        (b"", "cut short"), (b"RIFF1234WAVE", "not a MIDI"), (tune_file()[:200], "cut short"),
        (midi_file(track([])), "no notes"), (midi_file(track(note(0, 9, 60)), kind=2), "several"),
        (midi_file(track(note(0, 9, 60)), division=0xE728), "seconds"),
        (midi_file(track([(0, b"\x12\x13")])), "not allowed"),
    ],
)  # fmt: skip
def test_bad_files(data, words):
    with pytest.raises(DataError, match=words):
        read_midi(data)


def test_every_cut_is_an_error_or_a_song():
    """Broken files never end in another error, and never go on for ever."""
    data = tune_file()
    for end in range(0, len(data), 37):
        broken = data[:end] + bytes((end & 0xFF,)) + data[end + 1 :]
        for one in (data[:end], broken):
            try:
                read_midi(one)
            except DataError:
                pass


def test_makes_a_song(instruments, session):
    midi = read_midi(tune_file())
    assert guess_grid(midi) == 12
    result = arrange(midi, plan_for(midi), instruments)
    # A melody, three voices of the chords, the bass, and two channels of drums.
    channels = [channel for channel in result.song.channels if channel]
    assert len(channels) == 7 and result.dropped == 0 and result.total == 432
    assert {channel.length for channel in channels} == {16 * 192}
    assert all(channel.again == 0 for channel in channels)
    tempos = [change for change in channels[0].changes if change.code == TEMPO]
    assert [change.at for change in tempos] == [0, 8 * 192]
    assert not any(c.code == TEMPO for channel in channels[1:] for c in channel.changes)
    assert not result.problem(session)
    tune = Tune(session, DataRef(SONG, 5))
    result.put(instruments, tune)
    assert tune.channels == result.song.channels
    assert instruments.slots(5) == list(result.slots)
    assert tune.size[0] == result.size
    session.undo()
    assert not tune.is_changed


def test_repeats_with_the_right_settings(instruments):
    """What a channel plays after going back does not depend on how it ended."""
    midi = read_midi(tune_file())
    for again in (1, 9):
        result = arrange(midi, plan_for(midi, again=again), instruments)
        place = (again - 1) * 192
        for channel in filter(None, result.song.channels):
            changes = list(channel.changes)
            at = next(i for i, change in enumerate(changes) if change.code == AGAIN)
            assert changes[at].at == channel.again == place
            first = next(note for note in channel.notes if note.at >= place)
            codes = {change.code for change in changes[at:] if change.at <= first.at}
            assert {INSTRUMENT, VOLUME} <= codes
            assert not any(note.at < place < note.end for note in channel.notes)


def test_a_part_of_the_file(instruments):
    midi = read_midi(tune_file())
    result = arrange(midi, plan_for(midi, first=9, last=10, again=10), instruments)
    channels = [channel for channel in result.song.channels if channel]
    assert {channel.length for channel in channels} == {2 * 192}
    assert {channel.again for channel in channels} == {192}
    tempo = next(change for change in channels[0].changes if change.code == TEMPO)
    assert tempo.values[2] == round(150 / 1.0851)


def test_more_than_eight_notes_at_once(instruments):
    chord = [event for key in range(40, 52) for event in note(0, 1000, key)]
    midi = read_midi(midi_file(track(chord)))
    result = arrange(midi, Plan((Choice(),)), instruments)
    assert all(result.song.channels) and result.dropped == 12 - CHANNELS


def test_left_over_notes_fill_gaps(instruments):
    """Nine parts, of which one only plays where another is silent."""
    parts = [track(note(0, 1920, 60 + i, i)) for i in range(8)]
    parts[0] = track(note(0, 480, 60))
    late = track(note(960, 480, 72, 8))
    midi = read_midi(midi_file(*parts, late))
    result = arrange(midi, Plan((Choice(),) * 9), instruments)
    assert result.dropped == 0
    assert any(len(channel.notes) == 2 for channel in result.song.channels)


def test_too_long_a_song_is_refused(instruments, session):
    keys = random.Random(4).choices(range(48, 88), k=4000)
    events = [e for i, key in enumerate(keys) for e in note(i * 120, 100, key, 0, 40 + key)]
    midi = read_midi(midi_file(track(events)))
    result = arrange(midi, plan_for(midi), instruments)
    assert "too long" in result.problem(session)
    with pytest.raises(DataError):
        result.put(instruments, Tune(session, DataRef(SONG, 5)))
    assert not session.is_dirty


@pytest.mark.parametrize("number", [1, 2, 3, 5, 6, 7, 8, 9, 11])
def test_notes_sound_as_written(instruments, session, tmp_path, number):
    """The game's instruments are recorded in several octaves. An A has to be an A."""
    midi = read_midi(midi_file(track(note(0, 3000, 69))))
    result = arrange(midi, Plan((Choice(True, number),)), instruments)
    path = tmp_path / "a.wav"
    save_piece(path, result.piece(session), 190)
    assert find_note(read_recording(path)) == pytest.approx(69, abs=0.3)


def test_round_trip_of_what_is_made(instruments):
    from ff4workshop.codecs.song import write_song

    midi = read_midi(tune_file())
    for grid in (3, 4, 6, 8, 12, 16):
        plan = plan_for(midi, again=3)
        plan = Plan(plan.choices, grid, True, 3)
        song = arrange(midi, plan, instruments).song
        assert read_song(write_song(song)) == song


def test_a_part_that_begins_where_the_song_repeats(instruments):
    """Its first note needs its settings each time, not only at the start of the song."""
    melody = [event for i in range(12) for event in note(i * 480, 400, 72)]
    part = [*note(1920, 900, 60, 1, 127), *note(3840, 900, 60, 1, 10)]
    midi = read_midi(midi_file(track(melody), track(part)))
    result = arrange(midi, Plan((Choice(), Choice()), 12, True, 2), instruments)
    changes = result.song.channels[1].changes
    place = next(i for i, change in enumerate(changes) if change.code == AGAIN)
    codes = [c.code for c in changes[place:] if c.at == 192]
    assert changes[place].at == 192 and {INSTRUMENT, VOLUME} <= set(codes)


@pytest.mark.parametrize(("at", "wanted"), [
    (0, [(0, 60)]), (1, [(0, 60)]), (59, [(0, 60)]), (61, [(0, 120), (12, 60)]),
])  # fmt: skip
def test_a_tempo_just_after_the_start(instruments, at, wanted):
    from ff4workshop.services.sound.changes import bpm

    events = [event for i in range(16) for event in note(i * 480, 400, 60)]
    midi = read_midi(midi_file(track([tempo(at, 60)]), track(events)))
    result = arrange(midi, Plan((Choice(),)), instruments)
    tempos = [c for c in result.song.channels[0].changes if c.code == TEMPO and c.at < 200]
    assert [(c.at, bpm(c.values[2])) for c in dict.fromkeys(tempos)] == wanted


@pytest.mark.parametrize("octaves", [0, 4])
def test_notes_that_are_too_high(instruments, octaves):
    """They are played in the highest octave that the sound chip can play."""
    from ff4workshop.services.sound.commands import frequency

    midi = read_midi(midi_file(track([e for i in range(12) for e in note(i * 480, 400, 100 + i)])))
    result = arrange(midi, Plan((Choice(octaves=octaves),)), instruments)
    notes = result.song.channels[0].notes
    tuning = instruments.sample(1).tuning
    assert [n.pitch % 12 for n in notes] == [(100 + i) % 12 for i in range(12)]
    for one in notes:
        low = frequency(one.pitch - 12, tuning)
        assert frequency(one.pitch, tuning) == pytest.approx(2 * low, abs=4)
        assert frequency(one.pitch, tuning) < 0x4000


def test_too_many_measures(instruments, session):
    events = [e for i in range(4200) for e in note(i * 1920, 1800, 60 + i % 4)]
    result = arrange(read_midi(midi_file(track(events))), Plan((Choice(),)), instruments)
    assert result.song.channels[0].length > LONGEST
    assert "16,666 beats" in result.problem(session) and result.size
    with pytest.raises(DataError):
        result.put(instruments, Tune(session, DataRef(SONG, 5)))
    assert not session.is_dirty
