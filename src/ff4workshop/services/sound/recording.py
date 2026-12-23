"""Making an instrument from a recording.

The sound chip plays at most four times 32,000 values a second, and the game can only tune an
instrument from half to one and a half of its speed. So a recording is made again with another
number of values, which is chosen so that the note is right and the repeated part has whole blocks.
"""

import wave
from collections.abc import Sequence
from dataclasses import dataclass
from math import cos, floor, log2, pi, sin
from pathlib import Path

from ff4workshop.codecs import brr
from ff4workshop.errors import DataError
from ff4workshop.services.sound.instruments import MIDDLE_A, Sample, speed_of, tuning_for
from ff4workshop.services.sound.wav import Recording

_RATE = 32000
_PEAK = 15800
_TAPS = 8
SPEEDS = (("Best", 383 / 256), ("Good", 1.0), ("Small", 0.75), ("Smallest", 0.5))
"""Names for how many values a second it gets. That also decides its size."""
_SMALLEST = 0.5
_ROOM = 33536


@dataclass(frozen=True)
class Plan:
    """How a recording becomes an instrument."""

    note: float = MIDDLE_A
    """The note that was played, in MIDI numbers."""
    speed: float = 1.0
    loop: tuple[int, int] | None = None
    """The first value that repeats and the one after the last. None for a sound that ends."""
    start: int = 0
    end: int | None = None
    loud: bool = True


@dataclass(frozen=True)
class _Fit:
    ratio: float
    """Values of the recording for each value of the instrument."""
    tuning: int
    length: int
    loop: int | None


def _fit(recording: Recording, plan: Plan) -> _Fit:
    end = plan.end if plan.end is not None else len(recording.values)
    if plan.loop:
        end = plan.loop[1]
    if not 0 <= plan.start < end <= len(recording.values):
        raise DataError("There is nothing between the start and the end")
    shift = 2 ** ((MIDDLE_A - plan.note) / 12)
    # More values than the recording has would only take room.
    speed = max(_SMALLEST, min(plan.speed, recording.rate * shift / _RATE))
    if plan.loop is None:
        tuning = tuning_for(speed)
        ratio = recording.rate * shift / (_RATE * speed_of(tuning))
        return _Fit(ratio, tuning, max(1, round((end - plan.start) / ratio)), None)
    first, last = plan.loop
    if not plan.start <= first < last:
        raise DataError("The repeated part must come after the start")
    best: tuple[float, int, int] | None = None
    wanted = (last - first) * _RATE * speed / (recording.rate * shift) / brr.VALUES
    for blocks in range(max(1, floor(wanted * 0.8)), floor(wanted * 1.02) + 2):
        exact = blocks * brr.VALUES * recording.rate * shift / ((last - first) * _RATE)
        if not _SMALLEST * 0.99 <= exact <= 1.5:
            continue
        tuning = tuning_for(exact)
        off = abs(speed_of(tuning) / exact - 1) + abs(exact / speed - 1) / 200
        if best is None or off < best[0]:
            best = off, blocks, tuning
    if best is None:
        raise DataError("The repeated part is too short for this note")
    _, blocks, tuning = best
    ratio = (last - first) / (blocks * brr.VALUES)
    before = round((first - plan.start) / ratio)
    before += -before % brr.VALUES
    return _Fit(ratio, tuning, before + blocks * brr.VALUES, before)


def size_of(recording: Recording, plan: Plan) -> int:
    """The bytes that the instrument will have."""
    return -(-_fit(recording, plan).length // brr.VALUES) * brr.BLOCK


def make_sample(recording: Recording, plan: Plan) -> Sample:
    size = size_of(recording, plan)
    if size > _ROOM:
        raise DataError(
            f"The instrument would have {size:,} bytes, and the sound chip has room for {_ROOM:,}. "
            "Make it shorter, or choose a smaller size"
        )
    fit = _fit(recording, plan)
    start = plan.start if fit.loop is None else plan.loop[0] - fit.loop * fit.ratio
    values = _resample(recording.values, start, fit.ratio, fit.length, plan)
    peak = max(map(abs, values), default=0.0)
    if not peak:
        raise DataError("The recording is silent")
    size = _PEAK / peak if plan.loud else _PEAK
    data = brr.encode([round(value * size) for value in values], fit.loop)
    loop = 0 if fit.loop is None else fit.loop // brr.VALUES * brr.BLOCK
    return Sample(data, loop, fit.tuning)


def _resample(
    values: Sequence[float], start: float, ratio: float, count: int, plan: Plan
) -> list[float]:
    """Read a recording at another speed, without the notes that would be too high for it."""
    width = max(1.0, ratio)
    reach = int(_TAPS * width)
    end = plan.end if plan.end is not None else len(values)
    first, last = plan.loop or (0, 0)

    def value(at: int) -> float:
        if plan.loop and at >= last:
            at = first + (at - first) % (last - first)
        return values[at] if plan.start <= at < (last if plan.loop else end) else 0.0

    result = []
    for number in range(count):
        place = start + number * ratio
        middle = floor(place)
        total = weights = 0.0
        for at in range(middle - reach + 1, middle + reach + 1):
            away = (at - place) / width
            if abs(away) >= _TAPS:
                continue
            weight = _kernel(away)
            weights += weight
            total += value(at) * weight
        result.append(total / weights)
    return result


def _kernel(x: float) -> float:
    if abs(x) < 1e-9:
        return 1.0
    return sin(pi * x) / (pi * x) * (0.5 + 0.5 * cos(pi * x / _TAPS))


def find_note(recording: Recording) -> float | None:
    """Guess which note was recorded. None if it has no clear one, like a drum."""
    values, rate = recording.values, recording.rate
    step = max(1, rate // 11025)
    if recording.loop:
        first, last = recording.loop
        again = values[first:last]
        values = values[:last] + again * (4 * 4096 * step // len(again) + 1)
        values = values[: 4 * 4096 * step]
    part = values[len(values) // 4 :][: 4096 * step : step]
    if len(part) < 512:
        part = values[::step][:4096]
    rate /= step
    window = len(part) // 2
    if window < 64:
        return None
    energy = sum(v * v for v in part[:window])
    if energy <= 1e-9:
        return None
    scores = []
    for lag in range(max(4, int(rate / 2000)), min(window, int(rate / 40))):
        both = sum(a * b for a, b in zip(part[:window], part[lag : lag + window], strict=True))
        other = sum(v * v for v in part[lag : lag + window])
        scores.append((2 * both / (energy + other + 1e-9), lag))
    if not scores:
        return None
    top = max(scores)[0]
    if top < 0.8:
        return None
    # The first peak that is nearly as good. Later ones are the same note some waves on.
    place = next(
        i for i, (score, _) in enumerate(scores)
        if score > top * 0.93 and all(score >= other for other, _ in scores[max(0, i - 3) : i + 4])
    )  # fmt: skip
    lag = float(scores[place][1])
    if 0 < place < len(scores) - 1:
        a, b, c = (scores[place + i][0] for i in (-1, 0, 1))
        if a + c != 2 * b:
            lag += 0.5 * (a - c) / (a - 2 * b + c)
    return MIDDLE_A + 12 * log2(rate / lag / 440)


def save_sample(path: Path, sample: Sample) -> None:
    """Save an instrument as a WAV file, with its note and the part that repeats."""
    values = brr.decode(sample.data)
    rate = round(_RATE * speed_of(sample.tuning))
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(b"".join((2 * v).to_bytes(2, "little", signed=True) for v in values))
    words = [0, 0, 10**9 // rate, MIDDLE_A, 0, 0, 0, 0, 0]
    if brr.repeats(sample.data):
        words[7] = 1
        words += [0, 0, sample.loop // brr.BLOCK * brr.VALUES, len(values) - 1, 0, 0]
    chunk = b"".join(word.to_bytes(4, "little") for word in words)
    data = path.read_bytes() + b"smpl" + len(chunk).to_bytes(4, "little") + chunk
    path.write_bytes(data[:4] + (len(data) - 8).to_bytes(4, "little") + data[8:])


def find_loop(recording: Recording, note: float | None) -> tuple[int, int] | None:
    """Look for a part that can be repeated without a click, near the end of a steady sound."""
    values = recording.values
    count = len(values)
    wave_length = recording.rate / (440 * 2 ** (((note or MIDDLE_A) - MIDDLE_A) / 12))
    window = max(16, min(1024, round(wave_length)))
    end = count - window - 1
    while end > count // 2 and max(map(abs, values[end : end + window])) < 0.05:
        end -= window
    best: tuple[float, int] | None = None
    longest = min(end - count // 8, int(recording.rate * 0.5))
    waves = max(1, int(longest / wave_length))
    for number in range(waves, 0, -max(1, waves // 40)):
        for off in (-1, 0, 1):
            length = round(number * wave_length) + off
            start = end - length
            if start < 0 or length < 16:
                continue
            step = max(1, window // 128)
            near = range(max(-start, -window // 4), window, step)
            error = sum((values[start + i] - values[end + i]) ** 2 for i in near)
            # Longer parts sound less like a buzz.
            error = (error + 1e-6) * (1 + 0.5 * (waves - number) / waves)
            if best is None or error < best[0]:
                best = error, start
    return (best[1], end) if best else None
