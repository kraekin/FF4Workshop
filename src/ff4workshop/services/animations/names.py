"""Plain names for what the program adds to battle animations.

The effects were named by letting the game show each of them with the same spell.
"""

PICTURES_ONLY = 0
NOTHING = 0xFF
EFFECTS = {
    0: "Only the animation", 0x1B: "The target keeps its colours",
    0x1C: "Does not come back from Wall", 1: "The animation shakes",
    2: "Its pieces fly around", 0x28: "Shown at the attacker",
    0x2E: "First at the attacker, then at the target", 0x2A: "First a blue flash",
    0x2B: "First a red flash", 0x2C: "First a yellow flash", 0x2D: "First a white flash",
    0x29: "Pieces circle around the target before and after (Cure4)",
    0x25: "Lights gather first (White)", 0x23: "Pieces fly around first (Fire3)",
    0x21: "Pieces come together first (Nuke)", 7: "The ground shakes (Quake)",
    4: "Meteors fall after it (Meteo)", 5: "Meteors fall after it (Comet)",
    0x27: "Lights cover the screen first (Big Bang)", 0x24: "Nothing at all",
    6: "Pieces fly to the attacker (Drain)", 0x22: "A wave crosses the screen (Wave)",
    0x20: "The target is torn into lines (Warp)", 3: "The background melts away (Exit)",
    0x2F: "It gets dark, then a white flash (Blk.Hole)",
}  # fmt: skip
"""What any attack can have."""
_SPECIAL = {
    0x0A: "The Imp's attack", 0x0B: "The Bomb's attack", 0x0C: "The Cockatrice's attack",
    0x0D: "The Mage's attack", 0x0E: "The Chocobo's attack", 0x0F: "Shiva's attack",
    0x10: "Indra's attack", 0x11: "The target turns to stone", 0x12: "Titan's attack",
    0x13: "The mist dragon's attack", 0x14: "The Sylphs' attack", 0x15: "Odin's attack",
    0x16: "Leviathan's attack", 0x17: "Asura's first attack", 0x18: "Asura's second attack",
    0x19: "Asura's third attack", 0x1A: "Bahamut's attack", 0x1D: "The attacker explodes",
    0x1E: "The attacker's reaction", 0x1F: "The attacker's reaction, second way",
    0x26: "The attack of Odin as a monster", 8: "At fixed places, first way",
    9: "At fixed places, second way",
}  # fmt: skip
"""These need a certain attacker, so only the attacks that have them can keep them."""
WITHOUT_SCRIPT = frozenset(
    (0x03, 0x06, 0x0A, 0x0E, 0x0F, 0x13, 0x15, 0x16, 0x20, 0x22, 0x24, 0x26, 0x2F, NOTHING)
)
"""The program shows all of these. The steps of the attack are never used."""

MOVEMENTS = (
    "Punch", "Swing, as a sword", "Swing, as a rod", "Strike with a claw", "Draw a bow",
    "Shoot an arrow", "Throw, as a shuriken", "Throw away", "Throw, and it comes back",
    "Play a harp", "Crack a whip", "Swing, as a hammer",
)  # fmt: skip


def effect_choices(now: int) -> tuple[tuple[int, str], ...]:
    found = tuple(EFFECTS.items())
    if now in EFFECTS:
        return found
    return ((now, _SPECIAL.get(now, f"Effect {now}")), *found)
