"""Which colours a cutscene has ready. There is room for eight sets of colours of sprites."""

from ff4workshop.errors import DataError
from ff4workshop.model.cutscene import Cutscene, Kind
from ff4workshop.services.cutscenes.kinds import EXPLOSION, GROUND_EXPLOSION, SHADOW_COLOURS

VEHICLE_ROWS = (4, 5, 6, 7)
"""The game always has these sets ready, in the places with the same numbers."""
FREE_ROWS = 4
"""The first four places hold the colours of the party, which nobody sees."""
EXPLOSION_LOOKS = (EXPLOSION, GROUND_EXPLOSION)


def used_colours(scene: Cutscene) -> list[int]:
    """The sets besides those of the vehicles, without repeats."""
    found = [actor.colours for actor in scene.actors]
    found += [
        EXPLOSION_LOOKS[effect.values[5]]
        for effect in scene.effects
        if effect.kind is Kind.EXPLOSIONS
    ]
    return [one for one in dict.fromkeys(found) if one not in VEHICLE_ROWS]


def colour_rows(scene: Cutscene) -> tuple[int | None, ...]:
    """The set in each of the eight places."""
    used = used_colours(scene)
    if len(used) > FREE_ROWS:
        raise DataError(
            f"There are {len(used)} sets of colours besides those of the vehicles, and there is "
            f"room for {FREE_ROWS}"
        )
    # The game cannot have this set in the first place. (UpdateExplosions)
    used.sort(key=lambda one: one == GROUND_EXPLOSION, reverse=True)
    free = [*reversed([*used, *[None] * (FREE_ROWS - len(used))])]
    assert SHADOW_COLOURS in VEHICLE_ROWS
    return (*free, *VEHICLE_ROWS)
