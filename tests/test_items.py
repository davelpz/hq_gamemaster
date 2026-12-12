"""Potions, artifacts and armory items used or given during a quest."""

from __future__ import annotations

import pytest
from rigs import FX, QUEST, orc, turn_of

from hqgm.actions import apply_action
from hqgm.rules import Illegal, combat, effects
from hqgm.rules.items import give_item, use_item


def test_potions(rig):
    rig(reds=(4,))
    s = turn_of("barbarian")
    s["items"] = {"elf": ["Potion of Healing", "Potion of Strength"]}
    s["heroes"]["elf"].update(body=0, alive=False)
    with pytest.raises(Illegal, match="Only a Potion of Healing"):
        use_item(s, QUEST, "elf", "Potion of Strength", None, 9, 0)
    use_item(s, QUEST, "elf", "Potion of Healing", None, 9, 0)          # at the moment of death, any phase
    assert s["heroes"]["elf"]["alive"] and s["heroes"]["elf"]["body"] == 4
    assert s["itemsUsed"]["elf"] == ["Potion of Healing"] and s["reveal"]["card"] == "Potion of Healing"
    use_item(s, QUEST, "elf", "Potion of Strength", None, 9, 0)
    assert effects.get(s["heroes"]["elf"], "attackDice")[0]["n"] == 2


def test_heroic_brew_gives_two_attacks(rig):
    rig(faces=("white",))
    s = turn_of("barbarian", orc("or9", 1, 16, body=3, maxBody=3))
    s["heroes"]["barbarian"].update(x=1, y=17)
    s["items"] = {"barbarian": ["Heroic Brew"]}
    use_item(s, QUEST, "barbarian", "Heroic Brew", None, 9, 0)
    combat.attack(s, "barbarian", "or9", FX)
    assert not s["turn"]["actionDone"]
    combat.attack(s, "barbarian", "or9", FX)
    assert s["turn"]["actionDone"]


def test_holy_water_and_give(rig):
    s = turn_of("dwarf", {"id": "sk9", "t": "skeleton", "x": 3, "y": 14, "name": None, "body": 1, "maxBody": 1,
                          "attack": 2, "defend": 2, "move": 6, "mind": 0})
    s["items"] = {"dwarf": ["Holy Water", "Potion of Defense"]}
    use_item(s, QUEST, "dwarf", "Holy Water", "sk9", 9, 0)
    assert "sk9" in s["dead"] and s["turn"]["actionDone"]
    give_item(s, "dwarf", "wizard", "Potion of Defense")
    assert s["items"]["wizard"] == ["Potion of Defense"] and s["items"]["dwarf"] == []
    with pytest.raises(Illegal, match="giver's own turn"):
        give_item(s, "wizard", "elf", "Potion of Defense")


def test_passive_items_are_not_used():
    s = turn_of("barbarian")
    s["items"] = {"barbarian": ["Talisman of Lore"]}
    with pytest.raises(Illegal, match="works all the time"):
        use_item(s, QUEST, "barbarian", "Talisman of Lore", None, 9, 0)


def test_potion_of_battle_rerolls_between_the_attack_roll_and_the_defense(rig):
    s = turn_of("barbarian", orc("or9", 1, 16, body=3, maxBody=3))
    s["heroes"]["barbarian"].update(x=1, y=17)
    s["items"] = {"barbarian": ["Potion of Battle"]}
    rig(faces=("white",))
    combat.attack(s, "barbarian", "or9", FX)                      # 3 blanks: the attack waits for the choice
    assert s["turn"]["attackRoll"]["atk"] == ["white"] * 3 and "fx" not in s
    with pytest.raises(Illegal, match="Finish the attack"):
        apply_action(s, QUEST, "end_turn", {}, FX)
    other = turn_of("barbarian")
    other["items"] = {"barbarian": ["Potion of Battle"]}
    with pytest.raises(Illegal, match="right after your attack roll"):     # no attack roll waiting
        use_item(other, QUEST, "barbarian", "Potion of Battle", None, 9, 0)
    rig(faces=("skull", "skull", "skull", "white", "white"))   # the reroll: 3 skulls; the orc rolls 2 whites
    apply_action(s, QUEST, "finish_attack", {"reroll": True}, FX)
    assert s["fx"]["ev"][0]["atk"] == ["skull"] * 3 and "or9" in s["dead"]
    assert s["itemsUsed"]["barbarian"] == ["Potion of Battle"] and s["turn"]["actionDone"]
    assert "attackRoll" not in s["turn"]


def test_keeping_the_roll_keeps_the_potion(rig):
    s = turn_of("barbarian", orc("or9", 1, 16, body=3, maxBody=3))
    s["heroes"]["barbarian"].update(x=1, y=17)
    s["items"] = {"barbarian": ["Potion of Battle"]}
    rig(faces=("skull",))
    combat.attack(s, "barbarian", "or9", FX)
    apply_action(s, QUEST, "finish_attack", {"reroll": False}, FX)
    assert s["items"]["barbarian"] == ["Potion of Battle"] and s["fx"]["ev"][0]["hits"] == 3


def test_venom_antidote_heals_only_counted_poison_damage():
    s = turn_of("barbarian")
    s["items"] = {"elf": ["Venom Antidote", "Venom Antidote"]}
    with pytest.raises(Illegal, match="has none"):
        use_item(s, QUEST, "elf", "Venom Antidote", None, 9, 0)
    s["heroes"]["elf"].update(body=2, poisonDamage=3)
    use_item(s, QUEST, "elf", "Venom Antidote", None, 9, 0)
    assert s["heroes"]["elf"]["body"] == 4 and s["heroes"]["elf"]["poisonDamage"] == 1


def test_a_weapon_given_is_ready_to_fight_with():
    """Dave, 4 Dec 2026: the Dwarf gave the Wizard a Staff and it sat in his items, useless in a fight."""
    s = turn_of("dwarf")
    s["items"] = {"dwarf": ["Staff", "Broadsword"]}
    s["heroes"]["wizard"].update(weapons=[], weapon=None)
    give_item(s, "dwarf", "wizard", "Staff")
    assert s["heroes"]["wizard"]["weapons"] == ["Staff"] and s["heroes"]["wizard"]["weapon"] == "Staff"
    assert s["heroes"]["wizard"]["attack"] == 1 and s["heroes"]["wizard"]["diagonal"] is True
    assert "wizard" not in s["items"] or "Staff" not in s["items"]["wizard"]
    give_item(s, "dwarf", "wizard", "Broadsword")                 # not for the Wizard: carried as an item
    assert s["items"]["wizard"] == ["Broadsword"] and s["heroes"]["wizard"]["weapons"] == ["Staff"]


def test_a_hero_gives_away_a_weapon_they_carry():
    """Dave, 12 Dec 2026: the Barbarian found the Wizard's Staff (Quest 12), which only the Wizard can use, and
    nothing could pass it on. Weapons are given like items, on the giver's own turn."""
    s = turn_of("barbarian")
    b = s["heroes"]["barbarian"]
    b.update(weapons=["Broadsword", "Wizard\u2019s Staff"], weapon="Broadsword", attack=3)
    s["heroes"]["wizard"].update(weapons=["Dagger"], weapon="Dagger", attack=1)
    apply_action(s, QUEST, "give_item", {"item": "Wizard\u2019s Staff", "to": "wizard"}, FX)
    assert b["weapons"] == ["Broadsword"] and b["weapon"] == "Broadsword" and b["attack"] == 3
    w = s["heroes"]["wizard"]
    assert w["weapons"] == ["Dagger", "Wizard\u2019s Staff"] and w["weapon"] == "Dagger"   # ready, not yet in hand
    assert not s["turn"].get("actionDone")                                                 # giving is free


def test_giving_the_weapon_in_hand_takes_up_the_next_or_bare_hands():
    s = turn_of("barbarian")
    b = s["heroes"]["barbarian"]
    b.update(weapons=["Broadsword", "Dagger"], weapon="Broadsword", attack=3)
    give_item(s, "barbarian", "dwarf", "Broadsword")
    assert b["weapons"] == ["Dagger"] and b["weapon"] == "Dagger" and b["attack"] == 1
    give_item(s, "barbarian", "dwarf", "Dagger")
    assert b["weapons"] == [] and b["weapon"] is None and b["attack"] == 1                 # bare hands: 1 die
    assert s["heroes"]["dwarf"]["weapons"][-2:] == ["Broadsword", "Dagger"]
    with pytest.raises(Illegal, match="does not carry"):
        give_item(s, "barbarian", "dwarf", "Broadsword")
