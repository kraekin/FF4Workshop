"""The part of the game's memory that a save keeps: party, items, switches and position.

The rules for joining, leaving and gaining levels follow the game's own code, so that a
test party is one the game could have made. Addresses are explained in the engine notes.
"""

from collections.abc import Iterable

from ff4workshop.errors import DataError
from ff4workshop.model.maps import FIRST_WORLD_MAP, WORLD_COUNT, Facing, world_of
from ff4workshop.project.session import Session
from ff4workshop.services.data.item_rules import ItemRules
from ff4workshop.services.data.joining import (
    class_of,
    lowest_level,
    number_of,
    place_after,
    place_before,
)
from ff4workshop.services.data.levels import Levels
from ff4workshop.services.data.member_lists import GROWTH, record_of
from ff4workshop.services.extras import MOST
from ff4workshop.services.world_rules import UNDERGROUND, Vehicle

BASE = 0x1000
SIZE = 0x800
FIELD_MAP = 3
_SLOT = 0x40
_SLOTS = 5
_AWAY = 0x1140
_EVENT_SWITCHES = 0x1280
_CHEST_SWITCHES = 0x12A0
_NPC_SWITCHES = 0x12E0
_ITEMS = 0x1440
_COUNTERS = 0x14A0
"""64 bytes that the original never uses."""
_ITEM_SLOTS = 48
_NAMES = 0x1500
_SPELLS = 0x1560
_SPELL_LIST = 24
_GP = 0x16A0
_STACK_END = 0x172C
_STACK = 0x172E
_STACK_LIMIT = 0xC0
_LEADER = 0x1703
_VEHICLES = {
    Vehicle.CHOCOBO: 0x170F,
    Vehicle.BLACK_CHOCOBO: 0x1712,
    Vehicle.HOVERCRAFT: 0x1718,
    Vehicle.ENTERPRISE: 0x171C,
    Vehicle.FALCON: 0x1720,
    Vehicle.WHALE: 0x1724,
}
"""Whether each vehicle is there. Its position follows, and for the last four its world."""
_BLACK_CHOCOBO_TRIP = 0x1715
_STANDS_LAVA = {Vehicle.ENTERPRISE: 10, Vehicle.FALCON: 57}
"""The switches that say so. (CheckPlayerMoveWorld)"""
_LOADED = 0x17FB
_MARKER = 0x17FE

_NO_NEW_EQUIPMENT, _ADULT_RYDIA = 0x0C, 0x11
_BACK_ROW = 0x80


class GameState:
    def __init__(self, session: Session, data: bytes | None = None) -> None:
        self._session = session
        if data is not None and len(data) != SIZE:
            raise DataError("A saved game must be 2,048 bytes")
        self.data = bytearray(data or SIZE)
        self.high_npcs = False
        """True when NPC numbers mean 256 and up, which depends on the current map."""

    @classmethod
    def new_game(cls, session: Session) -> "GameState":
        """What the game sets up for a new game, before the first event."""
        state = cls(session)
        names = session.entries("characterNames")
        state._write(_NAMES, b"".join(names[i] for i in range(len(names))))
        state._write(_EVENT_SWITCHES, session.entries("initEventSwitch")[0][:0x20])
        state._write(_NPC_SWITCHES, session.entries("initNPCSwitch")[0][:0x40])
        state._write(0x149C, bytes((0xFE, 1, 0xFF, 1)))
        # Window colour, battle speed, message speed, and the usual buttons.
        state._write(0x16AA, bytes((0, 0x30, 2, 2, 0, 1, 2, 0, 0)))
        initial = session.entries("spellListInitial")
        for index in range(len(initial)):
            spells = initial[index].split(b"\xff")[0]
            state._write(_SPELLS + index * _SPELL_LIST, spells[:_SPELL_LIST])
        state._write(_MARKER, bytes((0xE4, 0x1B)))
        state.data[_LOADED - BASE] = 1
        return state

    def copy(self) -> "GameState":
        result = GameState(self._session, bytes(self.data))
        result.high_npcs = self.high_npcs
        return result

    # Memory

    def remember(self, address: int, value: int) -> None:
        """Set a value that has no name here."""
        self._write(address, bytes((value,)))

    def _write(self, address: int, data: bytes) -> None:
        self.data[address - BASE : address - BASE + len(data)] = data

    def _get(self, address: int, size: int = 1) -> int:
        return int.from_bytes(self.data[address - BASE : address - BASE + size], "little")

    def _set(self, address: int, value: int, size: int = 1) -> None:
        self._write(address, value.to_bytes(size, "little"))

    def _set_bit(self, address: int, number: int, on: bool) -> None:
        at, bit = address - BASE + (number >> 3), 1 << (number & 7)
        self.data[at] = self.data[at] | bit if on else self.data[at] & ~bit

    def _bit(self, address: int, number: int) -> bool:
        return bool(self.data[address - BASE + (number >> 3)] >> (number & 7) & 1)

    # Switches

    def switch(self, number: int) -> bool:
        return self._bit(_EVENT_SWITCHES, number)

    def set_switch(self, number: int, on: bool) -> None:
        self._set_bit(_EVENT_SWITCHES, number, on)

    def npc_shown(self, number: int) -> bool:
        return self._bit(_NPC_SWITCHES, number)

    def show_npc(self, number: int, on: bool) -> None:
        self._set_bit(_NPC_SWITCHES, number, on)

    def chest_opened(self, number: int) -> bool:
        return self._bit(_CHEST_SWITCHES, number)

    def counter(self, number: int) -> int:
        return self._get(_COUNTERS + number)

    def set_counter(self, number: int, value: int) -> None:
        self._set(_COUNTERS + number, min(max(value, 0), MOST))

    # Items and spells

    @property
    def items(self) -> dict[int, int]:
        found = {}
        for at in range(_ITEMS, _ITEMS + _ITEM_SLOTS * 2, 2):
            if item := self._get(at):
                found[item] = found.get(item, 0) + self._get(at + 1)
        return found

    def give_item(self, item: int, count: int | None = None) -> None:
        """Without a count, give as many as the game does: ten arrows, or one of the rest."""
        count = count or (10 if ItemRules(self._session).is_arrow(item) else 1)
        slots = range(_ITEMS, _ITEMS + _ITEM_SLOTS * 2, 2)
        free = [at for at in slots if self._get(at) == item and self._get(at + 1) < 99]
        free += [at for at in slots if not self._get(at)]
        if free:
            self._set(free[0], item)
            self._set(free[0] + 1, min(99, self._get(free[0] + 1) + count))

    def take_item(self, item: int) -> None:
        for at in range(_ITEMS, _ITEMS + _ITEM_SLOTS * 2, 2):
            if self._get(at) == item:
                self._set(at, 0, 2)
                return

    def give_spell(self, spell_list: int, spell: int) -> None:
        start = _SPELLS + spell_list * _SPELL_LIST
        for at in range(start, start + _SPELL_LIST):
            if self._get(at) in (0, spell):
                self._set(at, spell)
                return

    @property
    def gp(self) -> int:
        return self._get(_GP, 3)

    @gp.setter
    def gp(self, value: int) -> None:
        self._set(_GP, min(max(value, 0), 9_999_999), 3)

    # Party

    def _slots(self) -> Iterable[int]:
        return range(BASE, BASE + _SLOTS * _SLOT, _SLOT)

    @property
    def party(self) -> list[int]:
        """Who is in the party, as the numbers events use. Zero is an empty place."""
        return [self._get(slot) & 0x1F for slot in self._slots()]

    def levels(self) -> list[int]:
        return [self._get(slot + 2) for slot in self._slots() if self._get(slot) & 0x1F]

    def join(self, who: int) -> None:
        slot = next((slot for slot in self._slots() if not self._get(slot)), None)
        if slot is None:
            raise DataError("The party is already full")
        session, place = self._session, place_before(self._session, who - 1)
        if place is not None:
            away = _AWAY + place * _SLOT
            self._write(slot, self.data[away - BASE : away - BASE + _SLOT])
            self._write(away, bytes(_SLOT))
        lowest = lowest_level(session, who - 1)
        if place is None or not self._get(slot) & 0x1F or self._get(slot + 2) < lowest:
            record = session.entries("CharProp")[record_of(who - 1)]
            self._write(slot, record[:0x14])
            self._write(slot + 0x2D, record[0x14:0x17])
            self._write(slot + 0x30, bytes(7))
            self._write(slot + 0x37, record[0x17:0x20])
        self._set(slot, number_of(session, who - 1))
        if self._get(slot + 1) & 0x1F != class_of(session, who - 1):
            row = self._get(slot + 1) & _BACK_ROW if who != _ADULT_RYDIA else 0
            self._set(slot + 1, row | class_of(session, who - 1))
        self._heal(slot)
        if who != _NO_NEW_EQUIPMENT:
            self._write(slot + 0x30, self._session.entries("CharInitEquip")[who - 1])

    def leave(self, who: int) -> None:
        for slot in self._slots():
            if self._get(slot) & 0x1F != who:
                continue
            target = place_after(self._session, who - 1)
            if target is not None:
                away = _AWAY + target * _SLOT
                self._write(away, self.data[slot - BASE : slot - BASE + _SLOT])
                self._write(away + 3, bytes(4))
            self._set(slot, 0)
            return

    def _heal(self, slot: int) -> None:
        self._set(slot + 7, self._get(slot + 9, 2), 2)
        self._set(slot + 11, self._get(slot + 13, 2), 2)

    def set_leader(self) -> None:
        """Lead with the first character, as the game does when the leader has gone."""
        used = [i for i, who in enumerate(self.party) if who]
        if used and self._get(_LEADER) not in used:
            self._set(_LEADER, used[0])

    def lead_with(self, who: int) -> None:
        if who in self.party:
            self._set(_LEADER, self.party.index(who))

    def raise_to_level(self, level: int) -> None:
        """Bring everyone below a level up to it, with average gains."""
        for slot in self._slots():
            who = self._get(slot) & 0x1F
            if not who or GROWTH[who - 1] is None:
                continue
            while self._get(slot + 2) < min(level, 70):
                self._level_up(slot)
            self._heal(slot)

    def _level_up(self, slot: int) -> None:
        who, level = self._get(slot) & 0x1F, self._get(slot + 2)
        growth = Levels(self._session, GROWTH[who - 1]).of(level)
        needed = self._get(slot + 0x3D, 3) + growth.exp
        self._set(slot + 0x3D, needed, 3)
        self._set(slot + 0x37, max(needed, self._get(slot + 0x37, 3)), 3)
        self._set(slot + 2, level + 1)
        for i, grows in enumerate(growth.abilities):
            if grows:
                now = self._get(slot + 0x0F + i) + growth.points
                self._set(slot + 0x0F + i, min(99, max(1, now)))
        for at, most, amount in ((slot + 9, 9999, growth.hp), (slot + 13, 999, growth.mp)):
            self._set(at, min(most, self._get(at, 2) + amount + amount // 16), 2)
        self._learn(self._get(slot + 1) & 0x0F, level + 1)

    def _learn(self, job: int, level: int) -> None:
        lists = self._session.entries("classSpellLists")
        for kind, number in enumerate(lists[job] if job < len(lists) else b""):
            if number == 0xFF:
                continue
            learned = self._session.entries("spellListLearned")[number]
            for at in range(0, len(learned) - 1, 2):
                if learned[at] == 0xFF:
                    break
                if learned[at] == level and self._spell_kind(learned[at + 1]) == kind:
                    self.give_spell(number, learned[at + 1])

    def _spell_kind(self, spell: int) -> int:
        """White, black or summoning, as the game divides them."""
        if spell < ItemRules(self._session)["black"]:
            return 0
        return 2 if 0x31 <= spell < 0x42 else 1

    def make_strong(self) -> None:
        for slot in self._slots():
            if self._get(slot):
                self._set(slot + 9, 9999, 2)
                self._set(slot + 13, 999, 2)
                self._write(slot + 0x0F, bytes([99] * 5))
                self._heal(slot)

    # Position

    @property
    def map(self) -> int | None:
        """The map the party is on."""
        if self._get(0x1700) != FIELD_MAP:
            world = self._get(0x1701)
            return FIRST_WORLD_MAP + world if world < WORLD_COUNT else None
        return self._get(0x1702) + (256 if self._get(0x1701) else 0)

    @property
    def position(self) -> tuple[int, int]:
        return self._get(0x1706), self._get(0x1707)

    def place(
        self,
        number: int,
        x: int,
        y: int,
        facing: Facing = Facing.DOWN,
        way_out: Iterable[tuple[int, int, int]] = (),
    ) -> None:
        """Stand on a tile. The way out lists the maps to return to, outermost first."""
        if (world := world_of(number)) is None:
            self._write(0x1700, bytes((FIELD_MAP, number >> 8, number & 0xFF)))
        else:
            self._write(0x1700, bytes((world, world)))
        # On foot.
        self._set(0x1704, 0)
        self._write(0x1705, bytes((facing.value, x, y)))
        steps = b"".join(bytes(step) for step in way_out)[-(_STACK_LIMIT - 3) :]
        self._write(_STACK, steps.ljust(_STACK_LIMIT, b"\0"))
        self._set(_STACK_END, len(steps), 2)
        self.set_leader()

    def bring(self, vehicle: Vehicle) -> None:
        """Park a vehicle where the party stands on a world map, ready to board."""
        world, x, y = self._get(0x1701), *self.position
        for other, at in _VEHICLES.items():
            here = self._get(at + 1) == x and self._get(at + 2) == y
            if other is not vehicle and here:
                self._set(at, 0)
        at = _VEHICLES[vehicle]
        self._write(at, bytes((1, x, y)))
        if vehicle is Vehicle.BLACK_CHOCOBO:
            self._set(_BLACK_CHOCOBO_TRIP, 0)
        elif vehicle is not Vehicle.CHOCOBO:
            self._set(at + 3, world)
        if world == UNDERGROUND and vehicle in _STANDS_LAVA:
            self.set_switch(_STANDS_LAVA[vehicle], True)
