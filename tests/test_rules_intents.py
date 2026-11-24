"""Server-side intents: new game, one hero step, opening a door. Pure functions over dicts."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from hqgm.rules import Illegal
from hqgm.rules.intents import hidden_blocker, new_game, open_door, step

QUEST = json.loads((Path(__file__).resolve().parent.parent / "data" / "quests" / "quest1.json").read_text(encoding="utf-8"))


def game(moves: int = 0, at: tuple[int, int] | None = None) -> dict:
    s = new_game(QUEST)
    s["turn"].update(moveRoll=moves or None, moveLeft=moves)
    if at:
        s["heroes"]["barbarian"].update(x=at[0], y=at[1])
    return s


def test_new_game_matches_the_old_board_start():
    s = new_game(QUEST, prev_rev=12)
    st = QUEST["stairs"]
    assert [(h["x"], h["y"]) for h in s["heroes"].values()] == [
        (st["x"], st["y"]), (st["x"] + 1, st["y"]), (st["x"], st["y"] + 1), (st["x"] + 1, st["y"] + 1)]
    assert s["heroes"]["wizard"]["body"] == QUEST["heroStats"]["wizard"]["body"] == s["heroes"]["wizard"]["maxBody"]
    assert s["rev"] == 12 and s["round"] == 1 and s["turn"]["hero"] == "barbarian"
    assert s["rooms"] == {"O": True} and s["notesTaken"] == []
    assert s["log"][0]["m"].startswith("Quest 1: The Trial.")
    assert "heroStats" not in s["board"] and "doors" not in s["board"]


def test_step_spends_movement_and_reveals():
    s = game(moves=3, at=(3, 17))
    s["doors"]["H:3:18"] = "open"
    step(s, QUEST, (3, 18))
    assert (s["heroes"]["barbarian"]["x"], s["heroes"]["barbarian"]["y"]) == (3, 18)
    assert s["turn"]["moveLeft"] == 2 and s["turn"]["moved"]
    assert "H:7:18" in s["doors"]        # the corridor came into view


@pytest.mark.parametrize("to, why", [
    ((3, 18), "closed door"),            # H:3:18 is still closed
    ((5, 17), "wall"),                   # room O's east wall
    ((3, 16), "diagonal"),
])
def test_step_refuses_walls_doors_and_diagonals(to, why):
    s = game(moves=3, at=(4, 17))
    if to == (3, 18):
        s["heroes"]["barbarian"].update(x=3, y=17)
    before = copy.deepcopy(s)
    with pytest.raises(Illegal):
        step(s, QUEST, to)
    assert s["heroes"] == before["heroes"], why


def test_step_without_movement_or_out_of_turn_is_refused():
    with pytest.raises(Illegal, match="Roll to move"):
        step(game(), QUEST, (2, 14))
    s = game(moves=2)
    s["phase"] = "zargon"
    with pytest.raises(Illegal, match="not a hero's turn"):
        step(s, QUEST, (2, 14))


def test_hidden_monster_and_blocked_square_still_stop_a_hero():
    s = game()
    sk = next(m for m in QUEST["monsters"] if m["id"] == "sk1")
    assert hidden_blocker(s, QUEST, sk["x"], sk["y"]) == "a monster"        # not revealed, still there
    b = QUEST["blocked"][0]
    assert hidden_blocker(s, QUEST, b["x"], b["y"]) == "a blocked square"
    rock = QUEST["rock"][0].split(",")
    assert hidden_blocker(s, QUEST, int(rock[0]), int(rock[1])) == "solid rock"
    s["seenM"].append("sk1")                                                 # seen, then killed: gone
    assert hidden_blocker(s, QUEST, sk["x"], sk["y"]) is None


def test_open_door_needs_the_hero_next_to_a_known_door():
    s = game(at=(2, 15))
    with pytest.raises(Illegal, match="Stand next to the door"):
        open_door(s, QUEST, "H:3:18")
    with pytest.raises(Illegal, match="No known door"):
        open_door(s, QUEST, "H:7:18")
    with pytest.raises(Illegal, match="no door"):
        open_door(s, QUEST, "V:1:1")
    s["heroes"]["barbarian"].update(x=3, y=17)
    open_door(s, QUEST, "H:3:18")
    assert s["doors"]["H:3:18"] == "open" and s["log"][-1]["m"] == "Barbarian opens a door."
    with pytest.raises(Illegal, match="already open"):
        open_door(s, QUEST, "H:3:18")


def test_zargon_can_open_any_door_without_turn_checks():
    """Genie spell: Claude opens a door the heroes have not found; the room beyond is revealed."""
    s = game()
    s["phase"], s["active"] = "zargon", None
    d = QUEST["doors"][0]
    open_door(s, QUEST, d["key"], check_turn=False)
    assert s["doors"][d["key"]] == "open"
