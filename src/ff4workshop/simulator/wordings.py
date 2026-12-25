"""What each instruction becomes in the function that translate.py writes.

The names and what they do are those of instructions.py. A value gets a name that never changes
its meaning, so the flags can be worked out from it later, or not at all.
"""

from ff4workshop.simulator.instructions import C, I, M, N, V, X, Z
from ff4workshop.simulator.places import Finder, Place
from ff4workshop.simulator.trace import BRANCHES, Op, Trace


class Wordings:
    """The part of the translator that knows the instructions."""

    trace: Trace
    op: Op
    _places: Finder
    _low: str | None
    """What holds the part of A that is in use."""
    _low_waits: bool
    """Whether that still has to be put in A."""
    c: str | None
    z: str | None
    n: str | None
    v: str | None
    """What the flags come from, if they are not in p."""

    # Registers and flags

    def low(self) -> str:
        """The part of A that is in use, under a name that keeps its value."""
        if self._low is None:
            self._low = self.let("a & 255" if self.op.narrow_a else "a")
        return self._low

    def _set_a(self, value: str) -> None:
        self._low = value
        if self.op.narrow_a:
            self._low_waits = True
        else:
            self.add(f"a = {value}")
        self._result(value, self.op.narrow_a)

    def _whole_a(self) -> str:
        if self._low_waits:
            self.add(f"a = {self._all_of_a()}")
            self._low_waits = False
        return "a"

    def _put_whole_a(self, value: str) -> None:
        self.add(f"a = {value}")
        self._low, self._low_waits = None, False

    def _result(self, value: str, narrow: int) -> None:
        """Remember what the flags for zero and negative come from. The value has to stay."""
        self.z = f"not {value}"
        self.n = f"{value} & 128" if narrow else f"{value} >> 8 & 128"

    def _set_index(self, name: str, value: str) -> None:
        kept = self.let(value)
        self.add(f"{name} = {kept}")
        self._result(kept, self.op.narrow_x)

    def _carry(self) -> str:
        return f"({self.c})" if self.c is not None else "(p & 1)"

    def _settle(self) -> None:
        """Put all waiting flags in p."""
        if (flags := self._flags()) != "p":
            self.add(f"p = {flags}")
        self.c = self.z = self.n = self.v = None

    # Stack

    def _push(self, value: str, size: int) -> None:
        if size == 1:
            self.add(f"ram[s] = {value}")
            self.add("s = s - 1 & 65535")
        else:
            self.add(f"ram[s] = {value} >> 8 & 255; ram[s - 1 & 65535] = {value} & 255")
            self.add("s = s - 2 & 65535")

    def _pull(self, size: int) -> str:
        if size == 1:
            self.add("s = s + 1 & 65535")
            return self.let("ram[s]")
        self.add("s = s + 2 & 65535")
        return self.let("ram[s - 1 & 65535] | ram[s] << 8")

    # Instructions

    def _write(self, op: Op) -> None:
        if op.name in BRANCHES:
            self._branch(op)
        elif (
            op.name in ("bra", "brl", "nop")
            or op.name in ("jmp", "jml")
            and (op.mode in ("abs", "long"))
        ):
            pass
        else:
            getattr(self, "_" + op.name)(op)

    def _branch(self, op: Op) -> None:
        clear, set_ = {
            "bpl": (N, 0), "bmi": (0, N), "bvc": (V, 0), "bvs": (0, V),
            "bcc": (C, 0), "bcs": (0, C), "bne": (Z, 0), "beq": (0, Z),
        }[op.name]  # fmt: skip
        flag = clear or set_
        value = {N: self.n, V: self.v, C: self.c, Z: self.z}[flag]
        value = f"p & {flag}" if value is None else value
        self.add(f"if not ({value}):" if clear else f"if {value}:")
        if self._goes_back(op):
            self._again(" ")
        else:
            self._leave(" ", str(op.operand), str(op.bank))

    def _load(self, op: Op, narrow: int) -> str:
        return self._places.find(op).load(narrow)

    def _lda(self, op):
        self._set_a(self._load(op, op.narrow_a))

    def _ldx(self, op):
        self._set_index("x", self._load(op, op.narrow_x))

    def _ldy(self, op):
        self._set_index("y", self._load(op, op.narrow_x))

    def _sta(self, op):
        self._places.find(op).store(self.low(), op.narrow_a)

    def _stx(self, op):
        self._places.find(op).store("x", op.narrow_x)

    def _sty(self, op):
        self._places.find(op).store("y", op.narrow_x)

    def _stz(self, op):
        self._places.find(op).store("0", op.narrow_a)

    def _logic(self, op, sign: str) -> None:
        self._set_a(self.let(f"{self.low()} {sign} {self._load(op, op.narrow_a)}"))

    def _and(self, op):
        self._logic(op, "&")

    def _ora(self, op):
        self._logic(op, "|")

    def _eor(self, op):
        self._logic(op, "^")

    def _sum(self, op, value: str) -> None:
        old, (bits, top) = self.low(), (8, 0x80) if op.narrow_a else (16, 0x8000)
        total = self.let(f"{old} + {value} + {self._carry()}")
        self.c = f"{total} >> {bits}"
        self.v = f"~({old} ^ {value}) & ({old} ^ {total}) & {top}"
        self._set_a(self.let(f"{total} & {2 * top - 1}"))

    def _adc(self, op):
        self._sum(op, self._load(op, op.narrow_a))

    def _sbc(self, op):
        self._sum(op, self.let(f"{self._load(op, op.narrow_a)} ^ {_most(op.narrow_a)}"))

    def _compare(self, op, left: str, narrow: int) -> None:
        right = self._load(op, narrow)
        self.c = f"{left} >= {right}"
        self.z = f"{left} == {right}"
        self.n = f"{left} - {right} & 128" if narrow else f"{left} - {right} >> 8 & 128"

    def _cmp(self, op):
        self._compare(op, self.low(), op.narrow_a)

    def _cpx(self, op):
        self._compare(op, self.let("x"), op.narrow_x)

    def _cpy(self, op):
        self._compare(op, self.let("y"), op.narrow_x)

    def _step(self, name: str, by: str, op: Op) -> None:
        self._set_index(name, f"{name} {by} & {_most(op.narrow_x)}")

    def _inx(self, op):
        self._step("x", "+ 1", op)

    def _dex(self, op):
        self._step("x", "- 1", op)

    def _iny(self, op):
        self._step("y", "+ 1", op)

    def _dey(self, op):
        self._step("y", "- 1", op)

    def _change(self, op: Op, work: str, carry: str | None = None) -> None:
        """Work on A or a place in memory. The old value is {0} in what is done."""
        place: Place | None = None if op.mode == "acc" else self._places.find(op)
        old = self.low() if place is None else place.load(op.narrow_a)
        new = self.let(f"({work.format(old)}) & {_most(op.narrow_a)}")
        if carry is not None:
            self.c = carry.format(old)
        if place is None:
            self._set_a(new)
        else:
            place.store(new, op.narrow_a)
            self._result(new, op.narrow_a)

    def _inc(self, op):
        self._change(op, "{0} + 1")

    def _dec(self, op):
        self._change(op, "{0} - 1")

    def _asl(self, op):
        self._change(op, "{0} << 1", f"{{0}} >> {7 if op.narrow_a else 15}")

    def _lsr(self, op):
        self._change(op, "{0} >> 1", "{0} & 1")

    def _rol(self, op):
        self._change(op, f"{{0}} << 1 | {self._carry()}", f"{{0}} >> {7 if op.narrow_a else 15}")

    def _ror(self, op):
        top = 7 if op.narrow_a else 15
        self._change(op, f"{{0}} >> 1 | {self._carry()} << {top}", "{0} & 1")

    def _bit(self, op):
        value = self._load(op, op.narrow_a)
        self.z = f"not {value} & {self.low()}"
        if op.mode != "immm":
            self.n = f"{value} & 128" if op.narrow_a else f"{value} >> 8 & 128"
            self.v = f"{value} & {0x40 if op.narrow_a else 0x4000}"

    def _tsb(self, op):
        place = self._places.find(op)
        value, a = place.load(op.narrow_a), self.low()
        self.z = f"not {value} & {a}"
        place.store(self.let(f"{value} | {a}"), op.narrow_a)

    def _trb(self, op):
        place = self._places.find(op)
        value, a = place.load(op.narrow_a), self.low()
        self.z = f"not {value} & {a}"
        place.store(self.let(f"{value} & ~{a}"), op.narrow_a)

    def _tax(self, op):
        self._set_index("x", f"{self._whole_a()} & {_most(op.narrow_x)}")

    def _tay(self, op):
        self._set_index("y", f"{self._whole_a()} & {_most(op.narrow_x)}")

    def _txa(self, op):
        self._set_a(self.let(f"x & {_most(op.narrow_a)}"))

    def _tya(self, op):
        self._set_a(self.let(f"y & {_most(op.narrow_a)}"))

    def _txy(self, op):
        self._set_index("y", "x")

    def _tyx(self, op):
        self._set_index("x", "y")

    def _tsx(self, op):
        self._set_index("x", f"s & {_most(op.narrow_x)}")

    def _txs(self, op):
        self.add("s = x")

    def _tcs(self, op):
        self.add(f"s = {self._whole_a()}")

    def _tsc(self, op):
        value = self.let("s")
        self._put_whole_a(value)
        self._result(value, 0)

    def _tdc(self, op):
        self._put_whole_a(str(self.trace.direct))
        self._result(str(self.trace.direct), 0)

    def _tcd(self, op):
        value = self.let(self._whole_a())
        self.add(f"cpu.d = {value}")
        self._result(value, 0)

    def _xba(self, op):
        old = self._whole_a()
        self._put_whole_a(self.let(f"{old} >> 8 | ({old} & 255) << 8"))
        self._result(self.let("a & 255"), 1)

    def _pha(self, op):
        self._push(self.low(), 1 if op.narrow_a else 2)

    def _phx(self, op):
        self._push("x", 1 if op.narrow_x else 2)

    def _phy(self, op):
        self._push("y", 1 if op.narrow_x else 2)

    def _php(self, op):
        self._settle()
        self._push("p", 1)

    def _phb(self, op):
        self._push(str(self.trace.data_bank), 1)

    def _phk(self, op):
        self._push(str(op.bank), 1)

    def _phd(self, op):
        self._push(str(self.trace.direct), 2)

    def _pea(self, op):
        self._push(str(op.operand), 2)

    def _pla(self, op):
        self._set_a(self._pull(1 if op.narrow_a else 2))

    def _plx(self, op):
        self._set_index("x", self._pull(1 if op.narrow_x else 2))

    def _ply(self, op):
        self._set_index("y", self._pull(1 if op.narrow_x else 2))

    def _plb(self, op):
        value = self._pull(1)
        self.add(f"cpu.db = {value}")
        self._result(value, 1)

    def _pld(self, op):
        value = self._pull(2)
        self.add(f"cpu.d = {value}")
        self._result(value, 0)

    def _clc(self, op):
        self.c = "0"

    def _sec(self, op):
        self.c = "1"

    def _clv(self, op):
        self.v = "0"

    def _cli(self, op):
        self.add(f"p &= {0xFF & ~I}")

    def _sei(self, op):
        self.add(f"p |= {I}")

    def _cld(self, op):
        self.add("p &= 247")

    def _rep(self, op):
        self._set_p(op, f"p &= {0xFF & ~op.operand}")

    def _sep(self, op):
        self._set_p(op, f"p |= {op.operand}")

    def _set_p(self, op: Op, change: str) -> None:
        if op.operand & (N | V | Z | C):
            self._settle()
        if op.operand & M:
            self._whole_a()
            self._low = None
        self.add(change)
        if op.name == "sep" and op.operand & X:
            self.add("x &= 255; y &= 255")

    def _jsr(self, op):
        self._push(str(op.after - 1), 2)
        if op.mode != "abs":
            self._leave("", self._places.target(op), str(op.bank))

    def _jsl(self, op):
        self._push(str(op.bank), 1)
        self._push(str(op.after - 1), 2)

    def _jmp(self, op):
        self._leave("", self._places.target(op), str(op.bank))

    def _jml(self, op):
        target = self.let(self._places.target(op))
        self._leave("", f"{target} & 65535", f"{target} >> 16")

    def _rts(self, op):
        self._return(op, self.let(f"{self._pull(2)} + 1 & 65535"), str(op.bank), op.back)

    def _rtl(self, op):
        pc = self.let(f"{self._pull(2)} + 1 & 65535")
        bank = self._pull(1)
        self._return(op, pc, bank, op.back)

    def _return(self, op: Op, pc: str, bank: str, back: int | None) -> None:
        if back is None:
            self._leave("", pc, bank)
            return
        there = f"{pc} != {back}"
        if op.name == "rtl":
            there += f" or {bank} != {op.operand >> 16}"
        self.add(f"if {there}:")
        self._leave(" ", pc, bank)


def _most(narrow: int) -> int:
    return 0xFF if narrow else 0xFFFF
