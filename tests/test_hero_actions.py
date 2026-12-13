"""The hero actions (hqgm.rules.intents): new game, stepping, doors, and what every other action refuses.
Pure functions over dicts."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from hqgm import roster
from hqgm.rules import Illegal, combat, turns
from hqgm.rules.figures import blocker_at as hidden_blocker
from hqgm.rules.intents import adjust_body, hero_end_turn, new_game, open_door, request, roll_move, step, undo_move

QUEST = json.loads((Path(__file__).resolve().parents[1] / "data" / "quests" / "base" / "quest1.json").read_text(encoding="utf-8"))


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
    assert s["heroes"]["wizard"]["body"] == roster.hero("wizard")["body"] == s["heroes"]["wizard"]["maxBody"]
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


# ----- M4: the rest of the hero actions. The golden game (test_golden_game.py) checks what they do;
# these check what they refuse, which a bot that only makes legal moves never tries. -----

FX = {"id": "s1", "ts": 0}


def with_monster(s: dict, x: int, y: int) -> dict:
    s["monsters"]["sk1"] = {"id": "sk1", "t": "skeleton", "x": x, "y": y, "name": None, "body": 1, "maxBody": 1,
                            "attack": 2, "defend": 2, "move": 6, "mind": 0}
    return s


def test_attack_needs_an_adjacent_monster_without_a_wall_between():
    s = with_monster(game(at=(3, 17)), 3, 18)            # just outside the closed door H:3:18
    with pytest.raises(Illegal, match="Move next to"):
        combat.attack(s, "barbarian", "sk1", FX)
    with pytest.raises(Illegal, match="no such monster"):
        combat.attack(s, "barbarian", "go9", FX)


def test_request_rules():
    s = game(at=(0, 18))                                 # corridor, not a room
    with pytest.raises(Illegal, match="inside a room"):
        request(s, "treasure", quest=QUEST)
    with pytest.raises(Illegal, match="casts no spells"):
        request(s, "spell", quest=QUEST)
    with pytest.raises(Illegal, match="Unknown request"):
        request(s, "dance", quest=QUEST)
    request(s, "other", quest=QUEST)                                  # a question does not use the action
    assert not s["turn"]["actionDone"]
    request(s, "secret", quest=QUEST)
    assert s["turn"]["actionDone"]
    with pytest.raises(Illegal, match="already taken"):
        request(s, "traps", quest=QUEST)


def test_a_move_cannot_end_on_another_hero_but_may_pass_over_one():
    s = game(moves=4, at=(3, 15))
    s["heroes"]["dwarf"].update(x=3, y=16)
    with pytest.raises(Illegal, match="end on another hero"):
        step(s, QUEST, (3, 16), last=True)
    step(s, QUEST, (3, 16))                              # passing over is fine
    step(s, QUEST, (3, 17), last=True)


def test_after_acting_the_move_goes_on_until_the_roll_is_spent():
    """Dave, 12 Dec 2026: Karl searched, rolled 6, walked 2 squares to a door and lost the other 4. With the action
    taken there is nothing to split the move around, so the end of one click does not end the move."""
    s = game(moves=6, at=(3, 15))
    s["turn"]["actionDone"] = True
    step(s, QUEST, (3, 16), last=True)
    assert s["turn"]["moveLeft"] == 5
    step(s, QUEST, (3, 17), last=True)                    # a second click walks on
    assert s["turn"]["moveLeft"] == 4


def test_moving_then_acting_still_ends_the_move():
    s = game(moves=6, at=(3, 15))
    step(s, QUEST, (3, 16), last=True)
    turns.finish_action(s)
    assert s["turn"]["moveLeft"] == 0


def test_undo_and_roll_limits():
    s = game()
    roll_move(s)
    with pytest.raises(Illegal, match="already rolled"):
        roll_move(s)
    with pytest.raises(Illegal, match="Nothing to take back"):
        undo_move(s)


def test_no_hero_actions_while_a_defense_is_waiting():
    s = game(moves=3)
    s["pending"] = [{"id": "p1", "mid": "sk1", "hero": "barbarian", "hits": 1}]
    for fn in (lambda: roll_move(s), lambda: hero_end_turn(s), lambda: request(s, "other", quest=QUEST),
               lambda: step(s, QUEST, (2, 14))):
        with pytest.raises(Illegal, match="Roll defense"):
            fn()


def test_adjust_body_by_hand_can_fell_the_active_hero_and_pass_the_turn():
    s = game()
    s["heroes"]["barbarian"]["body"] = 1
    adjust_body(s, "barbarian", -1)
    assert not s["heroes"]["barbarian"]["alive"] and s["active"] == "dwarf"
    adjust_body(s, "barbarian", +1)
    assert s["heroes"]["barbarian"]["alive"] and s["heroes"]["barbarian"]["body"] == 1
    with pytest.raises(Illegal):
        adjust_body(s, "barbarian", 5)


def test_settle_starts_the_round_only_when_zargon_is_done_and_no_defense_waits():
    s = game()
    s.update(phase="zargon", active=None, turn=None, zargonDone=True,
             pending=[{"id": "p1", "mid": "sk1", "hero": "elf", "hits": 1}])
    assert not turns.settle(s)
    s["pending"] = []
    assert turns.settle(s) and s["round"] == 2 and s["active"] == "barbarian" and s["dice"] is None
    assert not turns.settle(s)                           # heroes' phase: nothing to do
