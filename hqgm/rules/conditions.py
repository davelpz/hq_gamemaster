"""Quest conditions and flags (issue #183, phase 5b): what a custom quest's notes may wait for, and the flags they set.

A quest note may play only when some facts hold (``onlyIf``, a list: all of them), a ``when`` may wait for a flag, and
a way to win may need one (hqgm.rules.ending). Flags are the quest's own memory, numbers in game/state ``flags`` (a
lever pulled is 1; runes found count up), set by the ``setFlag`` and ``addFlag`` effects (hqgm.rules.events). The
facts a condition can name, each something game/state already records::

    {"flag": "lever"}                     the flag is at least 1
    {"flag": "runes", "atLeast": 3}       the flag is at least 3
    {"notFlag": "alarm"}                  the flag is 0 or was never set
    {"carrying": "Iron Key"}              a hero still in the game (alive or escaped) carries that item
    {"killed": ["or1", "or2"]}            every one of those monsters is dead
    {"on": "f3"}                          the place on furniture f3 holds the item it wants (phase 5c,
                                          hqgm.rules.places; one that wants none: any item)
    {"on": "f3", "item": "Red Gem"}       it holds that item
    {"notOn": "f3"}                       it does not hold the item it wants (empty, or the wrong one)
    {"allPlaced": true}                   every place of the quest holds the item it wants

What a place wants is in the quest map, so those need the quest (``quest`` below); game/state ``placed`` says what
lies where.

Flag names are the quest maker's words and may give a puzzle away ("vault_open"), so hqgm.server's browser view
leaves ``flags`` out of game/state.

What it owns: reading flags and deciding whether conditions hold. What it does not own: setting flags (the effects in
hqgm.rules.events), when a note plays (events.due) or checking a quest file's conditions (hqgm.quests). It sits low in
the rules layering, beside figures: it imports only the schema.
"""

from __future__ import annotations

from typing import Any

from .schema import GameState, Quest

CONDITION_KEYS = ("flag", "atLeast", "notFlag", "carrying", "killed", "on", "item", "notOn", "allPlaced")


def flag(state: GameState, name: str) -> int:
    """A flag's number: 0 when it was never set."""
    return int((state.get("flags") or {}).get(name, 0))


def set_flag(state: GameState, name: str, value: int) -> None:
    state.setdefault("flags", {})[name] = int(value)


def carried(state: GameState, item: str) -> bool:
    """Does a hero still in the game (alive, or escaped by the stairs) carry ``item``, among items or weapons?"""
    for hid, h in (state.get("heroes") or {}).items():
        if not (h.get("alive") or h.get("escaped")):
            continue
        if item in (state.get("items") or {}).get(hid, []) or item in (h.get("weapons") or []):
            return True
    return False


def right_on(state: GameState, quest: Quest | None, fid: str, item: str | None = None) -> bool:
    """Does the place on furniture ``fid`` hold ``item`` (none given: the item it wants, or anything)?"""
    on = (state.get("placed") or {}).get(fid)
    if not on:
        return False
    if item is None:
        f = next((x for x in (quest or {}).get("furniture") or [] if x["id"] == fid), None) or {}
        item = (f.get("place") or {}).get("wants")
    return item is None or on == item


def all_placed(state: GameState, quest: Quest | None) -> bool:
    ids = [f["id"] for f in (quest or {}).get("furniture") or [] if f.get("place")]
    return bool(ids) and all(right_on(state, quest, fid) for fid in ids)


def holds(state: GameState, cond: dict[str, Any], quest: Quest | None = None) -> bool:
    """Does one condition hold now? Each part it names must (a condition may name several)."""
    if "on" in cond and not right_on(state, quest, str(cond["on"]), cond.get("item")):
        return False
    if "notOn" in cond and right_on(state, quest, str(cond["notOn"])):
        return False
    if cond.get("allPlaced") and not all_placed(state, quest):
        return False
    if "flag" in cond and flag(state, str(cond["flag"])) < int(cond.get("atLeast", 1)):
        return False
    if "notFlag" in cond and flag(state, str(cond["notFlag"])) > 0:
        return False
    if "carrying" in cond and not carried(state, str(cond["carrying"])):
        return False
    if "killed" in cond:
        dead = set(state.get("dead") or [])
        if not all(m in dead for m in cond["killed"] or []):
            return False
    return True


def all_hold(state: GameState, conds: Any, quest: Quest | None = None) -> bool:
    """Do all of a note's ``onlyIf`` conditions hold? None or an empty list always does."""
    return all(holds(state, c, quest) for c in (conds or []) if isinstance(c, dict))
