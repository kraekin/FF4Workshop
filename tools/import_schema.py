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

# Corrections found by checking the definitions against the 1.1 ROM.
CORRECTIONS = {
    # The 30th name, "Off", is cut short. There is no 31st or 32nd.
    "battleCommandNames": {"count": 30, "length": 150},
    # 21 records of 7 bytes. The range is one byte short.
    "CharInitEquip": {"length": 147},
    # The table holds 60 strings.
    "itemDescription": {"count": 60},
    # The label list has 90 entries, and so does the ROM.
    "monsterActionMoon": {"count": 90},
    # 80 are used, but there is room for 128 and condition numbers can reach them.
    "monsterCondition": {"count": 128},
    # 13 unused frames point at the start of the animation scripts.
    "attackAnimationFrame": {"outside": True},
    # Shares all of mapGraphics1. The range is 8 bytes short.
    "mapGraphics12": {"length": 0x1C80},
    # One byte for each area.
    "worldBattle": {"item_length": 1},
    "worldBattleProbability": {"item_length": 1},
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
}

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
    schema = {
        "about": "Data definitions for the US 1.1 ROM. Adapted from "
        "https://github.com/everything8215/ff4 (GPL-3.0) by tools/import_schema.py.",
        "tables": tables | {key: added(*value) for key, value in ADDED.items()},
        "characters": characters(source["charTable"]) | TEXT_CODES,
        "text": text,
        "scripts": scripts(source["scriptEncoding"]),
    }
    output = json.dumps(schema, indent=1, ensure_ascii=False) + "\n"
    TARGET.write_text(output, encoding="utf-8", newline="\n")
    print(f"{len(schema['tables'])} tables, {len(output):,} characters")


if __name__ == "__main__":
    main()
