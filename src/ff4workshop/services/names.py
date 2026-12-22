"""Reading and changing text in any table that holds one string for each entry."""

from ff4workshop.codecs.text import TextCodec
from ff4workshop.errors import DataError
from ff4workshop.project.session import Session


class Names:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._codecs: dict[str, TextCodec] = {}

    def get(self, key: str, index: int) -> str:
        codec, begin, _ = self._describe(key)
        return codec.decode(self._session.entries(key)[index][begin:])

    def set(self, key: str, index: int, text: str) -> None:
        codec, begin, size = self._describe(key)
        old = self._session.entries(key)[index]
        body = codec.encode(text, size - begin if size else None)
        # Keep bytes the game stores before the text, such as an item's icon.
        self._session.set_entry(key, index, old[:begin] + body)

    def _describe(self, key: str) -> tuple[TextCodec, int, int | None]:
        table = self._session.table(key)
        layout = table.layout
        if layout["type"] == "assembly":
            texts = [item for item in layout["assembly"].values() if item["type"] == "text"]
            layout = texts[0] if len(texts) == 1 else layout
        if layout["type"] != "text":
            raise DataError(f"{table.name} is not a list of text")
        encoding = layout["encoding"]
        if encoding not in self._codecs:
            self._codecs[encoding] = TextCodec(self._session.schema, encoding)
        codec = self._codecs[encoding]
        return codec, layout.get("begin", 0), table.item_length if codec.fixed else None
