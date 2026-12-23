"""A small 65816 simulator, for checking that patched game code runs.

It draws nothing and knows nothing about sound. It runs code, keeps memory, multiplies and
divides, copies DMA to work RAM and to the memory for pictures and colours, and sends the
screen interrupts the game waits for.
"""

from collections.abc import Callable

N, V, M, X, D, I, Z, C = 0x80, 0x40, 0x20, 0x10, 0x08, 0x04, 0x02, 0x01

# One entry per opcode: instruction and addressing mode.
_TABLE = """
brk imm8|ora dxi|cop imm8|ora sr|tsb dp|ora dp|asl dp|ora dil|php -|ora immm|asl acc|phd -|tsb abs|ora abs|asl abs|ora long
bpl rel|ora diy|ora di|ora sriy|trb dp|ora dpx|asl dpx|ora dily|clc -|ora absy|inc acc|tcs -|trb abs|ora absx|asl absx|ora longx
jsr abs|and dxi|jsl long|and sr|bit dp|and dp|rol dp|and dil|plp -|and immm|rol acc|pld -|bit abs|and abs|rol abs|and long
bmi rel|and diy|and di|and sriy|bit dpx|and dpx|rol dpx|and dily|sec -|and absy|dec acc|tsc -|bit absx|and absx|rol absx|and longx
rti -|eor dxi|wdm imm8|eor sr|mvp move|eor dp|lsr dp|eor dil|pha -|eor immm|lsr acc|phk -|jmp abs|eor abs|lsr abs|eor long
bvc rel|eor diy|eor di|eor sriy|mvn move|eor dpx|lsr dpx|eor dily|cli -|eor absy|phy -|tcd -|jml long|eor absx|lsr absx|eor longx
rts -|adc dxi|per rell|adc sr|stz dp|adc dp|ror dp|adc dil|pla -|adc immm|ror acc|rtl -|jmp ind|adc abs|ror abs|adc long
bvs rel|adc diy|adc di|adc sriy|stz dpx|adc dpx|ror dpx|adc dily|sei -|adc absy|ply -|tdc -|jmp indx|adc absx|ror absx|adc longx
bra rel|sta dxi|brl rell|sta sr|sty dp|sta dp|stx dp|sta dil|dey -|bit immm|txa -|phb -|sty abs|sta abs|stx abs|sta long
bcc rel|sta diy|sta di|sta sriy|sty dpx|sta dpx|stx dpy|sta dily|tya -|sta absy|txs -|txy -|stz abs|sta absx|stz absx|sta longx
ldy immx|lda dxi|ldx immx|lda sr|ldy dp|lda dp|ldx dp|lda dil|tay -|lda immm|tax -|plb -|ldy abs|lda abs|ldx abs|lda long
bcs rel|lda diy|lda di|lda sriy|ldy dpx|lda dpx|ldx dpy|lda dily|clv -|lda absy|tsx -|tyx -|ldy absx|lda absx|ldx absy|lda longx
cpy immx|cmp dxi|rep imm8|cmp sr|cpy dp|cmp dp|dec dp|cmp dil|iny -|cmp immm|dex -|wai -|cpy abs|cmp abs|dec abs|cmp long
bne rel|cmp diy|cmp di|cmp sriy|pei dp|cmp dpx|dec dpx|cmp dily|cld -|cmp absy|phx -|stp -|jml indl|cmp absx|dec absx|cmp longx
cpx immx|sbc dxi|sep imm8|sbc sr|cpx dp|sbc dp|inc dp|sbc dil|inx -|sbc immm|nop -|xba -|cpx abs|sbc abs|inc abs|sbc long
beq rel|sbc diy|sbc di|sbc sriy|pea abs|sbc dpx|inc dpx|sbc dily|sed -|sbc absy|plx -|xce -|jsr indx|sbc absx|inc absx|sbc longx
"""
OPCODES = [tuple(cell.split()) for row in _TABLE.split("\n") if row for cell in row.split("|")]


class Stopped(Exception):
    """The simulated code did something the simulator does not support."""


class Cpu:
    NMI_EVERY = 12000

    def __init__(self, rom: bytes) -> None:
        self.rom = rom
        self.ram = bytearray(0x20000)
        self.sram = bytearray(0x2000)
        self.io = bytearray(0x10000)
        self.a = self.x = self.y = self.d = self.db = 0
        self.s = 0x1FF
        self.p = M | X | I
        self.e = True
        self.pb, self.pc = 0, self._word(0xFFFC)
        self.count = 0
        self.hooks: dict[int, Callable[[Cpu], None]] = {}
        self._since_nmi = 0
        self._wram = 0
        self._blank = 0
        self._line_done = False
        self.vram = bytearray(0x10000)
        self.colours = bytearray(0x200)
        """The memory for pictures and for colours. Only writing to them works."""
        self._colour_at = 0

    # Memory

    def read(self, address: int) -> int:
        bank, low = address >> 16, address & 0xFFFF
        if bank in (0x7E, 0x7F):
            return self.ram[address - 0x7E0000]
        if low >= 0x8000:
            return self.rom[(((bank & 0x7F) << 15) | (low & 0x7FFF)) % len(self.rom)]
        if bank in (0x70, 0xF0):
            return self.sram[low & 0x1FFF]
        if bank & 0x40:
            raise Stopped(f"read ${address:06X} at {self.where()}")
        if low < 0x2000:
            return self.ram[low]
        if low == 0x4212:
            self._blank ^= 0xC0
            return self._blank
        if low == 0x4218 and self.tap_a:
            return 0x80 if self.count // (self.NMI_EVERY * 4) % 2 else 0
        if low == 0x4210:
            return 0xC2
        if low in (0x2134, 0x2135, 0x2136):
            product = _signed(self.io[0x211B] | self._m7a_high << 8, 16) * _signed(
                self.io[0x211C], 8
            )
            return product >> 8 * (low - 0x2134) & 0xFF
        return self.io[low]

    _m7a_high = 0
    tap_a = False
    """Press and release the A button all the time."""

    def write(self, address: int, value: int) -> None:
        bank, low = address >> 16, address & 0xFFFF
        if bank in (0x7E, 0x7F):
            self.ram[address - 0x7E0000] = value
        elif low >= 0x8000:
            raise Stopped(f"write to ROM ${address:06X} at {self.where()}")
        elif bank in (0x70, 0xF0):
            self.sram[low & 0x1FFF] = value
        elif bank & 0x40:
            raise Stopped(f"write ${address:06X} at {self.where()}")
        elif low < 0x2000:
            self.ram[low] = value
        else:
            self._write_io(low, value)

    def _write_io(self, low: int, value: int) -> None:
        if low == 0x211B:
            self.io[low], self._m7a_high = self._m7a_high, value
            return
        self.io[low] = value
        if low in (0x2118, 0x2119):
            self._write_video(low - 0x2118, value)
        elif low == 0x2121:
            self._colour_at = value * 2
        elif low == 0x2122:
            self.colours[self._colour_at] = value
            self._colour_at = (self._colour_at + 1) % 0x200
        elif low == 0x2180:
            self.ram[self._wram & 0x1FFFF] = value
            self._wram += 1
        elif 0x2181 <= low <= 0x2183:
            self._wram = self.io[0x2181] | self.io[0x2182] << 8 | self.io[0x2183] << 16
        elif low == 0x4203:
            self._set_result(0x4216, self.io[0x4202] * value)
        elif low == 0x4206:
            number = self.io[0x4204] | self.io[0x4205] << 8
            self._set_result(0x4214, number // value if value else 0xFFFF)
            self._set_result(0x4216, number % value if value else number)
        elif low == 0x420B:
            for channel in range(8):
                if value >> channel & 1:
                    self._dma(0x4300 + channel * 16)

    def _set_result(self, low: int, value: int) -> None:
        self.io[low], self.io[low + 1] = value & 0xFF, value >> 8 & 0xFF

    def _write_video(self, half: int, value: int) -> None:
        at = self.io[0x2116] | self.io[0x2117] << 8
        self.vram[(at * 2 + half) % 0x10000] = value
        if self.io[0x2115] >> 7 == half:
            at += (1, 32, 128, 128)[self.io[0x2115] & 3]
            self.io[0x2116], self.io[0x2117] = at & 0xFF, at >> 8 & 0xFF

    def _dma(self, at: int) -> None:
        target, mode = 0x2100 + self.io[at + 1], self.io[at] & 7
        if target not in (0x2118, 0x2119, 0x2122, 0x2180):
            return
        source = self.io[at + 2] | self.io[at + 3] << 8
        size = (self.io[at + 5] | self.io[at + 6] << 8) or 0x10000
        for i in range(size):
            step = 0 if self.io[at] & 8 else i
            value = self.read(self.io[at + 4] << 16 | (source + step) & 0xFFFF)
            self._write_io(target + (i & 1 if mode == 1 else 0), value)
        # The next transfer goes on from here if the game does not set a new place.
        if not self.io[at] & 8:
            self.io[at + 2 : at + 4] = (source + size & 0xFFFF).to_bytes(2, "little")
        self.io[at + 5 : at + 7] = bytes(2)

    def _word(self, address: int) -> int:
        return self.read(address) | self.read(address + 1 & 0xFFFFFF) << 8

    def _long(self, address: int) -> int:
        return self._word(address) | self.read(address + 2 & 0xFFFFFF) << 16

    def where(self) -> str:
        return f"${self.pb:02X}:{self.pc:04X}"

    # Stack

    def push(self, value: int, size: int = 1) -> None:
        for shift in range(size - 1, -1, -1):
            self.ram[self.s] = value >> 8 * shift & 0xFF
            self.s = self.s - 1 & 0xFFFF

    def pull(self, size: int = 1) -> int:
        value = 0
        for shift in range(size):
            self.s = self.s + 1 & 0xFFFF
            value |= self.ram[self.s] << 8 * shift
        return value

    # Running

    def run(self, until: int | Callable[["Cpu"], bool], limit: int = 5_000_000) -> None:
        """Run until the code reaches an address, or a condition is true."""
        stop = until if callable(until) else lambda cpu: cpu.pb << 16 | cpu.pc == until
        end = self.count + limit
        while True:
            if self.hooks and (hook := self.hooks.get(self.pb << 16 | self.pc)):
                hook(self)
            if stop(self):
                return
            if self.count >= end:
                raise Stopped(f"did not get there, now at {self.where()}")
            self.step()

    def call(self, address: int, far: bool = False) -> None:
        """Run one routine and come back."""
        back = 0x7FF0
        before = self.s
        if far:
            self.push(self.pb)
        self.push(back - 1, 2)
        self.pb, self.pc = address >> 16, address & 0xFFFF
        self.run(lambda cpu: cpu.pc == back and cpu.s == before)

    def step(self) -> None:
        self.count += 1
        self._since_nmi += 1
        if self._since_nmi >= self.NMI_EVERY:
            self._since_nmi = 0
            if self.io[0x4200] & 0x80:
                self._interrupt(0xFFEA)
        elif self.io[0x4200] & 0x30:
            self._check_line()
        base = self.pb << 16
        opcode = self.read(base | self.pc)
        name, mode = OPCODES[opcode]
        self.pc = self.pc + 1 & 0xFFFF
        getattr(self, "_" + name)(mode, self._address(mode))

    def _check_line(self) -> None:
        """Send the interrupt the game asks for when the picture reaches a line."""
        line = (225 + self._since_nmi * 262 // self.NMI_EVERY) % 262
        wanted = self.io[0x4209] | (self.io[0x420A] & 1) << 8
        if line != wanted:
            self._line_done = False
        elif not self._line_done and not self.p & I:
            self._line_done = True
            self._interrupt(0xFFEE)

    def _interrupt(self, vector: int) -> None:
        self.push(self.pb)
        self.push(self.pc, 2)
        self.push(self.p)
        self.p = (self.p | I) & ~D
        self.pb, self.pc = 0, self._word(vector)

    def _fetch(self, size: int) -> int:
        address = self.pb << 16 | self.pc
        self.pc = self.pc + size & 0xFFFF
        if size == 1:
            return self.read(address)
        return self._word(address) if size == 2 else self._long(address)

    def _address(self, mode: str) -> int:
        """Return the address the instruction uses, or its value for branches."""
        if mode in ("-", "acc"):
            return 0
        if mode in ("immm", "immx", "imm8"):
            at = self.pb << 16 | self.pc
            wide = mode != "imm8" and not self.p & (M if mode == "immm" else X)
            self.pc = self.pc + 1 + wide & 0xFFFF
            return at
        if mode == "rel":
            offset = _signed(self._fetch(1), 8)
            return self.pc + offset & 0xFFFF
        if mode == "rell":
            offset = self._fetch(2)
            return self.pc + offset & 0xFFFF
        if mode in ("abs", "absx", "absy"):
            index = {"abs": 0, "absx": self.x, "absy": self.y}[mode]
            return (self.db << 16 | self._fetch(2)) + index & 0xFFFFFF
        if mode in ("long", "longx"):
            return self._fetch(3) + (self.x if mode == "longx" else 0) & 0xFFFFFF
        if mode in ("ind", "indl"):
            return self._fetch(2)
        if mode == "indx":
            return self.pb << 16 | self._fetch(2) + self.x & 0xFFFF
        if mode == "move":
            return self._fetch(2)
        value = self._fetch(1)
        if mode == "sr":
            return self.s + value & 0xFFFF
        if mode == "sriy":
            pointer = self._word(self.s + value & 0xFFFF)
            return (self.db << 16 | pointer) + self.y & 0xFFFFFF
        index = self.x if mode in ("dpx", "dxi") else self.y if mode == "dpy" else 0
        at = self.d + value + index & 0xFFFF
        if mode in ("dp", "dpx", "dpy"):
            return at
        if mode in ("di", "dxi"):
            return self.db << 16 | self._word(at)
        if mode == "diy":
            return (self.db << 16 | self._word(at)) + self.y & 0xFFFFFF
        return self._long(at) + (self.y if mode == "dily" else 0) & 0xFFFFFF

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
            raise Stopped("decimal mode")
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
        raise Stopped(f"stopped at {self.where()}")

    _brk = _cop = _wdm = _wai = _stp = _sed = _stop


def _signed(value: int, bits: int) -> int:
    return value - (1 << bits) if value >> (bits - 1) else value
