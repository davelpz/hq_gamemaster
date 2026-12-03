"""The moment of death (Dave, 3 Dec 2026): a hero who falls and can still be saved joins game/state.dying; the
board's options list each way to save them (hqgm.rules.options.death_saves) and the board asks the players. A
choice saves them or lets them fall; after that the moment has passed."""

from __future__ import annotations

import pytest
from rigs import FX, QUEST, orc, turn_of, zturn

from hqgm.actions import apply_action
from hqgm.rules import Illegal, combat, effects
from hqgm.rules import zargon as rz
from hqgm.rules.options import death_saves, hero_options


def fallen(s: dict, hid: str) -> dict:
    """Knock ``hid`` down the way a monster's blow does."""
    s["heroes"][hid]["body"] = 1
    effects.damage_hero(s, hid, 5, "A blow")
    return s


def labels(s: dict, hid: str) -> list[str]:
    return next((d["choices"] for d in death_saves(s) if d["hero"] == hid), [])


def test_a_fallen_hero_is_offered_every_way_to_be_saved():
    s = fallen(turn_of("barbarian"), "wizard")
    assert s["dying"] == ["wizard"] and not s["heroes"]["wizard"]["alive"]
    s["items"] = {"wizard": ["Potion of Healing"]}
    choices = labels(s, "wizard")
    assert [c["label"] for c in choices] == ["Drink the Potion of Healing", "Cast Water of Healing on themself"]
    assert choices[1]["args"] == {"hero": "wizard", "spell": "Water of Healing", "target": "wizard", "at_death": True}
    assert hero_options(s)["dying"][0]["hero"] == "wizard"


def test_the_wizard_can_reach_a_fallen_ally_and_the_elf_her_own_heal_body():
    s = fallen(turn_of("barbarian"), "elf")
    assert [c["label"] for c in labels(s, "elf")] == ["Cast Heal Body on themself",
                                                       "The Wizard casts Water of Healing (1 Mind)"]
    s["spellsUsed"] = {"elf": ["Heal Body"], "wizard": ["Water of Healing"]}
    assert labels(s, "elf") == [] and death_saves(s) == []          # nothing left: nothing to ask


def test_saving_from_the_board_works_off_turn_and_costs_the_wizard_a_mind_point(rig):
    rig()
    s = fallen(turn_of("barbarian"), "elf")
    mind = s["heroes"]["wizard"]["mind"]
    apply_action(s, QUEST, "cast_spell", {"hero": "wizard", "spell": "Water of Healing", "target": "elf",
                                          "at_death": True}, FX)
    assert s["heroes"]["elf"]["alive"] and s["heroes"]["elf"]["body"] == 4
    assert s["heroes"]["wizard"]["mind"] == mind - 1 and s["spellsUsed"]["wizard"] == ["Water of Healing"]
    assert death_saves(s) == [] and s["active"] == "barbarian"       # the Barbarian's turn goes on


def test_a_potion_at_the_moment_of_death(rig):
    rig(reds=(3,))
    s = fallen(turn_of("barbarian"), "dwarf")
    s["items"] = {"dwarf": ["Potion of Healing"]}
    apply_action(s, QUEST, "use_item", {"hero": "dwarf", "item": "Potion of Healing"}, FX)
    assert s["heroes"]["dwarf"]["alive"] and s["heroes"]["dwarf"]["body"] == 3


def test_letting_a_hero_fall_ends_the_moment():
    s = fallen(turn_of("barbarian"), "wizard")
    s["items"] = {"wizard": ["Potion of Healing"]}
    apply_action(s, QUEST, "let_fall", {"hero": "wizard"}, FX)
    assert death_saves(s) == [] and not s["heroes"]["wizard"]["alive"]
    assert "No one can save the Wizard" in s["log"][-1]["m"]
    with pytest.raises(Illegal, match="moment of the Wizard's death has passed"):
        apply_action(s, QUEST, "cast_spell", {"hero": "wizard", "spell": "Water of Healing", "target": "wizard",
                                              "at_death": True}, FX)
    with pytest.raises(Illegal, match="has passed"):
        apply_action(s, QUEST, "use_item", {"hero": "wizard", "item": "Potion of Healing"}, FX)
    with pytest.raises(Illegal, match="not at the moment of death"):
        apply_action(s, QUEST, "let_fall", {"hero": "wizard"}, FX)


def test_a_hero_felled_on_zargons_turn_is_dying_and_go_waits_for_the_players(rig):
    rig(faces=("skull",))                                        # 3 skulls, the Wizard's defense blocks none
    s = zturn(orc("or9", 3, 15))
    s["heroes"]["wizard"]["body"] = 1
    rz.zargon_turn(s, QUEST, [{"monster": "or9", "attack": "wizard"}], "", FX)
    combat.defend(s, None, FX)
    assert s["dying"] == ["wizard"] and not s["heroes"]["wizard"]["alive"]
    assert rz.next_step(s) == {"do": "wait", "why": "the players decide whether to save the Wizard"}
    assert "Wizard is at the moment of death" in rz.situation(s, QUEST)["summary"]
