"""What a cutscene changes besides the picture: tiles of the map, vehicles and story switches.

The variables come from the everything8215/ff4 disassembly (field, GPL-3.0).
"""

from collections.abc import Iterator

from ff4workshop.errors import DataError
from ff4workshop.model.cutscene import Cutscene, Effect, Kind

_ROOM_MAP, _ROOM_WIDTH, _WORLD_WIDTH = 0x1800, 32, 128
"""Where the tiles of layer 1 are in the memory for pictures, and how many are in a row."""
_BYTES, _WORDS, _LAST = 0x00, 0x80, 0xFF
_PARKED, _SWITCHES = 0x7E1718, 0x7E1280
_RIDES = 0x7FA604
"""The player keeps the vehicle of the party here."""
_AFTER_LANDING = (
    (_RIDES, 0), (_RIDES + 1, 2), (0x7E06AC, 0), (0x7E067B, 0), (0x7E1A02, 1)
)  # fmt: skip
"""On foot, facing down, no speed, the clock for random battles, and tents can be used.
(LandEnterprise)"""


def change_tiles(scene: Cutscene, effect: Effect) -> bytes:
    """Each row: how to count, where, how many pieces, and the pieces."""
    x, y, across, down, *pieces = effect.values
    width = _ROOM_WIDTH if scene.is_room else _WORLD_WIDTH
    result = bytearray()
    for row in range(down * 2):
        line = (y * 2 + row) % width * width
        column = x * 2 % width
        now = pieces[row * across * 2 : (row + 1) * across * 2]
        while now:
            count = min(len(now), width - column)
            place = line + column + (_ROOM_MAP if scene.is_room else 0)
            result += bytes((_WORDS if scene.is_room else _BYTES, place & 0xFF, place >> 8, count))
            for piece in now[:count]:
                result += piece.to_bytes(2, "little") if scene.is_room else bytes((piece & 0xFF,))
            now, column = now[count:], 0
    result.append(_LAST)
    if len(result) > 0xFF:
        raise DataError("One change of the map has too many tiles")
    return bytes(result)


def set_values(effect: Effect) -> Iterator[tuple[int, int, int]]:
    """Addresses, the bits that stay there, and what is added."""
    if effect.kind is Kind.SWITCH:
        number, on = effect.values
        bit = 1 << number % 8
        yield _SWITCHES + number // 8, 0xFF ^ bit, bit * on
        return
    vehicle, there, x, y, world, gets_out = effect.values
    for i, value in enumerate((there, x, y, world)):
        yield _PARKED + vehicle * 4 + i, 0, value
    if gets_out:
        for address, value in _AFTER_LANDING:
            yield address, 0, value
