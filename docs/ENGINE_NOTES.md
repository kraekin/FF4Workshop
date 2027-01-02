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
| Battle messages | 711 | 195 |
| Item descriptions | 371 | 98 |
| Names of conditions | 123 | 69 |
| Map names | 1,231 | 0 |

One byte does follow the triggers, but it holds `$80` instead of filler, so leave it alone.
Map names are followed by one `$FF`. The 396 bytes from `$A9AF0` on are map names of the Japanese game, such
as "cave" and seven floors of the Lunar Subterrane, which the shorter English list did not cover. (ROM)
The moon map is followed by the data for the view through the telescope, at `$B6B80`. (Disassembly)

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

The full list, with battle dialogue and all text, is in `patches/expansion.asm`. Reads
through a bank number in RAM were searched for as well (every `lda #bank` that is stored).
Only the layout loader and the battle dialogue routine work that way.

## The expanded ROM

Source: ROM, and the game's code run in the simulator (`tests/test_expansion.py`).

- Banks `$20`-`$3F` hold the moved tables. The old places are filled with `$FF`, and no code
  in the tests ever reads them. The map is at the top of `patches/expansion.asm`.
- Some of the old places are used again: for monsters' own pictures and for cutscenes.
- World layouts have a bank each: `$32`, `$33` and `$34`. World triggers are in `$2B`.
- Map names are in `$35`. Three reads change, at `$00:B630`, `$B640` and `$B66B`.
- Triggers, NPC placement and event scripts only needed a new bank number in each read.
- `$DD` says which text is read: 0 map, 1 event, 2 more event. The patch adds 3 for event
  dialogue 256-511 and 4 for map dialogue of maps 256 and up, so each half has a bank.
- Text is found by `$00:B17F` (map), `$B1C8`, `$B1E1` and `$B1FA` (event), and read a byte at
  a time by `$00:B2BE`.
- Battle dialogue is copied by `$02:C903`, 128 bytes at a time. Pointers are CPU addresses.
- The new layout lookup uses `$2C + 2 * (number / 128)` as the bank, and always copies 1,024
  bytes, so layouts can be in any order and 255 and 127 are safe.
- A trigger tile without a record makes the search run on past the table. No such tile
  can be walked to from any door on the original maps, so this should never show. (Path search)
- **3 MB:** the size byte is `$0C`, as for 4 MB, because it knows only powers of two. The checksum
  counts the third megabyte twice. Banks `$40`-`$5F` do not show the hardware registers, so code whose
  data bank is there cannot write to `$21xx` or `$43xx`.
- An NPC script that is only `$FF` breaks the script routine at `$00:F03F` when run, in the
  original ROM too: it copies without end. 45 numbers are like that, and 32 of them are
  placed on maps. Never make one for a character that can be talked to.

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
- The loader is at `$00:FC32`, with the layout number in A. It copies the packed bytes to
  `$7F:4400` and unpacks them to `$7F:5C71`, 256 bytes for each row. Run in the simulator,
  it gives the same tiles as the editor for all 308 layouts. (Code, simulator)
- The length is worked out from the next pointer, within 32 KB. The last number of each half
  (255 and 127) has no safe next pointer, so do not use it in the 1 MB ROM. (Code)
- The longest packed layout is 863 bytes, and one can never need more than 1,024. (ROM)
- 307 layouts are used, and 78 by more than one layer. Layout 35, plain black, is layer 2
  of 126 maps. 45 layouts are layer 1 of one map and layer 2 of another. Free numbers: 46 in
  the first half, 7 in the second. (ROM)

## Table layouts

Source: ROM, from rebuilding every stored table. The code confirms the points marked so.

- Text, map and record formats in the disassembly's definitions match 1.1, apart from the
  fixes listed in `CORRECTIONS` in `tools/import_schema.py`.
- Trigger scripts and NPC scripts also find their end from the next pointer. The game
  steps back from it to the last `$FF`. (Code)
- World map rows end with `$FF`. See World maps. In the overworld, tiles `$00`, `$10`, `$20` and `$30`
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
set into colours 8-15 of each row. (Code) Own sets of the project have a second half of their
own, so that the order of the sets does not matter.

Row 0 is replaced by the text window's palette, so map tiles can only use rows 1-7. The
colour behind everything is black. (Code)

## Drawing a map

All from the code, checked by rendering all 361 used maps.

- Order, back to front: layer 2 back tiles, layer 1 back tiles, characters, layer 2 front
  tiles, layer 1 front tiles. Bit 13 of a tile word means front.
- Map property byte 9 bit 0 makes layer 2 see-through: half of it and half of what is
  behind. Where nothing is behind, it is drawn in full.
- Water in the tileset Overworld Cave is on layer 2. Tile `$6D` of layer 1 is a hole, and all 11 maps
  with more than a few of it have layer 2 full of tile `$00`. Over another layer 2 it shows no water.
  The party is on the lower level there, so it needs stairs to get on land. (All maps, tile properties)
- Layer 2 drifts by itself when byte 9 has any of `$C0` set and none of `$06`. Bits `$30`
  are the way the picture moves: up, right, down, left. Speeds `$40`, `$80`, `$C0` are one
  pixel every 8, 2 and 1 refreshes. Table at `HorzMoveRateTbl` in the disassembly. (Code)
- With `$06` set it follows layer 1 at half (`$40`), the same (`$80`) or double (`$C0`)
  speed. `$04` alone is sideways only and `$02` alone up and down only. No map uses those.
- A tileset is four blocks of 128 words, one for each corner. Bits 0-9 graphic, 10-12
  colours, 13 front, 14 and 15 mirrored. Tile properties are two bytes for each tile.
- The game always loads 384 graphics tiles (288 for the 4bpp sets 0 and 15), and reads
  past the end of shorter sets into the next one.
- Tilesets fill their unused places with one tile, often in colours that its pieces do not have on
  maps. Of the 3,197 pieces that maps show, all have the colours of the first tile that is there
  at most 4 times. (Counted over all maps)
- The game puts some tiles on a map by itself: 111 is an open door (`GetDoorTiles`), 119 an open chest
  (`GetTreasureTiles`), and event command `$D5` looks for tile 96 and puts 100 to 103 there. An editor
  must not see them as unused. (Code)
- Tiles 288-303 are animated: 4 groups of 4 tiles, 4 frames, 8 screen refreshes each.
  `mapAnimationSets` picks the frames for each tileset.
- Tileset 14's water is made by turning one pixel row of tiles 67-70 every 2 refreshes, in
  the order of `caveWaterRows`.
- Tilesets 8, 10 and 11 (tower) and 9 (underground) pulse colours instead. Tileset 9 uses
  other colours with palette 15.
- **What it takes to put tilesets together:** in 14 of the 16 tilesets, tiles show at most 7 rows of
  colours with 7 colours each, so any one of them fits into an empty tileset without a difference that can
  be seen. Tilesets 0 and 15 have pieces with up to 13 colours. (ROM, `test_tile_taking.py`)
- **Own tilesets and colours** (`patches/graphics.asm`, only in the 3 MB ROM) have numbers from 32 on.
  Map bytes 2 and 3 have room for that: the game uses all 8 bits of the tileset, and 64 is the most, as it
  multiplies the number by 4 in 8 bits. `$0FDD` holds the tileset. It is read at `$00:840E` (properties),
  `$8428` (tiles), `$8840` and `$8876` (cave water), and `$15:B088` (graphics), `$C420` and `$C456` (lights),
  `$CB07` (moving pieces). Colours are read at `$15:C209` and `$C210`, and `$C4A0` asks for set 15.
- A list says which original each own one acts like: that decides water, lights and 3 or 4 bits.
  Proven by `tests/test_own_graphics_game.py`: a copy of each of the 16 fills the video memory as its original
  does, also after a door and after a battle has loaded its own graphics.
- Cave water rewrites pieces 67 to 74 from the graphics of set 14, not only the 4 that flow.
- Map titles of `$79` and up are past the end of the title table.
- Map numbers 27, 179, 180, 184, 187, 191, 221, 248-255, 297-299, 349-351 and 382 have no
  layout, so they are free to use.

## Characters

All from the code.

- Sprites below `$11` have 32 tiles, below `$30` 16, below `$46` 8, the rest 4. They are
  drawn 4 pixels above their tile.
- Sprites below `$0E` use a fixed palette from `playerPaletteNumbers`. Others use the
  palettes chosen by the map.
- Bit 3 of a tile's second flag byte hides the lower half of a character on it.
- An NPC script is a list of clauses, each a set of switch conditions, `$FF` and an event
  number. The dialogue lines this character can say follow the last clause.
- Event command `$EE n` says the character's line n, and `$EF n` the map's line n.
- On maps 256 and up, NPC, battle and show/hide numbers get 256 added.

- **Own sprites** (`patches/graphics.asm`, only in the 3 MB ROM) have numbers 128 to 191, and 32 tiles each in
  banks `$54` and `$55`. The game loads the picture at `$00:C0D3`, decides how it moves at `$BEEA` and its colours
  at `$BF2A`. It still needs X there for the colours of the map. Lists at `$40:E080` and `$40:E0C0` give both for
  own ones. Each character has room for 32 tiles in the video memory, also if its sprite has only 16.
- Tiles 16 to 31 are poses that only events show: 16 looks down, 20 raises a hand, 24 a hand up high,
  28 lies on the ground. Proven by `tests/test_own_sprites_game.py`, where copies of 18 sprites of all kinds
  look the same on 14 pictures, and copies of 5 also when an event gives them.
- **Own battle backgrounds** (`patches/graphics.asm`, only in the 3 MB ROM) have numbers 17 to 31. A battle keeps
  its background in `$1802`: `$1F` number, `$20` other colours, `$40` cave with water (the battle then takes
  background 7), `$80` magnetic. A map has only 4 bits for the number, and the two above them (`$30` of its first
  byte) are used at `$00:8216`, so a list at `$40:E100` has the own background of each map. `$00:874B`, at the
  start of a battle, puts it into `$1802` and keeps `$20` and `$80`. It leaves the final battle (16) alone. The six
  kinds of ground on the world maps are whole bytes for `$1802`, so they can have any number.
  The lists for layouts, other colours, colours and darkness are copied to bank `$40` and read there. Darkness is
  how many steps a spell makes the background darker: 6, and 31 for the final one. `$02:91E0` loads the 40 pieces
  from bank `$41`. The screen is off at that time. The usual colours of a background have its number, so the other
  colours of the original ones moved to 32 to 37. Proven in the simulator: copies of backgrounds 0 to 14 give the
  same pieces, arrangement and colours in video memory, with both sets of colours
  (`tests/test_own_backdrops_game.py`).

Found for M6. Facts marked "simulator" were seen with the game's own code running.

- A placement is 4 bytes: number, X, Y, and look (facing, speed, palette and flags). A
  number of 0 ends the list. The number decides the sprite, whether the character is there
  at the start, and the talk script, so those are the same everywhere it is used. (Code)
- Several maps can use one list of characters. 336 of the 384 lists are used by a map. That
  leaves 39 free below 256 and 9 above. (ROM)
- Free character numbers, with no map or event using them: 124, 126, 146 and 255 on the
  overworld side, and 22 on the other side. (ROM)
- The number of characters on a map is at `$08FE`, followed by their data. (Code, simulator)
- Event 0 in a character or trigger script is skipped, so nothing happens. (Code)
- Event or line number 255 in a script breaks the search for its end, and a script that is
  only `$FF` breaks when the character is talked to. (Code)

## Triggers

- 979 records of 5 bytes. The third byte is the type: `$FE` chest, `$FF` event, otherwise
  a destination. Values `$FB`-`$FD` are the world maps. (ROM, code)
- **A map's chests must come first in its list.** A chest's number is the map's first
  chest number plus its position in the list. (Code)
- Chest contents: `$40` means a battle (448 plus the low 5 bits, plus 32 on maps 256 and
  up) and then an item. Otherwise `$80` means an item. Otherwise it is GP, times 10 or
  1000. Items `$54`-`$5F` are given ten at a time. (Code)
- Opening a chest swaps tile `$78` for `$77`. On any other tile there is only the sound, so
  the chest is hidden. Tile `$78` is a chest in tilesets 1, 2, 5, 6, 7 and 9-14 only. (Code,
  ROM)
- In byte 3 of a chest, the game never reads `$20`, nor the low 5 bits without a battle, but
  several originals set them. (Code) Guarded chests are stored as `$C0` and the battle. 1,000 GP is
  stored in both ways, `$81` and `$64`. (ROM)
- Byte 12 of a map's properties is its first chest number, kept at `$0FE7`. The number of
  chests, the next map's byte 12 minus this one, is at `$0711`. (Code, simulator)
- The last map number of each side, 255 and 382, cannot have chests. (Code)
- An event trigger holds the number of a trigger script, not of an event. 167 of the 256
  scripts are empty and free to use. The table ends at `0x97617`, and filler follows up to
  `0x97660`. (ROM, simulator)
- Most tilesets have pairs of tiles that look the same, one that runs things and one that
  does not. The editor swaps them when things are added or removed. (ROM)
- No door can lead to a map number whose low byte is `$FB` or more. (Code)
- 22 map numbers have no layout: 27, 179, 180, 184, 187, 191, 221, 248-255, 297-299, 349-351
  and 382. Most can become new rooms. (ROM)
- The game runs four trigger scripts by itself: 45 and 47 all the time while the Enterprise is in the air
  over the overworld and the underground, 82 when the Big Whale lands, and 84 when it is boarded. No tile
  uses them in the original. (Code, simulator)

## Events

Source: ROM and code, and edited events run in the simulator (`tests/test_events_game.py`).

- Run event is `$00:DF63`, its step runner `$00:E01A`. Trigger scripts run at `$00:EFA5`,
  character scripts at `$00:F03F`. Both test switches with `$00:F165`.
- Commands below `$DB` are 1 byte long, the others 2, except `$E2` (3) and `$FE` (5).
  `$EB times length` repeats the bytes after it, at most 64. 0 times means 256.
- A script tests its choices in order. `$FE n` wants switch n on, a plain n wants it off, and
  `$FF event` ends a choice. After its last choice, a character's script has the numbers of
  its lines, found by searching backward for `$FF`. The number of conditions has no limit.
- **Events from 256 on (2 MB only).** `$FD $FD` before `$FF n` means event n + 256. The
  original never has it. The patch enters the runner at `$00:DF6A` with 16 bits in `$3D`.
- After a question, "Yes" goes on to the first `$FF` and "No" starts after it. The game looks
  for that `$FF` byte by byte, also after a refused inn or a wrong item, so no command
  behind one may contain 255. `step_editing.check` refuses it.
- One walk is one tile at every speed, through walls and people. A jump goes two tiles left
  or right, or stays when facing up or down. The same character twice in one group moves
  only once. The party's first step is lost if `$06D5` is 0; a real trigger sets it to 1.
- Actions 0-3 walk, 4-7 face (up, right, down, left), 8 shows or hides, 9 jumps, `$A` spins,
  `$B` jumps and spins, `$C`-`$F` are poses, only for sprites 0-13. For the party, 8 hides,
  9 shows, `$A`-`$D` are poses, `$E` switches walking without turning, `$F` spinning.
- `$FE map x y flags`: rooms have the facing in the top bits of x, `$80` is map + 256 and `$20`
  is no wipe. On worlds, `$40` hides the party and the low 5 bits are the vehicle.
- **After an event moves a character, the party can walk through them and not talk to them.**
  A walk or jump clears their place in the map of characters at `$7F:4C00`, and nothing sets
  it again. Action 8 does when it shows someone, so using it twice repairs it. Characters
  that wander repair it with their next step. (Code, `tests/test_scenes_game.py`)
- There are 70 songs, 0 to 69. The game does not check the number: a higher one reads past
  the table at `$06:F21D` and freezes the game. (ROM, user test)
- **12 of the 128 sounds never end:** 47, 50, 60, 70, 71, 80, 81, 84, 94, 96, 125 and 127. Their
  scripts in the sound chip (pointers at `$FD00`) jump back. Sound 0 has no script and stops them,
  and so do any other sound and a song that is not playing already. (`tests/test_opcodes.py`, user test)
- The table of commands `$D0`-`$FE` is at `$00:E2E6`. Only `$EB` (handled before it) and `$FC` have
  no code. The editor has a form for all others, and reads the same lengths as the game.
  (`tests/test_opcodes.py`)
- **No event runs because a map is entered, and none runs beside the player.** Only 6 places call
  "run event" and 4 call "run trigger script", and none is in the map loading code. A trigger
  tile does not run when the party arrives on it, only after coming from a tile without one
  (`$D6`, `$00:99FE`). The game puts tiles right after an entrance, with a switch to run once.
- `$F9` tints and `$DB` are switches: the same command again undoes them. `$F4` and `$F5` only
  work when the next map loads. `$DD` waits forever if the character is not in the party,
  and `$E7` if the party is full.
- Events run by the program: 16 (new game), 118 (stepping on a save point), 119 (tent), 120 (cabin),
  134 (Exit), 135 (Warp), 198 (passage to the underground), 219 (an item left out of the US game)
  and 251 (Sight). Trigger scripts run by it: 82 (`$00:A633`, the Big Whale lands) and 84
  (`$00:A0DB`, boarding it). It tests 45 and 47 (`$00:9B52`, `$9B5E`) all the time while the
  Enterprise flies over the overworld and the underground. Event switches it reads: 10, 14,
  20, 48, 50, 54, 57, 61, 62, 66, 86 and 225. Only 225 is on when a game starts.
- Trigger script 255 and character script 511 cannot be used: the pointer after them is
  data. Only events 64, 75 and 76 are free in the 1 MB ROM.

## New steps, weather and screen changes (2 MB only)

Source: code, and the patch `patches/extras.asm` run in the simulator (`tests/test_extras_game.py`,
`test_staging_game.py`, `test_weather_game.py`). The patch is only in ROMs that use some of it.

- `$FC` has no code in the original. With the patch, the next byte is one of 13 new commands
  (`codecs/extras.py`). No value of them may be 255. An if skips by a number of bytes in two parts of 7 bits.
- **The game needs the upper half of A to be 0** in the event runner, because it uses `tax` while A
  has 8 bits. Every routine of the patch ends with `%clean()` for that.
- `$E0` = 1 tells the main loop that an event is over (`$00:DFA9`). An event that was run by
  another one must not set it. `$09D3` is the place in the event. Up to 8 events can wait.
- **224 bytes of the saved game are free:** `$1320`-`$133F`, `$14A0`-`$14FF`, `$1554`-`$155F`,
  `$1698`-`$169F`, `$16BF`-`$16FF` and `$17F0`-`$17FA`. No code names them, and in 200 million
  instructions of play and tests only the clearing at power-on and our test start wrote there.
  The 64 counters are at `$14A0`.
- The start clears `$7E` and `$7F`. `$7F:B30A`-`$7F:BFFF` is free. The patch uses it from `$B400` on.
- Room scrolling is `$00:F4D7`, that of world maps `$00:F3AB`. The camera sees the tiles from 7 left and 7
  above its own, 16 by 14 of them. (`tests/test_staging_game.py`)
- Pictures of the characters on a map are at `$4200` in the picture memory, `$200` words each. Piece `$1F0` is free
  and has the bubbles. Objects 0-3 are free. The party is in objects 92, 93, 124 and 125.
- Someone who joins again has another number: 10 and 12 are Tellah (4), 11 Cecil (1), 13 Yang (7),
  15 and 20 Kain (2), 16 Rosa (6) and 17 Rydia (3). An if looks for all of them.
- **Layer 3 only has the windows,** so the weather is there, with pieces at `$6000` and a map at
  `$6800`. The interrupt at `$00:9260` switches back to the window: dialogue from line `$14` to
  `8 * $DF + $14`, the item list from `$8F`. `$7F` counts the interrupts of a picture.
- Cutscenes 10 and 11 and command `$D3` go from a room to a world map without loading a room, so a camera that
  is away has to be forgotten there. (`test_leaving_a_room_while_the_camera_is_away`)
- New weather starts with black colours. Fog only works out its colours in every 8th picture, and showed
  as a white flash with those of the snow before that. (User test, `test_no_flash_when_the_weather_changes`)
- `$15:C8E5` sets layer 3 only once, at the start (`$2109` = `$29`, `$210C` = 2). So whoever changes it
  has to put it back: in menus, on world maps (`$212D` = 1), and in the next room.
- Bit 0 of byte 9 of the map properties makes layer 2 see-through. 29 original maps have it. Fog needs what
  does that, and only map 108 would look different, as it is the only one with layer 2 in front.
  (All 29 drawn with and without it)
- Places in the ROM: code at `$13:8000`, bubbles `$13:9200`, one byte for each map `$13:9500`, rain `$15:8000`,
  snow `$0E:E900`, fog `$0E:A700`. Tables that the expanded ROM has moved were there.

## Cutscenes
Found in the loading code. The player was proven in the simulator, which compares every screen
of it with the preview (`tests/test_cutscenes_game.py`).

- Command `$FD` calls `$00:C17C`, which uses a table of 65 addresses at `$00:C195`. Each cutscene
  of the original game is a small program. It does not check the number: 65 and up run whatever
  comes after the table.
- 36 of them fly over a world map (0, 1, 3, 4, 14-24, 31-39, 41-45, 47, 48, 51, 53, 54, 59, 64),
  9 are effects on a map (2, 5-8, 12, 30, 49, 58), 6 fill the screen (9, 50, 52, 55-57), and 14 only
  change something (10, 11, 13, 25-29, 40, 46, 60-63).

**The player for new cutscenes** (`patches/cutscenes.asm`, only in the 2 MB ROM, and only if the
project has cutscenes)
- Five bytes at `$00:C17F` jump to it, at `$20:8300`. It must end before `$20:9000`.
- `$20:A000` has 256 addresses, 256 banks, the tables for the zoom at `$20:A300`, and the pictures of
  the objects. `$FFFF` means a cutscene as in the original game.
  Numbers from 65 without a cutscene do nothing.
- The cutscenes are wherever there is room: `CUTSCENES` in `rom/space.py`. Except for the first, those
  are places that the expanded ROM no longer uses. The form is explained in
  `services/cutscenes/compiling.py`. While it reads commands, the data bank is the one of the
  cutscene. All these banks (`$00`-`$3F`) have the same variables and hardware registers below `$8000`.
- It moves things by adding a speed in 1/256 pixel on every screen. `legs.py` counts the same way.
- Afterwards it puts back `$0600`-`$06FF`, `$0DDB`-`$0FDA` (colours and tile properties), `$7F4800`-`$7F4BFF` and
  `$1700`-`$1707`, which it keeps at `$7FA000`-`$7FA7FF`. Its variables are at `$7FAC00`-`$7FB309`.
  Nothing in the disassembly uses `$7FA000`-`$7FBFFF`.
- A second block of its code is at `$20:F600`.
- It has 16 steps from one zoom level of the game to the next, because whole levels can be seen to jump
  when they change slowly. It works out the size of every line itself, in two lists at `$7FA800` and
  `$7FAA00`, and sets `$AD` so that the game's own interrupt finds the list. Half a list is done on each
  screen, so a step takes two. `tests/test_cutscenes_game.py` compares every line with the preview.
- It turns on the faster reading of banks `$80` and up (`$420D`) while it runs, from `$A0:8300`. The
  sample with 20 ships needs at most 94% of the time of a screen.
- Colours of characters on a map (`$0DDB`-`$0EDA`) are only loaded when a map opens, and
  not when it is drawn again after a cutscene.

**The original cutscenes** (`services/cutscenes/originals/`, compared with the game's own programs in
the simulator, in `tests/test_originals_game.py`)
- 40 of them can be rebuilt as timelines. The others are the flying of the Lunar Whale (32, 45, 47, 48)
  and the tent or cabin (5). These have settings instead.
- Sight and the dwarven bread (51, `$00:C710`) show the world straight from above. `$AD` goes from `$20` to `$78`,
  and all lines get the size `$AD` * 8, so from 1 to 3.75 times. The disassembly says 2 to 7.5, but the
  registers of the console show the half of it.
- What still differs: pictures of propellers, explosions and lights change with a clock (`$7A`) that runs
  on from the map before, so they can be one picture further. Places of explosions are random. Places
  in circles differ by up to 5 pixels, because the game calculates them more roughly.
- Where they play is in `BEFORE` in `tests/original_game.py`, from the steps of the events. 33 to 41, 53
  and 64 follow each other in the events 157, 158, 230 and 231.
- After a battle (`BattleSub`, `$00:86F8`), the first cutscene of Mist (4) goes on in the dark. The battle has
  replaced the map, its graphics, colours and hardware registers, so our player loads all of them again.
  `tests/test_cutscene_places_game.py` plays a real battle for this.
- The party's colours are only loaded with a map. If a cutscene has replaced them and its map stays, our
  player loads them when the game draws the party again (`$15:B311`), not before, because
  objects of the cutscene are still on the screen until then.
- Leviatan rises between the two halves of the whirlpool: the front half is in front of him.

**The cutscenes without a timeline** (`services/cutscenes/setting_list.py` has all 73 values with
their places in the ROM)
Read in the 1.1 code. Then each value was changed alone, and the game's own program was played in the
simulator to see that this cutscene, and no other one, became different (`tests/test_cutscene_films.py`).

- Who plays them: 5 the events 119 and 120; 9 `$15` (21); 10 135; 11 134; 13 82; 25-27 27; 28 124; 29 129, 132, 149, 167
  and 253; 32 157; 40 139; 45 233; 46 140; 47 234; 48 230; 50 100 and 158; 52 253; 55-57 and 63 231; 61 and 62
  7, 131 and 253. Nothing plays 60.
- The times to get bright or dark are masks for the clock, so only 1, 2, 4, 8, 16 or 32 screens for a step are possible.
- The prologue (9) scrolls layer 3 only between two lines: the interrupt of dialogue windows changes `$2112`
  at the top and the bottom of the window. Sprites are not seen there, so the moons must be at Y 84 or lower.
- The prophecy (50) adds 2 to `$20` for each screen (`$00:C5AB`), and a line is done at 256. Other speeds need more
  bytes, so they use 8 bytes of our own at `$00:FD40`. Bank `$00` has 651 empty bytes from `$FD31` on, in both sizes.
  The editor also uses `$FD50` (stars), `$FD60` and `$FE00` (joining, see Party).
- **Stars** of the telescope (`$00:C41F`) and the flights (`$00:A360`): 124 on each screen, from a list of 256 places (the
  random numbers), going on where the last screen ended. So each is seen on about every other screen. If
  the loop is cut short, each star is seen more seldom and blinks. So 14 bytes at `$00:FD50` hide those of the
  list above a number instead (`test_fewer_stars_twinkle_as_before`).
- The picture of the Earth (`$7E8000`-`$7EFFFF`) is made by 55 only, and 56 uses it again. Without 55 before it, the
  Earth is a ring. So "Test in the game" plays one second of 55 before 56.
- The planets are at an angle of 512 steps, and move on by adding a negative number, against the clock.
- The credits (57) turn all stars in each step, and a step takes as many screens as it needs: 3 with 80 stars.
  With 5 stars they take about a third of the time. Counted from the cycles of each instruction and its reads and
  writes (6 or 8 clocks): 957,000 clocks for a step, of 346,888 in a screen after the interrupt. It is about 10,700
  instructions in a screen, which `film.py` uses.
- The credits never end. The song after The End is at 0x9F011.
- The flights of the Big Whale (32, 45, 47, 48): the small moon or Earth is made of sprites, and the large one
  is mode 7 and always in the middle. 47 flies to the moon from the Earth, and back from the moon.
- 26 and 27 only move layer 2. Layer 1 is still hidden by 25.
- 28 puts the Enterprise on the overworld, and 40 in the underground. Both programs have the same length,
  so each can do either.
- 63 gives one character (`$0B`, Cecil) 1 HP, and all others 0 HP and the state `$80` (swoon).

**What the game does by itself**
- Its routines need the high byte of A to be 0.
- `$CA` = 2 fades the picture in during the interrupt. `$CA` = 1 makes the next map load fade in.
- Going to a map opens the picture with the brightness in `$80`, which some original cutscenes leave at
  0 (0, 1, 4, 14, 20, 23, 24, 39, 43, 50, 64). So the map stays black, unless the last byte of the step has bit `$20` (which sets `$CA`), or a
  "Fade the screen" step (`$DA`) follows, as in the opening. (`$00:EEDF`, simulator)
- Explosions make the first 32 sprites large, and change every 8 screens, in 4 steps. If switch
  `$56` is on (`$128A` bit 6), their pictures are not loaded.
- Shaking moves the picture by 1 pixel to the left or right at random.
- A background is shown one line later than sprites.
- A world map in memory is 64 by 64 tiles, of which 31 are left of and above the camera. On
  the moon, `$7F5C71`-`$7F9C70` is used to unpack it.
- Explosions (`$DDED` starts them, `$DE2F` moves them on): how many times 4 (`$0ACF`), the row of colours
  (`$0ACD`), the other look (`$0ACE`), in a ring (`$C7`), the place (`$0AD4`, `$0AD5`), and how far they spread
  across and down (`$0AD0`, `$0AD1`, a higher number is narrower). A long one has the stages
  0, 1, 2, 3, 2, 3, 2, 3 (`_00e1b4`). Their places have 8 bits, so those at the edge come back at the other side.
  Our player knows the high bytes as well, and takes away the parts that are not on the screen
  (`Edges` in `patches/cutscenes.asm`, `test_explosions_leave_the_screen_with_the_map`).
- A colour over the map is taken away from its colours: `$2131` = `$83`, `$212D` = 0, and `$2132` gets the
  strength (`$81`) and which of red, green and blue to lower (`$83`, `$20`, `$40`, `$80`). It stays until `$E7A6` or
  the next map. After the second Bomb Ring, an event ends it.
- This strength must be written right after the wait for the next screen. In the middle of a picture, a few
  lines without it can be seen.
- On a map with rooms, the sprite tiles `$20`-`$19F` are the characters of the map. Only the party
  (`$00`-`$1F`) and what is from `$1A0` on (explosions, fire, water, whirlpool, tent) can be shown there.
- After a step that goes to a map, nobody is drawn until the next step that waits.
- The colours of the one who is seen as the party: the subroutine `$15:C881` finds the member, and
  `$15:B2FA` has the row for each character.
- Sound orders in `$1E00`, sent with `$04:8004`: `$85` fades the music out, `$87` lowers it to half of its volume, `$89` brings it
  back. They change the volume by `$70`, `$38` and `$38` in each step of the sound program, of `$FFFF`.
- Layer 2 of a map with rooms follows `$5E` and `$60` instead of its own way if `$C9` is 1 (crushing corridor, 25-27),
  and `$212C` without its first bit hides layer 1.
- Vehicles that are parked: 4 bytes each from `$1718` for hovercraft, Enterprise, Falcon, Big Whale and ship:
  there or not, X, Y, world. To get out of one: `$1704`, `$06AC` and `$067B` = 0, `$1705` = 2, `$1A02` = 1.
- `$D3` = 1 hides the party on a map with rooms. A step that goes to a map with the bit `$20` sets `$CA` to 1,
  which is 2 once the map is there. Then `$80` goes up by 1 on each screen, until 15.
- The tile at X, Y of a world map is at column X mod 64 and row Y mod 64 of the map in video memory. When
  the camera moves on by a tile, the game loads one line from the map again: counted from the first tile
  in memory, column 63 or row 62 on the way right or down, and 1 on the way left or up. (Simulator)
- On a map with rooms, layer 1 is at `$1800` in video memory, 64 by 32 pieces of 8 pixels: the right half of
  each row is `$400` later. There are 16 rows of tiles, from 7 above the party to 8 below. (Simulator)
- So a changed tile is only sent when its place is in memory, and again when it has been loaded again
  (`services/cutscenes/tile_changes.py`, `tests/test_cutscene_limits_game.py`).
- The console does not draw for 38 lines of 1,364 clocks. On a flight, the game's interrupt takes up to 22 of
  them. A changed piece takes about 125 clocks on a world and 150 on a map with rooms, and each run
  330 more, so large changes are spread over a few screens. They end by line 34. (Counted from the
  cycles of each instruction)
- The whirlpool changes its colours when the clock plus 1 is a multiple of 4.
- Zoom tables: 0xA73CE for airships and 0xA74AE for the Lunar Whale, which sees more. The colours
  for it are at 0xAC5A9 and 0xAC3E0. The game makes 16 lists for airships at `$7F0000` + `$200` for each
  level, and 17 for the Lunar Whale from `$7F2200` on. On every screen it takes the one for `$AD` (`$10` is
  the nearest).
- Pictures: pieces `$020` from 0xDC680, `$030`-`$19F` from 0xE0000, `$1A0`-`$1FF` from 0xE1E00.
- The sound program fades a song in steps of 4.5 ms: `$85` in 2.6 seconds, `$86` much faster.
- Routines in bank `$00`: load the overworld `$8502`, underground `$853C`, moon `$8574`; load a map
  `$83A4`, and again `$8452`; characters again `$BE67`; fade in `$8B92`, out `$8BB3`; reset sprites
  `$8F59`; scroll a world map `$F3AB`; sprites of world maps `$92A2`; explosions `$DDED` and `$DE2F`.

## World maps

The addresses are 1.1. "Simulator" means that `tests/test_worlds.py` runs the game's routine
and compares it with the editor.

**Layouts**
- The overworld is 256 by 256 tiles, the underground 256 by 256, and the moon 64 by 64. They
  have one layer, and each row is packed on its own. (ROM, code)
- `$00:FA95` unpacks a row to `$7F:5C71`. The game keeps 64 rows, and reads the next one as
  the party moves. It gives the same tiles as the editor for every row. (Simulator)
- A world must fit in one 32 KB bank. The original overworld uses half of one, but a map of
  random tiles would not fit. The editor refuses to export that. (Code)
- Triggers are one table with three lists. In the 1 MB ROM it is full. (ROM)
- Two original triggers do nothing, at 33, 219 and 34, 219: their tiles run nothing. Two
  underground tiles run something that is not there, at 50, 12 and 47, 13. (ROM)

**Tiles**
- Two bytes a tile. First byte: 0 on foot, 1 yellow chocobo, 2 black chocobo flies, 3 black
  chocobo lands, 4 hovercraft, 5 airships, 6 second level on foot, 7 Lunar Whale. In the
  underground, bit 1 is for airships that stand lava. Checked at `$00:A966` for every vehicle.
  (Simulator)
- Second byte: bits 0-2 battle background, 3 hides feet, 4 airships land, 6 random battles,
  7 runs an entrance or event. (Code)
- The set of colours belongs to the 8 by 8 graphic, not to the corner of the tile. (Code)
- Water moves at `$00:8D83`, by rows and columns. Lava changes 3 colours at `$00:8CC5`.
  (Simulator)

**Places with their own code**
- Overworld tiles change with the story at 118, 57 (Damcyan), 97, 118 (Mist) and 104, 210
  (the hole at Agart), whatever the map says. `$00:9D4E` (Code)
- Airships change worlds at 105, 211 on the overworld and 112, 15 underground, 3 by 3 tiles
  each. `$00:9C1D` (Code)

**Leaving a room**
- Exit tiles and walking off the edge lead to the last entry of the way back at `$172E`, so to
  the entrance that was used. `$172E`-`$1730` hold where the party last left a world. (Code)
- A door to a world map leads to one fixed place, whichever entrance was used, and empties the
  way back (`$00:9AA4`). 27 rooms have such doors, Kaipo, Baron and Tomra among them. In the
  originals the place is at most 2 tiles from an entrance of the same room, or of the dungeon it
  belongs to. Only the Tower of Bab-il has a way out with no entrance. (Code, ROM, and seen in
  the game)
- So the editor moves those doors along with an entrance. For a second entrance to a room, the
  expanded ROM has a list at `$20:9000`: world plus `$FB`, X, Y, map. If the party came in there,
  it comes out there. The list is empty unless an edit needs it. (Simulator)

**Battles**
- `$00:891E` picks them by areas of 32 by 32 tiles. The overworld has a chance for each area,
  the underground and the moon one each. (Simulator)
- Underground areas only cover the first 128 by 128 tiles. Further out the game would read
  other tables. (Code)

**Vehicles**
- `$1704` is the vehicle in use, 0 on foot. Every vehicle has a byte that is 1 when it is on
  the map, then X and Y, and most have a world after that (`$171B`, `$171F`, `$1723`,
  `$1727`). `$00:9CB7` boards one on the same tile. (Simulator)
- Switch 10 makes the Enterprise stand lava, 57 the Falcon. 48 opens the passage. (Code)
- The pieces of a vehicle are in the table at `0x2BFB4`: 32 bytes for each direction (up, right,
  down, left), two frames of four sprites (X, Y, piece, flags). Right is left mirrored. The
  Enterprise adds `$78` to the piece (`0x2B984`), which is piece 72 of the vehicle graphics, and `$18`
  to the flags, which is NPC palette 4. How fast the propellers turn is at `0x2BE37`. (Bytes, picture)

**Speed.** `$AC` is one of four speeds: 0 on foot, 1 chocobo, hovercraft, ship and the fast steps of
scenes, 2 black chocobo, 3 airships. (Code)
- Pixels for each frame are at `0x02AF4` (1, 2, 4, 8). A step is over when the place on the tile and
  a mask give 0. The masks are at `0x02AF0`, with a copy for scenes at `0x062C7`, and have to fit.
- With 2 pixels on foot, a tile takes 8 frames and not 16, in towns and outside. (Simulator)
  4 on maps with rooms is not proven, so the editor does not offer it.

**Battles outside:** the lowest three bits of a tile's second byte choose one of the six backgrounds at
`0x00A91`. (Simulator)

**Events**
- **An event cannot show text or start a battle on a world map.** After a battle the game
  always loads a room (`$00:8452`, which sets the screen mode for rooms). The window for
  text is written to video memory that holds the world's picture. Shops are fine, because
  the menu knows both screen modes. (Code)
- The original world events only play scenes, set switches and go to rooms. (ROM)

## Random battles

- `0x74342` has the chance for each map, out of 256 for every step on a tile that allows
  battles. 0 is never. The originals use 4 to 10, and 63. (Code at `$00:8A35`, ROM)
- `0x74596` has the group for each map. The 80 groups have 8 battles each, with chances of
  43, 43, 43, 43, 32, 32, 16 and 4 in 256. (Code, simulator)
- **The search for doors and events has no end marker.** Stepping on a trigger tile with
  no record reads on through the table. The original has 57 maps with such tiles, so the
  editor only warns about new ones. (Code, ROM)
- Destinations are 8-bit. The current world decides whether they mean maps 0-255 or
  256 and up. (Code)

## Text

Source: ROM and code. "Simulator" means that `tests/test_texts.py` runs the game's own code.

**Dialogue** is decoded by `$00:B21F` into a page of 104 places at `$0774`, which is 4 rows
of 26. The editor's layout gives the same pages, pauses and endings. (Simulator, for all
event dialogue without an item, amount or song)

| Code | What it does |
|---|---|
| `00` | End. The window waits for a button (`$DE` = 1) |
| `01` | Next row. Does nothing at the start of a row |
| `02 nn` | nn spaces, where 0 means 256 |
| `03 nn` | Start song nn |
| `04 nn` | Name of character nn, up to 6 letters from `$1500` |
| `05 nn` | The page goes on by itself after nn x 8 refreshes (`$08F4`) |
| `06` | Close the window at once (`$DE` = 2) |
| `07`, `08` | Item name, up to 9 letters. Amount of GP, up to 6 |
| `09` | Always moves to the next row, so it leaves a blank row at the start of one |
| `8A`-`BF`, `CA`-`FD` | Pairs of letters |

- **A page only ends when exactly 104 places are filled.** A pair, name, item or amount that
  steps over that is written into other memory. The editor stores such pairs as single
  letters, and refuses names there, for names of 1 to 6 letters.
- Map dialogue is found by counting zeros at `$00:B17F`. It skips a zero after a byte 3 or
  4, taking it for a number. A line that ends with Tellah, Edward, or song or pause 3 or 4
  would swallow the next line, so the editor adds a space. (Simulator)
- Event dialogue 511 and 767 are followed by leftover bytes in their entries. Edits keep them.
- The program itself uses event dialogue 1-4 (chests), 20, 22, 23, 25-27 (inns), 362 and 464
  (cutscenes).
- The window takes its frame from tiles `$16`-`$1D` of `windowGraphics`. Colour 1 comes from
  the player's choice at `$16AA`, dark blue (`$3000`) in a new game.

**Map names** are shown by `$00:B618`, in the middle of 22 places. An empty name, or one
with more than 22 letters, breaks it. (Simulator, for all names in the expanded ROM)

**Battle dialogue and messages** have one row of 24 letters, drawn by `$02:A455`. They have no
letter pairs. `04 nn` is a name, and `06` with `$80` to `$85` is a value the battle fills in:
two amounts, who, the item found, the spell learned and the condition.

**Monsters** run pairs of a condition and an action from `monsterScript`. The actions come
from `monsterActionMoon` when bit 7 of `$1801` is set. `$00:8757` sets it on maps `$15A`-`$15C`
and `$167`-`$17E` only. Actions `F1 nn` and `F2 nn` show battle dialogue nn.
Where no monster with a script is on such a map, the entry of `monsterActionMoon` belongs to others
or is empty, so it is not what that script does there.
(All scripts of the original game compared with the maps of their battles)

**Item descriptions** have 19 letters and are found by counting. `itemDescriptionIndex` has
one for each item from `$CE` on, and items can share one.

**The prophecy and the credits** are cinematic commands `FD 37` and `FD 39`, in event 231 only.
The prophecy has rows of 23 letters and the credits rows of 32. The code scrolls a fixed number
of rows, so the row count must stay. The prophecy has exactly 319 bytes; the credits can grow
up to `0x9F900`. The credits never return. (Code; `tests/test_data_game.py` runs both events)

**Menu labels** have a fixed place each, so a new one can be shorter, never longer. (Code)

## Damage floors and titles

- A damage tile takes 50 HP a step from everyone who is alive and not floating, down to 1 HP. The
  amount is the 2 bytes at `0x01608`, in `sbc #50` of the routine at `$00:95E1`. (Code, simulator)
- A map's title shows on arrival, but not when going back to the last map. (Code)

## Bits that looked unknown

Tested by flipping one bit everywhere and comparing memory and picture with the original: 55 maps, or 10
to 12 fights where the party attacks by itself. A known bit was the control, and did change the fights.
- **Map byte 0, `$80`:** the map is magnetic. Only the 11 maps of Cave Magnes have it. `0x00AC7` copies it
  to `$1802`, and `0x180AD` to `$352C`. Whoever wears something with the metal bit then gets `$80` in
  `$2005`. Before a random battle, `0x00AA4` clears it if event switch 225 is off. The switch is on in a new
  game, and event 115, where the Dark Elf is beaten, turns it off. Chests with a battle do not look at the
  switch. If everyone who can still fight is held, the battle is lost at once: `CheckBattleEnd` counts `$80` in
  `$2005` like swoon and stone. (Code, simulator, `tests/test_magnetic_game.py`, seen in the game)
- **Condition 4, `$02`:** covering someone. The commands Cover and its opposite set and clear it. (Code)
- **Character byte 22:** goes to `$102F`, which is level + 10 for monsters. Cry takes half of it from that
  value of every monster, which makes them flee sooner. The first 9 records have 10. (Code)
- **Monster conditions, byte 1, `$80`:** all of the targets instead of any. (Code)
- **Never read by the game:** map byte 9 `$08` (set on 8 maps of the Watery Pass), map byte 10 `$02` (one unused
  map), weapon byte 0 `$02` and `$08`, `$01`, `$04` and `$10`, weapon byte 2 `$80` (25 weapons), command target
  `$08` (4 commands), character byte 0 `$20` and bytes 26 and 28 (always 0), and the second byte of tiles: `$02`
  on maps and `$20` on world maps (no tile has them). (Code, simulator for those that are set)
- Event command `$D6` shakes the layers by 8 pixels on every other picture by chance. (Code)

## Engine limits

More ROM space does not raise these.

| Thing | Limit | Original use |
|---|---|---|
| Events | 256, one-byte number. The patch makes it 511 | 255 have a script |
| Chests, overworld side | 256 | 242 |
| Chests, underground and moon | 256 | 161 |
| Event switches | 253 can be tested, 0 to 252 | 87 are set and 79 tested by events |
| NPC switches | 512 | Not counted yet |
| Field maps | 384 pointers | 383 property records |
| NPCs on one map | Not confirmed, the editor allows 12 | At most 12 |
| Items | 256 | Not counted yet |

**Chest numbers.** The number of chests a map owns is the next map's first chest number
minus its own. Eleven maps reserve numbers they do not use: `$A6`, `$AD`, `$AE`, `$FF`,
`$11E`, `$139`, `$155`, `$160`, `$169`, `$16B` and `$17A`. That is why the numbers run ahead
of a plain count. (ROM, code)

## Saves and starting the game

- A slot is 2 KB, copied to and from `$1000`-`$17FF`. It holds the party, switches,
  chests, NPC switches, inventory, spells, map, position and vehicles. (Code)
- The checksum is at slot offset `$7FC`, and the marker `$1BE4` at `$7FE`. (Code)
- After loading a save the game goes straight to loading the current map. New game instead
  calls the event runner with a chosen event number. (Code)
- The checksum adds 2,042 overlapping words: each step reads the word one byte further on,
  and the carry goes into the next addition. (Code, compared with the game's routine)

**Addresses for the test start**, all found as bytes in the 1.1 ROM and run in the
processor simulator in `src/ff4workshop/simulator`:

| Address | What |
|---|---|
| `$00:803D` | `jsr` to the title screen |
| `$00:8040` | `jsl` to the load menu. A non-zero `$17FB` afterwards means "saved game". |
| `$00:80AF` | Main loop on maps |
| `$00:80B4` | `jsl $15:CA23` in the main loop, where the test start adds its event |
| `$00:DF63` | Run event A. Needs `$B1` = 1 and `$AB` = 0, and `$B1` = 0 afterwards. |
| `$00:FFBF` | An `rtl` in bank 0, for calling near routines from another bank |
| `$01:801C` | Use the button settings |
| `$03:8006` | Work out the equipment stats of the character in place A |
| `$04:8004` | Send the command at `$1E00` to the sound program |

After loading, the menu also sets `$1A5F` = `$1BE4`, copies `$16AE`-`$16B2` to `$1A37`-`$1A3B`,
clears `$1A3C`, `$1B8A` and `$1B9A`, sets `$1BA5` = `$FFD8`, and sends stereo or mono
(`$1E00` = `$90`, `$1E01` = `$16B6` and 1). (Code)

| RAM | Meaning |
|---|---|
| `$1700` | 0 overworld, 1 underground, 2 moon, 3 field map |
| `$1701` | On a world map 0, 1 or 2. On a field map 0 or 1, the high bit of the map number. |
| `$1702` | Map number |
| `$1705` | Facing: 0 up, 1 right, 2 down, 3 left |
| `$1706`, `$1707` | X, Y |
| `$1000` | Party: 5 characters of 64 bytes |
| `$1140` | Characters who have left: 5 of 64 bytes |
| `$1440` | 48 pairs of item and count |
| `$1500` | Character names |
| `$1560` | 13 spell lists of 24 bytes |
| `$16A0` | GP, 3 bytes |
| `$1703` | Place of the party member who is shown |
| `$1704` | Vehicle, 0 on foot |
| `$172C` | Length in bytes of the way back |
| `$172E` | The way back: map (or `$FB` + world), X (with facing in bits 6-7), Y |
| `$17FB` | Not zero in a saved game |
| `$1280` | Event switches |
| `$12A0` | Chest switches |
| `$12E0` | NPC switches |

Exit tiles go to the last entry of the way back, so a test start must fill it. (Code)

## Party

- Event command `$E7 n` adds character n in the first empty place. The table at `$00:E69A`
  gives a starting record, or with bit 7 set, the place where they were stored. (Code)
- `$E8 n` removes them. The table at `$00:E71D` gives the place to store them, or bit 7 for
  "gone for good". (Code)
- There are five places of 64 bytes, from `$1140` on, each with the last who was put there. The battle
  of Golbez and FuSoYa takes FuSoYa from place 2 and puts him back there. It uses places 4 and 5 for
  the fourth and fifth member of the party. (Code)
- The original does not check whether a place is empty or holds someone else, so a joining character
  becomes who was there. If one of the two tables is changed, the editor puts a routine at `$00:FD60`
  and its lists at `$00:FE00`. It keeps the class and number of the one who joins, and takes the
  starting stats if the place is empty or its level is too low to grow from. The unchanged story gives
  the same result with it, step by step. (Simulator)
- `LoadCharProp` halves the slot number in `$3D`. (Simulator)
- Byte 1 of a character is the class in bits 0-4. Bit 7 is the back row. Bit 5 is set by gear that hits with
  full strength from the back row, and nothing clears it. (Code)
- The colours of the party on maps are a list by class, `playerPaletteNumbers`. Characters on maps
  that look like them use it too. (Code)
- Joining gives new equipment to everyone except character 12, Tellah's third time. Adult
  Rydia (17) also gets class 11. (Code)
- Levels: 21 pointers at `$0F:B500`, five bytes for each level. Byte 0: which stats grow
  (bits 7-3) and by how much (bits 2-0, 7 means minus 1). Byte 1: HP. Byte 2: MP in bits
  0-4. Bytes 3-4 with bits 5-7 of byte 2: experience needed. HP and MP also get a random
  extra of up to an eighth. (Code)
- `$13:FDDD` lists the white, black and summon spell list of each class, or `$FF`. (Code)
- Setting both battle probability tables to zero stops random battles. (Code)

## Items, spells, shops and growth

Source: code, unless noted. `tests/test_data.py` writes every value back, and runs the level-up
code at `$03:EEF1` to `$03:F009` with new growth and new spells.

**Items**
- Prices are one byte: tens, or thousands with the top bit. Items sell for half. `$D1`-`$D3`
  always sell for 1 GP; `$19`, `$C8` and `$EE` and up cannot be sold. Arrows come in tens.
- What an item is depends on its number. The 77 places in the code with these limits are in
  `services/data/item_rules.py`, each checked against the ROM. ff4kster misses the bow places
  `$1F31E` and `$1F354`.
- `$60` means that nothing is worn.
- Weapon byte 0: `$80` metal, `$40` can be thrown, `$20` full strength from the back row.
  Byte 3 is the spell it casts as an item, with the strength from `weaponSpellPower`.
- On armor, bit 7 of the element byte means immune instead of half damage.
- A used item always has 8 hits. In the menu, what `$CE`-`$EA` do is fixed; `$E7`-`$EA` teach
  Rydia the spell with their number minus `$B6`.

**Magic**
- Call spells `$31`-`$3D` run attacks from `$4D` on. Asura has three, and Bahamut is `$5D`. A
  battle takes the MP from the attack, the menu shows those of the spell. The editor keeps both
  equal.
- Attacks `$48`-`$4C` are the ones that weapons cast, all called Dummy. `$B0`-`$BF` have no name, and only monsters
  use them. For a monster, "all allies" are the monsters. (Code, simulator)
- The hit chance also gets half of wisdom or will. The attack rate of a weapon gets a quarter
  of the level.
- Effect `$0B` cures only the chosen conditions, except for spell `$12`, attack `$86` and item
  `$DD`, which cure all.
- The first record of `attackElementStatus` means nothing, and most attacks use it.
- Two tables hold the spell lists of a class, one for the battle and one for the menu. Golbez
  has class 15, which is outside both.

**Items of monsters:** steal always takes the first item of the monster's set, and never works when the
monster drops for certain. Drops happen in 5, 25 or 100 of 100 cases, and the item is one of
four, in about 50, 31, 17 and 1.5 of 100.

**Items that teach** (`$E7` to `$EA`): the code at `0x0A88D` subtracts `$B6` from the item to get the
spell. If the editor changes one, the code calls a routine in the filler at `0x0FF35`. (Simulator)

**Inns:** event command `$DC` has the number of one of nine prices at `0x06A83`, 2 bytes each.

**Growth:** from level 70 on, HP, MP and experience stay as in the record of level 69, and the
abilities come from one of 8 bytes by chance.

## Monsters
Proven from the loading code (init.asm, ai.asm, ai_cond.asm, found again by its bytes in 1.1), all
224 records and `tests/test_battles_game.py`, which lets the game choose what monsters do.

- Monster 223 has the same record as monster 0. The editor gives it its own before a change.
- `monsterItems` has 64 sets of four items, `monsterAttackDefense` 224 sets of three numbers (also
  used by the steps `$E9` to `$EB`) and `monsterAgility` 64 sets of a least and most speed. Many
  monsters share them. Items come in 50, 31, 17 and 1.6 of 100 cases. Arrows come in tens.
- Weak means double damage, with bit 7 four times. Strong means half, with bit 7 none. Bit `$40`
  in the strong byte means that the monster is healed. (CheckWeakElem, CheckStrongElem)
- Bug of the game: the percent of defense and magic defense is lost when a battle starts.
- Pictures: `0x7CA00`, 256 records of 4. Byte 0: `$80` boss, `$40` character, else a size.
  Byte 1 palette. Bytes 2 and 3: address times 8, `$70` bank after `$09`, `$80` 3 bits a pixel.

**Scripts.** A monster has a script for its turn and one for when it is attacked: pairs of a list
of conditions and a list of steps. The first pair whose conditions are all true is used.
- Limits from the memory at `$397F` to `$405F`: 9 pairs, 4 conditions each, 60 bytes of steps,
  and 60 bytes in one turn, where an attack takes one more.
- When another pair becomes true, its steps begin at the first turn. After the last they repeat.
  When attacked, all steps of a list are done at once. It needs a condition, and a monster that is
  asleep, paralyzed, charmed, berserk or stopped does nothing.
- Conditions: 0 status, 1 HP not above a value (`$FFFF`: hurt), 2 variable, 3 somebody is there, 4 a
  kind of monster is there, gone or the only one, 5 battle, 6 only its kind is left, 7 last attack
  with command and element, 8 any attack, 9 the party runs, 10 it was hurt, 11 it is alone.
- Characters are numbered from 1 here, as in the low 5 bits of their record. The labels of the
  disassembly for these numbers and for kinds 3 and 4 are off.
- 247 of the 254 stored scripts are in use, so only a few shared ones can be made separate.
- Which of the two action lists a monster needs follows only from the maps where it is fought.
  26 monsters need just the moon's, and none needs both. ff4kster only looks at random battles, so
  it shows the bosses on the moon with the steps of the wrong list.
- Command `$E4` looks like running away, but `ExecCmd` (`0x1B11A`) makes every command above `$E1`
  do nothing. The attack Retreat (`$92`) is what lets a monster leave, and the party gets nothing
  for it. (Played, and run in the simulator)
- With two spells in one turn, only the last is used. After Fight, spells are ignored. (Simulator)
- One stray byte `$7D` follows the last script, at `0x7651F`.

**New monsters** (only in the expanded ROM). Proven by running the game's own code for loading a
battle, turns, stealing, winning, names and pictures (`tests/test_new_monsters.py`,
`tests/test_monster_checks_game.py`).
- Numbers 224 to 254 are free, and 255 means nobody. The records of pictures (`0x7CA00`) are already
  there for them. Values, names, GP, experience, items and speeds move to bank `$3E`.
- The other lists are nearly full for the original 224. So for a monster from 224 on, 64 is added to
  its numbers of items and speed, and 255 to those of scripts and lists of steps. Lists of
  conditions, the conditions, their HP and the sets of attack and defense are shared by all.
- `GetScriptPtr` (`$03:8443`) finds a list by counting the ends before it. The number of the monster
  is in `$BB` while a battle loads. For what is stolen it comes from `$29B5` and `$29AD` by the target
  in `$CF`, and after winning from `$358B`.
- Own pictures use the three numbers of banks that the original does not have: 5, 6 and 7 are banks
  `$18`, `$19` and `$3E` (`$02:9016`). There is room for 36, each up to 72 tiles with 15 colours.
- The colours of a boss come from `monsterBossProperties`, not from the record of its picture.
- Scripts change a boss into another picture by its number there. Of the 64, only 44, 49 and 50 are used by
  neither a monster nor a script. (All records and all scripts that a monster can run)

## Battles
- `0x70000`, 512 records of 8. Byte 0: `$E0` in eggs, `$10` dies like a boss, `$08` attack from
  behind, `$07` how the tile memory is shared. Bytes 1 to 3: monsters, `$FF` for none. Byte 4: how
  many of each, 2 bits, and in the lowest who comes later (1 second, 2 both, 3 third). Byte 5: set of
  places. Byte 6: `$01` no running, `$02` losing is allowed, `$0C` song (`$0C`: keep the song), `$10` a
  monster is drawn as a character, `$20` runs by itself, `$40` flying, `$80` transparent. Byte 7:
  set of cursor ways.
- Places are 8 bytes at `0x71000`, x in the high and y in the low half. On the screen the column is
  2 more. A boss has its own place in `monsterBossProperties`, which is used instead.
- Tiles of the three monsters, by layout: 0: 256. 1: 256, 256. 2: 128, 128, 128. 3: 256, 128, 128.
  4: 128, 128, 256. 5: 128, 256, 128.
- They start at the tiles 0; 0, 256; 0, 128, 256; 0, 256, 384; 0, 128, 256; 0, 128, 384 (`0xB7BDC`). A boss
  adds 256 to the low byte of its start if bit `$40` of byte 1 of `monsterBossProperties` is set. So the
  first form of MomBomb has the tiles of the Bomb, the second monster of battle 225. No other monster of
  the 512 battles has another's picture. (Simulator, compared pixel by pixel, `tests/test_borrowed_pictures.py`)
- Cursor ways at `0x73AC0`: one pair for each place. Low and high half of byte 0: down and up. High
  and low half of byte 1: left and right. `$F` is none, and to the right it is the party.
- The same monster twice in a record is put together at the first one. 52 battles do that.
- Lists in the code: no gain after winning (12), no fanfare (7), no cheering (9). They cannot grow,
  and end at a low byte of `$FF`.
- 8 battles run by themselves. Steps have 2 bytes: `$00` spell, `$01` item, `$C0` and up a command. The
  memory holds 6. The last two battles have a second script for Golbez. The pool is full.
- 13 battles are for one character. Only event command `$EC` looks at this list. 3 means everybody
  but Rydia, and the last two entries are FuSoYa and Golbez.
- Test battles must be on a map that has the battle, or the monsters use the wrong list.

## Graphics and colours
Found in the loading code. Proven by drawing every page, by comparing map tiles, world tiles and
monsters with the pictures of the map and battle windows, and in the simulator, where tiles,
sprites, monsters, the party, backgrounds and letters arrive in the memory for pictures as stored.
Pieces are 8 by 8 pixels. 3bpp pieces have 24 bytes, 4bpp 32, 2bpp 16.

- **Map tiles:** `mapGraphics0` and `15` are 4bpp with 288 pieces. The others are 3bpp, and 384 are
  loaded. That is more than some tables have: set 4 goes on into set 5. Row r of the colours is
  row r of `mapPalettes[p]` and then of `mapPalettes[p + 1]`. Row 0 is the window's instead.
- Moving pieces are 288 to 303, from `mapAnimationGraphics`: 4 groups, 4 steps, 4 pieces, from
  `mapAnimationSets[set] * 16`. They are 3bpp even in set 15.
- Lights write over colours. Tower sets: 17 blue, 33 red, 65 yellow, 113 to 120 running.
  Underground cave: 17 to 19, 81 and 82. Lava on the underground map: 18 to 25. The first step comes some
  frames after the map is shown.
- **World tiles:** linear 4bpp. The high half of `worldPaletteAssignments` is the row of a piece.
- **Sprites on maps:** 107 in `mapSpriteGraphics`, 3bpp, poses of 2 by 2. `npcPalettes` has 36 rows of 8.
  Sprites 0 to 13 use `playerPaletteNumbers`, others `13 + choice * 2 + (palette & 1)`. Rows 4 to 7
  are for vehicles, 12 for menus, 31 and 32 for the explosion, 33 and 34 for the whirlpool.
- **Walking:** `npcFrames` says which pose and mirroring each step has. The left poses are mirrored for the
  right. Sprites below `$30` have 4 steps, below `$46` only 2 of their own. (Compared with the sprites the
  map window draws, `tests/test_picture_tools.py`)
- **Poses in battle:** `CharTileTbl` puts a pose together and `CharAnimPoseTbl` says which ones take turns. A
  pose of the pig has no graphics. Several poses share pieces, so drawing on one changes others. (Code)
- **Free pieces of tilesets:** 3 to 53 pieces of each map tileset are shown by no tile, not even by another
  tileset that reads the same place with pieces of another size. The overworld has none, underground 8 and the
  moon 33. A tile can get copies there. Colours belong to the piece on worlds, and to the corner on other
  maps. Pieces that move are loaded over the stored ones, so they cannot be copied. (Counted in the ROM; the
  game loads such copies in the simulator, `tests/test_pictures_game.py`)
- **Portraits:** 17, 3bpp, 4 by 4. **Party in battle:** 4bpp, `characterPalette` has 16 rows of 16.
- **Monsters:** start is `0x48000 + bank * 0x8000 + (low | (high & 15) << 8) * 8`. Bit `$80` of
  the high byte means 3bpp. 4bpp uses two rows of colours. Bosses have more poses after the first.
  `monsterGraphics1` begins with small, toad, pig and egg.
- **Called monsters:** pointers at `0x687F0` (bank `$0D`), rows of `monsterPalette` at `0x6FE4C`.
  `summonGraphicsMap` lists places on a grid 16 wide. `$80` and up is blank, `$FF` ends it.
  That grid is only how the pieces lie in memory. `summonPoses` (`0x9FA9D`, 17 of 4) says which poses take
  turns, and `summonFrame` lists the blocks of 2 by 2 pieces of a pose, row by row: first piece on the grid,
  `$FF` empty, `$FE n` n empty ones. `summonPlaces` (`0x9FA59`, 17 of 4) is x, y, width and height in blocks.
  Every block is mirrored. Poses 15 (Mist) and 23 (Leviatan) are listed but never shown, and 15 is no picture.
  The colours go to the place of the fifth party member's, so the game hides the party first (`$C4`).
  (DrawSummon. Every pose and its colours compared with the game's sprites, `tests/test_called_game.py`)
- **Magic:** `attackGraphics` is 3bpp. `attackTilemap` has 128 words for each picture, from picture
  times 32: `$4000` mirrored, `$8000` upside down. `attackGraphicsProperties` has 192 records of 4:
  colours, picture, script, effect. `attackPalette` has 64 rows of 8.
- **Weapons:** 3bpp, 2 by 2. `weaponAnimationProperties` has 144 records of 4: colours, weapon (start at
  `0xB7B6D`), hit (start at `0xB7B57`), movement.
- **Own pictures of weapons and magic** (`patches/graphics.asm`, only in the 3 MB ROM) have numbers from 32 on.
  Every weapon picture is loaded at `$02:D96D` (LoadWeaponGfx), 8 pieces from piece `ROM[0xB7B6D + number]` of
  `weaponGraphics`, so the second picture of one is the first of the next. Own ones have 192 bytes each in bank `$42`.
  Pictures of magic are loaded at `$02:FE11` (LoadMagicGfx), which puts 128 pieces together from
  `attackTilemap`. Own ones are 3,072 bytes each, as they are shown, 10 to a bank from `$56` on.
  (All copies look the same on the screen as the originals, `tests/test_own_effects_game.py`)
- **Own colours for both** have numbers from 64 on. The colour byte of a record is used whole, times 16, and the
  originals are all below 64. In the 3 MB ROM the whole table (`$0E:CB00`) is at `$40:F000` with 128 rows. It is
  read at `$01:EDC7`, `$02:90CB`, `$02:9194`, `$02:D8AA`, `$02:F54C`, `$02:F569`, and at `$03:F546` from row 5 on.
- **Which picture of a weapon shows:** movements 0 to 3, 9 and 11 only show the first. 4 (bow), 5, 6, 7, 8 and 10 (whip)
  show both. (Played every movement in the simulator and read the numbers of the sprites)
- The stars of White (attack 11) start at random places: the number
  into the random list at `$1900` counts on while the game waits. Comparing two runs needs that list empty.
- **Battle backgrounds:** `battleBackgroundProperties` has 17 records of 4: top, middle or 0, layout of the
  bottom, first piece of the bottom. Layout byte: `$3F` piece, `$40` second row of 8 colours,
  `$80` upside down. 32 by 18 pieces. The 17 bytes at `0x1F7BC` choose other colours.
- **Letters:** 2bpp, 256 pieces. Colour 1 of `windowPalette` is the one the player chooses in the menu.
- **Title:** 4bpp, `splashTilemap`. **Prologue:** 3bpp, two layouts. **Ending stars:** 3bpp. The big moon and
  The End are linear 4bpp. The first 1024 bytes of `solarSystemGraphics` are a texture that the
  program turns, not pieces. The editor leaves them out.

## Battle animations

Source: ROM, `btlgfx/magic.asm` and `weapon.asm`, and the simulator. `test_animations.py` stores every
script and picture again as it was. `test_animations_game.py` compares the sprites on the screen
with the pictures the editor shows, and runs every effect it offers from both sides.

| Table | Place | Content |
|---|---|---|
| `attackGraphicsProperties` | `0x7A050` | 192 of 4: colours, graphics, script, effect. Record = attack - 1 |
| `attackSoundEffect` | `0x7A350` | 256 of 1, by attack - 1 |
| `attackAnimationScript` | `0x7D5E0` | 79 pointers, data from `0x7D67E` |
| `attackAnimationFrame` | `0x7DDE0` | 361 pointers, data from `0x7E0B2`. 13 are 0 and unused |
| `itemSpellAnimation` | `0x7D4E0` | 256 of 1: the attack a used item looks like. 0 is none, `$48` a rod, `$4C` a dancing knife |
| `weaponAnimationProperties` | `0x79E10` | 144 of 4: colours, weapon, hit, movement 0 to 11 |
| `animationColourPairs` | `0xB7FC6` | 16 pairs of colours to swap between |

- **Script:** byte 0 is the size (high half, table at `0x6FF3E`) and the number of runs - 1. Byte 1: `$07` group of
  pictures, `$18` screens for each picture (8, 4, 2, 1), `$60` place (middle, ground, from the top,
  above), `$80` never mirrored. The other 24 of 79 are flipped from left to right over the party.
- **Steps** until `$FF`: `$00`-`$7F` show a picture of the group. `$88 pp` swap colours. `1ddd0lll` move
  l + 1 pixels in direction d. `1ppp10mm` colour the target. `1xxx11xx` stop colouring it.
- **Picture:** width by height blocks of 16 by 16 pixels. `$1F` block of the attack's picture (`$1F` itself is empty),
  `$20` flipped across, `$40` upside down. `$80` and up is followed by a number: repeat it that often.
  `$FF` ends it early.
- Steps are counted in one byte (`$F27E` in ExecAnimScript), so a script has 255 bytes at most.
- A step is on the screen after `$02:FD28` has made its sprites. At 1 screen for each picture and one run, the
  very last picture is taken away before the screen shows it. At the other speeds it is seen.
- There is room for 128 scripts and 8 groups of 128 pictures. The 1 MB ROM has 215 bytes free
  for scripts and 321 for pictures. In the 2 MB ROM both are in bank `$39`, with 20 KB free.
- **Effects** are program code. `$03, $06, $0A, $0E, $0F, $13, $15, $16, $20, $22, $24, $26, $2F` and `$FF` never
  run the script. `$13`, `$16` and `$26` show wrong graphics with ordinary attacks.
- Scripts 0 to 2 are the casting of black, white and call magic. No attack uses 55, 66 and 74.
- Weapon record 0 is for bare hands. The hit of a monster does not read it.
- Called monsters use the attacks 77 to 93. Asura has three, and Bahamut has the last one.
- **What the battle tells its graphics:** `$34C7` is what was done (`$80` fight, `$40` magic, `$20` item,
  `$10` command), `$34C8` its number, or for a fight the number of hits. Arrows, throwing stars and harps show
  each hit, 16 at most. A claw stays out for hits / 8 + 8 screens.
- **Who is seen:** `$F235` + place has the picture of each of the party, `$F0A3` + place the colours. The
  picture is at byte place * `$800` of VRAM, the colours are in row 9 + place. Any of the 14 can
  do every movement, also the claws.
- `$03:AD67` (DoAttack) is a whole turn of the one in `$D2`. `test_animation_fighters_game.py` runs it and
  compares it with the preview. A real turn only waits longer, for the number of the damage.

## Music and sound

All from the ROM. Every song and sample was read from end to end with these rules, with nothing left over.
The names of the sound program's routines come from everything8215's notes.

| What | Offset | Form |
|---|---|---|
| Sound program | `0x20683` | 7 blocks of size, place in the sound chip, data. Ends at `0x23BD0` |
| Places of the tables | `0x24000` | Five 3-byte distances from `0x24000`: songs, samples, used samples, loops, tuning |
| `songSamples` | `0x2400F` | 70 of 16 words: sample numbers from 1, 0 is none |
| Loops of samples | `0x248CF` | 23 of 2 words: start (always 0) and loop |
| Tuning of samples | `0x2492B` | 23 of 1: the pitch is times 1 + n/256, or n/256 from `$80` up |
| Samples | `0x24942` | 24 pointers, the first and last are none. 22 samples of 75,879 bytes in all |
| `songScripts` | `0x3721D` | 70 pointers. Songs 56 to 61 are the silence of song 0, so they are free |

- A song or sample begins with its size (2 bytes, low byte first). It may cross a bank. The size of a sample
  must divide by 9 (blocks) and by 3 (it is sent 3 bytes at a time).
- The sound data ends at `0x438B9`, with 1,863 free bytes up to `0x44000`. The code that turns a distance
  into an address (`$04:864E`) works up to `$08:FFFF`, so songs in the added 1 MB need a patch.
- **Room in the sound chip:** a song has 4,096 bytes at `$2000`, and its samples 33,536 at `$3000`. The largest
  song has 3,812. Songs 53 and 54 (the ending) have 1,357 and 160 bytes of samples too many, which overwrite
  the sound effects at `$B300`. The game does not check this.
- **Song:** 8 words, the start of each channel (0 is unused), then the scripts. Pointers count from `$2000`.
  `$00`-`$B3` note (12 pitches by 15 lengths), `$B4`-`$C2` rest, `$C3`-`$D1` hold. Lengths in ticks: 192, 144,
  96, 72, 64, 48, 36, 32, 24, 16, 12, 8, 6, 4, 3. `$D2` and up are commands, listed in `ff4-spc-ram-map.txt`.
- Instruments `$40`-`$4F` are the song's own samples, in the order of `songSamples`. `$00`-`$0D` are the
  short samples that are always loaded, for sound effects.
- 48 ticks are a quarter note. The tempo is the number of ticks in 256 steps of 4.5 ms.
- **Sound effects:** 128 of 2 channels, pointers at `$FD00` (`0x239CC`), scripts of 6,000 bytes at `$B300`
  (`0x22258`). They use the same commands, and take channels 7 and 8 from the song.
- **Songs that are numbers in the code or in tables there:** worlds `$00:8B71` (3), vehicles `$00:8B74` (7, by
  vehicle), battles `0x9FF0C` (3), title and loading 21, whistle 48, fanfare 41, the Big Whale 14, and
  the cinematics 35, 44, 62 and 66. Their offsets are in `services/sound/placing.py`.

The rest was seen by running the game's sound program in the tests (`tests/spc700.py`, `sound_program.py`),
next to the player of the editor, which gives the same registers and sound (`tests/test_sound_player.py`).

- **Tempo:** ticks in a second are tempo / 256 / 0.0045, so beats in a minute are about tempo x 1.085. Sound
  effects always run at tempo `$78`.
- **Loops:** a count of 0 or 255 repeats for ever. To know when to let a note go, the program looks ahead for
  the next one, and does not follow a jump out of a loop (`$F5`) when it does. So a loop must not begin or end
  inside a held note.
- **A note that never ends:** that look ahead (`$0C90` and `$0A02` in the sound chip) follows the jump at the
  end of a channel. If it only ever finds the same held note, the sound program hangs. An endless loop (`$E0 00`)
  around the held note plays the same and does not hang.
- **Highest notes:** the pitch register has 14 bits. A note that needs more than 4 times the speed of its
  sample wraps around and sounds much too low.
- **Sustain:** 100 sounds for 39 % of a note, and more than 100 for all of it.
- **Sound effects:** starting one forgets all that run. A channel is unused when its pointer is the same as the
  next one. 124 filler bytes follow the last script.
- The battle code asks for a sound with `$1E00` = 2, the number in `$1E01` and the side in `$1E02`. The
  animations keep these three at `$7E:F412` until they are sent.
- **Loading:** nothing is sent if all instruments of a song are there already. Song 0 is not loaded if `$1E05` is
  0. The world plays its own song on foot, so entry 0 of the vehicles is not used.
- **Repeats of channels:** in nearly all songs the longest channel says how long the song is and where it repeats.
  Shorter channels repeat a part that fits into that a whole number of times. Only songs 27, 49 and 66 have a
  channel that does not. So channels can be written out to the length of the song without a change that can be
  heard. (Checked by comparing all notes and settings of every song)
- **Commands for the whole song:** tempo, volume and sound of the echo, and the pitch of the noise count for all
  channels, in whichever they are. A song without a tempo stands still.
- **Octaves:** instruments sound higher or lower than their pitch says. Pitch 69 is an A at 440 Hz only for 6
  and 8. It is an octave higher for 1, 2, 4 and 7, an octave lower for 3, 5 and 11, and two lower for 9. The
  drums are mostly played at pitch 69. (Measured, all but the harp)
- **Exporting:** after a change in a 1 MB ROM, the pointers of the songs move to the end of the data at
  `0x44000`. In a 2 MB ROM the songs are in `$3A`-`$3D`, the settings of instruments at `$3A:8100`, and up to 41
  more instruments fit where the songs were. The patch at `$04:864E` finds both. (`tests/test_sound_loading.py`)

## References

| Source | Version studied | Use |
|---|---|---|
| [everything8215/ff4](https://github.com/everything8215/ff4) | `a360e2e` | GPL-3.0. Definitions may be adapted, with credit. |
| [pinkpuff/ff4kster](https://github.com/pinkpuff/ff4kster) | `9bc4adf` | No license. Use as a source of facts only, copy no code or config files. |
