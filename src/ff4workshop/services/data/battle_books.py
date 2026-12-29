"""What the windows for monsters and battles list."""

from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import AUTO, BATTLE, GROUP, MONSTER, SOLO, WORLD_GROUP, DataRef
from ff4workshop.services.battle_places import BattlePlaces
from ff4workshop.services.data.acts import Acts
from ff4workshop.services.data.battles import BATTLES, Battles
from ff4workshop.services.data.behaviours import Behaviours
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.data.effects import Effects
from ff4workshop.services.data.encounters import Encounters
from ff4workshop.services.data.formation import Formations
from ff4workshop.services.data.forms import Section
from ff4workshop.services.data.items import Items
from ff4workshop.services.data.looks import MonsterLooks
from ff4workshop.services.data.monsters import COUNTERS, TURN, Monsters
from ff4workshop.services.data.new_monsters import NewMonsters
from ff4workshop.services.data.scripts import MonsterScripts
from ff4workshop.services.data.when import When
from ff4workshop.services.events import Events
from ff4workshop.services.monster_numbers import FIRST_NEW, is_new
from ff4workshop.services.monster_pictures import MonsterPictures

KINDS = (MONSTER, BATTLE, GROUP, WORLD_GROUP, AUTO, SOLO)
NEW = "New monsters"
USUAL, MOON, BOTH, NOWHERE = (
    "Normal attack list", "Moon attack list", "Both attack lists", "In no battle",
)  # fmt: skip
OVERWORLD, BELOW, UNUSED = "Overworld", "Underground and moon", "Not used"
_GROUP_TITLES = {
    GROUP: "Random battles in towns and dungeons", WORLD_GROUP: "Random battles on world maps",
    AUTO: "Automatic battles", SOLO: "With only some of the party",
}  # fmt: skip
_TABLES = {
    MONSTER: ("monsterProperties", "monsterExperience", "monsterGP", "monsterGraphicsProperties"),
    BATTLE: ("battleProperties",), AUTO: ("autoBattle", "autoBattleScript"),
    GROUP: ("battleGroup",), WORLD_GROUP: ("battleGroupWorld",),
    SOLO: ("soloBattle", "soloBattleMember"),
}  # fmt: skip
Named = tuple[DataRef, str, str]
"""A thing with its name and its group."""


class BattleBooks:
    def __init__(self, events: Events, catalog: Catalog, items: Items, effects: Effects) -> None:
        self._session = session = catalog.session
        self._catalog = catalog
        self.places = BattlePlaces(events)
        self.monsters = Monsters(catalog, items, effects, lambda: self.scripts.steps())
        self.scripts = MonsterScripts(
            session, self.monsters.with_script, self.places.lists, self._first_tables
        )
        acts = Acts(catalog, self.monsters.stats)
        when = When(catalog, effects.conditions)
        self.behaviours = Behaviours(
            catalog, self.monsters, self.scripts, self.places, acts, when
        )  # fmt: skip
        self.pictures = MonsterPictures(session)
        self.formations = Formations(session, self.pictures)
        self.looks = MonsterLooks(
            catalog, self.formations, self.places.battles_of,
            lambda: self._pictures_in(self.scripts.steps()),
            lambda: self._pictures_in(self.scripts.first_steps()),
        )  # fmt: skip
        self.new = NewMonsters(
            catalog, self.monsters, self.behaviours, self.looks, self.places.battles_of
        )
        self.battles = Battles(catalog, self.formations, self.behaviours)
        self.encounters = Encounters(catalog, self.battles, self.places)

    def _first_tables(self) -> dict[int, set[bool]]:
        """The scripts of the original game, with the tables of steps that they need there."""
        found: dict[int, set[bool]] = {}
        for monster in range(FIRST_NEW):
            for what in (TURN, COUNTERS):
                if (number := self.monsters.script(monster, what, original=True)) is not None:
                    found.setdefault(number, set()).update(self.places.first_lists(monster))
        return found

    def _pictures_in(self, scripts: list[bytes]) -> set[int]:
        """The pictures of bosses that these steps show."""
        found = set()
        for steps in scripts:
            try:
                found |= self.behaviours.acts.pictures(steps[:-1])
            except DataError:
                continue
        return found

    # Lists

    def listed(self, kind: str) -> list[Named]:
        if kind == MONSTER:
            return [
                (DataRef(kind, i), name, self._monster_group(i))
                for i, name in self._catalog.monsters()
            ]
        if kind == BATTLE:
            return [
                (DataRef(kind, i), self.battles.name(i), self._battle_group(i))
                for i in range(BATTLES)
            ]
        count = len(self._session.entries(_TABLES[kind][0]))
        refs = [DataRef(kind, i) for i in range(count)]
        return [(ref, self.name(ref), _GROUP_TITLES[kind]) for ref in refs]

    def name(self, ref: DataRef) -> str:
        if ref.kind in (GROUP, WORLD_GROUP):
            return self.encounters.group_name(ref)
        if ref.kind == SOLO:
            return f"Only some: {self.encounters.solo_name(ref.index)}"
        if ref.kind == AUTO:
            return f"Automatic: {self.battles.name(self.encounters.special(ref))}"
        if ref.kind == BATTLE:
            return self.battles.name(ref.index)
        return self._catalog.monster(ref.index)

    def _monster_group(self, monster: int) -> str:
        if is_new(monster):
            return NEW
        if not self.places.battles_of(monster):
            return NOWHERE
        lists = self.places.lists(monster)
        return BOTH if len(lists) > 1 else MOON if True in lists else USUAL

    def _battle_group(self, battle: int) -> str:
        if not self.places.of_battle(battle):
            return UNUSED
        return BELOW if battle >= BATTLES // 2 else OVERWORLD

    # One thing

    def sections(self, ref: DataRef) -> list[Section]:
        if ref.kind == MONSTER:
            return [
                self.looks.section(ref.index),
                *self.monsters.sections(ref.index),
                *self.behaviours.sections(ref.index),
            ]
        if ref.kind == BATTLE:
            return self.battles.sections(ref.index)
        if ref.kind == AUTO:
            return self.encounters.auto_sections(ref.index)
        if ref.kind == SOLO:
            return self.encounters.solo_sections(ref.index)
        return self.encounters.group_sections(ref)

    def technical(self, ref: DataRef) -> list[tuple[str, str]]:
        session = self._session
        rows = [("Number", f"{ref.index} (${ref.index:02X})")]
        rows += [
            (session.table(table).name, session.entries(table)[ref.index].hex(" ").upper())
            for table in _TABLES[ref.kind]
        ]
        if ref.kind == MONSTER:
            for what, title in ((TURN, "Script"), (COUNTERS, "Script when attacked")):
                number = self.monsters.script(ref.index, what)
                if number is not None:
                    data = session.entries("monsterScript")[number].hex(" ").upper()
                    rows.append((title, f"{number}: {data}"))
        return rows

    def is_changed(self, ref: DataRef) -> bool:
        if ref.kind == MONSTER:
            return (
                self.monsters.is_changed(ref.index)
                or self.looks.is_changed(ref.index)
                or self.behaviours.differs(ref.index)
            )
        if ref.kind == BATTLE:
            return self.battles.is_changed(ref.index)
        return self.encounters.is_changed(ref)

    @staticmethod
    def is_original(ref: DataRef) -> bool:
        """False for a monster that the original game does not have."""
        return ref.kind != MONSTER or not is_new(ref.index)

    def restore(self, ref: DataRef) -> None:
        if not self.is_original(ref):
            raise DataError("The original game does not have this monster")
        with self._session.step("Restore the original", ref):
            if ref.kind == MONSTER:
                self.looks.restore(ref.index)
                self.monsters.restore(ref.index)
                self.behaviours.restore(ref.index)
                self._session.join("monsterProperties")
            elif ref.kind == BATTLE:
                self.battles.restore(ref.index)
            else:
                self.encounters.restore(ref)
