"""Makes small MIDI files for the tests."""


def number(value: int) -> bytes:
    parts = [value & 0x7F]
    while value := value >> 7:
        parts.append(value & 0x7F | 0x80)
    return bytes(reversed(parts))


def track(events: list[tuple[int, bytes]], name: str = "") -> bytes:
    """Events are a time in ticks from the start, and the bytes of the event."""
    body, now = b"", 0
    if name:
        body += b"\0\xff\x03" + number(len(name)) + name.encode()
    for at, data in sorted(events, key=lambda event: event[0]):
        body += number(at - now) + data
        now = at
    body += b"\0\xff\x2f\0"
    return b"MTrk" + len(body).to_bytes(4, "big") + body


def midi_file(*tracks: bytes, division: int = 480, kind: int = 1) -> bytes:
    head = b"".join(v.to_bytes(2, "big") for v in (kind, len(tracks), division))
    return b"MThd" + len(head).to_bytes(4, "big") + head + b"".join(tracks)


def note(at: int, length: int, key: int, channel: int = 0, speed: int = 100) -> list:
    return [
        (at, bytes((0x90 | channel, key, speed))),
        (at + length, bytes((0x80 | channel, key, 0))),
    ]


def tempo(at: int, beats: float) -> tuple[int, bytes]:
    return at, b"\xff\x51\x03" + round(60_000_000 / beats).to_bytes(3, "big")
