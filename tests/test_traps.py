"""M7: traps on the map (rulebook p.16-20): springing, pits in combat, searching, jumping, disarming."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from hqgm import dice
from hqgm.actions import apply_action
from hqgm.quests import validate
from hqgm.rules import Illegal, traps
from hqgm.rules.figures import blocked_squares
from hqgm.rules.intents import hero_end_turn, new_game, step, undo_move
from hqgm.rules.search import resolve_request

ROOT = Path(__file__).resolve().parent.parent
Q1 = json.loads((ROOT / "data" / "quests" / "base" / "quest1.json").read_text(encoding="utf-8"))
Q2 = json.loads((ROOT / "data" / "quests" / "base" / "quest2.json").read_text(encoding="utf-8"))
Q4 = json.loads((ROOT / "data" / "quests" / "base" / "quest4.json").read_text(encoding="utf-8"))
FX = {"id": "s7", "ts": 0}

# Room O of Quest 1 (the stairway room, x 1-4, y 14-17, no monsters) with three traps added.
QT = copy.deepcopy(Q1)
QT["traps"] = [{"x": 3, "y": 15, "kind": "pit"}, {"x": 3, "y": 16, "kind": "spear"}, {"x": 4, "y": 16, "kind": "block"}]


class Script:
    """Combat dice show ``faces`` in order (then white); red dice show 6."""

    def __init__(self, *faces: str):
        self.faces = list(faces)

    def choice(self, seq):
        return self.faces.pop(0) if self.faces else "white"

    def randint(self, a, b):
        return 6


@pytest.fixture
def rolls():
    prev = dice.set_rng(Script())
    yield lambda *faces: dice.set_rng(Script(*faces))
    dice.set_rng(prev)


def game(at=(3, 14), move=6, quest=QT):
    """The Barbarian's turn, standing at ``at`` with ``move`` squares to go; the others out of the way."""
    s = new_game(quest)
    s["heroes"]["barbarian"].update(x=at[0], y=at[1])
    s["turn"].update(moveRoll=move, moveLeft=move, sx=at[0], sy=at[1])
    return s


# ----- springing -----

def test_a_hidden_pit_costs_1_body_ends_the_turn_and_stays_open(rolls):
    rolls()
    s = game()
    assert "traps" not in s                                   # hidden traps never reach the board
    step(s, QT, (3, 15), fx=FX)
    b = s["heroes"]["barbarian"]
    assert b["body"] == 7 and (b["x"], b["y"]) == (3, 15)
    assert s["traps"]["3,15"] == {"x": 3, "y": 15, "kind": "pit", "sprung": True}
    assert s["active"] == "dwarf" and s["note"]["title"] == "A pit!"


def test_in_a_pit_one_fewer_die_heroes_never_below_1_monsters_can_reach_0():
    s = game()
    s["traps"] = {"3,15": {"x": 3, "y": 15, "kind": "pit", "sprung": True}}
    hero, mon = {"x": 3, "y": 15}, {"x": 3, "y": 15}
    assert traps.hero_dice(s, hero, 3) == 2 and traps.hero_dice(s, hero, 1) == 1
    assert traps.monster_dice(s, mon, 1) == 0
    assert traps.hero_dice(s, {"x": 2, "y": 15}, 3) == 3


def test_attacking_from_a_pit_rolls_one_die_fewer(rolls):
    rolls("skull", "skull", "skull")
    s = game(at=(3, 15))
    s["traps"] = {"3,15": {"x": 3, "y": 15, "kind": "pit", "sprung": True}}
    s["monsters"] = {"or9": {"id": "or9", "t": "orc", "x": 4, "y": 15, "name": None, "body": 1, "maxBody": 1,
                             "attack": 3, "defend": 2, "move": 8, "mind": 2}}
    apply_action(s, QT, "attack", {"hero": "barbarian", "monster": "or9"}, FX)
    assert len(s["dice"]["combat"]) == 2                     # Broadsword 3 dice, 2 in the pit


def test_a_spear_dodged_lets_the_hero_carry_on_and_is_spent(rolls):
    rolls("white")
    s = game(at=(3, 17))
    step(s, QT, (3, 16), fx=FX)
    assert s["active"] == "barbarian" and s["turn"]["moveLeft"] == 5 and s["heroes"]["barbarian"]["body"] == 8
    assert "3,16" in s["trapsGone"] and "3,16" not in (s.get("traps") or {})
    with pytest.raises(Illegal, match="cannot be taken back"):
        undo_move(s)


def test_a_spear_that_hits_costs_1_body_and_ends_the_turn(rolls):
    rolls("skull")
    s = game(at=(3, 17))
    step(s, QT, (3, 16), fx=FX)
    assert s["heroes"]["barbarian"]["body"] == 7 and s["active"] == "dwarf"


def test_a_falling_block_hurts_then_the_hero_must_step_off_and_the_square_is_rubble(rolls):
    rolls("skull", "white", "skull")
    s = game(at=(4, 17))
    step(s, QT, (4, 16), fx=FX)
    assert s["heroes"]["barbarian"]["body"] == 6 and s["turn"]["leaveBlock"] == "4,16"
    with pytest.raises(Illegal, match="step off the rubble"):
        hero_end_turn(s)
    step(s, QT, (4, 15), last=True, fx=FX)                    # ahead, onto a free square: the turn ends
    assert s["active"] == "dwarf"
    assert "4,16" in blocked_squares(s, QT)                    # monsters cannot pass either
    s2 = game(at=(4, 17))
    s2["traps"] = s["traps"]
    with pytest.raises(Illegal, match="fallen rubble"):
        step(s2, QT, (4, 16))


def test_a_hero_who_falls_on_their_own_turn_passes_play_to_the_next_hero(rolls):
    rolls()
    s = game()
    s["heroes"]["barbarian"]["body"] = 1
    step(s, QT, (3, 15), fx=FX)
    assert not s["heroes"]["barbarian"]["alive"] and s["active"] == "dwarf" and s["phase"] == "heroes"


def test_monsters_do_not_spring_hidden_traps():
    from hqgm.rules import zargon as rz
    s = new_game(QT)
    s.update(phase="zargon", active=None, turn=None, zargonDone=False)
    s["monsters"] = {"or9": {"id": "or9", "t": "orc", "x": 3, "y": 17, "name": None, "body": 1, "maxBody": 1,
                             "attack": 3, "defend": 2, "move": 8, "mind": 2}}
    s["seenM"] = ["or9"]
    rz.zargon_turn(s, QT, [{"monster": "or9", "to": [3, 16]}], "", {"id": "z1", "ts": 0})
    assert (s["monsters"]["or9"]["x"], s["monsters"]["or9"]["y"]) == (3, 16) and not s.get("traps")


# ----- searching, jumping, disarming -----

def test_a_search_for_traps_shows_every_trap_in_the_room_unsprung():
    s = game()
    s["requests"] = [{"hero": "barbarian", "kind": "traps", "round": 1, "x": 3, "y": 14}]
    out, _ = resolve_request(s, QT, None, None, None, 5, 0, FX)
    assert {k: t["kind"] for k, t in s["traps"].items()} == {"3,15": "pit", "3,16": "spear", "4,16": "block"}
    assert not any(t["sprung"] for t in s["traps"].values()) and len(out["found"]) == 3


def test_jumping_a_found_pit(rolls):
    rolls("black")
    s = game()
    s["traps"] = {"3,15": {"x": 3, "y": 15, "kind": "pit", "sprung": False}}
    with pytest.raises(Illegal, match="another side"):
        apply_action(s, QT, "jump", {"trap": [3, 15], "to": [3, 14]}, FX)
    apply_action(s, QT, "jump", {"trap": [3, 15], "to": [4, 15]}, FX)
    b = s["heroes"]["barbarian"]
    assert (b["x"], b["y"]) == (4, 15) and s["turn"]["moveLeft"] == 4 and b["body"] == 8
    s["turn"]["moveLeft"] = 1
    with pytest.raises(Illegal, match="2 squares"):
        apply_action(s, QT, "jump", {"trap": [3, 15], "to": [3, 14]}, FX)


def test_a_failed_jump_springs_the_trap_under_the_hero(rolls):
    rolls("skull")
    s = game()
    s["traps"] = {"3,15": {"x": 3, "y": 15, "kind": "pit", "sprung": False}}
    apply_action(s, QT, "jump", {"trap": [3, 15], "to": [3, 16]}, FX)
    assert s["traps"]["3,15"]["sprung"] and s["heroes"]["barbarian"]["body"] == 7 and s["active"] == "dwarf"
    assert (s["heroes"]["barbarian"]["x"], s["heroes"]["barbarian"]["y"]) == (3, 15)


def test_falling_short_of_an_open_pit_shows_a_scroll(rolls):
    """Quest 5 playtest (8 Dec 2026): the Dwarf fell short of an open pit and the board stayed silent: no scroll,
    so no call-out. Falling into an open pit is a trap scroll like springing one."""
    rolls("skull")
    s = game()
    s["traps"] = {"3,15": {"x": 3, "y": 15, "kind": "pit", "sprung": True}}
    apply_action(s, QT, "jump", {"trap": [3, 15], "to": [3, 16]}, FX)
    assert s["heroes"]["barbarian"]["body"] == 7 and s["active"] == "dwarf"
    assert s["note"]["kind"] == "trap" and s["note"]["title"] == "A pit!" and s["note"]["hero"] == "barbarian"
    assert "falls short and tumbles into the pit, losing 1 Body Point." in s["note"]["text"]


def test_the_dwarf_disarms_unless_a_black_shield(rolls):
    rolls("skull")                                             # a skull is fine for the Dwarf
    s = game()
    s["active"] = "dwarf"
    s["turn"]["hero"] = "dwarf"
    s["heroes"]["dwarf"].update(x=3, y=14)
    s["heroes"]["barbarian"].update(x=1, y=17)
    s["traps"] = {"3,15": {"x": 3, "y": 15, "kind": "pit", "sprung": False}}
    apply_action(s, QT, "disarm", {"trap": [3, 15]}, FX)
    d = s["heroes"]["dwarf"]
    assert (d["x"], d["y"]) == (3, 15) and "3,15" in s["trapsGone"] and not s["traps"]
    assert s["turn"]["actionDone"] and s["turn"]["moveLeft"] == 5     # may carry on moving
    step(s, QT, (3, 14), fx=FX)                                # the square is an ordinary one again


def test_disarming_needs_the_dwarf_or_a_tool_kit_and_a_skull_springs_it(rolls):
    s = game()
    s["traps"] = {"3,15": {"x": 3, "y": 15, "kind": "pit", "sprung": False}}
    with pytest.raises(Illegal, match="Tool Kit"):
        apply_action(s, QT, "disarm", {"trap": [3, 15]}, FX)
    s["items"] = {"barbarian": ["Tool Kit"]}
    rolls("skull")
    apply_action(s, QT, "disarm", {"trap": [3, 15]}, FX)
    assert s["traps"]["3,15"]["sprung"] and s["heroes"]["barbarian"]["body"] == 7 and s["active"] == "dwarf"


def test_quest_2_chest_trap_found_first_does_not_spring_and_can_be_disarmed(rolls):
    s = new_game(Q2)
    s["heroes"]["dwarf"].update(x=2, y=12)
    s["requests"] = [{"hero": "dwarf", "kind": "traps", "round": 1, "x": 2, "y": 12}]
    resolve_request(s, Q2, None, None, None, 5, 0, FX)
    assert s["traps"]["2,13"] == {"x": 2, "y": 13, "kind": "chest", "sprung": False, "furniture": "f4"}
    s2 = copy.deepcopy(s)
    s2["requests"] = [{"hero": "dwarf", "kind": "treasure", "round": 1, "x": 2, "y": 12}]
    out, _ = resolve_request(s2, Q2, None, None, None, 6, 0, FX)
    assert "trapSprung" not in out and s2["heroes"]["dwarf"]["body"] == 7
    rolls("white")
    s["active"] = "dwarf"
    s["turn"]["hero"] = "dwarf"
    apply_action(s, Q2, "disarm", {"trap": [2, 13]}, FX)
    assert "A" in s["trapsDisarmed"] and not s["traps"] and (s["heroes"]["dwarf"]["x"], s["heroes"]["dwarf"]["y"]) == (2, 12)


def test_quest_traps_are_checked_by_the_validator():
    assert validate(Q2) == [] and validate(Q4) == []
    q = copy.deepcopy(Q1)
    q["traps"] = [{"x": 3, "y": 15, "kind": "trapdoor"}]
    assert any("kind must be pit, spear, block or tripwire" in p for p in validate(q))
    q["traps"] = [{"x": 3, "y": 15, "kind": "needle", "note": "A"}]
    assert any("chest trap must sit on" in p for p in validate(q))
