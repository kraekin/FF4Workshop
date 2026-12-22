"""BPS patches. https://www.romhacking.net/documents/746/ describes the format."""

import zlib

from ff4workshop.errors import ExportError

_SOURCE_READ, _TARGET_READ, _SOURCE_COPY, _TARGET_COPY = range(4)
_MAGIC = b"BPS1"


def _number(value: int) -> bytes:
    result = bytearray()
    while True:
        low = value & 0x7F
        value >>= 7
        if value == 0:
            result.append(low | 0x80)
            return bytes(result)
        result.append(low)
        value -= 1


def create_patch(source: bytes, target: bytes) -> bytes:
    """Describe the target as unchanged stretches of the source and new bytes."""
    patch = bytearray(_MAGIC + _number(len(source)) + _number(len(target)) + _number(0))
    at = 0
    while at < len(target):
        start = at
        same = at < len(source) and source[at] == target[at]
        while at < len(target) and (at < len(source) and source[at] == target[at]) == same:
            at += 1
        patch += _number((at - start - 1) << 2 | (_SOURCE_READ if same else _TARGET_READ))
        if not same:
            patch += target[start:at]
    patch += zlib.crc32(source).to_bytes(4, "little") + zlib.crc32(target).to_bytes(4, "little")
    return bytes(patch) + zlib.crc32(patch).to_bytes(4, "little")


def apply_patch(source: bytes, patch: bytes) -> bytes:
    if patch[:4] != _MAGIC or zlib.crc32(patch[:-4]) != int.from_bytes(patch[-4:], "little"):
        raise ExportError("The patch is damaged")
    if zlib.crc32(source) != int.from_bytes(patch[-12:-8], "little"):
        raise ExportError("The patch is for a different ROM")
    at = len(_MAGIC)

    def number() -> int:
        nonlocal at
        value, shift = 0, 1
        while True:
            byte = patch[at]
            at += 1
            value += (byte & 0x7F) * shift
            if byte & 0x80:
                return value
            shift <<= 7
            value += shift

    number()
    size = number()
    metadata = number()
    at += metadata
    target = bytearray()
    copy_from = {_SOURCE_COPY: 0, _TARGET_COPY: 0}
    while at < len(patch) - 12:
        action = number()
        length = (action >> 2) + 1
        action &= 3
        if action == _SOURCE_READ:
            target += source[len(target) : len(target) + length]
        elif action == _TARGET_READ:
            target += patch[at : at + length]
            at += length
        else:
            move = number()
            copy_from[action] += -(move >> 1) if move & 1 else move >> 1
            origin = source if action == _SOURCE_COPY else target
            for _ in range(length):
                target.append(origin[copy_from[action]])
                copy_from[action] += 1
    if len(target) != size or zlib.crc32(target) != int.from_bytes(patch[-8:-4], "little"):
        raise ExportError("The patch did not produce the expected ROM")
    return bytes(target)
