"""Shows a picture as the game does: in its real size, moving, and in front of a battle."""

from collections.abc import Callable, Sequence

from PySide6.QtCore import QPoint, QRect, QSignalBlocker, QSize, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPaintEvent
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QToolButton, QVBoxLayout, QWidget

from ff4workshop.model.pictures import Picture
from ff4workshop.services.pictures.drawing import Drawing, State
from ff4workshop.services.pictures.previews import Motion, Preview
from ff4workshop.ui.fields import narrow_combo
from ff4workshop.ui.kit import M, S, set_margins
from ff4workshop.ui.listening import play_icon
from ff4workshop.ui.pixel_paint import drawing_image, paint_back, picture_colours

_HEIGHT = 144
_SECOND = 1000 / 60
"""Milliseconds of one frame of the console."""
SIZES = (1, 2, 3, 4)
_SIZE = "The size of the preview"
_FLOOR = 0.62
"""How far down the middle of a fighter is in front of a background."""


class _Stage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(_HEIGHT)
        self.image, self.back = QImage(), QImage()
        self.zoom, self.down = 2, 0
        self.whole = False
        """Show all of the image, even if it is large."""

    @property
    def largest(self) -> float:
        """The zoom that still shows the whole image."""
        size = self.image.size()
        fits = min(self.width() / max(size.width(), 1), self.height() / max(size.height(), 1))
        return int(fits) if fits >= 1 else fits

    def paintEvent(self, _: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        whole = self.rect()
        zoom = min(self.zoom, self.largest) if self.whole else self.zoom
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, zoom < 1)
        if self.back.isNull():
            paint_back(painter, whole)
        else:
            painter.fillRect(whole, QColor("#000000"))
            size = self.back.size() * zoom
            painter.drawImage(QRect(_centred(whole, size), size), self.back)
        if not self.image.isNull():
            size = self.image.size() * zoom
            at = _centred(whole, size)
            if not self.back.isNull():
                lower = round(self.height() * (_FLOOR - 0.5)) if size.height() < 80 else 0
                at += QPoint(0, lower)
            painter.drawImage(QRect(at + QPoint(0, round(self.down * zoom)), size), self.image)
        painter.end()


def _centred(whole: QRect, size: QSize) -> QPoint:
    return QPoint((whole.width() - size.width()) // 2, (whole.height() - size.height()) // 2)


class PicturePreview(QWidget):
    settings_changed = Signal()
    """The size or the background is different."""

    def __init__(self) -> None:
        super().__init__()
        self._preview = Preview(())
        self._images: list[QImage] = []
        self._at = 0
        self._make: Callable[[Picture], Drawing] | None = None
        self._backs: list[Callable[[], QImage]] = []
        self.stage = _Stage()
        self.motion, self.back = narrow_combo(), narrow_combo()
        self.motion.setToolTip("How it moves")
        self.back.setToolTip("What is behind it")
        self.size_ = QComboBox(toolTip=_SIZE)
        self.size_.addItems([f"{size}x" for size in SIZES])
        self.size_.setCurrentIndex(1)
        self.play = QToolButton(checkable=True, checked=True)
        self._icons = play_icon(False), play_icon(True)
        row = set_margins(QHBoxLayout(), 0, S)
        row.addWidget(self.motion, 1)
        row.addWidget(self.play)
        row.addWidget(self.size_)
        layout = set_margins(QVBoxLayout(self), 0, M)
        layout.addWidget(self.stage)
        layout.addLayout(row)
        layout.addWidget(self.back)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._step)
        self.motion.activated.connect(self._show_motion)
        self.size_.activated.connect(self._settings)
        self.back.activated.connect(self._settings)
        self.play.toggled.connect(self._run)

    def set_backs(self, names: Sequence[str], images: list[Callable[[], QImage]]) -> None:
        self.back.addItems(["Nothing behind it", *names])
        self._backs = images

    def use(self, size: int, back: int) -> None:
        """Go on with the settings of last time."""
        self.size_.setCurrentIndex(min(max(size, 0), self.size_.count() - 1))
        self.back.setCurrentIndex(min(max(back, 0), self.back.count() - 1))
        self._show_settings()

    def show_preview(self, preview: Preview, make: Callable[[Picture], Drawing]) -> None:
        """Make turns a picture into a drawing with its pixels."""
        names = [motion.name for motion in preview.motions]
        now = self.motion.currentText()
        self._preview, self._make = preview, make
        with QSignalBlocker(self.motion):
            self.motion.clear()
            self.motion.addItems(names)
            self.motion.setCurrentIndex(names.index(now) if now in names else 0)
        self.motion.setEnabled(len(names) > 1)
        self.back.setVisible(preview.in_battle)
        self._show_settings()

    @property
    def _motion(self) -> Motion:
        return self._preview.motions[max(self.motion.currentIndex(), 0)]

    def redraw(self, state: State, values: Sequence[int]) -> None:
        """Show the pixels of a drawing, even while a stroke is not finished."""
        if not self._preview.motions:
            return
        table, self._images = picture_colours(values), []
        for frame in self._motion.frames:
            drawing = self._make(frame.picture)
            drawing.follow(state)
            self._images.append(drawing_image(drawing, table))
        self._last = state, values
        self._run()

    def _show_motion(self) -> None:
        self._at = 0
        self.redraw(*self._last)

    def _run(self) -> None:
        motion = self._motion
        moves = len(self._images) > 1
        self._at %= max(len(self._images), 1)
        self.play.setVisible(moves)
        self.play.setIcon(self._icons[self.play.isChecked()])
        self.play.setToolTip("Stop moving" if self.play.isChecked() else "Move")
        if moves and self.play.isChecked() and self.isVisible():
            interval = round(motion.time * _SECOND)
            if not self._timer.isActive() or self._timer.interval() != interval:
                self._timer.start(interval)
        else:
            self._timer.stop()
        self._show()

    def _step(self) -> None:
        self._at = (self._at + 1) % max(len(self._images), 1)
        self._show()

    def _show(self) -> None:
        if self._images:
            self.stage.image = self._images[self._at]
            self.stage.down = self._motion.frames[self._at].down
            self.stage.whole = self._motion.whole
            room = not self.stage.whole or self.stage.largest >= SIZES[1]
            self.size_.setEnabled(room)
            self.size_.setToolTip(_SIZE if room else f"{_SIZE}. This is too large for more")
        self.stage.update()

    def _settings(self) -> None:
        self._show_settings()
        self.settings_changed.emit()

    def _show_settings(self) -> None:
        self.stage.zoom = SIZES[self.size_.currentIndex()]
        back = self.back.currentIndex() - 1
        shown = self._preview.in_battle and back >= 0
        self.stage.back = self._backs[back]() if shown else QImage()
        self.stage.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._run() if self._preview.motions else None

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)
