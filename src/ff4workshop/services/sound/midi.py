"""Reading MIDI files: the notes of each part, and the tempo."""

from bisect import bisect_right
from dataclasses import dataclass, field

from ff4workshop.errors import DataError

DRUMS = 9
"""The channel that is for drums in every MIDI file."""
_VOLUME, _PAN, _LOUDNESS, _PEDAL = 7, 10, 11, 64
_NORMAL = 100, 64
"""The volume and the side of a part that does not say them."""


@dataclass(frozen=True, order=True)
class MidiNote:
    at: int
    length: int
    key: int
    speed: int
    """How hard the key was pressed, up to 127."""


@dataclass
class Part:
    """Everything that one track plays on one channel."""

    track: int
    channel: int
    name: str = ""
    program: int = 0
    notes: list[MidiNote] = field(default_factory=list)
    volume: list[tuple[int, int]] = field(default_factory=list)
    pan: list[tuple[int, int]] = field(default_factory=list)

    @property
    def is_drums(self) -> bool:
        return self.channel == DRUMS


@dataclass
class Midi:
    division: int
    """Ticks in a quarter note."""
    parts: list[Part]
    tempos: list[tuple[int, float]]
    """Where the tempo changes, and to how many quarter notes in a minute."""
    beats: float = 4
    """Quarter notes in a measure, at the start."""

    @property
    def length(self) -> int:
        return max((n.at + n.length for part in self.parts for n in part.notes), default=0)


class _Reader:
    def __init__(self, data: bytes) -> None:
        self.data, self.at = data, 0

    def take(self, count: int) -> bytes:
        part = self.data[self.at : self.at + count]
        if len(part) != count:
            raise DataError("The MIDI file is cut short")
        self.at += count
        return part

    def byte(self) -> int:
        return self.take(1)[0]

    def number(self) -> int:
        """A number of up to four bytes, with seven bits in each."""
        value = 0
        for _ in range(4):
            byte = self.byte()
            value = value << 7 | byte & 0x7F
            if not byte & 0x80:
                return value
        raise DataError("The MIDI file has a number that is too large")


def read_midi(data: bytes) -> Midi:
    reader = _Reader(data)
    if data[:4] == b"RIFF" and data[8:12] == b"RMID":
        reader.at = 20
    if reader.take(4) != b"MThd":
        raise DataError("This is not a MIDI file")
    head = reader.take(int.from_bytes(reader.take(4), "big"))
    if len(head) < 6:
        raise DataError("The MIDI file is cut short")
    kind, tracks, division = (int.from_bytes(head[i : i + 2], "big") for i in (0, 2, 4))
    if kind > 1:
        raise DataError("MIDI files with several songs in them are not supported")
    if division & 0x8000 or not division:
        raise DataError("MIDI files that count in seconds are not supported")
    midi = Midi(division, [], [])
    for number in range(tracks):
        if reader.at >= len(data):
            break
        name = reader.take(4)
        body = reader.take(int.from_bytes(reader.take(4), "big"))
        if name == b"MTrk":
            _read_track(midi, number, _Reader(body))
    midi.parts = [part for part in midi.parts if part.notes]
    if not midi.parts:
        raise DataError("The MIDI file has no notes")
    midi.tempos.sort(key=lambda item: item[0])
    return midi


def _read_track(midi: Midi, track: int, reader: _Reader) -> None:
    parts: dict[int, Part] = {}
    held: dict[tuple[int, int], list[tuple[int, int]]] = {}
    pedals: dict[int, list[tuple[int, bool]]] = {}
    title, time, status = "", 0, 0

    def part(channel: int) -> Part:
        if channel not in parts:
            parts[channel] = Part(track, channel)
        return parts[channel]

    def release(channel: int, key: int) -> None:
        if starts := held.get((channel, key)):
            at, speed = starts.pop(0)
            part(channel).notes.append(MidiNote(at, max(1, time - at), key, speed))

    while reader.at < len(reader.data):
        time += reader.number()
        byte = reader.data[reader.at] if reader.at < len(reader.data) else 0
        if byte & 0x80:
            status = reader.byte()
        if status == 0xFF:
            kind = reader.byte()
            body = reader.take(reader.number())
            if kind == 0x2F:
                break
            if kind == 0x03 and not title:
                title = body.decode("utf-8", "replace").strip("\0 ")
            elif kind == 0x51 and len(body) == 3 and any(body):
                midi.tempos.append((time, 60_000_000 / int.from_bytes(body, "big")))
            elif kind == 0x58 and len(body) >= 2 and not time and body[0]:
                midi.beats = body[0] * 4 / 2 ** body[1]
        elif status in (0xF0, 0xF7):
            reader.take(reader.number())
        elif status >= 0xF0 or not status & 0x80:
            raise DataError("The MIDI file has something in it that is not allowed")
        else:
            channel, kind = status & 15, status >> 4
            first = reader.byte()
            second = reader.byte() if kind not in (0xC, 0xD) else 0
            if kind == 9 and second:
                held.setdefault((channel, first), []).append((time, second))
            elif kind in (8, 9):
                release(channel, first)
            elif kind == 0xC:
                one = part(channel)
                # The first notes say what the part is.
                one.program = first if not one.notes else one.program
            elif kind == 0xB and first in (_VOLUME, _LOUDNESS):
                part(channel).volume.append((time, first << 8 | second))
            elif kind == 0xB and first == _PAN:
                part(channel).pan.append((time, second))
            elif kind == 0xB and first == _PEDAL:
                pedals.setdefault(channel, []).append((time, second >= 64))
    for channel, key in list(held):
        while held[channel, key]:
            release(channel, key)
    for channel, one in parts.items():
        one.name = title
        one.notes.sort()
        one.volume = _volumes(one.volume)
        if channel in pedals and channel != DRUMS:
            one.notes = _with_pedal(one.notes, pedals[channel], time)
    midi.parts += [parts[channel] for channel in sorted(parts)]


def _volumes(events: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """The volume from the two controls that make it."""
    now, result = {_VOLUME: _NORMAL[0], _LOUDNESS: 127}, []
    for at, event in events:
        now[event >> 8] = event & 0xFF
        result.append((at, now[_VOLUME] * now[_LOUDNESS] // 127))
    return result


def _with_pedal(notes: list[MidiNote], pedal: list[tuple[int, bool]], end: int) -> list[MidiNote]:
    """Hold notes for as long as the pedal is down."""
    times = [at for at, _ in pedal]
    result = []
    for note in notes:
        stop = note.at + note.length
        place = bisect_right(times, stop) - 1
        if place >= 0 and pedal[place][1]:
            up = next((at for at, down in pedal[place:] if not down), end)
            stop = max(stop, up)
        result.append(MidiNote(note.at, stop - note.at, note.key, note.speed))
    return result


def value_at(events: list[tuple[int, int]], time: int, normal: int) -> int:
    """The value of a control at a time."""
    place = bisect_right(events, time, key=lambda event: event[0])
    return events[place - 1][1] if place else normal


def volume_at(part: Part, time: int) -> int:
    return value_at(part.volume, time, _NORMAL[0])


def pan_at(part: Part, time: int) -> int:
    return value_at(part.pan, time, _NORMAL[1])
