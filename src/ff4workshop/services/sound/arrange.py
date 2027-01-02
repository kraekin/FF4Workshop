"""Making a song of the game from a MIDI file.

A channel of the game plays one note at a time, there are eight of them, and a song has 4,096
bytes. So chords are spread over channels, and what is left over is dropped and counted.
"""

from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass, replace

from ff4workshop.codecs import brr
from ff4workshop.codecs import song as codes
from ff4workshop.codecs.song import (
    CHANNELS,
    INSTRUMENT,
    LONGEST,
    PAN,
    QUARTER,
    SONG_ROOM,
    SONG_START,
    TEMPO,
    VOLUME,
    Change,
    Channel,
    Note,
    Song,
    write_channel,
    write_song,
)
from ff4workshop.project.session import Session
from ff4workshop.rom.space import SAMPLE_COUNT
from ff4workshop.services.sound.changes import BPM
from ff4workshop.services.sound.commands import highest_note
from ff4workshop.services.sound.instruments import MIDDLE_A, Instruments, Sample, speed_of
from ff4workshop.services.sound.memory import (
    EFFECT_ROOM,
    OWN_SAMPLE,
    SLOTS,
    add_samples,
    base_memory,
    sample_data,
)
from ff4workshop.services.sound.midi import Midi, MidiNote, Part, pan_at, volume_at
from ff4workshop.services.sound.player import Piece
from ff4workshop.services.sound.recording import find_note
from ff4workshop.services.sound.score import SHORTEST, settle
from ff4workshop.services.sound.tune import Tune
from ff4workshop.services.sound.wav import Recording

GRIDS = ((12, "16th notes"), (6, "32nd notes"), (16, "Triplets of a quarter"),
         (8, "Triplets of an eighth"), (4, "16th notes and triplets"), (3, "Finest"))  # fmt: skip
_CLOSE = 0.7
"""Ticks. A grid is good if notes are not further from it than this on average."""
_FAMILIES = (2, 8, 5, 4, 9, 1, 1, 6, 3, 7, 3, 1, 1, 4, 14, 18)
"""An instrument of the game for each family of eight in General MIDI."""
_PROGRAMS = {46: 4, 47: 10, 52: 11, 53: 11, 54: 11, 91: 11, 105: 4, 112: 18, 114: 18, 116: 15,
             117: 15, 118: 14, 119: 16}  # fmt: skip
STRINGS, TIMPANI, SNARE, KICK, SHARP, DULL, CYMBAL, HAT, SHAKER = 1, 10, 12, 13, 14, 15, 16, 17, 19
_DRUMS = {35: KICK, 36: KICK, 37: SNARE, 38: SNARE, 39: SNARE, 40: SNARE, 41: DULL, 43: DULL,
          45: DULL, 47: SHARP, 48: SHARP, 50: SHARP, 42: HAT, 44: HAT, 46: HAT, 49: CYMBAL,
          51: CYMBAL, 52: CYMBAL, 53: CYMBAL, 55: CYMBAL, 57: CYMBAL, 59: CYMBAL, 54: SHAKER,
          60: 18, 62: 18, 63: 18, 61: 20, 64: 20, 69: SHAKER, 70: SHAKER, 82: SHAKER}  # fmt: skip
_SHAPES = {STRINGS: (12, 3), 2: (11, 15), 3: (11, 17), 4: (11, 15), 9: (11, 13), 11: (11, 8),
           CYMBAL: (11, 13)}  # fmt: skip
"""How notes start and fade, as most songs of the game have it."""
_PLAIN = 11, 0
_LOUD = 24
"""Steps of the volume. Finer ones would only take room."""
_FIRST_DRUM = 12


@dataclass(frozen=True)
class Choice:
    """What to do with one part of the file."""

    used: bool = True
    instrument: int = STRINGS
    octaves: int = 0


@dataclass(frozen=True)
class Plan:
    choices: tuple[Choice, ...]
    grid: int = 12
    repeat: bool = True
    again: int = 1
    """The measure that it repeats from, counted from 1."""
    first: int = 1
    last: int = 0
    """The measures to use. 0 is up to the end."""
    loudness: bool = True
    """Keep how hard each note is played."""


@dataclass(frozen=True)
class Result:
    song: Song
    slots: tuple[int, ...]
    dropped: int
    """Notes for which there was no channel."""
    total: int

    @property
    def size(self) -> int:
        """Bytes that the song needs."""
        used = (channel for channel in self.song.channels if channel)
        return 2 * CHANNELS + sum(len(write_channel(channel, SONG_START)) for channel in used)

    def room(self, session: Session) -> int:
        """Bytes that its instruments need in the sound chip."""
        return sum(len(sample_data(session, number)) for number in self.slots)

    def problem(self, session: Session) -> str:
        """Why the game cannot have it, or nothing."""
        if not self.total:
            return "There are no notes in what you chose."
        if any(channel.length > LONGEST for channel in self.song.channels if channel):
            return f"The song is too long. It can have {LONGEST // QUARTER:,} beats at most."
        if self.size > SONG_ROOM:
            return (
                "The song is too long. Use fewer measures or parts, a coarser rhythm, "
                "or the same loudness for all notes."
            )
        if self.room(session) > EFFECT_ROOM:
            return "The instruments are too large together. Use fewer or smaller ones."
        return ""

    def piece(self, session: Session) -> Piece:
        """To hear it before it is in the project."""
        memory = base_memory(session)
        script = write_song(self.song)[2:]
        memory[SONG_START : SONG_START + len(script)] = script
        add_samples(memory, session, list(self.slots))
        return Piece(bytes(memory))

    def put(self, instruments: Instruments, tune: Tune) -> None:
        with instruments.session.step("Import a MIDI file", tune.ref):
            instruments.put_slots(tune, list(self.slots), "")
            tune.write(self.song.channels, "")


_Item = tuple[Note, int, int, int]
"""A note with its instrument, its volume and its side."""


@dataclass
class _Voice:
    """Notes that one channel can play."""

    notes: list[_Item]
    is_first: bool

    @property
    def weight(self) -> int:
        return sum(note.length for note, *_ in self.notes)


def guess_choice(part: Part) -> Choice:
    if part.is_drums:
        return Choice()
    number = _PROGRAMS.get(part.program, _FAMILIES[part.program // 8])
    return Choice(instrument=number)


def guess_grid(midi: Midi) -> int:
    """The coarsest grid that the notes are close to."""
    times = [n.at * QUARTER / midi.division for part in midi.parts for n in part.notes]
    times = times[:: max(1, len(times) // 2000)]
    for grid, _ in GRIDS:
        if sum(abs(t - round(t / grid) * grid) for t in times) / len(times) < _CLOSE:
            return grid
    return 6


def measures(midi: Midi) -> int:
    size = max(1, int(midi.beats * midi.division))
    return max(1, -(-midi.length // size))


_OFFSETS: dict[Sample, int] = {}


def octave_of(instruments: Instruments, number: int) -> int:
    """How much higher an instrument sounds than the note in the script says."""
    if _FIRST_DRUM <= number <= SAMPLE_COUNT:
        return 0
    sample = instruments.sample(number)
    if sample not in _OFFSETS:
        values = brr.decode(sample.data)
        loop = None
        if brr.repeats(sample.data):
            loop = sample.loop // brr.BLOCK * brr.VALUES, len(values)
        rate = round(32000 * speed_of(sample.tuning))
        note = find_note(Recording(tuple(v / 16384 for v in values), rate, loop))
        _OFFSETS[sample] = 0 if note is None else round((note - MIDDLE_A) / 12) * 12
    return _OFFSETS[sample]


def arrange(midi: Midi, plan: Plan, instruments: Instruments) -> Result:
    scale = QUARTER / midi.division
    measure = round(midi.beats * QUARTER)
    begin = (plan.first - 1) * measure
    end = plan.last * measure if plan.last else measures(midi) * measure
    end = max(begin + measure, end)

    def tick(time: float) -> int:
        return round(time * scale / plan.grid) * plan.grid

    voices: list[_Voice] = []
    total = 0
    for part, choice in zip(midi.parts, plan.choices, strict=True):
        if not choice.used:
            continue
        shift = 0 if part.is_drums else (
            12 * choice.octaves - octave_of(instruments, choice.instrument)
        )  # fmt: skip
        highest = highest_note(instruments.sample(choice.instrument).tuning)
        notes = []
        for one in part.notes:
            at = tick(one.at)
            if not begin <= at < end:
                continue
            length = max(plan.grid, SHORTEST, tick(one.at + one.length) - at)
            number = _DRUMS.get(one.key, SHAKER) if part.is_drums else choice.instrument
            pitch = MIDDLE_A if part.is_drums else one.key + shift
            while pitch < 0:
                pitch += 12
            while pitch > highest and not part.is_drums:
                pitch -= 12
            note = Note(at - begin, min(length, end - at), pitch)
            notes.append((note, number, _volume(part, one, plan), pan_at(part, one.at) * 2))
        total += len(notes)
        voices += _spread(notes)
    kept = sorted(voices, key=lambda v: (not v.is_first, -v.weight))[:CHANNELS]
    others = [voice for voice in voices if not any(voice is one for one in kept)]
    kept = [voice for voice in voices if any(voice is one for one in kept)]
    _fill_gaps(kept, others)
    slots = _slots(kept)
    length, again = end - begin, None
    if plan.repeat:
        again = min(max(0, plan.again - plan.first) * measure, length - measure)
    tempos = _tempos(midi, begin / scale, scale, length) if kept else []
    channels = [
        _channel(voice, slots, length, again, tempos if not place else None)
        for place, voice in enumerate(kept)
    ]
    played = sum(number in slots for voice in kept for _, number, *_ in voice.notes)
    padded = (*channels, *[None] * (CHANNELS - len(channels)))
    return Result(Song(padded), tuple(slots), total - played, total)


def _volume(part: Part, note: MidiNote, plan: Plan) -> int:
    speed = note.speed if plan.loudness else 100
    value = 250 * (volume_at(part, note.at) / 127) ** 0.7 * (0.35 + 0.65 * speed / 127)
    return max(_LOUD, min(255, round(value / _LOUD) * _LOUD))


def _spread(notes: list[_Item]) -> list[_Voice]:
    """Spread notes over voices, so that no two sound at once. High notes come first."""
    voices: list[_Voice] = []
    for item in sorted(notes, key=lambda item: (item[0].at, -item[0].pitch)):
        note = item[0]
        for voice in voices:
            last = voice.notes[-1][0]
            if last.at < note.at and last.end <= note.at + min(note.length, last.length) // 4:
                if last.end > note.at:
                    # Played a little longer than written. The next note ends it.
                    cut = replace(last, length=note.at - last.at)
                    voice.notes[-1] = (cut, *voice.notes[-1][1:])
                voice.notes.append(item)
                break
        else:
            voices.append(_Voice([item], not voices))
    return voices


def _fill_gaps(kept: list[_Voice], others: list[_Voice]) -> None:
    """Notes without a channel may still fit where another channel is silent."""
    for item in sorted((item for voice in others for item in voice.notes), key=lambda i: i[0]):
        note = item[0]
        for voice in kept:
            place = bisect_left(voice.notes, note.at, key=lambda one: one[0].at)
            before = voice.notes[place - 1][0].end if place else 0
            after = voice.notes[place][0].at if place < len(voice.notes) else note.end
            if before <= note.at and note.end <= after:
                voice.notes.insert(place, item)
                break


def _slots(voices: list[_Voice]) -> list[int]:
    """The instruments, those with the most notes first."""
    count = Counter(number for voice in voices for _, number, *_ in voice.notes)
    return [number for number, _ in count.most_common(SLOTS)]


def _channel(
    voice: _Voice, slots: list[int], length: int, again: int | None,
    tempos: list[tuple[int, int]] | None,
) -> Channel:  # fmt: skip
    """The first channel also sets the echo and the tempo, so only it is given tempos."""
    first = [Change(0, codes.SUSTAIN, bytes((95,))), Change(0, codes.ECHO)]
    if tempos is not None:
        first += [
            Change(0, codes.ECHO_VOLUME, bytes((70,))),
            Change(0, codes.ECHO_SOUND, bytes((70, 0))),
        ]
    notes = [item for item in voice.notes if item[1] in slots]
    if again:
        notes = [part for item in notes for part in _cut(item, again)]
    later: list[Change] = []
    now: dict[int, int] = {}
    fresh = again is None

    def put(at: int, code: int, value: int) -> None:
        if now.get(code) != value:
            now[code] = value
            values = bytes((0, 0, value)) if code in (VOLUME, PAN) else bytes((value,))
            later.append(Change(at, code, values))

    for place, (note, number, volume, pan) in enumerate(notes):
        if not fresh and note.at >= again:
            # The channel comes back here with the settings from its end.
            now.clear()
            fresh = True
        # What is set at the very start is not set again when the channel repeats.
        at = note.at if place else again if again and note.at >= again else 0
        curve, fade = _SHAPES.get(number, _PLAIN)
        put(at, INSTRUMENT, OWN_SAMPLE + slots.index(number))
        put(at, codes.CURVE, curve)
        put(at, codes.GAIN, fade)
        put(at, VOLUME, volume)
        put(at, PAN, max(0, min(255, pan)))
    for at, tempo in tempos or ():
        later.append(Change(at, TEMPO, bytes((0, 0, tempo))))
    if again is not None:
        if tempos:
            tempo = [value for at, value in tempos if at <= again][-1]
            later.append(Change(again, TEMPO, bytes((0, 0, tempo))))
        later.insert(0, Change(again, codes.AGAIN))
    # Sorting keeps the order of what is at the same time, so the repeat comes first.
    changes = (*first, *sorted(_without_doubles(later), key=lambda change: change.at))
    return settle(Channel(tuple(note for note, *_ in notes), changes, length))


def _cut(item: _Item, at: int) -> list[_Item]:
    """A channel cannot go back to the middle of a note, so the note starts again there."""
    note = item[0]
    if not note.at < at < note.end:
        return [item]
    return [
        (replace(note, length=at - note.at), *item[1:]),
        (replace(note, at=at, length=note.end - at), *item[1:]),
    ]


def _without_doubles(changes: list[Change]) -> list[Change]:
    return list(dict.fromkeys(changes))


def _tempos(midi: Midi, begin: float, scale: float, length: int) -> list[tuple[int, int]]:
    """Where the tempo changes in the part that is used. The first one is at the start."""
    tempos = [(0, 120.0), *midi.tempos]
    result = [(0, _tempo([tempo for at, tempo in tempos if at <= begin][-1]))]
    for at, tempo in tempos:
        place = round((at - begin) * scale / 12) * 12
        if 0 <= place < length and at > begin and _tempo(tempo) != result[-1][1]:
            if place == result[-1][0]:
                result.pop()
            result.append((place, _tempo(tempo)))
    return result


def _tempo(beats: float) -> int:
    return max(1, min(255, round(beats / BPM)))
