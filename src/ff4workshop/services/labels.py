"""Finding a readable name for a numbered thing, such as an item, map or switch."""

from typing import Any

from ff4workshop.codecs.text import TextCodec
from ff4workshop.errors import DataError
from ff4workshop.project.session import Session
from ff4workshop.rom.graphics import FIRST_BACKDROP, FIRST_SPRITE
from ff4workshop.services.names import Names


class Labels:
    def __init__(self, session: Session) -> None:
        self._session = session
        self._names = Names(session)
        self.dialogue_codec = TextCodec(session.schema, "dialog")

    def of(self, source: Any, index: int) -> str:
        """Name entry index of a table, or of a list of names in the schema."""
        if isinstance(source, str):
            table = self._session.schema.tables[source]
            if table.layout["type"] in ("text", "assembly") and table.in_rom:
                try:
                    return self._names.get(source, index).replace("\n", " ").strip()
                except (DataError, IndexError):
                    pass
            source = table.labels
        if not source:
            return str(index)
        text = source.get("string", {}).get(str(index)) or source.get("default", "%i")
        return text.replace("%i", str(index))

    def has(self, table: str, index: int) -> bool:
        labels = self._session.schema.tables[table].labels or {}
        return str(index) in labels.get("string", {})

    def item(self, index: int) -> str:
        return self.of("itemNames", index) or "Nothing"

    @property
    def session(self) -> Session:
        return self._session

    def own(self, table: str, index: int) -> str:
        """A name that the user has given, or nothing."""
        return self._session.entries(table)[index].decode("utf-8", "replace")

    def sprite(self, index: int) -> str:
        """What a character on a map looks like."""
        if index < FIRST_SPRITE:
            return self.of("mapSpriteGraphics", index)
        return self.own("spriteNames", index - FIRST_SPRITE) or f"Own {index - FIRST_SPRITE + 1}"

    def backdrop(self, index: int) -> str:
        """A battle background, also an own one."""
        own = index - FIRST_BACKDROP
        if own < 0:
            return self.of("battleBackgroundProperties", index)
        return self.own("backdropNames", own) or f"Own {own + 1}"

    def switch(self, index: int) -> str:
        if own := self.own("switchNames", index):
            return own
        if self.has("initEventSwitch", index):
            return self.of("initEventSwitch", index)
        return f"Switch {index}"

    def counter(self, index: int) -> str:
        return self.own("counterNames", index) or f"Counter {index + 1}"

    def event(self, index: int) -> str:
        if index == 0:
            return "Nothing"
        return self.own("eventNames", index) or self.of("eventScript", index)

    def npc(self, number: int) -> str:
        """The name of a character, or nothing if it only has a number."""
        if own := self.own("npcNames", number):
            return own
        known = self.has("initNPCSwitch", number)
        return self.of("initNPCSwitch", number) if known else ""

    def song(self, index: int) -> str:
        return self.own("songNames", index) or self.default_song(index)

    def default_song(self, index: int) -> str:
        return self.of("songScripts", index)

    @property
    def song_count(self) -> int:
        return len(self._session.entries("songScripts"))

    def battle(self, index: int) -> str:
        """Name a battle by its monsters."""
        if index >= len(self._session.entries("battleProperties")):
            return f"Battle {index}"
        data = self._session.entries("battleProperties")[index]
        monsters = [self.of("monsterName", n) for n in data[1:4] if n != 0xFF]
        return " and ".join(dict.fromkeys(monsters)) or f"Battle {index}"
