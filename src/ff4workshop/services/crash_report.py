"""Reports of errors that say nothing about the person or the computer.

A report is not a full error text with private parts taken out, because something could be missed.
It is put together from a few things that are the same for everybody: the version of the editor,
the kind of error, and the places in the editor's own code. Anything else is left out, also the
message of an error, because it can hold the name of a file or something that was typed.
"""

import re
import sys
from collections.abc import Iterator
from importlib.util import find_spec
from pathlib import Path
from types import TracebackType

from ff4workshop import __version__

PACKAGE = "ff4workshop"
_INTRO = """FF4Workshop crash report

This says where in the editor's code an error happened. It holds nothing
about you, your computer, your ROM or your project.
"""
_OUTSIDE = "outside of the editor's code"
_KNOWN = sys.stdlib_module_names | {PACKAGE, "PySide6", "shiboken6"}
"""Where the kinds of errors come from that may be named."""
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|<(?:lambda|module|genexpr|listcomp|dictcomp|setcomp)>")
_MODULE = re.compile(rf"{PACKAGE}(?:\.[a-z0-9_]+)*")
_MOST_PLACES, _FIRST_PLACES = 40, 5
_MOST_ERRORS = 5

_REASONS = {
    "Windows fatal exception: access violation": "access violation",
    "Windows fatal exception: stack overflow": "stack overflow",
    "Windows fatal exception: int divide by zero": "division by zero",
    "Fatal Python error: Segmentation fault": "access violation",
    "Fatal Python error: Aborted": "aborted",
    "Fatal Python error: Illegal instruction": "illegal instruction",
}
"""What Python writes when the whole program ends, and what the report says."""
_BLOCK = re.compile(r"^(?:Current thread|Thread|Stack) .*\(?most recent call first\):$")
_FRAME = re.compile(r'^  File "(.*)", line (\d+) in (.+)$')

_KEPT = 20
_FILE = "crash report {}.txt"


def of_error(error: BaseException) -> str:
    """The report of an error that the editor went on after."""
    parts, seen = [], set()
    now: BaseException | None = error
    while now is not None and id(now) not in seen and len(parts) < _MOST_ERRORS:
        seen.add(id(now))
        title = "Error" if not parts else "While handling this error"
        parts.append(f"{title}: {_kind(now)}\n{_list(_places(now.__traceback__))}")
        now = now.__cause__ or (None if now.__suppress_context__ else now.__context__)
    return _report("The editor ran into an error and kept running.", parts)


def of_sudden_end(raw: str) -> str | None:
    """The report of what Python wrote as the whole program ended. None if it did not crash."""
    lines = raw.splitlines()
    starts = [i for i, line in enumerate(lines) if line.strip() in _REASONS]
    if not starts:
        return None
    lines = lines[starts[-1] :]
    blocks: list[tuple[bool, list[str]]] = []
    for line in lines[1:]:
        if _BLOCK.match(line):
            blocks.append((not line.startswith("Thread"), []))
        elif blocks and (found := _FRAME.match(line)):
            blocks[-1][1].append(_known(_module_of(found[1]), int(found[2]), found[3]))
    # The first of a block is where it happened. In a report, that is the last.
    current = next((places for is_current, places in blocks if is_current), [])
    parts = [f"Error: {_REASONS[lines[0].strip()]}\n{_list(current[::-1])}"]
    return _report("The editor closed by itself.", parts)


def save(report: str, folder: Path) -> Path | None:
    """Write a report, unless there is one that says the same. None if it cannot be written.

    The name is only a number, because a time would say something about the person.
    """
    try:
        folder.mkdir(parents=True, exist_ok=True)
        old = {number: file for file in folder.iterdir() if (number := _number(file))}
        for file in old.values():
            if file.read_text(encoding="utf-8") == report:
                return file
        for number in sorted(old)[: max(0, len(old) - _KEPT + 1)]:
            old[number].unlink()
        file = folder / _FILE.format(max(old, default=0) + 1)
        with file.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(report)
    except (OSError, UnicodeDecodeError):
        return None
    return file


def _number(file: Path) -> int:
    found = re.fullmatch(_FILE.format(r"(\d{1,9})").replace(".txt", r"\.txt"), file.name)
    return int(found[1]) if found else 0


def _report(what: str, parts: list[str]) -> str:
    return "\n".join((_INTRO, f"Version: {__version__}", f"What happened: {what}", "", *parts))


def _kind(error: BaseException) -> str:
    kind = type(error)
    known = str(kind.__module__).partition(".")[0] in _KNOWN and _NAME.fullmatch(kind.__name__)
    return kind.__name__ if known else "a kind that is not the editor's"


def _places(trace: TracebackType | None) -> Iterator[str]:
    while trace is not None:
        code = trace.tb_frame.f_code
        module = trace.tb_frame.f_globals.get("__name__")
        # Code that was made while the editor runs can have the name of the module that made it.
        same = module == _module_of(code.co_filename)
        yield _known(module if same else None, trace.tb_lineno, code.co_name)
        trace = trace.tb_next


def _module_of(file: str) -> str | None:
    """The module of the editor that a file belongs to. None for all other files."""
    parts = re.split(r"[\\/]", file)
    if PACKAGE not in parts[:-1] or not parts[-1].endswith(".py"):
        return None
    start = len(parts) - 1 - parts[::-1].index(PACKAGE)
    inside = [*parts[start:-1], parts[-1].removesuffix(".py")]
    name = ".".join(inside[:-1] if inside[-1] == "__init__" else inside)
    return name if _is_ours(name) else None


def _is_ours(module: str) -> bool:
    """Whether the editor has this module. A folder of the person can have the same name."""
    if not _MODULE.fullmatch(module):
        return False
    try:
        return find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def _known(module: str | None, line: int, function: str) -> str:
    if module is None:
        return _OUTSIDE
    name = function.rpartition(".")[2]
    shown = name if _NAME.fullmatch(name) else "a function"
    return f"{module.removeprefix(PACKAGE + '.')}, line {line}, in {shown}"


def _list(places) -> str:
    """The places from the first to the last. Others next to each other are named once."""
    rows: list[str] = []
    for place in places:
        if place != _OUTSIDE or rows[-1:] != [_OUTSIDE]:
            rows.append(place)
    if len(rows) > _MOST_PLACES:
        rows[_FIRST_PLACES : _FIRST_PLACES - _MOST_PLACES] = ["..."]
    return "".join(f"  {row}\n" for row in rows or ["place not known"])
