"""Instruments: what they are, which of them a song uses, and putting recordings in their place."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from math import log2

from ff4workshop.codecs import brr
from ff4workshop.codecs import song as codes
from ff4workshop.codecs.song import INSTRUMENT as USES
from ff4workshop.codecs.song import SONG_START, Change, Channel, Note, Song, write_song
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import INSTRUMENT, DataRef
from ff4workshop.project.session import Session
from ff4workshop.rom.space import MORE_SAMPLES, SAMPLE_COUNT
from ff4workshop.services.data.forms import CHECK, NUMBER, TEXT, Choices, Entry, Section
from ff4workshop.services.labels import Labels
from ff4workshop.services.sound.memory import (
    EFFECT_ROOM,
    OWN_SAMPLE,
    SLOTS,
    base_memory,
    sample_data,
    sample_settings,
    song_slots,
    used_room,
)
from ff4workshop.services.sound.names import instrument_name
from ff4workshop.services.sound.player import Piece
from ff4workshop.services.sound.tune import SAMPLES as SLOT_TABLE
from ff4workshop.services.sound.tune import Tune

DATA, LOOPS, TUNING = "brrSamples", "brrSampleLoopStart", "brrSampleFrequencyMultiplier"
MORE, MORE_SETTINGS = "moreSamples", "moreSampleSettings"
NAMES = "sampleNames"
LAST = SAMPLE_COUNT + MORE_SAMPLES
MIDDLE_A = 69
_LISTEN_LENGTH = 192


@dataclass(frozen=True)
class Sample:
    data: bytes
    loop: int = 0
    """Where it goes on after its end, in bytes."""
    tuning: int = 0


def speed_of(tuning: int) -> float:
    """How fast the A above the middle C is played. 1 is 32,000 values a second."""
    return tuning / 256 if tuning & 0x80 else 1 + tuning / 256


def tuning_for(speed: float) -> int:
    """The nearest tuning. The game can go from half to one and a half."""
    if speed < 1:
        found = round(speed * 256)
        return 0 if found == 256 else max(0x80, found)
    return min(0x7F, round((speed - 1) * 256))


def _cents(tuning: int) -> int:
    return round(1200 * log2(speed_of(tuning)))


class Instruments:
    def __init__(self, session: Session, labels: Labels) -> None:
        self.session, self.labels = session, labels

    @property
    def numbers(self) -> list[int]:
        """Those of the game, and the ones that were added."""
        more = self.session.entries(MORE)
        blank = self.session.original(MORE)
        added = [SAMPLE_COUNT + 1 + i for i in range(MORE_SAMPLES) if more[i] != blank[i]]
        return [*range(1, SAMPLE_COUNT + 1), *added]

    def name(self, number: int) -> str:
        return instrument_name(self.labels, number)

    def choices(self) -> Choices:
        return tuple((number, self.name(number)) for number in self.numbers)

    def sample(self, number: int) -> Sample:
        return Sample(sample_data(self.session, number), *sample_settings(self.session, number))

    # Changing

    def put(self, number: int, sample: Sample, name: str = "Change an instrument",
            merge: object = None) -> None:  # fmt: skip
        brr.check(sample.data)
        if len(sample.data) > EFFECT_ROOM:
            raise DataError(
                f"The instrument has {len(sample.data):,} bytes, and the sound chip has room "
                f"for {EFFECT_ROOM:,}"
            )
        if sample.loop % brr.BLOCK or not 0 <= sample.loop < len(sample.data):
            raise DataError("An instrument cannot repeat from there")
        session, ref = self.session, DataRef(INSTRUMENT, number)
        data = len(sample.data).to_bytes(2, "little") + sample.data
        loop = sample.loop.to_bytes(2, "little")
        with session.step(name, ref, merge=merge and (ref, merge)), self._still_fits(number):
            if number <= SAMPLE_COUNT:
                old = session.entries(LOOPS)[number]
                session.set_entry(DATA, number - 1, data)
                session.set_entry(LOOPS, number, old[:2] + loop)
                session.set_entry(TUNING, number, bytes((sample.tuning,)))
            else:
                place = number - SAMPLE_COUNT - 1
                session.set_entry(MORE, place, data)
                session.set_entry(MORE_SETTINGS, place, bytes(2) + loop + bytes((sample.tuning,)))

    @contextmanager
    def _still_fits(self, number: int) -> Iterator[None]:
        """Refuse a change of an instrument if a song that uses it has no room for it."""
        before = {song: self.used_room(song) for song in self.songs_with(number)}
        yield
        for song, used in before.items():
            if (room := self.used_room(song)) > max(used, self._room_for(song)):
                raise DataError(
                    f"{self.labels.song(song)} uses this instrument too. Its instruments would "
                    f"need {room:,} bytes, and the sound chip has room for {EFFECT_ROOM:,}. "
                    "Choose a smaller one, or remove another one from that song first"
                )

    def add(self, sample: Sample, name: str) -> int:
        """Add an instrument. The ROM needs to have 2 MB for it."""
        if not self.session.expanded:
            raise DataError("New instruments need the ROM to be expanded to 2 MB")
        used = self.numbers
        number = next((n for n in range(SAMPLE_COUNT + 1, LAST + 1) if n not in used), None)
        if number is None:
            raise DataError(f"The game has room for {LAST} instruments")
        with self.session.step("Add an instrument", DataRef(INSTRUMENT, number)):
            self.put(number, sample)
            self.rename(number, name)
        return number

    def rename(self, number: int, name: str) -> None:
        ref = DataRef(INSTRUMENT, number)
        default = instrument_name(self.labels, number) if not self._own(number) else None
        with self.session.step("Rename an instrument", ref, merge=(ref, "name")):
            text = "" if name == default else name.strip()
            self.session.set_entry(NAMES, number, text.encode())

    def _own(self, number: int) -> str:
        return self.labels.own(NAMES, number)

    def songs_with(self, number: int) -> list[int]:
        count = len(self.session.entries(SLOT_TABLE))
        return [song for song in range(count) if number in song_slots(self.session, song)]

    def remove(self, number: int) -> None:
        """Remove one that was added."""
        if songs := self.songs_with(number):
            names = ", ".join(self.labels.song(song) for song in songs[:3])
            raise DataError(f"These songs use it: {names}")
        self.restore(number)

    def _entries_of(self, number: int) -> list[tuple[str, int]]:
        if number <= SAMPLE_COUNT:
            return [(DATA, number - 1), (LOOPS, number), (TUNING, number)]
        place = number - SAMPLE_COUNT - 1
        return [(MORE, place), (MORE_SETTINGS, place)]

    def is_changed(self, number: int) -> bool:
        session = self.session
        return any(
            session.entries(key)[i] != session.original(key)[i]
            for key, i in self._entries_of(number)
        )

    def restore(self, number: int) -> None:
        step = self.session.step("Restore the original", DataRef(INSTRUMENT, number))
        with step, self._still_fits(number):
            for key, index in self._entries_of(number):
                if self.session.entries(key)[index] != self.session.original(key)[index]:
                    self.session.set_entry(key, index, self.session.original(key)[index])

    # The page

    def sections(self, number: int) -> list[Section]:
        now = self.sample(number)
        blocks = len(now.data) // brr.BLOCK

        def change(name: str, **values) -> None:
            self.put(number, replace(self.sample(number), **values), merge=name)

        def repeat(on: int) -> None:
            data = bytearray(self.sample(number).data)
            data[-brr.BLOCK] = data[-brr.BLOCK] & ~2 | (2 if on else 0)
            change("repeats", data=bytes(data))

        def tune(cents: int) -> None:
            old = self.sample(number).tuning
            new = tuning_for(2 ** (cents / 1200))
            if new == old and cents != _cents(old):
                # A step of the field always gets to another tuning.
                new = tuning_for(speed_of(old) + (1 if cents > _cents(old) else -1) / 256)
            change("tuning", tuning=new)

        entries = [
            Entry("Name", TEXT, lambda: self.name(number), lambda t: self.rename(number, t)),
            Entry("Tuning", NUMBER, lambda: _cents(self.sample(number).tuning), tune, (),
                  _cents(0x80), _cents(0x7F), " cents", "100 cents are one note on the keyboard"),
            Entry("Goes on while a note is held", CHECK, lambda: int(brr.repeats(now.data)), repeat,
                  tip="Its last part repeats. Otherwise it ends by itself, like a drum"),
        ]  # fmt: skip
        if brr.repeats(now.data):
            entries.append(
                Entry("Repeats from", NUMBER, lambda: self.sample(number).loop // brr.BLOCK,
                      lambda block: change("loop", loop=block * brr.BLOCK), (), 0, blocks - 1,
                      f" of {blocks}", "In blocks of 16 values")
            )  # fmt: skip
        note = f"{blocks * brr.VALUES:,} values, {len(now.data):,} bytes."
        return [Section("Instrument", tuple(entries), note)]

    # Listening

    def piece(self, number: int, pitch: int = MIDDLE_A) -> Piece:
        """One long note."""
        return sample_piece(self.session, self.sample(number), pitch)

    # The instruments of a song

    def used_room(self, song: int) -> int:
        return used_room(self.session.entries, song)

    def _room_for(self, song: int) -> int:
        """What a song's instruments may need. The ending has more in the original game."""
        return max(EFFECT_ROOM, used_room(self.session.original, song))

    def slots(self, song: int) -> list[int]:
        """The instruments of a song, without the places that are free."""
        slots = song_slots(self.session, song)
        return slots[: slots.index(0)] if 0 in slots else slots

    def put_slots(self, tune: Tune, slots: list[int], name: str) -> None:
        """Change the list, if it still fits in the sound chip."""
        song = tune.ref.index
        numbers = [*slots, *[0] * (SLOTS - len(slots))]
        data = b"".join(number.to_bytes(2, "little") for number in numbers)
        before = self.used_room(song)
        with self.session.step(name, tune.ref):
            old = self.session.entries(SLOT_TABLE)[song]
            self.session.set_entry(SLOT_TABLE, song, data + old[2 * SLOTS :])
            room = self.used_room(song)
            if room > max(before, self._room_for(song)):
                raise DataError(
                    f"The instruments of this song would need {room:,} bytes, and the sound chip "
                    f"has room for {EFFECT_ROOM:,}. Choose a smaller one, or remove one first"
                )

    def replace_slot(self, tune: Tune, place: int, number: int) -> None:
        """Play the notes of one instrument with another one. 0 removes it."""
        slots = self.slots(tune.ref.index)
        if place == len(slots):
            if number:
                self.put_slots(tune, [*slots, number], "Add an instrument")
            return
        if number:
            slots[place] = number
            self.put_slots(tune, slots, "Change an instrument")
            return
        code = OWN_SAMPLE + place
        changes = [one for channel in tune.channels if channel for one in channel.changes]
        if any(one.code == USES and one.values[0] == code for one in changes):
            raise DataError("Notes of the song use this instrument. Give them another one first")
        with self.session.step("Remove an instrument", tune.ref):
            self.put_slots(tune, slots[:place] + slots[place + 1 :], "")
            channels = tuple(c and _moved_down(c, code) for c in tune.channels)
            if channels != tune.channels:
                tune.write(channels, "")

    def slot_for(self, tune: Tune, number: int) -> int:
        """The code for an instrument in a song. It is added to the song if it has to be."""
        slots = self.slots(tune.ref.index)
        if number in slots:
            return OWN_SAMPLE + slots.index(number)
        if len(slots) == SLOTS:
            raise DataError(f"A song can use {SLOTS} instruments")
        self.put_slots(tune, [*slots, number], "Add an instrument")
        return OWN_SAMPLE + len(slots)


def _moved_down(channel: Channel, code: int) -> Channel:
    changes = tuple(
        replace(one, values=bytes((one.values[0] - 1,)))
        if one.code == USES and one.values[0] > code
        else one
        for one in channel.changes
    )
    return replace(channel, changes=changes)


def sample_piece(session: Session, sample: Sample, pitch: int = MIDDLE_A) -> Piece:
    """One long note of an instrument, which does not have to be in the project yet."""
    memory = base_memory(session)
    changes = tuple(
        Change(0, code, bytes(values)) for code, values in (
            (codes.TEMPO, (0, 0, 110)), (codes.VOLUME, (0, 0, 220)), (codes.PAN, (0, 0, 128)),
            (codes.INSTRUMENT, (OWN_SAMPLE,)), (codes.CURVE, (11,)), (codes.GAIN, (0,)),
            (codes.SUSTAIN, (95,)),
        )
    )  # fmt: skip
    channel = Channel((Note(0, _LISTEN_LENGTH, pitch),), changes, _LISTEN_LENGTH)
    script = write_song(Song((channel, *[None] * 7)))[2:]
    memory[SONG_START : SONG_START + len(script)] = script
    start = 0x3000
    entry = 0x1E00 + 4 * OWN_SAMPLE
    memory[start : start + len(sample.data)] = sample.data
    memory[entry : entry + 4] = start.to_bytes(2, "little") + (start + sample.loop).to_bytes(
        2, "little"
    )
    memory[0xFF00 + OWN_SAMPLE] = sample.tuning
    return Piece(bytes(memory))
