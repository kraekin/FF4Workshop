"""The game's own code sends songs to its own sound program, and we look at what arrives."""

import pytest
from cpu import Cpu, I, M
from sound_program import load

from ff4workshop.codecs.song import SONG_START, read_song, write_song
from ff4workshop.project.session import Session
from ff4workshop.rom.space import SAMPLE_COUNT
from ff4workshop.services.export import build_rom
from ff4workshop.services.sound.memory import (
    OWN_SAMPLE,
    SAMPLES_AT,
    base_memory,
    sample_data,
    song_memory,
    song_slots,
)

EXEC_SOUND = 0x048004


class WithSound(Cpu):
    """The console with its sound chip connected."""

    def __init__(self, rom: bytes, memory: bytes) -> None:
        super().__init__(rom)
        self.chip = load(rom, memory)
        self.e, self.p, self.db = False, M | I, 0
        # InitSound leaves this: the place of the first instrument.
        self.ram[0x1E60:0x1E62] = SAMPLES_AT.to_bytes(2, "little")

    def _read_io(self, low: int) -> int:
        if 0x2140 <= low < 0x2144:
            for _ in range(24):
                self.chip.step()
            return self.chip.answers[low - 0x2140]
        return super()._read_io(low)

    def _write_io(self, low: int, value: int) -> None:
        if 0x2140 <= low < 0x2144:
            ports = list(self.chip.ports)
            ports[low - 0x2140] = value
            self.chip.ports = tuple(ports)
        super()._write_io(low, value)

    def play(self, song: int) -> None:
        self.ram[0x1E00], self.ram[0x1E01] = 1, song
        self.call(EXEC_SOUND, far=True)
        for _ in range(5000):
            self.chip.step()


def check(console: WithSound, session: Session, song: int) -> None:
    ram, wanted = console.chip.ram, song_memory(session, song)
    script = session.entries("songScripts")[song]
    size = int.from_bytes(script[:2], "little")
    assert ram[SONG_START : SONG_START + size] == wanted[SONG_START : SONG_START + size]
    slots = [number for number in song_slots(session, song) if number]
    # The program may have the instruments in other places, if some were there before.
    for place, number in enumerate(slots):
        entry = 0x1E00 + 4 * (OWN_SAMPLE + place)
        start, loop = (int.from_bytes(ram[entry + i : entry + i + 2], "little") for i in (0, 2))
        first = int.from_bytes(wanted[entry : entry + 2], "little")
        again = int.from_bytes(wanted[entry + 2 : entry + 4], "little")
        data = sample_data(session, number)
        assert ram[start : start + len(data)] == data, f"instrument {place} of song {song}"
        assert loop - start == again - first
        assert ram[0xFF40 + place] == wanted[0xFF40 + place]


def test_original_songs_arrive(rom, session):
    console = WithSound(rom.data, bytes(base_memory(session)))
    for song in (5, 14, 34, 54):
        console.play(song)
        check(console, session, song)


@pytest.mark.parametrize("expanded", [False, True])
def test_changed_songs_and_instruments_arrive(session, expanded):
    session.set_expanded(expanded)
    songs = session.entries("songScripts")
    for number in (2, 9):
        session.separate("songScripts", number)
        session.set_entry("songScripts", number, write_song(read_song(songs[number])))
    session.separate("songScripts", 60)
    session.set_entry("songScripts", 60, songs[11])
    block = bytes((0xC1,)) + bytes(range(8))
    session.set_entry("brrSamples", 6, (9).to_bytes(2, "little") + block)
    slots = [7, 3]
    if expanded:
        session.set_entry("moreSamples", 40, (9).to_bytes(2, "little") + block[::-1][:8] + b"\x01")
        session.set_entry("moreSampleSettings", 40, bytes((0, 0, 0, 0, 0x55)))
        slots.append(SAMPLE_COUNT + 41)
    words = b"".join(number.to_bytes(2, "little") for number in slots)
    session.set_entry("songSamples", 60, words.ljust(32, b"\0"))
    console = WithSound(build_rom(session), bytes(base_memory(session)))
    for song in (2, 60, 9, 69):
        console.play(song)
        check(console, session, song)
