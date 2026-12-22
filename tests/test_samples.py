"""The ready-made edits of the test sheets, started in the simulator."""

import json
from importlib import resources

import pytest
from test_testing import boot, where

from ff4workshop.project.session import Session
from ff4workshop.services.checks import Checks
from ff4workshop.services.events import Events
from ff4workshop.services.maps import Maps
from ff4workshop.services.sample_edits import sample
from ff4workshop.services.test_sheet import build, load_sheets
from ff4workshop.services.testing import Testing

TILE_PROPERTIES, MAP_PROPERTIES, LAYOUT = 0x0EDB, 0x0FDB, 0x15C71
_TEXT = resources.files("ff4workshop.data").joinpath("test_sheets.json").read_text("utf-8")
SAMPLES = [
    check["id"]
    for sheet in json.loads(_TEXT)["sheets"]
    for check in sheet["checks"]
    if "edit" in check["start"] and "tile" in check["start"]
]


@pytest.fixture(scope="module")
def testing(rom) -> Testing:
    maps = Maps(Session.new(rom, "Test"))
    return Testing(maps, Events(maps))


@pytest.mark.parametrize("name", SAMPLES)
def test_the_game_loads_what_the_editor_shows(testing, rom, name):
    check = next(c for sheet in load_sheets(testing) for c in sheet.checks if c.id == name)
    maps = sample(testing.session, check.start["edit"])
    assert not testing.session.is_dirty
    assert Checks(maps, testing._maps).all() == []
    number, x, y = check.start["tile"]
    game_map = maps.get(number)
    assert maps.tile_flags(game_map.graphics)[game_map.layer1[y * 32 + x]].walkable
    cpu = boot(build(testing, check))
    ram = bytes(cpu.ram)
    assert where(cpu) == (number, x, y)
    rows = range(LAYOUT, LAYOUT + 32 * 256, 256)
    assert b"".join(ram[row : row + 32] for row in rows) == game_map.layer1
    assert ram[MAP_PROPERTIES : MAP_PROPERTIES + 13] == game_map.properties
    properties = maps.session.entries("mapTileProperties")[game_map.graphics]
    assert ram[TILE_PROPERTIES : TILE_PROPERTIES + 256] == properties
