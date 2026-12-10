"""Game sets (data/sets.json, hqgm/sets.py; issue #66): what each set brings, what a campaign has turned on, and
that what the server offers follows the campaign's sets."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from hqgm import cards, roster, sets
from hqgm.changes import ensure_quest
from hqgm.rules import Illegal
from hqgm.rules import campaign as camp
from hqgm.server import card_files
from hqgm.store import DocStore

ROOT = Path(__file__).resolve().parents[1]


def test_every_hero_and_monster_type_belongs_to_exactly_one_set():
    heroes = json.loads((ROOT / "data" / "heroes.json").read_text(encoding="utf-8"))["heroes"]
    monsters = json.loads((ROOT / "data" / "monsters.json").read_text(encoding="utf-8"))["monsters"]
    for h in heroes:
        assert sum(h["id"] in sets.get(s)["heroes"] for s in sets.ids()) == 1, h["id"]
    for m in monsters:
        assert sum(m["id"] in sets.get(s)["monsters"] for s in sets.ids()) == 1, m["id"]
    listed = [x for s in sets.ids() for x in sets.get(s)["heroes"] + sets.get(s)["monsters"]]
    assert set(listed) == {h["id"] for h in heroes} | {m["id"] for m in monsters}     # no set names a stranger


def test_the_base_game_is_a_set_with_its_quest_book_in_data_quests_base():
    assert sets.ids()[0] == sets.BASE and sets.quest_books() == ["base"]
    assert sets.quest_file("base", 1) == ROOT / "data" / "quests" / "base" / "quest1.json"
    assert sets.quest_file("base", 1).exists()
    assert sets.quest_book_title("base") == "The Quest Book"
    assert not list((ROOT / "data" / "quests").glob("quest*.json"))      # every quest file is in a book's folder


def test_cards_in_play_follow_the_sets():
    broadsword = cards.find("Broadsword", "armory")
    bandolier = next(c for c in cards.all_cards()["armory"] if c["year"] == 2022)
    assert cards.in_play(broadsword) and cards.in_play(broadsword, ["base"])
    assert not cards.in_play(broadsword, [])
    assert not cards.in_play(bandolier) and sets.set_of_card(bandolier) is None   # expansion cards: no set yet


def test_the_board_gets_the_card_pictures_of_the_campaigns_sets():
    files = card_files(["base"])
    assert "armory/broadsword-2021" in files and "treasure/hazard-2021-2" in files
    assert not any(f.endswith("-2022") or f.endswith("-2023") for f in files)
    assert card_files([]) == []


def test_a_campaigns_sets_and_default_party():
    assert sets.enabled(None) == ["base"]
    assert sets.enabled({"questBook": "base", "heroSets": ["base"]}) == ["base"]
    assert roster.default_party() == ["barbarian", "dwarf", "elf", "wizard"]
    c = camp.new_campaign(party=["elf", "wizard"])
    assert (c["questBook"], c["heroSets"], c["party"]) == ("base", ["base"], ["elf", "wizard"])
    assert list(c["heroes"]) == ["elf", "wizard"]


def test_a_new_campaigns_choices_are_checked():
    assert camp.party_refusal("base", ["base"], ["elf", "wizard"]) is None
    assert camp.party_refusal("base", ["base"], None) is None
    assert "questBook" in camp.party_refusal("kellar", ["base"], None)
    assert "heroSets" in camp.party_refusal("base", ["nope"], None)
    assert "1 to 4" in camp.party_refusal("base", ["base"], [])
    assert "1 to 4" in camp.party_refusal("base", ["base"], ["elf", "elf"])
    assert "1 to 4" in camp.party_refusal("base", ["base"], ["elf", "wizard", "dwarf", "barbarian", "elf"])
    assert "not a hero of base" in camp.party_refusal("base", ["base"], ["elf", "ragnar"])


def test_a_quest_comes_from_the_campaigns_quest_book():
    store = DocStore()
    quest = asyncio.run(ensure_quest(store, 2))
    assert quest["name"] == "The Rescue of Sir Ragnar"                    # no campaign: the base game
    store = DocStore()
    asyncio.run(store.set("campaign", {"questBook": "nope"}))
    with pytest.raises(Illegal, match="not available"):
        asyncio.run(ensure_quest(store, 2))


def test_the_armory_sells_only_the_campaigns_sets():
    c = camp.new_campaign()
    c["heroes"]["barbarian"]["gold"] = 500
    camp.buy(c, "barbarian", "Helmet")
    with pytest.raises(Illegal, match="armory has no"):
        camp.buy(c, "barbarian", "Bandolier")                              # a 2022 card: in no set yet
