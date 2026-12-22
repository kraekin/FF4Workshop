"""The checksum in the SNES header."""

import struct

from ff4workshop.errors import ExportError

HEADER = 0x7FC0
SIZE_BYTE = HEADER + 0x17
CHECKSUM = HEADER + 0x1C
SIZE_2MB = 0x0B


def checksum_bytes(data: bytes | bytearray) -> bytes:
    """Return the four header bytes: complement, then checksum."""
    if len(data) < 0x8000 or len(data) & (len(data) - 1):
        raise ExportError("The ROM size must be a power of two")
    # The stored checksum and its complement always add up to 2 * 0xFF.
    stored = sum(data[CHECKSUM : CHECKSUM + 4])
    total = (sum(data) - stored + 0x1FE) & 0xFFFF
    return struct.pack("<HH", total ^ 0xFFFF, total)


def has_valid_checksum(data: bytes | bytearray) -> bool:
    return bytes(data[CHECKSUM : CHECKSUM + 4]) == checksum_bytes(data)
