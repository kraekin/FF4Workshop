"""Changes to the game's code. The .asm files are the source, the .json files the result."""

import json
from dataclasses import dataclass
from functools import cache
from importlib import resources


@dataclass(frozen=True)
class Change:
    offset: int
    before: bytes
    """What must be there. The patch is refused if it is not."""
    after: bytes


@cache
def load_patch(name: str) -> tuple[Change, ...]:
    text = resources.files(__package__).joinpath(f"{name}.json").read_text(encoding="utf-8")
    return tuple(
        Change(int(item["offset"], 16), bytes.fromhex(item["before"]), bytes.fromhex(item["after"]))
        for item in json.loads(text)["changes"]
    )
