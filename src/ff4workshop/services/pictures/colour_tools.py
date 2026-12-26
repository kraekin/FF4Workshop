"""Changing several colours at once. A colour is a number of 15 bits, as the console has it."""

import re
from collections.abc import Iterable, Mapping
from colorsys import hsv_to_rgb, rgb_to_hsv
from dataclasses import dataclass

from ff4workshop.codecs.graphics import from_rgb, to_rgb

MOST = 31
_CODE = re.compile(r"#?([0-9a-f]{6}|[0-9a-f]{3})", re.IGNORECASE)


def split(value: int) -> tuple[int, int, int]:
    """Red, green and blue, from 0 to 31."""
    return value & 31, value >> 5 & 31, value >> 10 & 31


def join(red: int, green: int, blue: int) -> int:
    return red | green << 5 | blue << 10


def code(value: int) -> str:
    """The way web pages and drawing programs write a colour."""
    return "#{:02X}{:02X}{:02X}".format(*to_rgb(value))


def from_code(text: str) -> int | None:
    """None if it is not a colour. The nearest colour that the console has."""
    found = _CODE.fullmatch(text.strip())
    if not found:
        return None
    digits = found[1] if len(found[1]) == 6 else "".join(digit * 2 for digit in found[1])
    return from_rgb(*(int(digits[i : i + 2], 16) for i in (0, 2, 4)))


def to_hsv(value: int) -> tuple[float, float, float]:
    """Hue, how strong it is, and how bright. Each from 0 to 1."""
    return rgb_to_hsv(*(part / MOST for part in split(value)))


def from_hsv(hue: float, strength: float, bright: float) -> int:
    return join(*(round(part * MOST) for part in hsv_to_rgb(hue % 1, strength, bright)))


def blend(values: Mapping[int, int], numbers: Iterable[int]) -> dict[int, int]:
    """Even steps from the first colour to the last one."""
    numbers = sorted(numbers)
    if len(numbers) < 3:
        return {}
    first, last = split(values[numbers[0]]), split(values[numbers[-1]])
    steps = len(numbers) - 1
    return {
        number: join(*(round(a + (b - a) * i / steps) for a, b in zip(first, last, strict=True)))
        for i, number in enumerate(numbers[1:-1], 1)
    }


@dataclass(frozen=True)
class Change:
    """How to change many colours. All zero changes nothing."""

    hue: int = 0
    """Degrees around the circle of colours."""
    strength: int = 0
    """From -100, which makes all grey, to 100."""
    bright: int = 0
    """From -100, which is black, to 100, which is white."""

    def of(self, value: int) -> int:
        if self == Change():
            return value & 0x7FFF
        hue, strength, bright = to_hsv(value)
        strength = min(1.0, strength * (1 + self.strength / 100))
        value = from_hsv(hue + self.hue / 360, strength, bright)
        if not self.bright:
            return value
        share, goal = abs(self.bright) / 100, MOST if self.bright > 0 else 0
        return join(*(round(part + (goal - part) * share) for part in split(value)))
