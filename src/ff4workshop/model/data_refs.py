"""Naming one item, spell, monster, battle or other thing that has a page in a window."""

from dataclasses import dataclass

ITEM, RULE = "item", "rule"
SPELL, ATTACK, COMMAND = "spell", "attack", "command"
SHOP, MEMBER = "shop", "member"
MONSTER = "monster"
BATTLE, GROUP, WORLD_GROUP = "battle", "group", "world group"
"""A battle, and the lists that the random battles are chosen from."""
AUTO, SOLO = "auto", "solo"
"""Battles that run by themselves, and those with a part of the party."""
INN, TERRAIN, SPEED = "inn", "terrain", "speed"
"""The price of a night, the battle backgrounds of the world maps, and how fast the party goes."""

LOOK, SWING, USED = "look", "swing", "used"
"""How an attack looks, a weapon that hits, and an item that is used."""
ANIMATIONS = (LOOK, SWING, USED)


@dataclass(frozen=True, order=True)
class DataRef:
    kind: str
    index: int


TILE_PICTURE, WORLD_PICTURE, MOVING_PICTURE = "tile picture", "world picture", "moving picture"
SPRITE_PICTURE, VEHICLE_PICTURE = "sprite picture", "vehicle picture"
PORTRAIT, BATTLER = "portrait", "battler"
MONSTER_PICTURE, SUMMON_PICTURE, BACKDROP = "monster picture", "summon picture", "backdrop"
SMALL_PICTURE, WEAPON_PICTURE, ATTACK_PICTURE = "small picture", "weapon picture", "attack picture"
SCREEN_PICTURE, LIGHTS = "screen picture", "lights"
PICTURES = (
    TILE_PICTURE, WORLD_PICTURE, MOVING_PICTURE, SPRITE_PICTURE, VEHICLE_PICTURE, PORTRAIT,
    BATTLER, MONSTER_PICTURE, SUMMON_PICTURE, BACKDROP, SMALL_PICTURE, WEAPON_PICTURE,
    ATTACK_PICTURE, SCREEN_PICTURE, LIGHTS,
)  # fmt: skip
"""Pages of the graphics window."""

SONG, SOUND, INSTRUMENT, MUSIC_PLACES = "song", "sound", "instrument", "music places"
"""Pages of the music window. The last are the rules for which music the program plays."""
MUSIC = (SONG, SOUND, INSTRUMENT, MUSIC_PLACES)

CUTSCENE = "cutscene"
"""A page of the window for cutscenes."""
