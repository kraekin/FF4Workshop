# FF4Workshop

> **Only for the US release, Final Fantasy II version 1.1.** It does not work with the Japanese
> release of Final Fantasy IV, or with any other version.

A desktop editor for Final Fantasy IV on the SNES. Change the maps, events, battles, graphics,
music and cutscenes, then start the game right where you made the change.

| Maps | Events |
|---|---|
| [![The Town of Baron in the map editor](docs/images/maps.png)](docs/images/maps.png) | [![An event in Village Mist, with the path of the party on the map](docs/images/events.png)](docs/images/events.png) |
| **Cutscenes** | **Graphics** |
| [![The Red Wings bomb Damcyan, above the timeline of the cutscene](docs/images/cutscenes.png)](docs/images/cutscenes.png) | [![A boss in the graphics editor, next to its preview in battle](docs/images/graphics.png)](docs/images/graphics.png) |

**[Download the beta](https://github.com/kraekin/FF4Workshop/releases)**: one `.exe`, with nothing to install.

> **This is a beta.** All planned features are in, and each one was tested in the game. The game has
> not been played all the way from New Game to the credits with an edited ROM yet. There should not be
> any major problems, but if you find one, please report it on the
> [Issues tab](https://github.com/kraekin/FF4Workshop/issues). Keep a copy of your project now and then.

## What you need

- Windows 10 or 11.
- Your own copy of the game: **Final Fantasy II (US), version 1.1**. No other version works, and
  the editor tells you if yours is a different one.
- To test your changes, a SNES emulator. [MesenCE](https://github.com/nesdev-org/MesenCE) is the one used during
  development.

This project does not include or distribute ROMs or game data, so please do not ask for them.

## What you can edit

**Maps**
- Paint all 383 maps and the three world maps, with fill, copy and paste, ready-made stamps, and a tool
  that draws whole rooms.
- Place chests, doors, event triggers and NPCs, and make new rooms, from a copy or from scratch.
- Change tilesets, tile properties, music, encounters and colours.

**Events and story**
- Edit every event script in plain language, with the path of each character shown on the map.
- See where every story switch is used.
- Edit all dialogue, names and menu texts, with a preview in the game's own font.
- Make new cutscenes on a timeline, and change the original ones.

**Game data**
- Items, spells, commands, shops, inns, characters, level growth and starting gear.
- Monsters, their attacks and scripts, battle formations and encounters. You can add up to 31 new
  monsters.

**Graphics**
- Draw tiles, sprites, portraits, monsters, battle backgrounds and the font, or import images.
- Change palettes and battle animations, with a preview.
- Add your own tilesets, colours, character sprites, battle backgrounds, and weapon and spell
  pictures. A tileset can be built from the tiles of others.

**Music and sound**
- Play and edit every song and sound effect in a piano roll. Copy songs, and copy, insert and remove
  measures.
- Import MIDI files as songs, and WAV files as instruments.

**Things the original game cannot do**
- Events with if and otherwise, counters, and events that run other events.
- A camera that moves without the party, and "!" and "?" bubbles.
- Rain, snow and fog, and other screen changes between rooms.

These need the larger 2 MB ROM, and so do new monsters, new cutscenes and most changes to the
original ones. Your own added graphics need 3 MB. The editor can expand the ROM for you, and the
game itself plays the same.

## Getting started

1. Choose **File > New project from ROM** and pick your ROM. It is only read, never changed.
2. Pick a map on the left. **Tiles**, **Objects** and **Events** in the toolbar decide what you
   edit.
3. To try something out, hold Ctrl, right-click a tile and choose **Test here**. The first time,
   the editor asks for your emulator. You can also start at a point in the story or go straight into
   a battle.
4. Save your project. It only holds your changes, and every edit can be undone.
5. When you are done, choose **File > Export ROM** for a new ROM, or **File > Export patch** for a
   BPS patch. To share your work, share the patch and not the ROM.

The [user guide](docs/GUIDE.md) explains the rest.

## Run it from source

You need [Git](https://git-scm.com/) and [uv](https://docs.astral.sh/uv/). uv installs the right
Python and everything else by itself.

```
git clone https://github.com/kraekin/FF4Workshop.git
cd FF4Workshop
uv run ff4workshop
```

To build a single `FF4Workshop.exe` in the `build` folder, you also need Visual Studio 2022 with
the C++ tools:

```
uv run python tools/build_app.py
```

To run the tests, put your ROM in the project folder. Without it, the tests that need it are
skipped.

```
uv run pytest
```

[docs/ENGINE_NOTES.md](docs/ENGINE_NOTES.md) describes how the game stores its data, and how each
fact was proven.

## Credits

Created by Kraekin, with assistance from AI.

- [everything8215/ff4](https://github.com/everything8215/ff4), the disassembly whose data
  definitions this project builds on (GPL-3.0).
- [ff4kster](https://github.com/pinkpuff/ff4kster) by pinkpuff, and the community research
  it documents, for knowledge of how the game works.

## License

[GPL-3.0-only](LICENSE). Not affiliated with or endorsed by Square Enix.
