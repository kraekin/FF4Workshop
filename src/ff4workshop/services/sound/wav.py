"""WAV files: saving what is heard, and reading recordings for instruments."""

import struct
import wave
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ff4workshop.errors import DataError
from ff4workshop.services.sound.player import Machine, Piece, frames
from ff4workshop.services.sound.sequencer import RATE, STEP

_FADE = 5
_LONGEST = 15 * 60


def save_piece(
    path: Path,
    piece: Piece,
    ticks: int | None = None,
    progress: Callable[[int], bool] = lambda percent: True,
) -> bool:
    """Save a piece. One that never ends fades out after the given ticks, or after its time.

    The progress gets a percentage, and returns whether to go on. Without that nothing is saved.
    """
    machine = Machine(piece)
    data: list[bytes] = []
    left_over = None
    fade = _FADE * RATE // STEP
    most = int((piece.longest - _FADE if piece.longest else _LONGEST) * RATE / STEP)
    for number, (tick, left, right) in enumerate(machine.steps()):
        volume = 1.0
        if left_over is None:
            if (ticks is not None and tick > ticks) or number > most:
                left_over = fade
        if left_over is not None:
            volume = left_over / fade
            left_over -= 1
            if left_over < 0:
                break
        data.append(frames(left, right, volume))
        done = tick / max(1, ticks) if ticks is not None else number / most
        if number % 200 == 0 and not progress(min(99, int(100 * done))):
            return False
    with wave.open(str(path), "wb") as file:
        file.setnchannels(2)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(b"".join(data))
    return True


@dataclass(frozen=True)
class Recording:
    values: tuple[float, ...]
    """From -1 to 1."""
    rate: int
    loop: tuple[int, int] | None = None
    """The first value that repeats, and the one after the last."""
    note: int | None = None
    """The note that was played, in MIDI numbers, if the file knows it."""


def read_recording(path: Path) -> Recording:
    data = path.read_bytes()
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise DataError("This is not a WAV file")
    chunks, at = {}, 12
    while at + 8 <= len(data):
        size = int.from_bytes(data[at + 4 : at + 8], "little")
        chunks.setdefault(data[at : at + 4], data[at + 8 : at + 8 + size])
        at += 8 + size + size % 2
    sound, body = chunks.get(b"fmt ", b""), chunks.get(b"data", b"")
    if len(sound) < 16 or not body:
        raise DataError("The WAV file has no sound in it")
    kind, channels, rate, _, align, bits = struct.unpack_from("<HHIIHH", sound)
    if kind == 0xFFFE and len(sound) >= 26:
        kind = int.from_bytes(sound[24:26], "little")
    if kind not in (1, 3) or not channels or not rate or align != channels * bits // 8:
        raise DataError("This kind of WAV file is not supported. Save it as 16-bit PCM")
    values = _values(body, kind, bits)
    count = len(values) // channels
    mono = tuple(
        sum(values[i * channels : (i + 1) * channels]) / channels for i in range(count)
    ) if channels > 1 else tuple(values)  # fmt: skip
    note, loop = _sampler(chunks.get(b"smpl", b""), count)
    return Recording(mono, rate, loop, note)


def _values(body: bytes, kind: int, bits: int) -> list[float]:
    if (kind, bits) == (1, 8):
        return [(value - 128) / 128 for value in body]
    if (kind, bits) == (1, 24):
        return [
            int.from_bytes(body[at : at + 3], "little", signed=True) / 0x800000
            for at in range(0, len(body) - 2, 3)
        ]
    formats = {(1, 16): ("h", 0x8000), (1, 32): ("i", 0x80000000), (3, 32): ("f", 1.0)}
    if (kind, bits) not in formats:
        raise DataError(f"WAV files with {bits} bits are not supported. Save it as 16-bit PCM")
    code, most = formats[kind, bits]
    count = len(body) // struct.calcsize(code)
    return [value / most for value in struct.unpack_from(f"<{count}{code}", body)]


def _sampler(data: bytes, count: int) -> tuple[int | None, tuple[int, int] | None]:
    """The note and the loop that sample editors keep in a file."""
    if len(data) < 36:
        return None, None
    note = int.from_bytes(data[12:16], "little")
    loop = None
    if int.from_bytes(data[28:32], "little") and len(data) >= 60:
        start, end = struct.unpack_from("<II", data, 44)
        if start < end < count:
            loop = start, end + 1
    return note if 0 < note < 128 else None, loop
