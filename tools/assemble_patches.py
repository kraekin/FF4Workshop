"""Assemble the patches with asar and store the changed bytes as JSON.

Run with: uv run python tools/assemble_patches.py
Needs the clean ROM in the project root and asar 1.91, which is not part of the project.
Set ASAR to its path if it is not in the usual place. The app itself needs neither.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from ff4workshop.rom.image import RomImage

ROOT = Path(__file__).parents[1]
PATCHES = ROOT / "src/ff4workshop/patches"
ASAR = Path(os.environ.get("ASAR", ROOT.parent / "asar/asar.exe"))
_SIZE = {"graphics": 0x300000}
_USUAL_SIZE = 0x200000
_HEADER = range(0x7FC0, 0x7FE0)
VACATED = range(0x98000, 0x99700)
"""Data that the expanded ROM has elsewhere. New code is there, so it is empty before a patch."""
_JOIN = 4
"""Changes closer together than this are stored as one."""


def assemble(source: Path, rom: bytes) -> dict:
    size = _SIZE.get(source.stem, _USUAL_SIZE)
    before = bytearray(rom + b"\xff" * (size - len(rom)))
    before[VACATED.start : VACATED.stop] = b"\xff" * len(VACATED)
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "patched.sfc"
        target.write_bytes(before)
        command = [ASAR, "--fix-checksum=off", source, target]
        done = subprocess.run(command, check=False, capture_output=True, text=True)
        if done.returncode:
            raise SystemExit(f"{source.name} cannot be assembled\n{done.stdout}{done.stderr}")
        after = target.read_bytes()
    if len(after) != len(before):
        raise SystemExit(f"{source.name} changed the size of the ROM")
    places = [i for i in range(size) if before[i] != after[i] and i not in _HEADER]
    changes, start = [], None
    for at, following in zip(places, [*places[1:], size * 2], strict=True):
        start = at if start is None else start
        if following - at > _JOIN:
            old, new = before[start : at + 1].hex(), after[start : at + 1].hex()
            changes.append({"offset": f"0x{start:06X}", "before": old, "after": new})
            start = None
    return {"source": source.name, "changes": changes}


def main() -> int:
    rom = next(
        RomImage.load(path).data
        for path in ROOT.glob("*.s[fm]c")
        if path.stat().st_size <= 0x100200
    )
    for source in sorted(PATCHES.glob("*.asm")):
        result = assemble(source, bytes(rom))
        text = json.dumps(result, indent=1) + "\n"
        source.with_suffix(".json").write_text(text, encoding="utf-8", newline="\n")
        print(f"{source.stem}: {len(result['changes'])} changes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
