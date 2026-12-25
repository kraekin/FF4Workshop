"""The sound effects: scripts of up to two channels each, one after another.

A list has the place of every script. The sound program knows that a channel is not used when its
place is also the place of the next one, so the scripts must stay in their order.
"""

from collections.abc import Sequence

from ff4workshop.codecs.song import Channel, check_length, moved, read_channel, write_channel
from ff4workshop.errors import DataError

EFFECTS, PARTS = 128, 2
START, ROOM = 0xB300, 0x1770
"""Where the scripts are in the sound chip, and how many bytes they can have."""


def split_effects(scripts: bytes, pointers: Sequence[bytes]) -> list[bytes]:
    """The script of each channel, two for each effect. An unused one is empty."""
    places = [int.from_bytes(pointer, "little") - START for pointer in pointers]
    # Filler is after the last one.
    places.append(max(places[-1], len(scripts.rstrip(b"\xff"))))
    if places[0] or sorted(places) != places:
        raise DataError("The sound effects are not in their order")
    return [scripts[at:end] for at, end in zip(places, places[1:], strict=False)]


def join_effects(old: Sequence[bytes], new: Sequence[bytes | Channel]) -> tuple[bytes, list[bytes]]:
    """All scripts and their places. Scripts that have not changed only get new places for jumps."""
    for channel in new:
        if isinstance(channel, Channel):
            check_length(channel)
    body, pointers = bytearray(), []
    before = START
    for was, now in zip(old, new, strict=True):
        at = START + len(body)
        pointers.append(at.to_bytes(2, "little"))
        body += write_channel(now, at) if isinstance(now, Channel) else moved(now, before, at)
        before += len(was)
    if len(body) > ROOM:
        raise DataError(
            f"The sound effects need {len(body):,} bytes, and the game has room for {ROOM:,}"
        )
    return bytes(body).ljust(ROOM, b"\xff"), pointers


def read_effect(script: bytes, place: int) -> Channel | None:
    return read_channel(script, place, place) if script else None
