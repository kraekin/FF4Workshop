"""Room in the ROM: the size choice, a meter for every part, and the offer to expand."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QRadioButton,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.project.session import Session
from ff4workshop.services.export import PoolUse, fits, space_report
from ff4workshop.ui.kit import XL, L, M, S, mark, set_margins

_INDENT = 24
"""Lines a hint up with the text of the radio button above it."""


def left_over(use: PoolUse) -> str:
    return f"{use.free:,} bytes free" if use.free >= 0 else f"{-use.free:,} bytes too many"


class RoomButton(QToolButton):
    """The room for maps in the status bar. A click opens the dialog."""

    def __init__(self) -> None:
        super().__init__(autoRaise=True)
        self.setToolTip("Room in the ROM")

    def show_room(self, session: Session, maps: PoolUse) -> None:
        full = next((use for use in space_report(session) if use.free < 0), None)
        self.setText(
            f"{full.name}: {left_over(full)}" if full else f"Room for maps: {maps.free:,} bytes"
        )
        warning = self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxWarning)
        self.setIcon(warning if full else QIcon())
        styles = Qt.ToolButtonStyle
        self.setToolButtonStyle(
            styles.ToolButtonTextBesideIcon if full else styles.ToolButtonTextOnly
        )
        size = "2 MB" if session.expanded else "1 MB"
        self.setToolTip(f"The ROM is {size}. Click to see the room in every part.")


class RoomDialog(QDialog):
    def __init__(self, parent: QWidget, session: Session) -> None:
        super().__init__(parent)
        self.setWindowTitle("Room in the ROM")
        self._session = session
        layout = QVBoxLayout(self)
        set_margins(layout, XL, L)

        self.original = QRadioButton("&Original size, 1 MB")
        self.expanded = QRadioButton("&Expanded, 2 MB")
        self._why = mark(QLabel(), role="hint")
        more = QLabel("Every part that is nearly full gets its own space. The game plays the same.")
        sizes = QVBoxLayout()
        set_margins(sizes, 0, S)
        group = QButtonGroup(self)
        for button, hint in ((self.original, self._why), (self.expanded, mark(more, role="hint"))):
            group.addButton(button)
            hint.setIndent(_INDENT)
            sizes.addWidget(button)
            sizes.addWidget(hint)
        layout.addLayout(sizes)

        self._meters = QWidget()
        layout.addWidget(self._meters)
        layout.addStretch(1)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        layout.addWidget(close)
        self.setMinimumWidth(560)
        self._refresh()
        self.expanded.toggled.connect(self._choose)

    def _choose(self, on: bool) -> None:
        self._session.set_expanded(on)
        self._refresh()

    def _refresh(self) -> None:
        expanded = self._session.expanded
        (self.expanded if expanded else self.original).setChecked(True)
        may_shrink = fits(self._session, expanded=False)
        self.original.setEnabled(may_shrink or not expanded)
        self._why.setText(
            "The size of the cartridge. It has almost no room for more."
            if may_shrink
            else "Not enough for what is in this project."
        )
        meters = QWidget()
        grid = QGridLayout(meters)
        set_margins(grid, 0, M)
        grid.setHorizontalSpacing(L)
        grid.setColumnStretch(1, 1)
        for row, use in enumerate(space_report(self._session)):
            bar = QProgressBar(maximum=use.size, value=min(use.used, use.size), textVisible=False)
            bar.setToolTip(f"{use.used:,} of {use.size:,} bytes used")
            free = mark(QLabel(left_over(use)), role="hint" if use.free >= 0 else "error")
            grid.addWidget(QLabel(use.name), row, 0)
            grid.addWidget(bar, row, 1)
            grid.addWidget(free, row, 2)
        self.layout().replaceWidget(self._meters, meters)
        self._meters.deleteLater()
        self._meters = meters
        self.adjustSize()


def make_room(parent: QWidget, session: Session) -> bool:
    """Offer to expand the ROM if the project does not fit. False means the user said no."""
    if fits(session) or session.expanded or not fits(session, expanded=True):
        # If expanding would not help, the export explains what is too big.
        return True
    full = [use for use in space_report(session) if use.free < 0]
    box = QMessageBox(QMessageBox.Icon.Question, "FF4Workshop", "", parent=parent)
    box.setText("This project no longer fits in the original ROM size.")
    parts = "\n".join(f"{use.name}: {left_over(use)}" for use in full)
    box.setInformativeText(
        f"{parts}\n\nExpanding the ROM to 2 MB makes room. The game plays the same."
    )
    expand = box.addButton("Expand the ROM", QMessageBox.ButtonRole.AcceptRole)
    box.addButton(QMessageBox.StandardButton.Cancel)
    box.setDefaultButton(expand)
    # The default button has bolder text, which the box does not plan for.
    expand.setMinimumWidth(expand.sizeHint().width() + 2 * L)
    box.exec()
    if box.clickedButton() is not expand:
        return False
    session.set_expanded(True)
    return True
