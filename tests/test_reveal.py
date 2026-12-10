"""Server-side geometry and reveals must match what the artifact board did.

The golden file was recorded by running the original board.js reveal code in Node on Quest 1
(tests/golden/gen_quest1_reveal.js): a fresh reveal from every square a hero can stand on, every door
opened from both sides, and 4000 random line-of-sight checks with random doors and figures.
The named tests below spell out the Quest 1 situations from the milestone in readable form.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hqgm.rules.geometry import can_melee, los
from hqgm.rules.reveal import all_blocked, open_door_reveal, reveal_from, visible_corridor

ROOT = Path(__file__).resolve().parent.parent
QUEST = json.loads((ROOT / "data" / "quests" / "base" / "quest1.json").read_text(encoding="utf-8"))
GOLDEN = json.loads((ROOT / "tests" / "golden" / "quest1_reveal.json").read_text(encoding="utf-8"))


def fresh() -> dict:
    return {"heroes": {}, "monsters": {}, "furniture": {}, "blocked": {}, "doors": {}, "rooms": {}, "seenM": [], "log": []}


def snap(s: dict) -> dict:
    """Same summary the generator recorded."""
    return {
        "rooms": sorted(s["rooms"]), "doors": sorted([k, v] for k, v in s["doors"].items()),
        "blocked": sorted(s["blocked"]), "furniture": sorted(s["furniture"]),
        "monsters": sorted([m["id"], m["x"], m["y"]] for m in s["monsters"].values()),
        "seenM": s["seenM"], "log": [e["m"] for e in s["log"]],
    }


def strip(case: dict, *keys: str) -> dict:
    return {k: v for k, v in case.items() if k not in keys}


@pytest.mark.parametrize("case", GOLDEN["from"], ids=lambda c: f"at{c['at'][0]},{c['at'][1]}")
def test_reveal_from_matches_board_js(case):
    s = fresh()
    reveal_from(s, QUEST, *case["at"])
    assert snap(s) == strip(case, "at")


@pytest.mark.parametrize("case", GOLDEN["doors"], ids=lambda c: f"{c['key']}-from{c['viewer'][0]},{c['viewer'][1]}")
def test_open_door_matches_board_js(case):
    s = fresh()
    open_door_reveal(s, QUEST, case["key"], tuple(case["viewer"]))
    assert snap(s) == strip(case, "key", "viewer")


def test_line_of_sight_matches_board_js():
    blocked = all_blocked(QUEST)
    every_door = [d["key"] for d in QUEST["doors"]]
    mismatches = []
    for c in GOLDEN["los"]:
        doors = {k: ("open" if k in c["open"] else "closed") for k in every_door}
        figures = {f"{x},{y}" for x, y in c["figures"]} if c["figures"] is not None else None
        if los(doors, blocked, *c["a"], *c["b"], figures=figures) != c["result"]:
            mismatches.append(c)
    assert not mismatches, mismatches[:3]


# ----- the Quest 1 situations named in the milestone, readable on their own -----

def test_stairway_room_reveal():
    """The heroes start on the stairs in room O: the room, its furniture and its door show, nothing else."""
    s = fresh()
    reveal_from(s, QUEST, QUEST["stairs"]["x"], QUEST["stairs"]["y"])
    assert list(s["rooms"]) == ["O"]
    assert s["doors"] == {"H:3:18": "closed"}
    assert s["monsters"] == {}


def test_opening_the_stairway_door_h_3_18():
    """From inside room O the open door H:3:18 shows only a narrow cone of the corridor. Stepping out
    onto the corridor shows its length: the next door H:7:18 and the blocked square at (14,18)."""
    s = fresh()
    reveal_from(s, QUEST, 3, 17)
    assert visible_corridor(s, QUEST, 3, 17) == {"3,17"}
    open_door_reveal(s, QUEST, "H:3:18", (3, 17))
    assert s["doors"] == {"H:3:18": "open"}
    assert visible_corridor(s, QUEST, 3, 17) == {"3,17", "2,18", "3,18", "4,18"}
    reveal_from(s, QUEST, 3, 18)
    assert s["doors"] == {"H:3:18": "open", "H:7:18": "closed"}
    assert s["blocked"] == {"b4": {"id": "b4", "x": 14, "y": 18}}


def test_corridor_sightlines_stop_at_walls_and_closed_doors():
    doors: dict[str, str] = {}
    blocked = all_blocked(QUEST)
    assert los(doors, blocked, 0, 18, 12, 18)            # straight along the bottom corridor
    assert not los(doors, blocked, 0, 18, 2, 16)         # into room O through its closed door
    assert los({"H:3:18": "open"}, blocked, 3, 18, 3, 15)  # through the open door
    assert can_melee({"H:3:18": "open"}, 3, 17, 3, 18)
    assert not can_melee({}, 3, 17, 3, 18)
