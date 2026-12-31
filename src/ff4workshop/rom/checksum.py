"""The checksum in the SNES header."""

import struct

from ff4workshop.errors import ExportError

HEADER = 0x7FC0
SIZE_BYTE = HEADER + 0x17
CHECKSUM = HEADER + 0x1C
SIZE_2MB, SIZE_3MB = 0x0B, 0x0C
"""The console knows only powers of two, so 3 MB are described as 4."""


def checksum_bytes(data: bytes | bytearray) -> bytes:
    """Return the four header bytes: complement, then checksum."""
    # What is left after the largest power of two counts as often as it fits in another one.
    whole = 1 << len(data).bit_length() - 1
    rest = len(data) - whole
    if len(data) < 0x8000 or rest and whole % rest:
        raise ExportError("The ROM has a size that the console does not know")
    # The stored checksum and its complement always add up to 2 * 0xFF.
    stored = sum(data[CHECKSUM : CHECKSUM + 4])
    total = sum(data[:whole]) + sum(data[whole:]) * (whole // rest if rest else 0)
    total = (total - stored + 0x1FE) & 0xFFFF
    return struct.pack("<HH", total ^ 0xFFFF, total)


def has_valid_checksum(data: bytes | bytearray) -> bool:
    return bytes(data[CHECKSUM : CHECKSUM + 4]) == checksum_bytes(data)
