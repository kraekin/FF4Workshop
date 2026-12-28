"""The About window: what this is, whose work it builds on, and a short flight."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ff4workshop.errors import WorkshopError
from ff4workshop.project.session import Session
from ff4workshop.services.flight import Flight, version_name
from ff4workshop.ui.about_stage import FlightStage, NightStage, Stage
from ff4workshop.ui.kit import COLORS, XL, L, M, S, mark, set_margins
from ff4workshop.ui.listening import ListenButton

_LINKS = (
    ("FF4 disassembly", "https://github.com/everything8215/ff4"),
    ("ff4kster", "https://github.com/pinkpuff/ff4kster"),
    ("Qt for Python", "https://doc.qt.io/qtforpython-6/"),
    ("GPL, version 3", "https://www.gnu.org/licenses/gpl-3.0.html"),
)
_LEGAL = "Free software under the GPL, version 3. Not affiliated with or endorsed by Square Enix."


class AboutWindow(QDialog):
    def __init__(self, session: Session | None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("About FF4Workshop")
        self.stage = _stage(session)
        layout = set_margins(QVBoxLayout(self), 0, 0)
        layout.addWidget(self.stage)
        layout.addLayout(self._build_foot())
        layout.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)
        self.stage.setFocus()

    def _build_foot(self) -> QHBoxLayout:
        words = set_margins(QVBoxLayout(), 0, S)
        words.addWidget(mark(QLabel(version_name()), role="heading"))
        words.addWidget(mark(QLabel(_LEGAL), role="hint"))
        style = f'style="color: {COLORS["text"]}"'
        self.links = QLabel(
            "&nbsp;&nbsp;&nbsp;&nbsp;".join(f'<a {style} href="{to}">{n}</a>' for n, to in _LINKS)
        )
        self.links.setOpenExternalLinks(True)
        words.addWidget(self.links)
        foot = set_margins(QHBoxLayout(), XL, M)
        foot.setContentsMargins(XL, L, XL, L)
        foot.addLayout(words, 1)
        if isinstance(self.stage, FlightStage):
            self.listen = ListenButton(self.stage.flight.music, "Listen to the airship's song")
            foot.addWidget(self.listen, 0, Qt.AlignmentFlag.AlignBottom)
        self.close_ = QPushButton("Close")
        self.close_.setDefault(True)
        self.close_.clicked.connect(self.accept)
        foot.addWidget(self.close_, 0, Qt.AlignmentFlag.AlignBottom)
        return foot


def _stage(session: Session | None) -> Stage:
    """Fly over the world of the open ROM. Damaged graphics must not keep the window shut."""
    if session is not None:
        try:
            return FlightStage(Flight(session))
        except (WorkshopError, IndexError):
            pass
    return NightStage()
