"""The ready-made music of the test sheet, as the sound program plays it."""

import json
from importlib import resources

import pytest
from test_sound_loading import WithSound, check

from ff4workshop.model.data_refs import SONG, SOUND, DataRef
from ff4workshop.project.session import Session
from ff4workshop.rom.space import SAMPLE_COUNT
from ff4workshop.services.export import build_rom
from ff4workshop.services.sample_edits import sample
from ff4workshop.services.sound.memory import base_memory, song_slots
from ff4workshop.services.sound.player import Machine
from ff4workshop.services.sound.recording import find_note
from ff4workshop.services.sound.sequencer import RATE, STEP
from ff4workshop.services.sound.tune import Tune
from ff4workshop.services.sound.wav import Recording

_TEXT = resources.files("ff4workshop.data").joinpath("test_sheets.json").read_text("utf-8")
TOWN = 9


@pytest.fixture
def made(rom):
    def make(name: str) -> Session:
        checks = [c for sheet in json.loads(_TEXT)["sheets"] for c in sheet["checks"]]
        start = next(
            c["start"] for c in checks if c["id"].split("/") in (["m15", name], ["m22", name])
        )
        return sample(Session.new(rom, "Test"), start["edit"]).session

    return make


def heard(session: Session, piece, seconds: float) -> list[float]:
    machine, left = Machine(piece), []
    for number, (_, one, _) in enumerate(machine.steps()):
        left += one
        if number * STEP >= seconds * RATE:
            break
    return [value / 32768 for value in left]


def test_a_new_song(made):
    session = made("song")
    tune = Tune(session, DataRef(SONG, TOWN))
    channels = [channel for channel in tune.channels if channel]
    assert {channel.length for channel in channels} == {8 * 192}
    assert all(channel.again == 0 for channel in channels)
    console = WithSound(build_rom(session), bytes(base_memory(session)))
    console.play(TOWN)
    check(console, session, TOWN)
    # The melody alone begins with an E.
    values = heard(session, tune.piece(0, 0b11111110), 0.7)
    assert find_note(Recording(tuple(values), RATE)) == pytest.approx(76, abs=0.4)


def test_a_long_song_with_a_new_instrument(made):
    session = made("full")
    used, most = Tune(session, DataRef(SONG, TOWN)).size
    assert 0.9 * most < used <= most
    assert [n for n in song_slots(session, TOWN) if n] == [SAMPLE_COUNT + 1]
    console = WithSound(build_rom(session), bytes(base_memory(session)))
    for song in (TOWN, 13, TOWN):
        console.play(song)
        check(console, session, song)


def test_a_new_sound(made):
    session = made("sound")
    piece = Tune(session, DataRef(SOUND, 13)).piece()
    values = heard(session, piece, 0.7)
    # Each note is louder at its start, and they go up.
    part = int(0.115 * RATE)
    notes = [find_note(Recording(tuple(values[i * part : (i + 1) * part]), RATE)) for i in range(4)]
    assert None not in notes and [round(b - a) for a, b in zip(notes, notes[1:], strict=False)] == [
        4, 3, 5,
    ]  # fmt: skip


def test_measures_from_another_song(made):
    session = made("mixed")
    tune = Tune(session, DataRef(SONG, TOWN))
    assert tune.length == 2304 + 768 and {c.again for c in tune.channels if c} <= {0}
    console = WithSound(build_rom(session), bytes(base_memory(session)))
    for song in (TOWN, 13, TOWN):
        console.play(song)
        check(console, session, song)


def test_a_copy_of_a_song(made):
    session = made("free")
    console = WithSound(build_rom(session), bytes(base_memory(session)))
    for song in (56, TOWN, 56):
        console.play(song)
        check(console, session, song)


def test_music_in_the_program(made):
    session = made("places")
    data = build_rom(session)
    original = session.rom.data
    changed = [i for i in range(len(data)) if data[i] != original[i]]
    # Two bytes for the songs, and the checksum of the ROM.
    assert len([i for i in changed if not 0x7FDC <= i < 0x7FE0]) == 2
