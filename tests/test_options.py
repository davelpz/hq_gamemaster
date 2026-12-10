"""What the players may do right now (issue #7, hqgm/rules/options.py): the server works it out from game/state
and the board only draws it. These pin down each part, and that nothing hidden reaches the browser."""

from __future__ import annotations

import inspect
import json

from fastapi.testclient import TestClient
from rigs import QUEST, orc, turn_of

from hqgm.rules import equipment
from hqgm.rules import options as op
from hqgm.server import create_app


def corridor(*monsters: dict, hero: str = "barbarian", moves: int = 3) -> dict:
    """Quest 1, ``hero`` alone in the open corridor at (12, 12) (fog off), the others parked far away."""
    s = turn_of(hero, *monsters, moves=moves)
    for hid, (x, y) in zip(s["order"], [(12, 12), (0, 0), (25, 0), (0, 18)], strict=True):
        s["heroes"][hid].update(x=x, y=y)
    if hero != "barbarian":
        s["heroes"]["barbarian"].update(x=0, y=1)
        s["heroes"][hero].update(x=12, y=12)
    s.pop("seenCells", None)
    return s


def test_options_never_see_the_quest_map():
    """hero_options takes game/state only: it cannot avoid (and so give away) a monster nobody has seen."""
    assert list(inspect.signature(op.hero_options).parameters) == ["state"]


def test_the_browser_gets_options_but_no_hidden_monster(tmp_path):
    with TestClient(create_app(tmp_path / "session.json")) as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"op": "sub", "path": "game/state"})
        data = ws.receive_json()["data"]
    assert data["options"]["turn"]["hero"] == "barbarian"
    text = json.dumps(data["options"])
    hidden = [m["id"] for m in QUEST["monsters"] if m["id"] not in data.get("seenM", [])]
    assert hidden and not any(f'"{mid}"' in text for mid in hidden)


def test_move_ends_and_paths():
    s = corridor(moves=3)
    move = op.turn_options(s)["move"]
    assert "15,12" in move["ends"] and "12,15" in move["ends"] and "16,12" not in move["ends"]   # 3 squares
    path, k = [], "15,12"
    while k != "12,12":
        path.insert(0, k)
        k = move["prev"][k]
    assert path == ["13,12", "14,12", "15,12"]


def test_a_move_may_pass_a_hero_but_not_end_on_one_and_stops_at_a_monster():
    s = corridor(orc("or9", 12, 14), moves=3)
    s["heroes"]["dwarf"].update(x=13, y=12)
    move = op.turn_options(s)["move"]
    assert "13,12" not in move["ends"] and "14,12" in move["ends"]   # over the Dwarf, not onto him
    assert "12,14" not in move["ends"] and "12,15" not in move["ends"]  # the orc blocks the way south


def test_fog_keeps_moves_inside_what_the_heroes_have_explored():
    s = corridor(moves=3)
    s["seenCells"] = ["12,12", "13,12"]
    assert op.turn_options(s)["move"]["ends"] == ["13,12"]


def test_attacks_per_weapon():
    s = corridor(orc("or9", 13, 12), orc("or8", 12, 16), moves=0)
    s["heroes"]["barbarian"]["weapons"] = ["Broadsword", "Crossbow", "Dagger"]
    t = op.turn_options(s)
    assert t["near"] == ["or9", "or8"]                 # the crossbow and the dagger reach or8 from here
    assert t["attacks"]["or9"] == [{"weapon": "Broadsword", "how": "melee"}, {"weapon": "Dagger", "how": "melee"}]
    assert t["attacks"]["or8"] == [{"weapon": "Crossbow", "how": "shoot"}, {"weapon": "Dagger", "how": "throw"}]


def test_bare_hands_when_only_a_crossbow_is_carried():
    s = corridor(orc("or9", 13, 12), moves=0)
    s["heroes"]["barbarian"].update(weapons=["Crossbow"], weapon="Crossbow")
    assert op.turn_options(s)["attacks"]["or9"] == [{"weapon": "fists", "how": "fists"}]


def test_jumps_and_disarming_a_found_trap():
    s = corridor(hero="dwarf", moves=4)
    s["traps"] = {"13,12": {"x": 13, "y": 12, "kind": "pit", "sprung": False}}
    t = op.turn_options(s)
    assert {"trap": [13, 12], "to": [14, 12]} in t["jumps"]
    assert t["disarm"] == [{"x": 13, "y": 12, "kind": "pit"}]
    assert "13,12" in t["move"]["ends"] and "14,12" not in t["move"]["ends"]   # onto the trap, never through it
    s2 = corridor(hero="elf", moves=4)
    s2["traps"] = s["traps"]
    assert op.turn_options(s2)["disarm"] == []                                  # no Tool Kit, not the Dwarf


def test_no_jump_over_a_pit_with_a_hero_in_it():
    """Playtest (Quest 5, 8 Dec 2026): the Wizard stood in a sprung pit and the board offered the Barbarian a jump
    the server refused. Falling short would put two heroes in one pit, so the jump is not offered at all."""
    s = corridor(hero="dwarf", moves=4)
    s["traps"] = {"13,12": {"x": 13, "y": 12, "kind": "pit", "sprung": True}}
    s["heroes"]["elf"].update(x=13, y=12)
    assert op.turn_options(s)["jumps"] == []
    s["heroes"]["elf"].update(x=1, y=1)                                          # the pit is empty again
    assert {"trap": [13, 12], "to": [14, 12]} in op.turn_options(s)["jumps"]


def test_escorted_ally_moves_after_the_escort():
    s = corridor(moves=0)
    s["allies"] = {"ragnar": {"id": "ragnar", "name": "Sir Ragnar", "x": 12, "y": 13, "body": 2, "maxBody": 2,
                              "defend": 2, "moveDice": 1, "escort": "barbarian", "alive": True}}
    assert op.turn_options(s)["escort"] == "ragnar" and "ally" not in op.turn_options(s)
    s["turn"].update(allyRoll=2, allyLeft=2)
    t = op.turn_options(s)
    assert t["ally"]["id"] == "ragnar" and "12,15" in t["ally"]["ends"] and "move" not in t
    assert "12,12" not in t["ally"]["ends"]                  # not onto his escort


def test_no_turn_options_outside_a_hero_turn_or_while_a_defense_waits():
    s = corridor()
    s["pending"] = [{"id": "p1", "mid": "or9", "hero": "barbarian", "hits": 1}]
    assert op.turn_options(s) is None
    s = corridor()
    s.update(phase="zargon", active=None)
    assert op.hero_options(s)["turn"] is None


def test_cards_each_hero_holds():
    s = corridor()
    s["spellsUsed"] = {"wizard": ["Tempest"]}
    s["items"] = {"elf": ["Potion of Healing", "Wizard’s Cloak", "Holy Water", "Mystery Brew"]}
    o = op.hero_options(s)["heroes"]
    book = o["wizard"]["spells"]
    assert len(book) == 9 and {c["school"] for c in book} == {"Fire", "Water", "Air"}
    assert [c["name"] for c in book if c["used"]] == ["Tempest"]
    assert next(c for c in book if c["name"] == "Genie")["target"] == "any"
    assert o["barbarian"]["spells"] == []
    assert o["elf"]["items"] == [{"name": "Potion of Healing", "use": True, "target": None, "worn": False},
                                 {"name": "Wizard’s Cloak", "use": False, "target": None, "worn": False},
                                 {"name": "Holy Water", "use": True, "target": "monster", "worn": False},
                                 {"name": "Mystery Brew", "use": False, "target": None, "worn": False}]


def test_doors_vines_chests_and_treasure_searches():
    s = turn_of("barbarian", moves=0)
    s["heroes"]["barbarian"].update(x=3, y=17)
    s["heroes"]["dwarf"].update(x=3, y=16)
    s["heroes"]["dwarf"]["effects"] = [{"kind": "restrained", "src": "Creeping Grasp"}]
    s["doors"] = {"H:3:18": "closed"}
    s["furniture"] = {"ch1": {"id": "ch1", "t": "chest", "x": 4, "y": 17, "w": 1, "h": 1, "carry": True}}
    t = op.turn_options(s)
    assert t["doors"] == ["H:3:18"] and t["freeVines"] == ["dwarf"] and t["pickUp"] == ["ch1"]
    assert t["searchTreasure"] is True and t["canCast"] is False


def test_a_hero_whose_equipment_is_taken_is_offered_no_spells_items_or_weapons():
    """Quest 6 (issue #41, hqgm.rules.equipment): robbed heroes fight bare-handed, cast nothing, use nothing."""
    q = dict(QUEST, equipmentTaken={"attack": 1, "defend": 2})
    s = corridor(orc("or1", 13, 12), hero="wizard")
    equipment.take(s, q)
    s["items"]["wizard"] = ["Potion of Healing"]
    o = op.hero_options(s)
    assert o["heroes"]["wizard"]["taken"] is True and o["heroes"]["wizard"]["items"][0]["use"] is False
    assert o["turn"]["canCast"] is False
    assert o["turn"]["attacks"]["or1"] == [{"weapon": "fists", "how": "fists"}]
    equipment.give_back(s, "wizard")
    o = op.hero_options(s)
    assert o["turn"]["canCast"] is True and o["heroes"]["wizard"]["items"][0]["use"] is True


def test_worn_artifacts_are_marked_for_the_equipment_section():
    """A ring, cloak or talisman the hero may wear is ``worn`` (shown with the equipment); a potion is not, and
    a cloak the Elf carries for the Wizard is only carried."""
    s = corridor(orc("or1", 13, 12), hero="wizard")
    s["items"] = {"wizard": ["Potion of Healing", "Wizard’s Cloak", "Ring of Fortitude"], "elf": ["Wizard’s Cloak"]}
    o = op.hero_options(s)
    assert [i["worn"] for i in o["heroes"]["wizard"]["items"]] == [False, True, True]
    assert o["heroes"]["elf"]["items"][0]["worn"] is False


def test_searches_the_rules_forbid_are_greyed_out_with_the_reason():
    """Rulebook pp.15-16 (hqgm.rules.figures.search_refusal): the board gets the server's own reason."""
    s = turn_of("dwarf", orc("or1", 3, 18), moves=0)
    s["heroes"]["dwarf"].update(x=3, y=17)
    s["doors"] = {"H:3:18": "open"}
    t = op.turn_options(s)
    assert t["searchWhy"] == {"treasure": None, "secret": "A monster is in sight.", "traps": "A monster is in sight."}
    assert t["searchTreasure"] is True
    s["monsters"]["or1"].update(x=4, y=14)             # now in the room, behind the Barbarian's corner
    s["searched"] = {}
    t = op.turn_options(s)
    assert t["searchWhy"]["treasure"] == "A monster is in this room." and t["searchTreasure"] is False
    s["monsters"] = {}
    s["searched"] = {"O": ["dwarf"]}
    t = op.turn_options(s)
    assert t["searchWhy"] == {"treasure": "You have already searched this room for treasure.", "secret": None, "traps": None}
    s["heroes"]["dwarf"].update(x=3, y=18)
    assert op.turn_options(s)["searchWhy"]["treasure"] == "Search for treasure inside a room."
