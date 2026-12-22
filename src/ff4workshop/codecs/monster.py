"""Monster records, which leave out groups of bytes the monster does not need."""

from ff4workshop.errors import DataError

UNPACKED_SIZE = 20
_BASE = 9
# Flag bit, first byte in the unpacked record, length.
_GROUPS = ((0x80, 10, 3), (0x40, 13, 3), (0x20, 16, 1), (0x10, 17, 1), (0x08, 18, 1), (0x04, 19, 1))


def unpack_monster(data: bytes) -> bytes:
    """Return 20 bytes, plus any unused bytes stored after the record.

    Byte 9 keeps the original flags. Two original monsters have one unused byte.
    """
    result = bytearray(UNPACKED_SIZE)
    result[: _BASE + 1] = data[: _BASE + 1]
    at = _BASE + 1
    for flag, start, length in _GROUPS:
        if data[_BASE] & flag:
            result[start : start + length] = data[at : at + length]
            at += length
    if at > len(data):
        raise DataError(f"Monster record is {len(data)} bytes, but its flags describe {at}")
    return bytes(result) + data[at:]


def pack_monster(record: bytes) -> bytes:
    """Pack a record. A group is stored if its flag is already set or it has any data."""
    if len(record) < UNPACKED_SIZE:
        raise DataError(f"An unpacked monster must be at least {UNPACKED_SIZE} bytes")
    result = bytearray(record[: _BASE + 1])
    for flag, start, length in _GROUPS:
        group = record[start : start + length]
        if result[_BASE] & flag or any(group):
            result[_BASE] |= flag
            result += group
    return bytes(result) + record[UNPACKED_SIZE:]
