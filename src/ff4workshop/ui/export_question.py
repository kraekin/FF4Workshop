"""Warning about edits that would go wrong in the game, before exporting them."""

from PySide6.QtWidgets import QMessageBox, QWidget

from ff4workshop.services.checks import Checks
from ff4workshop.services.maps import Maps


def may_export(parent: QWidget, checks: Checks, maps: Maps) -> bool:
    problems = checks.all()
    if not problems:
        return True
    box = QMessageBox(QMessageBox.Icon.Warning, "FF4Workshop", "", parent=parent)
    box.setText("Some tiles run a door, chest or event that is not there.")
    box.setInformativeText(
        "Stepping on one makes the game run the wrong thing. They are marked in red on their "
        "maps. Export anyway?"
    )
    box.setDetailedText("\n".join(f"{maps.name(p.map)}: {p.x}, {p.y}" for p in problems))
    export = box.addButton("Export anyway", QMessageBox.ButtonRole.AcceptRole)
    box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
    box.exec()
    return box.clickedButton() is export
