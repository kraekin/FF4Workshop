"""Battle animations: scripts of steps, and the pictures that the steps show.

A script begins with two bytes about all of it, and ends with $FF. A picture is a grid of
blocks of 16 by 16 pixels. Its size is only in the script, so it cannot be read without one.
(ExecAnimScript and LoadAnimFrame in magic.asm)
"""

from dataclasses import dataclass, replace

from ff4workshop.errors import DataError

SIZES = (
    (1, 1), (3, 3), (2, 2), (5, 9), (12, 9), (16, 9), (4, 4), (4, 9),
    (3, 4), (12, 1), (2, 3), (6, 9), (1, 2), (4, 9), (6, 9), (6, 6),
)  # fmt: skip
"""The width and height of pictures in blocks, by the number in the script."""
SPEEDS = (8, 4, 2, 1)
"""For how many screens each picture is shown."""
GROUP = 128
GROUPS = 8
"""A script can only show pictures from one group."""

SHOW, MOVE, FLASH, SWAP, SWAP_OFF, PAINT, PAINT_OFF = (
    "show", "move", "flash", "swap", "swap off", "paint", "paint off",
)  # fmt: skip
"""Show a picture, move it, flash the screen, swap the colours of the picture for others and
back, and give the targets other colours."""

BLANK = 0x1F
_FLIPS = 0x60
_AGAIN = 0x80
_END = 0xFF
_COLOURS = 0x88
_MOST_STEPS = 255
"""Bytes. The game counts them in one byte. ($F27E in ExecAnimScript)"""
_MOST_AGAIN = 255


@dataclass(frozen=True)
class Step:
    kind: str
    a: int = 0
    b: int = 0
    spare: int = 0
    """Bits that the game ignores. They are kept."""


@dataclass(frozen=True)
class Animation:
    size: int = 0
    repeat: int = 1
    group: int = 0
    speed: int = 0
    place: int = 0
    mirrored: bool = True
    """Flipped from left to right over the party."""
    steps: tuple[Step, ...] = ()

    @property
    def width(self) -> int:
        return SIZES[self.size][0]

    @property
    def height(self) -> int:
        return SIZES[self.size][1]

    def pictures(self) -> tuple[int, ...]:
        """The pictures it shows, in the order in which they appear first."""
        return tuple(dict.fromkeys(step.a for step in self.steps if step.kind == SHOW))

    def with_pictures(self, new: dict[int, int]) -> "Animation":
        """Show other pictures in place of some."""
        return replace(self, steps=tuple(
            replace(step, a=new.get(step.a, step.a)) if step.kind == SHOW else step
            for step in self.steps
        ))  # fmt: skip


def decode_script(data: bytes) -> Animation:
    if len(data) < 3:
        raise DataError("An animation is too short")
    first, second = data[0], data[1]
    group = second & 7
    steps, at = [], 2
    while at < len(data) and data[at] != _END:
        value = data[at]
        at += 1
        if value < 0x80:
            steps.append(Step(SHOW, group * GROUP + value))
        elif value == _COLOURS:
            if at >= len(data):
                raise DataError("An animation stops in the middle of a step")
            steps.append(_colour_step(data[at]))
            at += 1
        elif value & 8 and value & 4:
            steps.append(Step(PAINT_OFF, spare=value & 0x73))
        elif value & 8:
            steps.append(Step(PAINT, value >> 4 & 7, value & 3))
        else:
            steps.append(Step(MOVE, value >> 4 & 7, (value & 7) + 1))
    if at != len(data) - 1:
        raise DataError("The end of an animation is not where it should be")
    return Animation(
        first >> 4, (first & 15) + 1, group, second >> 3 & 3, second >> 5 & 3, not second & 0x80,
        tuple(steps),
    )  # fmt: skip


def step_places(data: bytes) -> list[int]:
    """The first byte of each step."""
    result, at = [], 2
    while data[at] != _END:
        result.append(at)
        at += 2 if data[at] == _COLOURS else 1
    return result


def _colour_step(value: int) -> Step:
    if not value & 8:
        return Step(FLASH, value >> 5, value & 7, value & 0x10)
    if value & 0xF0:
        return Step(SWAP, value >> 4, value & 7)
    return Step(SWAP_OFF, spare=value & 7)


def encode_script(animation: Animation) -> bytes:
    if not 1 <= animation.repeat <= 16:
        raise DataError("An animation can run 1 to 16 times")
    second = animation.group | animation.speed << 3 | animation.place << 5
    result = bytearray((
        animation.size << 4 | animation.repeat - 1, second | (0 if animation.mirrored else 0x80),
    ))  # fmt: skip
    for step in animation.steps:
        result += _encode_step(step, animation.group)
    if len(result) > 2 + _MOST_STEPS:
        raise DataError(
            "The animation has too many steps. The game would never find its end. "
            f"There is room for {_MOST_STEPS}, and some steps count twice"
        )
    return bytes(result) + bytes((_END,))


def _encode_step(step: Step, group: int) -> bytes:
    if step.kind == SHOW:
        if step.a // GROUP != group:
            raise DataError("All pictures of an animation have to be in the same group")
        return bytes((step.a % GROUP,))
    if step.kind == MOVE:
        if not 1 <= step.b <= 8:
            raise DataError("A picture can only move 1 to 8 pixels in one step")
        return bytes((0x80 | step.a << 4 | step.b - 1,))
    if step.kind == PAINT:
        value = 0x88 | step.a << 4 | step.b
        if value == _COLOURS:
            raise DataError("The game cannot tell this step from another one")
        return bytes((value,))
    if step.kind == PAINT_OFF:
        return bytes((0x8C | step.spare,))
    if step.kind == FLASH:
        return bytes((_COLOURS, step.a << 5 | step.spare | step.b))
    if step.kind == SWAP:
        if not 1 <= step.a <= 15:
            raise DataError("There are 15 pairs of colours")
        return bytes((_COLOURS, step.a << 4 | 8 | step.b))
    return bytes((_COLOURS, 8 | step.spare))


# Pictures


def decode_picture(data: bytes, blocks: int) -> tuple[int, ...]:
    """The blocks of a picture: a number from 0 to 31, plus $20 and $40 if it is flipped."""
    result: list[int] = []
    at = 0
    while len(result) < blocks and at < len(data) and data[at] != _END:
        if data[at] & _AGAIN:
            if at + 1 >= len(data):
                raise DataError("A picture of an animation is cut off")
            result += [data[at] & 0x7F] * (data[at + 1] or 256)
            at += 2
        else:
            result.append(data[at])
            at += 1
    if len(result) < blocks and at >= len(data):
        raise DataError("A picture of an animation is too short")
    result += [BLANK] * (blocks - len(result))
    return tuple(result[:blocks])


def encode_picture(blocks: tuple[int, ...]) -> bytes:
    """As few bytes as possible. The game stops reading when the picture is full."""
    blocks = tuple(BLANK if is_blank(block) else block for block in blocks)
    used = len(blocks)
    while used and blocks[used - 1] == BLANK:
        used -= 1
    ends_early = len(blocks) - used > 1
    shown = blocks[:used] if ends_early else blocks
    result, at = bytearray(), 0
    while at < len(shown):
        same = 1
        while at + same < len(shown) and shown[at + same] == shown[at] and same < _MOST_AGAIN:
            same += 1
        result += bytes((shown[at] | _AGAIN, same)) if same > 1 else bytes((shown[at],))
        at += same
    return bytes(result) + (bytes((_END,)) if ends_early else b"")


def is_blank(block: int) -> bool:
    return block & BLANK == BLANK


def mirrored(blocks: tuple[int, ...], width: int) -> tuple[int, ...]:
    """The picture flipped from left to right, as the game shows most of them over the party."""
    rows = [blocks[i : i + width] for i in range(0, len(blocks), width)]
    return tuple(block if is_blank(block) else block ^ 0x20 for row in rows for block in row[::-1])


def resized(blocks: tuple[int, ...], old: tuple[int, int], new: tuple[int, int]) -> tuple[int, ...]:
    """The same picture in a grid of another size, around the same middle."""
    left, top = (new[0] - old[0]) // 2, (new[1] - old[1]) // 2
    result = []
    for y in range(new[1]):
        for x in range(new[0]):
            inside = 0 <= x - left < old[0] and 0 <= y - top < old[1]
            result.append(blocks[(y - top) * old[0] + x - left] if inside else BLANK)
    return tuple(result)
