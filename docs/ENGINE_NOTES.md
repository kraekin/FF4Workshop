# Engine notes

Facts about the US 1.1 ROM that shape the editor. Add to this file when something is
proven, and say how it was proven.

- **ROM** means checked against the bytes of the 1.1 ROM.
- **Code** means read in the disassembly's source, not yet seen running.

## Address warning

The `@xxxx` labels in the disassembly's source are **not** US 1.1 addresses. Early
routines happen to match, but later ones do not. Find a routine by searching the ROM for
its bytes. The data ranges in `vanilla/ff4-en-rip.json` have matched 1.1 everywhere
tested so far.

## ROM

| Fact | Value | Source |
|---|---|---|
| Size and mapping | 1 MB, LoROM, no copier header | ROM |
| CRC32 | `23084FCD` | ROM |
| SHA-1 | `41A74EB369A7A91815529EF99AB1B20E2BDF3E26` | ROM |
| Checksum | `7728`, correct in the header | ROM |
| Save RAM | 8 KB, four 2 KB slots | ROM header, code |

## Free space after each table

Source: ROM. This is the unused filler between the end of the table and the next one.

| Table | Used | Free |
|---|---|---|
| Map triggers | 4,895 | 0 |
| Map dialogue | 31,995 | 5 |
| NPC placement | 5,096 | 24 |
| NPC scripts | 1,683 | 109 |
| Overworld layout | 16,085 | 171 |
| Map layouts | 96,761 | 359 |
| Event dialogue, main bank | 31,265 | 479 |
| Event dialogue, second bank | 9,872 | 1,136 |
| Event scripts | 25,739 | 2,421 |
| Battle dialogue | 2,968 | 244 |

One byte does follow the triggers, but it holds `$80` instead of filler, so leave it alone.

## Routines and table reads in 1.1

Source: ROM. Found by searching banks `$00`-`$03` for long-addressed instructions.

| What | Address |
|---|---|
| Start-up loop, load menu call | `$00:8040` |
| New game setup | `$00:8290` |
| New game runs event `$10` | `$00:8081` |
| Load map | `$00:8313` |
| Run event (event number in A) | `$00:DF63` |
| Trigger pointer reads | `$00:9953`, `$9959`, `$9A34`, `$9A3A` |
| Trigger record reads | 17 places, `$00:96C3` to `$00:9ABD` |
| NPC placement pointer reads | `$00:BEA9`, `$BEAF` |
| NPC placement record reads | 9 places, `$00:BE6F` to `$00:BF66` |
| Event script pointer reads | `$00:DF6C`, `$DF73` |
| Event script reads | 9 places, `$00:DF89` to `$00:E2D6` |
| Map layout pointer reads | `$00:FC4E`, `$FC54`, `$FC62`, `$FC68` |

The search can miss reads through pointers in RAM. Repeat it across all code banks, and
check for indirect reads, before moving a table.

## Map layouts

- 32 by 32 tiles. A byte below `$80` is one tile. A byte with the top bit set is a run:
  the tile, then the run length minus one. (ROM, code)
- **Original layouts overrun.** 191 of the 308 non-empty layouts unpack to 1 to 4 tiles
  too many. The excess equals the number of 256-tile runs in every layout. The likely
  cause is an original tool that counted a full run as 255. (ROM)
- The game stops after 32 rows, so the extra tiles are never used. (Code)
- In four layouts (`$53`, `$CF`, `$DF`, `$12E`) a 256-tile run comes before other tiles,
  so everything after it is probably one tile right of where it was meant to be. Show
  these exactly as the game does.
- The loader finds a layout's length from the **next** pointer, so pointer order matters
  if layouts are moved. (Code)
- Tile numbers use 7 bits, so a tileset holds 128 tiles.

## Table layouts

Source: ROM, from rebuilding all 165 stored tables. The code confirms the points marked so.

- Text, map and record formats in the disassembly's definitions match 1.1, apart from the
  fixes listed in `CORRECTIONS` in `tools/import_schema.py`.
- Trigger scripts and NPC scripts also find their end from the next pointer. The game
  steps back from it to the last `$FF`. (Code)
- World map rows end with `$FF`. In the overworld, tiles `$00`, `$10`, `$20` and `$30`
  each stand for four tiles.
- 204 NPC lists serve 384 maps, so maps share them. Show this before editing one.
- Original dialogue is not packed as tightly as it could be. Repacking the event dialogue
  would save 1,708 bytes.
- Monster 74 and monster 159 have one unused byte after their record.
- Monster script commands `$E8`-`$EF` all take a parameter. The definitions stopped at
  `$EE`. (Code)
- In a monster status condition, byte 2 picks the status group and byte 3 is a one-byte
  mask. (Code)

## Palettes

Each map palette set has 8 rows of 8 colours. The loader also copies the **following**
set into colours 8-15 of each row. (Code)

## Triggers

- 979 records of 5 bytes. The third byte is the type: `$FE` chest, `$FF` event, otherwise
  a destination. Values `$FB`-`$FD` are the world maps. (ROM, code)
- **A map's chests must come first in its list.** A chest's number is the map's first
  chest number plus its position in the list. (Code)
- **The search for doors and events has no end marker.** Stepping on a trigger tile with
  no record reads on through the table. The editor must block this. (Code)
- Destinations are 8-bit. The current world decides whether they mean maps 0-255 or
  256 and up. (Code)

## Engine limits

More ROM space does not raise these.

| Thing | Limit | Original use |
|---|---|---|
| Events | 256, one-byte number | 255 have a script |
| Chests, overworld side | 256 | 242 |
| Chests, underground and moon | 256 | 161 |
| Event switches | 256 | Not counted yet |
| NPC switches | 512 | Not counted yet |
| Field maps | 384 pointers | 383 property records |
| NPCs on one map | Not confirmed | At most 12 |
| Items | 256 | Not counted yet |

Open question: chest numbers stored in the map properties run slightly ahead of a plain
count from map `$A7` onward. Explain this before M6 renumbers anything.

## Saves and starting the game

- A slot is 2 KB, copied to and from `$1000`-`$17FF`. It holds the party, switches,
  chests, NPC switches, inventory, spells, map, position and vehicles. (Code)
- The checksum is at slot offset `$7FC`, and the marker `$1BE4` at `$7FE`. (Code)
- After loading a save the game goes straight to loading the current map. New game instead
  calls the event runner with a chosen event number. Both are what "Test here" needs. (Code)

| RAM | Meaning |
|---|---|
| `$1700` | 0 overworld, 1 underground, 2 moon, 3 field map |
| `$1701` | World, or high bit of the map number |
| `$1702` | Map number |
| `$1705` | Facing: 0 up, 1 right, 2 down, 3 left |
| `$1706`, `$1707` | X, Y |
| `$1280` | Event switches |
| `$12A0` | Chest switches |
| `$12E0` | NPC switches |

## References

| Source | Version studied | Use |
|---|---|---|
| [everything8215/ff4](https://github.com/everything8215/ff4) | `a360e2e` | GPL-3.0. Definitions may be adapted, with credit. |
| [pinkpuff/ff4kster](https://github.com/pinkpuff/ff4kster) | `9bc4adf` | No license. Use as a source of facts only, copy no code or config files. |
