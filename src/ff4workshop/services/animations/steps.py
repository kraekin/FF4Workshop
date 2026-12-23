"""The steps of a battle animation in words, and changing them."""

from dataclasses import dataclass, replace

from ff4workshop.codecs.animation import (
    BLANK,
    FLASH,
    MOVE,
    PAINT,
    PAINT_OFF,
    SHOW,
    SPEEDS,
    SWAP,
    SWAP_OFF,
    Step,
)
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import DataRef
from ff4workshop.services.animations.library import Library
from ff4workshop.services.data.forms import CHOICE, NUMBER, Choices, Entry

NEW_PICTURE = "new picture"
KINDS = (
    (SHOW, "Show a picture"), (NEW_PICTURE, "Show a new picture"), (MOVE, "Move"),
    (FLASH, "Flash the background"), (SWAP, "Swap the colours"),
    (SWAP_OFF, "Stop swapping the colours"), (PAINT, "Colour the target"),
    (PAINT_OFF, "Give the target its colours back"),
)  # fmt: skip
"""What can be added."""
_NEW = {
    MOVE: Step(MOVE, 1, 4), FLASH: Step(FLASH, 7, 3), SWAP: Step(SWAP, 1, 5),
    SWAP_OFF: Step(SWAP_OFF), PAINT: Step(PAINT, 0, 1), PAINT_OFF: Step(PAINT_OFF, spare=3),
}  # fmt: skip
_WAYS = ("down and left", "down", "down and right", "left", "right", "up and left", "up",
         "up and right")  # fmt: skip
_MIRROR = (2, 1, 0, 4, 3, 7, 6, 5)
_LIGHTS = ("no colour", "red", "green", "yellow", "blue", "purple", "light blue", "white")
_FLASHES = (
    "stop", "flicker", "slowly brighter and darker", "one short flash", "slowly brighter",
    "from bright to normal",
)  # fmt: skip
_PAINTS = ("all the time", "flickering fast", "flickering", "all the time")
_SWAP_SPEEDS = tuple(1 << (7 - i) for i in range(8))
"""Screens between two swaps."""
_TARGET_COLOURS = 40
"""The first of the palettes that a target can get."""


@dataclass(frozen=True)
class Line:
    text: str
    picture: int | None = None
    """The number of the picture that it shows."""


class Steps:
    """The steps of one script, for the window to show and change."""

    def __init__(
        self, library: Library, script: int, place: DataRef, palettes: Choices, over_party: bool
    ) -> None:
        self._library = library
        self.script = script
        self._place = place
        self._palettes = dict(palettes)
        self._over_party = over_party

    @property
    def animation(self):
        return self._library.animation(self.script)

    def lines(self) -> list[Line]:
        return [
            Line(self._text(step), step.a if step.kind == SHOW else None)
            for step in self.animation.steps
        ]

    def picture_name(self, number: int) -> str:
        """The order in the ROM. It stays when steps move."""
        return f"Picture {sorted(self.animation.pictures()).index(number) + 1}"

    def _way(self, number: int) -> int:
        """Left and right as they are on the screen."""
        return _MIRROR[number] if self._over_party and self.animation.mirrored else number

    def _palette(self, number: int) -> str:
        return self._palettes.get(number, f"Colours {number}")

    def _pair(self, number: int) -> str:
        first, second = self._library.session.entries("animationColourPairs")[number]
        return f"colours {first} and {second}"

    def _text(self, step: Step) -> str:
        if step.kind == SHOW:
            return self.picture_name(step.a)
        if step.kind == MOVE:
            return (
                f"Move {step.b} {'pixel' if step.b == 1 else 'pixels'} {_WAYS[self._way(step.a)]}"
            )
        if step.kind == FLASH:
            if step.b == 0:
                return "Stop flashing the background"
            return f"Flash the background {_LIGHTS[step.a]}, {_named(_FLASHES, step.b)}"
        if step.kind == SWAP:
            speed = _SWAP_SPEEDS[step.b]
            every = "every screen" if speed == 1 else f"every {speed} screens"
            return f"Swap between {self._pair(step.a)}, {every}"
        if step.kind == PAINT:
            name = self._palette(_TARGET_COLOURS + step.a)
            return f"Colour the target with {name.lower()}, {_PAINTS[step.b]}"
        return dict(KINDS)[step.kind]

    # Values of one step

    def entries(self, at: int) -> list[Entry]:
        step = self.animation.steps[at]
        if step.kind == SHOW:
            shown = sorted(self.animation.pictures())
            return [self._choice(at, "Picture", "a", [(n, self.picture_name(n)) for n in shown])]
        if step.kind == MOVE:
            ways = [(i, _WAYS[self._way(i)].capitalize()) for i in range(8)]
            return [
                self._choice(at, "Way", "a", ways),
                self._entry(at, "Distance", NUMBER, "b", least=1, most=8, suffix=" pixels"),
            ]
        if step.kind == FLASH:
            lights = [(i, name.capitalize()) for i, name in enumerate(_LIGHTS)]
            how = [(i, name.capitalize()) for i, name in enumerate(_FLASHES)]
            if step.b >= len(how):
                how.append((step.b, _named(_FLASHES, step.b).capitalize()))
            return [self._choice(at, "Colour", "a", lights), self._choice(at, "How", "b", how)]
        if step.kind == SWAP:
            pairs = [(i, self._pair(i).capitalize()) for i in range(1, 16)]
            speeds = [(i, f"Every {n} screens" if n > 1 else "Every screen")
                      for i, n in enumerate(_SWAP_SPEEDS)]  # fmt: skip
            return [self._choice(at, "Between", "a", pairs), self._choice(at, "How fast", "b",
                                                                         speeds)]  # fmt: skip
        if step.kind == PAINT:
            names = [(i, self._palette(_TARGET_COLOURS + i)) for i in range(8)]
            how = [(i, _PAINTS[i].capitalize()) for i in (1, 2, 3)]
            if step.b == 0:
                how.insert(0, (0, "All the time, first way"))
            return [self._choice(at, "Colours", "a", names), self._choice(at, "How", "b", how)]
        return []

    def _choice(self, at: int, name: str, key: str, choices: list) -> Entry:
        return self._entry(at, name, CHOICE, key, choices=tuple(choices))

    def _entry(self, at: int, name: str, shape: str, key: str, **more) -> Entry:
        def change(value: int) -> None:
            step = replace(self.animation.steps[at], **{key: value})
            if step.kind == PAINT and not step.a and not step.b:
                step = replace(step, b=3)
            self._put(at, (step,), 1, "Change a step", (self._place, "step", at, key))

        return Entry(name, shape, lambda: getattr(self.animation.steps[at], key), change, **more)

    # Changing the list

    def _put(self, at: int, new: tuple[Step, ...], old: int, name: str, merge=None) -> None:
        """Replace some steps by others."""
        steps = self.animation.steps
        animation = replace(self.animation, steps=(*steps[:at], *new, *steps[at + old :]))
        self._library.change(self.script, animation, name, self._place, merge)

    def add(self, kind: str, after: int | None) -> int:
        """Add a step after another one. Return its place."""
        steps = self.animation.steps
        at = len(steps) if after is None else after + 1
        if kind == NEW_PICTURE:
            count = self.animation.width * self.animation.height
            self._library.add_picture(self.script, at, (BLANK,) * count, self._place)
            return at
        if kind == SHOW:
            before = [step for step in steps[:at] if step.kind == SHOW][-1:]
            found = before or [step for step in steps if step.kind == SHOW]
            if not found:
                raise DataError("There is no picture yet. Add a new one first")
            new = found[0]
        else:
            new = _NEW[kind]
        self._put(at, (new,), 0, "Add a step")
        return at

    def copy_picture(self, at: int) -> int:
        """Add a step after another one, with a picture that begins as a copy of its picture."""
        number = self.animation.steps[at].a
        blocks = self._library.picture(self.animation, number)
        self._library.add_picture(self.script, at + 1, blocks, self._place)
        return at + 1

    def remove(self, at: int) -> int:
        self._put(at, (), 1, "Remove a step")
        return max(0, min(at, len(self.animation.steps) - 1))

    def move(self, at: int, by: int) -> int:
        steps = list(self.animation.steps)
        steps.insert(at + by, steps.pop(at))
        self._put(0, tuple(steps), len(steps), "Move a step")
        return at + by

    def duration(self) -> int:
        """For how many screens it runs."""
        shown = sum(step.kind == SHOW for step in self.animation.steps)
        return shown * SPEEDS[self.animation.speed] * self.animation.repeat


def _named(names: tuple[str, ...], number: int) -> str:
    return names[number] if number < len(names) else f"way {number}"
