"""Names for all cutscenes: those of the original game, and those made in the editor.

What the original ones do comes from the everything8215/ff4 disassembly (field/special.asm,
GPL-3.0).
"""

from ff4workshop.model.cutscene import CUTSCENE_COUNT
from ff4workshop.project.session import Session

_NAMES = (
    "Red Wings intro 1", "Red Wings intro 2", "Bomb Ring 1", "Red Wings attack Damcyan",
    "Rydia calls Titan", "Sleep in a tent or cabin", "HP and MP come back", "Mist Dragon's mist",
    "Bomb Ring 2", "The prologue", "Return to the map before this one",
    "Return to the world map", "Tanks against the Red Wings 2", "The ship at Fabul",
    "The passage to the underground opens", "Leviatan attacks the ship 1",
    "Leviatan attacks the ship 2", "Leviatan attacks the ship 3",
    "A Red Wing comes to the Enterprise", "A Red Wing leaves the Enterprise",
    "Fly to the Tower of Zot", "The Enterprise lands", "Tanks against the Red Wings 1",
    "The Red Wings chase the Enterprise 1", "The Red Wings chase the Enterprise 2",
    "The walls close in 1", "The walls close in 2", "The walls close in 3",
    "Put the Enterprise near Baron", "Forget the last map for the way back",
    "The Super Cannon explodes", "The Big Whale rises 2",
    *(f"Giant of Bab-il {i}" for i in range(1, 9)),
    "Put the Enterprise near the Dwarf Castle", "The Big Whale rises 1", "The Big Whale rises 3",
    "Enter the Tower of Zot", "Leave the Tower of Zot", "The Big Whale takes off",
    "Hide the Enterprise", "Fly to or from the moon", "Fly to the moon after the Giant",
    "The CPU explodes", "The prophecy", "Look around from above", "The telescope",
    "The Big Whale returns to the sea", "Dwarf tanks attack the Tower of Bab-il",
    "The planets 1", "The planets 2, the moon leaves", "The end credits",
    "Cid jumps with a bomb",
    "The Enterprise is rescued", "Restart the game", "Turn the music down",
    "Turn the music back up",
    "Prepare the party for the final battle", "The Giant of Bab-il is destroyed",
)  # fmt: skip
CUTSCENES = len(_NAMES)
"""How many the original game has. The numbers from here on are for new ones."""
DARK_AT_THE_END = frozenset({0, 1, 4, 14, 20, 23, 24, 39, 43, 50, 64})
"""Those that leave the screen black, also for the map after them, unless a step says otherwise."""


def new_name(number: int) -> str:
    """What a cutscene of the editor is called until it has a name."""
    return f"New cutscene {number - CUTSCENES + 1}"


def title(session: Session, number: int) -> str:
    """The name of any cutscene."""
    if number < CUTSCENES:
        return _NAMES[number]
    if not is_there(session, number):
        return f"Cutscene {number}, which does not exist"
    name = session.entries("cutsceneNames")[number].decode("utf-8", "replace")
    return name or new_name(number)


def is_there(session: Session, number: int) -> bool:
    if number < CUTSCENES:
        return True
    return number < CUTSCENE_COUNT and bool(session.entries("cutscenes")[number])


def is_own(session: Session, number: int) -> bool:
    """Whether the project has the cutscene as a timeline: a new one, or a changed original."""
    return number < CUTSCENE_COUNT and bool(session.entries("cutscenes")[number])


def own_numbers(session: Session) -> list[int]:
    return [number for number, data in enumerate(session.entries("cutscenes")) if data]


def new_numbers(session: Session) -> list[int]:
    """The cutscenes that were made in the editor."""
    entries = session.entries("cutscenes")
    return [number for number in range(CUTSCENES, CUTSCENE_COUNT) if entries[number]]
