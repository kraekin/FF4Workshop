"""Finding and replacing words in many texts at once."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from ff4workshop.errors import DataError
from ff4workshop.model.texts import TextRef
from ff4workshop.services.text_codes import TOKEN
from ff4workshop.services.texts import Texts, kind_of


@dataclass(frozen=True)
class Query:
    text: str
    match_case: bool = False
    whole_words: bool = False

    @property
    def pattern(self) -> re.Pattern[str]:
        """A space also matches the end of a row, because rows end between words."""
        words = [re.escape(word) for word in self.text.split(" ")]
        pattern = r"[ \n]+".join(words) if len(words) > 1 else words[0]
        if self.whole_words:
            pattern = rf"(?<![\w']){pattern}(?![\w'])"
        return re.compile(pattern, 0 if self.match_case else re.IGNORECASE)

    def finds(self, text: str) -> bool:
        return bool(self.text) and self.pattern.search(text) is not None

    def places(self, text: str) -> list[tuple[int, int]]:
        """What may be replaced. A code such as {Cecil} counts only as a whole."""
        if not self.text:
            return []
        codes = [match.span() for match in TOKEN.finditer(text)]
        return [
            (start, end)
            for start, end in (match.span() for match in self.pattern.finditer(text))
            if start < end and not any(_cuts(start, end, *code) for code in codes)
        ]


def _cuts(start: int, end: int, first: int, last: int) -> bool:
    """Whether a match covers a part of a code, but not all of it."""
    return start < last and first < end and not (start <= first and last <= end)


@dataclass
class Replaced:
    changed: list[TextRef]
    count: int
    failed: list[tuple[TextRef, str]]
    """Texts that stay as they were, with the reason."""
    drafts: dict[TextRef, str] = field(default_factory=dict)
    """Texts with a mistake where something was replaced. They still have a mistake."""


def replace_in(text: str, query: Query, new: str) -> tuple[str, int]:
    places = query.places(text)
    for start, end in reversed(places):
        text = text[:start] + new + text[end:]
    return text, len(places)


def replace_all(
    texts: Texts,
    refs: list[TextRef],
    query: Query,
    new: str,
    drafts: Mapping[TextRef, str] | None = None,
) -> Replaced:
    """Replace in every text as one undo step. Rows that become too long are broken again.

    Drafts are what the user has typed where the project cannot have it yet.
    """
    result, drafts = Replaced([], 0, []), drafts or {}
    with texts.session.step("Replace in texts", refs[0] if refs else None):
        for ref in refs:
            old = drafts.get(ref, texts.get(ref))
            text, count = replace_in(old, query, new)
            if text == old:
                continue
            if kind_of(ref).width is None:
                text = texts.codes.wrap(text, keep=old.split("\n"))
            try:
                texts.set(ref, text)
            except DataError as error:
                if ref not in drafts:
                    result.failed.append((ref, str(error)))
                    continue
                result.drafts[ref] = text
            else:
                result.changed.append(ref)
            result.count += count
    return result
