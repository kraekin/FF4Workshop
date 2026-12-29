"""Pictures that come from elsewhere or go there: files, the clipboard, and other programs."""

import json
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QMimeData, QObject
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import QDialog, QFileDialog

from ff4workshop.errors import WorkshopError
from ff4workshop.model.pictures import Colours
from ff4workshop.services.pictures.exchange import Image, import_image
from ff4workshop.services.pictures.patches import Patch, from_rgba
from ff4workshop.ui.outside_editor import OutsideEditor
from ff4workshop.ui.picture_files import ImportDialog, explain, read_image, to_image, write_png

if TYPE_CHECKING:
    from ff4workshop.ui.picture_window import PictureWindow

_PNG = "PNG image (*.png)"
_IMAGES = "Images (*.png *.bmp *.gif *.jpg *.jpeg);;All files (*)"
_PROGRAMS = "Programs (*.exe);;All files (*)"
_PART = "application/x-ff4workshop-part"


def to_mime(patch: Patch) -> QMimeData:
    """For this program with its colour numbers, and for others as an image."""
    data = QMimeData()
    whole = patch.width, patch.height, patch.numbers, patch.values
    data.setData(_PART, json.dumps(whole).encode())
    image = QImage(patch.rgba, patch.width, patch.height, patch.width * 4,
                   QImage.Format.Format_RGBA8888)  # fmt: skip
    data.setImageData(image.copy())
    return data


def from_mime(data: QMimeData) -> Patch | None:
    """None if there is nothing that can be pasted into a picture."""
    if data.hasFormat(_PART):
        try:
            width, height, numbers, values = json.loads(bytes(data.data(_PART)))
        except ValueError:
            raise WorkshopError("Another program is using the clipboard. Try it again") from None
        return Patch(width, height, tuple(numbers), tuple(values))
    if data.hasImage():
        image = QImage(data.imageData())
        return None if image.isNull() else _patch(to_image(image))
    if path := dropped_file(data):
        return _patch(read_image(path))
    return None


def _patch(image: Image) -> Patch:
    return from_rgba(image.width, image.height, image.rgba)


def dropped_file(data: QMimeData) -> Path | None:
    paths = [Path(url.toLocalFile()) for url in data.urls() if url.isLocalFile()]
    return paths[0] if len(paths) == 1 else None


class PictureExchange(QObject):
    def __init__(self, window: "PictureWindow") -> None:
        super().__init__(window)
        self._window, self._state = window, window.state
        self.outside = OutsideEditor(self)

    # Clipboard

    def copy(self, patch: Patch) -> None:
        QGuiApplication.clipboard().setMimeData(to_mime(patch))
        self._window.say(
            f"Copied {patch.width} by {patch.height} pixels. "
            "Click where they should go, then paste (Ctrl+V)."
        )

    def paste(self, by_number: bool = False) -> None:
        self._window.attempt(lambda: self._paste(by_number))

    def _paste(self, by_number: bool) -> None:
        patch = from_mime(QGuiApplication.clipboard().mimeData())
        if patch is None:
            self._window.say("The clipboard has no picture.")
        else:
            self.put(patch, by_number)

    def put(self, patch: Patch, by_number: bool = False) -> None:
        window = self._window
        if window.canvas.drawing is None:
            return
        if window.tools.locked:
            raise WorkshopError("This view is only for looking. Open one tile or piece first")
        picture = window.canvas.drawing.picture
        window.tools.paste(patch, window.canvas.first_shown(), by_number)
        if patch.width > picture.width or patch.height > picture.height:
            window.say(
                f"This is larger than the picture, with {patch.width} by {patch.height} pixels. "
                "Drag it until the right part shows."
            )

    # Files

    def _suggested(self) -> str:
        folder = Path(self._state.value("folder", str(Path.home()), str))
        return str(folder / f"{self._window.shown_name}.png")

    def export(self) -> None:
        window = self._window
        name, _ = QFileDialog.getSaveFileName(window, "Export PNG", self._suggested(), _PNG)
        if name:
            path = Path(name)
            path = path if path.suffix else path.with_suffix(".png")
            self._state.set_value("folder", str(path.parent))
            window.attempt(lambda: write_png(path, window.canvas.drawing, window.colouring.values))

    def import_(self) -> None:
        name, _ = QFileDialog.getOpenFileName(
            self._window, "Import an image", self._suggested(), _IMAGES
        )
        if name:
            self._state.set_value("folder", str(Path(name).parent))
            self.take_file(Path(name))

    def take_file(self, path: Path) -> None:
        self._window.attempt(lambda: self.import_file(path))

    def import_file(self, path: Path) -> None:
        """An image as large as the picture replaces it. A smaller one becomes a part of it."""
        window, image = self._window, read_image(path)
        size = image.width, image.height
        page, view, part = window.page, window.view_number, window.part
        if part and size == window.size_of(part):
            dialog = ImportDialog(
                window.book, page, view, window.colouring.which, image, window, part
            )
        elif size == window.size_of(None):
            dialog = ImportDialog(window.book, page, view, window.colouring.which, image, window)
        else:
            width, height = window.size_of(part)
            if image.width > width or image.height > height:
                raise WorkshopError(
                    f"The image must have at most {width} by {height} pixels, "
                    f"but it has {image.width} by {image.height}"
                )
            self.put(_patch(image))
            window.say("The image is smaller than the picture. Drag it to where it should go.")
            return
        if dialog.exec() == QDialog.DialogCode.Accepted:
            dialog.save()
            window.take_over()

    # Another program

    def choose_program(self) -> bool:
        now = self._state.value("program", "", str)
        name, _ = QFileDialog.getOpenFileName(
            self._window, "Choose a drawing program", now, _PROGRAMS
        )
        if name:
            self._state.set_value("program", name)
        return bool(name)

    def edit_outside(self) -> None:
        program = self._state.value("program", "", str)
        if not Path(program).is_file() or not program:
            if not self.choose_program():
                return
            program = self._state.value("program", "", str)
        self._window.attempt(lambda: self.hand_over(program))

    def hand_over(self, program: str) -> Path:
        """Write the picture, start the program with it, and take over what it saves."""
        window = self._window
        ref, view, part = window.ref, window.view_number, window.part
        colours = window.colouring.palette
        path = self.outside.file_for(
            window.shown_name, ref.kind, ref.index, view, window.parts.number
        )
        write_png(path, window.canvas.drawing, window.colouring.values)
        self.outside.watch(path, lambda p: self._saved(p, ref, view, part, colours))
        self.outside.start(program, path)
        window.say(f"{Path(program).stem} has the picture. It changes here each time you save.")
        return path

    def _saved(self, path: Path, ref, view: int, part, colours: Colours) -> None:
        """The other program has saved. Its picture may not be the one that is shown now."""
        window = self._window
        page = window.book.pages.get(ref)
        if page is None or view >= len(page.views):
            return
        window.tools.cancel()
        try:
            drawing = window.book.drawing(page, view, part)
            values = window.book.colour_values(colours)
            result = import_image(drawing, colours, values, read_image(path), adapt=False)
            window.book.save(page, result.drawing, "Edit in another program")
        except WorkshopError as error:
            window.say(f"{page.name}: {error}.")
            return
        window.take_over()
        window.say(
            " ".join(
                (
                    f"{page.name} now has the changes from the other program.",
                    *explain(result, False),
                )
            )
        )
