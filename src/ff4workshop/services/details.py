"""Describing the selected thing for the details panel."""

from dataclasses import dataclass

from ff4workshop.model.maps import Chest, Door, EventTrigger, GameMap, MapObject, TileFlags
from ff4workshop.services.maps import WORLDS, Maps

SPEEDS = ("Slow", "Normal", "Fast", "Very fast")
_SCROLL = ("up", "right", "down", "left")


@dataclass(frozen=True)
class Details:
    title: str
    rows: tuple[tuple[str, str], ...]
    technical: tuple[tuple[str, str], ...] = ()
    target: tuple[int, int, int] | None = None
    """Where a door leads: map, x, y."""


def title_of(maps: Maps, item: MapObject) -> str:
    labels = maps.labels
    if isinstance(item, Chest):
        return f"{item.gp:,} GP" if item.gp is not None else labels.item(item.item)
    if isinstance(item, Door):
        if item.to_map is None:
            return f"To {WORLDS[item.to_world]}"
        known = item.to_map < maps.count
        return f"To {maps.name(item.to_map)}" if known else f"To map {item.to_map}"
    if isinstance(item, EventTrigger):
        return labels.of("triggerScript", item.script)
    return labels.npc(item.number)


def describe(maps: Maps, item: MapObject) -> Details:
    title = title_of(maps, item)
    rows = [("Position", f"{item.x}, {item.y}")]
    technical = [("Bytes", item.raw.hex(" ").upper()), ("Place in list", str(item.index + 1))]
    if isinstance(item, Chest):
        rows.insert(0, ("Type", "Chest"))
        rows.append(("Holds", title))
        if item.battle is not None:
            rows.append(("Guarded by", maps.labels.battle(item.battle)))
            technical.append(("Battle", _number(item.battle)))
        return Details(title, tuple(rows), tuple(technical))
    if isinstance(item, Door):
        rows.insert(0, ("Type", "Door or exit"))
        rows.append(("Leads to", title.removeprefix("To ")))
        rows.append(("Arrives at", f"{item.to_x}, {item.to_y}"))
        if item.facing:
            rows.append(("Facing", item.facing.label))
        target = None
        if item.to_map is not None and item.to_map < maps.count and maps.is_used(item.to_map):
            target = (item.to_map, item.to_x, item.to_y)
        return Details(title, tuple(rows), tuple(technical), target)
    if isinstance(item, EventTrigger):
        rows.insert(0, ("Type", "Event trigger"))
        technical.append(("Trigger script", _number(item.script)))
        return Details(title, tuple(rows), tuple(technical))
    rows.insert(0, ("Type", "Character"))
    rows += [
        ("Looks like", maps.labels.of("mapSpriteGraphics", item.sprite)),
        ("Facing", item.facing.label),
        ("At game start", "Shown" if item.visible_at_start else "Hidden"),
        ("Wanders", _yes(item.wanders)),
        ("Speed", SPEEDS[item.speed]),
        ("Animated", _yes(item.animated)),
        ("Turns to the player", _yes(item.faces_player)),
    ]
    technical += [("NPC number", _number(item.number)), ("Sprite", _number(item.sprite))]
    return Details(title, tuple(rows), tuple(technical))


def describe_map(maps: Maps, game_map: GameMap) -> Details:
    labels = maps.labels
    hidden = " (not shown)" if game_map.title_hidden and game_map.title else ""
    rows = [
        ("In-game title", (game_map.title or "None") + hidden),
        ("Music", labels.song(game_map.song)),
        ("Tileset", _tileset_name(maps, game_map.graphics)),
        ("Palette", labels.of("mapPalettes", game_map.palette)),
        ("Layer 2", _layer2(game_map)),
        ("Warp spell", "Works" if game_map.can_warp else "Blocked"),
        ("Exit spell", "Works" if game_map.can_exit else "Blocked"),
    ]
    technical = (
        ("Map number", _number(game_map.number)),
        ("Layouts", f"{_number(game_map.layout1)}, {_number(game_map.layout2)}"),
        ("Tileset, palette", f"{_number(game_map.graphics)}, {_number(game_map.palette)}"),
        ("Outside tile", _number(game_map.fill_tile)),
        ("Bytes", game_map.properties.hex(" ").upper()),
    )
    return Details(game_map.name, tuple(rows), technical)


def describe_tile(tile: int, flags: TileFlags) -> Details:
    walking = {
        (True, True): "Yes, at both levels",
        (True, False): "Yes, at the upper level",
        (False, True): "Yes, at the lower level",
        (False, False): "No",
    }[flags.upper, flags.lower]
    effects = [
        name
        for name, on in (
            ("Bridge", flags.bridge),
            ("Save point", flags.save_point),
            ("Door", flags.door),
            ("Hurts the party", flags.damage),
            ("Hides characters on the lower level", flags.hides_sprite),
            ("Hides feet", flags.hides_feet),
            ("Goes back to the last map", flags.exit),
            ("Can be reached across, like a counter", flags.through),
            ("Random battles", flags.battles),
            ("Runs a door or event", flags.trigger),
        )
        if on
    ]
    rows = (("Can be walked on", walking), ("Effects", "\n".join(effects) or "None"))
    return Details(
        f"Tile {tile}", rows, (("Tile", _number(tile)), ("Flags", flags.raw.hex(" ").upper()))
    )


def _tileset_name(maps: Maps, graphics: int) -> str:
    layout = maps.session.schema.tables["mapProperties"].layout["assembly"]["graphics"]
    return maps.labels.of(layout["stringTable"], graphics)


def _layer2(game_map: GameMap) -> str:
    if game_map.layer2 is None:
        return "None"
    motion = game_map.layer2_motion
    if not motion & 0xC0:
        text = "Stays still"
    elif not motion & 0x06:
        text = f"Drifts, view moving {_SCROLL[motion >> 4 & 3]}"
    else:
        text = {1: "Moves at half speed", 2: "Moves with layer 1", 3: "Moves at double speed"}[
            motion >> 6
        ]
    return text + (", see-through" if game_map.translucent else "")


def _yes(value: bool) -> str:
    return "Yes" if value else "No"


def _number(value: int) -> str:
    return f"{value} (${value:02X})"
