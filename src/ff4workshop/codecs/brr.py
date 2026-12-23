"""Samples as the sound chip stores them: blocks of 9 bytes for 16 values (BRR).

The first byte of a block has the range (high half), the filter, and marks for the last block
and for a sample that repeats. Each value is 4 bits, added to a guess from the two before it.
"""

from collections.abc import Sequence

from ff4workshop.errors import DataError

BLOCK, VALUES = 9, 16
_END, _LOOP = 1, 2
_LIMIT = 0x7FFF


def _guess(kind: int, a: int, b: int) -> int:
    """What a filter expects after the values a (the last one) and b, halved like in the chip."""
    if kind == 1:
        return a + (-a >> 4)
    if kind == 2:
        return a * 2 + (-(a * 3) >> 5) - b + (b >> 4)
    if kind == 3:
        return a * 2 + (-(a * 13) >> 6) - b + (b * 3 >> 4)
    return 0


def _next(kind: int, scale: int, nibble: int, a: int, b: int) -> int:
    value = nibble << scale >> 1 if scale <= 12 else (-2048 if nibble < 0 else 0)
    value += _guess(kind, a, b)
    value = max(-0x8000, min(_LIMIT, value))
    # The chip keeps 15 bits, so a value that is too large wraps around.
    return (value + 0x4000 & 0x7FFF) - 0x4000


def decode(data: bytes, before: tuple[int, int] = (0, 0)) -> list[int]:
    """The values of a sample, from -16384 to 16383, up to its last block."""
    if len(data) % BLOCK:
        raise DataError("A sample must have whole blocks of 9 bytes")
    result: list[int] = []
    a, b = before
    for start in range(0, len(data), BLOCK):
        head = data[start]
        scale, kind = head >> 4, head >> 2 & 3
        for byte in data[start + 1 : start + BLOCK]:
            for nibble in (byte >> 4, byte & 15):
                a, b = _next(kind, scale, (nibble ^ 8) - 8, a, b), a
                result.append(a)
        if head & _END:
            break
    return result


def repeats(data: bytes) -> bool:
    return len(data) >= BLOCK and bool(data[-BLOCK] & _LOOP)


def check(data: bytes) -> None:
    """Refuse a sample that the chip would not stop at its end."""
    if not data or len(data) % BLOCK:
        raise DataError("A sample must have whole blocks of 9 bytes")
    if [at for at in range(0, len(data), BLOCK) if data[at] & _END] != [len(data) - BLOCK]:
        raise DataError("Only the last block of a sample can be marked as the end")


def _block(
    values: Sequence[int], kind: int, scale: int, a: int, b: int, limit: float
) -> tuple[float, bytes, int, int]:
    """Pack 16 values one way. Gives up once it is worse than the limit."""
    error, nibbles, half = 0.0, [], 1 << scale - 1 if scale else 1
    for value in values:
        wanted = value - _guess(kind, a, b)
        nibble = max(-8, min(7, (wanted + (half >> 1)) // half if scale else wanted * 2))
        best = None
        for one in {nibble, max(-8, nibble - 1), min(7, nibble + 1)}:
            got = _next(kind, scale, one, a, b)
            off = (got - value) ** 2
            if best is None or off < best[0]:
                best = off, one, got
        error += best[0]
        if error >= limit:
            return error, b"", 0, 0
        nibbles.append(best[1] & 15)
        a, b = best[2], a
    pairs = zip(nibbles[::2], nibbles[1::2], strict=True)
    return error, bytes(high << 4 | low for high, low in pairs), a, b


def encode(values: Sequence[int], loop: int | None = None) -> bytes:
    """Pack values from -16384 to 16383. The loop is the value where it goes on after the end."""
    if loop is not None and (loop % VALUES or not 0 <= loop < len(values)):
        raise DataError("A sample can only repeat from the start of a block")
    values = [max(-0x3FFF, min(0x3FFF, int(value))) for value in values]
    values += [0] * (-len(values) % VALUES or (VALUES if not values else 0))
    result = bytearray()
    a = b = 0
    count = len(values) // VALUES
    for number in range(count):
        part = values[number * VALUES : (number + 1) * VALUES]
        # Where it starts and where it repeats, the values before it are not known.
        plain = number == 0 or (loop is not None and number == loop // VALUES)
        best: tuple[float, bytes, int, int] = (float("inf"), b"", 0, 0)
        head = 0
        for kind in (0,) if plain else (0, 1, 2, 3):
            for scale in range(13):
                found = _block(part, kind, scale, a, b, best[0])
                if found[1] and found[0] < best[0]:
                    best, head = found, scale << 4 | kind << 2
        if number == count - 1:
            head |= _END | (_LOOP if loop is not None else 0)
        result.append(head)
        result += best[1]
        a, b = best[2], best[3]
    return bytes(result)
