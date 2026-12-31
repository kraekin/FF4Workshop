"""The window after an error."""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from ff4workshop.ui import app as starting
from ff4workshop.ui import crash_window
from ff4workshop.ui.crash_window import CLOSED, ISSUES, KEPT_RUNNING, CrashWindow


@pytest.fixture(autouse=True)
def folders(monkeypatch, tmp_path):
    monkeypatch.setattr(crash_window, "_place", lambda name: tmp_path / name)
    return tmp_path


@pytest.fixture
def opened_urls(monkeypatch):
    urls = []
    monkeypatch.setattr(
        crash_window.QDesktopServices, "openUrl", lambda url: urls.append(url.toString())
    )
    return urls


def test_it_shows_all_of_the_report_and_keeps_it(app, folders):
    window = CrashWindow("the report", KEPT_RUNNING)
    assert window.text.toPlainText() == "the report" and window.text.isReadOnly()
    assert window.file.read_text() == "the report"
    window.copy.click()
    assert QApplication.clipboard().text() == "the report"


def test_nothing_is_sent_and_the_address_holds_nothing(app, opened_urls):
    window = CrashWindow("the report", CLOSED)
    assert not opened_urls
    window.github.click()
    window.open.click()
    assert opened_urls[0] == ISSUES and "?" not in ISSUES
    assert opened_urls[1].startswith("file:")


def test_a_report_that_cannot_be_saved_can_be_copied(app, folders):
    (folders / "crash reports").write_text("in the way")
    window = CrashWindow("the report", KEPT_RUNNING)
    assert not window.open.isEnabled() and window.open.toolTip() and window.copy.isEnabled()


def test_an_error_opens_the_window_once_and_the_editor_goes_on(app, folders):
    errors, seen = starting._Errors(), []

    def fail():
        try:
            raise ValueError("C:/Users/Jane Doe")
        except ValueError:
            errors.show(*sys.exc_info())

    def look():
        window = QApplication.activeModalWidget()
        fail()
        seen.append((window, QApplication.activeModalWidget(), window.report))
        window.close_.click()

    for _ in range(2):
        QTimer.singleShot(30, look)
        fail()
    assert len(seen) == 2 and all(first is second for first, second, _ in seen)
    assert "ValueError" in seen[0][2] and "Jane" not in seen[0][2]
    assert len(list((folders / "crash reports").iterdir())) == 1
