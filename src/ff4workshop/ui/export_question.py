"""Warning about edits that would go wrong in the game, before exporting them."""

from PySide6.QtWidgets import QMessageBox, QWidget

from ff4workshop.services.checks import Checks
from ff4workshop.services.maps import Maps


def may_export(parent: QWidget, checks: Checks, maps: Maps) -> bool:
    problems = checks.all()
    if not problems:
        return _may_move_chests(parent, checks, maps)
    box = QMessageBox(QMessageBox.Icon.Warning, "FF4Workshop", "", parent=parent)
    box.setText("Some things on the maps will not work.")
    box.setInformativeText(
        "They are marked in red on their maps. The details list them all. Export anyway?"
    )
    box.setDetailedText(
        "\n".join(f"{maps.name(p.map)} at {p.x}, {p.y}: {p.text}" for p in problems)
    )
    export = box.addButton("Export anyway", QMessageBox.ButtonRole.AcceptRole)
    box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
    box.exec()
    return box.clickedButton() is export


def _may_move_chests(parent: QWidget, checks: Checks, maps: Maps) -> bool:
    """Say once that old saves will mix up which chests are open."""
    moved = tuple(checks.moved_chests())
    if not moved or moved == checks.told_about:
        return True
    box = QMessageBox(QMessageBox.Icon.Information, "FF4Workshop", "", parent=parent)
    box.setText("Saves made before this change will mix up some chests.")
    box.setInformativeText(
        f"Chests were added or removed, so those on {len(moved)} maps have new numbers. In an "
        "older save, some of them are already open, and some opened ones are closed again. "
        "A new game is not affected."
    )
    box.setDetailedText("\n".join(maps.name(number) for number in moved))
    export = box.addButton("Export", QMessageBox.ButtonRole.AcceptRole)
    box.addButton(QMessageBox.StandardButton.Cancel)
    box.setDefaultButton(export)
    box.exec()
    if box.clickedButton() is not export:
        return False
    checks.told_about = moved
    return True
