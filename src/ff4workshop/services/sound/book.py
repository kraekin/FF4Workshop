"""Everything that the music window lists and shows: songs, sounds, instruments and rules."""

from dataclasses import dataclass

from ff4workshop.codecs.song import INSTRUMENT as USES
from ff4workshop.model.data_refs import INSTRUMENT, MUSIC_PLACES, SONG, SOUND, DataRef
from ff4workshop.rom.space import SAMPLE_COUNT
from ff4workshop.services.data.books import DataBooks, Row
from ff4workshop.services.data.forms import CHOICE, TEXT, Choices, Entry, Section
from ff4workshop.services.data.uses import Found
from ff4workshop.services.sound import places as rules
from ff4workshop.services.sound.changes import Words
from ff4workshop.services.sound.instruments import Instruments
from ff4workshop.services.sound.memory import EFFECT_ROOM, OWN_SAMPLE, SLOTS, song_slots
from ff4workshop.services.sound.names import effect_instrument_name, sound_name
from ff4workshop.services.sound.places import Places
from ff4workshop.services.sound.player import Piece
from ff4workshop.services.sound.tune import Tune, effect_parts
from ff4workshop.services.sound.uses import ATTACKS, SoundUses

SONGS, SOUNDS, INSTRUMENTS, RULES = GROUPS = (
    "Songs", "Sound effects", "Instruments", "Where music plays",
)  # fmt: skip
_GROUP_OF = {SONG: SONGS, SOUND: SOUNDS, INSTRUMENT: INSTRUMENTS, MUSIC_PLACES: RULES}
_EFFECT_INSTRUMENTS = 8
_NAMES = {SONG: "songNames", SOUND: "soundNames"}


@dataclass(frozen=True)
class SoundPage:
    ref: DataRef
    name: str
    sections: tuple[Section, ...]
    tune: Tune | None = None
    """A song or a sound, which has notes."""


class SoundBook:
    def __init__(self, books: DataBooks) -> None:
        self.session = books.session
        self.labels = books.events.labels
        self.places = Places(self.session, self.labels)
        self.instruments = Instruments(self.session, self.labels)
        self._uses = SoundUses(books, self.places)
        self._first_song = 1
        """Song 0 is silence, and its script is only filler."""

    # The list

    def rows(self) -> list[Row]:
        songs = [DataRef(SONG, i) for i in range(self._first_song, self.labels.song_count)]
        parts = effect_parts(self.session)
        sounds = [DataRef(SOUND, i) for i in range(1, len(parts) // 2)]
        numbers = [DataRef(INSTRUMENT, i) for i in self.instruments.numbers]
        pages = [DataRef(MUSIC_PLACES, i) for i in range(len(rules.PAGES))]
        return [
            Row(ref, self._listed(ref), _GROUP_OF[ref.kind], self.is_changed(ref))
            for ref in (*songs, *sounds, *numbers, *pages)
        ]

    @staticmethod
    def groups() -> tuple[str, ...]:
        return GROUPS

    def name(self, ref: DataRef) -> str:
        if ref.kind == SONG:
            return self.labels.song(ref.index)
        if ref.kind == SOUND:
            return f"Sound {sound_name(self.labels, ref.index)}"
        if ref.kind == INSTRUMENT:
            return self.instruments.name(ref.index)
        return rules.PAGES[ref.index]

    def _listed(self, ref: DataRef) -> str:
        """The name. A sound without one gets that of an attack, or the list says very little."""
        name = self.name(ref)
        if ref.kind == SONG and self.is_free(ref.index):
            return f"{name}, free"
        if ref.kind != SOUND or self.labels.own("soundNames", ref.index):
            return name
        attacks = self.uses(ref).get(ATTACKS)
        return f"{name}, {attacks[0].text}" if attacks else name

    def is_free(self, song: int) -> bool:
        """If a song has no notes and plays nowhere, so that it can become a new one."""
        # Its size comes first, and then where each channel starts. 0 is none.
        starts = self.session.entries("songScripts")[song][2:18]
        return not any(starts) and not self.uses(DataRef(SONG, song))

    def copy_song(self, song: int, to: int) -> None:
        """Put a song with its instruments in place of another one."""
        old, new = (Tune(self.session, DataRef(SONG, i)) for i in (song, to))
        with self.session.step("Copy a song", new.ref):
            self.instruments.put_slots(new, self.instruments.slots(song), "")
            new.write(old.channels, "")
            self.rename(new.ref, f"{self.name(old.ref)} (copy)")

    def rename(self, ref: DataRef, text: str) -> None:
        text = text.strip()
        if ref.kind == SONG and text == self.labels.default_song(ref.index):
            text = ""
        with self.session.step(f"Rename a {ref.kind}", ref, merge=(ref, "name")):
            self.session.set_entry(_NAMES[ref.kind], ref.index, text.encode())

    # Changes

    def is_changed(self, ref: DataRef) -> bool:
        if ref.kind == INSTRUMENT:
            return self.instruments.is_changed(ref.index)
        if ref.kind == MUSIC_PLACES:
            return self.places.is_changed(ref.index)
        return Tune(self.session, ref).is_changed

    def restore(self, ref: DataRef) -> None:
        if ref.kind == INSTRUMENT:
            if ref.index not in range(1, SAMPLE_COUNT + 1):
                self.instruments.remove(ref.index)
            else:
                self.instruments.restore(ref.index)
        elif ref.kind == MUSIC_PLACES:
            self.places.restore(ref.index)
        else:
            Tune(self.session, ref).restore()

    # A page

    def page(self, ref: DataRef) -> SoundPage:
        name = self.name(ref)
        if ref.kind == INSTRUMENT:
            return SoundPage(ref, name, tuple(self.instruments.sections(ref.index)))
        if ref.kind == MUSIC_PLACES:
            return SoundPage(ref, name, tuple(self.places.sections(ref.index)))
        tune = Tune(self.session, ref)
        if ref.kind == SOUND:
            entry = Entry("Name", TEXT, lambda: self.labels.own("soundNames", ref.index),
                          lambda text: self.rename(ref, text),
                          tip="Your own name for it. The game only has the number")  # fmt: skip
            return SoundPage(ref, name, (Section("Sound", (entry,)),), tune)
        entry = Entry("Name", TEXT, lambda: self.name(ref), lambda text: self.rename(ref, text))
        return SoundPage(ref, name, (Section("Song", (entry,)), self._slots(tune)), tune)

    def _slots(self, tune: Tune) -> Section:
        song = tune.ref.index
        slots = self.instruments.slots(song)
        choices = self.instruments.choices()
        entries = [
            self._slot(tune, place, ((0, "Remove"), *choices)) for place in range(len(slots))
        ]
        if len(slots) < SLOTS:
            entries.append(self._slot(tune, len(slots), ((0, "Add one..."), *choices)))
        used = self.instruments.used_room(song)
        note = f"{used:,} of {EFFECT_ROOM:,} bytes in the sound chip."
        if used > EFFECT_ROOM:
            note += " They overwrite some sound effects while this song plays."
        return Section("Instruments", tuple(entries), note)

    def _slot(self, tune: Tune, place: int, choices: Choices) -> Entry:
        return Entry(
            f"Instrument {place + 1}", CHOICE,
            lambda: song_slots(self.session, tune.ref.index)[place],
            lambda number: self.instruments.replace_slot(tune, place, number), choices,
            listen=lambda number: self.instruments.piece(number) if number else None,
        )  # fmt: skip

    def technical(self, ref: DataRef) -> list[tuple[str, str]]:
        session, index = self.session, ref.index
        if ref.kind == SONG:
            size, _ = Tune(session, ref).size
            samples = session.entries("songSamples")[index].hex(" ").upper()
            return [("Song number", f"{index} (${index:02X})"), ("Script", f"{size:,} bytes"),
                    ("Song Samples", samples)]  # fmt: skip
        if ref.kind == SOUND:
            parts = effect_parts(session)[2 * index : 2 * index + 2]
            return [("Sound number", f"{index} (${index:02X})"),
                    *((f"Script {i + 1}", part.hex(" ").upper() or "None")
                      for i, part in enumerate(parts))]  # fmt: skip
        if ref.kind == INSTRUMENT:
            sample = self.instruments.sample(index)
            return [("Instrument number", str(index)), ("Loop", f"${sample.loop:04X}"),
                    ("Tuning", f"${sample.tuning:02X}")]  # fmt: skip
        return []

    def uses(self, ref: DataRef) -> Found:
        return self._uses.of(ref)

    # Words for the commands of a channel

    def instrument_codes(self, tune: Tune) -> Choices:
        """The instruments that a channel can choose, by the code in the script."""
        if not tune.is_song:
            return tuple((i, effect_instrument_name(i)) for i in range(_EFFECT_INSTRUMENTS))
        slots = self.instruments.slots(tune.ref.index)
        own = [(OWN_SAMPLE + i, self.instruments.name(n)) for i, n in enumerate(slots)]
        # Some songs use a small one of the sound effects.
        used = {c.values[0] for ch in tune.channels if ch for c in ch.changes if c.code == USES}
        known = {code for code, _ in own}
        others = [(code, effect_instrument_name(code)) for code in sorted(used - known)]
        return (*own, *others)

    def words(self, tune: Tune) -> Words:
        return Words(self.session, self.instrument_codes(tune))

    def main_instrument(self, tune: Tune, number: int) -> str:
        """The first instrument of a channel that plays notes."""
        channel = tune.channels[number]
        if channel is None:
            return "Not used"
        first = channel.notes[0].at if channel.notes else channel.length
        found = [c for c in channel.changes if c.code == USES and c.at <= first]
        names = dict(self.instrument_codes(tune))
        return names.get(found[-1].values[0], "Instrument") if found else "No instrument"

    def piece(self, ref: DataRef) -> Piece:
        if ref.kind == INSTRUMENT:
            return self.instruments.piece(ref.index)
        return Tune(self.session, ref).piece()
