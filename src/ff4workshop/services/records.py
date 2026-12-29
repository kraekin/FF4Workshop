"""Writing chests, doors, event triggers and characters as the bytes the game reads.

Bits with no known meaning are kept from the record that is changed.
"""

from ff4workshop.codecs.record import Field, fields
from ff4workshop.errors import DataError
from ff4workshop.model.maps import FIRST_WORLD_MAP, HALF, WORLD_COUNT, Facing, grid_of, is_high
from ff4workshop.schema.tables import Schema

FIRST_ITEM = 0xCE  # Cure1
CHEST, EVENT, FIRST_WORLD = 0xFE, 0xFF, 0xFB
GUARDS = 32
"""How many battles can guard a chest on each side of the game."""
_GUARDED, _ITEM = 0x40, 0x80
_SMALL_STEP, _LARGE_STEP = 10, 1000
MOST_GP = 127 * _LARGE_STEP


def check_place(x: int, y: int, number: int = 0) -> None:
    """Refuse a place that is not on a map. All field maps have the same size."""
    if not grid_of(number).contains(x, y):
        raise DataError("That is not on the map")


def at(record: bytes, x: int, y: int, number: int = 0) -> bytes:
    """A trigger record in another place on a map."""
    check_place(x, y, number)
    return bytes((x, y)) + record[2:]


def nearest_gp(amount: int) -> int:
    """The closest amount a chest can hold: tens up to 1,270, then thousands."""
    amount = min(max(amount, 0), MOST_GP)
    small = min(round(amount / _SMALL_STEP), 127) * _SMALL_STEP
    large = min(round(amount / _LARGE_STEP), 127) * _LARGE_STEP
    return min(small, large, key=lambda value: abs(value - amount))


def chest(x: int, y: int, *, item: int = 0, gp: int | None = None, guard: int | None = None):
    """A chest with an item or GP. A guard is a battle, 0 to 31, and only guards items."""
    check_place(x, y)
    if gp is not None:
        if gp != nearest_gp(gp):
            raise DataError(f"A chest cannot hold {gp:,} GP")
        # The original game stores 1,000 as one thousand, not as a hundred tens.
        whole = gp and gp % _LARGE_STEP == 0
        return bytes((x, y, CHEST, 0, 0x80 | gp // _LARGE_STEP if whole else gp // _SMALL_STEP))
    if not 0 <= item < 256:
        raise DataError("There is no such item")
    if guard is None:
        return bytes((x, y, CHEST, _ITEM, item))
    if not 0 <= guard < GUARDS:
        raise DataError("This battle cannot guard a chest")
    return bytes((x, y, CHEST, _ITEM | _GUARDED | guard, item))


def refill(record: bytes, **contents: int | None) -> bytes:
    """Change what a chest holds, as in chest(). Bits with no known meaning stay."""
    new = chest(record[0], record[1], **contents)
    guarded = (record[3] | new[3]) & _GUARDED
    unknown = record[3] & (0x20 if guarded else 0x3F)
    return new[:3] + bytes((new[3] | unknown,)) + new[4:]


def run_event(record: bytes, script: int) -> bytes:
    """Change the script of an event trigger."""
    return record[:3] + bytes((script,)) + record[4:]


def door(x: int, y: int, here: int, to_map: int, to_x: int, to_y: int, facing: Facing) -> bytes:
    """A door to a field map. The map it is on decides which maps it can reach."""
    check_place(x, y, here)
    check_place(to_x, to_y)
    if is_high(here) != is_high(to_map):
        raise DataError(
            "A door cannot lead between the overworld maps and those of the underground or moon"
        )
    if not 0 <= to_map % HALF < FIRST_WORLD:
        raise DataError("No door can lead to this map")
    return bytes((x, y, to_map % HALF, facing.value << 6 | to_x, to_y))


def world_door(x: int, y: int, world: int, to_x: int, to_y: int) -> bytes:
    """A door on a field map that leads to a world map."""
    check_place(x, y)
    if not (0 <= world < WORLD_COUNT and grid_of(FIRST_WORLD_MAP + world).contains(to_x, to_y)):
        raise DataError("There is no such place on a world map")
    return bytes((x, y, FIRST_WORLD + world, to_x, to_y))


def event(x: int, y: int, script: int, number: int = 0) -> bytes:
    check_place(x, y, number)
    return bytes((x, y, EVENT, script, 0))


class NpcRecord:
    """The four bytes that place a character on a map."""

    def __init__(self, schema: Schema) -> None:
        self._fields: dict[str, Field] = fields(schema.tables["npcProperties"].layout["assembly"])

    def change(self, record: bytes, **values: int) -> bytes:
        """Set x, y, direction, speed, palette, randomMovement, animated or reaction."""
        check_place(values.get("x", 0), values.get("y", 0))
        for key, value in values.items():
            record = self._fields[key].write(record, value)
        return record

    @staticmethod
    def of(number: int, record: bytes) -> bytes:
        """The same record for another character of the same side."""
        if number % HALF == 0:
            raise DataError("Character numbers 0 and 256 mark the end of a list")
        return bytes((number % HALF,)) + record[1:]
