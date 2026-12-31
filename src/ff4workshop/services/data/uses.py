"""Where each item, spell, shop and party member is found in the game."""

from operator import is_

from ff4workshop.codecs.monster import unpack_monster
from ff4workshop.codecs.script import ScriptCodec
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import (
    ATTACK,
    AUTO,
    BATTLE,
    COMMAND,
    GROUP,
    INN,
    ITEM,
    MEMBER,
    MONSTER,
    SHOP,
    SOLO,
    SPELL,
    WORLD_GROUP,
    DataRef,
)
from ff4workshop.model.maps import Chest, Npc
from ff4workshop.services.data.battle_books import BattleBooks
from ff4workshop.services.data.catalog import LAST_UNNAMED, SPELLS, Catalog
from ff4workshop.services.data.magic import MagicLists
from ff4workshop.services.data.members import MEMBERS, Members
from ff4workshop.services.data.shops import SHOPS, Shops
from ff4workshop.services.data.summons import ITEMS, taught
from ff4workshop.services.events import Events
from ff4workshop.services.monster_numbers import monster_numbers, own_part, step_lists
from ff4workshop.services.use import Use

_SOURCES = (
    "mapProperties", "mapTriggers1", "mapTriggers2", "npcProperties", "npcScript",
    "triggerScript", "eventScript", "moreEvents", "mapLayouts1", "mapLayouts2", "worldTriggers",
    "eventNames", "npcNames", "itemNames", "spellNames", "attackNames", "monsterName",
    "battleCommandNames", "npcGraphicsProperties", "spriteNames", "mapTitle", "characterNames",
    "autoBattleScript",
    "shopProperties", "CharInitEquip", "characterBattleCommands", "CharProp", "monsterItems",
    "monsterProperties", "monsterScript", "monsterAction", "monsterActionMoon",
    "weaponArmorProperties", "spellListInitial", "spellListLearned", "classSpellLists",
    "itemRules", "battleProperties", "battleGroup", "battleGroupWorld", "mapBattle", "worldBattle",
    "mapBattleProbability", "worldBattleProbability", "monsterLists", "autoBattle", "soloBattle",
    "soloBattleMember", "summonItems",
)  # fmt: skip
_GEAR_PLACES = (0, 1, 2, 3, 5)
"""The items in a record of starting gear. The others are numbers of arrows."""
_JOIN_COMMAND = 0xE7
_SHOPS, _CHESTS, _EVENTS, _START, _MONSTERS, _ASKS = (
    "Sold in", "In chests", "Given or taken by events", "Equipped from the start",
    "Monsters have it", "Asked for by events",
)  # fmt: skip
_LEARNS, _TAUGHT, _CASTS, _USED_BY = "Learned by", "Taught by", "Cast by", "Used by monsters"
_HAS, _OPENS, _JOINS = "Commands of", "Opened by", "Joins in"
_ASLEEP = "Nights at this price"
_BY_ITSELF = "In battles that run by themselves"
_BATTLES, _RANDOM, _STORY, _SPECIAL, _MAPS = (
    "In these battles", "Random battles", "In events and chests", "Special rules", "On these maps",
)  # fmt: skip
_GROUPS = {
    ITEM: (_SHOPS, _CHESTS, _EVENTS, _MONSTERS, _START, _ASKS, _BY_ITSELF),
    SPELL: (_LEARNS, _TAUGHT, _CASTS, _USED_BY, _BY_ITSELF),
    ATTACK: (_CASTS, _USED_BY, _BY_ITSELF),
    COMMAND: (_HAS, _BY_ITSELF),
    SHOP: (_OPENS,),
    MEMBER: (_JOINS,),
    INN: (_ASLEEP,),
    MONSTER: (_BATTLES,),
    BATTLE: (_RANDOM, _STORY, _SPECIAL),
}
Found = dict[str, tuple[Use, ...]]


class DataUses:
    def __init__(
        self, events: Events, catalog: Catalog, shops: Shops, members: Members, magic: MagicLists,
        fights: BattleBooks,
    ) -> None:  # fmt: skip
        self._events = events
        self._maps = events.maps
        self._session = catalog.session
        self._catalog = catalog
        self._shops = shops
        self._members = members
        self._magic = magic
        self._fights = fights
        self._read_from: tuple = ()
        self._uses: dict[tuple[DataRef, str], dict[Use, None]] = {}

    def of(self, ref: DataRef) -> Found:
        """The uses of a thing by kind. Kinds without any are left out."""
        source = tuple(self._session.entries(key) for key in _SOURCES)
        if not self._read_from or not all(map(is_, source, self._read_from)):
            self._look_up()
            self._read_from = source
        found = {
            title: tuple(self._uses.get((ref, title), ())) for title in _GROUPS.get(ref.kind, ())
        }
        if ref.kind == BATTLE:
            places = self._fights.places.of_battle(ref.index)
            found[_RANDOM] = tuple(use for use in places if use.data)
            found[_STORY] = tuple(use for use in places if not use.data)
        elif ref.kind in (GROUP, WORLD_GROUP):
            found[_MAPS] = tuple(self._fights.places.of_group(ref))
        elif ref.kind in (AUTO, SOLO):
            found[_BATTLES] = (self._battle_use(self._fights.encounters.special(ref)),)
        return {title: uses for title, uses in found.items() if uses}

    def _add(self, kind: str, index: int, title: str, use: Use) -> None:
        self._uses.setdefault((DataRef(kind, index), title), {})[use] = None

    def _look_up(self) -> None:
        self._uses = {}
        for shop in range(SHOPS):
            use = Use(self._shops.name(shop), data=DataRef(SHOP, shop))
            for item in self._shops.goods(shop):
                self._add(ITEM, item, _SHOPS, use)
        for who in range(MEMBERS):
            self._add_member(who)
        weapons = self._session.entries("weaponArmorProperties")
        for item in range(1, 0x60):
            self._add_cast(
                weapons[item][3], Use(self._catalog.item(item), data=DataRef(ITEM, item))
            )
        for item in ITEMS:
            use = Use(self._catalog.item(item), data=DataRef(ITEM, item))
            self._add(SPELL, taught(self._session, item), _TAUGHT, use)
        self._add_monsters()
        self._add_places()

    def _add_cast(self, attack: int, use: Use, title: str = _CASTS) -> None:
        if 0 < attack <= LAST_UNNAMED:
            self._add(SPELL if attack < SPELLS else ATTACK, attack, title, use)

    # Party members

    def _add_member(self, who: int) -> None:
        ref, name = DataRef(MEMBER, who), self._catalog.member(who)
        gear = self._session.entries("CharInitEquip")[who]
        for place in _GEAR_PLACES:
            if gear[place]:
                self._add(ITEM, gear[place], _START, Use(name, data=ref))
        for command in self._members.commands(who):
            self._add(COMMAND, command, _HAS, Use(name, data=ref))
        for number in self._magic.of_class(self._members.job(who)):
            if number is None:
                continue
            for spell in self._magic.initial(number):
                self._add(SPELL, spell, _LEARNS, Use(f"{name}, from the start", data=ref))
            for level, spell in self._magic.learned(number):
                self._add(SPELL, spell, _LEARNS, Use(f"{name}, level {level}", data=ref))

    # Monsters

    def _add_monsters(self) -> None:
        """What monsters carry and do, and the battles they are in."""
        records = self._session.entries("monsterProperties")
        items = self._session.entries("monsterItems")
        actions = [self._attacks(table) for table in ("monsterAction", "monsterActionMoon")]
        places = self._fights.places
        for monster in monster_numbers(self._session):
            record = unpack_monster(records[monster])
            use = Use(self._catalog.monster(monster), data=DataRef(MONSTER, monster))
            first = own_part(self._session, "monsterItems", monster).start
            carried = items[first + (record[7] & 0x3F)]
            # Without a chance to drop anything, the first one can still be stolen.
            for item in set(carried if record[7] >> 6 else carried[:1]) - {0}:
                self._add(ITEM, item, _MONSTERS, use)
            for number in step_lists(self._session, monster):
                for moon in places.lists(monster):
                    for attack in actions[moon].get(number, ()):
                        self._add_cast(attack, use, _USED_BY)
            for battle in places.battles_of(monster):
                self._add(MONSTER, monster, _BATTLES, self._battle_use(battle))
        for kind in (AUTO, SOLO):
            for ref, name, _ in self._fights.listed(kind):
                battle = self._fights.encounters.special(ref)
                self._add(BATTLE, battle, _SPECIAL, Use(name, data=ref))
        for ref, name, _ in self._fights.listed(AUTO):
            for thing in self._fights.encounters.used_by_itself(ref.index):
                self._add(thing.kind, thing.index, _BY_ITSELF, Use(name, data=ref))

    def _battle_use(self, battle: int) -> Use:
        """A battle, with the first place where it happens."""
        name = self._fights.battles.name(battle)
        found = self._fights.places.of_battle(battle)
        more = f" and {len(found) - 1} more" if len(found) > 1 else ""
        where = f": {found[0].text}{more}" if found else ""
        return Use(f"{name}{where}", data=DataRef(BATTLE, battle))

    def _attacks(self, table: str) -> dict[int, list[int]]:
        codec = ScriptCodec(self._session.schema, "monsterAction")
        entries, result = self._session.entries(table), {}
        for index in range(len(entries)):
            try:
                commands = codec.decode(entries[index])
            except DataError:
                continue
            result[index] = [command.data[0] for command in commands if command.key == "attack"]
        return result

    # Maps and events

    def _add_places(self) -> None:
        ran: set[int] = set()
        for number in self._maps.numbers:
            if not self._maps.is_used(number):
                continue
            game_map, where = self._maps.get(number), self._maps.name(number)
            for thing in game_map.objects:
                if isinstance(thing, Chest) and thing.item:
                    guarded = ", guarded" if thing.battle is not None else ""
                    use = Use(where + guarded, (number, thing.x, thing.y))
                    self._add(ITEM, thing.item, _CHESTS, use)
            for script in self._events.on_map(game_map):
                source = script.source
                for clause in script.clauses:
                    what = script.name if isinstance(source, Npc) else clause.event_name
                    use = Use(f"{what}, {where}", (number, source.x, source.y), clause.event)
                    self._follow(clause.event, number, use)
                    ran.add(clause.event)
        for event in set(self._events.numbers) - ran:
            self._follow(event, None, Use(self._events.name(event), event=event))

    def _follow(self, event: int, number: int | None, use: Use) -> None:
        for _, command, _ in self._events.flow(event, number) if event else ():
            data = command.data
            if command.key == "item":
                self._add(ITEM, data[1], _EVENTS, use)
            elif command.key == "itemSelect":
                self._add(ITEM, data[1], _ASKS, use)
            elif command.key == "shop":
                self._add(SHOP, data[1], _OPENS, use)
            elif command.key == "inn":
                self._add(INN, data[1], _ASLEEP, use)
            elif command.key == "spell":
                self._add(SPELL, data[2], _TAUGHT, use)
            elif command.key == "characterParty" and data[0] == _JOIN_COMMAND:
                self._add(MEMBER, data[1] - 1, _JOINS, use)
