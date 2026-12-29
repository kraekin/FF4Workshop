"""Values of the original cutscenes that have no timeline."""

import pytest

from ff4workshop.errors import DataError
from ff4workshop.project.session import Session
from ff4workshop.schema.tables import load_schema
from ff4workshop.services.cutscenes.setting_list import _HIDE_STARS, SETTINGS, values_of
from ff4workshop.services.cutscenes.settings import TABLE
from ff4workshop.services.export import build_rom

STARS = next(one for one in SETTINGS if one.key == "telescope_stars")


def other_values(setting) -> list[int]:
    """Some values that are not the original one, with the least and the most."""
    values = [value for value, _ in setting.choices]
    if setting.shape == "place":
        values = [setting.value ^ 0x0305]
    elif not values:
        between = (setting.least + 4, setting.most // 8 * 4) if setting.most > 8 else ()
        values = [setting.least, setting.most, *between]
    return [value for value in dict.fromkeys(values) if value != setting.value]


@pytest.fixture
def session(rom) -> Session:
    return Session.new(rom, "Test")


def test_numbers_are_for_ever():
    assert [setting.number for setting in SETTINGS] == list(range(len(SETTINGS)))
    assert len({setting.key for setting in SETTINGS}) == len(SETTINGS)
    assert len(SETTINGS) <= load_schema().tables[TABLE].count


def test_places_do_not_overlap():
    """The two settings for stars need the same routine, and always write the same there."""
    taken: dict[int, str] = {}
    routines = {(place, data) for place, data in STARS.writes(20) if place == _HIDE_STARS}
    assert len(routines) == 1
    for setting in SETTINGS:
        for value in (setting.value, *other_values(setting)):
            for place, data in setting.writes(value):
                shared = place == _HIDE_STARS and value != setting.value
                assert not shared or (place, data) in routines
                for at in range(place, place + len(data)):
                    if place == _HIDE_STARS:
                        assert taken.setdefault(at, "stars") == "stars"
                        continue
                    assert taken.setdefault(at, setting.key) == setting.key


def test_original_values_are_in_the_rom(rom):
    for setting in SETTINGS:
        for place, data in setting.writes(setting.value):
            assert rom.data[place : place + len(data)] == data, setting.key


def test_every_value_is_written_alone(session):
    """Nothing else changes, and every value of the same setting takes the same room."""
    values, clean = values_of(session), bytes(session.rom.data)
    for setting in SETTINGS:
        for value in other_values(setting):
            values[setting.key] = value
            assert values[setting.key] == value and values.is_changed(setting.key)
            built = bytearray(clean)
            for place, before, after, _ in values.changes():
                assert len(before) == len(after) and built[place : place + len(after)] == before
                built[place : place + len(after)] = after
            for place, data in setting.writes(value):
                assert built[place : place + len(data)] == data
        values[setting.key] = setting.value
        assert not values.is_changed(setting.key)
    assert not values.changes() and not session.changed_tables()


@pytest.mark.parametrize("expanded", (False, True))
def test_all_at_once(session, expanded):
    if expanded:
        session.set_expanded(True)
    values = values_of(session)
    for setting in SETTINGS:
        values[setting.key] = other_values(setting)[-1]
    built = build_rom(session)
    for setting in SETTINGS:
        for place, data in setting.writes(values[setting.key]):
            assert built[place : place + len(data)] == data, setting.key


def test_wrong_values(session):
    values = values_of(session)
    for key, wrong in (("space_in", 2), ("earth_start", 3), ("sun_x", 241), ("tent_x", -1)):
        with pytest.raises(DataError):
            values[key] = wrong
    session.set_entry(TABLE, 23, b"\x02\0\0\0")
    with pytest.raises(DataError):
        build_rom(session)


def test_project_keeps_them(rom, tmp_path):
    session = Session.new(rom, "Test")
    values_of(session)["castle_place"] = 0x10203
    session.save(tmp_path / "a.ff4proj")
    again = Session.open(tmp_path / "a.ff4proj")
    assert values_of(again)["castle_place"] == 0x10203
