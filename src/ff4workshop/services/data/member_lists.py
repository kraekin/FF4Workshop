"""Lists in the program about the 21 party members, which nothing changes."""

MEMBERS = 21
ADULT_RYDIA, ADULT_CLASS = 16, 0x0B
NO_NEW_GEAR = 11
"""Tellah's third time. (EventCmd_e7)"""
BEFORE = {9: 3, 11: 3, 12: 6, 14: 1, 15: 5, 16: 2, 19: 1}
"""Who someone who comes back was the first time."""
_RECORDS = {0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7, 8: 8, 10: 9, 13: 10, 17: 11, 18: 12,
            20: 13}  # fmt: skip
"""The record of starting values of everyone who is new. ($00:E69A)"""
GROWTH = (0, 1, 2, 3, 4, 5, 6, 7, 8, 3, 9, 3, 6, 10, 1, 5, 2, 11, 12, 1, None)
"""The list of levels. ($0F:B500)"""


def record_of(who: int) -> int:
    """The record with the values that someone first joined with."""
    return _RECORDS[BEFORE.get(who, who)]
