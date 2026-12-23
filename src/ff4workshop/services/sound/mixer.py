"""The part of the sound chip that makes sound: eight voices, noise and echo.

It works on the samples between two steps of the program at once, and leaves out what the game
never uses. The curve that smooths samples is a bell curve that is close to the chip's own list.
"""

from math import exp

from ff4workshop.codecs import brr
from ff4workshop.errors import DataError
from ff4workshop.services.sound.sequencer import (
    ECHO_DELAY,
    ECHO_LEFT,
    ECHO_ON,
    ECHO_RIGHT,
    FEEDBACK,
    FLAGS,
    KEY_OFF,
    KEY_ON,
    NO_ECHO,
    STEP,
)

FULL = 2047
_PERIODS = (
    0, 2048, 1536, 1280, 1024, 768, 640, 512, 384, 320, 256, 192, 160, 128, 96, 80, 64, 48, 40,
    32, 24, 20, 16, 12, 10, 8, 6, 5, 4, 3, 2, 1,
)  # fmt: skip
"""How many samples pass between two changes, for each rate. 0 is never."""
_AHEAD = STEP * 4 + 8
"""How far one step can go into a sample, at the highest pitch."""


def _weights() -> tuple[list[tuple[int, int, int, int]], ...]:
    result = []
    for phase in range(256):
        part = phase / 256
        four = [exp(-(x * x) / 0.8014) for x in (1 + part, part, 1 - part, 2 - part)]
        total = sum(four)
        result.append(tuple(round(2048 * one / total) for one in four))
    return tuple(result)


_WEIGHTS = _weights()


class _Sound:
    """A sample, unpacked and long enough to read on after its end."""

    def __init__(self, memory: bytes, entry: int) -> None:
        start = memory[entry] | memory[entry + 1] << 8
        loop = memory[entry + 2] | memory[entry + 3] << 8
        data = _until_end(memory, start)
        self.values = [0, 0, 0, *brr.decode(data)] if data else [0] * 4
        self.end, self.length = len(self.values), 0
        if data and data[-brr.BLOCK] & 2 and (again := _until_end(memory, loop)):
            before = (self.values[-1], self.values[-2])
            while len(self.values) < self.end + _AHEAD:
                values = brr.decode(again, before)
                before = values[-1], values[-2]
                self.length = len(values)
                self.values += values
        else:
            self.values += [0] * _AHEAD


def _until_end(memory: bytes, start: int) -> bytes:
    at = start
    while at + brr.BLOCK <= len(memory):
        at += brr.BLOCK
        if memory[at - brr.BLOCK] & 1:
            return bytes(memory[start:at])
    return b""


class _Channel:
    __slots__ = ("level", "place", "released", "since", "sound")

    def __init__(self) -> None:
        self.sound: _Sound | None = None
        self.place = self.level = self.since = 0
        self.released = False


class Mixer:
    def __init__(self, memory: bytes) -> None:
        self._memory = memory
        self._sounds: dict[int, _Sound] = {}
        self._channels = [_Channel() for _ in range(8)]
        self._echo = ([0] * STEP * 20, [0] * STEP * 20)
        self._echo_place = 0
        self._noise, self._noise_since = 0x4000, 0
        self.silent = 0
        """Channels that are not heard, one bit each."""

    def render(self, registers: bytes) -> tuple[list[int], list[int]]:
        """What is heard until the next step, left and right."""
        on, off = registers[KEY_ON], registers[KEY_OFF]
        left, right = [0] * STEP, [0] * STEP
        echo_left, echo_right = [0] * STEP, [0] * STEP
        noise = self._next_noise(registers[FLAGS] & 0x1F) if registers[0x3D] else None
        before: list[int] | None = None
        for number, channel in enumerate(self._channels):
            bit, first = 1 << number, number << 4
            if on & bit:
                self._start(channel, registers[first | 4])
            if off & bit:
                channel.released = True
            if channel.sound is None:
                before = None
                continue
            pitch = (registers[first | 2] | registers[first | 3] << 8) & 0x3FFF
            changes = before if registers[0x2D] & bit else None
            values = self._read(channel, pitch, changes)
            if registers[0x3D] & bit:
                values = noise
            before = values = self._shape(
                channel, values, registers[first | 5], registers[first | 7]
            )
            if self.silent & bit:
                continue
            loud, loud_right = _signed(registers[first]), _signed(registers[first | 1])
            left = [a + (b * loud >> 7) for a, b in zip(left, values, strict=True)]
            right = [a + (b * loud_right >> 7) for a, b in zip(right, values, strict=True)]
            if registers[ECHO_ON] & bit:
                echo_left = [a + (b * loud >> 7) for a, b in zip(echo_left, values, strict=True)]
                echo_right = [
                    a + (b * loud_right >> 7) for a, b in zip(echo_right, values, strict=True)
                ]
        heard = self._heard(registers, echo_left, echo_right)
        main = registers[0x0C]
        return tuple(
            [
                max(-0x8000, min(0x7FFF, (a * main >> 6) + (b * volume >> 6)))
                for a, b in zip(dry, wet, strict=True)
            ]
            for dry, wet, volume in (
                (left, heard[0], _signed(registers[ECHO_LEFT])),
                (right, heard[1], _signed(registers[ECHO_RIGHT])),
            )
        )

    def _start(self, channel: _Channel, sample: int) -> None:
        if sample not in self._sounds:
            try:
                self._sounds[sample] = _Sound(self._memory, 0x1E00 + 4 * (sample & 0x7F))
            except (DataError, IndexError):
                return
        channel.sound = self._sounds[sample]
        channel.place, channel.level, channel.since = 0, FULL, 0
        channel.released = False

    def _read(self, channel: _Channel, pitch: int, changes: list[int] | None) -> list[int]:
        sound = channel.sound
        values, place = sound.values, channel.place
        if changes:
            places = []
            for change in changes:
                places.append(place)
                place += pitch + (pitch * (change >> 4) >> 10)
        else:
            stop = place + STEP * pitch
            places = range(place, stop, pitch) if pitch else [place] * STEP
            place = stop
        weights = _WEIGHTS
        result = []
        most = len(values) - 4
        if places[-1] >> 12 > most:
            places = [min(one, most << 12) for one in places]
        for one in places:
            at = one >> 12
            a, b, c, d = weights[one >> 4 & 0xFF]
            result.append(
                a * values[at] + b * values[at + 1] + c * values[at + 2] + d * values[at + 3] >> 11
            )
        end = sound.end - 3 << 12
        if place >= end:
            if sound.length:
                place = end + (place - end) % (sound.length << 12)
            else:
                channel.level = 0
        channel.place = place
        return result

    def _shape(self, channel: _Channel, values: list[int], steady: int, gain: int) -> list[int]:
        """Apply how loud the note is by itself: flat, fading, or released."""
        level = channel.level
        if not level:
            channel.sound = None
            return [0] * STEP
        if channel.released:
            levels = [one if one > 0 else 0 for one in range(level, level - 8 * STEP, -8)]
            channel.level = max(0, level - 8 * STEP)
            return [a * b >> 11 for a, b in zip(values, levels, strict=True)]
        period = 0 if steady & 0x80 else _PERIODS[gain & 0x1F]
        if not period:
            return values if level == FULL else [a * level >> 11 for a in values]
        since, levels = channel.since, []
        while len(levels) < STEP:
            levels += [level] * (period - since)
            since = 0
            level = max(0, level - (level - 1 >> 8) - 1)
        extra = len(levels) - STEP
        # The last level began, but its time is not over.
        channel.since = (period - extra) % period
        channel.level = levels[STEP - 1] if extra else level
        return [a * b >> 11 for a, b in zip(values, levels, strict=False)]

    def _next_noise(self, rate: int) -> list[int]:
        period, value, since = _PERIODS[rate], self._noise, self._noise_since
        result = []
        for _ in range(STEP):
            since += 1
            if period and since >= period:
                since = 0
                value = value >> 1 | (value << 13 ^ value << 14) & 0x4000
            result.append((value & 0x7FFF ^ 0x4000) - 0x4000)
        self._noise, self._noise_since = value, since
        return result

    def _heard(
        self, registers: bytes, left: list[int], right: list[int]
    ) -> tuple[list[int], list[int]]:
        """Read the echo that is due now, and keep the new one."""
        delay = max(STEP, (registers[ECHO_DELAY] & 15) * 512)
        place, size = self._echo_place, len(self._echo[0])
        first = (place - delay - 7) % size
        filters = [_signed(registers[tap << 4 | 0x0F]) for tap in range(8)]
        taps = [(tap, value) for tap, value in enumerate(filters) if value]
        back = _signed(registers[FEEDBACK])
        result = []
        for line, new in zip(self._echo, (left, right), strict=True):
            old = line[first : first + STEP + 7]
            if len(old) < STEP + 7:
                old += line[: STEP + 7 - len(old)]
            sums = [0] * STEP
            for tap, value in taps:
                sums = [a + b * value for a, b in zip(sums, old[tap : tap + STEP], strict=True)]
            sums = [max(-0x4000, min(0x3FFF, one >> 7)) for one in sums]
            if registers[FLAGS] & NO_ECHO:
                line[place : place + STEP] = [0] * STEP
            else:
                line[place : place + STEP] = [
                    max(-0x4000, min(0x3FFF, a + (b * back >> 7)))
                    for a, b in zip(new, sums, strict=True)
                ]
            result.append(sums)
        self._echo_place = (place + STEP) % size
        return tuple(result)


def _signed(value: int) -> int:
    return value - 0x100 if value & 0x80 else value
