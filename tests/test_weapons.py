"""Ranged and thrown weapons, weapon choice per attack (Dave's rulings, 24 Nov 2026)."""

from __future__ import annotations

import pytest
from rigs import FX, QUEST, orc, ranged_state

from hqgm.rules import Illegal, combat
from hqgm.rules.intents import new_game
from hqgm.rules.options import turn_options


def test_throwing_the_wizards_only_dagger_leaves_him_bare_handed(rig):
    rig(faces=("skull",))
    s = ranged_state("wizard", 2, 15, orc("or9", 4, 17))
    combat.attack(s, "wizard", "or9", FX, "Dagger", QUEST)
    ev = s["fx"]["ev"][0]
    assert len(ev["atk"]) == 1 and ev["a"]["ranged"] is True and "or9" in s["dead"]
    assert s["heroes"]["wizard"]["weapon"] is None and s["heroes"]["wizard"]["weapons"] == []
    assert s["heroes"]["wizard"]["attack"] == 1 and s["lostItems"]["wizard"] == ["Dagger"]


def test_crossbow_shoots_what_it_sees_but_not_the_eight_squares_around(rig):
    rig(faces=("white",))
    s = ranged_state("barbarian", 1, 17, orc("or9", 4, 17), weapons=["Broadsword", "Crossbow"])
    combat.attack(s, "barbarian", "or9", FX, "Crossbow", QUEST)
    assert len(s["fx"]["ev"][0]["atk"]) == 3 and s["heroes"]["barbarian"]["weapon"] == "Crossbow"
    for mx, my in ((2, 16), (2, 17)):                     # diagonal and side: both too close
        s = ranged_state("barbarian", 1, 17, orc("or9", mx, my), weapons=["Crossbow"])
        with pytest.raises(Illegal, match="Too close"):
            combat.attack(s, "barbarian", "or9", FX, "Crossbow", QUEST)
    s = ranged_state("barbarian", 1, 17, orc("or9", 2, 17), weapons=["Crossbow"])
    s["heroes"]["barbarian"]["weapon"] = "Crossbow"
    with pytest.raises(Illegal, match="fight with 1 die"):
        combat.attack(s, "barbarian", "or9", FX, None, QUEST)
    combat.attack(s, "barbarian", "or9", FX, "fists", QUEST)                     # bare hands: 1 die
    assert len(s["fx"]["ev"][0]["atk"]) == 1


def test_switching_weapons_mid_quest_and_reach_checks(rig):
    rig(faces=("white",))
    s = ranged_state("barbarian", 1, 17, orc("or9", 2, 17), weapons=["Broadsword", "Crossbow"])
    s["heroes"]["barbarian"].update(weapon="Crossbow", attack=3)
    combat.attack(s, "barbarian", "or9", FX, "Broadsword", QUEST)                  # pick the sword back up
    assert s["heroes"]["barbarian"]["weapon"] == "Broadsword" and len(s["fx"]["ev"][0]["atk"]) == 3
    s = ranged_state("barbarian", 1, 17, orc("or9", 4, 17), weapons=["Broadsword"])
    with pytest.raises(Illegal, match="cannot reach"):
        combat.attack(s, "barbarian", "or9", FX, "Broadsword", QUEST)
    with pytest.raises(Illegal, match="does not carry"):
        combat.attack(s, "barbarian", "or9", FX, "Crossbow", QUEST)
    s = ranged_state("wizard", 3, 18, orc("or9", 3, 15))                          # behind the closed door H:3:18
    with pytest.raises(Illegal, match="cannot see"):
        combat.attack(s, "wizard", "or9", FX, "Dagger", QUEST)


def test_thrown_weapon_stays_lost_in_the_campaign():
    from hqgm.rules import campaign as camp
    c = camp.new_campaign()
    s = new_game(QUEST)
    camp.apply_to_state(s, QUEST, c)
    s["heroes"]["wizard"].update(weapon=None, weapons=[], attack=1)
    s["lostItems"] = {"wizard": ["Dagger"]}
    camp.end_quest(c, s, QUEST, "won")
    assert c["heroes"]["wizard"]["weapons"] == [] and c["heroes"]["wizard"]["weapon"] is None


def goblin(mid, x, y):
    return {"id": mid, "t": "goblin", "x": x, "y": y, "name": None, "body": 1, "maxBody": 1, "attack": 2,
            "defend": 1, "move": 10, "mind": 1}


def test_orcs_bane_attacks_an_orc_twice_and_no_more(rig):
    # The card: "You may attack twice if attacking an orc." (Dave, 11 Dec 2026: the board refused the second.)
    rig(faces=("white",))                                     # no skulls: every orc survives
    s = ranged_state("barbarian", 2, 17, orc("or1", 3, 17), orc("or2", 2, 16), goblin("go1", 1, 17),
                     weapons=["Broadsword", "Orc’s Bane"])
    combat.attack(s, "barbarian", "or1", FX, "Orc’s Bane", QUEST)
    t = s["turn"]
    assert t["actionDone"] and t["again"] == {"vs": "orc", "weapon": "Orc’s Bane"}
    opts = turn_options(s)
    assert opts["again"] and set(opts["attacks"]) == {"or1", "or2"}                   # orcs only, not the goblin
    assert all(o["weapon"] == "Orc’s Bane" for o in opts["attacks"]["or1"])
    with pytest.raises(Illegal, match="second attack must be with Orc’s Bane, at an orc"):
        combat.attack(s, "barbarian", "go1", FX, "Orc’s Bane", QUEST)
    with pytest.raises(Illegal, match="second attack"):
        combat.attack(s, "barbarian", "or2", FX, "Broadsword", QUEST)
    combat.attack(s, "barbarian", "or2", FX, "Orc’s Bane", QUEST)                   # the second attack
    assert "again" not in s["turn"] and turn_options(s)["again"] is None
    with pytest.raises(Illegal, match="already taken your action"):
        combat.attack(s, "barbarian", "or1", FX, "Orc’s Bane", QUEST)               # no third


def test_orcs_bane_against_a_goblin_or_another_sword_against_an_orc_is_one_attack(rig):
    rig(faces=("white",))
    s = ranged_state("barbarian", 2, 17, orc("or1", 3, 17), goblin("go1", 1, 17), weapons=["Broadsword", "Orc’s Bane"])
    combat.attack(s, "barbarian", "go1", FX, "Orc’s Bane", QUEST)
    assert "again" not in s["turn"] and s["turn"]["actionDone"]
    s = ranged_state("barbarian", 2, 17, orc("or1", 3, 17), weapons=["Broadsword", "Orc’s Bane"])
    combat.attack(s, "barbarian", "or1", FX, "Broadsword", QUEST)
    assert "again" not in s["turn"]


def test_the_spirit_blade_rolls_4_dice_against_undead_and_3_against_anything_else(rig):
    """Its card: "roll 3 Attack dice, or roll 4 if attacking an undead monster" (cards.json attackVs)."""
    rig(faces=("white",))
    zombie = orc("zo9", 2, 17, t="zombie", defend=3)
    s = ranged_state("barbarian", 1, 17, zombie, weapons=["Broadsword", "Spirit Blade"])
    combat.attack(s, "barbarian", "zo9", FX, "Spirit Blade", QUEST)
    assert len(s["fx"]["ev"][0]["atk"]) == 4
    s = ranged_state("barbarian", 1, 17, orc("or9", 2, 17), weapons=["Broadsword", "Spirit Blade"])
    combat.attack(s, "barbarian", "or9", FX, "Spirit Blade", QUEST)
    assert len(s["fx"]["ev"][0]["atk"]) == 3
