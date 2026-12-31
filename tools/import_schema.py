"""Build src/ff4workshop/schema/ff4_us.json from the disassembly's definitions.

Usage: uv run python tools/import_schema.py

Reads reference/ff4/vanilla/ff4-en-rip.json (everything8215/ff4, GPL-3.0). Addresses
become file offsets, build settings and JavaScript conditions are dropped, and text codes
use this project's {name} notation. The input holds no game data, and neither does the output.
"""

import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
SOURCE = ROOT / "reference/ff4/vanilla/ff4-en-rip.json"
TARGET = ROOT / "src/ff4workshop/schema/ff4_us.json"
DROPPED = {"file", "isDirty", "editor", "delegate", "asmSymbol", "invalid", "disabled"}

_SCROLL = {
    "kind": "array",
    "count": 1,
    "terminator": 0,
    "layout": {"type": "text", "encoding": "cutscene"},
}

# Corrections found by checking the definitions against the 1.1 ROM.
CORRECTIONS = {
    # Only the program. What comes after it has tables of its own in ADDED.
    "spcData": {"name": "Sound Program", "length": 0x21830 - 0x20683},
    # The 30th name, "Off", is cut short. There is no 31st or 32nd.
    "battleCommandNames": {"count": 30, "length": 150},
    # 21 records of 7 bytes. The range is one byte short.
    "CharInitEquip": {"length": 147},
    # The table holds 60 strings.
    "itemDescription": {"count": 60},
    # The label list has 90 entries, and so does the ROM.
    "monsterActionMoon": {"count": 90, "most": 255},
    # 80 are used, but there is room for 128 and condition numbers can reach them.
    "monsterCondition": {"count": 128},
    # 17 are used, and there is filler for 7 more before the next table.
    "monsterConditionHP": {"count": 24, "length": 48},
    # 91 are used, and there is filler for 41 more before the next table.
    "monsterCursor": {"count": 132, "length": 2112},
    # The game finds an entry by counting the ends of the ones before it, and its number is one
    # byte. So more can follow, up to number 254. 255 would end the list it is in.
    "monsterScript": {"most": 255},
    "monsterConditionScript": {"most": 255},
    "monsterAction": {"most": 255},
    # The end mark of the last script is one byte further.
    "attackAnimationScript": {"length": 1675},
    # 13 unused frames point at the start of the animation scripts.
    "attackAnimationFrame": {"outside": True},
    # Shares all of mapGraphics1. The range is 8 bytes short.
    "mapGraphics12": {"length": 0x1C80},
    # One byte for each area.
    "worldBattle": {"item_length": 1},
    "worldBattleProbability": {"item_length": 1},
    # One long text each, which ends with a zero. The code that draws them is DrawText in
    # cutscene.asm.
    "prophecyText": _SCROLL,
    "creditsText": _SCROLL,
}

# Small tables the drawing code uses, which the source has only as assembly. Each was found
# in the 1.1 ROM by searching for its bytes. Fields: name, offset, entry length, count, format.
ADDED = {
    "npcFrames": ("NPC Sprite Frames", 0xA7846, 16, 21, None),
    "playerPaletteNumbers": ("Character Palette Numbers", 0xAB2FA, 1, 18, None),
    "mapAnimationSets": ("Animated Tiles For Each Tileset", 0xACB55, 1, 16, None),
    "caveWaterRows": ("Cave Water Row Order", 0xA7C66, 1, 16, None),
    "towerBlueLight": ("Tower Blue Light", 0xA77D6, 16, 1, "bgr555"),
    "towerRedLight": ("Tower Red Light", 0xA77E6, 16, 1, "bgr555"),
    "towerYellowLight": ("Tower Yellow Light", 0xA77F6, 16, 1, "bgr555"),
    "towerBlueShift": ("Tower Moving Blue Light", 0xA7826, 32, 1, "bgr555"),
    "undergroundLights": ("Underground Cave Lights", 0xA7BC6, 64, 1, "bgr555"),
    "sylvanLights": ("Sylvan Cave Lights", 0xA7C06, 64, 1, "bgr555"),
    "worldWaterColumns": ("World Water Column Order", 0x00E7C, 1, 16, None),
    "worldWaterRows": ("World Water Row Order", 0x00E8C, 1, 16, None),
    "lavaColours": ("Underground Lava Colours", 0xA7A16, 16, 4, "bgr555"),
    "shopTypes": ("Shop Types", 0xA7BA6, 1, 32, None),
    "commandDisabled": ("Conditions That Disable Commands", 0x9FD19, 2, 30, None),
    "commandTarget": ("Command Targets", 0x9FDC3, 1, 26, None),
    "commandDelay": ("Command Delays", 0x9FE89, 1, 35, None),
    # Three lists for each class: white, black and call. Battles and the menu have a copy each.
    "classSpellLists": ("Spell Lists Of Classes", 0x9FDDD, 3, 14, None),
    "classSpellListsMenu": ("Spell Lists Of Classes, Menu", 0xA7FA2, 3, 14, None),
    # Lists of battles. All but the first three end at a battle number of $FFFF.
    "autoBattle": ("Battles That Run By Themselves", 0x9FE0D, 2, 8, None),
    "soloBattle": ("Battles With Part Of The Party", 0x6516, 2, 13, None),
    "soloBattleMember": ("Who Fights Alone", 0x6509, 1, 13, None),
    "battleNoUpdate": ("Battles That Leave The Party As It Was", 0x9FD00, 2, 12, None),
    "battleNoFanfare": ("Battles Without A Fanfare", 0x9FE67, 2, 7, None),
    "battleNoPose": ("Battles Without A Victory Pose", 0x9FE76, 2, 9, None),
    # SummonGfxPtrs, SummonPalTbl and AltBattleBGPalTbl.
    "summonGraphicsAddress": ("Addresses Of Called Monsters' Graphics", 0x687F0, 2, 17, None),
    "summonPalettes": ("Palettes Of Called Monsters", 0x6FE4C, 1, 17, None),
    # SummonSpritePosTbl and the list after it: place and size, and which poses each one has.
    "summonPlaces": ("Places Of Called Monsters", 0x9FA59, 4, 17, None),
    "summonPoses": ("Poses Of Called Monsters", 0x9FA9D, 4, 17, None),
    # PalSwapTbl.
    "animationColourPairs": ("Pairs Of Palettes For Animations", 0xB7FC6, 2, 16, None),
    "battleBackgroundOtherPalettes": ("Other Palettes Of Battle Backgrounds", 0x1F7BC, 1, 17, None),
    # Inside the sound program that the game sends to the sound chip, see docs/ENGINE_NOTES.md.
    "soundEffectScripts": ("Sound Effect Scripts", 0x22258, 0x1770, 1, None),
    "soundEffectPointers": ("Sound Effect Pointers", 0x239CC, 2, 256, None),
    "soundEffectSamples": ("Samples For Sound Effects", 0x2187C, 0x590, 1, None),
    "soundEffectSamplePointers": ("Pointers Of Samples For Sound Effects", 0x21858, 4, 8, None),
    "soundEffectTuning": ("Tuning Of Samples For Sound Effects", 0x21834, 1, 32, None),
    "volumeCurves": ("Volume Curves Of Notes", 0x21E10, 0x400, 1, None),
    "volumeCurvePointers": ("Pointers Of Volume Curves", 0x22214, 2, 32, None),
    # WorldSongTbl, VehicleSongTbl and BattleSongTbl.
    "worldSongs": ("Music Of The Worlds", 0x00B71, 1, 3, None),
    "vehicleSongs": ("Music Of Vehicles", 0x00B74, 1, 7, None),
    "battleSongs": ("Music Of Battles", 0x9FF0C, 1, 3, None),
    # Read right after the battle background in GetWorldBattle, by the tile's lowest three bits.
    "worldBattleBackgrounds": ("Battle Backgrounds Of World Tiles", 0x00A91, 1, 6, None),
    "innPrices": ("Prices Of Inns", 0x06A83, 2, 9, None),
    # Pixels for each frame, and the pixels of a tile that are left to go, by speed. The scenes
    # have their own copy of the second list.
    "walkingMasks": ("Rest Of A Step", 0x02AF0, 1, 4, None),
    "walkingSteps": ("Pixels Of A Step", 0x02AF4, 1, 4, None),
    "sceneMasks": ("Rest Of A Step In Scenes", 0x062C7, 1, 4, None),
    # The number in "sbc #50" of DoFloorDmg.
    "floorDamage": ("Damage Of Floors", 0x01608, 2, 1, None),
    # CharRemoveTbl and CharAddTbl. In the source they have each other's names.
    "joinSources": ("What Characters Join With", 0x0669A, 1, 21, None),
    "leavePlaces": ("Where Characters Go Who Leave", 0x0671D, 1, 20, None),
}


def field(name: str, begin: int, mask: int, **more) -> dict:
    return {"type": "property", "name": name, "begin": begin, "mask": mask} | more


# How the entries of the tables above are laid out, where that matters.
LAYOUTS = {
    "playerPaletteNumbers": {"palette": field("Palette", 0, 0xFF)},
    "floorDamage": {"damage": field("Damage", 0, 0xFFFF)},
    "joinSources": {"source": field("Source", 0, 0xFF)},
    "leavePlaces": {"place": field("Place", 0, 0xFF)},
    "innPrices": {"price": field("Price", 0, 0xFFFF)},
    "worldBattleBackgrounds": {"background": field("Background", 0, 0xFF)},
    "shopTypes": {
        "type": field("Type", 0, 0xFF, stringTable={"0": "Weapons", "1": "Armor", "2": "Items"})
    },
    "commandDisabled": {
        "status": field(
            "Cannot be used with", 0, 0xFFFF, flag=True, reverseBits=True, stringTable="statusName"
        )
    },
    "commandTarget": {"target": field("Target", 0, 0x70, stringTable="attackTargets")},
    "commandDelay": {"turns": field("Turns", 0, 0x7F), "many": field("Whole turns", 0, 0x80)},
    "classSpellLists": {
        name: field(name.title(), place, 0xFF)
        for place, name in enumerate(("white", "black", "call"))
    },
}

# The words in the menus, in the 1.1 ROM. The game puts each at a fixed place on the screen, so
# they cannot get longer. What is between them is positions, windows and code, and stays as it
# is. Fields: file offset, length, and which menu it is on.
MENU_LABELS = (
    (0xB1EE, 5, "Magic"), (0xB1F6, 5, "Magic"), (0xB1FE, 4, "Magic"), (0xB205, 5, "Magic"),
    *((at, size, "Main menu") for at, size in (
        (0xD830, 4), (0xD837, 5), (0xD83F, 5), (0xD847, 6), (0xD850, 4), (0xD857, 6),
        (0xD860, 6), (0xD869, 4), (0xD870, 5), (0xD876, 5))),
    (0xD8D6, 3, "Name entry"),
    (0xD8F2, 8, "Magic"), (0xD8FD, 8, "Magic"),
    *((at, size, "Items") for at, size in (
        (0xD90C, 4), (0xD913, 11), (0xD921, 5), (0xD929, 16), (0xD93C, 13), (0xD958, 10))),
    (0xD98D, 7, "Magic"), (0xD997, 5, "Magic"),
    *((at, size, "Equipment") for at, size in (
        (0xD9C1, 5), (0xD9C9, 5), (0xD9D1, 4), (0xD9D8, 4), (0xD9DF, 4), (0xD9E6, 11),
        (0xD9F8, 9), (0xDA04, 9), (0xDA10, 6))),
    *((at, size, "Status") for at, size in (
        (0xDA21, 6), (0xDA2A, 3), (0xDA30, 4), (0xDA37, 2), (0xDA3C, 2), (0xDA41, 7),
        (0xDA4B, 4), (0xDA52, 5), (0xDA5A, 4), (0xDA61, 4), (0xDA68, 4), (0xDA6F, 6),
        (0xDA78, 7), (0xDA82, 7), (0xDA8C, 8), (0xDA97, 7), (0xDAA1, 8), (0xDAB8, 12),
        (0xDE3C, 6), (0xDE44, 6), (0xDE4C, 8))),
    *((at, size, "Shops") for at, size in (
        (0xDADD, 6), (0xDAE5, 6), (0xDAED, 6), (0xDAF7, 15), (0xDB09, 14), (0xDB1A, 10),
        (0xDB27, 8), (0xDB32, 2), (0xDB3B, 17), (0xDB4F, 18), (0xDB68, 14), (0xDB79, 15),
        (0xDB8F, 10), (0xDBA0, 7), (0xDBAA, 3), (0xDBB4, 7))),
    *((at, size, "Saving and loading") for at, size in (
        (0xDBE0, 8), (0xDC06, 4), (0xDC0D, 5), (0xDC15, 3), (0xDC1B, 2), (0xDC20, 4),
        (0xDC27, 5), (0xDC2F, 4), (0xDC36, 10), (0xDC43, 5), (0xDC4B, 4), (0xDC52, 5),
        (0xDC5A, 6))),
    *((at, size, "Namingway") for at, size in (
        (0xDC6B, 22), (0xDC84, 11), (0xDC98, 8), (0xDCA3, 10))),
    *((at, size, "Fat Chocobo") for at, size in (
        (0xDCC4, 10), (0xDCD1, 17), (0xDCE5, 16), (0xDCF8, 20), (0xDD0F, 20), (0xDD26, 9),
        (0xDD32, 20))),
    *((at, size, "Custom") for at, size in (
        (0xDBEB, 12), (0xDD4D, 10), (0xDD5E, 4), (0xDD65, 4), (0xDD6C, 4), (0xDD73, 4),
        (0xDD7A, 12), (0xDD89, 14), (0xDD9A, 12), (0xDDA9, 5), (0xDDB1, 11))),
    *((at, size, "Items after a battle") for at, size in (
        (0xDDD7, 8), (0xDDE2, 4), (0xDDE9, 8), (0xDDF4, 8), (0xDE20, 7))),
)  # fmt: skip
_MAGIC_NAMES = 0xD000
"""The names of the kinds of magic are before this, in a table of their own."""

# Text codes the source leaves out or gives one meaning everywhere. The window for dialogue
# reads them at $00:B224, and the one for battles at $02:A455.
TEXT_CODES = {
    "dialogCodes": {"0x02": "{spaces:}", "0x06": "{close}"},
    "battleCodes": {
        "0x0680": "{amount}",
        "0x0681": "{amount2}",
        "0x0682": "{who}",
        "0x0683": "{found}",
        "0x0684": "{learned}",
        "0x0685": "{status}",
    },
}
BATTLE_TEXT = ("battleDialog", "battleMessage")

# The source has one table for each world. The ROM has three pointers and one shared area,
# so a list can grow when another one shrinks.
_WORLD_LISTS = ("worldTriggers1", "worldTriggers2", "worldTriggers3")
_WORLD_POINTERS, _WORLD_DATA, _WORLD_END = 0xCFE60, 0xCFE66, 0xD0000


def added(name: str, start: int, size: int, count: int, form: str | None) -> dict:
    layout = {"type": "data"} | ({"format": form} if form else {})
    result = {"name": name, "kind": "array", "offset": f"0x{start:06X}", "length": size * count}
    return result | {"count": count, "item_length": size, "layout": layout}


def auto_battles() -> dict:
    """What the party does in the battles that run by themselves. (AutoBattlePtrs)"""
    start, end, count = 0x9FE2D, 0x9FE67, 8
    return {
        "name": "Scripts Of Battles That Run By Themselves",
        "kind": "array",
        "offset": f"0x{start:06X}",
        "length": end - start,
        "count": count,
        "pointers": {
            "offset": f"0x{start - 2 * count:06X}",
            "count": count,
            "size": 2,
            "base": "0x130000",
            "cpu": True,
        },
        "layout": {"type": "data"},
    }


def menu_labels(name: str, places: list[tuple[int, int, str]]) -> dict:
    """Words with what is between them. Only the words have a name, which is their menu."""
    items, menus, at = [], {}, min(places)[0]
    for start, size, menu in sorted(places):
        if start > at:
            items.append([at, start - at])
        menus[str(len(items))] = menu
        items.append([start, size])
        at = start + size
    return {
        "name": name,
        "kind": "array",
        "offset": f"0x{items[0][0]:06X}",
        "length": at - items[0][0],
        "count": len(items),
        "items": items,
        "labels": {"default": "", "string": menus},
        "layout": {"type": "text", "encoding": "fixedLength"},
    }


def cutscene_letters(letters: dict) -> dict:
    """The prophecy and the credits have letters like the menus, but fewer codes."""
    usable = {code: text for code, text in letters.items() if 0x42 <= int(code, 0) <= 0xFF}
    return usable | {
        "0x00": "{end}", "0x01": "\n", "0x02": "{spaces:}", "0x0A": ".", "0xFF": " "
    }  # fmt: skip


def world_triggers(tables: dict) -> dict:
    """One entry for each world, laid out like the triggers of a field map."""
    return {
        "name": "World Triggers",
        "kind": "array",
        "offset": f"0x{_WORLD_DATA:06X}",
        "length": _WORLD_END - _WORLD_DATA,
        "count": len(_WORLD_LISTS),
        "pointers": {
            "offset": f"0x{_WORLD_POINTERS:06X}",
            "count": len(_WORLD_LISTS),
            "size": 2,
            "base": f"0x{_WORLD_DATA:06X}",
            "cpu": False,
        },
        "layout": tables["mapTriggers1"]["layout"],
    }


def offset(cpu: int) -> int:
    return ((cpu & 0xFF0000) >> 1) + (cpu & 0x7FFF)


def span(text: str) -> tuple[int, int]:
    first, last = (offset(int(part, 0)) for part in text.split("-"))
    return first, last - first + 1


def number(value):
    return int(value, 0) if isinstance(value, str) else value


def clean(node):
    """Copy a layout without build settings or conditions, with numbers as numbers."""
    if isinstance(node, list):
        return [clean(item) for item in node]
    if not isinstance(node, dict):
        return node
    result = {}
    for key, value in node.items():
        if key in DROPPED or (key == "hidden" and isinstance(value, str)):
            continue
        if key in ("begin", "mask", "offset", "itemLength", "arrayLength", "min", "max"):
            value = number(value)
        elif key == "terminator" and value != "\\0":
            value = number(value)
        elif key == "string":
            value = labels(value)
        else:
            value = clean(value)
        result[key] = value
    return result


def labels(strings: dict) -> dict:
    return {
        key if "-" in key else str(int(key, 0)): value.replace("\\0", "")
        for key, value in strings.items()
    }


def table(source: dict) -> dict:
    result = {"name": source.get("name", ""), "kind": source["type"]}
    if "range" in source:
        start, length = span(source["range"])
        result |= {"offset": f"0x{start:06X}", "length": length}
    if "arrayLength" in source or "array" in source:
        result["count"] = number(source.get("arrayLength") or source["array"]["length"])
    if "itemLength" in source:
        result["item_length"] = number(source["itemLength"])
    if "itemRanges" in source:
        result["items"] = [list(span(item)) for item in source["itemRanges"]]
    if "terminator" in source:
        result["terminator"] = number(source["terminator"])
    if source.get("isSequential"):
        result["sequential"] = True
    if "pointerTable" in source:
        pointers = source["pointerTable"]
        start, length = span(pointers["range"])
        size = pointers.get("pointerSize", 2)
        mapped = bool(pointers.get("isMapped"))
        base = int(pointers["offset"], 0)
        result["pointers"] = {
            "offset": f"0x{start:06X}",
            "count": length // size,
            "size": size,
            "base": f"0x{base if mapped else offset(base):06X}",
            "cpu": mapped,
        }
    if "stringTable" in source:
        result["labels"] = clean(source["stringTable"])
    if source["type"] == "array":
        layout = clean(source.get("assembly") or {"type": "data"})
    else:
        moved = (
            "name",
            "range",
            "arrayLength",
            "itemLength",
            "itemRanges",
            "terminator",
            "isSequential",
            "pointerTable",
            "stringTable",
        )
        layout = clean({key: value for key, value in source.items() if key not in moved})
    layout.setdefault("type", "data")
    result["layout"] = layout
    return result


def characters(tables: dict) -> dict:
    result = {}
    for key, value in tables.items():
        codes = {}
        for code, text in value["char"].items():
            if text == "\\n":
                text = "\n"
            elif text == "\\0":
                text = "{end}"
            elif text == "\\pad":
                text = " "
            elif text.startswith("\\"):
                text = "{" + text[1:].rstrip("[") + (":" if text.endswith("[") else "") + "}"
            codes[code] = text
        result[key] = codes
    return result


def scripts(encodings: dict) -> dict:
    result = {}
    for key, encoding in encodings.items():
        commands = {}
        for name, command in encoding["command"].items():
            opcodes = command["opcode"]
            opcodes = opcodes if isinstance(opcodes, list) else [opcodes]
            # The game's code and three scripts also use $EF.
            opcodes = ["0xE8-0xEF" if item == "0xE8-0xEE" else item for item in opcodes]
            commands[name] = {
                "name": command["name"],
                "opcodes": [str(item) for item in opcodes],
                "length": command.get("length", 1),
                "layout": clean(command.get("assembly", {})),
            }
        result[key] = {"name": encoding["name"], "commands": commands}
    return result


def main() -> None:
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    # A condition is 4 bytes: byte 2 picks a status group, and byte 3 is a one-byte mask.
    source["assembly"]["monsterCondition"]["assembly"]["assembly"]["status"]["mask"] = "0xFF"
    # The game reads the whole byte. The upper two bits are off on every map, and stay unknown.
    source["assembly"]["mapProperties"]["assembly"]["graphics"]["mask"] = "0x3F"
    tables = {
        key: table(value) | CORRECTIONS.get(key, {})
        for key, value in source["assembly"].items()
        if key not in _WORLD_LISTS
    }
    tables["worldTriggers"] = world_triggers(tables)
    for key in BATTLE_TEXT:
        tables[key]["layout"]["encoding"] = "battleText"
    text = {key: value["charTable"] for key, value in source["textEncoding"].items()}
    text["dialog"] = [*text["dialog"], "dialogCodes"]
    text["battleText"] = [*text["nullTerminated"], "battleCodes"]
    text["cutscene"] = ["cutscene"]
    letters = characters(source["charTable"])
    letters["cutscene"] = cutscene_letters(letters["text"])
    tables |= {key: added(*value) for key, value in ADDED.items()}
    tables["autoBattleScript"] = auto_battles()
    for key, layout in LAYOUTS.items():
        tables[key]["layout"] = {"type": "assembly", "assembly": layout}
    tables["classSpellListsMenu"]["layout"] = tables["classSpellLists"]["layout"]
    magic = [label for label in MENU_LABELS if label[0] < _MAGIC_NAMES]
    others = [label for label in MENU_LABELS if label[0] >= _MAGIC_NAMES]
    tables["magicKinds"] = menu_labels("Kinds Of Magic", magic)
    tables["menuLabels"] = menu_labels("Menu Labels", others)
    schema = {
        "about": "Data definitions for the US 1.1 ROM. Adapted from "
        "https://github.com/everything8215/ff4 (GPL-3.0) by tools/import_schema.py.",
        "tables": tables,
        "characters": letters | TEXT_CODES,
        "text": text,
        "scripts": scripts(source["scriptEncoding"]),
    }
    output = json.dumps(schema, indent=1, ensure_ascii=False) + "\n"
    TARGET.write_text(output, encoding="utf-8", newline="\n")
    print(f"{len(schema['tables'])} tables, {len(output):,} characters")


if __name__ == "__main__":
    main()
