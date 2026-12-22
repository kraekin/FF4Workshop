"""Names for the cutscenes that are programmed into the game.

What each one does comes from the everything8215/ff4 disassembly (field/special.asm, GPL-3.0).
"""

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


def cutscene_name(number: int) -> str:
    return _NAMES[number] if number < CUTSCENES else f"Number {number}, which does not exist"
