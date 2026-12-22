# Working on FF4Workshop

FF4Workshop is a Python and PySide6 editor for Final Fantasy IV (US "Final Fantasy II"
1.1, SNES).

**Start of a session:** read [STATUS.md](STATUS.md), then [HANDOFF.md](HANDOFF.md), then
the current milestone in [PLAN.md](PLAN.md). Read
[docs/ENGINE_NOTES.md](docs/ENGINE_NOTES.md) before touching ROM data.

## Rules that must not be broken

1. **Never commit or upload ROMs, saves, exports or data extracted from the ROM.** Check
   `git status` before each commit.
2. **Never write to the source ROM.** Exports go to a new file.
3. **Never push, create the GitHub repo or publish a release until the user says so.**
4. **Leave gameplay testing to the user.** Do not run or automate an emulator unless they
   ask. Run automated tests yourself.
5. **Do not copy code or config files from ff4kster.** It has no license.

## ROM data

- Support the clean US 1.1 ROM only. Identify it by hash, not by file name.
- Prove a format from the ROM and the loading code before writing to it. Do not guess.
- The `@xxxx` labels in the disassembly are not 1.1 addresses. Find the bytes in the ROM.
- Copy unedited data as it is. Many original maps would change if re-encoded.
- Keep unknown bytes and bits when editing a record, and label them as unknown.
- Check every read and write for bounds, bank crossings and overlaps. Refuse to export
  rather than cut data short.
- Engine patches check the original bytes first and fail if they differ.
- When data is shared, show what else uses it before changing it.
- Record new engine facts in the engine notes, with how they were proven.

## Code

- Python 3.12, type hints, small modules. Aim for under 400 lines a file.
- The UI never handles ROM offsets. Follow the layers in PLAN.md.
- Every edit can be undone. One brush stroke is one undo step.
- Keep painting fast: redraw changed tiles, not the whole map.
- Packaged builds are always one single `.exe`: `uv run python tools/build_app.py`.
- Do not add a dependency without a clear need. Mention it to the user.
- Code from `D:\RomHacking\SNES\ff5` may be reused. It was written by another AI model, so
  read it fully, check that it suits FF4, and add tests before relying on it. Do not edit
  that folder.
- Keep credit to the disassembly in files that adapt its definitions.

## User interface

- Use the `pyside-gui` skill and its kit. Check screenshots before handing over UI work.
- Follow the main window design in PLAN.md. The user has approved it: map list on the
  left, two stacked panels on the right, event drawer under the map.
- Put names and plain language first. Keep hex behind "Technical details".
- Editing must never require knowing an address or an opcode.
- Disabled features say why.

## Tests

- Run `uv run pytest` before each commit.
- ROM tests use the ROM in the project root and skip if it is missing. Tests that can run
  without a ROM use made-up data.
- Every codec has a round-trip test. Every milestone keeps the unedited export identical.
- Every milestone ships a test sheet that starts each check with one click. Add it to
  `data/test_sheets.json`. If a feature
  takes long to reach in the game, add a story point for it.

## Documents

| File | Rule |
|---|---|
| STATUS.md | At most 40 lines. Current state only, no history. Rewrite, never append. |
| HANDOFF.md | At most 80 lines. Rewrite after every milestone, and before a long pause. Must let a new session continue without the old conversation. |
| PLAN.md | Changes only when a decision changes. Agree changes with the user. |
| docs/ENGINE_NOTES.md | Proven facts about the game. Grows over time. |

History belongs in git commits.

## Finishing a milestone

1. Tests pass, and the app has been checked by screenshot.
2. The test sheet is ready.
3. STATUS.md, HANDOFF.md and the engine notes are up to date.
4. Commit on `main`, with the milestone in the message.
5. Stop, and give the user the test sheet. Start the next milestone when they say so.

## Local paths

| What | Where |
|---|---|
| ROM | Project root, ignored by git |
| Disassembly | `reference/ff4`, ignored |
| ff4kster | `reference/ff4kster`, ignored |
| Mesen | `D:\RomHacking\Emulators\Mesen.exe` |
| asar 1.91 | `D:\RomHacking\SNES\asar\asar.exe` |

These are for development only. The app must not depend on them.
