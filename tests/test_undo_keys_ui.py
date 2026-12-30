"""Ctrl+Z while a field has the focus, in the windows with game data."""

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from test_data_ui import window  # noqa: F401

from ff4workshop.ui import data_tool


def ctrl_z(app) -> None:
    to = app.focusWidget() or app.activeWindow()
    QTest.keyClick(to, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)


def test_every_kind_of_field(window, app):  # noqa: F811
    window.data.open(data_tool.MONSTERS)
    shown = window.data.windows[data_tool.MONSTERS]
    shown.activateWindow()
    app.processEvents()
    form, tried = shown.form, set()
    for field, entry in zip(form._fields, form._entries, strict=True):
        if entry.shape not in ("number", "price", "text") or entry.shape in tried:
            continue
        tried.add(entry.shape)
        before = entry.get()
        field.setFocus()
        field.selectAll()
        QTest.keyClicks(field, "Abc" if entry.shape == "text" else str(before + 1))
        QTest.keyClick(field, Qt.Key.Key_Return)
        assert entry.get() != before
        ctrl_z(app)
        assert entry.get() == before
        # Half a value belongs to the field.
        field.selectAll()
        QTest.keyClicks(field, "1")
        ctrl_z(app)
        assert entry.get() == before
    assert "number" in tried
