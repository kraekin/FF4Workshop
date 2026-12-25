"""Changing the notes and commands of a channel. Every function returns a new channel."""

from collections.abc import Collection, Iterable, Iterator
from dataclasses import replace
from itertools import pairwise

from ff4workshop.codecs.song import AGAIN, Change, Channel, Note
from ff4workshop.codecs.song_packing import possible
from ff4workshop.errors import DataError

SHORTEST = 3
"""Ticks. No note can be shorter."""
_TRIES = 200


def put_notes(channel: Channel, old: Collection[Note], new: Iterable[Note]) -> Channel:
    """Replace some notes. A channel plays one note at a time, so a new one cuts others off."""
    again = channel.again
    # It cannot go back to the middle of a note, except in the few songs that have this.
    line = again if again and not any(n.at < again < n.end for n in old) else None
    notes = [note for note in channel.notes if note not in old]
    for one in sorted(new):
        if not 0 <= one.pitch < 128 or one.at < 0:
            raise DataError("The note is outside the range of the game")
        if again is not None:
            # The end of a channel that repeats stays where it is.
            one = replace(one, length=min(one.length, channel.length - one.at))
        if line is not None and one.at < line < one.end:
            one = replace(one, length=line - one.at)
        if one.length < SHORTEST:
            continue
        cut = [replace(n, length=one.at - n.at) if n.at < one.at < n.end else n for n in notes]
        notes = [n for n in cut if n.length >= SHORTEST and not one.at <= n.at < one.end]
        notes.append(one)
    notes.sort()
    length = max(channel.length, notes[-1].end if notes else 0)
    return settle(replace(channel, notes=tuple(notes), length=length))


def add_change(channel: Channel, change: Change) -> tuple[Channel, int]:
    """Add a command after those that are at the same time. Returns its place too."""
    place = sum(one.at <= change.at for one in channel.changes)
    changes = (*channel.changes[:place], change, *channel.changes[place:])
    length = max(channel.length, change.at)
    new = settle(replace(channel, changes=changes, length=length))
    return new, _place_of(new, change, place)


def put_change(channel: Channel, place: int, change: Change) -> tuple[Channel, int]:
    if change.at == channel.changes[place].at:
        changes = list(channel.changes)
        changes[place] = change
        return replace(channel, changes=tuple(changes)), place
    return add_change(remove_change(channel, place), change)


def remove_change(channel: Channel, place: int) -> Channel:
    return replace(channel, changes=channel.changes[:place] + channel.changes[place + 1 :])


def _place_of(channel: Channel, change: Change, place: int) -> int:
    """Where a command is after the times were settled."""
    near = range(len(channel.changes))
    same = (i for i in near if channel.changes[i].code == change.code)
    return min(same, key=lambda i: (abs(channel.changes[i].at - change.at), abs(i - place)))


def set_length(channel: Channel, length: int) -> Channel:
    """End a channel at another time. What comes later is cut off."""
    if length < SHORTEST:
        raise DataError("A channel needs some time")
    notes = [
        replace(note, length=min(note.length, length - note.at))
        for note in channel.notes
        if note.at <= length - SHORTEST
    ]
    again = channel.again
    if again is not None and again > length - SHORTEST:
        channel = set_again(channel, 0)
    changes = tuple(one for one in channel.changes if one.at < length)
    return settle(Channel(tuple(n for n in notes if n.length >= SHORTEST), changes, length))


def set_again(channel: Channel, at: int | None) -> Channel:
    """Choose where a channel repeats from, or that it ends."""
    changes = [one for one in channel.changes if one.code != AGAIN]
    if at is not None:
        if channel.length - at < SHORTEST:
            raise DataError("A channel cannot repeat from its end")
        # It cannot go back to the middle of a note.
        at = next((n.at for n in channel.notes if n.at < at < n.end), at)
        # At the very start, the settings only have to be made once.
        place = sum(one.at < at or one.at == 0 for one in changes)
        changes.insert(place, Change(at, AGAIN))
    return settle(replace(channel, changes=tuple(changes)))


def move_again(channel: Channel, at: int) -> Channel:
    """Let a channel repeat from another time, or from the next one there is in that direction."""
    new = set_again(channel, at)
    if new.again == channel.again and at > channel.again:
        note = next((n for n in channel.notes if n.at < at < n.end), None)
        if note and note.end <= channel.length - SHORTEST:
            return set_again(channel, note.end)
    return new


def latest_again(channel: Channel) -> int:
    """The last time that a channel can repeat from."""
    last = channel.length - SHORTEST
    return next((n.at for n in channel.notes if n.at < last < n.end), last)


def settle(channel: Channel) -> Channel:
    """Close the few gaps that the game cannot make, which are 1, 2 and 5 ticks long."""
    for _ in range(_TRIES):
        points = {0, channel.length}
        points.update(note.at for note in channel.notes)
        points.update(note.end for note in channel.notes)
        points.update(change.at for change in channel.changes)
        bad = next(((a, b) for a, b in pairwise(sorted(points)) if not possible(b - a)), None)
        if bad is None:
            return channel
        channel = _close(channel, *bad)
    raise DataError("These times are too close together for the game. Use longer notes")


def _close(channel: Channel, first: int, second: int) -> Channel:
    starts = {note.at for note in channel.notes}
    ends = {note.end for note in channel.notes}
    if second not in starts | ends | {channel.length}:
        changes = tuple(replace(c, at=first) if c.at == second else c for c in channel.changes)
        return replace(channel, changes=changes)
    if first and first not in starts | ends:
        changes = tuple(replace(c, at=second) if c.at == first else c for c in channel.changes)
        return replace(channel, changes=changes)
    if first in ends:
        # Hold the note until the next thing.
        notes = tuple(
            replace(n, length=second - n.at) if n.end == first else n for n in channel.notes
        )
        return replace(channel, notes=notes)
    if first in starts:
        # A note that is too short.
        notes = tuple(n for n in channel.notes if n.at != first)
        return replace(channel, notes=notes)
    # A gap at the very start.
    notes = tuple(replace(n, at=0, length=n.end) if n.at == second else n for n in channel.notes)
    return replace(channel, notes=notes)


def real_time(channel: Channel, at: int) -> int | None:
    """The time in the channel that is heard at a time of the song. None after its end."""
    if at < channel.length:
        return at
    again = channel.again
    if again is None:
        return None
    return again + (at - again) % (channel.length - again)


def repeated(channel: Channel, start: int, end: int) -> Iterator[Note]:
    """The notes that are heard after the end of a channel, because it repeats."""
    again = channel.again
    if again is None:
        return
    part = channel.length - again
    shift = part * max(1, (start - again) // part)
    notes = [note for note in channel.notes if note.at >= again]
    while again + shift < end:
        for note in notes:
            if note.at + shift < end and note.end + shift > start:
                yield replace(note, at=note.at + shift)
        shift += part
