"""The original cutscenes, written down as cutscenes of the editor.

What happens in them comes from the everything8215/ff4 disassembly (field/special.asm, GPL-3.0),
and from watching the game's own code. The game only plays these if somebody changes them. Until
then it has its own program for each.
"""

from functools import cache

from ff4workshop.model.cutscene import Cutscene
from ff4workshop.services.cutscenes.originals import airships, giant, places, sea

_SCENES = airships.SCENES | sea.SCENES | giant.SCENES | places.SCENES
ORIGINALS = tuple(sorted(_SCENES))
"""The numbers of the original cutscenes that can be changed."""


@cache
def original(number: int) -> Cutscene:
    return _SCENES[number]()
