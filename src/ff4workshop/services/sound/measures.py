"""Inserting, removing and copying a part of a song in all of its channels at once.

Some channels repeat a short part again and again while the others play on. For this they are
written out as long as the song is, which sounds the same. The few that do not fit into the song
a whole number of times start again with the others when the song does.
"""

from collections.abc import Iterable
from dataclasses import dataclass, replace

from ff4workshop.codecs import song as codes
from ff4workshop.codecs.song import AGAIN, INSTRUMENT, Change, Channel, Note
from ff4workshop.errors import DataError
from ff4workshop.services.sound.instruments import Instruments
from ff4workshop.services.sound.memory import OWN_SAMPLE
from ff4workshop.services.sound.score import SHORTEST, repeated, settle
from ff4workshop.services.sound.settings import FOR_ALL, group_of, settings_at
from ff4workshop.services.sound.tune import Channels, Tune

_OFF = {
    codes.SLIDE: codes.SLIDE_OFF, codes.TREMOLO: codes.TREMOLO_OFF,
    codes.VIBRATO: codes.VIBRATO_OFF, codes.SWEEP: codes.SWEEP_OFF, codes.ECHO: codes.ECHO_OFF,
    codes.NOISE: codes.NOISE_OFF, codes.BEND: codes.BEND_OFF,
}  # fmt: skip


@dataclass(frozen=True)
class Strip:
    """What one channel plays in a part, with times from the start of the part."""

    notes: tuple[Note, ...]
    changes: tuple[Change, ...]
    settings: tuple[Change, ...]
    """What the channel has when the part starts."""


@dataclass(frozen=True)
class Part:
    length: int
    strips: tuple[Strip | None, ...]
    instruments: tuple[int, ...]
    """The instruments of the song that it is from."""
    is_song: bool


# Channels that are as long as the song


def frame_of(channels: Channels) -> tuple[int, int | None]:
    """How long a song is, and where it repeats from. The longest channel says it."""
    longest = max((c for c in channels if c), key=lambda c: c.length, default=Channel())
    return longest.length, longest.again


def written_out(channel: Channel | None, length: int, again: int | None) -> Channel | None:
    """The same channel, but repeating together with the song.

    If a note goes on where the song repeats, it does so after that note.
    """
    if channel is None or channel.again is None or again is None:
        return channel
    if (channel.length, channel.again) == (length, again):
        return channel
    size = length - again
    notes = [*channel.notes, *repeated(channel, channel.length, length + size)]
    again = next((note.end for note in notes if note.at < again < note.end), again)
    length = again + size
    place = next(i for i, one in enumerate(channel.changes) if one.code == AGAIN)
    after, changes = channel.changes[place + 1 :], list(channel.changes)
    del changes[place]
    part = channel.length - channel.again
    for shift in range(part, length, part):
        changes += [replace(one, at=one.at + shift) for one in after]
    changes = [one for one in changes if one.at <= length]
    first = place if channel.again == again else sum(one.at < again for one in changes)
    changes.insert(first, Change(again, AGAIN))
    notes = [replace(n, length=min(n.length, length - n.at)) for n in notes if n.at < length]
    return _made(notes, changes, length)


def _aligned(channels: Channels) -> Channels:
    return tuple(written_out(channel, *frame_of(channels)) for channel in channels)


def _made(notes: Iterable[Note], changes: Iterable[Change], length: int) -> Channel:
    notes = [note for note in notes if note.length >= SHORTEST]
    again = next((one.at for one in changes if one.code == AGAIN), None)
    if length < SHORTEST or (again is not None and length - again < SHORTEST):
        raise DataError("The song repeats only these measures. Leave some of them")
    return settle(Channel(tuple(sorted(notes)), tuple(changes), length))


def _split(note: Note, at: int) -> list[Note]:
    if not note.at < at < note.end:
        return [note]
    return [replace(note, length=at - note.at), replace(note, at=at, length=note.end - at)]


# Inserting and removing


def insert(channels: Channels, at: int, length: int) -> Channels:
    """Make room. Everything from this time on comes later, also the place that repeats."""

    def one(channel: Channel | None) -> Channel | None:
        if channel is None or channel.length < at or (channel.length == at != whole):
            return channel

        def moved(time: int) -> int:
            # What a song sets at its very start stays there.
            return time + length if time >= at and time else time

        notes = [part for note in channel.notes for part in _split(note, at)]
        notes = [replace(n, at=n.at + length) if n.at >= at else n for n in notes]
        changes = [replace(one, at=moved(one.at)) for one in channel.changes]
        return _made(notes, changes, channel.length + length)

    whole, _ = frame_of(channels)
    return tuple(one(channel) for channel in _aligned(channels))


def remove(channels: Channels, start: int, end: int) -> Channels:
    """Take a part out. Its last settings stay, so that what follows sounds as before."""

    def moved(time: int) -> int:
        return time if time < start else max(start, time - (end - start))

    def one(channel: Channel | None) -> Channel | None:
        if channel is None or channel.length <= start:
            return channel
        notes = [
            replace(note, at=moved(note.at), length=moved(note.end) - moved(note.at))
            for note in channel.notes
        ]
        inside = [c for c in channel.changes if start <= c.at < end and c.code != AGAIN]
        later = {group_of(c.code) for c in channel.changes if c.at == end}
        kept = settings_at(Channel((), tuple(inside), end), end)
        changes = [c for c in channel.changes if c.at < start]
        if channel.again is not None and start <= channel.again < end:
            changes.append(Change(start, AGAIN))
        else:
            first = settings_at(channel, start, before=True)
            kept = {group_of(c.code): c for c in _between(first, {**first, **kept}, start)}
        changes += [replace(c, at=start) for group, c in kept.items() if group not in later]
        changes += [replace(c, at=moved(c.at)) for c in channel.changes if c.at >= end]
        length = moved(channel.length)
        return _made(notes, changes, length if channel.again is not None else max(SHORTEST, length))

    if start <= 0 and end >= frame_of(channels)[0]:
        raise DataError("This is the whole song. Leave some of it")
    return tuple(one(channel) for channel in _aligned(channels))


def clear(channels: Channels, start: int, end: int) -> Channels:
    """Remove the notes of a part, and keep everything else."""
    return tuple(
        old if old is None or (new := _without(one, start, end)) == one else settle(new)
        for old, one in zip(channels, _aligned(channels), strict=True)
    )


def _without(channel: Channel, start: int, end: int) -> Channel:
    notes = [part for n in channel.notes for half in _split(n, start) for part in _split(half, end)]
    kept = (n for n in notes if not start <= n.at < end and n.length >= SHORTEST)
    return replace(channel, notes=tuple(kept)) if _any(channel, start, end) else channel


def _any(channel: Channel, start: int, end: int) -> bool:
    return any(note.at < end and note.end > start for note in channel.notes)


# Copying


def copy(tune: Tune, instruments: Instruments, start: int, end: int) -> Part | None:
    """A part of a song with its notes and settings. None if there is nothing."""
    channels = tune.channels
    end = min(end, frame_of(channels)[0])
    if end - start < SHORTEST:
        return None
    strips = tuple(c and _strip(c, start, end) for c in _aligned(channels))
    slots = instruments.slots(tune.ref.index) if tune.is_song else []
    return Part(end - start, strips, tuple(slots), tune.is_song)


def _strip(channel: Channel, start: int, end: int) -> Strip:
    notes = [
        Note(max(n.at, start) - start, min(n.end, end) - max(n.at, start), n.pitch)
        for n in channel.notes if n.at < end and n.end > start
    ]  # fmt: skip
    changes = [c for c in channel.changes if start <= c.at < end and c.code != AGAIN]
    return Strip(
        tuple(n for n in notes if n.length >= SHORTEST),
        tuple(replace(c, at=c.at - start) for c in changes),
        tuple(settings_at(channel, start, before=True).values()),
    )


def paste(tune: Tune, instruments: Instruments, part: Part, at: int, *, move: bool) -> None:
    """Put a part in place of what is there, or move what is there to after it.

    The song gets longer if the part goes on after its end.
    """
    if part.is_song != tune.is_song:
        raise DataError("Measures of songs and of sound effects cannot be mixed")
    with tune.session.step("Paste measures", tune.ref):
        codes_now = _codes(tune, instruments, part)
        channels = tune.channels
        whole, _ = frame_of(channels)
        at = min(at, whole)
        if move:
            channels = insert(channels, at, part.length)
        elif at + part.length > whole:
            channels = insert(channels, whole, at + part.length - whole)
        else:
            channels = _aligned(channels)
        result = list(channels)
        for number, strip in enumerate(part.strips[: tune.count]):
            old = channels[number]
            if old is None:
                if strip is None or not strip.notes:
                    continue
                old = replace(written_out(tune.new_channel(), *frame_of(channels)), notes=())
                old = _as_long(old, *frame_of(channels))
            if strip is not None and old.length < at + part.length:
                old = replace(old, length=at + part.length)
            result[number] = _pasted(old, _renamed(strip, codes_now), at, part.length)
        tune.write(tuple(result), "")


def _as_long(channel: Channel, length: int, again: int | None) -> Channel:
    changes = [c for c in channel.changes if c.code != AGAIN]
    if again is not None:
        changes.insert(sum(c.at < again or c.at == 0 for c in changes), Change(again, AGAIN))
    return replace(channel, changes=tuple(changes), length=length)


def _codes(tune: Tune, instruments: Instruments, part: Part) -> dict[int, int]:
    """The code of each instrument in this song, for the code that it had in the other one."""
    if not tune.is_song:
        return {}
    used = {
        one.values[0] for strip in part.strips if strip and strip.notes
        for one in (*strip.settings, *strip.changes) if one.code == INSTRUMENT
    }  # fmt: skip
    result = {}
    for code in sorted(used):
        place, slots = code - OWN_SAMPLE, instruments.slots(tune.ref.index)
        if 0 <= place < len(part.instruments):
            number = part.instruments[place]
            if number not in instruments.numbers:
                raise DataError("An instrument of these measures is not in the project any more")
            same = place < len(slots) and slots[place] == number
            result[code] = code if same else instruments.slot_for(tune, number)
    return result


def _renamed(strip: Strip | None, now: dict[int, int]) -> Strip:
    if strip is None:
        return Strip((), (), ())

    def one(change: Change) -> Change:
        if change.code != INSTRUMENT:
            return change
        return replace(change, values=bytes((now.get(change.values[0], change.values[0]),)))

    if not strip.notes:
        # Its instruments may not be in this song, and nobody hears them.
        return replace(strip, changes=(), settings=())
    return replace(
        strip, changes=tuple(map(one, strip.changes)), settings=tuple(map(one, strip.settings))
    )


def _pasted(channel: Channel, strip: Strip, at: int, length: int) -> Channel:
    """The channel with a part in it. Before and after it everything sounds as it did."""
    end, again = at + length, channel.again
    # What a song sets at its very start stays there.
    early = [c for c in channel.changes if c.at < at or c.at == at == 0]
    if again is not None and at <= again < end and at:
        early.append(Change(again, AGAIN))
    later = [c for c in channel.changes if c.at >= end]
    first = settings_at(channel, at, before=at > 0)
    last = settings_at(channel, channel.length)
    block: list[Change] = []
    if strip.notes:
        own = {group_of(c.code): c for c in strip.settings if c.code not in FOR_ALL}
        block = _between(first, own, at)
        if again == at:
            # The song comes back here with the settings from its end.
            block += [c for c in _between(last, own, at) if c not in block]
        block += [replace(c, at=c.at + at) for c in strip.changes]
    if again is not None and at < again < end:
        block += _between(last, _after(early, block, again), again)
    wanted = settings_at(channel, end, before=True)
    block += _between(_after(early, block, end), wanted, end)
    new = [replace(n, at=n.at + at) for n in strip.notes]
    if again is not None:
        new = [half for note in new for half in _split(note, again)]
    notes = [*_without(channel, at, end).notes, *new]
    # Sorting keeps the order of what is at the same time.
    return _made(notes, sorted([*early, *block, *later], key=_time), channel.length)


def _after(early: list[Change], block: list[Change], at: int) -> dict[int, Change]:
    """The settings at a time, with the commands that are known so far."""
    return settings_at(Channel((), tuple(sorted([*early, *block], key=_time)), at), at)


def _time(change: Change) -> int:
    return change.at


def _between(now: dict[int, Change], wanted: dict[int, Change], at: int) -> list[Change]:
    """The commands that are needed to get from some settings to others."""
    result = []
    for group in {**now, **wanted}:
        old, new = now.get(group), wanted.get(group)
        if new is None:
            if group not in _OFF or old.code == _OFF[group]:
                continue
            new = Change(at, _OFF[group])
        if old is None or (old.code, old.values) != (new.code, new.values):
            result.append(replace(new, at=at))
    return result
