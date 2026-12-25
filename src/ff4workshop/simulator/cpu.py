"""A small 65816 simulator that runs the game's own code.

It keeps memory, multiplies and divides, copies data to the picture hardware, and sends the
screen interrupts the game waits for. The tests check with it that patched code runs, and the
animation window plays battle animations with it.
"""

from collections.abc import Callable

from ff4workshop.errors import SimulationError
from ff4workshop.simulator.console import Console, signed
from ff4workshop.simulator.instructions import D, I, Instructions, M, X
from ff4workshop.simulator.opcodes import OPCODES

Stopped = SimulationError

FIRST_LINE, LINES = 225, 262
"""The line of the picture where a screen is finished, and how many there are."""

SIZES = {
    "-": 0, "acc": 0, "imm8": 1, "rel": 1, "rell": 2, "abs": 2, "absx": 2, "absy": 2,
    "long": 3, "longx": 3, "ind": 2, "indl": 2, "indx": 2, "move": 2,
}  # fmt: skip
"""Bytes after the opcode. All other modes have one."""

_PLACES: dict[str, Callable[["Cpu", int], int]] = {
    "abs": lambda c, o: c.db << 16 | o,
    "absx": lambda c, o: (c.db << 16 | o) + c.x & 0xFFFFFF,
    "absy": lambda c, o: (c.db << 16 | o) + c.y & 0xFFFFFF,
    "longx": lambda c, o: o + c.x & 0xFFFFFF,
    "indx": lambda c, o: c.pb << 16 | o + c.x & 0xFFFF,
    "dp": lambda c, o: c.d + o & 0xFFFF,
    "dpx": lambda c, o: c.d + o + c.x & 0xFFFF,
    "dpy": lambda c, o: c.d + o + c.y & 0xFFFF,
    "di": lambda c, o: c.db << 16 | c._word(c.d + o & 0xFFFF),
    "dxi": lambda c, o: c.db << 16 | c._word(c.d + o + c.x & 0xFFFF),
    "diy": lambda c, o: (c.db << 16 | c._word(c.d + o & 0xFFFF)) + c.y & 0xFFFFFF,
    "dil": lambda c, o: c._long(c.d + o & 0xFFFF),
    "dily": lambda c, o: c._long(c.d + o & 0xFFFF) + c.y & 0xFFFFFF,
    "sr": lambda c, o: c.s + o & 0xFFFF,
    "sriy": lambda c, o: (c.db << 16 | c._word(c.s + o & 0xFFFF)) + c.y & 0xFFFFFF,
}
"""How to find the address an instruction works on, if it is not always the same."""


class Cpu(Instructions, Console):
    def __init__(self, rom: bytes) -> None:
        super().__init__(rom)
        self.a = self.x = self.y = self.d = self.db = 0
        self.s = 0x1FF
        self.p = M | X | I
        self.e = True
        self.pb, self.pc = 0, self._word(0xFFFC)
        self.hooks: dict[int, Callable[[Cpu], None]] = {}
        self._since_nmi = 0
        self._line_done = False
        self._known: dict[int, tuple] = {}

    def where(self) -> str:
        return f"${self.pb:02X}:{self.pc:04X}"

    def change_rom(self, rom: bytes) -> None:
        """Carry on with another ROM."""
        self.rom = rom
        self._known.clear()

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

    def go(self, places: frozenset[int], most: int) -> bool:
        """Run to one of some places. False if it is not there after so many instructions."""
        end = self.count + most
        while True:
            if hook := self.hooks.get(self.pb << 16 | self.pc):
                hook(self)
            if self.pb << 16 | self.pc in places:
                return True
            if self.count >= end:
                return False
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
        known = self._known.get(self.pb << 24 | self.pc << 8 | self.p & (M | X))
        if known is None:
            known = self._decode()
        work, mode, place, operand, self.pc = known
        work(self, mode, operand if place is None else place(self, operand))

    def finish_screen(self) -> None:
        """Skip the time until the next screen, for code that only waits for it."""
        self._since_nmi = self.NMI_EVERY

    def _decode(self) -> tuple:
        """Read an instruction. Those in the ROM never change, so they are remembered."""
        base, pc, flags = self.pb << 16, self.pc, self.p & (M | X)
        name, mode = OPCODES[self.read(base | pc)]
        at = base | pc + 1 & 0xFFFF
        if mode in ("immm", "immx"):
            size = 1 if flags & (M if mode == "immm" else X) else 2
        else:
            size = SIZES.get(mode, 1)
        after = pc + 1 + size & 0xFFFF
        if mode.startswith("imm"):
            operand = at
        else:
            operand = sum(self.read(base | at + i & 0xFFFF) << 8 * i for i in range(size))
        if mode in ("rel", "rell"):
            operand = after + signed(operand, 8 * size) & 0xFFFF
        found = getattr(Cpu, "_" + name), mode, _PLACES.get(mode), operand, after
        if pc >= 0x8000 and base < 0x7E0000:
            self._known[base << 8 | pc << 8 | flags] = found
        return found

    def _check_line(self) -> None:
        """Send the interrupt the game asks for when the picture reaches a line."""
        line = (FIRST_LINE + self._since_nmi * LINES // self.NMI_EVERY) % LINES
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
