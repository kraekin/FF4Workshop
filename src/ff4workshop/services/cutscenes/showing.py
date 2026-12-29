"""How to show a cutscene that is a program: where it plays, and what comes before and after it.

Used for the preview and for tests in the game, so that both begin in the same way.
"""

from dataclasses import dataclass

from ff4workshop.project.session import Session
from ff4workshop.services.cutscenes import setting_list as those
from ff4workshop.services.cutscenes.setting_list import values_of
from ff4workshop.services.events import Events

_WALLS = bytes.fromhex("FE8A870200")
"""Go to the room where Cagnazzo closes the walls, as the event of the game does."""
_WHALE = 0x1725
"""Where the Big Whale is: x, y and its world. (Its other addresses are in the engine notes.)"""
_IN_THE_WHALE = bytes.fromhex("FE2C070780")
_ON_THE_MOON = 19, 39, 2
_ON_THE_EARTH = 150, 202, 0
_LAST_ON_MOON = 0x170C
_SHORT, _LONG = bytes.fromhex("E904"), bytes.fromhex("E910")
"""Steps that wait."""
_GO_TO, _FIRST_WORLD = 0xFE, 0xFB
_BESIDE = 2
"""Tiles below a parked ship, so that the party does not hide it."""


@dataclass(frozen=True)
class Showing:
    before: bytes = b""
    """Steps of an event."""
    after: bytes = b""
    state: tuple[tuple[int, int], ...] = ()
    """What a saved game has to know already, as places in the memory and their values."""
    memory: tuple[tuple[int, int], ...] = ()
    """The same for what only the menu tells. A test in the game does without it."""
    is_moment: int = 0
    """If the cutscene only changes something: after how many screens that can be seen."""
    waits_for_button: bool = False
    ends_with_song: bool = False
    begins_with: tuple[str, int] | None = None
    """A setting and its value while another cutscene is played first, to keep that short."""
    look_at: int = 0
    """A screen that shows best what can be set."""
    goes_back: bool = True
    """Whether a test in the game has to return to the map where it began."""


def _whale(x: int, y: int, world: int) -> tuple[tuple[int, int], ...]:
    moon_x, moon_y, _ = _ON_THE_MOON
    place = ((_WHALE, x), (_WHALE + 1, y), (_WHALE + 2, world))
    return *place, (_LAST_ON_MOON, moon_x), (_LAST_ON_MOON + 1, moon_y)


def _wall(*before: int) -> Showing:
    """The first one hides layer 1, and the others need that."""
    steps = b"".join(bytes((0xFD, one)) for one in before)
    return Showing(_WALLS + steps, _LONG, is_moment=20)


_SHOWN = {
    those.TENT: Showing(
        bytes.fromhex("FEFB96CA00"), _LONG, memory=((0x1A03, 1),), is_moment=4,
    ),
    those.PROLOGUE: Showing(look_at=1500),
    those.WALLS_1: _wall(), those.WALLS_2: _wall(those.WALLS_1),
    those.WALLS_3: _wall(those.WALLS_1, those.WALLS_2),
    those.WHALE_TO_GIANT: Showing(
        _IN_THE_WHALE, state=_whale(*_ON_THE_MOON), look_at=600, goes_back=False,
    ),
    those.WHALE_STARTS: Showing(
        _IN_THE_WHALE, state=_whale(*_ON_THE_EARTH), look_at=150, goes_back=False,
    ),
    those.WHALE_FLIES: Showing(
        _IN_THE_WHALE, state=_whale(*_ON_THE_EARTH), look_at=600, goes_back=False,
    ),
    those.WHALE_TO_MOON: Showing(bytes.fromhex("FEFB28E800"), look_at=500, goes_back=False),
    those.PROPHECY: Showing(look_at=700),
    those.TELESCOPE: Showing(bytes.fromhex("FE7C000000"), waits_for_button=True, look_at=100),
    those.PLANETS_1: Showing(look_at=1000),
    # The first scene of the planets makes the picture of the Earth for the second one.
    those.PLANETS_2: Showing(
        bytes((0xFD, those.PLANETS_1)), begins_with=("planets_1_length", 60), look_at=600,
    ),
    those.CREDITS: Showing(ends_with_song=True, look_at=1500, goes_back=False),
}  # fmt: skip
_PARKED = {
    those.SHIP: "ship_place", those.NEAR_BARON: "baron_place", those.NEAR_CASTLE: "castle_place",
}  # fmt: skip
FULL_SCREEN = frozenset((
    those.PROLOGUE, those.PROPHECY, those.TELESCOPE, those.PLANETS_1, those.PLANETS_2,
    those.CREDITS,
))  # fmt: skip
PICTURES = FULL_SCREEN | _SHOWN.keys() | _PARKED.keys()
"""The cutscenes of which there is something to see. The others only change a value."""


def showing(session: Session, number: int) -> Showing:
    if number not in _PARKED:
        return _SHOWN.get(number, Showing())
    x, y, world = place_parts(values_of(session)[_PARKED[number]])
    go = bytes((_GO_TO, _FIRST_WORLD + world, x, y + _BESIDE & 0xFF, 0))
    return Showing(after=go + _LONG, is_moment=150, goes_back=False)


def song_before(events: Events, number: int) -> int | None:
    """The music that an event has started when it plays the cutscene."""
    for event in events.numbers:
        song = None
        for step in events.commands(event, everything=True):
            if step.key == "song":
                song = step.data[1]
            elif step.key == "songFade":
                song = None
            elif step.key == "cinematic" and step.data[1] == number:
                return song
    return None


def place_parts(value: int) -> tuple[int, int, int]:
    return value & 0xFF, value >> 8 & 0xFF, value >> 16


__all__ = ("FULL_SCREEN", "PICTURES", "Showing", "place_parts", "showing")
