"""One song or one sound effect of a project, to be read and changed channel by channel."""

from dataclasses import replace
from functools import lru_cache

from ff4workshop.codecs.effects import (
    PARTS,
    ROOM,
    START,
    join_effects,
    read_effect,
    split_effects,
)
from ff4workshop.codecs.song import (
    CHANNELS,
    CURVE,
    ECHO,
    ECHO_SOUND,
    ECHO_VOLUME,
    GAIN,
    INSTRUMENT,
    PAN,
    QUARTER,
    SONG_ROOM,
    SUSTAIN,
    TEMPO,
    VOLUME,
    Change,
    Channel,
    Song,
    moved,
    read_song,
    write_song,
)
from ff4workshop.model.data_refs import SONG, SOUND, DataRef
from ff4workshop.project.session import Session
from ff4workshop.services.sound.memory import OWN_SAMPLE, song_memory
from ff4workshop.services.sound.player import Piece
from ff4workshop.services.sound.score import add_change, set_again
from ff4workshop.services.sound.settings import FOR_ALL

SONGS, SAMPLES = "songScripts", "songSamples"
SCRIPTS, POINTERS = "soundEffectScripts", "soundEffectPointers"
Channels = tuple[Channel | None, ...]
_EMPTY = 4 * 4 * QUARTER
_PREVIEW = 20.0
"""Seconds of a sound that never ends."""

read_cached = lru_cache(maxsize=64)(read_song)


@lru_cache(maxsize=4)
def _parts(scripts: bytes, pointers: tuple[bytes, ...]) -> list[bytes]:
    return split_effects(scripts, pointers)


def effect_parts(session: Session, *, original: bool = False) -> list[bytes]:
    entries = session.original if original else session.entries
    return _parts(entries(SCRIPTS)[0], tuple(entries(POINTERS)))


def _places(parts: list[bytes]) -> list[int]:
    at, result = START, []
    for part in parts:
        result.append(at)
        at += len(part)
    return result


@lru_cache(maxsize=512)
def _read_part(script: bytes, place: int) -> Channel | None:
    return read_effect(script, place)


class Tune:
    def __init__(self, session: Session, ref: DataRef) -> None:
        assert ref.kind in (SONG, SOUND)
        self.session, self.ref = session, ref
        self.is_song = ref.kind == SONG

    @property
    def count(self) -> int:
        """How many channels it can have."""
        return CHANNELS if self.is_song else PARTS

    @property
    def channels(self) -> Channels:
        if self.is_song:
            return read_cached(self.session.entries(SONGS)[self.ref.index]).channels
        parts = effect_parts(self.session)
        places, first = _places(parts), PARTS * self.ref.index
        return tuple(_read_part(parts[i], places[i]) for i in range(first, first + PARTS))

    @property
    def length(self) -> int:
        """Until every channel has been heard once."""
        return max((channel.length for channel in self.channels if channel), default=0)

    @property
    def twice(self) -> int:
        """Until the part that repeats has been heard two times."""
        starts = [c.again for c in self.channels if c and c.again is not None]
        return 2 * self.length - max(starts, default=self.length)

    @property
    def is_endless(self) -> bool:
        return any(channel and channel.again is not None for channel in self.channels)

    # Changing

    def write(self, channels: Channels, name: str, merge: object = None) -> None:
        with self.session.step(name, self.ref, merge=merge and (self.ref, merge)):
            if self.is_song:
                old = self.session.entries(SONGS)[self.ref.index]
                self._put_song(write_song(Song(channels), old))
            else:
                old = effect_parts(self.session)
                before = self.channels
                parts: list = list(old)
                for place, channel in enumerate(channels):
                    if channel != before[place]:
                        at = PARTS * self.ref.index + place
                        parts[at] = channel or b""
                self._join(old, parts)

    def _put_song(self, data: bytes) -> None:
        """Songs without notes share their data in the game, so this one gets its own."""
        self.session.separate(SONGS, self.ref.index)
        self.session.set_entry(SONGS, self.ref.index, data)
        self.session.join(SONGS)

    def write_channel(self, number: int, new: Channel | None, name: str, merge=None) -> None:
        channels = list(self.channels)
        channels[number] = new
        self.write(tuple(channels), name, merge)

    def _join(self, old: list[bytes], parts: list) -> None:
        scripts, pointers = join_effects(old, parts)
        self.session.set_entry(SCRIPTS, 0, scripts)
        for index, pointer in enumerate(pointers):
            if self.session.entries(POINTERS)[index] != pointer:
                self.session.set_entry(POINTERS, index, pointer)

    def new_channel(self) -> Channel:
        """An empty channel that repeats as the others do."""
        others = [channel for channel in self.channels if channel]
        longest = max(others, key=lambda channel: channel.length, default=None)
        length = longest.length if longest else _EMPTY
        first = OWN_SAMPLE if self.is_song else 0
        changes = [
            Change(0, VOLUME, bytes((0, 0, 180))), Change(0, PAN, bytes((0, 0, 128))),
            Change(0, INSTRUMENT, bytes((first,))), Change(0, CURVE, bytes((11,))),
            Change(0, GAIN, bytes(1)), Change(0, SUSTAIN, bytes((95,))),
        ]  # fmt: skip
        if self.is_song:
            changes.append(Change(0, ECHO))
        if self.is_song and not others:
            # Without a tempo a song would stand still.
            changes = [
                Change(0, TEMPO, bytes((0, 0, 110))), Change(0, ECHO_VOLUME, bytes((70,))),
                Change(0, ECHO_SOUND, bytes((70, 0))), *changes,
            ]  # fmt: skip
        channel = Channel((), tuple(changes), length)
        if longest and longest.again is not None:
            channel = set_again(channel, longest.again)
        return channel

    def without(self, number: int) -> Channels:
        """All channels but one. What it sets for the whole song goes to another one."""
        channels = list(self.channels)
        gone, channels[number] = channels[number], None
        others = [i for i, channel in enumerate(channels) if channel]
        if gone is None or not others:
            return tuple(channels)
        # Best is one that repeats in the same way.
        to = max(others, key=lambda i: (channels[i].again == gone.again, channels[i].length))
        new = channels[to]
        for change in gone.changes:
            if change.code in FOR_ALL and change.at <= new.length:
                new, _ = add_change(new, change)
        channels[to] = new
        return tuple(channels)

    # The whole

    @property
    def is_changed(self) -> bool:
        if self.is_song:
            return any(
                self.session.entries(key)[self.ref.index]
                != self.session.original(key)[self.ref.index]
                for key in (SONGS, SAMPLES)
            )
        return any(self._part(i, False) != self._part(i, True) for i in range(PARTS))

    def _part(self, number: int, original: bool) -> bytes:
        """A channel of a sound as if it was the first one, to compare it."""
        parts = effect_parts(self.session, original=original)
        at = PARTS * self.ref.index + number
        return moved(parts[at], _places(parts)[at], START)

    def restore(self) -> None:
        with self.session.step("Restore the original", self.ref):
            if self.is_song:
                index = self.ref.index
                if self.session.entries(SONGS)[index] != self.session.original(SONGS)[index]:
                    self._put_song(self.session.original(SONGS)[index])
                self.session.set_entry(SAMPLES, index, self.session.original(SAMPLES)[index])
                return
            old = effect_parts(self.session)
            places, parts = _places(old), list(old)
            for number in range(PARTS):
                at = PARTS * self.ref.index + number
                parts[at] = moved(self._part(number, True), START, places[at])
            self._join(old, parts)

    def clear(self) -> None:
        """A new and empty song."""
        empty: Channels = (None,) * self.count
        with self.session.step("Clear the song" if self.is_song else "Clear the sound", self.ref):
            self.write(empty, "")
            self.write((self.new_channel(), *empty[1:]), "")

    # Room

    @property
    def size(self) -> tuple[int, int]:
        """Bytes used, and bytes there are."""
        if self.is_song:
            entry = self.session.entries(SONGS)[self.ref.index]
            return int.from_bytes(entry[:2], "little"), SONG_ROOM
        return sum(map(len, effect_parts(self.session))), ROOM

    # Listening

    def piece(self, start: int = 0, silent: int = 0) -> Piece:
        if self.is_song:
            return Piece(song_memory(self.session, self.ref.index), start=start, silent=silent)
        longest = _PREVIEW if self.is_endless else None
        # The two channels of a sound are the last two of the sound chip.
        memory = song_memory(self.session, None)
        return Piece(memory, self.ref.index, start, silent << 6, longest=longest)


def song_piece(session: Session, song: int) -> Piece:
    return Tune(session, DataRef(SONG, song)).piece()


def sound_piece(session: Session, number: int, pan: int = 0x80) -> Piece:
    return replace(Tune(session, DataRef(SOUND, number)).piece(), pan=pan)
