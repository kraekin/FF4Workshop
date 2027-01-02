"""Writing a channel as a script, with the parts that come again written once."""

from functools import cache

from ff4workshop.codecs.repeats import Search
from ff4workshop.codecs.song import (
    AGAIN,
    COMMANDS,
    DOWN,
    END,
    HOLD,
    JUMP,
    LAST_TIME,
    LENGTHS,
    LOOP,
    LOOP_END,
    OCTAVE,
    REST,
    UP,
    Change,
    Channel,
)
from ff4workshop.errors import DataError

_NOTE, _CODE, _BYTES = range(3)
_PIECE = 5000
"""Tokens. The longest channel of the game has 4,765."""
_LONG = 1500


@cache
def pieces(length: int) -> tuple[int, ...]:
    """The fewest lengths that make up a time, longest first. Empty if there is no way."""
    if length in LENGTHS:
        return (length,)
    if length > 2 * LENGTHS[0]:
        many = (length - LENGTHS[0] - 1) // LENGTHS[0]
        return (LENGTHS[0],) * many + pieces(length - many * LENGTHS[0])
    best: tuple[int, ...] = ()
    for one in LENGTHS:
        if (
            one < length
            and (rest := pieces(length - one))
            and (not best or len(rest) + 1 < len(best))
        ):
            best = (one, *rest)
    return tuple(sorted(best, reverse=True))


def possible(length: int) -> bool:
    return length == 0 or bool(pieces(length))


def pack_channel(channel: Channel, start: int) -> bytes:
    """The script of a channel. The start is where it will be in the sound chip."""
    before, after = _tokens(channel)
    if after is None:
        return bytes((*_shortest(before, start, False), END))
    held = _goes_on(after)
    if held and not any(_is_note_or_rest(token) for token in after):
        return _held_for_ever(before, after, start)
    first = _shortest(before, start, held)
    place = start + len(first)
    return bytes((*first, *_shortest(after, place, held), JUMP, *place.to_bytes(2, "little")))


def _is_note_or_rest(token: tuple) -> bool:
    return token[0] == _NOTE or (token[0] == _CODE and token[1] < HOLD)


def _is_hold(token: tuple) -> bool:
    return token[0] == _CODE and HOLD <= token[1] < COMMANDS


def _goes_on(tokens: list[tuple]) -> bool:
    """If a note from before goes on here. Commands can come before that."""
    return next((_is_hold(t) for t in tokens if _is_hold(t) or _is_note_or_rest(t)), False)


def _held_for_ever(before: list[tuple], after: list[tuple], start: int) -> bytes:
    """A channel whose last note never ends.

    At the start of a note the sound program looks for the next one, and it hangs if a jump
    always leads to the same note again. The end of a loop leads it to the start of the loop
    that it is in, so the note gets a loop of its own, and the search finds the note.
    """
    place = max(i for i, token in enumerate(before) if token[0] == _NOTE)
    head = _shortest(before[:place], start, False)
    writer = _Writer(start)
    writer.write([(_BYTES, bytes((LOOP, 0))), *before[place:]])
    writer.write([(_BYTES, bytes((LOOP, 0))), *after])
    return bytes((*head, *writer.data, LOOP_END))


def _shortest(tokens: list[tuple], start: int, held: bool) -> bytes:
    """Try notes that know their octave, and notes with every change of octave before them.

    The second way is better for parts that go up or down each time they come again. If the
    last note is held, it goes on after the tokens.
    """
    ways = []
    for one in (tokens, _with_octaves(tokens)) if len(tokens) < _LONG else (tokens,):
        writer = _Writer(start)
        writer.write(_plan(one, held))
        ways.append(bytes(writer.data))
    return min(ways, key=len)


# What to write


def _tokens(channel: Channel) -> tuple[list[tuple], list[tuple] | None]:
    """Everything in its order: before the place that it repeats from, and after it."""
    parts: list[list[tuple]] = [[]]
    time, ringing, waiting = 0, None, list(channel.notes)

    def wait(until: int) -> None:
        nonlocal time, ringing
        while time < until:
            if ringing is None and waiting and waiting[0].at == time:
                ringing = waiting.pop(0)
                first = True
            else:
                first = False
            stop = until
            if ringing is not None:
                stop = min(stop, ringing.end)
            elif waiting:
                stop = min(stop, waiting[0].at)
            lengths = pieces(stop - time)
            if not lengths:
                raise DataError(f"The game cannot wait for only {stop - time} of 192 ticks")
            for length in lengths:
                place = LENGTHS.index(length)
                if ringing is None:
                    parts[-1].append((_CODE, REST + place))
                elif first:
                    parts[-1].append((_NOTE, ringing.pitch, place))
                    first = False
                else:
                    parts[-1].append((_CODE, HOLD + place))
            time = stop
            if ringing is not None and ringing.end == time:
                ringing = None

    for change in channel.changes:
        wait(change.at)
        if change.code == AGAIN:
            parts.append([])
        else:
            parts[-1].append((_BYTES, _as_bytes(change)))
    wait(channel.length)
    if len(parts) == 1:
        return parts[0], None
    if channel.again == channel.length:
        raise DataError("What a channel repeats would be too short")
    return parts[0], parts[1]


def _with_octaves(tokens: list[tuple]) -> list[tuple]:
    result: list[tuple] = []
    last: int | None = None
    for token in tokens:
        if token[0] == _NOTE:
            octave, what = divmod(token[1], 12)
            if last is not None and 0 < abs(octave - last) < 3:
                result += [(_CODE, UP if octave > last else DOWN)] * abs(octave - last)
            elif octave != last:
                result.append((_BYTES, bytes((OCTAVE, octave))))
            last = octave
            token = _CODE, what * 15 + token[2]
        result.append(token)
    return result


def _as_bytes(change: Change) -> bytes:
    return bytes((change.code, *change.values))


# Which parts to repeat


def _plan(tokens: list[tuple], held_after: bool = False) -> list:
    """The tokens as a tree: tokens, ("loop", times, part) and ("last", part, middle)."""
    numbers: dict[tuple, int] = {}
    row = tuple(numbers.setdefault(token, len(numbers)) for token in tokens)
    words = list(numbers)
    costs = tuple(len(word[1]) if word[0] == _BYTES else 1 for word in words)
    # The program looks for the next note to know if this one goes on. It gets that wrong where
    # parts begin and end, so none of them can have a longer note across its borders.
    holds = frozenset(i for i, word in enumerate(words) if _is_hold(word))
    others = frozenset(i for i, word in enumerate(words) if _is_note_or_rest(word))
    search, tree = Search(costs, holds, others), []
    while row:
        # Looking through a very long row takes much longer than through its pieces.
        held, end = search.held(row, held_after), min(_PIECE, len(row))
        while end < len(row) and held[end]:
            end += 1
        tree += _named(search.all(row[:end], held[end])[1], words)
        row = row[end:]
    return tree


def _named(tree: tuple, words: list[tuple]) -> list:
    result = []
    for item in tree:
        if isinstance(item, int):
            result.append(words[item])
        elif item[0] == "loop":
            result.append(("loop", item[1], _named(item[2], words)))
        else:
            result.append(("last", _named(item[1], words), _named(item[2], words)))
    return result


# Writing


class _Writer:
    def __init__(self, start: int) -> None:
        self.data = bytearray()
        self.octave: int | None = None
        self._start = start

    def write(self, tree: list) -> None:
        for item in tree:
            if item[0] == _NOTE:
                self._note(item[1], item[2])
            elif item[0] == _CODE:
                self.data.append(item[1])
            elif item[0] == _BYTES:
                self.data += item[1]
            elif item[0] == "loop":
                self.data += bytes((LOOP, item[1] - 1))
                self._part(item[2])
                self.data.append(LOOP_END)
            else:
                self._twice(item[1], item[2])

    def _note(self, pitch: int, length: int) -> None:
        octave, what = divmod(pitch, 12)
        self._go_to(octave)
        self.data.append(what * 15 + length)

    def _part(self, tree: list) -> None:
        """A part that runs more than once, so it must work with the octave from its own end."""
        before, size = self.octave, len(self.data)
        ways = []
        for first in (before, None):
            del self.data[size:]
            self.octave = first
            self.write(tree)
            after = self.octave
            if first is not None and after != first:
                self._go_to(first)
            ways.append((len(self.data), bytes(self.data[size:]), self.octave))
            if after == before:
                break
        _, data, self.octave = min(ways, key=lambda way: way[0])
        self.data[size:] = data

    def _go_to(self, octave: int) -> None:
        if self.octave is not None and abs(octave - self.octave) == 1:
            self.data.append(UP if octave > self.octave else DOWN)
        elif octave != self.octave:
            self.data += bytes((OCTAVE, octave))
        self.octave = octave

    def _twice(self, tree: list, middle: list) -> None:
        self.data += bytes((LOOP, 1))
        before, size = self.octave, len(self.data)
        for first in (before, None):
            del self.data[size:]
            self.octave = first
            self.write(tree)
            skip, octave = len(self.data), self.octave
            self.data += bytes((LAST_TIME, 2, 0, 0))
            self.write(middle)
            if first is None or self.octave == first:
                break
        self.data.append(LOOP_END)
        place = self._start + len(self.data)
        self.data[skip + 2 : skip + 4] = place.to_bytes(2, "little")
        self.octave = octave
