# User guide

How to change Final Fantasy IV with FF4Workshop. You do not need to know anything about ROMs or
code. Point at a button to read what it does. If something is greyed out, pointing at it says why.

- [The basics](#the-basics)
- [Trying your changes in the game](#trying-your-changes-in-the-game)
- [Painting maps](#painting-maps)
- [Chests, doors, events and characters](#chests-doors-events-and-characters)
- [Events](#events)
- [Dialogue and text](#dialogue-and-text)
- [Items, spells, characters, monsters and battles](#items-spells-characters-monsters-and-battles)
- [Graphics](#graphics)
- [Battle animations](#battle-animations)
- [Music and sound](#music-and-sound)
- [Cutscenes](#cutscenes)
- [Larger ROMs](#larger-roms)
- [Sharing your work](#sharing-your-work)
- [When something goes wrong](#when-something-goes-wrong)
- [Keys](#keys)

## The basics

**Start a project.** Choose **File > New project from ROM** and pick your copy of Final Fantasy II
(US), version 1.1. The editor only reads that file and never changes it.

**Save it.** **File > Save project** writes a project file with your changes in it. The project
needs your ROM again the next time you open it, so keep the ROM where it is.

**Undo.** Every change can be undone with **Ctrl+Z**, in every window. Most windows also have a
**Restore original** button for one thing at a time.

**The main window.** The list of maps is on the left, the map is in the middle, and the panels on
the right belong to what you are doing. Three buttons at the top decide what that is:

| Button | What you do there |
|---|---|
| **Tiles** (F1) | Paint the map and change its music, battles and colours |
| **Objects** (F2) | Place chests, doors, events and characters |
| **Events** (F3) | Change what happens on this map, step by step |

Everything else is in the menus **Game data**, **Graphics** and **Music**.

**Things that are shared.** The game often uses one thing in several places. Many towns share a
layout, for example. The editor tells you when that is so, and asks if you want to change it
everywhere or make a separate copy.

## Trying your changes in the game

You need a SNES emulator, such as [MesenCE](https://github.com/nesdev-org/MesenCE). The editor asks for it the first
time. You can choose another one with **Test > Choose emulator**.

- **On a map:** click a tile and press **F5**. The game starts there.
- **An event:** choose it in Events, then use **Start beside it** or **Run it now**.
- **A battle:** press **F6**, or use **Test battle** on the page of a monster or battle.
- **A text or cutscene:** its window has a button to show it in the game.

**Story points** (F7) decide how far the story is when a test starts, and who is in the party. You
can also import one of your own saves. In the **Test** menu you can turn random battles on, or make
the party very strong.

A test uses a temporary copy of the game. It never changes your ROM or your own saves.

## Painting maps

Choose a tile on the right and paint with one of the tools:

| Tool | What it does |
|---|---|
| **Select** (S) | Drag to select an area, then drag it to move it. Click a tile to see what it does |
| **Pencil** (P) | Paints with the chosen tiles |
| **Rectangle** (R) | Fills a rectangle |
| **Fill** (F) | Fills connected tiles that are the same. With Shift, all of them |
| **Room** (O) | Drag a rectangle to get a floor with walls and corners |
| **Pick** (I) | Takes a tile from the map. A right-click does this with any tool |

- **Layers:** most maps have two layers. **L** switches between them.
- **Copy and paste:** select an area and copy it. The tiles follow the mouse, and a click puts them down. Hold
  Shift to put them down several times. Ctrl+V takes them up again.
- **Move:** drag the selected tiles, or use the arrow keys. What was under them comes back when they move on.
  Hold Ctrl while you drag to make a copy.
- **Cut and clear:** Ctrl+X and Del fill the hole with the tile that is most common around it.
- **Stamps:** the **Stamps** page has ready-made furniture, houses, trees and stairs for the tileset. Save a
  selection there under a name to use it again on any map with that tileset.
- **Rooms:** the **Rooms** page has what the Room tool can draw: rooms, caves and houses, but also carpets,
  islands, ledges and castle walls. For walls of your own, select a whole room on a map, and choose **Take from
  selection**. The furniture in it does not matter.
- **Getting around:** the arrows above the map list go back and forward, and **Recent maps** has the last ones.
  **Fit** in the zoom box shows the whole map.
- **What a tile does:** the **Tile** page says who can walk there, and if it hurts, saves the game or
  starts battles. **Walkable** (W) shows this on the map in colours.
- **The map itself:** the **Map** page has its title, music, tileset, colours, battles and weather.

**Your own tileset or colours:** many maps share a tileset, so drawing on one changes them all. Click
**Make my own copy** under **Tileset** or **Colours** on the Map page, give it a name, and choose if only
this map gets it or all maps with the original. Then change its tiles, graphics and colours as you
like. The window **Graphics and colours** has the same for tilesets, under the list of **Map tiles**.
The button becomes a menu to rename or delete it. Its maps get the original back if you delete
it. There is room for 32 tilesets and 32 sets of colours, and they need the
[3 MB ROM](#larger-roms).

**Tiles from other tilesets:** click **Add tiles from other tilesets** under the tiles, or choose
**Graphics > Build tilesets**. On the left is your tileset. It has to be your own copy, or a new empty one.
On the right, choose any tileset, and drag over the tiles you want. **Add** puts them in places that are
not used, or drag them to a place on the left.

- **Colours:** a tileset can show 7 rows of colours. While a row is free, and the colours are your own, tiles
  bring theirs along. After that they get the nearest colours that are there. The airships have more
  colours than other tilesets, so their tiles can look a little different.
- **Room:** there can be 128 tiles, 368 pieces of 8 by 8 pixels, and 4 groups of pieces that move. The window
  counts them. **Clear unused** empties every tile that no map has, which can also free rows of colours.
- **Movement:** if all 4 groups are taken, a tile that moves stands still. Blinking lights and the flowing
  water of caves only work in a copy of a tileset that has them.
- Tiles keep what they do, such as who can walk there. Parts of a tile without a colour show layer 2.
- An empty tileset gets colours of the same name. A map gets both when you choose the tileset for it.

**A new room:** click **New room** below the map list. The game has 17 map numbers that are free: 10 that can be
reached from the overworld, and 7 from the underground and the moon. There are two ways to start:

- **Empty room:** choose a title, tileset, colours, music and battle scene, and the tile that fills
  the room. Then draw the rest yourself.
- **Copy of a map:** the new room gets the tiles, colours and music of another map. Tick the box below to copy
  its chests, doors, events and characters too. That only works between maps on the same side.

**A magnetic map:** tick **Magnetic, as in Cave Magnes** on the Map page. Whoever wears metal cannot act in
battles there. **If that is everyone, the battle is lost at once**, so let the player find or buy other
gear first. It ends when the Dark Elf is beaten, except for chests with a battle.

**World maps** are at the top of the list. Their tiles also say which vehicles can cross or land.

## Chests, doors, events and characters

In **Objects**, choose **Chest**, **Door**, **Event** or **Character**, and click where it should
go. Hold Shift to add several. Drag things to move them, or use the arrow keys. The panel on the right changes
the one you clicked.

**Several at once:** drag around things, or Ctrl+click them. Then move, copy or delete them together.

- **Chest:** an item or GP, and a battle if it is guarded.
- **Door:** choose the place it leads to on the other map. You can add a door back at the same time.
- **Event:** a tile that runs an event when someone steps on it.
- **Character:** how it looks, how it moves, and what it says. A character is there from the start of
  the game, or appears later through an event.

**Your own sprites:** many characters share a sprite, so drawing on one changes them all. Click
**Make my own copy** under **Looks like**, give it a name, and choose who gets it. Then click **Edit
graphics** and draw. The window **Graphics and colours** has the same under the list of **Characters
on maps**. You can also start with an empty picture.

- A copy moves like its original. An empty one walks in four directions.
- A copy of a party member keeps their colours. All others use the colours of the map, and you
  choose which of its four rows under **Colours**.
- Each sprite that walks has 8 pictures. The first 4 are for walking. The other 4 only show when an event tells
  the character to look down, raise a hand, hold a hand up high or lie on the ground. They are empty in
  copies of most townspeople, so draw them first if an event needs them.
- Events can use your sprites too, in **Change how someone looks**.
- There is room for 64, and they need the [3 MB ROM](#larger-roms).

**Your own battle backgrounds:** click **Make my own copy** under **Battle scene** on the Map page, give it a
name, and choose which maps get it. Then click **Edit background** to draw on it and change its colours. The
graphics window has **New background from this one** under its list too.

- To draw on the whole picture, choose **As in the game** above it. You can also export that as an image, change
  it in another program and import it again.
- A background is made of up to 40 pieces, which are repeated, so what you draw shows at every place that has
  the same piece. A copy keeps the arrangement of the original, so
  choose one that is close to what you want.
- Some backgrounds have a second set of colours, such as the night of Field. A copy has both. **Other battle
  colours** on the Map page shows the second one.
- On the world maps, choose yours in **Game data > Battles**, under **Backgrounds on the world maps**.
- In caves with water, battles on the water have a background with water. A map with your own background shows
  yours everywhere.
- There is room for 15, and they need the [3 MB ROM](#larger-roms).

Things only work on tiles that run them. If a tile does not, the editor says so, and **Use a tile
that works** fixes it.

## Events

In **Events**, choose one on the right. Its steps are under the map. Click a step to change it, or
use **Add step** for a new one. When people walk, the map shows their path.

**Conditions.** An event can have several cases, such as one line before a battle and another after
it. **Runs only when** decides which case is used. The first one that fits is the one that runs.

**Switches** remember what has happened in the story. **Game data > Switches and events** lists all
of them, shows where each is used, and lets you give them names.

**Steps the original game does not have:**

| Step | What it does |
|---|---|
| **If** | Checks a switch, an item, GP, the party, a counter or chance, and goes one of two ways |
| **Change a counter** | Counts something. Counters are kept in the saved game |
| **Put a counter into a text** | Shows the number in the next text |
| **Run another event** | Runs its steps, then goes on |
| **Move the camera** | Looks somewhere else. It comes back by itself when the event ends |
| **Show a bubble** | A "!" or "?" above someone |
| **Change how someone looks** | Gives a character another sprite |
| **Change the weather** | Rain, snow or fog |
| **Choose the next screen change** | How the screen changes on the way to the next place |

They need the [2 MB ROM](#larger-roms).

## Dialogue and text

**Game data > Dialogue and text** has every line, name and menu text. The preview looks as it does in
the game. If a row is too long, the editor marks it, and **Fix long rows** breaks it up for you.
**Insert** adds things such as a character's name or a pause.

You can also find and replace words in all texts.

## Items, spells, characters, monsters and battles

Each has a window in the **Game data** menu, and they all work in the same way: a list on the left, and
the page of the chosen thing on the right. Pages show where a thing is used, and take you there.

- **Characters** also has level growth, starting gear, and the level someone has when they join.
- **Monsters** has their stats, drops, attacks and scripts. **New monster** adds one of your own, with
  its own picture if you like.
- **Battles** has who fights and where they stand, and which battles you meet on each map.

## Graphics

**Graphics > All graphics and colours** has every picture in the game. Choose a group and a picture,
then draw.

- **Colours:** each picture can only use its own few colours. Change one on the right, and everything
  that shares it changes too. The window says what that is.
- **Rows of colours:** a map tile is made of four pieces of 8 by 8 pixels, and each piece can only use
  one row of colours. **Colour row** (C) gives the piece you click the row of the chosen colour. An
  empty piece takes the row you draw in.
- **New tile** (N) opens an empty map tile to draw on, in a place that no map uses. Then paint with it
  on the map. A tileset has 128 tiles. Those of the original have little or no room for more
  graphics, so make your own tileset first.
- **As in the game** shows the finished tiles. **All pieces** shows what they are made of, and a piece
  can be in several tiles.
- **One at a time** (T) shows a single pose or tile as large as it fits.
- **Preview:** many pictures show how they look in the game, in the top right corner.
- **Other programs:** the **File** button exports a PNG, imports an image, or opens the picture in
  your own drawing program.

The size of a picture cannot change, because the game needs it.

## Battle animations

**Graphics > Battle animations** shows spells, weapons and items as in a battle. Choose one and press
**Play** (Space). Weapons are used by someone who can equip them. Change the steps, the pictures and
the sounds, and play it again. If several attacks share an animation, **Make own
copy** keeps your changes to one of them.

**Your own pictures and colours:** many weapons share a picture, and many spells too. Click **Make my own
copy** under **Weapon**, **Graphics** or **Colours**, give it a name, and choose who gets it. Then click
**Edit graphics** and draw. The original stays as it is.

- You can also start with an empty picture.
- Every weapon and every attack can choose any of them, yours or the original ones.
- Most weapons only show the first of the two pictures they have. Bows, whips and thrown weapons show both.
- The marks of a hit always have the colours of the weapon, and their pictures are shared by all.
- The graphics window has the same buttons, under the list and under the colours. To get rid of a copy, click
  **Your picture** or **Your colours** and choose **Delete**. Everything that had it gets the original back.
- There is room for 64 weapons, 40 pictures of magic and 64 sets of colours. They need the
  [3 MB ROM](#larger-roms).

## Music and sound

**Music > Music and sound** plays every song and sound effect, and shows the notes in a piano roll. Changes
are heard at once, also while the song plays.

**Notes**

- **Draw** (B) adds notes. A right-click removes one. In a channel that is not used yet, drawing adds the channel.
- **Select** (V) chooses notes. Drag them to move them, or drag the end of one to change its length.
- The coloured numbers choose a channel, and the boxes beside them turn channels off.
- Most songs repeat for ever. Notes cannot go past the end of such a song, so add measures first.

**Measures**

Drag along the numbers above the notes to choose a part of the song in all channels at once.

- Ctrl+C copies it with its instruments, volumes and other commands. A click on the numbers sets the mark, and
  Ctrl+V pastes there over what is there. You can also paste into another song.
- The **Measures** button inserts what you copied, inserts empty measures, and removes measures.

**Commands**

The list on the right has what changes during a channel: instrument, volume, tempo, echo and more. **Add** puts a
new one at the mark. Point at a name in its menu to see what it does. You can also drag the marks above the notes.

**Songs and instruments**

- **Copy song to...** puts a copy of a song in place of another one. Songs 56 to 61 are free: the game never
  plays them, so you can use them for your own music. Then choose your song on a map, in an event or under
  **Where music plays**, which has the songs for battles, vehicles and world maps.
- **Import MIDI...** makes a song from a MIDI file. **Start empty** begins with nothing.
- Choose an instrument in the list on the left to replace it with a WAV file. New instruments need the
  [2 MB ROM](#larger-roms).
- **Save as WAV** keeps what you hear as a sound file.
- Each song has room for 4,096 bytes. The bar under the notes shows how much is used.

## Cutscenes

**Game data > Cutscenes** has the scenes with airships, explosions and flights over the world.
Conversations and people walking around are [events](#events).

Use **New** or **Copy** to make your own. The preview is at the top, and the timeline below it shows
what happens when. **Add object** puts a ship or something else on the map, **Add effect** adds fades,
explosions, sounds and music, and **Add point** gives an object or the camera another place to go to.
To play your cutscene, use the event step **Play a cutscene**.

Most original cutscenes can be changed in the same way. The others have settings, such as how long
they are.

## Larger ROMs

The original ROM is 1 MB and almost full. The number at the bottom right shows the free space for
maps, and a click on it shows all the other parts.

If something needs more space, the editor offers to expand the ROM to 2 MB. The game plays the same.
You can also do it in **File > ROM size and free space**. You need the 2 MB ROM for:

- new monsters, new cutscenes and new instruments
- most changes to the original cutscenes
- the new event steps, weather and screen changes

You can go back to 1 MB as long as your changes fit.

The ROM gets **3 MB** by itself if you make tilesets, colours, sprites, battle backgrounds, or pictures of weapons
and magic of your own, and 2 MB again if you delete them all.

## Sharing your work

- **File > Export patch** makes a small BPS patch. **This is what you share.** Others put it on their
  own copy of the game with a patching program that knows BPS.
- **File > Export ROM** makes a new ROM for you to play. Do not share it: it has the whole game in it.

The editor checks your project first, and says if something would not work.

## When something goes wrong

**The editor closed before I saved.** Your work is kept in the background every 30 seconds. The next
time you start the editor, it offers to restore your changes.

**"Something went wrong".** That is a bug in the editor. You can go on, but save your project under a
new name first. The window shows a short report that helps to find the bug:

- It is anonymous. It only says which version you use, what kind of error it was, and where in the
  editor's code it happened. It has nothing about you, your computer, your ROM or your project.
- It is only saved on your computer. Nothing is sent.
- If the editor closes by itself, it first leaves a rough file of its own on your computer, with
  folder names in it. The next start makes the anonymous report from it and deletes it. It is kept
  apart from the reports, and the window never shows it.
- If you want to help, use **Copy report** and **Report on GitHub**, and add what you were doing.
  That needs a GitHub account, and everybody can see its name.

**Windows warns about the program, or a virus scanner does.** That is common for small programs that
are not signed. The code is public, and you can also [run it from source](../README.md#run-it-from-source).

**The first start takes longer.** The program unpacks itself once, into the folder
`%LOCALAPPDATA%\FF4Workshop`. Later starts are faster.

**I want to remove the editor.** Delete the `.exe` and the folders `%LOCALAPPDATA%\FF4Workshop` and
`%APPDATA%\FF4Workshop`. They also hold your settings, stamps, imported saves and work that you have not
saved yet. Your projects stay where you saved them.

**My ROM is refused.** Only the US version 1.1 works, without any other patches on it.

## Keys

**Everywhere:** Ctrl+Z undo, Ctrl+Y redo, Ctrl+S save.

| Main window | |
|---|---|
| F1, F2, F3 | Tiles, Objects, Events |
| F5, F6, F7 | Test here, test battle, story points |
| Right-click | In Tiles, paint with this tile. In Objects and Events, open the menu |
| Ctrl+right-click | Open the menu, also in Tiles |
| S, P, R, F, O, I | Select, Pencil, Rectangle, Fill, Room, Pick |
| L | Switch the layer you paint on |
| 1, 2, 3 | Show layer 1, layer 2, characters |
| M, W, G, A | Markers, Walkable, Grid, Animate |
| Ctrl+C, X, V, Del | Copy, cut, paste, clear or delete |
| Arrow keys | Move what is selected |
| Ctrl+A, Ctrl+D | Select everything, select nothing |
| Alt+Left, Alt+Right | The map before, the next one |
| Ctrl+wheel, Ctrl+0 | Zoom, fit the map to the window |
| Shift+wheel | Scroll to the side |
| Ctrl+T, K, L, I, M, B, G, U | Text, switches, cutscenes, items, monsters, battles, graphics, music |

| Graphics | |
|---|---|
| S, B, E, L, R, O | Select, Pencil, Eraser, Line, Rectangle, Ellipse |
| F, H, I | Fill, replace a colour, Pick |
| T, G, M | One at a time, grid, mirrored drawing |
| U | Show where a colour is used |

| Music | |
|---|---|
| Space, Home | Play or stop, back to the start |
| V, B | Select, Draw |
| Arrow keys | Move notes. With Ctrl up or down by an octave |
| Ctrl+C, X, V, A | Copy, cut, paste, choose all notes of the channel |
| Del | Remove the notes or the command |
| Ctrl+wheel | Zoom |

| Players | |
|---|---|
| Space | Play or pause |
| Home | Back to the start |
| Comma and period | One frame back or forward |
