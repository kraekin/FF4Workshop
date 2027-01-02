"""Stamps and rooms that come with the program.

The list only says where on the original maps they are. The tiles are read from the ROM.
"""

import json
from importlib import resources

from ff4workshop.services.maps import Maps
from ff4workshop.services.painting import LAYER1, LAYER2, Pattern, copy
from ff4workshop.services.stamps import Stamp


class ReadyMade:
    def __init__(self, original: Maps) -> None:
        self._maps = original
        text = resources.files("ff4workshop.data").joinpath("ready_made.json").read_text("utf-8")
        self._data = json.loads(text)
        self._read: dict[tuple[str, int], list[Stamp]] = {}

    def stamps(self, *keys: int) -> list[Stamp]:
        """Those for tilesets. See stamp_keys in own_graphics.py."""
        return [stamp for key in keys for stamp in self._of("stamps", key, self._stamp)]

    def rooms(self, *keys: int) -> list[Stamp]:
        return [room for key in keys for room in self._of("rooms", key, _room)]

    def _of(self, kind: str, key: int, read) -> list[Stamp]:
        if (kind, key) not in self._read:
            items = self._data[kind].get(str(key), [])
            self._read[kind, key] = [read(key, item) for item in items]
        return self._read[kind, key]

    def _stamp(self, key: int, item: dict) -> Stamp:
        game_map = self._maps.get(item["map"])
        layers = {LAYER1: game_map.layer1}
        if game_map.layer2 and len(set(game_map.layer2)) > 1:
            # Otherwise layer 2 is only a background.
            layers[LAYER2] = game_map.layer2
        pattern = copy(layers, tuple(item["area"]), LAYER1, True, game_map.grid)
        return Stamp(item["name"], key, pattern, ready=True)


def _room(key: int, item: dict) -> Stamp:
    rows = [bytes.fromhex(row) for row in item["tiles"]]
    tiles = b"".join(rows)
    if behind := item.get("behind"):
        # Water in caves is a hole in layer 1. What moves is on layer 2.
        layers = (LAYER1, tiles), (LAYER2, bytes.fromhex(behind) * len(tiles))
    else:
        layers = ((LAYER1, tiles), (LAYER2, tiles)) if item["both"] else ((None, tiles),)
    pattern = Pattern(len(rows[0]), len(rows), layers)
    return Stamp(item["name"], key, pattern, tuple(item["border"]), ready=True)
