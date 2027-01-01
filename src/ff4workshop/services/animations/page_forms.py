"""The forms of the window for battle animations: how something looks, and how it moves."""

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import replace
from typing import TYPE_CHECKING

from ff4workshop.codecs.animation import SIZES, SPEEDS
from ff4workshop.model.data_refs import ATTACK_PICTURE, LOOK, SWING, WEAPON_PICTURE, DataRef
from ff4workshop.model.scripts import SOUNDS as SOUND_COUNT
from ff4workshop.rom.graphics import FIRST_EFFECT
from ff4workshop.services.animations.library import (
    CASTING,
    EFFECT,
    GRAPHICS,
    LOOKS,
    PALETTE,
    SCRIPT,
)
from ff4workshop.services.animations.links import ITEM_LOOKS, WEAPONS
from ff4workshop.services.animations.names import MOVEMENTS, WITHOUT_SCRIPT, effect_choices
from ff4workshop.services.data.forms import CHOICE, Choices, Entry, OwnChoice, Section
from ff4workshop.services.own_effects import EFFECT_COLOURS, MAGIC, WEAPON, effect_name, own_effects
from ff4workshop.services.pictures.effect_pages import SHEET
from ff4workshop.services.pictures.pages import numbered, some_names
from ff4workshop.services.sound.names import sound_name
from ff4workshop.services.sound.tune import sound_piece

if TYPE_CHECKING:
    from ff4workshop.services.animations.book import AnimationBook

SOUNDS, SWINGS = "attackSoundEffect", "weaponAnimationProperties"
SWUNG = {0x48: "Swing a rod", 0x4C: "Throw a dancing knife"}
"""Some items show a weapon instead of the spell with this number."""
_PLACES = ("In the middle of the target", "On the ground at the target",
           "Down from the top of the target", "Above the target")  # fmt: skip


class AnimationForms:
    def __init__(self, book: "AnimationBook") -> None:
        self._book = book
        self.session, self.library = book.session, book.library

    def _entry(self, ref: DataRef, name: str, table: str, index: int, byte: int, choices: Choices,
               tip: str = "") -> Entry:  # fmt: skip
        def get() -> int:
            return self.session.entries(table)[index][byte]

        def put(value: int) -> None:
            data = bytearray(self.session.entries(table)[index])
            data[byte] = value
            with self.session.step(f"Change {name.lower()}", ref, (ref, name)):
                self.session.set_entry(table, index, bytes(data))

        now = get()
        if now not in dict(choices):
            choices = (*choices, (now, f"{name} {now}"))
        return Entry(name, CHOICE, get, put, choices, tip=tip)

    def palettes(self) -> Choices:
        page = self._book.pictures.pages[DataRef(WEAPON_PICTURE, SHEET)]
        return tuple(sorted((one.number, one.name) for one in page.colours))

    def _with_own(self, entry: Entry, what: str, user: DataRef) -> Entry:
        """A value that can be one of the project's own, with a button to make one."""
        return replace(entry, own=OwnChoice(what, self._book.pictures.maps, user))

    def _named(self, names: Iterable[tuple[int, str]], word: str, count: int = 0) -> Choices:
        """Numbers with some of the things that use them."""
        users: dict[int, list[str]] = defaultdict(list)
        for number, name in names:
            users[number].append(name)
        texts = numbered(users, max(count, *users, 0) + 1, word)
        return tuple((i, texts[i]) for i in sorted(set(users) | set(range(count))))

    def _sounds(self, users: list[tuple[int, str]]) -> Choices:
        """All sounds, with the user's name or with some of the attacks that use them."""
        labels = self._book.labels
        return tuple(
            (i, f"Sound {sound_name(labels, i)}" if labels.own("soundNames", i) else text)
            for i, text in self._named(users, "Sound", SOUND_COUNT)
        )

    def _attacks(self, value: Callable[[int], int]) -> list[tuple[int, str]]:
        looks = [r.index for r in self._book.refs() if r.kind == LOOK]
        return [(value(i), self._book.name(DataRef(LOOK, i))) for i in looks]

    def look(self, ref: DataRef, attack: int) -> Section:
        library, row = self.library, attack - 1
        graphics = tuple(
            (r.index, page.name if r.index >= FIRST_EFFECT else f"{r.index}: {page.name}")
            for r, page in self._book.pictures.pages.items()
            if r.kind == ATTACK_PICTURE and r.index != SHEET
        )
        user = DataRef(LOOK, attack)
        looks = self._attacks(lambda i: library.look(i)[SCRIPT])
        free = [i for i in range(len(CASTING), library.scripts)
                if library.exists(i) and not library.users(i)]  # fmt: skip
        scripts = [one for one in self._named(looks, "Animation") if one[0] >= len(CASTING)]
        scripts += [(i, f"Animation {i}: not used") for i in free]
        sounds = self._attacks(lambda i: self.session.entries(SOUNDS)[i - 1][0])
        effect = library.look(attack)[EFFECT]
        entries = [
            self._with_own(
                self._entry(ref, "Colours", LOOKS, row, PALETTE, self.palettes()),
                EFFECT_COLOURS,
                user,
            ),
            self._with_own(
                self._entry(ref, "Graphics", LOOKS, row, GRAPHICS, graphics), MAGIC, user
            ),
        ]
        note = "This animation has no steps that can be changed."
        if effect not in WITHOUT_SCRIPT:
            note = ""
            entries.append(
                self._entry(ref, "Animation", LOOKS, row, SCRIPT, tuple(sorted(scripts)))
            )
        entries += [
            self._entry(ref, "Effect", LOOKS, row, EFFECT, effect_choices(effect),
                        "A special effect that is shown with the animation"),
            replace(
                self._entry(ref, "Sound", SOUNDS, row, 0, self._sounds(sounds),
                            "When it starts depends on the animation"),
                listen=lambda number: sound_piece(self.session, number),
            ),
        ]  # fmt: skip
        name = self._book.name(DataRef(LOOK, attack))
        return Section("Look" if ref.kind == LOOK else f"Look of {name}",
                       tuple(entries), note)  # fmt: skip

    def _weapons(self) -> Choices:
        """The pictures of weapons. The page of an original one has the names of those with it."""
        session = self.session
        pages = [(r.index, page.name) for r, page in self._book.pictures.pages.items()
                 if r.kind == WEAPON_PICTURE and r.index < FIRST_EFFECT]  # fmt: skip
        own = own_effects(session, WEAPON)
        return (
            *((i, f"{i}: {name}") for i, name in pages),
            *((i, effect_name(session, WEAPON, i)) for i in own),
        )

    def swing(self, ref: DataRef) -> Section:
        records = self.session.entries(SWINGS)

        def used(byte: int, word: str) -> Choices:
            names = [(records[i][byte], self._book.name(DataRef(SWING, i))) for i in range(WEAPONS)]
            return self._named(names, word)

        note = "The movements of the party member and the weapon cannot be changed."
        return Section("Look", (
            self._with_own(self._entry(ref, "Colours", SWINGS, ref.index, 0, self.palettes()),
                           EFFECT_COLOURS, ref),
            self._with_own(self._entry(ref, "Weapon", SWINGS, ref.index, 1, self._weapons()),
                           WEAPON, ref),
            self._entry(ref, "Hit", SWINGS, ref.index, 2, used(2, "Hit"),
                        "What is shown at the target"),
            self._entry(ref, "Movement", SWINGS, ref.index, 3, tuple(enumerate(MOVEMENTS)),
                        "Bows and arrows only work with their own movements"),
        ), note)  # fmt: skip

    def used(self, ref: DataRef) -> Section:
        choices = [(0, "Nothing"), *((i, name) for i, name in SWUNG.items())]
        choices += [(r.index, self._book.name(r)) for r in self._book.refs()
                    if r.kind == LOOK and r.index not in SWUNG]  # fmt: skip
        return Section("When it is used", (
            self._entry(ref, "Looks like", ITEM_LOOKS, ref.index, 0, tuple(choices)),
        ))  # fmt: skip

    def settings(self, ref: DataRef, script: int) -> Section:
        library = self.library

        def entry(name: str, key: str, choices: Iterable[tuple[int, str]]) -> Entry:
            def put(value: int) -> None:
                merge = (ref, key)
                if key == "size":
                    library.resize(script, value, ref, merge)
                    return
                new = replace(library.animation(script), **{key: value})
                library.change(script, new, f"Change {name.lower()}", ref, merge)

            return Entry(name, CHOICE, lambda: int(getattr(library.animation(script), key)), put,
                         tuple(choices))  # fmt: skip

        now = library.animation(script).size
        sizes = {size: i for i, size in reversed(list(enumerate(SIZES)))} | {SIZES[now]: now}
        return Section("Animation", (
            entry("Size", "size", (
                (i, f"{w * 16} by {h * 16} pixels") for (w, h), i in sorted(sizes.items())
            )),
            entry("Speed", "speed", (
                (i, f"{n} frames for each picture" if n > 1 else "1 frame for each picture")
                for i, n in enumerate(SPEEDS)
            )),
            entry("Runs", "repeat",
                  ((i, "Once" if i == 1 else f"{i} times") for i in range(1, 17))),
            entry("Place", "place", enumerate(_PLACES)),
        ), self._sharing_note(ref, script))  # fmt: skip

    def _sharing_note(self, ref: DataRef, script: int) -> str:
        names = self._book.shared_with(script, ref.index if ref.kind == LOOK else None)
        return f"Also used by {some_names(names)}. Changes here show there too." if names else ""
