"""The player in Python against the game's own sound program."""

import time

import pytest
from sound_program import load, play_effect, play_song, step

from ff4workshop.codecs import brr
from ff4workshop.codecs.song import SONG_START
from ff4workshop.services.sound.memory import base_memory, song_memory
from ff4workshop.services.sound.mixer import Mixer
from ff4workshop.services.sound.player import Machine, Piece, Player
from ff4workshop.services.sound.sequencer import RATE, STEP, Sequencer
from ff4workshop.services.sound.wav import read_recording, save_piece


def compare(name: str, chip, player: Sequencer, steps: int, begins: bool = True) -> None:
    for number in range(steps):
        step(chip)
        player.step()
        if number or not begins:
            assert chip.dsp == player.registers, f"{name} after {number} steps"


@pytest.mark.parametrize("part", range(5))
def test_songs(rom, session, part):
    for song in range(part, 70, 5):
        memory = song_memory(session, song)
        chip, player = load(rom.data, memory), Sequencer(memory)
        play_song(chip)
        player.play_song()
        compare(f"song {song}", chip, player, 900)


def test_sound_effects_over_a_song(rom, session):
    memory = song_memory(session, 1)
    chip, player = load(rom.data, memory), Sequencer(memory)
    play_song(chip)
    player.play_song()
    compare("the song", chip, player, 100)
    for effect in range(128):
        play_effect(chip, effect, effect * 2)
        player.play_effect(effect, effect * 2)
        compare(f"effect {effect}", chip, player, 90 + effect % 7)


def tone_memory(session, pitch: int) -> bytes:
    """A song with one note of a pure tone that has 64 samples a wave, 500 Hz when it is an A."""
    from math import pi, sin

    memory = base_memory(session)
    values = [round(12000 * sin(2 * pi * i / 64)) for i in range(64)]
    data = brr.encode(values, 0)
    memory[0x3000 : 0x3000 + len(data)] = data
    memory[0x1F00:0x1F04] = bytes((0, 0x30, 0, 0x30))
    script = bytes((
        0xD2, 0, 0, 120, 0xF2, 0, 0, 255, 0xF3, 0, 0, 128, 0xDB, 0x40, 0xDC, 11, 0xDD, 0,
        0xDE, 101, 0xDA, pitch // 12, pitch % 12 * 15, 0xF1,
    ))  # fmt: skip
    memory[SONG_START] = 0x10
    memory[SONG_START + 1] = 0x20
    memory[SONG_START + 2 : SONG_START + 16] = bytes(14)
    memory[SONG_START + 16 : SONG_START + 16 + len(script)] = script
    return bytes(memory)


@pytest.mark.parametrize(("pitch", "wanted"), [(69, 500), (57, 250), (81, 1000), (72, 594.6)])
def test_pitch(session, pitch, wanted):
    heard: list[int] = []
    for _, left, _ in Machine(Piece(tone_memory(session, pitch))).steps():
        heard += left
        if len(heard) >= RATE // 2:
            break
    heard = heard[4000:]
    rises = [i for i in range(1, len(heard)) if heard[i - 1] < 0 <= heard[i]]
    measured = (len(rises) - 1) * RATE / (rises[-1] - rises[0])
    assert measured == pytest.approx(wanted, rel=0.01)


def test_channels_can_be_silent(session):
    memory = song_memory(session, 1)
    player, mixer = Sequencer(memory), Mixer(memory)
    player.play_song()
    mixer.silent = 0xFF
    for _ in range(300):
        player.step()
        left, right = mixer.render(player.registers)
        assert not any(left) and not any(right)


class Speaker:
    """An output that nobody hears."""

    def __init__(self) -> None:
        self.data = bytearray()
        self.closed = False

    def write(self, data: bytes) -> None:
        self.data += data

    def played(self) -> int:
        return len(self.data) // 4

    def drain(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


def wait(player: Player) -> None:
    end = time.monotonic() + 20
    while player.is_playing:
        assert time.monotonic() < end
        time.sleep(0.01)


def test_playing_in_the_background(session):
    speakers = []

    def speaker() -> Speaker:
        speakers.append(Speaker())
        return speakers[-1]

    player = Player(speaker)
    player.play(Piece(song_memory(session, 1), longest=2))
    wait(player)
    assert len(speakers[0].data) // 4 == pytest.approx(2 * RATE, abs=STEP)
    assert speakers[0].closed and any(speakers[0].data)
    assert speakers[0].data[-4:] == bytes(4)
    player.play(Piece(song_memory(session, 1), start=500))
    while not speakers[1].data:
        time.sleep(0.01)
    assert player.tick >= 500
    player.play(Piece(bytes(base_memory(session)), effect=17))
    assert speakers[1].closed
    wait(player)
    assert player.tick is None and any(speakers[2].data)


def test_no_device():
    def broken() -> Speaker:
        raise OSError("Windows could not open the device for sound")

    player = Player(broken)
    player.play(Piece(bytes(0x10000)))
    assert not player.is_playing and "could not open" in player.blocked


def test_saving_and_reading_a_file(session, tmp_path):
    path = tmp_path / "song.wav"
    seen: list[int] = []
    piece = Piece(song_memory(session, 3))
    assert save_piece(path, piece, 768, lambda percent: not seen.append(percent))
    recording = read_recording(path)
    assert recording.rate == RATE and max(recording.values) > 0.05
    assert 4 < len(recording.values) / RATE < 15
    assert seen == sorted(seen)
    other = tmp_path / "stopped.wav"
    assert not save_piece(other, piece, 768, lambda percent: False)
    assert not other.exists()
