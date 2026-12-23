"""Custom quests' own rules (issue #183, phases 5b and 5c): places for items (hqgm.rules.places), tripwires
(hqgm.rules.traps.trip, played by events),
flags (hqgm.rules.conditions), notes that wait for conditions
(``onlyIf``, ``when`` a flag), the setFlag / addFlag / openDoor / unlockDoor effects (hqgm.rules.events), locked doors
and their keys (hqgm.rules.intents.open_door), a flag as a way to win (hqgm.rules.ending), the checker's findings
(hqgm.quests) and the browser never seeing the flags (hqgm.server). Built on Quest 1 with small additions."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from rigs import FX, search_state

from hqgm import quests
from hqgm.actions import REGISTRY
from hqgm.rules import Illegal, allies, conditions, ending, events
from hqgm.rules import options as op
from hqgm.rules.intents import new_game, open_door, place_item, step, take_item
from hqgm.rules.reveal import reveal_all
from hqgm.rules.search import resolve_request
from hqgm.server import browser_view
from hqgm.store import Doc

ROOT = Path(__file__).resolve().parent.parent
Q1 = json.loads((ROOT / "data" / "quests" / "base" / "quest1.json").read_text(encoding="utf-8"))
DOOR = "H:3:18"                       # Quest 1: the door out of the stairway room O; the barbarian stands at 3,17


def quest(**extra) -> dict:
    q = copy.deepcopy(Q1)
    for k, v in extra.items():
        if k in ("notes", "letters"):
            q[k].update(v)
        else:
            q[k] = v
    return q


def locked(lock: dict, **extra) -> dict:
    q = quest(**extra)
    next(d for d in q["doors"] if d["key"] == DOOR)["lock"] = lock
    return q


def beside_the_door(q: dict) -> dict:
    s = new_game(q)
    s["heroes"]["barbarian"].update(x=3, y=17)
    return s


def check(s: dict, q: dict) -> list[dict]:
    return events.check(s, q, FX, 5, 0)


# ----- flags and conditions -----

def test_conditions_read_flags_items_and_the_dead():
    s = new_game(Q1)
    assert conditions.holds(s, {"notFlag": "lever"}) and not conditions.holds(s, {"flag": "lever"})
    conditions.set_flag(s, "runes", 2)
    assert conditions.holds(s, {"flag": "runes", "atLeast": 2}) and not conditions.holds(s, {"flag": "runes", "atLeast": 3})
    assert not conditions.holds(s, {"carrying": "Iron Key"})
    s["items"] = {"elf": ["Iron Key"]}
    assert conditions.holds(s, {"carrying": "Iron Key"})
    s["heroes"]["elf"]["alive"] = False
    assert not conditions.holds(s, {"carrying": "Iron Key"})                     # a dead hero carries nothing
    assert not conditions.holds(s, {"killed": ["ga1"]})
    s["dead"] = ["ga1"]
    assert conditions.all_hold(s, [{"killed": ["ga1"]}, {"flag": "runes"}]) and conditions.all_hold(s, None)


def test_a_flag_set_by_one_note_sets_off_another():
    """A lever (note L, when a hero enters its room) sets a flag; the vault note (V) plays when the flag is up."""
    q = quest(letters={"L": [2, 15], "V": [11, 14]},
              notes={"L": {"kind": "event", "text": "A lever.", "when": {"enter": "L"},
                           "do": [{"do": "setFlag", "flag": "lever"}]},
                     "V": {"kind": "event", "text": "The vault.", "when": {"flag": "lever"},
                           "do": [{"do": "addFlag", "flag": "count", "by": 2}, {"do": "openDoor", "door": DOOR}]}})
    s = new_game(q)                                       # the heroes start in room O, where L stands
    played = check(s, q)
    assert [p["event"] for p in played] == ["L", "V"]
    assert s["flags"] == {"lever": 1, "count": 2} and s["doors"][DOOR] == "open"


def test_a_note_waits_until_its_conditions_hold():
    q = quest(letters={"K": [2, 15]},
              notes={"K": {"kind": "event", "text": "The seal breaks.", "when": {"enter": "K"},
                           "onlyIf": [{"carrying": "Iron Key"}, {"flag": "prayer"}], "do": [{"do": "setFlag", "flag": "seal"}]}})
    s = new_game(q)
    assert check(s, q) == []
    s["items"] = {"barbarian": ["Iron Key"]}
    assert check(s, q) == []                                                   # the flag is still missing
    conditions.set_flag(s, "prayer", 1)
    assert [p["event"] for p in check(s, q)] == ["K"] and s["flags"]["seal"] == 1


def test_a_treasure_waits_for_its_conditions_like_a_guard():
    q = quest(notes={"D": {**Q1["notes"]["D"], "onlyIf": [{"flag": "lit"}], "waitingText": "Too dark to see."}})
    s = search_state("elf", 10, 3)                       # room E holds note D: 84 gold, once
    out, _ = resolve_request(s, q, None, None, None, 9, 0, FX)
    assert out["waitingFor"] == ["onlyIf"] and s["heroes"]["elf"]["gold"] == 0 and s["note"]["text"] == "Too dark to see."
    conditions.set_flag(s, "lit", 1)
    s["requests"] = [{"hero": "elf", "kind": "treasure", "round": 1, "x": 10, "y": 3}]
    out, _ = resolve_request(s, q, None, None, None, 10, 0, FX)
    assert out["gold"] == 84


def test_a_flag_can_win_the_quest():
    q = quest(win={"flag": "relic", "home": False})
    s = new_game(q)
    assert ending.outcome(s, q) is None
    conditions.set_flag(s, "relic", 1)
    assert ending.outcome(s, q)["outcome"] == "won"


# ----- locked doors -----

def test_a_locked_door_needs_its_key_and_uses_it_up():
    q = locked({"item": "Iron Key"}, questItems={"Iron Key": {}})
    s = beside_the_door(q)
    with pytest.raises(Illegal, match="locked. It needs the Iron Key"):
        open_door(s, q, DOOR, "barbarian")
    s["items"] = {"barbarian": ["Iron Key"]}
    open_door(s, q, DOOR, "barbarian")
    assert s["doors"][DOOR] == "open" and s["unlocked"] == [DOOR] and s["items"]["barbarian"] == []
    assert any("unlocks the door with the Iron Key" in line["m"] for line in s["log"])


def test_a_key_kept_opens_the_door_and_stays():
    q = locked({"item": "Iron Key", "keep": True}, questItems={"Iron Key": {}})
    s = beside_the_door(q)
    s["items"] = {"barbarian": ["Iron Key"]}
    open_door(s, q, DOOR, "barbarian")
    assert s["items"]["barbarian"] == ["Iron Key"]


def test_a_lock_with_no_key_opens_only_after_a_note_unlocks_it():
    q = locked({}, letters={"U": [2, 15]},
               notes={"U": {"kind": "event", "text": "Click.", "when": {"flag": "lever"},
                            "do": [{"do": "unlockDoor", "door": DOOR}]}})
    s = beside_the_door(q)
    with pytest.raises(Illegal, match="no keyhole"):
        open_door(s, q, DOOR, "barbarian")
    conditions.set_flag(s, "lever", 1)
    check(s, q)
    open_door(s, q, DOOR, "barbarian")
    assert s["doors"][DOOR] == "open"


def test_zargon_may_open_a_locked_door():
    """Claude's open_door (the Genie spell, a ruling) is not stopped by a lock."""
    q = locked({"item": "Iron Key"}, questItems={"Iron Key": {}})
    s = beside_the_door(q)
    open_door(s, q, DOOR, check_turn=False)
    assert s["doors"][DOOR] == "open"


# ----- the checker and the browser -----

def test_the_checker_reads_the_new_fields():
    good = locked({"item": "Iron Key"}, questItems={"Iron Key": {}}, letters={"L": [2, 15]},
                  notes={"L": {"kind": "event", "text": "A lever.", "when": {"flag": "lever"},
                               "onlyIf": [{"carrying": "Iron Key"}], "do": [{"do": "setFlag", "flag": "lever"}]}})
    assert quests.validate(good) == []
    bad = locked({}, letters={"L": [2, 15]},
                 notes={"L": {"kind": "event", "text": "A lever.", "when": {"flag": "lever"},
                              "onlyIf": [{"carrying": "Nothing Real"}, {"color": "red"}],
                              "do": [{"do": "unlockDoor", "door": "V:5:2"}, {"do": "addFlag", "flag": ""}]}},
                 win={"flag": "relic"})
    problems = "\n".join(quests.validate(bad))
    for expected in ("'Nothing Real' is not a card or a quest item", "onlyIf 2: give one or more of",
                     "door V:5:2 has no lock to undo", "addFlag needs a flag name",
                     f"door {DOOR}: locked with no key, and no note unlocks or opens it",
                     "flag 'lever' is read but no step ever sets it", "flag 'relic' is read but no step ever sets it"):
        assert expected in problems, expected


def test_the_browser_never_sees_the_flags():
    s = new_game(Q1)
    conditions.set_flag(s, "vault_open", 1)
    s["unlocked"] = [DOOR]
    view = browser_view("game/state", Doc(data=s, version=1))
    assert view is not None and "flags" not in view and view["unlocked"] == [DOOR]


# ----- tripwires (phase 5c) -----

def wired(**wire) -> dict:
    """Quest 1 with a tripwire at 3,15, beside the stairway (the barbarian starts at 1,14)."""
    q = quest()
    q["traps"] = q["traps"] + [{"x": 3, "y": 15, "kind": "tripwire", **wire}]
    return q


def walking(q: dict, moves: int = 6) -> dict:
    s = new_game(q)
    s["turn"].update(moveRoll=moves, moveLeft=moves)
    s["heroes"]["barbarian"].update(x=3, y=14)
    return s


def test_a_tripwire_stops_the_move_and_plays_its_steps():
    q = wired(text="A bell rings in the dark.", do=[{"do": "setFlag", "flag": "alarm"}])
    s = walking(q)
    step(s, q, [3, 15])
    assert s["turn"]["moveLeft"] == 0 and s["turn"]["noUndo"] and s["tripped"] == [{"at": "3,15", "hero": "barbarian"}]
    played = check(s, q)
    assert played[0]["event"] == "tripwire" and s["flags"] == {"alarm": 1} and "tripped" not in s
    assert s["note"]["title"] == "A tripwire!" and s["note"]["text"] == "A bell rings in the dark."
    assert "3,15" in s["trapsGone"] and "3,15" not in (s.get("traps") or {})       # once, and never on the board


def test_a_repeating_tripwire_fires_every_time():
    q = wired(do=[{"do": "addFlag", "flag": "bells"}], repeat=True)
    s = walking(q)
    for _ in range(2):
        step(s, q, [3, 15])
        check(s, q)
        s["heroes"]["barbarian"].update(x=3, y=14)
        s["turn"].update(moveLeft=6, noUndo=False)
    assert s["flags"]["bells"] == 2


def test_a_search_cuts_a_tripwire_unless_it_cannot_be_found():
    q = wired(text="Snap.")
    s = search_state("barbarian", 3, 14, kind="traps")
    out, _ = resolve_request(s, q, None, None, None, 9, 0, FX)
    assert out["tripwiresCut"] == ["3,15"] and "tripwire and cut it" in s["note"]["text"]
    s["turn"].update(moveLeft=6)
    step(s, q, [3, 15])
    assert s["turn"]["moveLeft"] == 5 and "tripped" not in s                       # cut: safe to walk on
    hidden = wired(text="Snap.", search=False)
    s = search_state("barbarian", 3, 14, kind="traps")
    out, _ = resolve_request(s, hidden, None, None, None, 9, 0, FX)
    assert "tripwiresCut" not in out and s["note"]["text"] == "You search carefully but find no traps."


def test_an_ally_trips_a_wire_but_a_monster_never_does():
    q = wired(do=[{"do": "setFlag", "flag": "alarm"}])
    s = walking(q)
    allies.add_ally(s, {"id": "ragnar", "name": "Sir Ragnar", "x": 3, "y": 14, "body": 2}, "barbarian")
    s["heroes"]["barbarian"].update(x=1, y=14)
    s["turn"].update(allyRoll=3, allyLeft=3)
    allies.step(s, q, "ragnar", [3, 15], "barbarian")
    assert s["turn"]["allyLeft"] == 0
    check(s, q)
    assert s["flags"] == {"alarm": 1}
    calm = walking(q)
    calm["monsters"]["or9"] = {"id": "or9", "t": "orc", "x": 3, "y": 15, "body": 1}
    assert check(calm, q) == [] and "flags" not in calm                              # standing there is not tripping


def test_the_checker_reads_tripwires():
    assert quests.validate(wired(text="A bell.", do=[{"do": "scroll", "title": "Bell", "text": "Ding."}])) == []
    problems = "\n".join(quests.validate(wired(search="no", do=[{"do": "mine", "gold": 5}])))
    assert "search must be true or false" in problems and "mine needs a note's room" in problems
    problems = "\n".join(quests.validate(wired()))
    assert "give it a text or a step" in problems
    q = quest()
    q["traps"] = q["traps"] + [{"x": 3, "y": 15, "kind": "pit", "text": "?"}]
    assert any("belong to a tripwire" in p for p in quests.validate(q))


# ----- places for items (phase 5c) -----

THRONE = "f6"                         # Quest 1's throne at 10,8 in room K; a hero beside it stands at 10,9


def with_place(**place) -> dict:
    q = quest(questItems={"Red Gem": {}, "Blue Gem": {}})
    next(f for f in q["furniture"] if f["id"] == THRONE)["place"] = {"name": "the throne's hollow", **place}
    return q


def beside_the_throne(q: dict, items=("Red Gem", "Blue Gem")) -> dict:
    s = new_game(q)
    reveal_all(s, q, False)
    s["heroes"]["barbarian"].update(x=10, y=9)
    s["items"] = {"barbarian": list(items)}
    return s


def test_a_hero_puts_an_item_on_a_place_and_takes_it_back():
    q = with_place(wants="Red Gem")
    s = beside_the_throne(q)
    assert s["furniture"][THRONE]["place"] == "the throne's hollow" and "wants" not in str(s["furniture"][THRONE])
    t = op.turn_options(s)
    assert t["placeItem"] == [{"furniture": THRONE, "name": "the throne's hollow", "items": ["Red Gem", "Blue Gem"]}]
    place_item(s, THRONE, "Blue Gem", "barbarian")
    assert s["placed"] == {THRONE: "Blue Gem"} and s["items"]["barbarian"] == ["Red Gem"]
    assert not conditions.holds(s, {"on": THRONE}, q) and conditions.holds(s, {"notOn": THRONE}, q)
    assert conditions.holds(s, {"on": THRONE, "item": "Blue Gem"}, q)
    with pytest.raises(Illegal, match="already lies"):
        place_item(s, THRONE, "Red Gem", "barbarian")
    assert op.turn_options(s)["takeItem"] == [{"furniture": THRONE, "name": "the throne's hollow", "item": "Blue Gem"}]
    take_item(s, THRONE, "barbarian")
    place_item(s, THRONE, "Red Gem", "barbarian")
    assert conditions.holds(s, {"on": THRONE}, q) and conditions.holds(s, {"allPlaced": True}, q)
    s["heroes"]["barbarian"].update(x=3, y=17)
    with pytest.raises(Illegal, match="Stand right next to"):
        take_item(s, THRONE, "barbarian")
    assert "place_item" in REGISTRY and "take_item" in REGISTRY


def test_placing_the_right_item_plays_a_note():
    q = with_place(wants="Red Gem")
    q["letters"]["R"] = [10, 9]
    q["notes"]["R"] = {"kind": "event", "text": "The throne sinks.", "when": {"placed": THRONE}, "onlyIf": [{"on": THRONE}],
                       "do": [{"do": "openDoor", "door": DOOR}]}
    q["letters"]["W"] = [10, 10]
    q["notes"]["W"] = {"kind": "event", "text": "Wrong!", "when": {"placed": THRONE}, "onlyIf": [{"notOn": THRONE}],
                       "do": [{"do": "setFlag", "flag": "wrong"}]}
    s = beside_the_throne(q)
    assert quests.validate(q) == []
    place_item(s, THRONE, "Blue Gem", "barbarian")
    assert [p["event"] for p in check(s, q)] == ["W"] and s["flags"] == {"wrong": 1}
    take_item(s, THRONE, "barbarian")
    place_item(s, THRONE, "Red Gem", "barbarian")
    assert [p["event"] for p in check(s, q)] == ["R"]


def test_a_hidden_place_is_found_by_a_treasure_search():
    q = with_place(hidden=True)
    s = beside_the_throne(q)
    assert "place" not in s["furniture"][THRONE] and op.turn_options(s)["placeItem"] == []
    s["requests"] = [{"hero": "barbarian", "kind": "treasure", "round": 1, "x": 10, "y": 9}]
    out, _ = resolve_request(s, q, None, None, None, 9, 0, FX)
    assert out["placesFound"] == ["the throne's hollow"] and s["furniture"][THRONE]["place"] == "the throne's hollow"
    with pytest.raises(Illegal, match="does not carry"):
        place_item(s, THRONE, "Green Gem", "barbarian")
    place_item(s, THRONE, "Red Gem", "barbarian")                # wants nothing: any item is right
    assert conditions.holds(s, {"on": THRONE}, q)


def test_the_checker_reads_places():
    bad = with_place(wants="Nothing Real", hidden="yes")
    bad["notes"]["E"] = {**bad["notes"]["E"], "onlyIf": [{"on": "f2"}, {"allPlaced": False}], "when": {"placed": "f1"}}
    problems = "\n".join(quests.validate(bad))
    for expected in ("wants 'Nothing Real', which is not a card", "hidden must be true or false",
                     "on 'f2' is not furniture with a place", "allPlaced is true", "when placed 'f1' is not furniture"):
        assert expected in problems, expected
