"""How a figure strikes on the 3D board (issue #195): the ``swing`` style an attack event carries for the attacker, from
the weapon card in hand (data/cards.json) or the monster's type (data/monsters.json). A look only: no rule reads it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from rigs import FX, QUEST, orc, ranged_state

from hqgm import cards, roster
from hqgm.rules import combat

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("weapon, swing", [("Broadsword", "chop"), ("Shortsword", "slash"), ("Staff", "thrust"),
                                           ("Battle Axe", "chop")])
def test_a_heros_attack_carries_the_swing_of_the_weapon_in_hand(rig, weapon, swing):
    rig(faces=("white",))
    s = ranged_state("barbarian", 1, 17, orc("or9", 2, 17), weapons=[weapon])
    s["heroes"]["barbarian"]["weapon"] = weapon
    combat.attack(s, "barbarian", "or9", FX, None, QUEST)
    assert s["fx"]["ev"][0]["a"]["swing"] == swing


def test_bare_hands_and_a_shot_carry_no_swing(rig):
    rig(faces=("white",))
    s = ranged_state("barbarian", 1, 17, orc("or9", 2, 17), weapons=[])
    s["heroes"]["barbarian"]["weapon"] = None
    combat.attack(s, "barbarian", "or9", FX, None, QUEST)
    assert "swing" not in s["fx"]["ev"][0]["a"]                  # the board then slashes
    s = ranged_state("barbarian", 1, 17, orc("or9", 4, 17), weapons=["Crossbow"])
    combat.attack(s, "barbarian", "or9", FX, "Crossbow", QUEST)
    a = s["fx"]["ev"][0]["a"]
    assert a["ranged"] is True and "swing" not in a


def test_a_monsters_attack_carries_its_types_swing(rig):
    rig(faces=("white",))
    s = ranged_state("barbarian", 1, 17, orc("or9", 2, 17, t="skeleton"))
    combat.attack_now(s, "or9", "barbarian", FX)
    assert s["fx"]["ev"][-1]["type"] == "mattack" and s["fx"]["ev"][-1]["a"]["swing"] == "thrust"


def test_every_swing_in_the_data_is_one_of_the_three():
    for c in cards.all_cards()["armory"] + cards.all_cards()["artifacts"]:
        if c.get("slot") == "weapon" and not c.get("ranged"):
            assert c.get("swing") in roster.SWINGS, c["name"]      # every melee weapon says how it strikes
        else:
            assert "swing" not in c, c["name"]
    raw = json.loads((ROOT / "data" / "monsters.json").read_text(encoding="utf-8"))
    for m in raw["monsters"]:
        assert m.get("swing") in roster.SWINGS, m["id"]
        assert roster.monster_swing(m["id"]) == m["swing"]
    assert roster.monster_swing("no-such-monster") is None


def test_a_thrown_weapon_says_so_and_a_crossbow_does_not(rig):
    """Phase 2: the 3D board throws a dagger or handaxe and shoots a crossbow (``thrown`` on the attacker)."""
    rig(faces=("white",))
    s = ranged_state("wizard", 2, 15, orc("or9", 4, 17))
    combat.attack(s, "wizard", "or9", FX, "Dagger", QUEST)
    assert s["fx"]["ev"][0]["a"] == {"k": "h", "id": "wizard", "x": 2, "y": 15, "ranged": True, "thrown": True}
    s = ranged_state("barbarian", 1, 17, orc("or9", 4, 17), weapons=["Crossbow"])
    combat.attack(s, "barbarian", "or9", FX, "Crossbow", QUEST)
    assert "thrown" not in s["fx"]["ev"][0]["a"]


def test_a_hero_spell_carries_its_school_and_a_dread_spell_none(rig):
    """Phase 2: the cast glow takes the school's colour (data/cards.json); Zargon's Dread spells have no school."""
    from rigs import turn_of, zturn

    from hqgm.rules.spells import cast_dread_spell, cast_hero_spell
    rig(reds=(6, 5))
    s = turn_of("wizard", orc("or9", 4, 17, body=3, maxBody=3))
    cast_hero_spell(s, QUEST, "wizard", "Ball of Flame", "or9", FX)
    assert s["fx"]["ev"][0]["school"] == "Fire"
    s = turn_of("wizard", orc("or9", 4, 17))
    cast_hero_spell(s, QUEST, "wizard", "Swift Wind", "barbarian", FX)
    assert s["fx"]["ev"][0]["school"] == "Air"
    rig(reds=(1,))
    s = zturn(orc("or9", 4, 17))
    cast_dread_spell(s, QUEST, "or9", "Fear", "wizard", FX)
    assert s["fx"]["ev"][0]["type"] == "spell" and "school" not in s["fx"]["ev"][0]
