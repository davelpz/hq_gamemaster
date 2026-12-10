"""Fog of war (Dave, 24 Nov 2026): game/state.seenCells lists the corridor squares the heroes have seen."""

from __future__ import annotations

import json
from pathlib import Path

from hqgm.board import H, W, reg
from hqgm.rules.intents import new_game, step
from hqgm.rules.reveal import reveal_all, visible_corridor

ROOT = Path(__file__).resolve().parent.parent
Q1 = json.loads((ROOT / "data" / "quests" / "base" / "quest1.json").read_text(encoding="utf-8"))
Q2 = json.loads((ROOT / "data" / "quests" / "base" / "quest2.json").read_text(encoding="utf-8"))


def test_the_start_sees_only_the_stairway_room_no_corridor():
    s = new_game(Q1)
    assert s["rooms"] == {"O": True} and s["seenCells"] == []       # room O's door is closed


def test_corridor_squares_in_sight_are_remembered_and_never_rock():
    s = new_game(Q1)
    s["doors"]["H:3:18"] = "open"
    s["turn"].update(moveRoll=6, moveLeft=6)
    s["heroes"]["barbarian"].update(x=3, y=17)
    step(s, Q1, (3, 18))
    seen = set(s["seenCells"])
    in_sight = {k for k in visible_corridor(s, Q1, 3, 18) if not reg(*map(int, k.split(",")))}
    assert "3,18" in seen and seen == in_sight
    assert not seen & set(Q1["rock"])
    before = list(s["seenCells"])
    step(s, Q1, (4, 18))
    assert s["seenCells"][:len(before)] == before                  # kept, only ever added to


def test_the_quest_2_alarm_lifts_all_the_fog():
    s = new_game(Q2)
    reveal_all(s, Q2, open_doors=True)
    corridor = {f"{x},{y}" for y in range(H) for x in range(W) if not reg(x, y)} - set(Q2["rock"])
    assert set(s["seenCells"]) == corridor
