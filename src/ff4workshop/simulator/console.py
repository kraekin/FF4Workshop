"""The console around the processor: memory, copying, and the memory for pictures.

It knows nothing about sound. It keeps what the game writes to the picture hardware, so that
services/animations/screen.py can work out what is on the screen.
"""

from ff4workshop.errors import SimulationError

WORK_RAM = 0x7E0000
_COPIED = (0x2104, 0x2118, 0x2119, 0x2122, 0x2180)
"""The places that a copy (DMA) can write to. Anything else is ignored."""


def signed(value: int, bits: int) -> int:
    return value - (1 << bits) if value >> (bits - 1) else value


class Console:
    NMI_EVERY = 12000
    """Instructions between two screens."""

    def __init__(self, rom: bytes) -> None:
        self.rom = rom
        self.ram = bytearray(0x20000)
        self.sram = bytearray(0x2000)
        self.io = bytearray(0x10000)
        self.vram = bytearray(0x10000)
        self.colours = bytearray(0x200)
        self.sprites = bytearray(0x220)
        """The memory for pictures, colours and sprites. Only that for pictures can be read."""
        self.fixed_colour = [0, 0, 0]
        """Red, green and blue that the hardware adds to the picture or takes away."""
        self.changed_video: set[int] = set()
        """Which blocks of 2 KB of the memory for pictures were written to."""
        self.count = 0
        self.tap_a = False
        """Press and release the A button all the time."""
        self._video_ahead = bytes(2)
        """Reading from the memory for pictures gives what was there one step before."""
        self._colour_at = self._sprite_at = self._wram = self._blank = self._m7a_high = 0
        self._beam = 0

    def where(self) -> str:
        return ""

    def read(self, address: int) -> int:
        if address < 0x2000:
            return self.ram[address]
        bank, low = address >> 16, address & 0xFFFF
        if bank == 0x7E or bank == 0x7F:
            return self.ram[address - WORK_RAM]
        if low >= 0x8000:
            return self.rom[((bank & 0x7F) << 15 | low & 0x7FFF) % len(self.rom)]
        if bank in (0x70, 0xF0):
            return self.sram[low & 0x1FFF]
        if bank & 0x40:
            raise SimulationError(f"read ${address:06X} at {self.where()}")
        if low < 0x2000:
            return self.ram[low]
        return self._read_io(low)

    def _read_io(self, low: int) -> int:
        if low == 0x4212:
            self._blank ^= 0xC0
            return self._blank
        if low == 0x4218 and self.tap_a:
            return 0x80 if self.count // (self.NMI_EVERY * 4) % 2 else 0
        if low == 0x4210:
            return 0xC2
        if 0x2134 <= low <= 0x2136:
            first = signed(self.io[0x211B] | self._m7a_high << 8, 16)
            return first * signed(self.io[0x211C], 8) >> 8 * (low - 0x2134) & 0xFF
        if low == 0x213D:
            # Always the line 240, just below the picture, in two reads.
            self._beam ^= 0xF0
            return self._beam
        if low in (0x2139, 0x213A):
            return self._read_video(low - 0x2139)
        return self.io[low]

    def write(self, address: int, value: int) -> None:
        if address < 0x2000:
            self.ram[address] = value
            return
        bank, low = address >> 16, address & 0xFFFF
        if bank == 0x7E or bank == 0x7F:
            self.ram[address - WORK_RAM] = value
        elif low >= 0x8000:
            raise SimulationError(f"write to ROM ${address:06X} at {self.where()}")
        elif bank in (0x70, 0xF0):
            self.sram[low & 0x1FFF] = value
        elif bank & 0x40:
            raise SimulationError(f"write ${address:06X} at {self.where()}")
        elif low < 0x2000:
            self.ram[low] = value
        else:
            self._write_io(low, value)

    def _word(self, address: int) -> int:
        if address < 0x1FFF:
            return self.ram[address] | self.ram[address + 1] << 8
        return self.read(address) | self.read(address + 1 & 0xFFFFFF) << 8

    def _long(self, address: int) -> int:
        return self._word(address) | self.read(address + 2 & 0xFFFFFF) << 16

    # Hardware

    def _write_io(self, low: int, value: int) -> None:
        if low == 0x211B:
            self.io[low], self._m7a_high = self._m7a_high, value
            return
        self.io[low] = value
        if low in (0x2118, 0x2119):
            self._write_video(low - 0x2118, value)
        elif low in (0x2116, 0x2117):
            self._video_ahead = self._video_word()
        elif low in (0x2102, 0x2103):
            self._sprite_at = (self.io[0x2102] | (self.io[0x2103] & 1) << 8) * 2
        elif low == 0x2104:
            self.sprites[self._sprite_at % 0x220] = value
            self._sprite_at += 1
        elif low == 0x2121:
            self._colour_at = value * 2
        elif low == 0x2122:
            self.colours[self._colour_at] = value
            self._colour_at = (self._colour_at + 1) % 0x200
        elif low == 0x2132:
            for part in range(3):
                if value >> (5 + part) & 1:
                    self.fixed_colour[part] = value & 0x1F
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
                    self._copy(0x4300 + channel * 16)

    def _set_result(self, low: int, value: int) -> None:
        self.io[low], self.io[low + 1] = value & 0xFF, value >> 8 & 0xFF

    def _video_word(self) -> bytes:
        place = (self.io[0x2116] | self.io[0x2117] << 8) * 2 % 0x10000
        return bytes(self.vram[place : place + 2])

    def _read_video(self, half: int) -> int:
        value = self._video_ahead[half]
        if self.io[0x2115] >> 7 == half:
            self._video_ahead = self._video_word()
            self._next_video()
        return value

    def _next_video(self) -> None:
        at = self.io[0x2116] | self.io[0x2117] << 8
        at += (1, 32, 128, 128)[self.io[0x2115] & 3]
        self.io[0x2116], self.io[0x2117] = at & 0xFF, at >> 8 & 0xFF

    def _write_video(self, half: int, value: int) -> None:
        at = self.io[0x2116] | self.io[0x2117] << 8
        place = (at * 2 + half) % 0x10000
        self.vram[place] = value
        self.changed_video.add(place >> 11)
        if self.io[0x2115] >> 7 == half:
            self._next_video()

    def _copy(self, at: int) -> None:
        """Copy a run of bytes to the picture hardware or to work RAM (DMA)."""
        io = self.io
        target, mode = 0x2100 + io[at + 1], io[at] & 7
        if target not in _COPIED:
            return
        bank, source = io[at + 4] << 16, io[at + 2] | io[at + 3] << 8
        size = (io[at + 5] | io[at + 6] << 8) or 0x10000
        still = io[at] & 8
        data = None if still else self._run_of_bytes(bank, source, size)
        if data is None or not self._copy_at_once(target, mode, data):
            for i in range(size):
                value = self.read(bank | (source if still else source + i & 0xFFFF))
                self._write_io(target + (i & 1 if mode == 1 else 0), value)
        # The next transfer goes on from here if the game does not set a new place.
        if not still:
            io[at + 2 : at + 4] = (source + size & 0xFFFF).to_bytes(2, "little")
        io[at + 5 : at + 7] = bytes(2)

    def _run_of_bytes(self, bank: int, source: int, size: int) -> bytes | None:
        """What a copy reads, if all of it is in RAM or in the ROM."""
        if source + size > 0x10000:
            return None
        if bank in (0x7E0000, 0x7F0000):
            memory, start = self.ram, bank - WORK_RAM + source
        elif source >= 0x8000 and bank & 0x7F0000 < 0x7E0000:
            memory, start = self.rom, (bank >> 1 & 0x3F8000 | source & 0x7FFF) % len(self.rom)
        elif source + size <= 0x2000 and not bank & 0x400000:
            memory, start = self.ram, source
        else:
            return None
        data = bytes(memory[start : start + size])
        return data if len(data) == size else None

    def _copy_at_once(self, target: int, mode: int, data: bytes) -> bool:
        """The usual ways to load pictures, colours and sprites. False if this is not one."""
        size = len(data)
        if target == 0x2118 and mode == 1:
            return self._copy_pictures(data)
        if mode == 1:
            return False
        if target == 0x2122 and self._colour_at + size <= len(self.colours):
            self.colours[self._colour_at : self._colour_at + size] = data
            self._colour_at = (self._colour_at + size) % len(self.colours)
        elif target == 0x2104 and self._sprite_at + size <= len(self.sprites):
            self.sprites[self._sprite_at : self._sprite_at + size] = data
            self._sprite_at += size
        else:
            return False
        self.io[target] = data[-1]
        return True

    def _copy_pictures(self, data: bytes) -> bool:
        io, size = self.io, len(data)
        at = io[0x2116] | io[0x2117] << 8
        to = at * 2 % 0x10000
        if io[0x2115] != 0x80 or size & 1 or to + size > 0x10000:
            return False
        self.vram[to : to + size] = data
        self.changed_video.update(range(to >> 11, (to + size - 1 >> 11) + 1))
        end = at + size // 2
        io[0x2116], io[0x2117] = end & 0xFF, end >> 8 & 0xFF
        io[0x2118], io[0x2119] = data[-2:]
        return True
