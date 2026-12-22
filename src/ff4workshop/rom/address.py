"""LoROM address conversion.

"Offset" always means a position in the headerless ROM file.
"CPU address" always means a 24-bit SNES address such as $15:8300.
"""

from ff4workshop.errors import DataError

BANK_SIZE = 0x8000
MAX_ROM_SIZE = 0x200000


def to_offset(cpu: int) -> int:
    """Convert a CPU address in a ROM bank to a file offset."""
    bank, address = cpu >> 16, cpu & 0xFFFF
    if not 0 <= cpu <= 0xFFFFFF or address < 0x8000:
        raise DataError(f"${cpu:06X} is not a ROM address")
    offset = ((bank & 0x7F) << 15) | (address & 0x7FFF)
    if offset >= MAX_ROM_SIZE:
        raise DataError(f"${cpu:06X} is beyond the largest supported ROM")
    return offset


def to_cpu(offset: int) -> int:
    """Convert a file offset to the CPU address the game uses for it."""
    if not 0 <= offset < MAX_ROM_SIZE:
        raise DataError(f"Offset 0x{offset:X} is outside the ROM")
    return ((offset >> 15) << 16) | 0x8000 | (offset & 0x7FFF)


def format_cpu(cpu: int) -> str:
    return f"${cpu >> 16:02X}:{cpu & 0xFFFF:04X}"
