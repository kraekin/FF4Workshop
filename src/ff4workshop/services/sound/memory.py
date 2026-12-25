"""What is in the sound chip's memory while a song plays."""

from collections.abc import Callable

from ff4workshop.codecs.effects import START as EFFECTS_AT
from ff4workshop.codecs.song import SONG_START
from ff4workshop.errors import DataError
from ff4workshop.model.entries import Entries
from ff4workshop.project.session import Session
from ff4workshop.rom.space import SAMPLE_COUNT

SAMPLES_AT, SAMPLE_ROOM = 0x3000, 0x8300
EFFECT_ROOM = EFFECTS_AT - SAMPLES_AT
"""Instruments that need more than this overwrite sound effects."""
OWN_SAMPLE = 0x40
"""Number of the first instrument of a song. Those before it are for sound effects."""
SLOTS = 16
_LISTS = (
    ("soundEffectScripts", EFFECTS_AT), ("soundEffectSamples", 0xCA70),
    ("soundEffectSamplePointers", 0x1E00), ("soundEffectTuning", 0xFF00),
    ("volumeCurves", 0xF900), ("volumeCurvePointers", 0x1D00), ("soundEffectPointers", 0xFD00),
)  # fmt: skip


def song_slots(session: Session, song: int) -> list[int]:
    """The number of the instrument in each of the 16 places of a song. 0 is none."""
    return _slots_in(session.entries, song)


def _slots_in(source: Callable[[str], Entries], song: int) -> list[int]:
    data = source("songSamples")[song]
    return [int.from_bytes(data[at : at + 2], "little") for at in range(0, 2 * SLOTS, 2)]


def used_room(source: Callable[[str], Entries], song: int) -> int:
    """How much the instruments of a song need, in the project or in the original game."""
    return sum(len(_sample_in(source, number)) for number in _slots_in(source, song) if number)


def sample_data(session: Session, number: int) -> bytes:
    """An instrument as the sound chip has it. Their numbers begin at 1."""
    return _sample_in(session.entries, number)


def _sample_in(source: Callable[[str], Entries], number: int) -> bytes:
    place = number - 1
    if place < SAMPLE_COUNT:
        data = source("brrSamples")[place]
    else:
        data = source("moreSamples")[place - SAMPLE_COUNT]
    return data[2 : 2 + int.from_bytes(data[:2], "little")]


def sample_settings(session: Session, number: int) -> tuple[int, int]:
    """Where an instrument goes on after its end, in bytes, and its tuning."""
    if number <= SAMPLE_COUNT:
        loop = session.entries("brrSampleLoopStart")[number]
        return int.from_bytes(loop[2:4], "little"), session.entries("brrSampleFrequencyMultiplier")[
            number
        ][0]
    data = session.entries("moreSampleSettings")[number - SAMPLE_COUNT - 1]
    return int.from_bytes(data[2:4], "little"), data[4]


def base_memory(session: Session) -> bytearray:
    """The memory with only what every song has: the sound effects."""
    memory = bytearray(0x10000)
    for key, at in _LISTS:
        data = b"".join(session.entries(key))
        memory[at : at + len(data)] = data
    return memory


def song_memory(session: Session, song: int | None, script: bytes | None = None) -> bytes:
    """The memory for a song. The script is for a song that is being edited."""
    memory = base_memory(session)
    if song is None:
        return bytes(memory)
    if script is None:
        data = session.entries("songScripts")[song]
        script = data[2 : 2 + int.from_bytes(data[:2], "little")]
    if len(script) > SAMPLES_AT - SONG_START:
        raise DataError("The song is too long for the sound chip")
    memory[SONG_START : SONG_START + len(script)] = script
    add_samples(memory, session, song_slots(session, song))
    return bytes(memory)


def add_samples(memory: bytearray, session: Session, slots: list[int]) -> None:
    at = SAMPLES_AT
    for place, number in enumerate(slots):
        if not number:
            break
        data = sample_data(session, number)
        if at + len(data) > 0xF900:
            raise DataError("The instruments do not fit in the sound chip")
        loop, tuning = sample_settings(session, number)
        entry = 0x1E00 + 4 * (OWN_SAMPLE + place)
        memory[at : at + len(data)] = data
        memory[entry : entry + 4] = at.to_bytes(2, "little") + (at + loop).to_bytes(2, "little")
        memory[0xFF00 + OWN_SAMPLE + place] = tuning
        at += len(data)
