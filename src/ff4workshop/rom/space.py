"""How far each table can grow in the original 1 MB ROM.

A pool is one or more neighbouring tables followed by unused filler. Tables in a pool can
grow and push each other along. A table that is in no pool cannot change size.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Pool:
    name: str
    tables: tuple[str, ...]
    end: int
    """The file offset where something else begins."""


POOLS = (
    Pool("Map layouts", ("mapLayouts1", "mapLayouts2"), 0xCFE60),
    # The byte at 0xA961F is $80 rather than filler, so it is left alone.
    Pool("Chests, doors and triggers", ("mapTriggers1", "mapTriggers2"), 0xA961F),
    Pool("NPC placement", ("npcProperties",), 0x99700),
    Pool("NPC scripts", ("npcScript",), 0x9A300),
    Pool("Event scripts", ("eventScript",), 0x97000),
    Pool("Event dialogue", ("eventDialog1",), 0x88000),
    Pool("Map dialogue", ("mapDialog",), 0x90000),
    Pool("More event dialogue", ("eventDialog2",), 0x9D200),
    Pool("Battle dialogue", ("battleDialog",), 0x78000),
    Pool("Overworld map", ("worldLayout1",), 0xB4400),
)

POOL_OF = {key: pool for pool in POOLS for key in pool.tables}
