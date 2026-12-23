"""A simulator of the processor in the SNES's sound chip, to run the game's own sound program."""

from collections import deque
from collections.abc import Iterable

N, V, P, H, Z, C = 0x80, 0x40, 0x20, 0x08, 0x02, 0x01
Ports = tuple[int, int, int, int]


class Spc700:
    def __init__(self, memory: bytes, start: int) -> None:
        self.ram = bytearray(memory)
        self.dsp = bytearray(128)
        self.a = self.x = self.y = self.psw = 0
        self.sp, self.pc = 0xEF, start
        self.ports: Ports = (0, 0, 0, 0)
        self.answers = [0, 0, 0, 0]
        self.waiting: deque[Ports] = deque()

    def send(self, messages: Iterable[Ports]) -> None:
        """Values that the game shows one after another, each after an answer."""
        self.waiting.extend(messages)
        self.ports = self.waiting.popleft()

    # Memory

    def read(self, at: int) -> int:
        at &= 0xFFFF
        if 0xF0 <= at < 0x100:
            if at == 0xF3:
                return self.dsp[self.ram[0xF2] & 0x7F]
            if 0xF4 <= at < 0xF8:
                return self.ports[at - 0xF4]
            if at >= 0xFD:
                return 1  # The timer has always just run out.
        return self.ram[at]

    def write(self, at: int, value: int) -> None:
        at &= 0xFFFF
        if at == 0xF3:
            self.dsp[self.ram[0xF2] & 0x7F] = value & 0xFF
        elif 0xF4 <= at < 0xF8:
            self.answers[at - 0xF4] = value & 0xFF
            if at == 0xF4 and self.waiting:
                self.ports = self.waiting.popleft()
        else:
            self.ram[at] = value & 0xFF

    def _next(self) -> int:
        value = self.ram[self.pc]
        self.pc = self.pc + 1 & 0xFFFF
        return value

    def _next2(self) -> int:
        return self._next() | self._next() << 8

    def _dp(self, at: int) -> int:
        return at & 0xFF | (0x100 if self.psw & P else 0)

    def _word(self, at: int) -> int:
        return self.read(self._dp(at)) | self.read(self._dp(at + 1)) << 8

    def push(self, value: int) -> None:
        self.ram[0x100 | self.sp] = value & 0xFF
        self.sp = self.sp - 1 & 0xFF

    def pop(self) -> int:
        self.sp = self.sp + 1 & 0xFF
        return self.ram[0x100 | self.sp]

    # Flags

    def _set(self, flag: int, on: object) -> None:
        self.psw = self.psw | flag if on else self.psw & ~flag

    def _nz(self, value: int) -> int:
        self._set(N, value & 0x80)
        self._set(Z, not value & 0xFF)
        return value & 0xFF

    def _nz16(self, value: int) -> int:
        self._set(N, value & 0x8000)
        self._set(Z, not value & 0xFFFF)
        return value & 0xFFFF

    # Addresses of the operand, for the low 5 bits of many instructions

    def _address(self, mode: int) -> int:
        if mode == 0x04:
            return self._dp(self._next())
        if mode == 0x05:
            return self._next2()
        if mode == 0x06:
            return self._dp(self.x)
        if mode == 0x07:
            return self._word(self._next() + self.x)
        if mode == 0x14:
            return self._dp(self._next() + self.x)
        if mode == 0x15:
            return self._next2() + self.x
        if mode == 0x16:
            return self._next2() + self.y
        if mode == 0x17:
            return self._word(self._next()) + self.y
        raise NotImplementedError(f"mode {mode:02X}")

    def _alu(self, kind: int, a: int, b: int) -> int:
        """OR, AND, EOR, CMP, ADC and SBC. The result of CMP is not kept."""
        if kind == 0:
            return self._nz(a | b)
        if kind == 1:
            return self._nz(a & b)
        if kind == 2:
            return self._nz(a ^ b)
        if kind == 3:
            self._set(C, a >= b)
            self._nz(a - b)
            return a
        if kind == 5:
            b ^= 0xFF
        total = a + b + (self.psw & C)
        self._set(C, total > 0xFF)
        self._set(H, (a ^ b ^ total) & 0x10)
        self._set(V, ~(a ^ b) & (a ^ total) & 0x80)
        return self._nz(total)

    def _shift(self, kind: int, value: int) -> int:
        """ASL, ROL, LSR and ROR."""
        carry = self.psw & C
        if kind < 2:
            self._set(C, value & 0x80)
            return self._nz(value << 1 & 0xFF | (carry if kind == 1 else 0))
        self._set(C, value & 1)
        return self._nz(value >> 1 | (carry << 7 if kind == 3 else 0))

    def _branch(self, on: object) -> None:
        offset = self._next()
        if on:
            self.pc = self.pc + offset - (offset & 0x80) * 2 & 0xFFFF

    # Running

    def run_to(self, place: int, most: int = 2_000_000) -> None:
        """Run at least one instruction, and stop before the one at the place."""
        for _ in range(most):
            self.step()
            if self.pc == place:
                return
        raise RuntimeError(f"Did not get to {place:04X}, but to {self.pc:04X}")

    def step(self) -> None:
        code = self._next()
        low, high = code & 0x1F, code >> 5
        if code in _BRANCHES:
            flag, wanted = _BRANCHES[code]
            self._branch(flag == 0 or bool(self.psw & flag) == wanted)
        elif code & 0x0F == 0x02:  # SET1, CLR1
            at = self._dp(self._next())
            bit = 1 << (code >> 5)
            value = self.read(at)
            self.write(at, value & ~bit if code & 0x10 else value | bit)
        elif code & 0x0F == 0x03:  # BBS, BBC
            value = self.read(self._dp(self._next())) >> (code >> 5) & 1
            self._branch(value != code >> 4 & 1)
        elif high < 6 and low in _MODES:
            self.a = self._alu(high, self.a, self.read(self._address(low)))
        elif high < 6 and low == 0x08:
            self.a = self._alu(high, self.a, self._next())
        elif high < 6 and low in (0x09, 0x18, 0x19):
            if low == 0x19:
                value, at = self.read(self._dp(self.y)), self._dp(self.x)
            elif low == 0x18:
                value, at = self._next(), self._dp(self._next())
            else:
                value, at = self.read(self._dp(self._next())), self._dp(self._next())
            result = self._alu(high, self.read(at), value)
            if high != 3:
                self.write(at, result)
        elif high < 4 and low in (0x0B, 0x0C, 0x1B, 0x1C):
            if low == 0x1C:
                self.a = self._shift(high, self.a)
                return
            at = self._dp(self._next() + (self.x if low == 0x1B else 0))
            if low == 0x0C:
                self.pc -= 1
                at = self._next2()
            self.write(at, self._shift(high, self.read(at)))
        elif high == 7 and low in _MODES:
            self.a = self._nz(self.read(self._address(low)))
        elif high == 6 and low in _MODES:
            self.write(self._address(low), self.a)
        else:
            self._other(code)

    def _other(self, code: int) -> None:
        a, x, y = self.a, self.x, self.y
        ya = y << 8 | a
        if code == 0xE8:
            self.a = self._nz(self._next())
        elif code == 0xCD:
            self.x = self._nz(self._next())
        elif code == 0x8D:
            self.y = self._nz(self._next())
        elif code in (0x5D, 0x7D, 0xDD, 0xFD):
            value = self._nz({0x5D: a, 0x7D: x, 0xDD: y, 0xFD: a}[code])
            if code == 0x5D:
                self.x = value
            elif code == 0xFD:
                self.y = value
            else:
                self.a = value
        elif code == 0xBD:
            self.sp = x
        elif code == 0xAF:
            self.write(self._dp(x), a)
            self.x = x + 1 & 0xFF
        elif code in (0xF8, 0xE9):
            self.x = self._nz(self.read(self._dp(self._next()) if code == 0xF8 else self._next2()))
        elif code in (0xEB, 0xFB, 0xEC):
            at = self._next2() if code == 0xEC else self._dp(self._next() + x * (code == 0xFB))
            self.y = self._nz(self.read(at))
        elif code == 0xD8:
            self.write(self._dp(self._next()), x)
        elif code in (0xCB, 0xDB):
            self.write(self._dp(self._next() + x * (code == 0xDB)), y)
        elif code == 0xD6 or code == 0xD7:
            self.write(self._address(code & 0x1F), a)
        elif code == 0x8F:
            value = self._next()
            self.write(self._dp(self._next()), value)
        elif code == 0xFA:
            value = self.read(self._dp(self._next()))
            self.write(self._dp(self._next()), value)
        elif code in (0x1D, 0x3D):
            self.x = self._nz(x + (1 if code == 0x3D else -1))
        elif code in (0xDC, 0xFC):
            self.y = self._nz(y + (1 if code == 0xFC else -1))
        elif code in (0x9C, 0xBC):
            self.a = self._nz(a + (1 if code == 0xBC else -1))
        elif code in (0x8B, 0xAB, 0x9B, 0xBB):
            at = self._dp(self._next() + (x if code & 0x10 else 0))
            self.write(at, self._nz(self.read(at) + (1 if code & 0x20 else -1)))
        elif code in (0x1A, 0x3A):
            at = self._next()
            value = self._nz16(self._word(at) + (1 if code == 0x3A else -1))
            self.write(self._dp(at), value)
            self.write(self._dp(at + 1), value >> 8)
        elif code in (0xBA, 0x7A, 0x9A, 0x5A):
            self._words(code, ya, self._word(self._next()))
        elif code == 0xDA:
            at = self._next()
            self.write(self._dp(at), a)
            self.write(self._dp(at + 1), y)
        elif code in (0xC8, 0x3E, 0xAD, 0x7E):
            value = self._next() if code in (0xC8, 0xAD) else self.read(self._dp(self._next()))
            self._alu(3, x if code in (0xC8, 0x3E) else y, value)
        elif code == 0xCF:
            value = y * a
            self.a, self.y = value & 0xFF, self._nz(value >> 8)
        elif code == 0x9E:
            # Right for results below 512, which is all that the program needs.
            value, rest = divmod(ya, x)
            assert value < 0x200
            self._set(V, value > 0xFF)
            self.a, self.y = self._nz(value), rest
        elif code == 0x9F:
            self.a = self._nz(a >> 4 | a << 4 & 0xF0)
        elif code in (0x60, 0x80):
            self._set(C, code == 0x80)
        elif code in (0x20, 0x40):
            self._set(P, code == 0x40)
        elif code in (0xC0, 0xA0, 0x00):
            pass
        elif code in (0x2D, 0x4D, 0x6D, 0x0D):
            self.push({0x2D: a, 0x4D: x, 0x6D: y, 0x0D: self.psw}[code])
        elif code == 0xAE:
            self.a = self.pop()
        elif code == 0xCE:
            self.x = self.pop()
        elif code == 0xEE:
            self.y = self.pop()
        elif code == 0x8E:
            self.psw = self.pop()
        elif code == 0x3F:
            target = self._next2()
            self.push(self.pc >> 8)
            self.push(self.pc)
            self.pc = target
        elif code == 0x6F:
            self.pc = self.pop() | self.pop() << 8
        elif code == 0x5F:
            self.pc = self._next2()
        elif code == 0x1F:
            at = self._next2() + x
            self.pc = self.read(at) | self.read(at + 1) << 8
        elif code in (0x2E, 0xDE):
            value = self.read(self._dp(self._next() + x * (code == 0xDE)))
            self._branch(a != value)
        elif code == 0x6E:
            at = self._dp(self._next())
            self.write(at, self.read(at) - 1)
            self._branch(self.read(at))
        elif code == 0xFE:
            self.y = y - 1 & 0xFF
            self._branch(self.y)
        elif code in (0x0E, 0x4E):
            at = self._next2()
            value = self.read(at)
            self._nz(a - value)
            self.write(at, value & ~a if code == 0x4E else value | a)
        elif code == 0x69:
            value = self.read(self._dp(self._next()))
            self._alu(3, self.read(self._dp(self._next())), value)
        else:
            raise NotImplementedError(f"{code:02X} at {self.pc - 1:04X}")

    def _words(self, code: int, ya: int, value: int) -> None:
        if code == 0xBA:
            ya = self._nz16(value)
        elif code == 0x5A:
            self._set(C, ya >= value)
            self._nz16(ya - value)
        else:
            total = ya + value if code == 0x7A else ya + (value ^ 0xFFFF) + 1
            self._set(C, total > 0xFFFF)
            ya = self._nz16(total)
        self.a, self.y = ya & 0xFF, ya >> 8


_MODES = {0x04, 0x05, 0x06, 0x07, 0x14, 0x15, 0x16, 0x17}
_BRANCHES = {
    0x2F: (0, True), 0xF0: (Z, True), 0xD0: (Z, False), 0xB0: (C, True), 0x90: (C, False),
    0x30: (N, True), 0x10: (N, False), 0x70: (V, True), 0x50: (V, False),
}  # fmt: skip
