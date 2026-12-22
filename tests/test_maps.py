"""Map loading and rendering, checked against the ROM."""

import pytest

from ff4workshop.model.maps import Chest, Door, EventTrigger, Npc
from ff4workshop.services.details import describe, describe_map
from ff4workshop.services.events import Events
from ff4workshop.services.maps import Maps
from ff4workshop.services.scene import SIZE, Scene


@pytest.fixture
def maps(session) -> Maps:
    return Maps(session)


def test_every_map_draws_and_animates(maps):
    drawn = 0
    for number in range(maps.count):
        game_map = maps.get(number)
        scene = Scene(maps, game_map)
        for time in (0, 9, 70):
            scene.advance(time)
        assert all(len(picture) == SIZE * SIZE for picture in scene.pictures)
        assert max(map(max, scene.pictures)) < len(scene.colours)
        assert (game_map.layer1 is not None) == maps.is_used(number)
        drawn += maps.is_used(number)
    assert maps.count == 383
    assert drawn == 383 - 22


def test_every_object_and_script_can_be_described(maps):
    events = Events(maps)
    counts = dict.fromkeys((Npc, Door, Chest, EventTrigger), 0)
    clauses = 0
    for number in range(maps.count):
        game_map = maps.get(number)
        assert describe_map(maps, game_map).rows
        for item in game_map.objects:
            counts[type(item)] += 1
            assert describe(maps, item).title
        for script in events.on_map(game_map):
            for clause in script.clauses:
                clauses += 1
                assert events.steps(clause.event, game_map, script.dialogue) is not None
    assert counts == {Npc: 1595, Door: 452, Chest: 403, EventTrigger: 124}
    assert clauses == 1657


def test_animated_water_changes_and_repeats(maps):
    scene = Scene(maps, maps.get(0))
    first = [bytes(picture) for picture in scene.pictures]
    assert scene.advance(8)
    assert [bytes(picture) for picture in scene.pictures] != first
    scene.advance(32)
    assert [bytes(picture) for picture in scene.pictures] == first


def test_known_objects_in_baron(maps):
    town = maps.get(0)
    chests = [item for item in town.objects if isinstance(item, Chest)]
    assert [maps.labels.item(item.item) for item in chests].count("Tent") == 2
    door = next(
        item for item in town.objects if isinstance(item, Door) and (item.x, item.y) == (6, 11)
    )
    details = describe(maps, door)
    assert details.target == (door.to_map, 10, 8)
    assert "Cid" in details.title
