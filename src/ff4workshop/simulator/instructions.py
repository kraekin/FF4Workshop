"""What each instruction of the 65816 does.

A method gets the addressing mode and the address, and works on the processor's registers.
"""

from collections.abc import Callable

from ff4workshop.errors import SimulationError

N, V, M, X, D, I, Z, C = 0x80, 0x40, 0x20, 0x10, 0x08, 0x04, 0x02, 0x01


class Instructions:
    # Helpers for instructions

    def _load(self, address: int, flag: int) -> int:
        return self.read(address) if self.p & flag else self._word(address)

    def _store(self, address: int, value: int, flag: int) -> None:
        self.write(address, value & 0xFF)
        if not self.p & flag:
            self.write(address + 1 & 0xFFFFFF, value >> 8 & 0xFF)

    def _flags(self, value: int, narrow: int) -> None:
        self.p &= ~(N | Z)
        if value & (0xFF if narrow else 0xFFFF) == 0:
            self.p |= Z
        if value & (0x80 if narrow else 0x8000):
            self.p |= N

    def _set_a(self, value: int) -> None:
        self.a = self.a & 0xFF00 | value & 0xFF if self.p & M else value & 0xFFFF
        self._flags(value, self.p & M)

    def _carry(self, on: bool) -> None:
        self.p = self.p | C if on else self.p & ~C

    def _set_p(self, value: int) -> None:
        self.p = value | (M | X if self.e else 0)
        if self.p & X:
            self.x &= 0xFF
            self.y &= 0xFF

    def _get_a(self) -> int:
        return self.a & 0xFF if self.p & M else self.a

    def _jump(self, on: int, target: int) -> None:
        if on:
            self.pc = target

    def _change(self, mode: str, at: int, work: Callable[[int, int], int]) -> None:
        top = 0x80 if self.p & M else 0x8000
        value = work(self._get_a() if mode == "acc" else self._load(at, M), top)
        value &= top * 2 - 1
        if mode == "acc":
            self._set_a(value)
        else:
            self._store(at, value, M)
            self._flags(value, self.p & M)

    def _compare(self, left: int, at: int, flag: int) -> None:
        right = self._load(at, flag)
        self._carry(left >= right)
        self._flags(left - right, self.p & flag)

    def _add(self, value: int) -> None:
        if self.p & D:
            raise SimulationError("decimal mode")
        top = 0x80 if self.p & M else 0x8000
        a = self._get_a()
        total = a + value + (self.p & C)
        self._carry(total >= top * 2)
        self.p = self.p | V if ~(a ^ value) & (a ^ total) & top else self.p & ~V
        self._set_a(total)

    # Instructions

    def _lda(self, m, at):
        self._set_a(self._load(at, M))

    def _sta(self, m, at):
        self._store(at, self.a, M)

    def _stz(self, m, at):
        self._store(at, 0, M)

    def _stx(self, m, at):
        self._store(at, self.x, X)

    def _sty(self, m, at):
        self._store(at, self.y, X)

    def _and(self, m, at):
        self._set_a(self._get_a() & self._load(at, M))

    def _ora(self, m, at):
        self._set_a(self._get_a() | self._load(at, M))

    def _eor(self, m, at):
        self._set_a(self._get_a() ^ self._load(at, M))

    def _adc(self, m, at):
        self._add(self._load(at, M))

    def _sbc(self, m, at):
        self._add(self._load(at, M) ^ (0xFF if self.p & M else 0xFFFF))

    def _cmp(self, m, at):
        self._compare(self._get_a(), at, M)

    def _cpx(self, m, at):
        self._compare(self.x, at, X)

    def _cpy(self, m, at):
        self._compare(self.y, at, X)

    def _set_x(self, value):
        self.x = value & (0xFF if self.p & X else 0xFFFF)
        self._flags(self.x, self.p & X)

    def _set_y(self, value):
        self.y = value & (0xFF if self.p & X else 0xFFFF)
        self._flags(self.y, self.p & X)

    def _ldx(self, m, at):
        self._set_x(self._load(at, X))

    def _ldy(self, m, at):
        self._set_y(self._load(at, X))

    def _inx(self, m, at):
        self._set_x(self.x + 1)

    def _iny(self, m, at):
        self._set_y(self.y + 1)

    def _dex(self, m, at):
        self._set_x(self.x - 1)

    def _dey(self, m, at):
        self._set_y(self.y - 1)

    def _tax(self, m, at):
        self._set_x(self.a)

    def _tay(self, m, at):
        self._set_y(self.a)

    def _txa(self, m, at):
        self._set_a(self.x)

    def _tya(self, m, at):
        self._set_a(self.y)

    def _txy(self, m, at):
        self._set_y(self.x)

    def _tyx(self, m, at):
        self._set_x(self.y)

    def _tsx(self, m, at):
        self._set_x(self.s)

    def _txs(self, m, at):
        self.s = self.x

    def _tcs(self, m, at):
        self.s = self.a

    def _tsc(self, m, at):
        self.a = self.s
        self._flags(self.a, 0)

    def _tcd(self, m, at):
        self.d = self.a
        self._flags(self.a, 0)

    def _tdc(self, m, at):
        self.a = self.d
        self._flags(self.a, 0)

    def _xba(self, m, at):
        self.a = self.a >> 8 | (self.a & 0xFF) << 8
        self._flags(self.a, 1)

    def _inc(self, m, at):
        self._change(m, at, lambda v, top: v + 1)

    def _dec(self, m, at):
        self._change(m, at, lambda v, top: v - 1)

    def _asl(self, m, at):
        def work(v, top):
            self._carry(v & top)
            return v << 1

        self._change(m, at, work)

    def _lsr(self, m, at):
        def work(v, top):
            self._carry(v & 1)
            return v >> 1

        self._change(m, at, work)

    def _rol(self, m, at):
        def work(v, top):
            old = self.p & C
            self._carry(v & top)
            return v << 1 | old

        self._change(m, at, work)

    def _ror(self, m, at):
        def work(v, top):
            old = self.p & C
            self._carry(v & 1)
            return v >> 1 | (top if old else 0)

        self._change(m, at, work)

    def _bit(self, m, at):
        value = self._load(at, M)
        top = 0x80 if self.p & M else 0x8000
        self.p = self.p & ~Z | (0 if value & self._get_a() else Z)
        if m != "immm":
            self.p &= ~(N | V)
            self.p |= (N if value & top else 0) | (V if value & top >> 1 else 0)

    def _tsb(self, m, at):
        value, a = self._load(at, M), self._get_a()
        self.p = self.p & ~Z | (0 if value & a else Z)
        self._store(at, value | a, M)

    def _trb(self, m, at):
        value, a = self._load(at, M), self._get_a()
        self.p = self.p & ~Z | (0 if value & a else Z)
        self._store(at, value & ~a, M)

    def _bpl(self, m, at):
        self._jump(not self.p & N, at)

    def _bmi(self, m, at):
        self._jump(self.p & N, at)

    def _bvc(self, m, at):
        self._jump(not self.p & V, at)

    def _bvs(self, m, at):
        self._jump(self.p & V, at)

    def _bcc(self, m, at):
        self._jump(not self.p & C, at)

    def _bcs(self, m, at):
        self._jump(self.p & C, at)

    def _bne(self, m, at):
        self._jump(not self.p & Z, at)

    def _beq(self, m, at):
        self._jump(self.p & Z, at)

    def _bra(self, m, at):
        self.pc = at

    def _brl(self, m, at):
        self.pc = at

    def _jmp(self, m, at):
        self.pc = (at if m == "abs" else self._word(at)) & 0xFFFF

    def _jml(self, m, at):
        target = at if m == "long" else self._long(at)
        self.pb, self.pc = target >> 16, target & 0xFFFF

    def _jsr(self, m, at):
        self.push(self.pc - 1 & 0xFFFF, 2)
        self.pc = (at if m == "abs" else self._word(at)) & 0xFFFF

    def _jsl(self, m, at):
        self.push(self.pb)
        self.push(self.pc - 1 & 0xFFFF, 2)
        self.pb, self.pc = at >> 16, at & 0xFFFF

    def _rts(self, m, at):
        self.pc = self.pull(2) + 1 & 0xFFFF

    def _rtl(self, m, at):
        self.pc = self.pull(2) + 1 & 0xFFFF
        self.pb = self.pull()

    def _rti(self, m, at):
        self._set_p(self.pull())
        self.pc = self.pull(2)
        self.pb = self.pull()

    def _pha(self, m, at):
        self.push(self.a, 1 if self.p & M else 2)

    def _phx(self, m, at):
        self.push(self.x, 1 if self.p & X else 2)

    def _phy(self, m, at):
        self.push(self.y, 1 if self.p & X else 2)

    def _php(self, m, at):
        self.push(self.p)

    def _phb(self, m, at):
        self.push(self.db)

    def _phk(self, m, at):
        self.push(self.pb)

    def _phd(self, m, at):
        self.push(self.d, 2)

    def _pea(self, m, at):
        self.push(at & 0xFFFF, 2)

    def _per(self, m, at):
        self.push(at, 2)

    def _pei(self, m, at):
        self.push(self._word(at), 2)

    def _pla(self, m, at):
        self._set_a(self.pull(1 if self.p & M else 2))

    def _plx(self, m, at):
        self._set_x(self.pull(1 if self.p & X else 2))

    def _ply(self, m, at):
        self._set_y(self.pull(1 if self.p & X else 2))

    def _plp(self, m, at):
        self._set_p(self.pull())

    def _plb(self, m, at):
        self.db = self.pull()
        self._flags(self.db, 1)

    def _pld(self, m, at):
        self.d = self.pull(2)
        self._flags(self.d, 0)

    def _clc(self, m, at):
        self.p &= ~C

    def _sec(self, m, at):
        self.p |= C

    def _cli(self, m, at):
        self.p &= ~I

    def _sei(self, m, at):
        self.p |= I

    def _cld(self, m, at):
        self.p &= ~D

    def _clv(self, m, at):
        self.p &= ~V

    def _nop(self, m, at):
        pass

    def _rep(self, m, at):
        self._set_p(self.p & ~self.read(at))

    def _sep(self, m, at):
        self._set_p(self.p | self.read(at))

    def _xce(self, m, at):
        carry = self.p & C
        self._carry(self.e)
        self.e = bool(carry)
        self._set_p(self.p)

    def _mvn(self, m, at):
        self._move(at, 1)

    def _mvp(self, m, at):
        self._move(at, -1)

    def _move(self, banks, step):
        self.db = banks & 0xFF
        source, width = banks >> 8, 0xFF if self.p & X else 0xFFFF
        while True:
            self.write(self.db << 16 | self.y, self.read(source << 16 | self.x))
            self.x, self.y = self.x + step & width, self.y + step & width
            self.a = self.a - 1 & 0xFFFF
            if self.a == 0xFFFF:
                return

    def _stop(self, m, at):
        raise SimulationError(f"stopped at {self.where()}")

    _brk = _cop = _wdm = _wai = _stp = _sed = _stop
