"""Names for sounds and instruments. The user can give others."""

from ff4workshop.model.scripts import ENDLESS_SOUNDS
from ff4workshop.rom.space import SAMPLE_COUNT
from ff4workshop.services.labels import Labels
from ff4workshop.services.sound.memory import OWN_SAMPLE

_INSTRUMENTS = (
    "Strings", "Electric piano", "Reed", "Harp", "Organ", "Trumpet", "Flute", "Marimba", "Bass",
    "Timpani", "Choir", "Snare drum", "Bass drum", "Drum, sharp", "Drum, dull", "Cymbal",
    "Hi-hat", "Hand drum, high", "Shaker", "Hand drum, low", "Samba drum", "Samba whistle",
)  # fmt: skip
"""Ours, by how they sound and what songs do with them. The game has only numbers."""
assert len(_INSTRUMENTS) == SAMPLE_COUNT


def instrument_name(labels: Labels, number: int) -> str:
    """Instruments are counted from 1."""
    if own := labels.own("sampleNames", number):
        return own
    if number <= SAMPLE_COUNT:
        return _INSTRUMENTS[number - 1]
    return f"New instrument {number - SAMPLE_COUNT}"


def effect_instrument_name(number: int) -> str:
    """The small ones that are always there for sound effects."""
    return f"Tone {number + 1}" if number < OWN_SAMPLE else f"The song's instrument {number - 63}"


def sound_name(labels: Labels, number: int) -> str:
    """A sound with its number, which is all that the game knows about it."""
    own = labels.own("soundNames", number)
    endless = ", never ends" if number in ENDLESS_SOUNDS else ""
    return f"{number}  {own}" if own else f"{number}{endless}"
