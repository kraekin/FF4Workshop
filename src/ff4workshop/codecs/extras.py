"""The commands that the patch extras.asm adds to events.

The original has no command $FC. In these, a second byte says which one it is. No value may be
$FF, because the game looks for that byte to find the end of an event after a question.
"""

EXTRA = 0xFC
IF, OTHERWISE, END_IF, STOP, RUN, COUNT, CAMERA, CAMERA_BACK, LOOK, MARK, WEATHER, CHANGE, SHOW = (
    range(1, 14)
)
COMMANDS: dict[int, tuple[str, int]] = {
    IF: ("if", 7),
    OTHERWISE: ("otherwise", 4),
    END_IF: ("endIf", 2),
    STOP: ("stop", 2),
    RUN: ("runEvent", 4),
    COUNT: ("counter", 5),
    CAMERA: ("camera", 5),
    CAMERA_BACK: ("cameraBack", 3),
    LOOK: ("look", 5),
    MARK: ("mark", 5),
    WEATHER: ("weather", 3),
    CHANGE: ("change", 3),
    SHOW: ("showCounter", 3),
}
"""The name of each one, and its length with the first two bytes."""
KEYS = frozenset(key for key, _ in COMMANDS.values())
