"""What the editor shows after an error, and how it can be reported."""

from pathlib import Path

from PySide6.QtCore import QStandardPaths, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.services.crash_report import save
from ff4workshop.ui.kit import XL, L, M, S, mark, set_margins

ISSUES = "https://github.com/kraekin/FF4Workshop/issues/new"
"""Without the report: an address stays in the history of the browser."""
KEPT_RUNNING = (
    "Something went wrong",
    "You can go on, but save your project under a new name first.",
)
CLOSED = (
    "FF4Workshop closed by itself last time",
    "Changes that were not saved can usually be restored. The editor asks when it starts.",
)
_ABOUT = (
    "This is the whole report. It is anonymous and stays on your computer, and nothing is sent. "
    "If you want to help, copy it and report it on GitHub. That needs an account there, and "
    "everybody can see its name."
)


def _place(name: str) -> Path:
    where = QStandardPaths.StandardLocation.AppLocalDataLocation
    return Path(QStandardPaths.writableLocation(where)) / name


def folder() -> Path:
    return _place("crash reports")


def watch_folder() -> Path:
    """Apart from the reports, because these files are not for sharing."""
    return _place("running")


class CrashWindow(QDialog):
    def __init__(self, report: str, words: tuple[str, str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.report, self.file = report, save(report, folder())
        self.setWindowTitle("FF4Workshop")
        layout = set_margins(QVBoxLayout(self), XL, L)
        top = set_margins(QVBoxLayout(), 0, S)
        top.addWidget(mark(QLabel(words[0]), role="heading"))
        top.addWidget(self._text(words[1]))
        layout.addLayout(top)
        self.text = QPlainTextEdit(report, readOnly=True)
        self.text.setAccessibleName("The report")
        layout.addWidget(self.text, 1)
        layout.addWidget(mark(self._text(_ABOUT), role="hint"))
        layout.addLayout(self._build_buttons())
        self.setMinimumSize(560, 420)
        self.resize(680, 520)

    @staticmethod
    def _text(words: str) -> QLabel:
        label = QLabel(words)
        label.setWordWrap(True)
        return label

    def _build_buttons(self) -> QHBoxLayout:
        row = set_margins(QHBoxLayout(), 0, M)
        self.copy = QPushButton("&Copy report")
        self.copy.clicked.connect(self._copy)
        self.open = QPushButton("&Open folder")
        self.open.clicked.connect(self._open)
        if self.file is None:
            self.open.setEnabled(False)
            self.open.setToolTip("The report could not be saved. Copy it instead.")
        self.github = QPushButton("&Report on GitHub")
        self.github.setToolTip(ISSUES)
        self.github.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(ISSUES)))
        self.close_ = QPushButton("Close")
        self.close_.setDefault(True)
        self.close_.clicked.connect(self.accept)
        for button in (self.copy, self.open, self.github):
            row.addWidget(button)
        row.addStretch(1)
        row.addWidget(self.close_)
        return row

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.report)
        self.copy.setText("Copied")

    def _open(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder())))
