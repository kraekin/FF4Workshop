"""What a cutscene changes besides the picture: vehicles and story switches.

The variables come from the everything8215/ff4 disassembly (field, GPL-3.0).
"""

from collections.abc import Iterator

from ff4workshop.model.cutscene import Effect, Kind

_PARKED, _SWITCHES = 0x7E1718, 0x7E1280
_RIDES = 0x7FA604
"""The player keeps the vehicle of the party here."""
_AFTER_LANDING = (
    (_RIDES, 0), (_RIDES + 1, 2), (0x7E06AC, 0), (0x7E067B, 0), (0x7E1A02, 1)
)  # fmt: skip
"""On foot, facing down, no speed, the clock for random battles, and tents can be used.
(LandEnterprise)"""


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
