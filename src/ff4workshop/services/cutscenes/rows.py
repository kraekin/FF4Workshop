"""Which colours a cutscene has ready. There is room for eight sets of colours of sprites."""

from ff4workshop.errors import DataError
from ff4workshop.model.cutscene import Cutscene, Kind
from ff4workshop.services.cutscenes.kinds import EXPLOSION, GROUND_EXPLOSION, SHADOW_COLOURS

VEHICLE_ROWS = (4, 5, 6, 7)
"""The game always has these sets ready on world maps, in the places with the same numbers."""
FREE_ROWS = 4
"""The first four places hold the colours of the party, which nobody sees."""
EXPLOSION_LOOKS = (EXPLOSION, GROUND_EXPLOSION)
MAP_COLOURS = (0xE4, 0xE5, 0xE6, 0xE7)
"""On other maps, four places have the colours of the people there. These numbers stand for what is
in each of them."""
_PARTY_ROWS = (0, 1, 2, 3)
_ORDER = (6, 7, 5, 4)
"""Which of them a cutscene takes first, as the game does."""


def used_colours(scene: Cutscene) -> list[int]:
    """The sets besides those that are always there, without repeats."""
    ready = (*_PARTY_ROWS, *MAP_COLOURS) if scene.is_room else VEHICLE_ROWS
    return [one for one in dict.fromkeys(_wanted(scene)) if one not in ready]


def _wanted(scene: Cutscene) -> list[int]:
    found = [actor.colours for actor in scene.actors]
    for effect in scene.effects:
        if effect.kind is Kind.EXPLOSIONS:
            found.append(EXPLOSION_LOOKS[effect.values[5]])
        elif effect.kind is Kind.LIGHTS:
            found.append(effect.values[4])
    return found


def free_rows(scene: Cutscene) -> int:
    """How many other sets there can be."""
    if not scene.is_room:
        return FREE_ROWS
    return FREE_ROWS - len(set(MAP_COLOURS) & set(_wanted(scene)))


def colour_rows(scene: Cutscene) -> tuple[int | None, ...]:
    """The set in each of the eight places."""
    used, room = used_colours(scene), free_rows(scene)
    if len(used) > room:
        others = "that are already there" if scene.is_room else "of the vehicles"
        raise DataError(
            f"There are {len(used)} sets of colours besides those {others}, and there is "
            f"room for {room}"
        )
    if scene.is_room:
        rows, wanted = [*_PARTY_ROWS, *MAP_COLOURS], _wanted(scene)
        places = [row for row in _ORDER if MAP_COLOURS[row - 4] not in wanted]
        for row, one in zip(places, used, strict=False):
            rows[row] = one
        return tuple(rows)
    # The game cannot have this set in the first place. (UpdateExplosions)
    used.sort(key=lambda one: one == GROUND_EXPLOSION, reverse=True)
    free = [*reversed([*used, *[None] * (FREE_ROWS - len(used))])]
    assert SHADOW_COLOURS in VEHICLE_ROWS
    return (*free, *VEHICLE_ROWS)


def loaded_rows(scene: Cutscene) -> tuple[int | None, ...]:
    """The sets that the cutscene has to load."""
    rows = colour_rows(scene)
    if not scene.is_room:
        return rows
    there = (*_PARTY_ROWS, *MAP_COLOURS)
    return tuple(None if one == there[i] else one for i, one in enumerate(rows))
