"""The project that is saved by itself, and offered again after a crash."""

import pytest
from PySide6.QtWidgets import QMessageBox

from ff4workshop.project import autosave as content
from ff4workshop.project.session import Session
from ff4workshop.ui import autosave
from ff4workshop.ui.autosave import _lock
from ff4workshop.ui.main_window import MainWindow

TABLE = "monsterGP"


@pytest.fixture
def window(app, rom):
    window = MainWindow()
    window.open_path(rom.path)
    yield window
    window.autosave.stop()


def change(session, value: bytes = b"\x34\x12") -> None:
    session.set_entry(TABLE, 0, value)


def crash(window) -> None:
    """The program is gone, and the system took its lock back."""
    window.autosave._timer.stop()
    if window.autosave._lock:
        window.autosave._lock.unlock()
    window.autosave._file = window.autosave._lock = None
    window.autosave._session = None


def files() -> list:
    return sorted(autosave.folder().glob("*")) if autosave.folder().exists() else []


def answer(monkeypatch, text: str) -> list[str]:
    """Click a button in the next questions. Returns what they said."""
    asked = []

    def click(box) -> None:
        asked.append(f"{box.text()} {box.informativeText()}")
        box.clickedButton = lambda: next(b for b in box.buttons() if b.text() == text)

    monkeypatch.setattr(QMessageBox, "exec", click)
    return asked


def test_only_when_something_changed(window):
    window.autosave.save()
    assert not files()
    change(window.session)
    window.autosave.save()
    (file, lock) = files()
    first = file.stat().st_mtime_ns
    window.autosave.save()
    assert file.stat().st_mtime_ns == first and window.session.is_dirty
    window.session.undo()
    window.autosave.save()
    assert not files()


def test_saving_makes_it_unneeded(window, tmp_path):
    change(window.session)
    window.autosave.save()
    window.session.project.path = tmp_path / "mine.ff4proj"
    window.save()
    assert not files() and not window.session.is_dirty


def test_go_on_after_a_crash(window, tmp_path, monkeypatch):
    path = tmp_path / "mine.ff4proj"
    window.session.save(path)
    before = path.read_bytes()
    change(window.session)
    window.autosave.save()
    crash(window)
    asked = answer(monkeypatch, "Restore my changes")
    again = MainWindow()
    again.open_last()
    assert "not saved" in asked[0]
    assert again.session.entries(TABLE)[0] == b"\x34\x12"
    assert again.session.project.path == path and again.session.is_dirty
    assert path.read_bytes() == before and len(files()) == 2  # The new copy and its lock.
    again.save()
    assert not again.session.is_dirty
    assert Session.open(path).entries(TABLE)[0] == b"\x34\x12"
    again.autosave.stop()


def test_a_project_without_a_file(window, monkeypatch):
    change(window.session)
    window.autosave.save()
    crash(window)
    answer(monkeypatch, "Restore my changes")
    again = MainWindow()
    again.open_last()
    assert again.session.project.path is None and again.session.is_dirty
    again.autosave.save()
    assert len(files()) == 2
    again.autosave.stop()


def test_a_second_crash_loses_nothing(window, monkeypatch):
    change(window.session)
    window.autosave.save()
    for _ in range(2):
        crash(window)
        answer(monkeypatch, "Restore my changes")
        window = MainWindow()
        window.open_last()
        assert window.session.entries(TABLE)[0] == b"\x34\x12"
    # Without a new copy, the old one stays.
    crash(window)
    monkeypatch.setattr(content, "write", lambda *_: (_ for _ in ()).throw(OSError(28, "full")))
    again = MainWindow()
    again.open_last()
    assert again.session.is_dirty and any(f.suffix == ".ff4proj" for f in files())
    again.autosave.stop()


@pytest.mark.parametrize(("text", "left"), [("Discard them", 0), ("Ask again later", 1)])
def test_not_wanted(window, monkeypatch, text, left):
    change(window.session)
    window.autosave.save()
    crash(window)
    answer(monkeypatch, text)
    again = MainWindow()
    again.open_last()
    assert not again.session.is_dirty and len(files()) == left
    again.autosave.stop()


def test_another_window_keeps_its_own(window, monkeypatch):
    change(window.session)
    window.autosave.save()
    asked = answer(monkeypatch, "Discard them")
    file = files()[0]
    assert not _lock(file).tryLock(0)
    assert not autosave.offer(None, lambda session: None) and not asked
    assert file.exists()


def test_damaged_files_are_left_alone(app):
    autosave.folder().mkdir(parents=True)
    (autosave.folder() / "a.ff4proj").write_text("{")
    (autosave.folder() / "b.ff4proj").write_text('{"name": "no autosave"}')
    assert not content.leftovers(autosave.folder()) and len(files()) == 2


def test_a_full_disk_is_said_once(window, monkeypatch):
    def fail(*_):
        raise OSError(28, "No space left")

    monkeypatch.setattr(content, "write", fail)
    change(window.session)
    window.autosave.save()
    assert "No space left" in window.statusBar().currentMessage()
    window.statusBar().clearMessage()
    window.autosave.save()
    assert not window.statusBar().currentMessage()
