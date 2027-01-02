"""Ready-made edits of songs, sounds and instruments for the test sheets."""

import math
import random
from collections.abc import Sequence

from ff4workshop.codecs import song as codes
from ff4workshop.codecs.song import AGAIN, Change, Channel, Note
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import SONG, SOUND, DataRef
from ff4workshop.services.sound.book import SoundBook
from ff4workshop.services.sound.measures import copy, paste
from ff4workshop.services.sound.memory import OWN_SAMPLE
from ff4workshop.services.sound.recording import Plan, make_sample
from ff4workshop.services.sound.score import settle
from ff4workshop.services.sound.tune import Tune
from ff4workshop.services.sound.wav import Recording

_RATE, _BELL = 32000, 72
_SCALE = (60, 62, 64, 67, 69, 72, 74, 76, 79, 81)
_MANY = 3500


class MusicEdits:
    def __init__(self, book: SoundBook) -> None:
        self._book = book

    def _tune(self, kind: str, index: int) -> Tune:
        return Tune(self._book.session, DataRef(kind, index))

    def compose(self, song: int, tempo: int, parts: Sequence[Sequence], times: int = 1) -> None:
        """Put another song in place of one. Each part has an instrument, a volume and notes.

        A note is a pitch and its ticks. A pitch of -1 is a rest.
        """
        tune, instruments = self._tune(SONG, song), self._book.instruments
        slots = list(dict.fromkeys(part[0] for part in parts))
        channels: list[Channel | None] = []
        for place, (number, volume, notes) in enumerate(parts):
            start = [
                Change(0, AGAIN), Change(0, codes.TEMPO, bytes((0, 0, tempo))),
                Change(0, codes.ECHO_VOLUME, bytes((70,))),
                Change(0, codes.ECHO_SOUND, bytes((70, 0))),
            ] if not place else [Change(0, AGAIN)]  # fmt: skip
            start += _voice(OWN_SAMPLE + slots.index(number), volume)
            start.append(Change(0, codes.ECHO))
            channels.append(_channel(start, list(notes) * times))
        tune.write((*channels, *[None] * (tune.count - len(channels))), "Compose")
        instruments.put_slots(tune, slots, "Compose")

    def fill(self, song: int, instrument: int, tempo: int) -> None:
        """Fill nearly all the room of a song with a long and slow tune that hardly repeats."""
        tune, notes = self._tune(SONG, song), []
        numbers = random.Random(15)
        at = 0
        for _ in range(_MANY):
            at = max(0, min(len(_SCALE) - 1, at + numbers.choice((-2, -1, 1, 2))))
            notes.append((_SCALE[at], numbers.choice((24, 24, 48))))
        self.compose(song, tempo, [(instrument, 200, notes)])
        if tune.size[0] < 0.9 * tune.size[1]:
            raise DataError("The tune does not fill the song")

    def copy(self, song: int, to: int) -> None:
        """Put a song in place of another one."""
        self._book.copy_song(song, to)

    def insert(self, song: int, start: int, end: int, to: int, at: int) -> None:
        """Insert a part of one song into another one, with its instruments."""
        part = copy(self._tune(SONG, song), self._book.instruments, start, end)
        paste(self._tune(SONG, to), self._book.instruments, part, at, move=True)

    def sound(self, number: int, tone: int, notes: Sequence[Sequence[int]]) -> None:
        """Put notes in place of a sound effect."""
        tune = self._tune(SOUND, number)
        tune.write((_channel(_voice(tone, 220), notes), None), "Compose")

    def place(self, page: int, name: str, song: int) -> None:
        """Choose another song that the program plays, by its name in the window."""
        entries = [e for part in self._book.places.sections(page) for e in part.entries]
        entry = next((entry for entry in entries if entry.name == name), None)
        if entry is None:
            raise DataError(f"The program has no music called {name}")
        entry.set(song)

    def bell(self, number: int = 0) -> None:
        """Make a bell and put it in place of an instrument, or add it as a new one."""
        sample = make_sample(_bell(), Plan(_BELL, 0.5))
        if number:
            self._book.instruments.put(number, sample)
        else:
            self._book.instruments.add(sample, "Bell")

    def tempo(self, song: int, tempo: int) -> None:
        """Play a song faster or slower."""
        tune = self._tune(SONG, song)
        for number, channel in enumerate(tune.channels):
            if channel and any(change.code == codes.TEMPO for change in channel.changes):
                changes = tuple(
                    Change(one.at, one.code, bytes((0, 0, tempo))) if one.code == codes.TEMPO
                    else one for one in channel.changes
                )  # fmt: skip
                new = Channel(channel.notes, changes, channel.length)
                tune.write_channel(number, new, "Change the tempo")


def _voice(instrument: int, volume: int) -> list[Change]:
    return [
        Change(0, codes.INSTRUMENT, bytes((instrument,))), Change(0, codes.CURVE, bytes((11,))),
        Change(0, codes.GAIN, bytes((0,))), Change(0, codes.SUSTAIN, bytes((95,))),
        Change(0, codes.VOLUME, bytes((0, 0, volume))), Change(0, codes.PAN, bytes((0, 0, 128))),
    ]  # fmt: skip


def _channel(changes: list[Change], notes: Sequence[Sequence[int]]) -> Channel:
    at, made = 0, []
    for pitch, length in notes:
        if pitch >= 0:
            made.append(Note(at, length, pitch))
        at += length
    return settle(Channel(tuple(made), tuple(changes), at))


def _bell() -> Recording:
    """A tone that rings out, with the parts that make a bell sound like metal."""
    base = 2 * math.pi * 440 * 2 ** ((_BELL - 69) / 12) / _RATE
    parts = ((1.0, 0.5, 5.0), (2.76, 0.3, 9.0), (5.4, 0.2, 16.0))
    return Recording(tuple(
        sum(loud * math.sin(base * more * i) * math.exp(-i / _RATE * fade)
            for more, loud, fade in parts)
        for i in range(int(0.7 * _RATE))
    ), _RATE)  # fmt: skip
