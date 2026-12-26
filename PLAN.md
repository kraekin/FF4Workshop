# FF4Workshop plan

A desktop editor for Final Fantasy IV on the SNES, targeting the US release
"Final Fantasy II" version 1.1. Maps, objects and events are edited in the main
window. All other game data has its own windows.

- Rules for working in this repo: [AGENTS.md](AGENTS.md)
- Where we are now: [STATUS.md](STATUS.md)
- How to pick the work back up: [HANDOFF.md](HANDOFF.md)
- What we know about the game engine: [docs/ENGINE_NOTES.md](docs/ENGINE_NOTES.md)

## Decisions

| Topic | Decision |
|---|---|
| Supported ROM | US 1.1 only, clean, CRC32 `23084FCD`. A 512-byte copier header is stripped in memory. |
| Technology | Python 3.12, PySide6, pytest, uv. Nuitka for packaging, always as one single `.exe`. |
| License | GPL-3.0-only, because we build on the GPL-3.0 disassembly's table definitions. |
| ROM size | 1 MB by default. Each project can opt in to 2 MB. |
| Editing model | Projects hold the edits. The source ROM is never written. |
| Playtesting | The user does all gameplay testing. The editor must make every test quick to reach. |
| Music, battle animations | In scope, late milestones. |
| Gameplay patches | Out of scope. Maybe a project of their own later. The finds are in docs/GAME_BUGS.md. |
| Versions | 0.1 while in development. No release until every feature is done: the first one is 1.0, in M17. |
| GitHub | Repo name `FF4Workshop`. Created and pushed only when the user says so. |

## Main window

```
+--------------------------------------------------------------------------+
| File  Edit  View  Map  Game data  Graphics  Test  Help                   |
| save undo redo | Tiles  Objects  Events | tools | layers | zoom | Test   |
+-------------+--------------------------------------------+---------------+
| search      |                                            | list or tile  |
| map list,   |                map canvas                  | palette       |
| grouped by  |          (gets all extra space)            +---------------+
| area        |                                            | properties of |
|             +--------------------------------------------+ the selection |
|             | event script drawer (Events mode)          |               |
+-------------+--------------------------------------------+---------------+
| map, position, selection                              free space summary |
+--------------------------------------------------------------------------+
```

- The mode decides what the two stacked right panels show and which tools appear.

| Mode | Top panel | Bottom panel | Drawer |
|---|---|---|---|
| Tiles | Tile palette | Selected tile's properties | Closed |
| Objects | Chests, doors, triggers and NPCs on this map | Selected object | Closed |
| Events | Scripts used on this map | Selected step | Script steps |

- With nothing selected, the bottom panel shows the map's own properties.
- Selecting a script step highlights what it affects on the map, such as an NPC's path.
- The drawer can pop out into its own window for long scripts.
- World maps use the same window and tools as other maps.
- Monsters, items, spells, shops, characters, formations and graphics open in
  separate windows. They share the project and the undo history.
- Links go both ways. A chest links to its item, and the item lists the chests that hold it.
- Names come first everywhere. Hex values and addresses sit behind a "Technical details" section.

## Architecture

```
src/ff4workshop/
  rom/       load, identify, addresses, checksum, free space, export writer
  schema/    table definitions derived from the disassembly
  codecs/    map runs, tiles, palettes, text, scripts, packed records
  model/     typed game objects and references between them
  project/   project file, edits, undo, migrations
  services/  map, object, event, export, validation, test launch
  patches/   65816 source and assembled bytes for engine changes
  ui/        PySide6 windows and widgets only
tests/       automated tests; ROM tests skip when no ROM is present
docs/        engine notes
tools/       developer scripts
reference/   ignored local copies of the reference repositories
```

- **One direction:** `ui` calls `services`, which use `model`, `project`, `codecs` and `rom`.
  The UI never handles ROM offsets.
- **Table definitions are data.** Each table has an address, a record layout, limits and
  its links to other tables. Simple editors are generated from this.
- **Unedited data is copied, never re-encoded.** A project with no edits exports a
  byte-identical ROM.
- **Engine patches** are written as assembly and assembled with asar during development.
  The app ships the assembled bytes, so users need no assembler. Each patch checks the
  original bytes before changing them.

### Project file

- One JSON file, `.ff4proj`, with a format version.
- Stores the ROM's hash and path, the edits only, export settings, notes, and the
  user's story points and bookmarks.
- Saved atomically, with one previous copy kept.
- Contains no copy of the ROM. Projects are still ignored by git, because edited maps
  and text can include original game content.

### Export

1. Start from the clean ROM in memory.
2. Place each edited table: in its original space if it fits, otherwise in expanded space.
3. Update pointers, apply the patches that are needed, and fix the checksum.
4. Read everything back and compare it with the project before writing the file.
5. Write a new ROM or BPS patch. Refuse if anything overlaps or does not fit.

### Expansion to 2 MB

The original layout has almost no room: none after the triggers, 24 bytes after NPC
placement, 359 after the map layouts. The mode adds banks `$20`-`$3F`.

- **Triggers, NPC placement and event scripts** are each read in a few known places using
  full 24-bit addresses. Moving one into its own 32 KB bank should only need those
  addresses changed.
- **Map layouts and dialogue** need small new loading routines, because their pointers
  cannot reach far enough or their banks are already full.
- More space does not raise the engine's limits on how many things can exist.
  See "Engine limits" in the engine notes. Raising a limit is a separate patch.

### Test here

The game can already start on any map from a save. The editor builds a temporary 2 MB
ROM that holds a complete save state and replaces the title and load menu with a jump
into the loaded game.

- The temporary ROM gets its own file name, so it never touches real saves.
- **Test here** starts on a chosen tile. **Test event** starts beside its trigger or runs
  it directly. **Test battle** starts a chosen formation.
- A **story point** is a named party, inventory and set of switches, such as "Before Mt.
  Ordeals". The app ships a set, and users can add their own or import a `.srm` save.
- Each milestone ships a **test sheet**: a list in the app where one click starts the
  test, next to what should happen.

## Milestones

There is no M8. It was an early alpha release, and its work is now part of M17.

A milestone is finished when its automated tests pass, its test sheet is ready, the docs
are updated and the work is committed. Then we stop for the user's playtest.

### M1. ROM and project core
- Package skeleton, uv environment, pytest, lint, launcher script.
- ROM loading, header stripping, identification, address types, checksum.
- Table definitions imported from the disassembly and checked against the 1.1 ROM.
- Codecs for text, map runs, tiles, palettes and fixed records.
- Project file, undo, export to ROM and BPS.

**Done when:** an unedited project exports a byte-identical ROM, every imported table
decodes and re-encodes to its original bytes or is listed as an exception, and one
renamed item survives save, reload and export.

### M2. Main window and map viewer
- Theme, menus, toolbar, map list with search and groups, both right panels, drawer.
- Rendering of all 383 field maps with both layers, animation, and layer toggles.
- Read-only overlays for chests, doors, triggers, NPCs and walkability.
- First Nuitka build, to find packaging problems early.

**Done when:** every map opens without errors, matches the game where compared, and the
packaged build starts and shows a map.

### M3. Test here
- Boot patch, temporary ROM builder, emulator setting, `.srm` import.
- Test here for any tile. Test event and test battle for existing content.
- First story points and the test sheet window.

**Done when:** the user can right-click a tile on any map and be standing there in Mesen.

This comes before any editing, so that every later milestone can be tested quickly.

### M4. Tile editing
- Pencil, rectangle, fill, picker, select, copy, paste and stamps on both layers.
- Map properties, tile properties and tileset composition.
- Shared layouts: show which maps use one, and offer to make a separate copy.

**Done when:** edited maps look the same in the game as in the editor, and the space
meter matches the real export size.

### M5. ROM expansion
- Opt-in 2 MB mode, space allocator, and moving triggers, NPCs, map layouts, scripts
  and dialogue.
- Space meters by region, with a clear offer to expand when something no longer fits.

**Done when:** a project with every table moved, but nothing else changed, plays the same
as the original in the test sheet.

### M6. Objects
- Add, move, copy and delete chests, doors, event triggers and NPCs.
- NPC look, movement, visibility switch and talk script.
- Doors: pick the destination on the target map, and create the return door.
- Chest numbering handled automatically, with a warning when old saves are affected.
- Random encounter group and rate for each map.
- Checks: trigger tiles without a record, records on the wrong tiles, doors into walls,
  engine limits.

**Done when:** a new room with a chest, an NPC and a door both ways works in the game.

### M7. World maps
- Overworld, underground and moon, with the same tools, triggers and encounter areas.
- World tilesets, tile properties and vehicle rules.

**Done when:** a changed coastline and a new town entrance work on foot and by vehicle.

### M9. Dialogue and text
- All dialogue banks, map names, battle text and other names.
- Live preview with the game's font and window, including names, pauses and music codes.
- Search and replace, and "used by" links to events and NPCs.

**Done when:** a changed line, a new line, a renamed place and a changed battle line show in
the game as they do in the preview.

### M10. Events
- Script editing in the drawer, with every command shown in plain language.
- Conditions on triggers and NPCs, and a switch browser showing where each is used.
- Path preview on the map, script copying, and a pop-out window.
- 254 more events in the 2 MB ROM. The original uses nearly all of its 256.

**Done when:** a new scene, a yes or no question, a scene that depends on a switch and an
event from 256 on work in the game as the editor shows them.

### M11. Items, magic and characters
- Items, equipment, spells, shops, characters, level growth, starting gear and commands.
- The hard-coded item ranges and special rules listed in ff4kster.
- The texts that no window could edit yet: the prophecy, the credits and the menu labels.

**Done when:** a changed weapon, a changed spell, a changed shop, a character with other
gear, spells and growth, a moved item range and a changed menu label work in the game.

### M12. Monsters and battles
- Monsters, drops, formations and positions, encounter groups, monster AI.
- Auto-battles and solo battles.
- A list for correcting ff4kster's known mix-up of regular and moon AI scripts.

### M13. Graphics and palettes
- Tiles, sprites, portraits, monsters, battle backgrounds, font and palettes.
- PNG import and export with palette checks.

### M14. Battle animations
- Spell, weapon and summon animations with a preview.

### M15. Music and sound
A window for all music and sound. Agreed with the user after the study of the format, in this order:

1. **Listen:** play any song or sound effect, turn channels on and off, save as a WAV file. Play
   buttons wherever music or a sound is chosen, and sound in the preview of battle animations.
2. **Assign:** see where a song is used, name songs, and change the music that is fixed in the
   game's code (world maps, vehicles, battles, title).
3. **Instruments:** choose the ones a song uses, and replace or add them from WAV files.
4. **Edit songs:** a piano roll with notes, instruments, volume, tempo and where the song repeats.
5. **Import:** a MIDI file becomes a song.
6. **Sound effects:** edited in the same piano roll.

The player is written in Python and compared with the game's own sound program in the tests. No
new dependency. The window shows how full a song is, and refuses one that does not fit.

### M16. Gaps and new enemies
Agreed with the user after comparing the editor with everything in the ROM. Gameplay patches are dropped.
- **Monster looks:** give a monster the picture and colours of another one, or its own copy, with its own size.
- **Travel and inns:** inn prices, the speed of walking and vehicles, the battle backgrounds of the world maps.
- **Summon items:** which monster each of the four items teaches Rydia to call.
- **Autosave**, and an offer to go on from it after a crash.
- **New enemies:** up to 31 in the 2 MB ROM, each with its own values, items, script, picture and colours.

**Done when:** a new enemy with its own picture fights in the game, and every other change works there too.

### M18. Better graphics editing
Agreed with the user after M16. It comes before M17, so that the release keeps its number.
1. **Annoyances:** the chosen colour stays when the mouse moves, zoom and place are kept, dragging
   with the middle button or Space, tool keys work at once, Esc never closes the window, and Fill
   stays inside one pose.
2. **Drawing:** eraser, line, rectangle, ellipse, brush sizes, replace a colour, mirrored drawing.
3. **Selecting:** move, copy, paste, flip and turn a part, also between pictures.
4. **One thing at a time:** a single pose or tile large, with the others in a strip. A tile on the
   map opens its picture. Putting tiles together shows real colours and unused pieces, opens a
   piece for drawing, and can give a tile its own copy. Tiles, battle backgrounds and the title
   open as a sheet with each piece once. "As in the game" is only for looking, and a click there
   opens the tile. On map tiles, Select takes whole tiles, and Ctrl+click adds more.
5. **Live preview:** real size, walking and battle poses, monsters on a background, and what the
   game makes of loose pieces. Map tiles have none, because "As in the game" shows them.
6. **Colours:** a picker with codes, copy, swap, blend, change a whole set, show where one is used.
7. **Finding:** thumbnails of pictures and colour sets, back and forward.
8. **Other programs:** clipboard, dropped files, importing a part, and editing in another program.

The sizes of pictures and the one row of colours for each piece stay, because the game needs them.

**Done when:** everything drawn with the new tools looks the same in the game as in the editor.

### M17. First release: 1.0
- Bug fixing, full test pass, complete user guide, performance check.
- A crash report file, and a clean-machine test of the Nuitka build.

**Done when:** the user approves the release.

## Risks

| Risk | What we do about it |
|---|---|
| A moved table is also read somewhere we missed | Search the ROM for every reference, and M5's nothing-changed test |
| Story points have wrong switches | Work them out from the event scripts, mark each as unverified until played |
| Chest changes break existing saves | Keep the original numbers where possible, warn on export |
| Definitions written for 1.0 are wrong for 1.1 | Check every table against the ROM in M1, and never use addresses from code comments |
| Nuitka problems with PySide6 | Build in M2, then again at each milestone |
| Code reused from the FF5 editor is flawed | Review and test each piece before using it |

## Before the first push

- User has said to push, and chosen public or private.
- No ROM, save, export or extracted data in any commit.
- The commit email is one the user is happy to make public.
- README credits the disassembly, ff4kster and the community research behind it.
