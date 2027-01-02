"""Working out where several things on a map go together. Nothing here touches the project."""

from collections.abc import Sequence
from dataclasses import replace

from ff4workshop.model.maps import Chest, Door, EventTrigger, GameMap, MapObject, Npc
from ff4workshop.services.details import Details
from ff4workshop.services.map_areas import Area
from ff4workshop.services.object_tiles import Cells, ObjectTiles

_NAMES = {
    Chest: ("chest", "chests"), Door: ("door", "doors"), EventTrigger: ("event", "events"),
    Npc: ("character", "characters"),
}  # fmt: skip


def kept_on_map(
    game_map: GameMap, items: Sequence[MapObject], across: int, down: int
) -> tuple[int, int]:
    """How far things can move together without one of them leaving the map."""
    grid = game_map.grid
    columns, rows = [item.x for item in items], [item.y for item in items]
    return (
        min(max(across, -min(columns)), grid.width - 1 - max(columns)),
        min(max(down, -min(rows)), grid.height - 1 - max(rows)),
    )


def in_order(items: Sequence[MapObject], across: int, down: int) -> list[MapObject]:
    """Those in front go first, so that nothing moves onto one that still has to leave."""
    return sorted(items, key=lambda item: -(item.x * across + item.y * down))


def moved(
    tiles: ObjectTiles, game_map: GameMap, items: Sequence[MapObject], across: int, down: int
) -> tuple[GameMap, Cells, list[MapObject]]:
    """The map with things in another place, the tiles that change for it, and the things."""
    now, cells, places = game_map, {}, {}
    for item in in_order(items, across, down):
        changed = tiles.moving(now, item, item.x + across, item.y + down)
        there = replace(item, x=item.x + across, y=item.y + down)
        layer1 = bytearray(now.layer1)
        for cell, tile in changed.items():
            layer1[cell] = tile
        objects = tuple(there if old == item else old for old in now.objects)
        now = replace(now, layer1=bytes(layer1), objects=objects)
        cells |= changed
        places[id(item)] = there
    return now, cells, [places[id(item)] for item in items]


def inside(game_map: GameMap, area: Area) -> list[MapObject]:
    left, top, width, height = area
    return [
        item for item in game_map.objects
        if left <= item.x < left + width and top <= item.y < top + height
    ]  # fmt: skip


def count_of(items: Sequence[MapObject]) -> str:
    """Such as "3 chests" or "4 things"."""
    kinds = {type(item) for item in items}
    if len(kinds) > 1:
        return f"{len(items)} things"
    one, several = _NAMES[kinds.pop()]
    return f"1 {one}" if len(items) == 1 else f"{len(items)} {several}"


def describe_group(items: Sequence[MapObject]) -> Details:
    rows = [
        (several.capitalize(), str(sum(type(item) is kind for item in items)))
        for kind, (_, several) in _NAMES.items()
        if any(type(item) is kind for item in items)
    ]
    rows.append(("Move", "Drag one of them, or use the arrow keys"))
    rows.append(("Choose", "Ctrl+click adds one or takes it away"))
    return Details(f"{len(items)} things chosen", tuple(rows))
