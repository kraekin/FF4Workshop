"""Finding edits that would go wrong in the game."""

from dataclasses import dataclass

from ff4workshop.model.maps import GameMap, Npc
from ff4workshop.services.maps import Maps
from ff4workshop.services.scene import CELLS


@dataclass(frozen=True)
class Problem:
    map: int
    x: int
    y: int
    text: str


class Checks:
    """Compares with the original game, because it has oddities of its own."""

    def __init__(self, maps: Maps, original: Maps) -> None:
        self._maps = maps
        self._original = original

    def lost_triggers(self, game_map: GameMap) -> list[Problem]:
        """Trigger tiles with no door, chest or event. The game then runs one at random."""
        found = _bare_triggers(self._maps, game_map)
        if found:
            found -= _bare_triggers(self._original, self._original.get(game_map.number))
        text = "This tile runs a door, chest or event, but there is none here"
        return [Problem(game_map.number, c % CELLS, c // CELLS, text) for c in sorted(found)]

    def all(self) -> list[Problem]:
        """Check every map that looks or works differently than in the original."""
        tables = ("mapProperties", "mapLayouts1", "mapLayouts2", "mapTileProperties")
        tables += ("mapTriggers1", "mapTriggers2")
        if not set(tables) & set(self._maps.session.changed_tables()):
            return []
        problems = []
        for number in range(self._maps.count):
            if self._maps.is_used(number):
                problems += self.lost_triggers(self._maps.get(number))
        return problems


def _bare_triggers(maps: Maps, game_map: GameMap) -> set[int]:
    if game_map.layer1 is None:
        return set()
    flags = maps.tile_flags(game_map.graphics)
    tiles = {tile for tile, flag in enumerate(flags) if flag.trigger}
    used = {item.y * CELLS + item.x for item in game_map.objects if not isinstance(item, Npc)}
    return {cell for cell, tile in enumerate(game_map.layer1) if tile in tiles and cell not in used}
