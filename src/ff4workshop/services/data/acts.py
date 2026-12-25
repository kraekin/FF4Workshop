"""The steps of a monster's script, in words and as values to change.

A step is one or two bytes. In a turn the game goes through the steps up to the end of the turn,
and does one of them: the first command, or the last spell if a spell is first. (ExecAI in ai.asm)
"""

import re
from collections.abc import Callable
from dataclasses import replace

from ff4workshop.codecs.script import ScriptCodec
from ff4workshop.services.data.catalog import Catalog
from ff4workshop.services.data.forms import (
    CHECK,
    CHOICE,
    FLAGS,
    NUMBER,
    Choices,
    Entry,
    SharedSets,
    bits,
    names_in,
)  # fmt: skip
from ff4workshop.services.names import Names
from ff4workshop.services.sound.tune import song_piece

Change = Callable[[bytes], None]
ATTACK, ACT, TARGET, NEXT_TURN, SAY, VALUE, VARIABLE, PICTURE, SONG, BEGIN, AND, DONE, LEAVE = (
    "attack", "command", "target", "wait", "dialog", "stat", "variable", "graphics", "song",
    "begin", "and", "done", "leave",
)  # fmt: skip
KINDS = (
    (ATTACK, "Use a spell or attack"),
    (ACT, "Fight or do something else"),
    (LEAVE, "Leave the battle"),
    (TARGET, "Choose the target"),
    (NEXT_TURN, "Wait for the next turn"),
    (SAY, "Say something"),
    (VALUE, "Change one of its values"),
    (VARIABLE, "Count with a variable"),
    (PICTURE, "Change the picture"),
    (SONG, "Play a song"),
    (BEGIN, "Several in one turn: the first"),
    (AND, "Several in one turn: the next"),
    (DONE, "Several in one turn: end"),
)
_NEW = {
    ATTACK: b"\x5e", ACT: b"\xc0", TARGET: b"\xf9\x22", NEXT_TURN: b"\xfe", SAY: b"\xf1\x00",
    VALUE: b"\xee\x10", VARIABLE: b"\xf4\x81", PICTURE: b"\xf0\x00", SONG: b"\xf3\x00",
    BEGIN: b"\xfd", AND: b"\xfb", DONE: b"\xfc", LEAVE: b"\x92",
}  # fmt: skip
_CHAIN = {0xFD: BEGIN, 0xFB: AND, 0xFC: DONE}
_RETREAT = 0x92
"""The attack that lets a monster leave. The party gets nothing for it. (DoMagicAttack)"""
_COMMAND = 0xC0
_COMMANDS = {
    0xC0: "Fight", 0xE1: "Do nothing", 0xC5: "Dark Wave", 0xC6: "Jump", 0xCE: "Kick",
}  # fmt: skip
_NOTHING = 0xE1
"""From here on, the game makes a monster do nothing. $E4 looks like running away. (ExecCmd)"""
_CHARACTERS = 21
_TARGETS = {
    0x22: "Anyone by chance", 0x23: "Anyone else by chance",
    0x28: "All characters", 0x1C: "All characters in front", 0x1D: "All characters in the back",
    0x26: "One character in front by chance", 0x27: "One character in the back by chance",
    0x16: "Itself", 0x24: "Any monster by chance", 0x25: "Another monster by chance",
    0x17: "All monsters", 0x18: "All other monsters",
    0x19: "The battle's first monster, all of them",
    0x1A: "The battle's second monster, all of them",
    0x1B: "The battle's third monster, all of them",
    0x1E: "A paralyzed monster", 0x1F: "A sleeping monster", 0x20: "A charmed monster",
    0x21: "A monster with little HP", 0x29: "All fallen monsters", 0x00: "Nobody",
}  # fmt: skip
_TYPE, _ATTACK, _DEFENSE, _MAGIC_DEFENSE, _SPEED, _STRONG, _MAGIC, _WEAK = range(0xE8, 0xF0)
_VALUES = (
    (_MAGIC, "Magic power"), (_ATTACK, "Attack"), (_DEFENSE, "Defense"),
    (_MAGIC_DEFENSE, "Magic defense"), (_SPEED, "Speed"), (_WEAK, "Weak to"),
    (_STRONG, "Strong against"), (_TYPE, "Kind of monster"),
)  # fmt: skip
_START = {_ATTACK: 0, _DEFENSE: 0, _MAGIC_DEFENSE: 0, _SPEED: 5}
_FASTEST = 0x80
_MORE = 0x80
_SLOW_SAY, _SAY = 0xF1, 0xF2
_ADD, _SUBTRACT, _SET = 0x00, 0x40, 0x80
_OPERATIONS = ((_SET, "Set to"), (_ADD, "Add"), (_SUBTRACT, "Subtract"))
_SAID = 60
MOST_VARIABLE = 63


class Acts:
    def __init__(self, catalog: Catalog, stats: Callable[[], SharedSets]) -> None:
        self._catalog = catalog
        self._session = catalog.session
        self._codec = ScriptCodec(self._session.schema, "monsterAction")
        self._names = Names(self._session)
        self._stats = stats
        """The sets of numbers for attack and defense, which scripts and monsters share."""
        tables = self._session.schema.tables
        self._elements = bits(names_in(tables["element"].labels, 7))
        self._types = bits(names_in(tables["creatureType"].labels, 8))

    # Reading

    def split(self, steps: bytes) -> list[bytes]:
        return [command.data for command in self._codec.decode(steps)]

    def kind(self, step: bytes) -> str:
        if step[0] == _RETREAT:
            return LEAVE
        return _CHAIN.get(step[0]) or self._codec.command_at(step, 0).key

    @staticmethod
    def new(kind: str) -> bytes:
        return _NEW[kind]

    def note(self, steps: list[bytes]) -> str:
        """What is probably not meant like this."""
        attacks, together = 0, False
        for step in steps:
            kind = self.kind(step)
            if kind == NEXT_TURN:
                attacks, together = 0, False
            elif kind in (BEGIN, AND, DONE):
                together = kind != DONE
            elif kind in (ATTACK, ACT, LEAVE) and not together:
                attacks += 1
                if attacks > 1:
                    return (
                        'The monster does only one attack in a turn. Put "Wait for the next '
                        'turn" between two of them.'
                    )
        return ""

    def pictures(self, steps: bytes) -> set[int]:
        """The pictures of bosses that steps let a monster change into."""
        return {step[1] & 0x3F for step in self.split(steps) if self.kind(step) == PICTURE}

    def says(self, line: int) -> str:
        text = re.sub(
            r"\{char(\d+)\}",
            lambda found: self._catalog.labels.of("characterNames", int(found[1])),
            self._names.get("battleDialog", line),
        )
        text = " ".join(text.split())
        return text if len(text) <= _SAID else f"{text[:_SAID].rstrip()}..."

    def describe(self, step: bytes) -> str:
        """One line for the list of steps."""
        kind, value = self.kind(step), step[-1]
        if kind == ATTACK:
            return dict(self._catalog.monster_attacks()).get(value, f"Attack {value}")
        if kind == ACT:
            return _command_name(self._catalog, value)
        if kind == TARGET:
            return f"Target: {self._target(value)}"
        if kind == SAY:
            return f"Say: {self.says(value)}"
        if kind == SONG:
            return f"Play {self._catalog.labels.song(value)}"
        if kind == PICTURE:
            return f"Change the picture of monster {(value >> 6) + 1}"
        if kind == VARIABLE:
            what = {_ADD: "add", _SUBTRACT: "subtract"}.get(value & 0xC0, "set to")
            return f"Variable {step[0] - 0xF3}: {what} {value & MOST_VARIABLE}"
        if kind == VALUE:
            return self._describe_value(step)
        return {
            NEXT_TURN: "Next turn", BEGIN: "In one turn, first", AND: "then",
            DONE: "end of the turn", LEAVE: "Leave the battle",
        }[kind]  # fmt: skip

    def _describe_value(self, step: bytes) -> str:
        what, value = step
        name = dict(_VALUES)[what]
        if what in (_ATTACK, _DEFENSE, _MAGIC_DEFENSE):
            times, _, base = self._stats().value(value)
            return f"{name} becomes {base}, {times} times"
        if what == _SPEED:
            return "Becomes as fast as possible" if value & _FASTEST else \
                f"Becomes slower by {value * 10}%"  # fmt: skip
        if what == _MAGIC:
            return f"{name} becomes {value}"
        names = self._types if what == _TYPE else self._elements
        chosen = ", ".join(text for bit, text in names if value & bit) or "nothing"
        return f"{name} becomes {chosen}"

    def _target(self, target: int) -> str:
        if 1 <= target <= _CHARACTERS:
            return self._catalog.member(target - 1)
        return _TARGETS.get(target, f"Target {target}")

    # Changing

    def entries(self, step: bytes, change: Change) -> list[Entry]:
        """The values of a step. Change gets the new step."""
        kind, value = self.kind(step), step[-1]

        def put(new: int) -> None:
            change(step[:-1] + bytes((new,)))

        if kind == ATTACK:
            return [choice("Attack", value, put, self._catalog.monster_attacks())]
        if kind == ACT:
            commands = _COMMANDS if value in _COMMANDS else \
                _COMMANDS | {value: _command_name(self._catalog, value)}  # fmt: skip
            return [choice("What", value, put, tuple(commands.items()))]
        if kind == TARGET:
            people = tuple((i, self._target(i)) for i in range(1, _CHARACTERS + 1))
            tip = "For the attack or command after it. Otherwise the game chooses"
            return [choice("Target", value, put, (*_TARGETS.items(), *people), tip)]
        if kind == SAY:
            lines = range(len(self._session.entries("battleDialog")))
            return [
                choice("Text", value, put, tuple((i, self.says(i)) for i in lines),
                        "Change the words in the window for texts"),
                Entry("Show it longer", CHECK, lambda: int(step[0] == _SLOW_SAY),
                      lambda on: change(bytes((_SLOW_SAY if on else _SAY, value))),
                      tip="Otherwise as long as the player has chosen"),
            ]  # fmt: skip
        if kind == SONG:
            labels = self._catalog.labels
            songs = tuple((i, labels.song(i)) for i in range(labels.song_count))
            song = choice("Song", value, put, songs)
            return [replace(song, listen=lambda number: song_piece(self._session, number))]
        if kind == PICTURE:
            return self._picture(value, put)
        if kind == VARIABLE:
            return self._variable(step, change)
        if kind == VALUE:
            return self._value(step, change)
        return []

    def _picture(self, value: int, put: Callable[[int], None]) -> list[Entry]:
        count = len(self._session.entries("monsterBossProperties"))
        labels = self._catalog.labels
        pictures = tuple((i, labels.of("monsterBossProperties", i)) for i in range(count))
        who = tuple((i, f"Monster {i + 1} of the battle") for i in range(3))
        if value >> 6 > 2:
            who = (*who, (3, "Monster 4"))
        return [
            choice("Whose", value >> 6, lambda new: put(new << 6 | value & 0x3F), who),
            choice("Picture", value & 0x3F, lambda new: put(value & 0xC0 | new), pictures),
        ]

    @staticmethod
    def _variable(step: bytes, change: Change) -> list[Entry]:
        first, value = step
        operation = _SET if value & _SET else value & 0xC0

        def put(which: int = first, what: int = operation, amount: int = value & 0x3F) -> None:
            change(bytes((which, what | amount)))

        return [
            choice("Variable", first, lambda new: put(which=new),
                    tuple((0xF4 + i, f"Variable {i + 1}") for i in range(4)),
                    "All monsters of a battle have the same four. They begin at 0"),
            choice("Do", operation, lambda new: put(what=new), _OPERATIONS),
            Entry("Amount", NUMBER, lambda: value & 0x3F, lambda new: put(amount=new),
                  most=MOST_VARIABLE),
        ]  # fmt: skip

    def _value(self, step: bytes, change: Change) -> list[Entry]:
        what, value = step

        def put(new: int) -> None:
            change(bytes((what, new)))

        which = choice("Value", what, lambda new: change(bytes((new, _START.get(new, 0x10)))),
                        _VALUES)  # fmt: skip
        if what in (_ATTACK, _DEFENSE, _MAGIC_DEFENSE):
            return [which, *self._stat(what, value, put)]
        if what == _SPEED:
            fast = bool(value & _FASTEST)
            slower = Entry("Slower by", NUMBER, lambda: 0 if fast else value, put, most=127,
                           suffix=" x 10%")  # fmt: skip
            fastest = Entry("As fast as possible", CHECK, lambda: int(fast),
                            lambda on: put(_FASTEST if on else 5))  # fmt: skip
            return [which, *([] if fast else [slower]), fastest]
        if what == _MAGIC:
            return [which, Entry("Becomes", NUMBER, lambda: value, put, most=254)]
        if what == _TYPE:
            return [which, Entry("Becomes", FLAGS, lambda: value, put, self._types)]
        more = "Very weak to them" if what == _WEAK else "Not hurt by them"
        return [
            which,
            Entry("Becomes", FLAGS, lambda: value & ~_MORE,
                  lambda new: put(new | value & _MORE), self._elements),
            Entry(more, CHECK, lambda: int(bool(value & _MORE)),
                  lambda on: put(value & ~_MORE | (_MORE if on else 0))),
        ]  # fmt: skip

    def _stat(self, what: int, number: int, put: Callable[[int], None]) -> list[Entry]:
        names = ("Hits", "Hit chance", "Becomes") if what == _ATTACK else \
            ("Tries to evade", "Evades", "Becomes")  # fmt: skip
        record = self._stats().value(number)

        def set_byte(place: int, new: int) -> None:
            wanted = record[:place] + bytes((new,)) + record[place + 1 :]
            with self._session.step("Change script"):
                put(self._stats().choose(None, wanted))

        return [
            Entry(names[place], NUMBER, lambda p=place: record[p],
                  lambda new, p=place: set_byte(p, new), suffix="%" if place == 1 else "")
            for place in (2, 0, 1)
        ]  # fmt: skip


def choice(name: str, value: int, put: Callable[[int], None], choices: Choices, tip="") -> Entry:
    if value not in dict(choices):
        choices = (*choices, (value, f"{name} {value}"))
    return Entry(name, CHOICE, lambda: value, put, choices, tip=tip)


def _command_name(catalog: Catalog, value: int) -> str:
    if value > _NOTHING:
        return f"Do nothing (unused command {value - _COMMAND})"
    return _COMMANDS.get(value) or catalog.command(value - _COMMAND)
