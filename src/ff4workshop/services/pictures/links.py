"""Going from things in the game to their pictures, and back."""

from ff4workshop.model.data_refs import (
    ATTACK,
    ATTACK_PICTURE,
    BATTLER,
    ITEM,
    MONSTER,
    MONSTER_PICTURE,
    MOVING_PICTURE,
    PORTRAIT,
    SPELL,
    SPRITE_PICTURE,
    SUMMON_PICTURE,
    TILE_PICTURE,
    WEAPON_PICTURE,
    WORLD_PICTURE,
    DataRef,
)
from ff4workshop.model.maps import FIRST_WORLD_MAP
from ff4workshop.services.animations.links import look_with, swing_with
from ff4workshop.services.maps import Maps
from ff4workshop.services.own_graphics import is_own_tileset
from ff4workshop.services.use import Use

_FIRST_CALL, _ASURA, _BAHAMUT = 0x31, 0x3E, 0x3F
"""The spells that call monsters. Asura has three pictures, so Bahamut's comes after those."""
_LAST_PICTURE = 16
_WEAPONS = 0x60
_NAMED = 14


class PictureLinks:
    def __init__(self, maps: Maps) -> None:
        self._maps, self._session = maps, maps.session

    def picture_of(self, ref: DataRef) -> DataRef | None:
        """The picture of something that has a page in another window."""
        index = ref.index
        if ref.kind == MONSTER:
            return DataRef(MONSTER_PICTURE, index)
        if ref.kind in (SPELL, ATTACK):
            if index == _BAHAMUT:
                return DataRef(SUMMON_PICTURE, _LAST_PICTURE)
            if _FIRST_CALL <= index <= _ASURA:
                return DataRef(SUMMON_PICTURE, index - _FIRST_CALL)
            looks = self._session.entries("attackGraphicsProperties")
            if 1 <= index <= len(looks):
                return DataRef(ATTACK_PICTURE, looks[index - 1][1])
        if ref.kind == ITEM and 0 < index < _WEAPONS:
            looks = self._session.entries("weaponAnimationProperties")[index]
            return DataRef(WEAPON_PICTURE, looks[1]) if looks != bytes(4) else None
        return None

    def home_of(self, ref: DataRef) -> Use | None:
        """Where to see or change what a picture belongs to."""
        maps, index = self._maps, ref.index
        if ref.kind == MONSTER_PICTURE:
            return Use("Show the monster", data=DataRef(MONSTER, index))
        if ref.kind == SUMMON_PICTURE:
            spell = _BAHAMUT if index == _LAST_PICTURE else min(_FIRST_CALL + index, _ASURA)
            return Use("Show the spell", data=DataRef(SPELL, spell))
        if ref.kind == ATTACK_PICTURE and (look := look_with(self._session, index)):
            return Use("Show an animation with it", data=look)
        if ref.kind == WEAPON_PICTURE and (swing := swing_with(self._session, index)):
            return Use("Show a weapon with it", data=swing)
        if ref.kind == WORLD_PICTURE:
            return Use("Show the map", place=(FIRST_WORLD_MAP + index, 0, 0))
        if ref.kind in (TILE_PICTURE, MOVING_PICTURE):
            for number in range(maps.count):
                if maps.is_used(number) and self._fits(ref, number):
                    return Use("Show a map with it", place=(number, 0, 0))
        if ref.kind == SPRITE_PICTURE:
            for number in range(maps.count):
                for npc in maps.characters(number) if maps.is_used(number) else ():
                    if npc.sprite == index:
                        return Use("Show a map with it", place=(number, npc.x, npc.y))
        return None

    def _fits(self, ref: DataRef, number: int) -> bool:
        data = self._session.entries("mapProperties")[number]
        graphics = self._maps.map_fields["graphics"].read(data)
        if ref.kind == TILE_PICTURE:
            return graphics == ref.index
        if is_own_tileset(graphics):
            return graphics == ref.index
        return graphics and self._session.entries("mapAnimationSets")[graphics][0] == ref.index

    @staticmethod
    def of_character(number: int) -> list[DataRef]:
        """The pictures of one of the party."""
        return [DataRef(kind, number) for kind in (BATTLER, PORTRAIT, SPRITE_PICTURE)]
