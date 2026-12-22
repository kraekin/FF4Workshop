"""Starting the editor."""

import os
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

from ff4workshop.ui.kit import setup_app
from ff4workshop.ui.main_window import MainWindow

SETTINGS_FOLDER = "FF4WORKSHOP_SETTINGS"
"""Set this variable to keep settings in another folder, such as during tests."""


def _show_error(kind, error, trace) -> None:
    """Keep running after a bug, and show what went wrong."""
    details = "".join(traceback.format_exception(kind, error, trace))
    if sys.stderr:
        print(details, file=sys.stderr)
    box = QMessageBox(QMessageBox.Icon.Critical, "FF4Workshop", "Something went wrong.")
    box.setInformativeText("Save your project under a new name before you continue.")
    box.setDetailedText(details)
    box.exec()


def run(path: Path | None = None, first_map: int | None = None, mode: int = 0) -> int:
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    if folder := os.environ.get(SETTINGS_FOLDER):
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, folder)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    setup_app(app, org="FF4Workshop", name="FF4Workshop")
    sys.excepthook = _show_error
    window = MainWindow()
    window.show()
    if path:
        window.open_path(path, first_map)
    else:
        window.open_last()
    window.modes.actions()[mode].setChecked(True)
    return app.exec()
