"""How the monsters of a battle share the memory for pictures.

From BossTileCountTbl, MonsterVRAMPtrs and MonsterTileLoByteTbl in btlgfx_data.asm of the
everything8215/ff4 disassembly (GPL-3.0).
"""

HALF = 256
_BIG, _SMALL = 256, 128
LAYOUTS = (
    ((_BIG, 0),),
    ((_BIG, 0), (_BIG, 1)),
    ((_SMALL, 0), (_SMALL, 0), (_SMALL, 1)),
    ((_BIG, 0), (_SMALL, 1), (_SMALL, 1)),
    ((_SMALL, 0), (_SMALL, 0), (_BIG, 1)),
    ((_SMALL, 0), (_BIG, 0), (_SMALL, 1)),
)
"""The tiles for each kind of monster, and in which half they are."""


STARTS = ((0,), (0, 256), (0, 128, 256), (0, 256, 384), (0, 128, 256), (0, 128, 384))
"""The first tile of each kind of monster."""


def drawn_from(layout: int, kind: int, second_half: bool) -> int | None:
    """Which of the monsters has the tiles that a boss is drawn with.

    A boss says itself which half it is in. That is not always the one with its own tiles.
    """
    found = STARTS[layout] if layout < len(STARTS) else ()
    if kind >= len(found):
        return None
    at = found[kind] % HALF + HALF * second_half
    return found.index(at) if at in found else None
