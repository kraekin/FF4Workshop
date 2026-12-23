"""Texts without a window of their own: the labels in the menus, the prophecy and the credits.

The prophecy and the credits are long lists of rows. The game scrolls them for a fixed time, so
the number of rows must stay the same. Rows are put in place with spaces, which the game stores
as a count. The editor shows real spaces.
"""

import re

from ff4workshop.errors import DataError
from ff4workshop.project.session import Session
from ff4workshop.services.text_codes import TOKEN

_SPACES = re.compile(r"\{spaces:(\d+)\}")
_RUN = re.compile(r" {2,255}")
LOGO_LETTER = "{xD8}"
"""The A of the company's name in the credits. The only code that these texts can have."""


def show_spaces(text: str) -> str:
    return _SPACES.sub(lambda match: " " * int(match.group(1)), text)


def store_spaces(text: str) -> str:
    """Two spaces and more are stored as a count, as in the original."""
    rows = [_RUN.sub(lambda m: f"{{spaces:{len(m.group())}}}", row) for row in text.split("\n")]
    return "\n".join(rows)


def check_rows(text: str, original: str, width: int) -> None:
    for token in TOKEN.findall(text):
        if token != LOGO_LETTER:
            raise DataError(f"{token} does not work in this kind of text")
    rows, count = text.split("\n"), original.count("\n") + 1
    if len(rows) != count:
        raise DataError(
            f"There must be {count} rows, because the game always scrolls the same distance. "
            f"There are {len(rows)} now"
        )
    for number, row in enumerate(rows, 1):
        size = len(row.replace(LOGO_LETTER, "A"))
        if size > width:
            raise DataError(f"Row {number} has {size} letters. There is room for {width}")


class MenuLabels:
    """Which entries of a table of labels are words, and which menu each is on."""

    def __init__(self, session: Session, tables: tuple[str, ...]) -> None:
        self.places: dict[tuple[str, int], tuple[str, int]] = {}
        """For each label, its menu and its number there."""
        self._widths: dict[tuple[str, int], int] = {}
        counts: dict[str, int] = {}
        for key in tables:
            table = session.table(key)
            for index, menu in sorted((int(i), m) for i, m in table.labels["string"].items()):
                counts[menu] = counts.get(menu, 0) + 1
                self.places[key, index] = menu, counts[menu]
                self._widths[key, index] = table.items[index][1]

    def width(self, table: str, index: int) -> int:
        return self._widths[table, index]

    def indexes(self, table: str) -> list[int]:
        return [index for key, index in self.places if key == table]
