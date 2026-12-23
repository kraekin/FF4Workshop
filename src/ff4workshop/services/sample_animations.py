"""Ready-made edits of battle animations for the test sheets."""

from collections.abc import Sequence

from ff4workshop.codecs.animation import SHOW, is_blank
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import DataRef
from ff4workshop.services.animations.book import AnimationBook, AnimationPage

_FLIP_DOWN = 0x40


class AnimationEdits:
    def __init__(self, book: AnimationBook) -> None:
        self._book = book

    def _page(self, kind: str, index: int) -> AnimationPage:
        return self._book.page(DataRef(kind, index))

    def set(self, kind: str, index: int, name: str, value: int) -> None:
        """Change a value of a page, by its name in the window."""
        entries = [e for part in self._page(kind, index).sections for e in part.entries]
        entry = next((entry for entry in entries if entry.name == name), None)
        if entry is None or value not in dict(entry.choices):
            raise DataError(f"{name} cannot be {value}")
        entry.set(value)

    def own(self, kind: str, index: int) -> None:
        """Give an attack its own copy of its animation."""
        page = self._page(kind, index)
        self._book.library.own_copy(page.attack, page.ref)

    def turn(self, kind: str, index: int) -> None:
        """Put every picture upside down."""
        page, library = self._page(kind, index), self._book.library
        for at in range(len(library.animation(page.script).pictures())):
            animation = library.animation(page.script)
            number, width = animation.pictures()[at], animation.width
            blocks = library.picture(animation, number)
            rows = [blocks[i : i + width] for i in range(0, len(blocks), width)]
            new = tuple(b if is_blank(b) else b ^ _FLIP_DOWN for row in rows[::-1] for b in row)
            library.draw(page.script, number, new, "Turn", page.ref)

    def steps(self, kind: str, index: int, steps: Sequence[Sequence]) -> None:
        """Put other steps in place of all steps.

        Each has a kind and its values by their order in the window. A new picture has its blocks.
        """
        page, library = self._page(kind, index), self._book.library
        editor = self._book.steps(page)
        while editor.lines():
            editor.remove(0)
        for what, *values in steps:
            at = len(editor.lines())
            if what == "blocks":
                library.add_picture(page.script, at, tuple(values[0]), page.ref)
                continue
            if what == "again":
                shown = [s.a for s in library.animation(page.script).steps if s.kind == SHOW]
                editor.add(SHOW, at - 1)
                editor.entries(at)[0].set(list(dict.fromkeys(shown))[values[0]])
                continue
            editor.add(what, at - 1)
            for entry, value in zip(editor.entries(at), values, strict=True):
                entry.set(value)
