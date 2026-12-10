"""Armor put on mid-quest (hqgm.rules.equipment.put_on; Dave, 10 Dec 2026).

Quest 7: the Dwarf finds Borin's Armor in the weapons room, and it went into his items, to be worn only from the
armory after the quest. Quest 6's heroes put their own armor back on mid-quest, so found armor (or a fallen
friend's) may be put on too: on the hero's own turn, without using the action, the piece it replaces going into
their items. The quest's end carries the change into the campaign.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from rigs import FX

from hqgm.actions import apply_action
from hqgm.rules import Illegal, equipment
from hqgm.rules import campaign as camp
from hqgm.rules.intents import new_game
from hqgm.rules.options import hero_options

ROOT = Path(__file__).resolve().parent.parent
Q7 = json.loads((ROOT / "data" / "quests" / "base" / "quest7.json").read_text(encoding="utf-8"))
BORIN = "Borin’s Armor"


def dwarfs_game(armor: list[str] | None = None, weapon: str = "Shortsword") -> tuple[dict, dict]:
    """Quest 7 on the Dwarf's turn, his campaign kit worn, Borin's Armor just found (in his items)."""
    c = camp.new_campaign()
    c["heroes"]["dwarf"].update(weapons=[weapon], weapon=weapon,
                                armor=["Helmet", "Shield", "Chain Mail"] if armor is None else armor)
    s = new_game(Q7)
    camp.apply_to_state(s, Q7, c)
    s["active"] = "dwarf"
    s["turn"]["hero"] = "dwarf"
    s.setdefault("items", {}).setdefault("dwarf", []).append(BORIN)
    return s, c


def item_opt(s: dict, hid: str, name: str) -> dict:
    return next(o for o in hero_options(s)["heroes"][hid]["items"] if o["name"] == name)


def test_the_dwarf_puts_on_borins_armor_mid_quest_and_keeps_it():
    s, c = dwarfs_game()
    d = s["heroes"]["dwarf"]
    assert d["defend"] == 5 and d["armorPieces"] == ["Helmet", "Shield", "Chain Mail"]
    assert item_opt(s, "dwarf", BORIN)["wear"] is True
    apply_action(s, Q7, "wear_armor", {"item": BORIN}, FX)
    assert d["defend"] == 6                                          # +2 for Borin's, -1 for the chain mail
    assert d["armorPieces"] == ["Helmet", "Shield", BORIN] and d["armor"] == f"Helmet, Shield, {BORIN}"
    assert s["items"]["dwarf"] == ["Chain Mail"] and "moveDice" not in d   # no plate mail slowness
    assert not s["turn"].get("actionDone")                         # it does not use the action
    assert "puts on" in s["log"][-1]["m"]
    camp.end_quest(c, s, Q7, "won")
    assert c["heroes"]["dwarf"]["armor"] == ["Helmet", "Shield", BORIN]
    assert c["heroes"]["dwarf"]["items"] == ["Chain Mail"]
    assert camp.hero_stats("dwarf", c["heroes"]["dwarf"])["defend"] == 6


def test_what_cannot_be_put_on():
    s, _ = dwarfs_game()
    s["items"]["dwarf"].append("Potion of Healing")
    assert equipment.wear_refusal(s, "dwarf", "Potion of Healing") == "Potion of Healing is not armor."
    assert "does not carry" in equipment.wear_refusal(s, "dwarf", "Plate Mail")
    s["items"].setdefault("wizard", []).append(BORIN)
    assert "may not use" in equipment.wear_refusal(s, "wizard", BORIN)   # Borin's Armor: not for the Wizard
    assert item_opt(s, "wizard", BORIN)["wear"] is False
    s["items"]["dwarf"].append("Helmet")                               # a second helmet: he wears one already
    assert equipment.wear_refusal(s, "dwarf", "Helmet") == "The Dwarf already wears Helmet."
    with pytest.raises(Illegal, match="Elf"):                          # only on your own turn
        apply_action(s, Q7, "wear_armor", {"item": BORIN, "hero": "elf"}, FX)


def test_no_shield_with_a_battle_axe_in_hand():
    s, _ = dwarfs_game(armor=[], weapon="Battle Axe")
    s["items"]["dwarf"].append("Shield")
    assert equipment.wear_refusal(s, "dwarf", "Shield") == "No shield with the Battle Axe."


def test_plate_mail_slows_its_wearer_only_while_worn():
    s, _ = dwarfs_game()
    s["items"]["dwarf"].append("Plate Mail")
    equipment.put_on(s, "dwarf", "Plate Mail")
    d = s["heroes"]["dwarf"]
    assert d["moveDice"] == 1 and d["defend"] == 6 and "Chain Mail" in s["items"]["dwarf"]
    equipment.put_on(s, "dwarf", BORIN)
    assert "moveDice" not in d and d["defend"] == 6 and "Plate Mail" in s["items"]["dwarf"]


def test_a_robbed_hero_cannot_put_on_armor():
    s, _ = dwarfs_game()
    s["heroes"]["dwarf"]["taken"] = {"weapons": [], "items": [], "armorPieces": ["Helmet"]}
    assert "collect their own" in equipment.wear_refusal(s, "dwarf", BORIN)
    assert equipment.kit(s, "dwarf")["armor"] == ["Helmet"]            # the cupboard's armor still goes home


def test_a_game_started_before_armor_pieces_were_recorded():
    """An old game has only the display text; the campaign's armor is kept unless something is put on."""
    s, c = dwarfs_game()
    del s["heroes"]["dwarf"]["armorPieces"]
    assert equipment.kit(s, "dwarf")["armor"] is None
    camp.end_quest(c, s, Q7, "won")
    assert c["heroes"]["dwarf"]["armor"] == ["Helmet", "Shield", "Chain Mail"]
    s, c = dwarfs_game()
    del s["heroes"]["dwarf"]["armorPieces"]
    equipment.put_on(s, "dwarf", BORIN)
    camp.end_quest(c, s, Q7, "won")
    assert c["heroes"]["dwarf"]["armor"] == ["Helmet", "Shield", BORIN]
