"""An open project: the current state of every table, with undo and redo."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ff4workshop.errors import DataError, ProjectError
from ff4workshop.model.entries import Entries, split, with_more
from ff4workshop.project.document import Project
from ff4workshop.rom.image import RomImage
from ff4workshop.schema.tables import Schema, Table, load_schema


@dataclass
class Step:
    """One undoable change. Keeps each table's state before and after."""

    name: str
    place: Any = None
    """Where in the game the change was made, so that undo can show it."""
    before: dict[str, Entries] = field(default_factory=dict)
    after: dict[str, Entries] = field(default_factory=dict)
    merge: Any = None
    """Following steps with the same mark join this one, such as letters typed in a row."""
    size_changed: bool = False
    """True if this step switched between the original and the expanded ROM."""


class Session:
    def __init__(self, rom: RomImage, project: Project) -> None:
        self.rom = rom
        self.project = project
        self.schema: Schema = load_schema()
        self._original: dict[str, Entries] = {}
        self._current: dict[str, Entries] = {}
        self._undo: list[Step] = []
        self._redo: list[Step] = []
        self._open: Step | None = None
        self.watcher: Callable[[Step], None] | None = None
        """Called at the end of each step, when it can still change more or refuse it."""
        self._apply(project.edits)
        self.expanded = project.expanded
        """True if the ROM will have 2 MB. Change it with set_expanded."""
        self.version = 0
        """Goes up whenever anything in the tables can have changed."""
        self._saved: tuple | None = self._state()

    @classmethod
    def new(cls, rom: RomImage, name: str) -> "Session":
        if rom.path is None:
            raise ProjectError("A project needs a ROM file")
        return cls(rom, Project(name, rom.path))

    @classmethod
    def open(cls, path: Path | str) -> "Session":
        project = Project.load(path)
        return cls(RomImage.load(project.rom_path), project)

    def copy(self) -> "Session":
        """The same edits in a session of its own. It is quick, because tables never change:
        a change makes a new one."""
        path = self.rom.path or self.project.rom_path
        other = Session(self.rom, Project("Copy", path, expanded=self.expanded))
        other._original, other._current = dict(self._original), dict(self._current)
        return other

    def is_like(self, other: "Session") -> bool:
        """Whether both have the same in every table."""
        changed = self._current.keys() | other._current.keys()
        return self.expanded == other.expanded and all(
            self.entries(key) == other.entries(key) for key in changed
        )

    # Reading

    def table(self, key: str) -> Table:
        """Return a table, following second names to the table that holds the data."""
        try:
            table = self.schema.tables[key]
        except KeyError:
            raise DataError(f"There is no table called {key}") from None
        return self.schema.tables[table.alias_of] if table.alias_of else table

    def original(self, key: str) -> Entries:
        table = self.table(key)
        if table.key not in self._original:
            if table.blank is None:
                found = split(self.rom.data, table)
                if table.more:
                    found = with_more(found, table.more.count, table.more.blank)
                self._original[table.key] = found
            else:
                blocks = (table.blank,) * table.count
                self._original[table.key] = Entries(blocks, tuple(range(table.count)))
        return self._original[table.key]

    def entries(self, key: str) -> Entries:
        table = self.table(key)
        return self._current.get(table.key) or self.original(table.key)

    def changed_tables(self) -> list[str]:
        return [key for key, entries in self._current.items() if entries != self.original(key)]

    # Changing

    @contextmanager
    def step(self, name: str, place: Any = None, merge: Any = None) -> Iterator[None]:
        """Group changes into one undo step. If anything fails, none of them are kept."""
        if self._open:
            yield
            return
        step = self._open = Step(name, place, merge=merge)
        try:
            yield
            if self.watcher:
                self.watcher(step)
        except BaseException:
            self._put(step.before)
            self.expanded ^= step.size_changed
            raise
        finally:
            self._open = None
        step.after = {key: self._current[key] for key in step.before}
        if step.after != step.before or step.size_changed:
            last = self._undo[-1] if self._undo else None
            if merge is not None and last and last.merge == merge and not self._redo:
                last.before = step.before | last.before
                last.after |= step.after
                if last.after == last.before and not last.size_changed:
                    self._undo.pop()  # Everything is as it was before.
            else:
                self._undo.append(step)
            self._redo.clear()

    @contextmanager
    def earlier(self, step: Step) -> Iterator[None]:
        """Read everything as it was before the step that is not finished yet."""
        now = dict(self._current)
        self._put(step.before)
        try:
            yield
        finally:
            self._put(now)

    def end_merge(self) -> None:
        """Make the next change a step of its own."""
        if self._undo:
            self._undo[-1].merge = None

    def set_entry(self, key: str, index: int, data: bytes) -> None:
        """Change an entry. Entries that share its data change too."""
        self._replace(key, index, lambda entries: entries.with_data(index, data))

    def separate(self, key: str, index: int) -> None:
        """Give an entry its own copy of shared data."""
        self._replace(key, index, lambda entries: entries.separated(index))

    def join(self, key: str) -> None:
        """Share data again as the original does, if no entry differs from it any more."""
        entries, original = self.entries(key), self.original(key)
        if entries is original or any(a != b for a, b in zip(entries, original, strict=True)):
            return
        self._replace(key, 0, lambda _: original)

    def _replace(self, key: str, index: int, change: Any) -> None:
        table = self.table(key)
        entries = self.entries(key)
        if not 0 <= index < len(entries):
            raise DataError(f"{table.name} has no entry {index}")
        with self.step(f"Change {table.name}"):
            self._open.before.setdefault(table.key, entries)
            self._put({table.key: change(entries)})

    def _put(self, tables: dict[str, Entries]) -> None:
        self._current.update(tables)
        self.version += 1

    def set_expanded(self, on: bool) -> None:
        """Choose between the original ROM size and 2 MB."""
        if on != self.expanded:
            with self.step("Expand the ROM" if on else "Use the original ROM size"):
                self.expanded = on
                self._open.size_changed ^= True

    # Undo

    @property
    def undo_name(self) -> str | None:
        return self._undo[-1].name if self._undo else None

    @property
    def last_mark(self) -> Any:
        """What the last step was marked with, so that steps in a row can be one together."""
        return self._undo[-1].merge if self._undo else None

    @property
    def redo_name(self) -> str | None:
        return self._redo[-1].name if self._redo else None

    def undo(self) -> Any:
        """Undo a step. Return the place it was made."""
        if not self._undo:
            return None
        step = self._undo.pop()
        self._put(step.before)
        self.expanded ^= step.size_changed
        self._redo.append(step)
        return step.place

    def redo(self) -> Any:
        if not self._redo:
            return None
        step = self._redo.pop()
        self._put(step.after)
        self.expanded ^= step.size_changed
        self._undo.append(step)
        return step.place

    # Saving

    @property
    def is_dirty(self) -> bool:
        return self._state() != self._saved

    def _state(self) -> tuple[dict[str, Any], bool]:
        return self.edits(), self.expanded

    def save(self, path: Path | str | None = None) -> None:
        edits = self.edits()
        self.project.edits = edits
        self.project.expanded = self.expanded
        self.project.save(path)
        self._saved = edits, self.expanded

    def forget_saved(self) -> None:
        """The project has changes that are not in the user's file."""
        self._saved = None

    def edits(self) -> dict[str, Any]:
        """Describe every difference from the original ROM."""
        result = {}
        for key in sorted(self.changed_tables()):
            original, current = self.original(key), self._current[key]
            first_new = len(original.blocks)
            own = sorted(
                (i for i, ref in enumerate(current.refs) if ref >= first_new),
                key=lambda i: current.refs[i],
            )
            data = {}
            for ref, block in enumerate(current.blocks):
                user = current.refs.index(ref)
                before = original[user] if ref >= first_new else original.blocks[ref]
                if block != before:
                    data[str(user)] = block.hex()
            result[key] = {"own": own, "data": data}
        return result

    def _apply(self, edits: dict[str, Any]) -> None:
        for key, edit in edits.items():
            table = self.table(key)
            entries = self.original(key)
            for index in (*edit.get("own", []), *map(int, edit.get("data", {}))):
                if not 0 <= index < len(entries):
                    raise ProjectError(f"The project changes {table.name} {index}, not in the ROM")
            for index in edit.get("own", []):
                entries = entries.separated(index)
            for index, data in edit.get("data", {}).items():
                entries = entries.with_data(int(index), bytes.fromhex(data))
            self._current[table.key] = entries
