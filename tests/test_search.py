"""Searching: quest notes, Treasure deck draws, secret doors and traps."""

from __future__ import annotations

import pytest
from rigs import FX, QUEST, orc, search_state, turn_of

from hqgm import deck as deckmod
from hqgm import dice
from hqgm.actions import apply_action
from hqgm.rules import Illegal
from hqgm.rules.search import resolve_request


def test_quest_note_treasure_once_then_nothing():
    s = search_state("elf", 10, 3)                      # room E holds note D: 84 gold, once
    out, patch = resolve_request(s, QUEST, None, None, None, 9, 0, FX)
    assert out["gold"] == 84 and s["heroes"]["elf"]["gold"] == 84 and s["notesTaken"] == ["D"] and patch is None
    assert s["note"]["gold"] == 84 and s["requests"] == []
    s["requests"] = [{"hero": "dwarf", "kind": "treasure", "round": 1, "x": 10, "y": 3}]
    out, _ = resolve_request(s, QUEST, None, None, None, 10, 0, FX)
    assert out["alreadyTaken"] and s["heroes"]["dwarf"]["gold"] == 0


def test_deck_draws_gold_potion_hazard_wandering(rig):
    for card, check in [("Gold!", lambda s, o: s["heroes"]["elf"]["gold"] == 25),
                        ("Potion of Healing", lambda s, o: s["items"]["elf"] == ["Potion of Healing"]),
                        ("Hazard! (pit)", lambda s, o: s["heroes"]["elf"]["body"] == 5 and s["active"] != "elf"),
                        ("Wandering Monster", lambda s, o: s["monsters"][o["monster"]]["t"] == "orc" and s["pending"])]:
        rig(faces=("skull",))
        s = search_state("elf", 2, 16)                  # room O has no quest note
        s["active"] = "elf"
        d = {"quest": 1, "remaining": {card: 1}, "drawn": []}
        prev = dice._rng
        dice.set_rng(type("One", (), {"choice": lambda self, seq: seq[0], "randint": lambda self, a, b: 1})())
        try:
            out, patch = resolve_request(s, QUEST, d, None, None, 9, 0, FX)
        finally:
            dice.set_rng(prev)
        assert out["card"] == card and patch["drawn"][-1]["card"] == card, card
        assert check(s, out), card


def test_secret_doors_and_traps_none_in_quest_1():
    s = search_state("dwarf", 2, 16, "secret")
    out, _ = resolve_request(s, QUEST, None, None, None, 9, 0, FX)
    assert out["found"] == [] and "no secret doors" in s["note"]["text"]


def test_board_intents_for_spells_and_items(rig):
    rig(reds=(1,))
    s = turn_of("wizard", orc("or9", 4, 17))
    apply_action(s, QUEST, "cast_spell", {"spell": "Tempest", "target": "or9"}, FX)
    assert s["monsters"]["or9"]["skipRound"] == 1
    s = turn_of("elf")
    s["items"] = {"elf": ["Potion of Defense"]}
    apply_action(s, QUEST, "give_item", {"item": "Potion of Defense", "to": "dwarf"}, FX)
    assert s["items"]["dwarf"] == ["Potion of Defense"]
    s["items"]["elf"] = ["Potion of Battle"]
    with pytest.raises(Illegal, match="right after your attack roll"):
        apply_action(s, QUEST, "use_item", {"item": "Potion of Battle"}, FX)


def test_full_deck_still_works_with_draw():
    d = deckmod.new_deck(1)
    card, patch = deckmod.draw(d, "elf", 1)
    assert patch["drawn"][0]["card"] == card
