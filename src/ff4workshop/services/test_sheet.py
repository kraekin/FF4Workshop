"""Test sheets: what to look at in the game after each milestone."""

import json
from dataclasses import dataclass
from importlib import resources

from ff4workshop.model.texts import TextRef
from ff4workshop.services.export import build_rom
from ff4workshop.services.sample_edits import sample
from ff4workshop.services.saves import SavedGame
from ff4workshop.services.story import StoryPoint
from ff4workshop.services.testing import Options, Testing
from ff4workshop.services.world_rules import Vehicle

STORY_SHEET = "Story points"


@dataclass(frozen=True)
class Check:
    id: str
    """Never changes, so that results stay with their check."""
    name: str
    expect: str
    start: dict
    """What to start: a new game, tile, script, cutscene, battle or story point, with
    ready-made edits or not. "error" causes an error in the editor instead."""

    @property
    def map(self) -> int | None:
        place = self.start.get("tile") or self.start.get("script")
        if place is None and "text" in self.start:
            table, number, *_ = self.start["text"]
            return number if table == "mapDialog" else None
        return place[0] if place else None


@dataclass(frozen=True)
class Sheet:
    name: str
    checks: tuple[Check, ...]


def story_check_id(point: StoryPoint) -> str:
    return f"story/{point.name}"


def load_sheets(testing: Testing) -> list[Sheet]:
    text = resources.files("ff4workshop.data").joinpath("test_sheets.json").read_text("utf-8")
    sheets = [
        Sheet(
            sheet["name"],
            tuple(Check(c["id"], c["name"], c["expect"], c["start"]) for c in sheet["checks"]),
        )
        for sheet in json.loads(text)["sheets"]
    ]
    return [*sheets, _story_sheet(testing)]


def _story_sheet(testing: Testing) -> Sheet:
    checks = []
    for point in testing.story.points:
        rows = dict(testing.summary(point))
        expect = (
            f"You start in {rows['Starts in']}, close to the next event: {rows['Next']}. "
            f"The right characters are in the party:\n{rows['Party']}"
        )
        checks.append(Check(story_check_id(point), point.name, expect, {"story": point.name}))
    return Sheet(STORY_SHEET, tuple(checks))


def build(testing: Testing, check: Check, point: StoryPoint | SavedGame | None = None) -> bytes:
    """Make the test ROM for a check."""
    start = check.start
    if "edit" in start:
        testing = testing.with_maps(sample(testing.session, start["edit"]))
    if start.get("new_game"):
        return build_rom(testing.session)
    name = start.get("point") or start.get("story")
    if name:
        point = next(p for p in testing.story.points if p.name == name)
    options = Options(
        point or testing.story.points[0],
        random_battles=start.get("random_battles", False),
        strong_party=start.get("strong_party", False),
    )
    if "tile" in start:
        vehicle = Vehicle[start.get("vehicle", "foot").upper()]
        return testing.on_tile(options, *start["tile"], vehicle)
    if "script" in start:
        number, event = start["script"]
        script, clause = testing.story.find(number, int(event, 16))
        return testing.script(options, number, script, clause, run=start.get("run", False))
    if "text" in start:
        return testing.text(options, TextRef(*start["text"]), start.get("on_map", 0))
    if "cutscene" in start:
        return testing.cutscene(options, start["cutscene"], start.get("on_map"))
    if "battle" in start:
        return testing.battle(options, start["battle"], start.get("on_map"))
    return testing.story_point(options)
