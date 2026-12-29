"""The scripts of battle animations and their pictures: reading, sharing and changing them.

Several attacks can have the same script, and several scripts can show the same picture. A
change to a script reaches every attack that has it, and an attack can get a copy of its own.
Pictures are copied without asking, so that drawing never changes another animation.
"""

from collections import defaultdict
from dataclasses import replace

from ff4workshop.codecs.animation import (
    GROUP,
    GROUPS,
    SHOW,
    SIZES,
    Animation,
    Step,
    decode_picture,
    decode_script,
    encode_picture,
    encode_script,
    mirrored,
    resized,
    step_places,
)
from ff4workshop.errors import DataError
from ff4workshop.model.data_refs import DataRef
from ff4workshop.project.session import Session

SCRIPTS, MORE_SCRIPTS = "attackAnimationScript", "moreAnimationScripts"
PICTURES, MORE_PICTURES = "attackAnimationFrame", "moreAnimationFrames"
LOOKS = "attackGraphicsProperties"
PALETTE, GRAPHICS, SCRIPT, EFFECT = range(4)
"""The bytes of a look."""
NOTHING = 0xFF
CASTING = ("Black magic is cast", "White magic is cast", "A monster is called")
"""The first scripts are also shown before a spell. (PreMagicAnim)"""

Blocks = tuple[int, ...]


class Library:
    def __init__(self, session: Session) -> None:
        self.session = session
        self._first_scripts = len(session.original(SCRIPTS))
        self._first_pictures = len(session.original(PICTURES))
        self.scripts = self._first_scripts + len(session.original(MORE_SCRIPTS))
        """How many there can be. Those after the original ones need the expanded ROM."""
        self._pictures = self._first_pictures + len(session.original(MORE_PICTURES))
        self._known: dict[bytes, Animation] = {}

    # Reading

    def _script_place(self, number: int) -> tuple[str, int]:
        first = self._first_scripts
        return (SCRIPTS, number) if number < first else (MORE_SCRIPTS, number - first)

    def _picture_place(self, number: int) -> tuple[str, int]:
        first = self._first_pictures
        return (PICTURES, number) if number < first else (MORE_PICTURES, number - first)

    def look(self, attack: int) -> bytes:
        """The colours, graphics, script and effect of an attack."""
        return self.session.entries(LOOKS)[attack - 1]

    def script_of(self, attack: int) -> int | None:
        """The script that an attack shows. None if the program does all of it."""
        number = self.look(attack)[SCRIPT]
        return None if number == NOTHING or number >= self.scripts else number

    def animation(self, script: int) -> Animation:
        table, index = self._script_place(script)
        data = self.session.entries(table)[index]
        found = self._known.get(data)
        if found is None:
            found = self._known[data] = decode_script(data)
        return found

    def step_places(self, script: int) -> list[int]:
        """Which bytes of a script its steps begin with, to know them again in the preview."""
        table, index = self._script_place(script)
        return step_places(self.session.entries(table)[index])

    def exists(self, script: int) -> bool:
        table, index = self._script_place(script)
        return table == SCRIPTS or not self._is_blank(table, index)

    def _is_blank(self, table: str, index: int) -> bool:
        return self.session.entries(table)[index] == self.session.table(table).blank

    def picture(self, animation: Animation, number: int, *, over_party: bool = False) -> Blocks:
        """The blocks of a picture, as they are on the screen over a monster or the party."""
        table, index = self._picture_place(number)
        count = animation.width * animation.height
        blocks = decode_picture(self.session.entries(table)[index] or b"\xff", count)
        return self._turned(animation, blocks) if over_party else blocks

    def _turned(self, animation: Animation, blocks: Blocks) -> Blocks:
        """The game mirrors most animations over the party. Doing it twice changes nothing."""
        return mirrored(blocks, animation.width) if animation.mirrored else blocks

    # Sharing

    def users(self, script: int) -> list[int]:
        """The attacks that show a script."""
        looks = self.session.entries(LOOKS)
        return [i + 1 for i in range(len(looks)) if looks[i] != bytes(4) and
                looks[i][SCRIPT] == script]  # fmt: skip

    def _picture_users(self) -> dict[int, set[int]]:
        """The scripts that show each picture."""
        result: dict[int, set[int]] = defaultdict(set)
        for script in range(self.scripts):
            if self.exists(script):
                for number in self.animation(script).pictures():
                    result[number].add(script)
        return result

    # Changing

    def change(self, script: int, new: Animation, name: str, place: DataRef, merge=None) -> None:
        table, index = self._script_place(script)
        with self.session.step(name, place, merge):
            self._put(table, index, encode_script(new))

    def _put(self, table: str, index: int, data: bytes) -> None:
        """Change one script or picture. Some have the same data in the game."""
        self.session.separate(table, index)
        self.session.set_entry(table, index, data)

    def _free_script(self) -> int:
        """A script that nothing shows. The original ones come first."""
        for script in range(len(CASTING), self.scripts):
            if not self.users(script):
                table, index = self._script_place(script)
                new = self._is_blank(table, index)
                if new or table == SCRIPTS and not self._differs(table, index):
                    return script
        raise DataError("There are no more animations left to use")

    def own_copy(self, attack: int, place: DataRef) -> int:
        """Give an attack its own copy of its script. It still has the same pictures."""
        script = self.script_of(attack)
        if script is None:
            raise DataError("This animation is built into the game and cannot be copied")
        with self.session.step("Copy the animation", place):
            free = self._free_script()
            self.change(free, self.animation(script), "", place)
            look = bytearray(self.look(attack))
            look[SCRIPT] = free
            self.session.set_entry(LOOKS, attack - 1, bytes(look))
        return free

    def _free_pictures(self, group: int, own: int) -> list[int]:
        """Pictures of a group that no other script shows, the original ones first."""
        used = self._picture_users()
        numbers = range(group * GROUP, min((group + 1) * GROUP, self._pictures))
        return [number for number in numbers if not used[number] - {own}]

    def _store(self, number: int, blocks: Blocks) -> None:
        self._put(*self._picture_place(number), encode_picture(blocks))

    def _with_room(
        self, script: int, animation: Animation, needed: int, kept: Blocks = ()
    ) -> tuple[Animation, list[int]]:
        """The animation, and new pictures for it. All have to be in one group of 128.

        If its group is full, all of its pictures get copies in another one. Those to be kept
        are not free, even if nothing shows them.
        """
        shown = animation.pictures()
        taken = {*shown, *kept}
        free = [n for n in self._free_pictures(animation.group, script) if n not in taken]
        if len(free) >= needed:
            return animation, free
        for group in range(GROUPS):
            free = [n for n in self._free_pictures(group, script) if n not in taken]
            if group != animation.group and len(free) >= needed + len(shown):
                new = dict(zip(sorted(shown), free, strict=False))
                for old, number in new.items():
                    self._store(number, self.picture(animation, old))
                moved = replace(animation.with_pictures(new), group=group)
                return moved, free[len(shown) :]
        raise DataError("There are no more pictures left for animations")

    def draw(
        self, script: int, number: int, blocks: Blocks, name: str, place: DataRef,
        *, over_party: bool = False,
    ) -> None:  # fmt: skip
        """Change a picture of a script. Other scripts keep it as it was."""
        animation = self.animation(script)
        if over_party:
            blocks = self._turned(animation, blocks)
        if blocks == self.picture(animation, number):
            return
        with self.session.step(name, place):
            if self._picture_users()[number] - {script}:
                order = animation.pictures().index(number)
                animation, free = self._with_room(script, animation, 1)
                number = animation.pictures()[order]
                if self._picture_users()[number] - {script}:
                    animation = animation.with_pictures({number: free[0]})
                    number = free[0]
                self.change(script, animation, name, place)
            self._store(number, blocks)

    def add_picture(self, script: int, at: int, blocks: Blocks, place: DataRef) -> None:
        """Add a step at a place in a script, which shows a new picture."""
        with self.session.step("Add a picture", place):
            animation, free = self._with_room(script, self.animation(script), 1)
            self._store(free[0], blocks)
            steps = (*animation.steps[:at], Step(SHOW, free[0]), *animation.steps[at:])
            self.change(script, replace(animation, steps=steps), "", place)

    def resize(self, script: int, size: int, place: DataRef, merge=None) -> None:
        """Give all pictures of a script another size, around the same middle."""
        old = animation = self.animation(script)
        with self.session.step("Change the size", place, merge):
            if SIZES[size] != SIZES[old.size]:
                shown, used = old.pictures(), self._picture_users()
                blocks = [self.picture(old, number) for number in shown]
                shared = [number for number in shown if used[number] - {script}]
                if shared:
                    animation, free = self._with_room(script, old, len(shared))
                    if animation.pictures() == shown:
                        copies = dict(zip(shared, free, strict=False))
                        animation = animation.with_pictures(copies)
                animation = replace(animation, size=size)
                for number, one in zip(animation.pictures(), blocks, strict=True):
                    self._store(number, resized(one, SIZES[old.size], SIZES[size]))
            self.change(script, replace(animation, size=size), "", place)

    # Back to the original

    def is_changed(self, script: int) -> bool:
        """True if a script or any of its pictures is not as in the original game."""
        table, index = self._script_place(script)
        if table != SCRIPTS:
            return self.exists(script)
        if self._differs(table, index):
            return True
        return any(
            self._differs(*self._picture_place(number))
            for number in self.animation(script).pictures()
        )

    def _differs(self, table: str, index: int) -> bool:
        now, before = self.session.entries(table), self.session.original(table)
        return now is not before and now[index] != before[index]

    def restore(self, script: int, place: DataRef) -> None:
        """Put a script and its pictures back. A copy that the original does not have stays."""
        table, index = self._script_place(script)
        if table != SCRIPTS:
            return
        with self.session.step("Restore the original", place):
            before = self.session.original(SCRIPTS)[index]
            pictures = decode_script(before).pictures()
            for number in pictures:
                if self._differs(PICTURES, number):
                    self._give_away(number, script, pictures, place)
                    self._put_back(PICTURES, number)
            self._put_back(table, index)
            self._tidy()

    def clear(self, script: int, place: DataRef) -> None:
        """Forget a script that nothing shows any more, and the pictures that only it has."""
        with self.session.step("Restore the original", place):
            self._put_back(*self._script_place(script))
            self._tidy()

    def _put_back(self, table: str, index: int) -> None:
        if self._differs(table, index):
            self._put(table, index, self.session.original(table)[index])

    def _tidy(self) -> None:
        """Forget changed pictures that no script shows any more. They would only take room."""
        used = self._picture_users()
        for number in range(self._pictures):
            if not used[number]:
                self._put_back(*self._picture_place(number))
        self.session.join(SCRIPTS)
        self.session.join(PICTURES)

    def _give_away(self, number: int, script: int, kept: Blocks, place: DataRef) -> None:
        """Copy a picture for the other scripts that show it now, before it changes."""
        for other in sorted(self._picture_users()[number] - {script}):
            animation, free = self._with_room(other, self.animation(other), 1, kept)
            if number in animation.pictures():
                self._store(free[0], self.picture(animation, number))
                animation = animation.with_pictures({number: free[0]})
            self.change(other, animation, "", place)
