from pathlib import Path

import pytest

from ff4workshop.errors import RomError
from ff4workshop.project.session import Session
from ff4workshop.rom.image import RomImage

ROOT = Path(__file__).parents[1]


@pytest.fixture(scope="session")
def rom() -> RomImage:
    """The clean ROM from the project root. Tests that need it are skipped without it."""
    for path in sorted(ROOT.glob("*.s[fm]c")):
        try:
            return RomImage.load(path)
        except RomError:
            continue
    pytest.skip("The US 1.1 ROM is not in the project root")


@pytest.fixture
def session(rom: RomImage) -> Session:
    return Session.new(rom, "Test")


@pytest.fixture(scope="session")
def qt_app():
    """One application for all window tests. Themes are slow to apply, so do it once."""
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from ff4workshop.ui.kit import setup_app

    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    app = QApplication.instance() or QApplication([])
    setup_app(app, org="Test", name="Test")
    return app


@pytest.fixture
def app(qt_app, tmp_path):
    """The application with fresh settings, away from the user's own. Removes all windows."""
    from PySide6.QtCore import QEvent, QSettings

    folder = str(tmp_path / "settings")
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, folder)
    yield qt_app
    # Left over windows would make every later test slower.
    for window in qt_app.topLevelWidgets():
        window.deleteLater()
    qt_app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
