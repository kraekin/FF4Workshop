"""Game text.

Text uses readable names for special codes: {sword} is an icon, {wait:20} has a number, and
{x0B} is a byte with no known meaning. Common letter pairs are stored as one byte. The game
stores the same text in more than one way, so encoding picks the shortest.
"""

import re

from ff4workshop.errors import DataError
from ff4workshop.schema.tables import Schema

_TOKEN = re.compile(r"\{x([0-9A-Fa-f]{2})\}|\{(\w+):(\d+)\}|\{(\w+)\}")
_PAD = 0xFF


class TextCodec:
    def __init__(self, schema: Schema, encoding: str) -> None:
        self.encoding = encoding
        self.fixed = encoding == "fixedLength"
        names = schema.text[encoding]
        codes = {int(k, 16): v for name in names for k, v in schema.characters[name].items()}
        self._decode = codes
        self._plain: dict[str, bytes] = {}
        self._named: dict[str, bytes] = {}
        for code, text in sorted(codes.items(), reverse=True):
            raw = code.to_bytes(2 if code > 0xFF else 1, "big")
            (self._named if text.startswith("{") else self._plain)[text] = raw
        self._longest = max(len(text) for text in self._plain)
        self.terminated = "{end}" in self._named

    def length(self, data: bytes) -> int:
        """Return the length of the first string in data, including its terminator."""
        return self._read(data)[1]

    def ends(self, raw: bytes) -> bool:
        """Whether encoded text ends exactly with its last byte, whatever comes after it."""
        return self._read(raw + b"\1")[1] == len(raw)

    def is_letter(self, code: str) -> bool:
        """Whether a byte such as {x0B} neither ends a text nor needs a number."""
        value = int(code[2:4], 16)
        text = self._decode.get(value, "")
        pairs = any(pair >> 8 == value for pair in self._decode)
        return text != "{end}" and not text.endswith(":}") and not (value and pairs)

    def decode(self, data: bytes) -> str:
        text = self._read(data)[0]
        return text.rstrip(" ") if self.fixed else text

    def _read(self, data: bytes) -> tuple[str, int]:
        result = []
        i = 0
        while i < len(data):
            pair = data[i] << 8 | data[i + 1] if i + 1 < len(data) else 0
            if pair > 0xFF and pair in self._decode:
                result.append(self._decode[pair])
                i += 2
                continue
            value = data[i]
            text = self._decode.get(value)
            i += 1
            if text is None:
                result.append(f"{{x{value:02X}}}")
            elif text == "{end}":
                break
            elif text.endswith(":}") and i < len(data):
                result.append(f"{text[:-1]}{data[i]}}}")
                i += 1
            elif text.endswith(":}"):
                result.append(f"{{x{value:02X}}}")
            else:
                result.append(text)
        return "".join(result), i

    def encode(self, text: str, size: int | None = None) -> bytes:
        """Encode text. With a size, pad it to that many bytes and refuse if too long."""
        result = bytearray()
        position = 0
        for match in _TOKEN.finditer(text):
            result += self._letters(text[position : match.start()])
            result += self._code(match)
            position = match.end()
        result += self._letters(text[position:])
        if self.terminated:
            result += self._named["{end}"]
        if size is not None:
            if len(result) > size:
                raise DataError(f'"{text}" is {len(result) - size} characters too long')
            result += bytes([_PAD]) * (size - len(result))
        return bytes(result)

    def split_pair(self, data: bytes, at: int) -> bytes:
        """Store the letter pair at a place as two single letters."""
        letters = b"".join(self._plain[letter] for letter in self._decode[data[at]])
        return data[:at] + letters + data[at + 1 :]

    def knows(self, name: str) -> bool:
        """Whether there is a code with this name, such as {sword}."""
        return name in self._named

    def is_pair(self, value: int) -> bool:
        text = self._decode.get(value, "")
        return len(text) == 2 and not text.startswith("{")

    def letters_of(self, value: int) -> bytes:
        """The one or two tiles a letter code puts in a window."""
        if self.is_pair(value):
            return b"".join(self._plain[letter] for letter in self._decode[value])
        return bytes((value,))

    def _code(self, match: re.Match[str]) -> bytes:
        byte, parameter_name, parameter, name = match.groups()
        if byte:
            return bytes([int(byte, 16)])
        if name:
            code = self._named.get(match.group())
            if code is None or name == "end":
                raise DataError(f"{match.group()} is not a known text code")
            return code
        code = self._named.get(f"{{{parameter_name}:}}")
        if code is None:
            raise DataError(f"{match.group()} is not a known text code")
        if int(parameter) > 0xFF:
            raise DataError(f"{match.group()}: the number must be 255 or less")
        return code + bytes([int(parameter)])

    def _letters(self, text: str) -> bytes:
        """Find the shortest encoding, working backwards from the end."""
        best: list[bytes] = [b""] * (len(text) + 1)
        for start in range(len(text) - 1, -1, -1):
            choices = []
            for size in range(1, min(self._longest, len(text) - start) + 1):
                code = self._plain.get(text[start : start + size])
                if code is not None:
                    choices.append(code + best[start + size])
            if not choices:
                raise DataError(f'The game has no character for "{text[start]}"')
            # Among equally short encodings, prefer pairs early, as the original does.
            best[start] = min(reversed(choices), key=len)
        return best[0]
