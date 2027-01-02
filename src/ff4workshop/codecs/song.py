"""Songs and sound effects as the sound program reads them.

A song has up to 8 channels. The script of a channel has notes, rests and commands, and it can
repeat parts. Here a channel is what is heard: notes and changes on a line of time, with every
repeated part written out. Packing finds the parts that repeat again, so a song that was changed
is as short as the original ones.

The meaning of the commands comes from the notes of everything8215/ff4 (GPL-3.0), corrected where
the code of the sound program says something else.
"""

from dataclasses import dataclass, replace
from functools import lru_cache

from ff4workshop.errors import DataError

LENGTHS = (192, 144, 96, 72, 64, 48, 36, 32, 24, 16, 12, 8, 6, 4, 3)
"""How long notes can be. A quarter note is 48."""
QUARTER = 48
_TOO_SHORT = {1, 2, 5}
"""The only times that no lengths add up to."""
REST, HOLD, COMMANDS = 0xB4, 0xC3, 0xD2
"""The first rest, the first command that makes a note longer, and the first other command."""
TEMPO, ECHO_VOLUME, ECHO_SOUND = 0xD2, 0xD4, 0xD5
SLIDE, TREMOLO, VIBRATO, SWEEP = 0xD6, 0xD7, 0xD8, 0xD9
OCTAVE, INSTRUMENT, CURVE, GAIN, SUSTAIN, NOISE_PITCH = 0xDA, 0xDB, 0xDC, 0xDD, 0xDE, 0xDF
LOOP, UP, DOWN = 0xE0, 0xE1, 0xE2
SLIDE_OFF, TREMOLO_OFF, VIBRATO_OFF, SWEEP_OFF = 0xE6, 0xE7, 0xE8, 0xE9
ECHO, ECHO_OFF, NOISE, NOISE_OFF, BEND, BEND_OFF = 0xEA, 0xEB, 0xEC, 0xED, 0xEE, 0xEF
LOOP_END, END, VOLUME, PAN, JUMP, LAST_TIME = 0xF0, 0xF1, 0xF2, 0xF3, 0xF4, 0xF5
_LAST = 0xF5
_SIZES = (3, 3, 1, 2, 3, 3, 3, 3, 1, 1, 1, 1, 1, 1, 1, *(0,) * 15, 0, 0, 3, 3, 2, 3)
AGAIN = 0x100
"""Not a command of the game: from here to the end the channel repeats for ever."""

CHANNELS, SONG_START, SONG_ROOM = 8, 0x2000, 0x1000
_DEEPEST = 4
LONGEST = 800_000
"""Ticks that a channel can have. The longest notes that a song has room for take less."""
_MOST = 4 * LONGEST
"""Reading goes on until the script is again where it was, which can take longer than the
channel. After this many ticks it never ends."""


def size_of(code: int) -> int:
    """How many values follow a command."""
    return _SIZES[code - COMMANDS] if COMMANDS <= code <= _LAST else 0


@dataclass(frozen=True, order=True)
class Note:
    at: int
    length: int
    pitch: int
    """12 for each octave. 69 is the A above the middle C, 440 Hz with most instruments."""

    @property
    def end(self) -> int:
        return self.at + self.length


@dataclass(frozen=True)
class Change:
    """A command, or the place that the channel repeats from."""

    at: int
    code: int
    values: bytes = b""


@dataclass(frozen=True)
class Channel:
    notes: tuple[Note, ...] = ()
    changes: tuple[Change, ...] = ()
    """In their order. The ones at the start of a note come before it."""
    length: int = 0

    @property
    def again(self) -> int | None:
        """Where it repeats from."""
        return next((change.at for change in self.changes if change.code == AGAIN), None)


@dataclass(frozen=True)
class Song:
    channels: tuple[Channel | None, ...]


# Reading


@dataclass
class _Reader:
    data: bytes
    start: int

    def byte(self, at: int) -> int:
        if not 0 <= at - self.start < len(self.data):
            raise DataError("The script leaves its place")
        return self.data[at - self.start]

    def word(self, at: int) -> int:
        return self.byte(at) | self.byte(at + 1) << 8


def read_channel(data: bytes, start: int, at: int) -> Channel:
    """Follow a script from its first byte. The start is where the data is in the sound chip."""
    reader = _Reader(data, start)
    notes: list[Note] = []
    changes: list[Change] = []
    time = octave = 0
    ringing = False
    loops: list[tuple[int, int, int]] = []
    """Of each repeated part we are in: its start, how often it still runs, and which time it is."""
    seen: dict[tuple, tuple[int, int]] = {}
    passed: dict[int, tuple[int, int]] = {}
    """When each byte was reached first, and after how many changes."""
    turns: list[tuple[int, tuple[int, int]]] = []
    """When the script went to another place, and when it had been there first."""
    while time < _MOST:
        passed.setdefault(at, (time, len(changes)))
        state = at, octave, ringing, tuple(loops)
        if state in seen:
            from_time, place = seen[state]
            if from_time == time:
                raise DataError("A channel repeats without a note or rest")
            changes.insert(place, Change(from_time, AGAIN))
            begin = min(first for when, first in turns if when >= from_time)
            return _from_first(Channel(tuple(notes), tuple(changes), time), begin)
        seen[state] = time, len(changes)
        code = reader.byte(at)
        if code < COMMANDS:
            what, length = code // 15, LENGTHS[code % 15]
            if what < 12:
                notes.append(Note(time, length, octave * 12 + what & 0xFF))
            elif code >= HOLD and ringing:
                last = notes[-1]
                notes[-1] = Note(last.at, last.length + length, last.pitch)
            ringing = what < 12 or (code >= HOLD and ringing)
            time += length
            at += 1
            continue
        if code > _LAST or code == END:
            return Channel(tuple(notes), tuple(changes), time)
        values = bytes(reader.byte(at + 1 + i) for i in range(size_of(code)))
        at += 1 + len(values)
        if code == OCTAVE:
            octave = values[0]
        elif code in (UP, DOWN):
            octave = octave + (1 if code == UP else -1) & 0xFF
        elif code == LOOP:
            if len(loops) == _DEEPEST:
                raise DataError("Too many repeated parts inside each other")
            loops.append((at, values[0] + 1 & 0xFF if values[0] else 0, 0))
        elif code in (LOOP_END, LAST_TIME):
            if not loops:
                raise DataError("A repeated part ends without a start")
            place, left, times = loops.pop()
            if code == LAST_TIME and times + 1 != values[0]:
                loops.append((place, left, times + 1))
                continue
            if left != 1:
                loops.append((place, max(left - 1, 0), times + (code == LAST_TIME)))
            if code == LAST_TIME:
                at = values[1] | values[2] << 8
            elif left != 1:
                at = place
                if not left:
                    turns.append((time, passed[at]))
        elif code == JUMP:
            at = values[0] | values[1] << 8
            turns.append((time, passed.get(at, (time, len(changes)))))
        else:
            changes.append(Change(time, code, values))
    raise DataError("A channel never ends")


def _from_first(channel: Channel, begin: tuple[int, int]) -> Channel:
    """Let a channel repeat from the place that its script goes back to.

    The state there can be another one the second time, such as the octave, so reading has gone
    on for longer than it had to. It is enough that everything after that place is the same.
    """
    begin_time, begin_change = begin
    start, end = channel.again, channel.length
    place = next(i for i, change in enumerate(channel.changes) if change.code == AGAIN)
    items = sorted(
        [(note.at, 1, 0, note) for note in _held_over(channel, start)]
        + [(change.at, 0, i, change) for i, change in enumerate(channel.changes)],
        key=lambda item: item[:3],
    )
    head = [i for i in items if i[3].at < start or (not i[1] and i[2] < place)]
    first = [i[3] for i in head]
    fixed = sum(i[3].at < begin_time if i[1] else i[2] < begin_change for i in head)
    """How many come before the place that the script goes back to."""
    second = [i[3] for i in items if i[3].at >= start and (i[1] or i[2] > place)]
    shift, back = end - start, 0

    def earlier(number: int) -> Note | Change:
        """An item of the repeated part, as if that part had always been playing."""
        times, index = divmod(number, len(second))
        item = second[-1 - index]
        return replace(item, at=item.at - shift * (times + 1))

    target = start
    while second and back < len(first) - fixed and first[-1 - back] == earlier(back):
        target = first[-1 - back].at
        back += 1
    # Silence before the repeated part belongs to it too, if it also ends with silence.
    before = first[: len(first) - back]
    ending = _end(earlier(back)) if second else -shift
    previous = _end(before[-1]) if before else 0
    limit = max(ending, previous, begin_time)
    if limit < target and _is_silent(channel, limit, target):
        after = min((item.at for item in (first + second)[len(before) :]), default=end)
        target = next(
            at for at in range(limit, target + 1)
            if at == target or not {at - previous, after - at, at - ending} & _TOO_SHORT
        )  # fmt: skip
    if target == start and not back:
        return channel
    kept, length = (first + second)[: len(items) - 1 - back], target + shift
    changes = [item for item in kept if isinstance(item, Change)]
    changes.insert(sum(isinstance(item, Change) for item in before), Change(target, AGAIN))
    notes = (item for item in kept if isinstance(item, Note))
    return Channel(
        tuple(replace(note, length=min(note.length, length - note.at)) for note in notes),
        tuple(changes), length,
    )  # fmt: skip


def _held_over(channel: Channel, start: int) -> tuple[Note, ...]:
    """The notes of a channel that repeats from the middle of a note, as they are heard.

    Its last note goes on after the end for as long as that note does.
    """
    held = next((note for note in channel.notes if note.at < start < note.end), None)
    if held is None:
        return channel.notes
    *others, last = channel.notes
    if last is held or last.end != channel.length:
        return channel.notes
    return *others, replace(last, length=last.length + held.end - start)


def _end(item: Note | Change) -> int:
    return item.end if isinstance(item, Note) else item.at


def _is_silent(channel: Channel, start: int, end: int) -> bool:
    return not any(note.at < end and note.end > start for note in channel.notes)


def read_song(data: bytes) -> Song:
    """Read an entry of songScripts, which begins with its size."""
    size = int.from_bytes(data[:2], "little")
    script = data[2 : 2 + size]
    if len(script) != size or size < 2 * CHANNELS:
        raise DataError("A song is cut short")
    starts = [int.from_bytes(script[i : i + 2], "little") for i in range(0, 16, 2)]
    return Song(tuple(read_channel(script, SONG_START, at) if at else None for at in starts))


def check_length(channel: Channel) -> None:
    if channel.length > LONGEST:
        raise DataError(f"A channel can have {LONGEST:,} ticks, and this would be longer")


def write_song(song: Song, old: bytes = b"") -> bytes:
    """Pack a song. Raises an error if it is too large for the sound chip.

    The channels that are also in the old entry are copied from it, which is much quicker.
    """
    table, body = bytearray(), bytearray()
    ready = _scripts(old) if old else {}
    for channel in filter(None, song.channels):
        check_length(channel)
    for channel in song.channels:
        at = SONG_START + 2 * CHANNELS + len(body)
        table += (at if channel else 0).to_bytes(2, "little")
        if channel:
            script = ready.get(channel)
            body += moved(script, SONG_START, at) if script else write_channel(channel, at)
    size = len(table) + len(body)
    if size > SONG_ROOM and ready:
        return write_song(song)
    if size > SONG_ROOM:
        raise DataError(f"The song needs {size:,} bytes, and the game has room for {SONG_ROOM:,}")
    return size.to_bytes(2, "little") + bytes(table) + bytes(body)


@lru_cache(maxsize=16)
def _scripts(data: bytes) -> dict[Channel, bytes]:
    """The script of each channel, as it is at the start of a song. Those that need more than
    their own bytes are left out."""
    script = data[2 : 2 + int.from_bytes(data[:2], "little")]
    result = {}
    starts = [int.from_bytes(script[i : i + 2], "little") - SONG_START for i in range(0, 16, 2)]
    for first, channel in zip(starts, read_song(data).channels, strict=True):
        if channel is None:
            continue
        # One that ends with an endless loop goes on into the next channel here.
        stop = min(one for one in (*starts, len(script)) if one > first)
        at, targets, code = first, [], 0
        while at < stop and (code := script[at]) not in (END, JUMP) and code <= _LAST:
            if code == LAST_TIME:
                targets.append(int.from_bytes(script[at + 2 : at + 4], "little"))
            at += 1 + size_of(code)
        if at >= stop:
            continue
        if code == JUMP:
            targets.append(int.from_bytes(script[at + 1 : at + 3], "little"))
        end = at + 1 + size_of(code)
        if all(first <= target - SONG_START < end for target in targets):
            result[channel] = moved(script[first:end], SONG_START + first, SONG_START)
    return result


def moved(script: bytes, old: int, new: int) -> bytes:
    """A script for another place."""
    if old == new:
        return script
    result, at = bytearray(script), 0
    while at < len(script):
        code = script[at]
        size = size_of(code)
        if code in (JUMP, LAST_TIME):
            place = at + size - 1
            target = int.from_bytes(script[place : place + 2], "little") + new - old
            result[place : place + 2] = target.to_bytes(2, "little")
        at += 1 + size
    return bytes(result)


def write_channel(channel: Channel, start: int) -> bytes:
    return moved(_packed(channel), SONG_START, start)


@lru_cache(maxsize=256)
def _packed(channel: Channel) -> bytes:
    """Packing takes a moment, and an edit only changes one channel."""
    from ff4workshop.codecs.song_packing import pack_channel

    return pack_channel(channel, SONG_START)
