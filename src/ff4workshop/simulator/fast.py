"""A processor that turns the busiest parts of the game's program into Python functions.

It does exactly the same as the plain one, at several times the speed. The animation window uses
it. The tests of the game's code use the plain one, which is easier to look into.
"""

from collections.abc import Callable

from ff4workshop.simulator.cpu import FIRST_LINE, LINES, Cpu
from ff4workshop.simulator.instructions import M, X
from ff4workshop.simulator.trace import Trace, find_trace
from ff4workshop.simulator.translate import Work, translate

_BUSY = 16
"""How often a run has to begin at a place before it is worth a translation."""
_NEVER = 1 << 30


class FastCpu(Cpu):
    def __init__(self, rom: bytes) -> None:
        super().__init__(rom)
        self._works: dict[int, tuple[Work, int, bool]] = {}
        """What was translated, how many instructions it is long, and if it sets the time."""
        self._traces: dict[int, Trace] = {}
        self._passed: dict[int, int] = {}
        self._breaks: set[int] = set()
        self._line: tuple[int, int, int] = -1, 0, 0

    def change_rom(self, rom: bytes) -> None:
        """Carry on with another ROM. What was translated stays, where the program is the same."""
        if rom is self.rom:
            return
        same_size = len(rom) == len(self.rom)
        super().change_rom(rom)
        self._forget(lambda trace: not same_size or any(
            self._code(place, len(code)) != code for place, code in trace.code
        ))  # fmt: skip

    def _code(self, place: int, size: int) -> bytes:
        at = ((place >> 16 & 0x7F) << 15 | place & 0x7FFF) % len(self.rom)
        return self.rom[at : at + size]

    def _forget(self, wrong: Callable[[Trace], bool]) -> None:
        for key in [key for key, trace in self._traces.items() if wrong(trace)]:
            del self._traces[key], self._works[key]
        self._passed.clear()

    def _stop_at(self, places: set[int]) -> None:
        """Make sure that nothing translated runs past a place that has to be seen."""
        if new := places - self._breaks:
            self._breaks |= new
            first = lambda trace: trace.bank << 16 | trace.start  # noqa: E731
            self._forget(lambda trace: bool(new & (trace.places - {first(trace)})))

    def go(self, places: frozenset[int], most: int) -> bool:
        self._stop_at({*places, *self.hooks})
        end, hooks, works, passed = self.count + most, self.hooks, self._works, self._passed
        safe = 0
        """Up to where no interrupt can come, in instructions since the last screen."""
        begins = True
        """Whether a run begins here. The rest of a run does not need a translation as well."""
        while True:
            place = self.pb << 16 | self.pc
            if place in hooks:
                hooks[place](self)
                safe = 0
                place = self.pb << 16 | self.pc
            if place in places:
                return True
            if self.count >= end:
                return False
            key = place | (self.p & (M | X)) << 20 | self.db << 32 | self.d << 40
            work = works.get(key)
            if work is None:
                if begins:
                    times = passed[key] = passed.get(key, 0) + 1
                    if times == _BUSY and not self.e:
                        self._translate(key)
                self.step()
                safe = 0
                # After something that cannot be translated, another run begins.
                begins = (
                    not 0 < (self.pb << 16 | self.pc) - place <= 4 or passed.get(key, 0) > _BUSY
                )
                continue
            begins = True
            run, length, sets_time = work
            since = self._since_nmi
            if since + length > safe:
                safe = since + self._room()
                if since + length > safe:
                    self.step()
                    safe = 0
                    continue
            done = run(self, min(safe - since, max(end - self.count, length)))
            self.count += done
            self._since_nmi = since + done
            if sets_time:
                safe = 0

    def _translate(self, key: int) -> None:
        trace = find_trace(self, self._breaks)
        if trace is not None:
            self._traces[key] = trace
            self._works[key] = translate(trace, len(self.rom)), len(trace.ops), trace.sets_time

    def _room(self) -> int:
        """How many instructions there are before the next interrupt may come."""
        now = self._since_nmi + 1
        room = self.NMI_EVERY - now
        if self.io[0x4200] & 0x30:
            wanted = self.io[0x4209] | (self.io[0x420A] & 1) << 8
            if wanted != self._line[0]:
                self._line = wanted, *self._when(wanted)
            _, first, last = self._line
            if first <= now <= last:
                return 0
            self._line_done = False
            if now < first:
                room = min(room, first - now)
        return room

    def _when(self, line: int) -> tuple[int, int]:
        """The first and the last instruction since the last screen that are on a line."""
        if line >= LINES:
            return _NEVER, _NEVER
        first, end = (
            -(-number * self.NMI_EVERY // LINES)
            for number in ((line - FIRST_LINE) % LINES, (line - FIRST_LINE) % LINES + 1)
        )
        return first, end - 1
