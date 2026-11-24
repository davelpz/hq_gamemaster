"""M7: checking a transcribed quest file, and the overlay drawing."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from hqgm.quests import overlay_svg, validate

QUEST = json.loads((Path(__file__).resolve().parent.parent / "data" / "quests" / "quest1.json").read_text(encoding="utf-8"))


def test_quest_1_is_valid():
    assert validate(QUEST) == []


@pytest.mark.parametrize("break_it, expect", [
    (lambda q: q["doors"].append({"x": 2, "y": 15, "d": "V", "key": "V:2:15"}), "not on a wall"),
    (lambda q: q["doors"].append({"x": 3, "y": 4, "d": "H", "key": "H:3:5"}), "key does not match"),
    (lambda q: q["monsters"].append(dict(q["monsters"][0], id="sk9", x=0, y=0)), "solid rock"),
    (lambda q: q["monsters"].append(dict(q["monsters"][0])), "used twice"),
    (lambda q: q["monsters"].append(dict(q["monsters"][0], id="dr1", t="dragon", x=2, y=16)), "unknown type"),
    (lambda q: q["letters"].update(F=[2, 16]), "letter F has no note"),
    (lambda q: q["notes"].update(Z={"kind": "treasure", "text": "x"}), "note Z has no letter"),
    (lambda q: q["furniture"].append({"id": "f9", "t": "table", "x": 4, "y": 16, "w": 2, "h": 1}), "inside one room"),
    (lambda q: q["monsters"].append(dict(q["monsters"][0], id="sk9", x=10, y=1)), "overlaps"),
    (lambda q: q.pop("wandering"), "missing field 'wandering'"),
])
def test_mistakes_are_caught(break_it, expect):
    q = copy.deepcopy(QUEST)
    break_it(q)
    assert any(expect in p for p in validate(q)), validate(q)


def test_overlay_draws_every_piece():
    svg = overlay_svg(QUEST)
    assert svg.startswith("<svg") and svg.rstrip().endswith("</svg>")
    for m in QUEST["monsters"]:
        assert f">{m['id']}<" in svg
    assert svg.count('fill="#8b5a2b"') >= len(QUEST["doors"])


# ----- Quest 2: The Rescue of Sir Ragnar (Quest Book page 7) -----

from hqgm.rules import Illegal  # noqa: E402
from hqgm.rules import zargon as rz  # noqa: E402
from hqgm.rules.intents import new_game  # noqa: E402
from hqgm.rules.search import resolve_request  # noqa: E402

Q2 = json.loads((Path(__file__).resolve().parent.parent / "data" / "quests" / "quest2.json").read_text(encoding="utf-8"))


def test_quest_2_is_valid_and_starts_in_the_central_room():
    assert validate(Q2) == []
    s = new_game(Q2)
    assert s["board"]["name"] == "The Rescue of Sir Ragnar" and s["rooms"] == {"K": True}
    assert (s["heroes"]["barbarian"]["x"], s["heroes"]["barbarian"]["y"]) == (10, 7)
    assert "f3" in s["furniture"] and s["furniture"]["f3"]["t"] == "rack"      # the rack in the stairway room


def test_quest_2_trapped_chest_stings_once_then_is_empty():
    s = new_game(Q2)
    s["heroes"]["dwarf"].update(x=2, y=12)
    s["requests"] = [{"hero": "dwarf", "kind": "treasure", "round": 1, "x": 2, "y": 12}]
    out, _ = resolve_request(s, Q2, None, None, None, 5, 0, {"id": "s5", "ts": 0})
    assert out["trapSprung"] == {"damage": 1, "poison": True}
    assert s["heroes"]["dwarf"]["body"] == 6 and s["heroes"]["dwarf"]["poisonDamage"] == 1
    s["requests"] = [{"hero": "elf", "kind": "treasure", "round": 1, "x": 2, "y": 12}]
    out, _ = resolve_request(s, Q2, None, None, None, 6, 0, {"id": "s6", "ts": 0})
    assert "trapSprung" not in out and s["heroes"]["elf"]["body"] == 6


def test_quest_2_alarm_reveals_everything_and_opens_the_doors():
    s = new_game(Q2)
    out = rz.trigger_event(s, Q2, "X", 9, 0)
    assert len(out["revealed"]) == 21 and out["ally"]["name"] == "Sir Ragnar"
    assert all(v == "open" for v in s["doors"].values()) and len(s["doors"]) == 10
    assert "H:8:13" not in s["doors"]                                          # the secret door stays secret
    assert s["note"]["title"] == "Alarm!"
    with pytest.raises(Illegal, match="already happened"):
        rz.trigger_event(s, Q2, "X", 10, 0)
    with pytest.raises(Illegal, match="not an event"):
        rz.trigger_event(new_game(Q2), Q2, "A", 9, 0)


# ----- Quest 3: Lair of the Orc Warlord (Quest Book page 9) -----

Q3 = json.loads((Path(__file__).resolve().parent.parent / "data" / "quests" / "quest3.json").read_text(encoding="utf-8"))


def test_quest_3_is_valid_with_ulag_and_starts_in_room_e():
    assert validate(Q3) == []
    ulag = next(m for m in Q3["monsters"] if m["id"] == "ulag")
    assert (ulag["name"], ulag["move"], ulag["attack"], ulag["defend"], ulag["body"], ulag["mind"]) == ("Ulag", 10, 4, 5, 2, 3)
    s = new_game(Q3)
    assert s["rooms"] == {"E": True} and (s["heroes"]["wizard"]["x"], s["heroes"]["wizard"]["y"]) == (10, 2)


def test_quest_3_staff_from_the_armory_is_a_weapon_the_finder_can_use_and_keep():
    from hqgm.rules import campaign as camp
    s = new_game(Q3)
    s["heroes"]["elf"].update(x=2, y=3)
    s["requests"] = [{"hero": "elf", "kind": "treasure", "round": 1, "x": 2, "y": 3}]
    out, _ = resolve_request(s, Q3, None, None, None, 5, 0, {"id": "s5", "ts": 0})
    assert out["items"] == ["Staff"] and s["heroes"]["elf"]["weapons"] == ["Shortsword", "Staff"]
    assert "Staff" not in (s.get("items") or {}).get("elf", [])
    c = camp.new_campaign(Q3)
    camp.end_quest(c, s, Q3, "won")
    assert c["heroes"]["elf"]["weapons"] == ["Shortsword", "Staff"]
