"""Finding the parts of a channel that come again, to write them once.

A channel is a row of numbers here, one for each different token of its script.
"""

import re
from bisect import bisect_right
from itertools import accumulate

_LOOP_COST, _LAST_COST = 3, 7
_DEEPEST = 4
_MOST_TIMES = 255
_TRIES = 4
_MOST_WORK = 15 * 10**8
"""Pairs of tokens. After so much looking, parts inside of parts are left as they are. The
longest channel of the game needs two thirds of it."""
_SMALL, _EDGE = 32, 4
"""A longer part that repeats is only tried at the first and last places where it can start."""
_LEAST = 3
"""Tokens that a part must have to be worth writing once when it comes twice."""
_OTHER = re.compile(rb"[^\0]")
Places = dict[int, list[tuple[int, ...]]]


class Search:
    """Finds the shortest way to write a row of tokens."""

    def __init__(
        self, costs: tuple[int, ...], holds: frozenset[int], others: frozenset[int]
    ) -> None:
        self._costs, self._holds, self._others = costs, holds, others
        self._known: dict[tuple, tuple[int, tuple]] = {}
        self._loops: Places = {}
        self.work = 0

    def held(self, row: tuple[int, ...], after: bool) -> list[bool]:
        """For each place and the end: if the next note or rest there is a longer note going on."""
        result = [after] * (len(row) + 1)
        for at in range(len(row) - 1, -1, -1):
            token = row[at]
            result[at] = token in self._holds or (token not in self._others and result[at + 1])
        return result

    def all(self, row: tuple[int, ...], after: bool) -> tuple[int, tuple]:
        """The bytes it takes, and the tree. After it, a note can go on."""
        self._loops, twice = _repeats(row, self._costs)
        return self._best(row, 0, 0, after, twice)

    def _best(
        self, row: tuple[int, ...], first: int, depth: int, after: bool, twice: Places
    ) -> tuple[int, tuple]:
        """The same for a part, with the place where it is in the whole row."""
        key = row, depth, after
        if key not in self._known:
            self._known[key] = self._look(row, first, depth, after, twice)
        return self._known[key]

    def _look(
        self, row: tuple[int, ...], first: int, depth: int, after: bool, twice: Places
    ) -> tuple[int, tuple]:
        count, costs = len(row), self._costs
        plain = sum(costs[i] for i in row)
        if depth == _DEEPEST or plain <= _LOOP_COST + 1 or (depth and self.work > _MOST_WORK):
            return plain, row
        self.work += count * count
        loops = self._loops
        # From the end to the start: the cheapest way to write the rest.
        cost = [0] * (count + 1)
        choice: list = [None] * count
        held = self.held(row, after)
        for at in range(count - 1, -1, -1):
            cost[at] = costs[row[at]] + cost[at + 1]
            if held[at]:
                continue
            short: list[tuple[int, int]] = []
            for period, start, stop in loops.get(first + at, ()):
                # As it is in this part, which can begin and end in the middle of it.
                length = min(stop, first + count - period) - first - at
                if length < period or (
                    period > _SMALL and first + at - max(start, first) >= _EDGE
                    and length - period >= _EDGE
                ):  # fmt: skip
                    continue
                if any(period % p == 0 and n >= period - p for p, n in short):
                    continue  # The part itself is a smaller one that repeats.
                short.append((period, length))
                part = self._best(row[at : at + period], first + at, depth + 1, False, {})
                for times in {2, min(_MOST_TIMES, length // period + 1)}:
                    if held[at + period * times]:
                        continue
                    total = part[0] + _LOOP_COST + cost[at + period * times]
                    if total < cost[at]:
                        cost[at], choice[at] = total, ("loop", times, part[1], period * times)
            # What the second time costs now is about what writing it once can save.
            saved = [
                (saving, p, n) for p, n in twice.get(at, ())
                if (saving := cost[at + p] - cost[at + p + n]) > _LAST_COST
            ]  # fmt: skip
            for _, period, length in sorted(saved, reverse=True)[:_TRIES]:
                if held[at + length] or held[at + period + length]:
                    continue
                part = self._best(row[at : at + length], at, 1, False, {})
                middle = self._best(row[at + length : at + period], at + length, 1, False, {})
                size = period + length
                total = part[0] + middle[0] + _LAST_COST + cost[at + size]
                if total < cost[at]:
                    cost[at], choice[at] = total, ("last", part[1], middle[1], size)
        tree, at = [], 0
        while at < count:
            if choice[at] is None:
                tree.append(row[at])
                at += 1
            else:
                tree.append(choice[at][:-1])
                at += choice[at][-1]
        return cost[0], tuple(tree)


def _repeats(row: tuple[int, ...], costs: tuple[int, ...]) -> tuple[Places, Places]:
    """Where the same tokens come again: right after each other, and with others between them.

    For each place this has how far on they come again. For the first kind it also has the first
    and the last place where that is so, and for the second kind how many tokens do.
    """
    count = len(row)
    loops: Places = {}
    apart: Places = {}
    written = (0, *accumulate(costs[token] for token in row))
    """The bytes of everything before each place. A part that saves nothing is not listed."""
    runs: dict[int, tuple[list[int], list[int]]] = {}
    """Where parts of each small length come again and again, from their first to their last."""
    low = int.from_bytes(bytes(token & 0xFF for token in row), "little")
    high = int.from_bytes(bytes(token >> 8 for token in row), "little")
    for period in range(1, count):
        # Comparing all tokens at once: a zero byte is a token that is the same as a later one.
        left = count - period
        different = (low ^ low >> 8 * period) | (high ^ high >> 8 * period)
        same = (different & (1 << 8 * left) - 1).to_bytes(left, "little")
        least = bytes(min(period, _LEAST))
        stop = 0
        while (start := same.find(least, stop)) >= 0:
            other = _OTHER.search(same, start)
            stop = other.start() if other else left
            length = stop - start
            if length < period:
                if written[start + length] - written[start] > _LAST_COST:
                    apart.setdefault(start, []).append((period, length))
                continue
            last = stop - period
            if _is_longer_one(runs, period, start, last):
                continue
            if period <= _SMALL:
                starts, stops = runs.setdefault(period, ([], []))
                starts.append(start)
                stops.append(stop)
            for at in range(start, last + 1):
                loops.setdefault(at, []).append((period, start, stop))
    return loops, apart


def _is_longer_one(
    runs: dict[int, tuple[list[int], list[int]]], period: int, start: int, last: int
) -> bool:
    """If a part is only a smaller one several times, at all places where it can start."""
    for small, (starts, stops) in runs.items():
        if period % small == 0:
            place = bisect_right(starts, start) - 1
            if place >= 0 and stops[place] - last >= period - small:
                return True
    return False
