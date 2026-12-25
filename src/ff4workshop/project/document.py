"""The .ff4proj file: a reference to the ROM, and the edits made to it."""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ff4workshop import __version__
from ff4workshop.errors import ProjectError
from ff4workshop.project.files import is_same_file, write_atomic
from ff4workshop.rom.image import SUPPORTED_SHA1

FORMAT = 1
SUFFIX = ".ff4proj"


@dataclass
class Project:
    name: str
    rom_path: Path
    edits: dict[str, Any] = field(default_factory=dict)
    """For each table, {"own": [entries given their own copy], "data": {entry: hex}}."""
    notes: str = ""
    expanded: bool = False
    """True if the ROM is exported with 2 MB, to have room for more."""
    path: Path | None = None

    def save(self, path: Path | str | None = None) -> None:
        target = Path(path) if path else self.path
        if target is None:
            raise ProjectError("Choose where to save the project")
        if target.suffix.lower() != SUFFIX:
            raise ProjectError(f"Project files must end in {SUFFIX}")
        if is_same_file(target, self.rom_path):
            raise ProjectError("The project cannot replace the ROM")
        text = json.dumps(self.document(target), indent=1, ensure_ascii=False) + "\n"
        if target.exists():
            write_atomic(target.with_name(target.name + ".bak"), target.read_bytes())
        write_atomic(target, text.encode("utf-8"))
        self.path = target.resolve()

    def document(self, target: Path) -> dict[str, Any]:
        """What is written to a file at this place."""
        return {
            "format": FORMAT,
            "editor": __version__,
            "name": self.name,
            "rom": {"path": _relative(self.rom_path, target), "sha1": SUPPORTED_SHA1},
            "notes": self.notes,
            "expanded": self.expanded,
            "edits": self.edits,
        }

    @classmethod
    def load(cls, path: Path | str) -> "Project":
        source = Path(path)
        try:
            document = json.loads(source.read_text(encoding="utf-8"))
        except OSError as error:
            raise ProjectError(f"Could not read {source}: {error.strerror or error}") from error
        except ValueError as error:
            raise ProjectError(f"{source.name} is damaged or is not a project file") from error
        if not isinstance(document, dict) or "format" not in document:
            raise ProjectError(f"{source.name} is not a project file")
        if document["format"] != FORMAT:
            raise ProjectError(f"{source.name} was made by a newer version of FF4Workshop")
        try:
            rom, edits = document["rom"], document["edits"]
            if rom["sha1"] != SUPPORTED_SHA1:
                raise ProjectError(f"{source.name} is for a different ROM")
            _check_edits(edits)
            rom_path = (source.resolve().parent / rom["path"]).resolve()
            expanded = document.get("expanded", False)
            if type(expanded) is not bool:
                raise ProjectError(f"{source.name} has a damaged ROM size")
            name, notes = document["name"], document["notes"]
            return cls(name, rom_path, edits, notes, expanded, source.resolve())
        except (KeyError, TypeError, AttributeError, ValueError) as error:
            raise ProjectError(f"{source.name} is damaged: {error!r}") from error


def _check_edits(edits: Any) -> None:
    for table, edit in edits.items():
        if not set(edit) <= {"own", "data"}:
            raise ProjectError(f"The project has an unknown kind of edit in {table}")
        if any(type(index) is not int for index in edit.get("own", [])):
            raise ProjectError(f"The project has a damaged edit in {table}")
        for index, data in edit.get("data", {}).items():
            int(index)
            bytes.fromhex(data)


def _relative(target: Path, document: Path) -> str:
    """Prefer a relative path, so a folder with both files can be moved."""
    try:
        return Path(os.path.relpath(target.resolve(), document.resolve().parent)).as_posix()
    except ValueError:  # Different drives on Windows
        return target.resolve().as_posix()
