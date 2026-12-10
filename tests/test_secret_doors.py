"""Secret doors (playtest, Dave, 28 Nov 2026): once a search finds one, it opens like any other door.

Quest 2's secret door H:8:13 joins room N (above) and room P (below). The Wizard found it, but the Dwarf
standing beside it could not open it: the server only looked for doors in the quest's ``doors`` list.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hqgm.rules import Illegal
from hqgm.rules import zargon as rz
from hqgm.rules.intents import new_game, open_door
from hqgm.rules.reveal import reveal_room
from hqgm.rules.search import resolve_request

ROOT = Path(__file__).resolve().parent.parent
Q2 = json.loads((ROOT / "data" / "quests" / "base" / "quest2.json").read_text(encoding="utf-8"))
SECRET = "H:8:13"


def dwarf_beside_the_secret_door() -> dict:
    s = new_game(Q2)
    s["active"] = "dwarf"
    s["turn"].update(hero="dwarf", moveRoll=6, moveLeft=6)
    s["heroes"]["dwarf"].update(x=8, y=13)             # room P, just below the secret door
    return s


def test_a_found_secret_door_opens_and_reveals_the_room_behind_it():
    s = dwarf_beside_the_secret_door()
    s["doors"][SECRET] = "closed"                      # what a successful search leaves
    open_door(s, Q2, SECRET, "dwarf")
    assert s["doors"][SECRET] == "open"
    assert s["rooms"].get("N") and s["rooms"].get("P")


def test_a_secret_door_not_yet_found_cannot_be_opened_from_the_board():
    s = dwarf_beside_the_secret_door()
    assert SECRET not in s["doors"]
    with pytest.raises(Illegal, match="No known door"):
        open_door(s, Q2, SECRET, "dwarf")


def test_zargon_may_set_a_secret_door_with_gm_adjust():
    s = new_game(Q2)
    rz.gm_adjust(s, Q2, {"doors": {SECRET: "open"}}, "A ruling.")
    assert s["doors"][SECRET] == "open"


# ----- found secret doors are marked, for the 3D board's stone door -----

def test_a_search_marks_the_secret_door_it_finds():
    s = dwarf_beside_the_secret_door()
    reveal_room(s, Q2, "P")
    s["requests"] = [{"hero": "dwarf", "kind": "secret", "round": 1, "x": 8, "y": 13}]
    out, _ = resolve_request(s, Q2, None, None, None, 7, 0, {"id": "s1", "ts": 0})
    assert out["found"] == [SECRET] and s["doors"][SECRET] == "closed" and s["secretFound"] == [SECRET]


def test_zargon_revealing_a_secret_door_by_hand_marks_it_but_not_an_ordinary_door():
    s = new_game(Q2)
    plain = Q2["doors"][0]["key"]
    rz.gm_adjust(s, Q2, {"doors": {SECRET: "closed", plain: "open"}}, "A ruling.")
    assert s["secretFound"] == [SECRET]
    rz.gm_adjust(s, Q2, {"doors": {SECRET: "open"}}, "Again.")
    assert s["secretFound"] == [SECRET] and s["doors"][SECRET] == "open"


def test_a_new_game_has_no_found_secret_doors_to_give_away():
    assert not new_game(Q2).get("secretFound")
