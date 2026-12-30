"""Trigger scripts that the program runs by number, and not because of a tile on a map."""

from dataclasses import dataclass

from ff4workshop.model.maps import FIRST_WORLD_MAP, GameTrigger, world_of


@dataclass(frozen=True)
class _Known:
    name: str
    text: str
    """When the program runs it."""
    worlds: tuple[int, ...]


GAME_TRIGGERS = {
    45: _Known(
        "Flying over the overworld",
        "Checked all the time while the Enterprise flies over the overworld",
        (0,),
    ),
    47: _Known(
        "Flying over the underground",
        "Checked all the time while the Enterprise flies over the underground",
        (1,),
    ),
    82: _Known("Landing the Big Whale", "Runs when the Big Whale lands", (0, 1, 2)),
    84: _Known("Boarding the Big Whale", "Runs when the party boards the Big Whale", (0, 1, 2)),
}
"""Trigger scripts that the program runs by number. ($00:9B52, $9B5E, $A633, $A0DB)"""


def triggers_of(number: int) -> list[GameTrigger]:
    """Those that belong to a map. Only world maps have any."""
    world = world_of(number)
    return [GameTrigger(script) for script, known in GAME_TRIGGERS.items() if world in known.worlds]


def map_for(trigger: GameTrigger, number: int) -> int:
    """The map to show with one: the one that is open, if it can happen there."""
    worlds = GAME_TRIGGERS[trigger.script].worlds
    return number if world_of(number) in worlds else FIRST_WORLD_MAP + worlds[0]
