# Handoff

Written after planning, 2026-12-21. Rewrite this file after every milestone.

## Where things stand

The plan, rules and engine notes are written. There is no application code. The GitHub
repo has not been created and nothing has been pushed.

## What the user has decided

- US 1.1 ROM only. GPL-3.0, so the disassembly's definitions can be adapted.
- Main window layout as drawn in PLAN.md, with stacked right panels.
- Optional 2 MB expansion, because they want to add more than the original game had.
- They do all gameplay testing, and it must be quick to reach anything.
- FF5 editor code may be reused after a careful check.
- First alpha once map editing is done. Music, battle animations and gameplay patches
  come later, before 1.0.

## What has been proven

Throwaway scripts, not kept, read these correctly from the 1.1 ROM: monster and item
names, sample monster stats, dialogue, map titles, all map layouts, and full renders of
Town of Baron, the Baron throne room and Baron Castle. Findings are in the engine notes.

**Not proven yet:** starting the game on a chosen map, any moved table, and most of the
173 definitions. The first two are only read from code.

## Next: M1

1. Set up `pyproject.toml`, the uv environment (Python 3.12), pytest and ruff.
2. Write the `rom` package: load, strip header, identify, addresses, checksum.
3. Convert `reference/ff4/vanilla/ff4-en-rip.json` into our own definitions in
   `schema/`, with credit. It holds 173 tables, and script and text encodings.
4. Write the codecs, then a test that decodes and re-encodes every table.
5. Write the project file, undo and export.

FF5 modules to review first, in `D:\RomHacking\SNES\ff5\src\ff5editor`:
`rom/image.py`, `rom/checksum.py`, `rom/export_buffer.py`, `project/document.py` and
`project/files.py`. For M2 and M4: `ui/map_canvas.py`, `ui/tile_palette.py` and
`services/tile_edits.py`. FF5 is HiROM and FF4 is LoROM, so its address code does not
carry over.

## Watch out for

- Disassembly `@xxxx` labels are not 1.1 addresses.
- Definitions name the 1.0 ROM. They have matched 1.1 so far, but check each one.
- Re-encoding untouched maps changes them. Copy the original bytes.
- `python` on this machine is a conda install. Use `uv run`.
