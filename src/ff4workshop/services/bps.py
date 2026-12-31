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
    """Describe the target by what is in the source, wherever it was, and by new bytes.

    The larger ROM has most tables somewhere else. The patch only says where they were, because a
    patch that people share must not have the game itself in it.
    """
    writer = _PatchWriter(source, target)
    places: dict[bytes, int] = {}
    for place in range(0, len(source) - _KEY + 1, _STEP):
        places.setdefault(source[place : place + _KEY], place)
    at = 0
    while at < len(target):
        if (size := _same(source, at, target, at)) >= _SHORT:
            writer.add(at, size, _SOURCE_READ)
        elif at and (size := _same(target, at - 1, target, at)) >= _KEY:
            writer.add(at, size, _TARGET_COPY, at - 1)
        elif (place := places.get(target[at : at + _KEY])) is not None:
            # It may have begun a little earlier, because not every place is in the list.
            back = 0
            while at - back > writer.done and place > back:
                if source[place - back - 1] != target[at - back - 1]:
                    break
                back += 1
            size = _same(source, place, target, at)
            writer.add(at - back, size + back, _SOURCE_COPY, place - back)
        else:
            size = 1
        at += size
    return writer.finish()


_KEY, _STEP, _SHORT = 12, 4, 4
"""How many bytes must be the same to look like a moved part, how far apart the places are that
are looked at, and how many are enough where nothing has moved."""


def _same(one: bytes, first: int, two: bytes, second: int) -> int:
    """How many bytes are the same from these places on."""
    most, size, step = min(len(one) - first, len(two) - second), 0, 16
    if most <= 0 or one[first] != two[second]:
        return 0
    while size < most and step:
        length = min(step, most - size)
        if one[first + size : first + size + length] == two[second + size : second + size + length]:
            size += length
            step *= 2
        else:
            step = length // 2
    return size


class _PatchWriter:
    def __init__(self, source: bytes, target: bytes) -> None:
        self._source, self._target = source, target
        self._patch = bytearray(_MAGIC + _number(len(source)) + _number(len(target)) + _number(0))
        self._copied = {_SOURCE_COPY: 0, _TARGET_COPY: 0}
        self.done = 0
        """The target is described up to here."""

    def add(self, at: int, size: int, action: int, place: int = 0) -> None:
        """Bytes that need not be in the patch. Those before them that nothing describes do."""
        if new := self._target[self.done : at]:
            self._patch += _number((len(new) - 1) << 2 | _TARGET_READ) + new
        if size:
            self._patch += _number((size - 1) << 2 | action)
        if size and action in self._copied:
            move = place - self._copied[action]
            self._patch += _number(abs(move) << 1 | (move < 0))
            self._copied[action] = place + size
        self.done = at + size

    def finish(self) -> bytes:
        self.add(len(self._target), 0, _SOURCE_READ)
        for part in (self._source, self._target):
            self._patch += zlib.crc32(part).to_bytes(4, "little")
        return bytes(self._patch) + zlib.crc32(self._patch).to_bytes(4, "little")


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
