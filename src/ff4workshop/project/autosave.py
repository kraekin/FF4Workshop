"""The content of an automatic save: a project, the file it belongs to, and the time.

It is not the user's project file, and never replaces it.
"""

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ff4workshop.errors import ProjectError
from ff4workshop.project.document import SUFFIX, Project
from ff4workshop.project.files import write_atomic
from ff4workshop.project.session import Session

_KEY = "autosave"


@dataclass(frozen=True)
class Leftover:
    """An automatic save that is still there, because the program did not end as usual."""

    file: Path
    name: str
    home: Path | None
    """The user's project file. None if it was never saved."""
    time: datetime


def write(session: Session, file: Path) -> None:
    project = session.project
    now = Project(project.name, project.rom_path, session.edits(), project.notes, session.expanded)
    document = now.document(file)
    home = str(project.path) if project.path else None
    document[_KEY] = {"home": home, "time": datetime.now().isoformat(timespec="seconds")}
    write_atomic(file, json.dumps(document, ensure_ascii=False).encode("utf-8"))


def leftovers(folder: Path) -> list[Leftover]:
    """All that can be read, the newest first."""
    found = []
    for file in folder.glob(f"*{SUFFIX}"):
        try:
            document = json.loads(file.read_text(encoding="utf-8"))
            about = document[_KEY]
            home = Path(about["home"]) if about["home"] else None
            found.append(
                Leftover(file, document["name"], home, datetime.fromisoformat(about["time"]))
            )
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(found, key=lambda one: one.time, reverse=True)


def restore(leftover: Leftover) -> Session:
    """The project as it was, with changes that are not in the user's file yet."""
    try:
        session = Session.open(leftover.file)
    except ProjectError as error:
        raise ProjectError(f"The automatic save cannot be used. {error}") from error
    session.project.path = leftover.home
    session.forget_saved()
    return session
