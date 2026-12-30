"""New steps of events, weather and changes of the screen, which only the expanded ROM can have.

The patch extras.asm does the work in the game. It reads what is written here. A project that
uses none of it gets neither.
"""

from ff4workshop.codecs.extras import EXTRA, KEYS
from ff4workshop.codecs.script import ScriptCodec
from ff4workshop.errors import DataError
from ff4workshop.model.maps import GameMap
from ff4workshop.project.session import Session
from ff4workshop.services.maps import Maps
from ff4workshop.services.tiles import TileSet
from ff4workshop.services.weather import FOG, MARKS, RAIN, SNOW, mark_picture, weather_picture

EXTRAS = "mapExtras"
COUNTERS = 64
MOST = 254
"""The highest value of a counter. 255 would end the event."""
CHANGES = ("As usual", "Fade", "Pixelate", "Cut")
"""How the screen can change when the party goes to another place."""
_WEATHER, _NO_FOG, _CHANGE = 0x07, 0x08, 4
_HALF = 8
"""Columns of a tile."""
_PICTURES = {RAIN: 0xA8000, SNOW: 0x76900, FOG: 0x72700}
"""In places that the expanded ROM does not need any more."""
_MARKS, _MAPS = 0x99200, 0x99500


def weather_of(session: Session, number: int) -> int:
    return session.entries(EXTRAS)[number][0] & _WEATHER


def change_of(session: Session, number: int) -> int:
    return session.entries(EXTRAS)[number][0] >> _CHANGE


def has_own_mist(session: Session, game_map: GameMap) -> bool:
    """Whether a see-through layer 2 covers the map, as in the Misty Cave. Fog cannot be there.

    Fog needs what makes the layer see-through. On other maps that makes no difference, because
    nothing of layer 2 is in front there.
    """
    if not game_map.translucent or not game_map.layer2:
        return False
    front = TileSet(session, game_map.graphics, game_map.palette).front
    seen = {tile: sum(map(any, zip(*front[tile], strict=True))) for tile in set(game_map.layer2)}
    return sum(seen[tile] > _HALF for tile in game_map.layer2) > len(game_map.layer2) // 2


def set_weather(session: Session, number: int, kind: int) -> None:
    _set(session, number, kind, change_of(session, number), "Change the weather")


def set_change(session: Session, number: int, kind: int) -> None:
    _set(session, number, weather_of(session, number), kind, "Change how a map appears")


def _set(session: Session, number: int, weather: int, change: int, name: str) -> None:
    if not session.expanded:
        raise DataError("This needs the expanded 2 MB ROM")
    with session.step(name, number):
        session.set_entry(EXTRAS, number, bytes((change << _CHANGE | weather,)))


def extra_bytes(session: Session) -> int:
    """How much of a project needs the patch."""
    count = sum(data != b"\x00" for data in session.entries(EXTRAS).blocks)
    codec = ScriptCodec(session.schema, "event")
    for table in ("eventScript", "moreEvents"):
        for data in session.entries(table).blocks:
            if EXTRA not in data:
                continue
            try:
                commands = codec.decode(data)
            except DataError:
                continue
            count += sum(len(command.data) for command in commands if command.key in KEYS)
    return count


def extra_data(session: Session) -> list[tuple[int, bytes, str]]:
    """What the patch reads, with its places in the ROM."""
    maps = bytearray(b"".join(session.entries(EXTRAS).blocks))
    rooms = Maps(session)
    for number in range(min(len(maps), len(session.entries("mapProperties")))):
        if has_own_mist(session, rooms.get(number)):
            maps[number] |= _NO_FOG
    return [
        (_MAPS, bytes(maps), "Weather of the maps"),
        (_MARKS, b"".join(map(mark_picture, range(len(MARKS)))), "Pictures above characters"),
        *((at, weather_picture(kind), "Pictures of the weather")
          for kind, at in _PICTURES.items()),
    ]  # fmt: skip
