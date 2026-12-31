"""Events that give a character another sprite, and what happens to them without it."""

from collections.abc import Iterator

from ff4workshop.codecs.extras import EXTRA, LOOK
from ff4workshop.codecs.script import ScriptCodec
from ff4workshop.errors import DataError
from ff4workshop.project.session import Session

_EVENTS = "eventScript", "moreEvents"
_SPRITE_AT = 3
"""Where the step has the number of the sprite."""


def _looks(session: Session, sprite: int) -> Iterator[tuple[str, int, list[bytes]]]:
    """Every event with a step that shows a sprite, and its commands."""
    codec = ScriptCodec(session.schema, "event")
    for table in _EVENTS:
        for index, data in enumerate(session.entries(table)):
            if EXTRA not in data or sprite not in data:
                continue
            try:
                commands = [command.data for command in codec.decode(data)]
            except DataError:
                continue
            if any(_shows(command, sprite) for command in commands):
                yield table, index, commands


def _shows(command: bytes, sprite: int) -> bool:
    return command[:2] == bytes((EXTRA, LOOK)) and command[_SPRITE_AT] == sprite


def events_with(session: Session, sprite: int) -> int:
    """How many events give someone this sprite."""
    return sum(1 for _ in _looks(session, sprite))


def show_instead(session: Session, old: int, new: int) -> None:
    """Let all events use another sprite. Call it inside a step."""
    for table, index, commands in list(_looks(session, old)):
        for i, data in enumerate(commands):
            if _shows(data, old):
                commands[i] = data[:_SPRITE_AT] + bytes((new,)) + data[_SPRITE_AT + 1 :]
        session.set_entry(table, index, b"".join(commands))
