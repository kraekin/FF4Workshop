"""Finding a row of colours for a piece that comes from another tileset.

A tileset has 7 rows for map tiles, and each piece shows one. Colours are the numbers of 15
bits that the console has.
"""

from collections import Counter
from collections.abc import Iterable, Mapping, Set
from dataclasses import dataclass

from ff4workshop.codecs.graphics import to_rgb
from ff4workshop.services.pictures.colour_tools import split

ROWS, IN_ROW = 8, 16
_WEIGHTS = 3, 6, 1
"""The eye sees green best and blue worst."""
_SAME = 1
"""Out of 31. Nobody can see a difference this small."""
_NEVER = 1 << 40


@dataclass(frozen=True)
class Fit:
    """The row that a piece gets, and what each of its colours becomes."""

    row: int
    colours: Mapping[int, int]
    wrong: int
    """How different it looks. Zero if nobody can see it."""
    off: int
    """The same, with what nobody can see."""

    def table(self) -> bytes:
        """For bytes.translate."""
        return bytes(self.colours.get(colour, 0) for colour in range(256))


def _is_same(one: int, other: int) -> bool:
    pairs = zip(split(one), split(other), strict=True)
    return all(abs(a - b) <= _SAME for a, b in pairs)


def _distance(one: int, other: int) -> int:
    parts = zip(_WEIGHTS, to_rgb(one), to_rgb(other), strict=True)
    return sum(weight * (a - b) ** 2 for weight, a, b in parts)


@dataclass(frozen=True)
class Wish:
    """The colours of a piece in the tileset it comes from."""

    row: int
    theirs: tuple[int, ...]
    """All colours of that row."""
    used: tuple[tuple[int, int], ...]
    """The colours that the piece shows, and how often."""
    most: int
    """How many colours a piece can have here, with the transparent one."""
    lights: frozenset[int] = frozenset()
    """Colours that light up here just as there."""


class TargetColours:
    """The rows of colours that tiles are taken to. Some can still be free."""

    def __init__(self, colours: Iterable[int], free: Iterable[int], lit: Set[tuple[int, int]]):
        """Lit are the rows and colours that the game changes all the time."""
        self.values = list(colours)
        self._free = sorted(set(free) - {row for row, _ in lit})
        self._lit = lit
        self.brought: list[int] = []

    def _row(self, row: int) -> list[int]:
        return self.values[row * IN_ROW : (row + 1) * IN_ROW]

    def fit(self, wish: Wish) -> Fit:
        """The best row there is for a piece."""
        if not wish.used:
            return Fit(wish.row, {}, 0, 0)
        found = []
        for row in range(1, ROWS):
            if row not in self._free:
                found += [fit for fit in (self._as_it_is(row, wish), self._in(row, wish)) if fit]
        # The numbers of its colours stay if they can, and also its row.
        if as_it_is := self._as_it_is(0, wish):
            found.append(as_it_is)
        return min(found, key=lambda fit: (fit.wrong, fit.off, fit.row != wish.row))

    def _as_it_is(self, row: int, wish: Wish) -> Fit | None:
        """A piece in one row, with the same numbers for all colours."""
        ours, off = self._row(row), 0
        for c, count in wish.used:
            if row == wish.row and c in wish.lights:
                continue
            if c >= wish.most or (row, c) in self._lit or not _is_same(ours[c], wish.theirs[c]):
                return None
            off += count * _distance(ours[c], wish.theirs[c])
        return Fit(row, {c: c for c, _ in wish.used}, 0, off)

    def _in(self, row: int, wish: Wish) -> Fit:
        """A piece in one row, with the nearest colours."""
        ours, colours, wrong, off = self._row(row), {}, 0, 0
        places = [c for c in range(1, wish.most) if (row, c) not in self._lit]
        if not places:
            return Fit(row, {}, _NEVER, _NEVER)
        for c, count in wish.used:
            place = min(places, key=lambda i: _distance(ours[i], wish.theirs[c]))
            colours[c] = place
            distance = count * _distance(ours[place], wish.theirs[c])
            off += distance
            if not _is_same(ours[place], wish.theirs[c]):
                wrong += distance
        return Fit(row, colours, wrong, off)

    def bring(self, wishes: Iterable[Wish]) -> None:
        """Fill free rows with the colours of the other tileset, where they help most."""
        left = dict.fromkeys(wish for wish in wishes if wish.used)
        left = {
            wish: _NEVER if len(self._free) == ROWS - 1 else self.fit(wish).wrong for wish in left
        }
        while self._free and (left := {wish: wrong for wish, wrong in left.items() if wrong}):
            first = max(left, key=left.get)
            row, before = self._free.pop(0), list(self.values)
            self._fill(row, first, left)
            fits = {wish: self._in(row, wish).wrong for wish in left}
            if fits[first] < left[first]:
                self.brought.append(row)
                left = {wish: min(wrong, fits[wish]) for wish, wrong in left.items()}
            else:
                self.values = before
                self._free.insert(0, row)
            del left[first]

    def _fill(self, row: int, first: Wish, others: Iterable[Wish]) -> None:
        """Give a row the colours of a piece, and what others from the same row need."""
        wanted: Counter = Counter()
        for wish in others:
            if wish.theirs == first.theirs:
                wanted.update(dict(wish.used))
        if max(wanted) < first.most:
            new = list(first.theirs)
        else:
            new = [0, *_chosen(first, wanted)]
        self.values[row * IN_ROW : row * IN_ROW + len(new)] = new


def _chosen(first: Wish, wanted: Counter) -> list[int]:
    """The most useful colours of a row that has too many. Those of the piece come first."""
    theirs, room = first.theirs, first.most - 1
    needed: Counter = Counter()
    for c, count in first.used:
        needed[theirs[c]] += count
    while len(needed) > room:
        pairs = ((a, b) for a in needed for b in needed if needed[a] <= needed[b] and a != b)
        least, near = min(pairs, key=lambda pair: needed[pair[0]] * _distance(*pair))
        needed[near] += needed.pop(least)
    found = list(needed)
    for c, _ in wanted.most_common():
        if len(found) < room and theirs[c] not in found:
            found.append(theirs[c])
    return found
