"""The window for battle animations: what is shown for spells, attacks, weapons and items."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ff4workshop.codecs.animation import SHOW, SPEEDS
from ff4workshop.errors import WorkshopError
from ff4workshop.model.data_refs import DataRef
from ff4workshop.services.animations.book import AnimationBook, AnimationPage
from ff4workshop.services.animations.links import graphics_of, home_of
from ff4workshop.services.animations.stage import Stage
from ff4workshop.ui.block_editor import BlockEditor
from ff4workshop.ui.data_form import DataForm
from ff4workshop.ui.kit import XL, L, M, WindowState, set_margins
from ff4workshop.ui.map_picture import indexed_image
from ff4workshop.ui.picture_list import PictureList
from ff4workshop.ui.pixel_paint import picture_colours
from ff4workshop.ui.room import make_room
from ff4workshop.ui.shot_player import ShotPlayer
from ff4workshop.ui.step_table import StepTable

_LABELS = 90


class AnimationWindow(QDialog):
    edited = Signal()
    show_data = Signal(object)
    show_picture = Signal(object, int)
    """A page of the graphics window, and the number of the colours to show it in."""

    def __init__(
        self, book: AnimationBook, stage: Stage, parent: QWidget, shortcuts: list[QAction]
    ) -> None:
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.setWindowTitle("Battle animations")
        self.addActions(shortcuts)
        self._book = book
        self._state = WindowState("animations")
        self._shown: DataRef | None = None
        self.page: AnimationPage | None = None
        self._picture: int | None = None
        self.list = PictureList(book)
        self.player = ShotPlayer(stage)
        self.blocks = BlockEditor()
        self.form = DataForm(_LABELS)
        self.steps = StepTable()
        self.graphics = QPushButton("Edit graphics", autoDefault=False)
        self.graphics.setToolTip("Draw the blocks and change the colours in the graphics window")
        self.home = QPushButton("Show it", autoDefault=False)
        self.own = QPushButton("Make own copy", autoDefault=False)
        self.restore = QPushButton("Restore original", autoDefault=False)
        self.restore.setToolTip("Bring back the animation of the original game")
        self._build()
        self._connect()
        self._state.restore(self, self._splitters)
        self.list.fill()
        # The keys for playing would write in the search box.
        self.list.list.setFocus()

    # Building

    def _build(self) -> None:
        middle, right = QWidget(), QWidget()
        self.centre = QSplitter(Qt.Orientation.Vertical, childrenCollapsible=False)
        self.centre.addWidget(self.player)
        self.centre.addWidget(self.blocks)
        self.centre.setStretchFactor(0, 1)
        self.centre.setSizes([500, 260])
        column = set_margins(QVBoxLayout(middle), 0, M)
        column.setContentsMargins(M, 0, M, 0)
        column.addWidget(self.centre)
        self.side = QSplitter(Qt.Orientation.Vertical, childrenCollapsible=False)
        self.side.addWidget(self.form)
        self.side.addWidget(self.steps)
        self.side.setSizes([400, 360])
        column = set_margins(QVBoxLayout(right), 0, M)
        column.addWidget(self.side)
        self.split = QSplitter(Qt.Orientation.Horizontal, childrenCollapsible=False)
        for widget in (self.list, middle, right):
            self.split.addWidget(widget)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([210, 680, 410])
        self.list.setMinimumWidth(180)
        middle.setMinimumWidth(570)
        right.setMinimumWidth(310)
        buttons = set_margins(QHBoxLayout(), 0, M)
        buttons.addWidget(self.home)
        buttons.addWidget(self.graphics)
        buttons.addStretch(1)
        buttons.addWidget(self.own)
        buttons.addWidget(self.restore)
        layout = set_margins(QVBoxLayout(self), XL, L)
        layout.addWidget(self.split, 1)
        layout.addLayout(buttons)
        self._splitters = [self.split, self.centre, self.side]
        self.setMinimumSize(1120, 740)
        self.resize(1340, 900)

    def _connect(self) -> None:
        self.list.chosen.connect(self._chosen)
        self.form.wanted.connect(self._do)
        self.steps.wanted.connect(self._do)
        self.steps.chosen.connect(self._choose_step)
        self.player.step_shown.connect(self.steps.show_running)
        self.player.scene.activated.connect(lambda: self._show_steps())
        self.blocks.drawn.connect(self._drawn)
        self.own.clicked.connect(
            lambda: self._do(lambda: self._book.library.own_copy(self.page.attack, self.ref))
        )
        self.restore.clicked.connect(lambda: self._do(lambda: self._book.restore(self.ref)))
        self.home.clicked.connect(lambda: self.show_data.emit(home_of(self.ref)))
        self.graphics.clicked.connect(lambda: self.show_picture.emit(*self._graphics()))
        for key, work in (
            ("Space", lambda: self.player.set_playing(not self.player.playing)),
            (",", lambda: self.player.go(self.player.at - 1)),
            (".", lambda: self.player.go(self.player.at + 1)),
        ):
            action = QAction(self)
            action.setShortcut(key)
            action.triggered.connect(work)
            self.addAction(action)

    # Showing

    @property
    def ref(self) -> DataRef | None:
        return self._shown

    def show_one(self, ref: DataRef) -> None:
        self.list.show_one(ref)

    def refresh(self) -> None:
        """Show the project as it is now, after undo or a change in another window."""
        self.list.fill(self._shown)

    def _graphics(self) -> tuple[DataRef, int] | None:
        return graphics_of(self._book.session, self.ref, self.page.attack)

    def _chosen(self) -> None:
        ref = self.list.ref
        new = ref != self._shown
        self._shown = ref
        for widget in (self.split.widget(1), self.split.widget(2)):
            widget.setVisible(ref is not None)
        if ref is None:
            self.page = None
            self.player.stop()
            for button in (self.graphics, self.home, self.own, self.restore):
                button.setVisible(False)
            return
        book = self._book
        page = self.page = book.page(ref)
        self.form.show_sections(ref, list(page.sections), book.technical(ref))
        has_steps = page.script is not None
        self.steps.setVisible(has_steps)
        self.blocks.setVisible(has_steps)
        places = book.library.step_places(page.script) if has_steps else []
        self.player.show_scenes(page.scenes, page.casting, page.script, places, new=new)
        if has_steps:
            self._show_steps(new=new)
        self._show_buttons()

    def _show_buttons(self) -> None:
        page, home = self.page, home_of(self.ref)
        self.home.setVisible(home is not None)
        if home is not None:
            self.home.setText(f"Show the {home.kind}")
            self.home.setToolTip("Open the window where you change what it does")
        self.graphics.setVisible(self._graphics() is not None)
        self.own.setVisible(page.script is not None)
        if page.script is not None:
            shared = self._book.is_shared(page)
            self.own.setEnabled(shared)
            self.own.setToolTip(
                "Then changes to the steps do not affect the others that use them"
                if shared else "Nothing else uses this animation"
            )  # fmt: skip
        self.restore.setVisible(True)
        self.restore.setEnabled(self._book.is_changed(self.ref))

    # The picture of a step

    def _show_steps(self, *, new: bool = False) -> None:
        """Show them as they are in the scene that plays."""
        if self.page is not None and self.page.script is not None:
            steps = self._book.steps(self.page, over_party=self.player.over_party)
            self.steps.load(steps, new=new)
            self._show_blocks()

    def _picture_here(self) -> int | None:
        """The picture that the chosen step shows, or the last one before it."""
        steps = self._book.library.animation(self.page.script).steps
        shown = [step.a for step in steps[: self.steps.at + 1] if step.kind == SHOW]
        later = (step.a for step in steps if step.kind == SHOW)
        return shown[-1] if shown else next(later, None)

    def _show_blocks(self) -> None:
        library = self._book.library
        ref, number = self._graphics()
        pictures = self._book.pictures
        page = pictures.pages[ref]
        colours = next(one for one in page.colours if one.number == number)
        drawing = pictures.drawing(page, 0)
        table = picture_colours(pictures.colour_values(colours))
        self.blocks.show_sheet(
            indexed_image(bytes(drawing.pixels), drawing.picture.width, drawing.picture.height,
                          table)
        )  # fmt: skip
        animation = library.animation(self.page.script)
        self._picture = self._picture_here()
        size = animation.width, animation.height
        if self._picture is None:
            self.blocks.show_picture((), size, "No picture yet")
            self.blocks.hint.setText("Add a step that shows a new picture.")
            return
        title = self._book.steps(self.page).picture_name(self._picture)
        blocks = library.picture(animation, self._picture, over_party=self.player.over_party)
        self.blocks.show_picture(blocks, size, title)
        times = sum(step.kind == SHOW and step.a == self._picture for step in animation.steps)
        hint = f"{times} steps show this picture." if times > 1 else ""
        last = not any(step.kind == SHOW for step in animation.steps[self.steps.at + 1 :])
        if last and animation.repeat == 1 and SPEEDS[animation.speed] == 1:
            hint = "The last picture is never seen, because the animation ends right after it."
        self.blocks.hint.setText(hint)

    def _choose_step(self, at: int) -> None:
        if at < 0 or self.page is None or self.page.script is None:
            return
        self._show_blocks()
        step = self._book.library.animation(self.page.script).steps[at]
        if step.kind == SHOW:
            self.player.go_to_step(at)

    def _drawn(self, blocks: tuple) -> None:
        self._do(lambda: self._book.library.draw(
            self.page.script, self._picture, blocks, "Change a picture", self.ref,
            over_party=self.player.over_party,
        ))  # fmt: skip

    # Changing

    def _do(self, work) -> None:
        try:
            work()
        except (WorkshopError, OSError) as error:
            box = QMessageBox(
                QMessageBox.Icon.Warning, "FF4Workshop", "That did not work.", parent=self
            )
            box.setInformativeText(f"{error}.")
            box.exec()
        else:
            make_room(self, self._book.session)
        self.refresh()
        self.edited.emit()

    def hideEvent(self, event) -> None:  # noqa: N802
        self.player.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._state.save(self, self._splitters)
        event.accept()

    def reject(self) -> None:
        """Esc closes the window the same way as its button."""
        self.close()
