"""Codes inside text, such as {Cecil} and {wait:20}, in the form the user sees.

Stored text names a character by number. In the editor the original names stand for them, so
{Cecil} stays {Cecil} even if the project gives him another name.
"""

import re
from collections.abc import Collection, Sequence

from ff4workshop.codecs.text import TextCodec
from ff4workshop.project.session import Session
from ff4workshop.services.text_layout import COLUMNS, LONGEST_NAME, PAUSE_UNIT, ROWS

TOKEN = re.compile(r"\{[^{}\n]*\}")
_CHARACTER = re.compile(r"\{char(\d\d)\}")
_BLANK_ROWS = re.compile(r"((?:\{line\})*)(.*)")
_SPEAKER = re.compile(r"\{?[^\s:{}]{1,14}\}?:")
CONTROL_CODES = re.compile(r"\{(wait|song|spaces):\d+\}|\{x[0-9A-F]{2}\}|\{(line|blank|close)\}")
_WIDTHS = {
    "{item}": 9, "{gp}": 6, "{amount}": 6, "{amount2}": 6, "{who}": 6, "{found}": 8,
    "{learned}": 8, "{status}": 8,
}  # fmt: skip
_NOTHING = ("{wait:", "{song:", "{close}")
_REFRESHES = 60
_LONGEST_PAUSE = 255
ICONS = (
    "sword", "darksword", "paladin", "spear", "knife", "katana", "rod", "staff", "claw", "star",
    "boomerang", "axe", "wrench", "music", "bow", "arrow", "hammer", "whip", "shield", "helmet",
    "armor", "glove", "black", "white", "call", "potion", "key", "tent",
)  # fmt: skip


def seconds(refreshes: int) -> str:
    return f"{refreshes / _REFRESHES:.1f} seconds"


def pause(length: float) -> str:
    """The code for a pause of some seconds."""
    steps = round(length * _REFRESHES / PAUSE_UNIT)
    return f"{{wait:{max(1, min(steps, _LONGEST_PAUSE))}}}"


class TextCodes:
    def __init__(self, session: Session) -> None:
        codec = TextCodec(session.schema, "fixedLength")
        names = session.original("characterNames")
        self.names = [codec.decode(names[index]) for index in range(len(names))]
        self._numbers = {f"{{{name}}}": f"{{char{i:02}}}" for i, name in enumerate(self.names)}
        known = TextCodec(session.schema, "dialog")
        self.icons = [name for name in ICONS if known.knows(f"{{{name}}}")]

    def shown(self, text: str) -> str:
        """Turn stored text into what the editor shows."""
        return _CHARACTER.sub(self._name, text)

    def _name(self, match: re.Match[str]) -> str:
        number = int(match.group(1))
        return f"{{{self.names[number]}}}" if number < len(self.names) else match.group()

    def stored(self, text: str) -> str:
        """The other way round. Curly quotes from other programs become straight ones."""
        text = text.replace("\r\n", "\n").replace("\u2019", "'").replace("\u2018", "'")
        return TOKEN.sub(lambda match: self._numbers.get(match.group(), match.group()), text)

    def plain(self, text: str) -> str:
        """Shown text on one line, without the codes that only control the window."""
        text = CONTROL_CODES.sub(" ", text)
        return " ".join(TOKEN.sub(lambda match: match.group()[1:-1], text).split())

    def width(self, text: str, names: Sequence[int] | None = None) -> int:
        """The most room some shown text needs in a row. names has the length of each name."""
        room, at = 0, 0
        for match in TOKEN.finditer(text):
            room += match.start() - at
            at = match.end()
            token = match.group()
            if token in self._numbers:
                number = int(self._numbers[token][5:7])
                room += LONGEST_NAME if names is None else names[number]
            elif token.startswith("{spaces:"):
                room += int(token[8:-1]) if token[8:-1].isdigit() else 0
            elif not token.startswith(_NOTHING):
                room += _WIDTHS.get(token, 1)
        return room + len(text) - at

    def wrap(self, text: str, keep: Collection[str] = ()) -> str:
        """Break rows that are too long between words. Rows that fit stay as they are.

        Rows to keep stay too. Some original ones have room only for shorter names.
        """
        result: list[str] = []
        rows = text.split("\n")
        place = 0
        while place < len(rows):
            blank, row = _BLANK_ROWS.match(rows[place]).groups()
            place += 1
            if blank + row in keep or "{line}" in row or self.width(row) <= COLUMNS:
                result.append(blank + row)
                continue
            fits, rest = self._cut(row)
            result.append(blank + fits)
            if not rest:
                continue
            indent = " " if _SPEAKER.match(row) or row.startswith(" ") else ""
            following = rows[place] if place < len(rows) else None
            if following is not None and _continues(following):
                rows[place] = f"{indent}{rest} {following.strip(' ')}"
            else:
                rows.insert(place, indent + rest)
        return "\n".join(result)

    def _cut(self, row: str) -> tuple[str, str]:
        """The part of a row that fits, and the rest."""
        best = None
        for match in re.finditer(r" +", row):
            if match.start() and row[: match.start()].strip(" "):
                if self.width(row[: match.start()]) > COLUMNS:
                    break
                best = match
        if best:
            return row[: best.start()], row[best.end() :]
        pieces = re.findall(r"\{[^{}]*\}|.", row)
        count = len(pieces)
        # More than the space at the start has to go, or the rest would be the same row again.
        least = 2 if row.startswith(" ") else 1
        while count > least and self.width("".join(pieces[:count])) > COLUMNS:
            count -= 1
        return "".join(pieces[:count]), "".join(pieces[count:])


def _continues(row: str) -> bool:
    """Whether a row goes on with the sentence of the row before it."""
    return bool(row.strip(" ")) and not row.startswith("{line}") and not _SPEAKER.match(row)


def page_break(rows_used: int) -> str:
    """What to put after some text so that the next letter starts a new page."""
    return "\n" + "{line}" * (ROWS - max(1, rows_used))
