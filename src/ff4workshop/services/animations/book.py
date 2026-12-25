"""Everything that the window for battle animations lists and shows."""

from dataclasses import dataclass

from ff4workshop.codecs.record import fields
from ff4workshop.model.data_refs import LOOK, SWING, USED, DataRef
from ff4workshop.services.animations.library import CASTING, EFFECT, LOOKS, Library
from ff4workshop.services.animations.links import (
    ASURA,
    BAHAMUT,
    FIRST_CALL,
    FIRST_CALLED,
    ITEM_LOOKS,
    LAST_CALLED,
    called_attack,
    calling_spell,
    has_look,
    is_used,
)
from ff4workshop.services.animations.links import WEAPONS as BLADES
from ff4workshop.services.animations.names import WITHOUT_SCRIPT
from ff4workshop.services.animations.page_forms import (
    SOUNDS,
    SWINGS,
    SWUNG,
    AnimationForms,
)
from ff4workshop.services.animations.stage import Scene
from ff4workshop.services.animations.steps import Steps
from ff4workshop.services.data.books import Row
from ff4workshop.services.data.catalog import (
    FIRST_ATTACK,
    FIRST_USABLE,
    LAST_ATTACK,
    LAST_UNNAMED,
    LAST_USABLE,
    Catalog,
)
from ff4workshop.services.data.forms import Section
from ff4workshop.services.pictures.book import PictureBook

SPELLS, CALLED, ATTACKS, WEAPONS, ITEMS = GROUPS = (
    "Spells", "Called monsters", "Monsters' attacks", "Weapons", "Used items",
)  # fmt: skip
_LAST_WHITE = 24
_CAST_WHITE, _CAST_BLACK, _CALL = 0xC2, 0xC3, 0xC4
_ANY_BOW, _ANY_ARROW = 0x4D, 0x54
_AT_ALLIES = (1, 2, 3)


@dataclass(frozen=True)
class AnimationPage:
    ref: DataRef
    name: str
    group: str
    attack: int | None
    """The attack whose look is shown. None for a weapon that hits."""
    script: int | None
    """The script that it shows, if it has one that can be changed."""
    sections: tuple[Section, ...]
    scenes: tuple[tuple[str, Scene], ...]
    casting: int | None = None
    """What the attacker does before it, for spells."""


class AnimationBook:
    def __init__(self, catalog: Catalog, pictures: PictureBook) -> None:
        self.session = catalog.session
        self.library = Library(self.session)
        self.pictures = pictures
        self._catalog = catalog
        self.labels = catalog.labels
        self._forms = AnimationForms(self)

    # The list

    def name(self, ref: DataRef) -> str:
        catalog, index = self._catalog, ref.index
        if ref.kind != LOOK:
            return catalog.item(index) if index else "Bare hands"
        if FIRST_CALLED <= index <= LAST_CALLED:
            name = catalog.spell(spell := calling_spell(index))
            return f"{name} (attack {index - called_attack(ASURA) + 1})" if spell == ASURA else name
        if index > LAST_ATTACK:
            return dict(catalog.monster_attacks())[index]
        name = catalog.spell(index)
        # Some items use spells that share their name with a called monster.
        return f"{name} (as an item)" if FIRST_CALL <= index <= BAHAMUT else name

    @staticmethod
    def _group(ref: DataRef) -> str:
        if ref.kind != LOOK:
            return WEAPONS if ref.kind == SWING else ITEMS
        if ref.index < FIRST_ATTACK:
            return SPELLS
        return CALLED if FIRST_CALLED <= ref.index <= LAST_CALLED else ATTACKS

    def refs(self) -> list[DataRef]:
        session = self.session
        looks = [i for i in range(1, LAST_UNNAMED + 1) if has_look(session, i)]
        used = [i for i in range(len(session.entries(ITEM_LOOKS))) if is_used(session, i)]
        parts = (LOOK, looks), (SWING, range(BLADES)), (USED, used)
        return [DataRef(kind, i) for kind, numbers in parts for i in numbers]

    def rows(self) -> list[Row]:
        rows = [Row(r, self.name(r), self._group(r), self.is_changed(r)) for r in self.refs()]
        return sorted(rows, key=lambda row: GROUPS.index(row.group))

    @staticmethod
    def groups() -> tuple[str, ...]:
        return GROUPS

    # What changed

    def _places(self, ref: DataRef) -> list[tuple[str, int]]:
        if ref.kind == LOOK:
            return [(LOOKS, ref.index - 1), (SOUNDS, ref.index - 1)]
        return [(SWINGS if ref.kind == SWING else ITEM_LOOKS, ref.index)]

    def is_changed(self, ref: DataRef) -> bool:
        for table, index in self._places(ref):
            now, before = self.session.entries(table), self.session.original(table)
            if now is not before and now[index] != before[index]:
                return True
        if ref.kind == USED and (attack := self._shown_by(ref.index)):
            return self.is_changed(DataRef(LOOK, attack))
        if ref.kind != LOOK:
            return False
        script = self._script(ref.index)
        return script is not None and self.library.is_changed(script)

    def _shown_by(self, item: int) -> int | None:
        """The attack that a used item looks like. Its page shows that attack too."""
        shown = self.session.entries(ITEM_LOOKS)[item][0]
        return shown if shown and shown not in SWUNG else None

    def restore(self, ref: DataRef) -> None:
        old = self.library.script_of(ref.index) if ref.kind == LOOK else None
        with self.session.step("Restore the original", ref):
            for table, index in self._places(ref):
                before = self.session.original(table)[index]
                if self.session.entries(table)[index] != before:
                    self.session.set_entry(table, index, before)
            if ref.kind == USED and (attack := self._shown_by(ref.index)):
                self.restore(DataRef(LOOK, attack))
            if ref.kind != LOOK:
                return
            if (script := self._script(ref.index)) is not None:
                self.library.restore(script, ref)
            is_own = old not in (None, script) and old >= len(CASTING)
            if is_own and not self.library.users(old):
                self.library.clear(old, ref)

    def technical(self, ref: DataRef) -> list[tuple[str, str]]:
        rows = [
            (self.session.table(table).name, self.session.entries(table)[index].hex(" ").upper())
            for table, index in self._places(ref)
        ]
        page = self.page(ref)
        return [*rows, ("Script", str(page.script))] if page.script is not None else rows

    # A page

    def _script(self, attack: int) -> int | None:
        if self.library.look(attack)[EFFECT] in WITHOUT_SCRIPT:
            return None
        return self.library.script_of(attack)

    def page(self, ref: DataRef) -> AnimationPage:
        name, group = self.name(ref), self._group(ref)
        if ref.kind == SWING:
            return AnimationPage(ref, name, group, None, None, (self._forms.swing(ref),),
                                 self._swings(ref.index))  # fmt: skip
        if ref.kind == USED:
            attack = self._shown_by(ref.index)
            sections = [self._forms.used(ref)]
            scenes = self._used(ref.index)
        else:
            attack, sections, scenes = ref.index, [], self._scenes(ref.index)
        script = None
        if attack is not None:
            script = self._script(attack)
            sections.append(self._forms.look(ref, attack))
            if script is not None:
                sections.append(self._forms.settings(ref, script))
        casting = None
        if ref.kind == LOOK and group == SPELLS:
            casting = _CAST_WHITE if ref.index <= _LAST_WHITE else _CAST_BLACK
        return AnimationPage(ref, name, group, attack, script, tuple(sections), scenes, casting)

    def steps(self, page: AnimationPage, *, over_party: bool = False) -> Steps:
        """The steps, with left and right as they are over a monster or the party."""
        palettes = self._forms.palettes()
        return Steps(self.library, page.script, page.ref, palettes, over_party)

    def shared_with(self, script: int, attack: int | None) -> list[str]:
        """What else shows a script."""
        others = [
            DataRef(LOOK, i) for i in self.library.users(script)
            if i != attack and has_look(self.session, i) and self._script(i) is not None
        ]  # fmt: skip
        own = self.name(DataRef(LOOK, attack)) if attack else ""
        names = [
            f"{name} ({self._group(ref).lower()})" if name == own else name
            for ref, name in ((ref, self.name(ref)) for ref in others)
        ]
        return [*names, *CASTING[script : script + 1]]

    def is_shared(self, page: AnimationPage) -> bool:
        return page.script is not None and bool(self.shared_with(page.script, page.attack))

    # Scenes

    def _scenes(self, attack: int) -> tuple[tuple[str, Scene], ...]:
        if FIRST_CALLED <= attack <= LAST_CALLED:
            return (("Called by the party", Scene.attack(attack, casting=_CALL, everyone=True)),)
        ways = {
            (monster, there, everyone): (
                f"{'A monster' if monster else 'The party'} on {_whom(there, everyone)}",
                Scene.attack(attack, from_monster=monster, at_monsters=there, everyone=everyone),
            )
            for monster in (False, True) for there in (True, False) for everyone in (False, True)
        }  # fmt: skip
        monster = attack >= FIRST_ATTACK
        records = self.session.entries("attackProperties")
        at_allies = attack < len(records) and self._helps("attackProperties", attack)
        first = [(monster, monster == at_allies, everyone) for everyone in (False, True)]
        order = [*first, *(way for way in ways if way not in first)]
        return tuple(ways[way] for way in order)

    def _helps(self, table: str, index: int) -> bool:
        """True for something that is meant for the own side."""
        target = fields(self.session.table(table).layout)["target"]
        return target.read(self.session.entries(table)[index]) in _AT_ALLIES

    def _used(self, item: int) -> tuple[tuple[str, Scene], ...]:
        scenes = (
            ("Used on one monster", Scene.item(item)),
            ("Used on one of the party", Scene.item(item, at_monsters=False)),
        )
        usable = FIRST_USABLE <= item <= LAST_USABLE
        helps = usable and self._helps("itemConsumable", item - FIRST_USABLE)
        return scenes[::-1] if helps else scenes

    def _swings(self, item: int) -> tuple[tuple[str, Scene], ...]:
        rules = self._catalog.rules
        right, left = item, 0
        if item and rules.is_bow(item):
            right, left = _ANY_ARROW, item
        elif item and rules.is_arrow(item):
            left = _ANY_BOW
        return (("Hit a monster", Scene.weapon(right, left)),)


def _whom(monsters: bool, everyone: bool) -> str:
    if everyone:
        return "all monsters" if monsters else "the whole party"
    return "one monster" if monsters else "one of the party"
