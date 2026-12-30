"""What each kind of step is called, and what can be set about it.

The window builds its forms from this, so nobody has to know a command number.
"""

from collections.abc import Callable
from dataclasses import dataclass

from ff4workshop.codecs.extras import (
    CAMERA,
    CAMERA_BACK,
    CHANGE,
    COUNT,
    END_IF,
    EXTRA,
    LOOK,
    MARK,
    OTHERWISE,
    RUN,
    SHOW,
    STOP,
    WEATHER,
)
from ff4workshop.codecs.script import Command
from ff4workshop.model.scripts import SONGS, SOUNDS
from ff4workshop.services import extra_fields as extra
from ff4workshop.services import step_fields as fields
from ff4workshop.services.extra_text import ADD, SWITCH, THE_PARTY
from ff4workshop.services.sound.tune import song_piece, sound_piece
from ff4workshop.services.step_fields import Amount, Context, Field, Marks, Pick
from ff4workshop.services.step_text import FIRST_WORLD, PARTY


@dataclass(frozen=True)
class Kind:
    id: str
    name: str
    group: str
    start: Callable[[Context], bytes]
    """The bytes of a new one."""
    fields: tuple[Field, ...] = ()
    note: str = ""
    repeats: bool = False
    """Whether it can run several times in a row."""
    below: tuple[bytes, ...] = ()
    """Steps that a new one brings along."""

    def fields_for(self, data: bytes) -> tuple[Field, ...]:
        if self.id == "map":
            return fields.WORLD_FIELDS if data[1] >= FIRST_WORLD else fields.ROOM_FIELDS
        return extra.if_fields(data) if self.id == "if" else self.fields


def _new(*data: int) -> Callable[[Context], bytes]:
    return lambda context: bytes(data)


def _say_fields() -> tuple[Field, ...]:
    return (
        Pick("From", fields.text_source, fields.put_source,
             "Every map has its own lines. Story text can be used anywhere", fields.source_names),
        Pick("Text", fields.get_text, fields.put_text,
             "Type a word to find a text", fields.text_names),
    )  # fmt: skip


def _new_extra(*data: int) -> Callable[[Context], bytes]:
    return _new(EXTRA, *data)


def _new_camera(context: Context) -> bytes:
    """A map can be smaller than the usual place for new things."""
    grid = context.maps.get(context.room).grid if context.room is not None else None
    return bytes((EXTRA, CAMERA, *(grid.nearest(16, 16) if grid else (16, 16)), 1))


CONDITIONS = "Conditions and counters"
TALK, MOVE, PARTY_GROUP, STORY = "Talking", "Movement", "Party and items", "Story"
PLACES, SCREEN, SOUND = "Places and battles", "Screen", "Sound"
GROUPS = (TALK, MOVE, STORY, CONDITIONS, PARTY_GROUP, PLACES, SCREEN, SOUND)

KINDS: tuple[Kind, ...] = (
    Kind("say", "Say something", TALK, fields.new_say, _say_fields()),
    Kind("dialogYesNo", "Ask yes or no", TALK, _new(0xF8, 0),
         (fields.pick("Question", 1, fields.question_names, "Type a word to find a text"),),
         'The steps below it run after "yes". Those for "no" are at the end of the event.'),
    Kind("itemSelect", "Ask for an item", TALK, _new(0xF7, 0xCE),
         (fields.pick("Right item", 1, fields.item_names),),
         "The player chooses an item. A wrong one ends the event. The right one is taken, "
         "except for things of the story such as keys."),
    Kind("shop", "Open a shop", TALK, _new(0xED, 0),
         (fields.pick("Shop", 1, fields.labelled("shopProperties", fields.SHOPS)),)),
    Kind("inn", "Stay at the inn", TALK, _new(0xDC, 0),
         (fields.pick("Price", 1, fields.price_names),),
         "Asks first. Without enough GP, or after a no, the event ends here. The steps below it "
         "must show the night and heal the party."),
    Kind("namingway", "Namingway", TALK, _new(0xD9), note="Lets the player rename a character."),
    Kind("bigChocobo", "Big chocobo", TALK, _new(0xD4), note="Lets the player store items."),

    Kind("action", "Move or turn someone", MOVE, _new(PARTY << 4 | 2), (fields.WHO, fields.DOES),
         "In an event everybody walks through walls and each other.\n\nAfter a character walks "
         "or jumps here, the party can walk through them and cannot talk to them, until they "
         "wander or the map is entered again. To prevent that, let them appear or disappear "
         "twice at the end.", repeats=True),
    Kind("wait", "Wait", MOVE, _new(0xE9, 4),
         (Amount("Time", fields.byte_get(1), fields.byte_put(1), "", 1, 254, 8 / 60, " s"),)),
    Kind("speed", "Fast movement", MOVE, _new(0xD7),
         note="The party walks twice as fast from here on. The same step again makes it normal."),
    Kind("look", "Change how someone looks", MOVE, _new_extra(LOOK, 0, 0x20, 4), extra.LOOK,
         "Until the map is entered again."),
    Kind("mark", "Show a bubble", MOVE, _new_extra(MARK, THE_PARTY, 0, 8), extra.MARK,
         "It appears above the head. The event goes on when it is gone."),

    Kind("if", "If", CONDITIONS, lambda context: extra.test_with(SWITCH, fields.FREE_SWITCH),
         note="The steps inside of it only run if this is true.",
         below=(bytes((EXTRA, OTHERWISE, 0, 0)), bytes((EXTRA, END_IF)))),
    Kind("counter", "Change a counter", CONDITIONS, _new_extra(COUNT, ADD, 0, 1), extra.COUNTER,
         "Counters are numbers that the game saves, such as how many of something were found. "
         "They begin at 0 and stop at 0 and 254."),
    Kind("showCounter", "Put a counter into a text", CONDITIONS, _new_extra(SHOW, 0),
         extra.SHOW_COUNTER,
         "Write {gp} in the next text. It shows the counter there."),
    Kind("runEvent", "Run another event", CONDITIONS, _new_extra(RUN, 0, 0), extra.EVENT,
         "When the other event is over, this one goes on below. That way several events can "
         "share the same steps."),
    Kind("stop", "End the event here", CONDITIONS, _new_extra(STOP),
         note="Useful inside of an if. An event that was run by another one goes back there."),

    Kind("switch", "Turn a switch on or off", STORY, _new(0xF2, fields.FREE_SWITCH), (
        fields.pick("Turn", 0, fields.fixed(("On", 0xF2), ("Off", 0xF3))),
        fields.pick("Switch", 1, fields.switch_names)),
         "Switches remember what has happened. They decide which event a character or tile runs."),
    Kind("shown", "Show or hide a character", STORY, _new(0xF4, 1), (
        fields.pick("Do", 0, fields.fixed(("Show", 0xF4), ("Hide", 0xF5))),
        fields.pick("Who", 1, fields.character_names)),
         "Counts from the next time that a map is entered, everywhere this character is. To "
         "make someone appear or vanish at once, add a movement step too."),

    Kind("item", "Give or take an item", PARTY_GROUP, _new(0xE0, 0xCE), (
        fields.pick("Do", 0, fields.fixed(("Give", 0xE0), ("Take", 0xE1))),
        fields.pick("Item", 1, fields.item_names)),
         "The player sees no message about it. Arrows come in tens. Taking an item takes all of "
         "that kind."),
    Kind("gp", "Give or take GP", PARTY_GROUP, _new(0xE5, 1), (
        fields.pick("Do", 0, fields.fixed(("Give", 0xE5), ("Take", 0xE6))),
        Amount("Amount", fields.byte_get(1), fields.byte_put(1), "", 0, 254, 100, " GP"))),
    Kind("characterParty", "Someone joins or leaves", PARTY_GROUP, _new(0xE7, 2), (
        fields.pick("Who", 1, fields.member_names),
        fields.pick("Does", 0, fields.fixed(("Joins", 0xE7), ("Leaves", 0xE8)))),
         "The game freezes if someone joins while five are in the party."),
    Kind("characterGraphics", "Choose who is seen", PARTY_GROUP, _new(0xDD, 1),
         (fields.pick("Walk around as", 1, fields.member_names),),
         "The game freezes if this character is not in the party."),
    Kind("spell", "Teach a spell", PARTY_GROUP, _new(0xE2, 0, 14), (
        fields.pick("Whose list", 1, fields.labelled("spellList", fields.SPELL_LISTS)),
        fields.pick("Spell", 2, fields.labelled("spellNames", 0x48, 1)))),
    Kind("characterHP", "Restore HP", PARTY_GROUP, _new(0xDE, 254),
         (fields.pick("Amount", 1, fields.amount_names),), "Skips those who have fallen."),
    Kind("characterMP", "Restore MP", PARTY_GROUP, _new(0xDF, 254),
         (fields.pick("Amount", 1, fields.amount_names),), "Skips those who have fallen."),
    Kind("characterStatus", "Change status", PARTY_GROUP, _new(0xE3, 0), (
        Pick("Do", fields.byte_get(0), fields.put_effect, "",
             fields.fixed(("Cure", 0xE3), ("Give", 0xE4), ("Switch on or off", 0xDB))),
        Marks("Status", fields.get_status, fields.put_status, "", fields.status_marks)),
         "Changes everyone in the party."),

    Kind("map", "Go to another place", PLACES, _new(0xFE, 0, 16, 16, 0),
         note="The steps below it happen there."),
    Kind("battle", "Start a battle", PLACES, _new(0xEC, 0),
         (fields.pick("Against", 1, fields.battle_names, "Type the name of a monster"),),
         "The event goes on after a victory."),
    Kind("change", "Choose the next screen change", PLACES, _new_extra(CHANGE, 1), extra.CHANGE,
         "Counts once, for the next step that goes to another place. Maps can also have a "
         "screen change of their own."),
    Kind("cinematic", "Play a cutscene", PLACES, _new(0xFD, 6), (
        fields.pick("Cutscene", 1, fields.cutscene_names),),
         "You can make and change them in the cutscene window. Most of the original ones only "
         "look right on the map they were made for."),
    Kind("door", "Open a secret door", PLACES, _new(0xD5),
         note="Opens a closed secret passage right next to the party, with a sound."),
    Kind("moon", "Fly between the worlds", PLACES, _new(0xD3),
         note="For the Big Whale: flies from the overworld to the moon, or back."),

    Kind("camera", "Move the camera", SCREEN, _new_camera, extra.CAMERA,
         "The party stays where it is. The camera goes back by itself when the event ends, or "
         "earlier with the step for that."),
    Kind("cameraBack", "Move the camera back", SCREEN, _new_extra(CAMERA_BACK, 1),
         extra.CAMERA_BACK, "Back to the party."),
    Kind("weather", "Change the weather", SCREEN, _new_extra(WEATHER, 1), extra.WEATHER_FIELDS,
         "Until the map is entered again. Maps can also have weather of their own."),
    Kind("screenFade", "Fade the screen", SCREEN, _new(0xDA),
         note="Fades to black. The same step again brings the picture back."),
    Kind("screenFlash", "Flash the screen", SCREEN, _new(0xD1), repeats=True),
    Kind("screenTint", "Tint the screen", SCREEN, _new(0xF9, 0xE7), (
        Marks("Takes away", fields.byte_get(1, 0xE0), fields.byte_put(1, 0xE0),
             "Taking away all three makes it darker",
              lambda c: [("Red", 0x20), ("Green", 0x40), ("Blue", 0x80)]),
        Amount("Strength", fields.byte_get(1, 0x0F), fields.byte_put(1, 0x0F), "", 0, 15),
        Marks("Speed", fields.byte_get(1, 0x10), fields.byte_put(1, 0x10),
             "", lambda c: [("Slowly", 0x10)])),
         "If there is a tint already, this step removes it, whatever is set here."),
    Kind("screenShake", "Shake the screen", SCREEN, _new(0xD0),
         note="Goes on until the same step comes again."),
    Kind("command_D6", "Jolt the screen", SCREEN, _new(0xD6), repeats=True,
         note="A single jolt in a random direction. Repeat it for a small earthquake."),
    Kind("screenBlur", "Blur the screen", SCREEN, _new(0xD2), repeats=True),

    Kind("song", "Play music", SOUND, _new(0xFA, 0), (
        fields.pick("Music", 1, fields.counted(lambda c, v: c.events.labels.song(v), SONGS),
                    listen=song_piece),
        fields.pick("Start", 0, fields.fixed(("At full volume", 0xFA), ("Fade in", 0xEA)))),
         "The map's own music comes back when a map is entered."),
    Kind("soundEffect", "Play a sound", SOUND, _new(0xFB, 0x31),
         (fields.pick("Sound", 1, fields.counted(fields.sound_name, SOUNDS), listen=sound_piece),),
         "A sound that never ends goes on until sound 0, another sound or other music plays."),
    Kind("songFade", "Fade the music out", SOUND, _new(0xD8)),
)  # fmt: skip
_MARKS = (
    Kind("otherwise", "Otherwise", "", _new_extra(OTHERWISE, 0, 0),
         note="The steps inside of it run if the condition above is not true."),
    Kind("endIf", "End of if", "", _new_extra(END_IF),
         note="From here on, the event is the same for both ways."),
)  # fmt: skip
_BY_ID = {kind.id: kind for kind in (*KINDS, *_MARKS)}
_SAME = {"mapDialog": "say", "eventDialog": "say", "npcDialog": "say"}
_UNKNOWN = Kind("unknown", "Unknown step", "", _new(), note="It is not known what this step does.")


def kind_of(command: Command) -> Kind:
    if command.key == "switch" and command.data[0] & 4:
        return _BY_ID["shown"]
    return _BY_ID.get(_SAME.get(command.key, command.key), _UNKNOWN)


def kind_named(name: str) -> Kind:
    return _BY_ID[name]
