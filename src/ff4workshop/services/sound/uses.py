"""Where each song, sound and instrument is used."""

from collections.abc import Iterator
from operator import is_

from ff4workshop.codecs.script import ScriptCodec
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import (
    INSTRUMENT,
    LOOK,
    MONSTER,
    MUSIC_PLACES,
    SONG,
    SOUND,
    DataRef,
)
from ff4workshop.model.maps import Npc
from ff4workshop.model.texts import TextRef
from ff4workshop.services.animations.links import has_look
from ff4workshop.services.data.books import DataBooks
from ff4workshop.services.data.monsters import COUNTERS, TURN
from ff4workshop.services.data.uses import Found
from ff4workshop.services.sound.memory import song_slots
from ff4workshop.services.sound.places import Places
from ff4workshop.services.text_layout import SONG as SONG_CODE
from ff4workshop.services.text_layout import has_number
from ff4workshop.services.text_uses import TextUses
from ff4workshop.services.use import Use

_MAPS, _EVENTS, _TEXTS, _MONSTERS, _RULES = TITLES = (
    "On maps", "In events", "Started by dialogue", "Started by monsters", "The program plays it",
)  # fmt: skip
ATTACKS, _IN_SONGS = "Attacks and spells", "In songs"
_TEXT_TABLES = ("eventDialog1", "eventDialog2", "mapDialog")
_SOUNDS = "attackSoundEffect"
_SOURCES = (
    "mapProperties", "mapTriggers1", "mapTriggers2", "npcProperties", "npcScript", "triggerScript",
    "eventScript", "moreEvents", "mapLayouts1", "mapLayouts2", "worldTriggers", "eventNames",
    "npcNames", *_TEXT_TABLES, "monsterProperties", "monsterScript", "monsterAction",
    "monsterActionMoon", "monsterName", "spellNames", "attackNames", _SOUNDS, "songSamples",
    "songNames", "worldSongs", "vehicleSongs", "battleSongs", "fixedSongs",
)  # fmt: skip


class SoundUses:
    def __init__(self, books: DataBooks, places: Places) -> None:
        self._books = books
        self._events = books.events
        self._maps = books.events.maps
        self._session = books.session
        self._places = places
        self._texts = TextUses(books.events)
        self._read_from: tuple = ()
        self._uses: dict[tuple[DataRef, str], dict[Use, None]] = {}

    def of(self, ref: DataRef) -> Found:
        source = tuple(self._session.entries(key) for key in _SOURCES)
        if not self._read_from or not all(map(is_, source, self._read_from)):
            self._look_up()
            self._read_from = source
        titles = {SONG: TITLES, SOUND: (ATTACKS, _EVENTS), INSTRUMENT: (_IN_SONGS,)}
        found = {t: tuple(self._uses.get((ref, t), ())) for t in titles.get(ref.kind, ())}
        return {title: uses for title, uses in found.items() if uses}

    def _add(self, kind: str, index: int, title: str, use: Use) -> None:
        self._uses.setdefault((DataRef(kind, index), title), {})[use] = None

    def _look_up(self) -> None:
        self._uses = {}
        song_name = self._events.labels.song
        for song in range(1, self._events.labels.song_count):
            for number in filter(None, song_slots(self._session, song)):
                self._add(INSTRUMENT, number, _IN_SONGS,
                          Use(song_name(song), data=DataRef(SONG, song)))  # fmt: skip
        for page, name, song in self._places.all():
            self._add(SONG, song, _RULES, Use(name, data=DataRef(MUSIC_PLACES, page)))
        for attack, entry in enumerate(self._session.entries(_SOUNDS), start=1):
            if entry[0] and has_look(self._session, attack):
                use = Use(self._books.catalog.spell(attack), data=DataRef(LOOK, attack))
                self._add(SOUND, entry[0], ATTACKS, use)
        self._add_events()
        self._add_texts()
        self._add_monsters()

    def _add_events(self) -> None:
        ran: set[int] = set()
        for number in self._maps.numbers:
            if not self._maps.is_used(number):
                continue
            game_map, where = self._maps.get(number), self._maps.name(number)
            if game_map.world is None:
                song = self._maps.map_fields["song"].read(game_map.properties)
                self._add(SONG, song, _MAPS, Use(where, (number, 0, 0)))
            for script in self._events.on_map(game_map):
                source = script.source
                for clause in script.clauses:
                    what = script.name if isinstance(source, Npc) else clause.event_name
                    place = number, source.x, source.y
                    self._follow(clause.event, number, Use(f"{what}, {where}", place, clause.event))
                    ran.add(clause.event)
        for event in set(self._events.numbers) - ran:
            self._follow(event, None, Use(self._events.name(event), event=event))

    def _follow(self, event: int, number: int | None, use: Use) -> None:
        for _, command, _ in self._events.flow(event, number) if event else ():
            if command.key == "song":
                self._add(SONG, command.data[1], _EVENTS, use)
            elif command.key == "soundEffect" and command.data[1]:
                self._add(SOUND, command.data[1], _EVENTS, use)

    def _add_texts(self) -> None:
        for table in _TEXT_TABLES:
            for index, data in enumerate(self._session.entries(table)):
                for line, song in _songs_in(data):
                    ref = TextRef(table, index, line if table == "mapDialog" else None)
                    for use in self._texts.of(ref) or (Use("Dialogue that nobody says"),):
                        self._add(SONG, song, _TEXTS, use)

    def _add_monsters(self) -> None:
        monsters, places = self._books.fights.monsters, self._books.fights.places
        scripts = self._session.entries("monsterScript")
        codec = ScriptCodec(self._session.schema, "monsterAction")
        songs: list[dict[int, list[int]]] = []
        for table in ("monsterAction", "monsterActionMoon"):
            found: dict[int, list[int]] = {}
            for index, data in enumerate(self._session.entries(table)):
                try:
                    commands = codec.decode(data)
                except DataError:
                    continue
                if played := [c.data[1] for c in commands if c.key == "song"]:
                    found[index] = played
            songs.append(found)
        for monster in range(len(self._session.entries("monsterProperties"))):
            use = None
            for what in (TURN, COUNTERS):
                script = monsters.script(monster, what)
                if script is None or script >= len(scripts):
                    continue
                for number in scripts[script][1:-1:2]:
                    for moon in places.lists(monster):
                        for song in songs[moon].get(number, ()):
                            name = self._books.catalog.monster(monster)
                            use = use or Use(name, data=DataRef(MONSTER, monster))
                            self._add(SONG, song, _MONSTERS, use)


def _songs_in(data: bytes) -> Iterator[tuple[int, int]]:
    """The songs that a text starts, with the line of the text."""
    at = line = 0
    while at < len(data):
        code = data[at]
        if code == 0:
            line += 1
        elif code == SONG_CODE and at + 1 < len(data):
            yield line, data[at + 1]
        at += 1 + has_number(code)
