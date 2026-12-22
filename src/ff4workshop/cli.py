"""The ff4workshop command. Without a subcommand it opens the editor."""

import argparse
import sys
import textwrap
from pathlib import Path

from ff4workshop import __version__
from ff4workshop.errors import WorkshopError
from ff4workshop.project.session import Session
from ff4workshop.rom.image import RomImage
from ff4workshop.schema.tables import load_schema
from ff4workshop.services.export import build_rom, export_patch, export_rom, space_report
from ff4workshop.services.verify import verify_all


def _check(rom_path: Path) -> int:
    rom = RomImage.load(rom_path)
    print("Clean US 1.1 ROM.")
    reports = verify_all(load_schema(), rom.data)
    rebuilt = sum(report.rebuilt for report in reports)
    print(f"{rebuilt} of {len(reports)} tables rebuild to the original bytes.")
    problems = [report for report in reports if report.problems]
    for report in problems:
        more = f" (and {len(report.problems) - 1} more)" if len(report.problems) > 1 else ""
        print(f"  {report.table.name}: {report.problems[0]}{more}")
    raw = [report.table.key for report in reports if report.codec == "none"]
    print(f"{len(reports) - len(raw)} tables decode and encode. {len(raw)} are kept as raw data:")
    print(textwrap.fill(", ".join(raw), 90, initial_indent="  ", subsequent_indent="  "))
    session = Session.new(rom, "Check")
    identical = build_rom(session) == rom.data
    print(f"An unedited project exports {'an identical' if identical else 'A DIFFERENT'} ROM.")
    for expanded, size in ((False, "original"), (True, "expanded")):
        print(f"\nFree space in the {size} ROM:")
        for use in space_report(session, expanded):
            print(f"  {use.name:34} {use.free:6,} of {use.size:7,} bytes")
    return 0 if identical and rebuilt == len(reports) and not problems else 1


def _build(project: Path, output: Path) -> int:
    session = Session.open(project)
    (export_patch if output.suffix.lower() == ".bps" else export_rom)(session, output)
    print(f"Wrote {output}")
    return 0


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ff4workshop")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command")
    check = commands.add_parser("check", help="check a ROM and every table definition")
    check.add_argument("rom", type=Path)
    build = commands.add_parser("build", help="export a project to a .sfc ROM or .bps patch")
    build.add_argument("project", type=Path)
    build.add_argument("output", type=Path)
    edit = commands.add_parser("edit", help="open a ROM or project in the editor")
    edit.add_argument("file", type=Path, nargs="?")
    edit.add_argument("--map", type=int, help="the map number to show first")
    edit.add_argument("--mode", type=int, choices=(1, 2, 3), default=1)
    options = parser.parse_args(arguments)
    if options.command in (None, "edit"):
        # Imported here so that the other commands work without Qt.
        from ff4workshop.ui.app import run

        if options.command is None:
            return run()
        return run(options.file, options.map, options.mode - 1)
    try:
        if options.command == "check":
            return _check(options.rom)
        return _build(options.project, options.output)
    except WorkshopError as error:
        print(error, file=sys.stderr)
        return 1
