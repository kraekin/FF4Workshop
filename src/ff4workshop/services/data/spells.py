"""Spells, the attacks of monsters, and the commands that characters choose in a battle."""

from ff4workshop.model.data_refs import COMMAND, SPELL, DataRef
from ff4workshop.model.texts import TextRef
from ff4workshop.services.data.catalog import FIRST_ATTACK, LAST_ATTACK, SPELLS, Catalog
from ff4workshop.services.data.effects import TARGETS, Effects
from ff4workshop.services.data.forms import CHOICE, NUMBER, Entry, Forms, Records, Section
from ff4workshop.services.data.items import Items

_TABLE = "attackProperties"
FIRST_CALL, LAST_CALL = 0x31, 0x3F
_ASURA, _BAHAMUT = 0x3E, 0x3F
_FIRST_CALLED = 0x4D
_NOT_IN_BATTLE = 0x7E
"""The effect of calling itself, which only shows the monster."""
_MENU_SPELLS = range(0x0E, 0x1C)
TARGETED, DISABLED, DELAYED, NAMED_COMMANDS = 26, 30, 35, 30
_SLOW = 0x80


def called_by(spell: int) -> tuple[int, ...]:
    """The attacks that a monster makes when it is called. (GetSummonAttack)"""
    if not FIRST_CALL <= spell <= LAST_CALL:
        return ()
    if spell == _BAHAMUT:
        return (0x5D,)
    first = spell - FIRST_CALL + _FIRST_CALLED
    return (first, first + 1, first + 2) if spell == _ASURA else (first,)


class Spells:
    def __init__(self, catalog: Catalog, items: Items, effects: Effects) -> None:
        self._session = catalog.session
        self._catalog = catalog
        self._items = items
        self._effects = effects

    # Spells and attacks

    def sections(self, ref: DataRef) -> list[Section]:
        if ref.kind == COMMAND:
            return self._command(ref.index)
        spell = ref.index
        forms = Forms(self._session, ref, "spell" if ref.kind == SPELL else "attack")
        note = ""
        if spell in _MENU_SPELLS:
            note = "What it does outside of battle cannot be changed."
        elif ref.kind == SPELL and not called_by(spell):
            note = "It can only be used in battle, and this cannot be changed."
        elif spell > LAST_ATTACK:
            note = "The game has no place for a name of this attack."
        name = self._name(spell, forms)
        result = [Section("General", tuple(name), note)]
        if attacks := called_by(spell) if ref.kind == SPELL else ():
            choose = self._effects.choosing(forms, _TABLE, spell)
            result.append(Section("Calling it", (self._call_cost(forms, spell, attacks), *choose)))
            for number, attack in enumerate(attacks, 1):
                title = "What it does" if len(attacks) == 1 else f"What it does, {number} of 3"
                note = "Asura does one of three things at random." if number == 1 < len(attacks) \
                    else ""  # fmt: skip
                result += self._effects.sections(
                    forms, _TABLE, attack, title, note, magic=True, called=spell
                )
            return result
        return result + self._effects.sections(forms, _TABLE, spell, "What it does", magic=True)

    def _name(self, spell: int, forms: Forms) -> list[Entry]:
        if spell < SPELLS:
            ref = TextRef("spellNames", spell)
            return [self._items.name(ref, forms), self._items.icon(ref, forms)]
        if spell > LAST_ATTACK:
            return []
        return [self._items.name(TextRef("attackNames", spell - FIRST_ATTACK), forms)]

    def _call_cost(self, forms: Forms, spell: int, attacks: tuple[int, ...]) -> Entry:
        """The list of spells shows one number, and the battle takes another. Keep them equal."""

        def change(value: int) -> None:
            with forms.step("mp"):
                for index in (spell, *attacks):
                    forms.write(_TABLE, index, "mpCost", value)

        return Entry("MP", NUMBER, lambda: forms.read(_TABLE, spell, "mpCost"), change, most=127)

    # Commands

    def _command(self, index: int) -> list[Section]:
        forms = Forms(self._session, DataRef(COMMAND, index), "command")
        name = self._items.name(TextRef("battleCommandNames", index), forms)
        entries = [name]
        if index < TARGETED:
            targets = tuple(enumerate(TARGETS))
            entries.append(forms.choice("Target", "commandTarget", index, "target", targets))
        entries.append(self._delay(forms, index))
        # The same bits as for spells, in the first two bytes of the conditions.
        stopped = forms.flags("Cannot be used with", "commandDisabled", index, "status",
                              self._effects.conditions)  # fmt: skip
        note = "What a command does cannot be changed, only the settings below."
        return [Section("General", tuple(entries), note), Section("Status", (stopped,))]

    def _delay(self, forms: Forms, index: int) -> Entry:
        choices = [(0, "At once"), (1, "After one turn")]
        choices += [(n, f"After 1/{n} of a turn") for n in range(2, 11)]
        choices += [(_SLOW | n, f"After {n} turns") for n in range(2, 11)]
        now = self._session.entries("commandDelay")[index][0]
        if now not in dict(choices):
            choices.append((now, f"Other ({now})"))

        def change(value: int) -> None:
            with forms.step("delay"):
                self._session.set_entry("commandDelay", index, bytes((value,)))

        return Entry(
            "Acts",
            CHOICE,
            lambda: self._session.entries("commandDelay")[index][0],
            change,
            tuple(choices),
            tip="A turn is shorter for a fast character",
        )

    def records(self, ref: DataRef) -> Records:
        index = ref.index
        if ref.kind == COMMAND:
            tables = (("battleCommandNames", NAMED_COMMANDS), ("commandTarget", TARGETED),
                      ("commandDelay", DELAYED), ("commandDisabled", DISABLED))  # fmt: skip
            places = [(table, index) for table, count in tables if index < count]
            return Records(Forms(self._session, ref, "command"), places)
        name = [("spellNames", index) if index < SPELLS else ("attackNames", index - FIRST_ATTACK)]
        if index > LAST_ATTACK:
            name = []
        attacks = called_by(index) if ref.kind == SPELL else ()
        places = [*name, *((_TABLE, i) for i in (index, *attacks))]
        share = self._effects.share(_TABLE, "element")
        return Records(Forms(self._session, ref, "spell"), places, (share,))
