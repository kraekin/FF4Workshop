"""Small input fields that several forms share."""

import pytest
from PySide6.QtCore import QSize, qInstallMessageHandler
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QComboBox, QWidget

from ff4workshop.ui.fields import SearchCombo, narrow_combo


@pytest.mark.parametrize("make", [narrow_combo, SearchCombo])
def test_narrow_lists_are_as_wide_as_qt_makes_them(app, make):
    window = QWidget()
    usual = QComboBox(window, editable=make is SearchCombo)
    usual.setSizeAdjustPolicy(usual.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    usual.setMinimumContentsLength(8)
    ours = make()
    ours.setParent(window)

    def same() -> bool:
        window.show()
        app.processEvents()
        return (ours.sizeHint(), ours.minimumSizeHint()) == (
            usual.sizeHint(),
            usual.minimumSizeHint(),
        )

    assert same()
    picture = QPixmap(16, 16)
    picture.fill(QColor("red"))
    for combo in (usual, ours):
        combo.addItems(["a", "A very long name that is wider than the list can ever be"])
        combo.addItem(QIcon(picture), "With a picture")
    assert same()
    for combo in (usual, ours):
        combo.setIconSize(QSize(40, 40))
    # Qt goes on with its old smallest size until something else changes.
    assert ours.sizeHint() == usual.sizeHint()
    window.setStyleSheet("QComboBox { font-size: 20pt; padding: 7px; }")
    assert same()


def test_many_lists_at_once_need_no_timers(app):
    """Windows has 16 exact timers for a program, and Qt complains when it wants more."""
    said = []
    before = qInstallMessageHandler(lambda _kind, _context, text: said.append(text))
    try:
        lists = [narrow_combo() if i % 2 else SearchCombo() for i in range(60)]
        for one in lists:
            one.addItems(["One", "Two"])
    finally:
        qInstallMessageHandler(before)
    assert not said
