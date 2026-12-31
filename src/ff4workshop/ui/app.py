"""Starting the editor."""

import os
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from ff4workshop.services.crash_report import of_error
from ff4workshop.services.crash_watch import CrashWatch
from ff4workshop.ui.crash_window import CLOSED, KEPT_RUNNING, CrashWindow, watch_folder
from ff4workshop.ui.kit import setup_app
from ff4workshop.ui.main_window import MainWindow

SETTINGS_FOLDER = "FF4WORKSHOP_SETTINGS"
"""Set this variable to keep settings in another folder, such as during tests."""


class _Errors:
    """Keeps the editor running after a bug, and shows what went wrong."""

    def __init__(self) -> None:
        self._is_open = False

    def show(self, kind, error, trace) -> None:
        if "__compiled__" not in globals() and sys.stderr:
            # Only for those who run the code. It has the names of folders.
            traceback.print_exception(kind, error, trace)
        if self._is_open:
            return  # An error while drawing would open one window after another.
        self._is_open = True
        try:
            parent = QApplication.activeModalWidget() or QApplication.activeWindow()
            CrashWindow(of_error(error), KEPT_RUNNING, parent).exec()
        finally:
            self._is_open = False


def run(path: Path | None = None, first_map: int | None = None, mode: int = 0) -> int:
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    if folder := os.environ.get(SETTINGS_FOLDER):
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, folder)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    setup_app(app, org="FF4Workshop", name="FF4Workshop")
    sys.excepthook = _Errors().show
    watch = CrashWatch(watch_folder())
    last_time = watch.reports()
    watch.start()
    window = MainWindow()
    window.show()
    if path:
        window.open_path(path, first_map)
    else:
        window.open_last()
    window.modes.actions()[mode].setChecked(True)
    for report in last_time[-1:]:
        CrashWindow(report, CLOSED, window).exec()
    try:
        return app.exec()
    finally:
        watch.stop()
