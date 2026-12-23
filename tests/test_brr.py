from math import pi, sin

import pytest

from ff4workshop.codecs import brr
from ff4workshop.errors import DataError


def error(a: list[int], b: list[int]) -> float:
    return (sum((x - y) ** 2 for x, y in zip(a, b, strict=True)) / len(a)) ** 0.5


def test_every_original_sample(session):
    for data in session.entries("brrSamples"):
        sample = data[2:]
        assert int.from_bytes(data[:2], "little") == len(sample)
        brr.check(sample)
        assert len(brr.decode(sample)) == len(sample) // 9 * 16


def test_packing_an_original_sample_changes_little(session):
    values = brr.decode(session.entries("brrSamples")[8][2:])[:4096]
    again = brr.decode(brr.encode(values))
    assert error(values, again) < 0.05 * error(values, [0] * len(values))


def test_a_clean_tone():
    values = [round(12000 * sin(2 * pi * i / 64)) for i in range(640)]
    data = brr.encode(values, 64)
    brr.check(data)
    assert brr.repeats(data) and len(data) == 40 * 9
    assert error(values, brr.decode(data)) < 150


def test_loud_and_short():
    data = brr.encode([99999, -99999] * 9)
    assert len(data) == 2 * 9 and not brr.repeats(data)
    assert max(brr.decode(data)) > 14000
    assert brr.decode(brr.encode([])) == [0] * 16


def test_mistakes():
    with pytest.raises(DataError):
        brr.encode([0] * 32, 8)
    for data in (b"", bytes(9), bytes(10), b"\x01" + bytes(8) + b"\x01" + bytes(8)):
        with pytest.raises(DataError):
            brr.check(data)
