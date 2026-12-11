"""The stairway in the fog of war (Dave, 10 Dec 2026): a quest that starts the heroes away from the stairway
(Quests 6 and 9) keeps it hidden, from the explored squares and from the browser, until a hero has seen it."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from hqgm import migrations
from hqgm.board import cell_key, reg
from hqgm.rules import STATE_SCHEMA
from hqgm.rules.intents import new_game
from hqgm.rules.reveal import explored, reveal_room, stairs_hidden
from hqgm.server import browser_view
from hqgm.store import Doc

BASE = Path(__file__).resolve().parents[1] / "data" / "quests" / "base"
Q1, Q6, Q9 = (json.loads((BASE / f"quest{n}.json").read_text(encoding="utf-8")) for n in (1, 6, 9))


def stair_squares(q: dict) -> set[str]:
    st = q["stairs"]
    return {cell_key(st["x"] + dx, st["y"] + dy) for dx in (0, 1) for dy in (0, 1)}


def sent(state: dict) -> dict:
    """game/state as a browser gets it."""
    out = browser_view("game/state", Doc(data=state, version=1))
    assert out is not None
    return out


def test_a_quest_that_starts_on_the_stairs_shows_them():
    s = new_game(Q1)
    assert not stairs_hidden(s)
    assert stair_squares(Q1) <= (explored(s) or set())
    assert sent(s)["board"]["stairs"] == Q1["stairs"]


def test_quests_6_and_9_hide_the_stairway_from_the_fog_and_from_the_browser():
    for q in (Q6, Q9):
        s = new_game(q)
        assert stairs_hidden(s), q["id"]
        assert not stair_squares(q) & (explored(s) or set())
        assert "stairs" not in sent(s)["board"]
        assert s["board"]["stairs"] == q["stairs"]          # the rules (and Claude) still know where it is


def test_the_stairway_shows_once_its_room_is_seen():
    s = new_game(Q9)
    st = Q9["stairs"]
    reveal_room(s, Q9, reg(st["x"], st["y"]))             # room D, the stairway's room (opened from outside)
    assert not stairs_hidden(s)
    assert stair_squares(Q9) <= (explored(s) or set())
    assert sent(s)["board"]["stairs"] == st


def test_a_quest_9_game_in_progress_hides_the_stairway_when_it_loads():
    s = new_game(Q9)
    del s["board"]["stairsHidden"]
    s["schemaVersion"] = STATE_SCHEMA - 1
    migrations.upgrade(s, Q9, migrations.STATE_STEPS, STATE_SCHEMA)
    assert stairs_hidden(s)
    q1 = new_game(Q1)
    q1["schemaVersion"] = STATE_SCHEMA - 1
    before = copy.deepcopy(q1["board"])
    migrations.upgrade(q1, Q1, migrations.STATE_STEPS, STATE_SCHEMA)
    assert q1["board"] == before                          # a quest that starts on the stairs is left alone
