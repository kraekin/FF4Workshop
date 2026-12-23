"""Play and stop, the time, the volume, and saving what is heard."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QSlider,
    QWidget,
)

from ff4workshop.services.sound.player import Piece
from ff4workshop.services.sound.wav import save_piece
from ff4workshop.ui.kit import M, S, WindowState, Worker, run_in_thread, set_margins
from ff4workshop.ui.listening import listener, play_icon


class PlayerBar(QWidget):
    play_wanted = Signal()
    save_wanted = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._state = WindowState("music")
        self._worker: Worker | None = None
        self._icons = play_icon(False), play_icon(True)
        self.play = QPushButton("Play", autoDefault=False)
        self.play.setMinimumWidth(90)
        self.start = QPushButton("From the start", autoDefault=False)
        self.start.setToolTip("Put the mark at the start (Home)")
        self.time = QLabel()
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(listener().volume)
        self.volume.setMaximumWidth(120)
        self.volume.setToolTip("How loud the editor plays. It does not change the game")
        self.save = QPushButton("Save as WAV...", autoDefault=False)
        self.save.setToolTip("Save what you hear as a sound file")
        row = set_margins(QHBoxLayout(self), 0, M)
        row.addWidget(self.play)
        row.addWidget(self.start)
        row.addWidget(self.time)
        row.addStretch(1)
        row.addWidget(QLabel("Volume"))
        row.addWidget(self.volume)
        row.addSpacing(S)
        row.addWidget(self.save)
        self.play.clicked.connect(self.play_wanted)
        self.save.clicked.connect(self.save_wanted)
        self.volume.valueChanged.connect(listener().set_volume)
        self.show_playing(False)

    def show_playing(self, on: bool) -> None:
        why = listener().why_not
        self.play.setText("Stop" if on else "Play")
        self.play.setIcon(self._icons[on])
        self.play.setEnabled(not why)
        self.play.setToolTip(why or "Play from the mark, or stop (Space)")

    def save_as(self, name: str, save: Callable[[Path], None]) -> None:
        """Ask for a file, and save it there."""
        safe = "".join(c for c in name if c not in '<>:"/\\|?*').strip()
        path, _ = QFileDialog.getSaveFileName(
            self, "Save as WAV", str(self._folder / f"{safe}.wav"), "WAV files (*.wav)"
        )
        if not path:
            return
        self._state.set_value("folder", str(Path(path).parent))
        try:
            save(Path(path))
        except OSError as error:
            QMessageBox.warning(self, "FF4Workshop", f"The file could not be saved.\n{error}")

    def choose(self, title: str, kinds: str) -> Path | None:
        """Ask for a file to open."""
        path, _ = QFileDialog.getOpenFileName(self, title, str(self._folder), kinds)
        if not path:
            return None
        self._state.set_value("folder", str(Path(path).parent))
        return Path(path)

    @property
    def _folder(self) -> Path:
        return Path(self._state.value("folder", str(Path.home())))

    def write(self, path: Path, piece: Piece, ticks: int | None) -> None:
        """Save what is heard, without stopping the window."""
        box = QProgressDialog("Saving...", "Cancel", 0, 100, self)
        box.setWindowTitle("Save as WAV")
        box.setWindowModality(Qt.WindowModality.WindowModal)
        box.setMinimumDuration(300)

        def work(progress, worker) -> bool:
            def report(percent: int) -> bool:
                progress(percent, "")
                return not worker.cancelled

            return save_piece(path, piece, ticks, report)

        def failed(error: str) -> None:
            box.close()
            reason = error.splitlines()[0] if error else ""
            QMessageBox.warning(self, "FF4Workshop", f"The file could not be saved.\n{reason}")

        self._worker = run_in_thread(
            work, on_result=lambda _: box.close(), on_error=failed,
            on_progress=lambda percent, _: box.setValue(percent),
        )  # fmt: skip
        box.canceled.connect(lambda: setattr(self._worker, "cancelled", True))
