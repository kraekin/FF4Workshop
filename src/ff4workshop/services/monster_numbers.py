"""Which monsters there are. The original game has 224, and up to 31 can be added.

New ones have their own part of the lists that are nearly full, so a number in their record
counts from the end of the original's list. Everywhere else in the editor, the number is the
place in the whole list. The code for this is in patches/expansion.asm.
"""

from ff4workshop.codecs.monster import unpack_monster
from ff4workshop.project.session import Session
from ff4workshop.schema.tables import NEW_MONSTERS

PROPERTIES = "monsterProperties"
FIRST_NEW = 224
LAST = FIRST_NEW + NEW_MONSTERS
"""One more than the last monster can be."""


def is_new(monster: int) -> bool:
    return monster >= FIRST_NEW


def monster_numbers(session: Session) -> list[int]:
    """The monsters of the original game, and those that were added."""
    entries = session.entries(PROPERTIES)
    return [i for i in range(len(entries)) if entries[i]]


def own_part(session: Session, table: str, monster: int) -> range:
    """The part of a list that a monster can use."""
    count, more = len(session.entries(table)), session.table(table).more
    first = count - more.count if more else count
    return range(first, count) if is_new(monster) and more else range(first)


def step_lists(session: Session, monster: int) -> list[int]:
    """The numbers of all lists of steps in a monster's two scripts."""
    record = unpack_monster(session.entries(PROPERTIES)[monster])
    scripts = session.entries("monsterScript")
    first_script = own_part(session, "monsterScript", monster).start
    first = own_part(session, "monsterAction", monster).start
    numbers = [record[8]] + ([record[19]] if record[9] & 0x04 else [])
    found = []
    for number in dict.fromkeys(numbers):
        # Pairs of a condition and an action.
        found += [first + step for step in scripts[first_script + number][1:-1:2]]
    return found
