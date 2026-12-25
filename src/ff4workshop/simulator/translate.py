"""Turning a run of the game's instructions into a Python function that does the same.

The function keeps the registers in variables. It works out the flags only where something needs
them, and knows beforehand where most data is. It takes the processor and how many instructions
it may do, and returns how many it did. It gives the same results as instructions.py.
"""

import re
from collections.abc import Callable

from ff4workshop.simulator.instructions import C, N, V, X, Z
from ff4workshop.simulator.places import Finder
from ff4workshop.simulator.trace import BRANCHES, Op, Trace
from ff4workshop.simulator.wordings import Wordings

Work = Callable[..., int]

_A = frozenset("lda and ora eor adc sbc txa tya tsc tdc xba pla".split())
_X = frozenset("ldx inx dex tax tyx tsx plx".split())
_Y = frozenset("ldy iny dey tay txy ply".split())
_S = frozenset(
    "txs tcs pha phx phy php phb phd phk pea pla plx ply plb pld jsr jsl rts rtl".split()
)
_ONLY_READS = frozenset((*BRANCHES, "lda", "ldx", "ldy", "cmp", "cpx", "cpy", "bit", "bra", "nop"))
"""A loop of these does the same again and again, until an interrupt changes something."""


def _changed(ops: tuple[Op, ...]) -> set[str]:
    """The registers that some instructions change."""
    result = set()
    for op in ops:
        names = [name for name, group in zip("axys", (_A, _X, _Y, _S), strict=True)
                 if op.name in group]  # fmt: skip
        if op.mode == "acc":
            names.append("a")
        if op.name == "sep" and op.operand & X:
            names += "xy"
        result.update(names)
    return result


class _Translator(Wordings):
    def __init__(self, trace: Trace, rom_size: int) -> None:
        self.trace = trace
        self._places = Finder(trace, rom_size, self)
        self.lines: list[str] = []
        self._names = 0
        self._loops = any(self._goes_back(op) for op in trace.ops) or self._ends_at_start()
        self._changed = _changed(trace.ops) if self._loops else set()
        self._count = 0
        self._start_again()

    def _start_again(self) -> None:
        """At the beginning of a loop all flags are in p, and all of A is in a."""
        self._low: str | None = None
        self._low_waits = False
        self.c: str | None = None
        self.z: str | None = None
        self.n: str | None = None
        self.v: str | None = None

    # Text

    def add(self, line: str) -> None:
        self.lines.append(line)

    def let(self, value: str) -> str:
        """Keep a value under a name of its own, which never gets another one."""
        self._names += 1
        name = f"t{self._names}"
        self.add(f"{name} = {value}")
        return name

    def source(self) -> str:
        for op in self.trace.ops:
            self.op = op
            self._count += 1
            if not self._loops:
                self._changed |= _changed((op,))
            self._write(op)
        if self.trace.end is not None:
            bank, pc = self.trace.end
            if self._ends_at_start():
                self._again("")
            else:
                self._leave("", str(pc), str(bank))
        body = self.lines
        text = "\n".join(body)
        needed = [name for name in ("a", "x", "y", "s", "p", "ram", "rom")
                  if name in self._changed or re.search(rf"\b(?<!\.){name}\b", text)]  # fmt: skip
        first = [f" {name} = cpu.{name}" for name in needed]
        if self._loops:
            first += [" n = 0", " last = None", " while True:"]
        return "\n".join(
            ["def run(cpu, room):", *first, *(("  " if self._loops else " ") + one for one in body)]
        )

    # Leaving and going round

    def _is_start(self, bank: int, pc: int, narrow_a: int, narrow_x: int) -> bool:
        trace = self.trace
        return (bank, pc, narrow_a, narrow_x) == (
            trace.bank, trace.start, trace.narrow_a, trace.narrow_x,
        )  # fmt: skip

    def _goes_back(self, op: Op) -> bool:
        return op.name in BRANCHES and self._is_start(op.bank, op.operand, op.narrow_a, op.narrow_x)

    def _ends_at_start(self) -> bool:
        """The last instruction goes on to the first one."""
        last = self.trace.ops[-1]
        if last.name in ("rep", "sep", "plb", "tcd", "pld") or self.trace.end is None:
            return False
        return self._is_start(*self.trace.end, last.narrow_a, last.narrow_x)

    def _flags(self) -> str:
        """All flags, with those that were waiting."""
        waiting = ((self.n, N), (self.z, Z), (self.c, C), (self.v, V))
        gone = sum(bit for value, bit in waiting if value is not None)
        if not gone:
            return "p"
        parts = [f"p & {0xFF & ~gone}"]
        if self.n is not None:
            parts.append(f"({self.n})")
        if self.z is not None:
            parts.append(f"(2 if {self.z} else 0)")
        if self.c is not None:
            parts.append(f"({self.c})")
        if self.v is not None:
            parts.append(f"(64 if {self.v} else 0)")
        return " | ".join(part for part in parts if part != "(0)")

    def _all_of_a(self) -> str:
        return f"a & 65280 | {self._low}" if self._low_waits else "a"

    def _leave(self, space: str, pc: str, bank: str) -> None:
        if "a" in self._changed or self._low_waits:
            self.add(f"{space}cpu.a = {self._all_of_a()}")
        for name in "xys":
            if name in self._changed:
                self.add(f"{space}cpu.{name} = {name}")
        self.add(f"{space}cpu.p = {self._flags()}")
        if bank != str(self.trace.bank):
            self.add(f"{space}cpu.pb = {bank}")
        self.add(f"{space}cpu.pc = {pc}")
        self.add(f"{space}return {f'n + {self._count}' if self._loops else self._count}")

    def _again(self, space: str) -> None:
        """Go back to the start, if there is time for all of it."""
        add, count = self.add, self._count
        if self._low_waits:
            add(f"{space}a = {self._all_of_a()}")
        if (flags := self._flags()) != "p":
            add(f"{space}p = {flags}")
        add(f"{space}n += {count}")
        if self._only_waits():
            # Nothing has changed since the last time, so nothing will until an interrupt.
            add(f"{space}if last == (a, x, y, p): n += (room - n) // {count} * {count}")
            add(f"{space}last = a, x, y, p")
        add(f"{space}if n + {len(self.trace.ops)} <= room: continue")
        for name in "axys":
            if name in self._changed:
                add(f"{space}cpu.{name} = {name}")
        add(f"{space}cpu.p = p")
        add(f"{space}cpu.pc = {self.trace.start}")
        add(f"{space}return n")

    def _only_waits(self) -> bool:
        done = self.trace.ops[: self._count]
        return all(op.name in _ONLY_READS for op in done) and all(
            self._places.is_memory(op) for op in done
        )


def translate(trace: Trace, rom_size: int) -> Work:
    found: dict = {}
    exec(compile(_Translator(trace, rom_size).source(), "<the game>", "exec"), found)  # noqa: S102
    return found["run"]
