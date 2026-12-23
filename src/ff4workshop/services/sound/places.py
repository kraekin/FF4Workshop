"""The music that the program chooses: on world maps, in vehicles, battles and some scenes."""

from collections.abc import Iterator

from ff4workshop.model.data_refs import MUSIC_PLACES, DataRef
from ff4workshop.project.session import Session
from ff4workshop.services.data.forms import CHOICE, Choices, Entry, Section
from ff4workshop.services.labels import Labels
from ff4workshop.services.sound.placing import FIXED, FIXED_SONGS, fixed_song, set_fixed_song
from ff4workshop.services.sound.tune import song_piece
from ff4workshop.services.world_rules import NAMES, Vehicle

WORLDS, BATTLES, OTHERS = range(3)
PAGES = ("World maps and vehicles", "Battles", "Title screen and scenes")
_WORLD_SONGS, _VEHICLE_SONGS, _BATTLE_SONGS = "worldSongs", "vehicleSongs", "battleSongs"
_WORLD_NAMES = ("The overworld", "The underworld", "The moon")
_BATTLE_NAMES = ("The usual battle", "Boss battles", "The four fiends")
_VEHICLES = [vehicle for vehicle in Vehicle if vehicle is not Vehicle.FOOT]
"""On foot, the music of the world plays."""


class Places:
    def __init__(self, session: Session, labels: Labels) -> None:
        self._session, self._labels = session, labels

    def songs(self) -> Choices:
        return tuple((i, self._labels.song(i)) for i in range(self._labels.song_count))

    def all(self) -> Iterator[tuple[int, str, int]]:
        """Every place: its page, its name and the song."""
        session = self._session
        for world, name in enumerate(_WORLD_NAMES):
            yield WORLDS, name, session.entries(_WORLD_SONGS)[world][0]
        for vehicle in _VEHICLES:
            yield WORLDS, NAMES[vehicle], session.entries(_VEHICLE_SONGS)[vehicle.value][0]
        for number, name in enumerate(_BATTLE_NAMES):
            yield BATTLES, name, session.entries(_BATTLE_SONGS)[number][0]
        for place, fixed in enumerate(FIXED_SONGS):
            yield OTHERS, fixed.name, fixed_song(session, place)

    # A page

    def _tables(self, page: int) -> list[tuple[str, int, str, str]]:
        """The table, the entry, a name and a hint for each place of a page."""
        if page == WORLDS:
            rows = [(_WORLD_SONGS, i, name, "On foot") for i, name in enumerate(_WORLD_NAMES)]
            return rows + [(_VEHICLE_SONGS, v.value, NAMES[v], "") for v in _VEHICLES]
        if page == BATTLES:
            return [(_BATTLE_SONGS, i, name, "") for i, name in enumerate(_BATTLE_NAMES)]
        return [(FIXED, i, fixed.name, fixed.tip) for i, fixed in enumerate(FIXED_SONGS)]

    def sections(self, page: int) -> list[Section]:
        entries = tuple(self._entry(page, *row) for row in self._tables(page))
        if page == WORLDS:
            worlds = len(_WORLD_NAMES)
            return [Section("Worlds", entries[:worlds]), Section("Vehicles", entries[worlds:])]
        if page == BATTLES:
            note = "Each battle says which of these it has. Its page in the battle window shows it."
            return [Section("Battles", entries, note)]
        return [Section("Music in the program", entries)]

    def _entry(self, page: int, table: str, index: int, name: str, tip: str) -> Entry:
        session = self._session

        def get() -> int:
            return (
                fixed_song(session, index) if table == FIXED else session.entries(table)[index][0]
            )

        def put(song: int) -> None:
            ref = DataRef(MUSIC_PLACES, page)
            with session.step(f"Change music: {name}", ref, merge=(ref, name)):
                if table == FIXED:
                    set_fixed_song(session, index, song)
                else:
                    session.set_entry(table, index, bytes((song,)))

        return Entry(name, CHOICE, get, put, self.songs(), tip=tip,
                     listen=lambda song: song_piece(session, song))  # fmt: skip

    def is_changed(self, page: int) -> bool:
        session = self._session
        return any(
            session.entries(table)[index] != session.original(table)[index]
            for table, index, *_ in self._tables(page)
        )

    def restore(self, page: int) -> None:
        session = self._session
        with session.step("Restore the original", DataRef(MUSIC_PLACES, page)):
            for table, index, *_ in self._tables(page):
                if session.entries(table)[index] != session.original(table)[index]:
                    session.set_entry(table, index, session.original(table)[index])
