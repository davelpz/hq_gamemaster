"""Equipment taken until found (issue #41, hqgm/rules/equipment.py), standing in for Quest 6: the heroes start
robbed in a cell, fight with 1 Attack and 2 Defend dice, cast no spells and use no items; a treasure search in
the cupboard's room finds the kit, and each hero collects theirs by entering that room. Built on Quest 1, with
its room R (note B, the chest) as the cupboard room."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from rigs import FX, orc

from hqgm import quests, roster
from hqgm.actions import apply_action
from hqgm.rules import Illegal, events
from hqgm.rules import campaign as camp
from hqgm.rules.intents import new_game
from hqgm.rules.items import use_item
from hqgm.rules.options import death_saves, hero_options, turn_options
from hqgm.rules.search import resolve_request
from hqgm.rules.spells import cast_hero_spell

ROOT = Path(__file__).resolve().parent.parent
Q1 = json.loads((ROOT / "data" / "quests" / "base" / "quest1.json").read_text(encoding="utf-8"))


def robbed_quest() -> dict:
    q = copy.deepcopy(Q1)
    q["equipmentTaken"] = {"attack": 1, "defend": 2}
    q["start"] = [[5, 14], [6, 14], [5, 15], [6, 15]]          # room P stands in for Grak's cell
    q["notes"]["B"] = {"kind": "treasure", "once": True, "text": "The heroes' equipment is in the cupboard.",
                       "do": [{"do": "findEquipment"}]}
    return q


Q = robbed_quest()


def kitted_campaign() -> dict:
    c = camp.new_campaign()
    c["heroes"]["barbarian"].update(weapons=["Broadsword"], weapon="Broadsword", armor=["Chain Mail", "Helmet"],
                                    items=["Ring of Fortitude", "Potion of Healing"])
    return c


def started(campaign: dict | None = None) -> dict:
    s = new_game(Q)
    if campaign:
        camp.apply_to_state(s, Q, campaign)
    return s


def search_at(s: dict, hero: str, x: int, y: int) -> dict:
    s["active"] = hero
    s["turn"]["hero"] = hero
    s["heroes"][hero].update(x=x, y=y)
    s["requests"] = [{"hero": hero, "kind": "treasure", "round": 1, "x": x, "y": y}]
    out, _ = resolve_request(s, Q, None, None, None, 5, 0, FX)
    return out


# ----- the start: robbed -----

def test_every_hero_starts_with_bare_dice_and_no_kit():
    s = started(kitted_campaign())
    b = s["heroes"]["barbarian"]
    assert (b["attack"], b["defend"], b["weapon"], b["weapons"], b["armor"]) == (1, 2, None, [], None)
    assert s["items"]["barbarian"] == []
    assert b["maxBody"] == 8 and b["body"] == 8                   # the Ring of Fortitude is in the cupboard too
    assert b["taken"]["weapons"] == ["Broadsword"] and b["taken"]["items"] == ["Ring of Fortitude", "Potion of Healing"]
    kit = camp.hero_stats("barbarian", kitted_campaign()["heroes"]["barbarian"])
    assert b["taken"]["defend"] == kit["defend"] > 2 and b["taken"]["maxBody"] == kit["maxBody"] == 9
    assert all(h["attack"] == 1 and h["defend"] == 2 and h.get("taken") for h in s["heroes"].values())


def test_without_a_campaign_the_starter_weapons_are_taken_too():
    s = started()
    assert s["heroes"]["dwarf"]["weapon"] is None
    assert s["heroes"]["dwarf"]["taken"]["weapon"] == roster.hero("dwarf")["weapon"]


def test_other_quests_leave_the_kit_alone():
    s = new_game(Q1)
    camp.apply_to_state(s, Q1, kitted_campaign())
    assert s["heroes"]["barbarian"]["weapon"] == "Broadsword" and "taken" not in s["heroes"]["barbarian"]


def test_no_spells_and_no_items_while_robbed():
    s = started(kitted_campaign())
    s["active"] = "wizard"
    s["turn"]["hero"] = "wizard"
    with pytest.raises(Illegal, match="cannot cast spells until they collect"):
        cast_hero_spell(s, Q, "wizard", "Courage", "wizard", FX)
    s["items"]["barbarian"].append("Potion of Strength")           # found on the way: still no equipment
    with pytest.raises(Illegal, match="cannot use any equipment"):
        use_item(s, Q, "barbarian", "Potion of Strength", None, 5, 0)


def test_the_board_offers_no_spells_items_or_weapons():
    s = started(kitted_campaign())
    s["items"]["barbarian"].append("Potion of Strength")
    opts = hero_options(s)
    assert opts["heroes"]["barbarian"]["taken"] is True
    assert [i["use"] for i in opts["heroes"]["barbarian"]["items"]] == [False]
    s["active"] = "wizard"
    s["turn"]["hero"] = "wizard"
    assert turn_options(s)["canCast"] is False
    s["active"], s["turn"]["hero"] = "barbarian", "barbarian"
    s["monsters"] = {"or1": orc("or1", 5, 13)}
    assert turn_options(s)["attacks"]["or1"] == [{"weapon": "fists", "how": "fists", "dice": 1}]


def test_no_saves_at_the_moment_of_death_without_equipment():
    s = started(kitted_campaign())
    s["heroes"]["barbarian"].update(body=0, alive=False)
    s["dying"] = ["barbarian"]
    assert death_saves(s) == []                                    # no potion, and the Wizard has no spells


def test_a_robbed_hero_attacks_with_one_die_and_defends_with_two(rig):
    rig(faces=["skull"] * 3)
    s = started(kitted_campaign())
    s["monsters"] = {"or1": orc("or1", 5, 13, defend=0)}
    s["seenM"] = ["or1"]
    apply_action(s, Q, "attack", {"monster": "or1"}, FX)
    assert s["dice"]["combat"] == ["skull"]


# ----- finding it -----

def test_searching_the_cupboard_room_finds_it_and_the_searcher_collects_at_once():
    s = started(kitted_campaign())
    out = search_at(s, "barbarian", 17, 15)
    assert out["effects"][0]["collected"] == ["barbarian"] and s["equipmentRoom"] == "R"
    b = s["heroes"]["barbarian"]
    kit = camp.hero_stats("barbarian", kitted_campaign()["heroes"]["barbarian"])
    assert "taken" not in b and b["weapon"] == "Broadsword" and (b["attack"], b["defend"]) == (kit["attack"], kit["defend"])
    assert b["maxBody"] == 9 and b["body"] == 9                    # the Ring of Fortitude's point comes back
    assert s["items"]["barbarian"] == ["Ring of Fortitude", "Potion of Healing"]
    assert all(h.get("taken") for hid, h in s["heroes"].items() if hid != "barbarian")


def test_each_other_hero_collects_theirs_on_entering_the_room():
    s = started(kitted_campaign())
    search_at(s, "barbarian", 17, 15)
    s["heroes"]["wizard"].update(x=13, y=14)                       # in the corridor, not yet in
    events.check(s, Q, FX, 5, 0)
    assert s["heroes"]["wizard"].get("taken")
    s["heroes"]["wizard"].update(x=17, y=14)                       # in room R
    events.check(s, Q, FX, 5, 0)
    w = s["heroes"]["wizard"]
    assert "taken" not in w and w["weapon"] == "Dagger"
    s["active"], s["turn"]["hero"] = "wizard", "wizard"
    cast_hero_spell(s, Q, "wizard", "Courage", "wizard", FX)       # the magical powers are back


def test_a_search_elsewhere_does_not_find_it_and_a_second_search_finds_nothing():
    s = started(kitted_campaign())
    s["heroes"]["barbarian"].update(x=17, y=15)                    # standing in the room before it is found
    events.check(s, Q, FX, 5, 0)
    assert s["heroes"]["barbarian"].get("taken")
    search_at(s, "dwarf", 17, 15)
    assert "taken" not in s["heroes"]["barbarian"] and "taken" not in s["heroes"]["dwarf"]
    out = search_at(s, "elf", 17, 16)
    assert out.get("alreadyTaken") and "effects" not in out


def test_wounds_stay_and_things_found_on_the_way_are_kept():
    s = started(kitted_campaign())
    b = s["heroes"]["barbarian"]
    b["body"] = 5
    s["items"]["barbarian"].append("Potion of Strength")
    b["weapons"] = ["Staff"]                                       # picked up in the dungeon
    search_at(s, "barbarian", 17, 15)
    assert b["body"] == 6 and b["maxBody"] == 9
    assert s["items"]["barbarian"] == ["Ring of Fortitude", "Potion of Healing", "Potion of Strength"]
    assert b["weapons"] == ["Broadsword", "Staff"] and b["weapon"] == "Broadsword"


# ----- the end of the quest -----

def test_equipment_never_collected_still_goes_home():
    c = kitted_campaign()
    s = started(c)
    s["items"]["barbarian"].append("Potion of Strength")
    camp.end_quest(c, s, Q, "won")
    ch = c["heroes"]["barbarian"]
    assert ch["weapons"] == ["Broadsword"] and ch["weapon"] == "Broadsword"
    assert ch["items"] == ["Ring of Fortitude", "Potion of Healing", "Potion of Strength"]
    assert ch["armor"] == ["Chain Mail", "Helmet"]


def test_the_armory_gives_everything_back():
    c = kitted_campaign()
    s = started(c)
    camp.to_armory(s, Q, c)
    b = s["heroes"]["barbarian"]
    assert "taken" not in b and b["weapon"] == "Broadsword" and s["items"]["barbarian"][0] == "Ring of Fortitude"


# ----- the quest file -----

def test_the_quest_checker_knows_equipment_taken():
    assert quests.validate(Q) == []
    q = copy.deepcopy(Q)
    q["notes"]["B"]["do"] = []
    q["equipmentTaken"] = {"attack": 0, "spells": False}
    errors = "\n".join(quests.validate(q))
    assert "no note finds the equipment again" in errors and 'equipmentTaken must be {"attack"' in errors
    q = copy.deepcopy(Q)
    q["letters"]["Z"] = [13, 13]                                   # a corridor square
    q["notes"]["Z"] = {"kind": "event", "text": "Here.", "do": [{"do": "findEquipment"}]}
    assert any("findEquipment needs the letter in a room" in e for e in quests.validate(q))


# ----- artifacts picked up mid-quest are worn at once (Grak's cloak) -----

CLOAK = "Wizard’s Cloak"


def test_an_artifact_picked_up_mid_quest_is_worn_at_once_and_comes_off_when_given_away():
    s = new_game(Q1)
    camp.apply_to_state(s, Q1, camp.new_campaign())
    w, e = s["heroes"]["wizard"], s["heroes"]["elf"]
    before = w["defend"]
    s["items"].setdefault("wizard", []).append(CLOAK)               # a note's give, as Grak's death in Quest 6
    events.check(s, Q1, FX, 5, 0)
    assert w["defend"] == before + 1 and w["worn"] == {"defend": 1}
    events.check(s, Q1, FX, 5, 0)
    assert w["defend"] == before + 1                                 # counted once
    s["items"]["wizard"].remove(CLOAK)
    s["items"].setdefault("elf", []).append(CLOAK)                  # only the wizard can wear it
    elf_defend = e["defend"]
    events.check(s, Q1, FX, 5, 0)
    assert w["defend"] == before and e["defend"] == elf_defend


def test_a_ring_of_fortitude_picked_up_adds_a_body_point_and_taking_it_off_keeps_wounds():
    s = new_game(Q1)
    camp.apply_to_state(s, Q1, camp.new_campaign())
    b = s["heroes"]["barbarian"]
    b["body"] = 6
    s["items"].setdefault("barbarian", []).append("Ring of Fortitude")
    events.check(s, Q1, FX, 5, 0)
    assert (b["body"], b["maxBody"]) == (7, 9)
    b["body"] = 9
    s["items"]["barbarian"].remove("Ring of Fortitude")
    events.check(s, Q1, FX, 5, 0)
    assert (b["body"], b["maxBody"]) == (8, 8)


def test_bonuses_counted_at_the_start_are_not_counted_again():
    c = kitted_campaign()                                            # the Barbarian carries a Ring of Fortitude
    s = new_game(Q1)
    camp.apply_to_state(s, Q1, c)
    events.check(s, Q1, FX, 5, 0)
    assert s["heroes"]["barbarian"]["maxBody"] == 9
    s["heroes"]["barbarian"].pop("worn")                             # a save from before worn existed
    events.check(s, Q1, FX, 5, 0)
    assert s["heroes"]["barbarian"]["maxBody"] == 9


def test_a_robbed_hero_wears_an_artifact_found_on_the_way_only_after_collecting():
    s = started(kitted_campaign())
    w = s["heroes"]["wizard"]
    s["items"]["wizard"].append(CLOAK)
    events.check(s, Q, FX, 5, 0)
    assert w["defend"] == 2
    kit_defend = w["taken"]["defend"]
    w.update(x=17, y=14)
    s["equipmentRoom"] = "R"
    events.check(s, Q, FX, 5, 0)
    assert "taken" not in w and w["defend"] == kit_defend + 1 and CLOAK in s["items"]["wizard"]
