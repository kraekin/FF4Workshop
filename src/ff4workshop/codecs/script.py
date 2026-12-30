"""Splitting scripts into commands. What the commands mean is in the schema."""

from dataclasses import dataclass

from ff4workshop.codecs.extras import COMMANDS, EXTRA
from ff4workshop.errors import DataError
from ff4workshop.schema.tables import Schema


@dataclass(frozen=True)
class Command:
    key: str
    data: bytes


class ScriptCodec:
    def __init__(self, schema: Schema, encoding: str) -> None:
        self.encoding = encoding
        self._commands: dict[int, tuple[str, int]] = {}
        self._default: tuple[str, int] | None = None
        for key, command in schema.scripts[encoding]["commands"].items():
            entry = (key, command["length"])
            for opcode in command["opcodes"]:
                if opcode == "default":
                    self._default = entry
                    continue
                first, _, last = opcode.partition("-")
                for value in range(int(first, 0), int(last or first, 0) + 1):
                    self._commands[value] = entry

    def decode(self, data: bytes) -> list[Command]:
        result = []
        i = 0
        while i < len(data):
            result.append(self.command_at(data, i))
            i += len(result[-1].data)
        return result

    def command_at(self, data: bytes, i: int) -> Command:
        if i >= len(data):
            raise DataError(f"The {self.encoding} script ends inside a command")
        entry = self._commands.get(data[i], self._default)
        if data[i] == EXTRA and self.encoding == "event" and i + 1 < len(data):
            entry = COMMANDS.get(data[i + 1], entry)
        if entry is None:
            raise DataError(f"Unknown {self.encoding} command ${data[i]:02X}")
        key, length = entry
        if i + length > len(data):
            raise DataError(f"The {self.encoding} script ends inside a command")
        return Command(key, data[i : i + length])

    @staticmethod
    def encode(commands: list[Command]) -> bytes:
        return b"".join(command.data for command in commands)
