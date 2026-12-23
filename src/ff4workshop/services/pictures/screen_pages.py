"""Letters and windows, the title, and the scenes between the chapters."""

from ff4workshop.model.data_refs import SCREEN_PICTURE, DataRef
from ff4workshop.model.pictures import Colours, Form, View
from ff4workshop.project.session import Session
from ff4workshop.services.pictures.pages import (
    IN_GAME,
    PIECES,
    Page,
    PageTools,
    from_tilemap,
    in_blocks,
    line_up,
)

SCREENS = "Text, title and scenes"
_WINDOW_COLOUR = 0x3000
_TEXTURE = 32
"""The graphics of space begin with a texture that the program turns. It has no pieces."""
_PLAYER = "The player chooses this colour in the menu Custom"
_TEXT_COLOURS = ("White text", "Grey text", "Yellow text", "Pink text")


class ScreenPages:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._tools = PageTools(session)

    def pages(self) -> list[Page]:
        tools = self._tools
        three, four, world = Form.THREE_BITS, Form.FOUR_BITS, Form.WORLD
        planets, sky = self._rows("solarSystemPalette", 16), self._rows("creditsPalette", 16)
        start = tools.start
        solar = start("solarSystemGraphics")
        others = tools.count("solarSystemGraphics", four) - _TEXTURE
        found = [
            ("Letters and windows", (View(PIECES, line_up(
                start("windowGraphics"), 256, Form.TWO_BITS, row_size=4)),), self._text(), 4),
            ("Title", self._screens("splashGraphics", four, 16, ("splashTilemap", IN_GAME)),
             self._whole("splashPalette"), 16),
            ("Prologue", self._screens(
                "prologueGraphics", three, 16, ("prologueTilemap1", "In front"),
                ("prologueTilemap2", "Behind")), self._whole("prologuePalette"), 16),
            ("Prologue: moons", (View(IN_GAME, in_blocks(
                start("prologueMoonGraphics"), 4, four, 1, row_size=8)),),
             (Colours("Moons", tools.places("prologueMoonPalette", 0, 8)),), 8),
            ("Telescope: Earth and moon", (View(IN_GAME, in_blocks(
                start("telescopeGraphics"), 8, four, 2)),), self._rows("telescopePalette", 16), 16),
            ("Space: planets and ship", (View(PIECES, line_up(
                solar + _TEXTURE * four.size, others, four)),), planets[6:] + planets[:6], 16),
            ("Space: big moon", (View(PIECES, line_up(
                start("solarSystemBigMoon"), tools.count("solarSystemBigMoon", world), world)),),
             planets[1:] + planets[:1], 16),
            ("Ending: stars", (View(PIECES, line_up(
                start("creditsStarsGraphics"), 22, three, 8, row_size=8)),),
             self._rows("creditsPalette", 8, 16), 8),
            ("Ending: The End", (View(PIECES, line_up(
                start("theEndGraphics"), tools.count("theEndGraphics", world), world)),), sky, 16),
        ]  # fmt: skip
        return [
            Page(DataRef(SCREEN_PICTURE, i), name, SCREENS, views, colours, size, len(colours))
            for i, (name, views, colours, size) in enumerate(found)
        ]

    def _screens(
        self, table: str, form: Form, row_size: int, *maps: tuple[str, str]
    ) -> tuple[View, ...]:
        at = self._tools.start(table)
        views = [
            View(name, from_tilemap(self._session.entries(key)[0], at, form, 32, row_size))
            for key, name in maps
        ]
        # A piece alone is shown in the colours that it has on the screen.
        rows = {cell.at: cell.row for view in views for cell in view.picture.cells}
        pieces = line_up(at, self._tools.count(table, form), form, row_size=row_size)
        cells = tuple(cell._replace(row=rows.get(cell.at, 0)) for cell in pieces.cells)
        return (*views, View(PIECES, type(pieces)(form, 16, cells, row_size)))

    def _whole(self, table: str) -> tuple[Colours, ...]:
        found = self._session.table(table)
        return (Colours("All colours", tuple(range(found.offset, found.end, 2))),)

    def _rows(self, table: str, size: int, step: int | None = None) -> tuple[Colours, ...]:
        """Each row of a palette as a choice."""
        found = self._session.table(table)
        starts = range(found.offset, found.end, (step or size) * 2)
        return tuple(
            Colours(f"Colours {i + 1}", tuple(range(start, start + size * 2, 2)))
            for i, start in enumerate(starts)
        )

    def _text(self) -> tuple[Colours, ...]:
        start = self._tools.start("windowPalette")
        return tuple(
            Colours(
                name,
                (start + row * 8, None, start + row * 8 + 4, start + row * 8 + 6),
                {1: _WINDOW_COLOUR},
                {1: _PLAYER},
            )
            for row, name in enumerate(_TEXT_COLOURS)
        )
