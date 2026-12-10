"""M7: the campaign between quests (rulebook p.13 and p.22): carry-over, dead heroes, the armory, equipment stats."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hqgm import roster
from hqgm.rules import Illegal
from hqgm.rules import campaign as camp
from hqgm.rules.geometry import can_melee_diagonal
from hqgm.rules.intents import new_game
from hqgm.server import create_app

ROOT = Path(__file__).resolve().parent.parent
QUEST = json.loads((ROOT / "data" / "quests" / "base" / "quest1.json").read_text(encoding="utf-8"))


def played_state(**heroes) -> dict:
    s = new_game(QUEST)
    for hid, kw in heroes.items():
        s["heroes"][hid].update(kw)
    return s


# ----- equipment stats -----

def test_starting_kit_matches_the_character_cards():
    c = camp.new_campaign()
    for hid in ("barbarian", "dwarf", "elf", "wizard"):
        st = camp.hero_stats(hid, c["heroes"][hid])
        base = roster.hero(hid)
        assert (st["attack"], st["defend"], st["body"], st["mind"], st["weapon"]) == \
               (base["attack"], base["defend"], base["body"], base["mind"], base["weapon"])


def test_armor_artifacts_plate_mail_and_long_weapons():
    ch = {"weapons": ["Broadsword", "Staff"], "weapon": "Broadsword", "armor": ["Plate Mail", "Helmet", "Shield"],
          "items": ["Ring of Fortitude", "Talisman of Lore"], "gold": 0}
    st = camp.hero_stats("barbarian", ch)
    assert st["defend"] == 2 + 2 + 1 + 1 and st["body"] == 9 and st["mind"] == 3 and st["moveDice"] == 1
    ch["weapon"] = "Staff"                                  # no shield with the Staff; the Staff reaches diagonally
    st = camp.hero_stats("barbarian", ch)
    assert st["attack"] == 1 and st["defend"] == 5 and st["diagonal"] is True
    ch["weapon"] = None                                     # Rust took the sword: 1 die
    assert camp.hero_stats("barbarian", ch)["attack"] == 1
    assert camp.hero_stats("wizard", {"weapon": "Dagger", "weapons": ["Dagger"], "armor": [],
                                             "items": ["Wizard’s Cloak"]})["defend"] == 3


def test_diagonal_reach_respects_the_corner_rule():
    assert can_melee_diagonal({}, 2, 15, 3, 16)             # open room
    assert not can_melee_diagonal({}, 4, 17, 5, 18)         # room O's corner: both ways around are walled


# ----- the armory -----

def test_buying_checks_gold_hero_and_slot():
    c = camp.new_campaign()
    c["heroes"]["barbarian"]["gold"] = 300
    assert "buys Helmet for 125 gold (175 left)" in camp.buy(c, "barbarian", "Helmet")
    with pytest.raises(Illegal, match="already wears"):
        camp.buy(c, "barbarian", "Helmet")
    with pytest.raises(Illegal, match="costs 850"):
        camp.buy(c, "barbarian", "Plate Mail")
    c["heroes"]["wizard"]["gold"] = 1000
    with pytest.raises(Illegal, match="may not use"):
        camp.buy(c, "wizard", "Battle Axe")
    camp.buy(c, "wizard", "Staff")
    camp.equip(c, "wizard", "Staff")
    assert c["heroes"]["wizard"]["weapon"] == "Staff" and c["heroes"]["wizard"]["weapons"] == ["Dagger", "Staff"]
    camp.buy(c, "wizard", "Potion of Speed")                # misc: carried in items
    assert c["heroes"]["wizard"]["items"] == ["Potion of Speed"]


# ----- end of quest -----

def test_gold_and_treasure_carry_over_and_spells_reset():
    c = camp.new_campaign()
    s = played_state(dwarf={"gold": 170}, elf={"gold": 84})
    s["items"] = {"barbarian": ["Potion of Healing"]}
    s["itemsUsed"] = {"elf": ["Potion of Strength"]}
    s["spellsUsed"] = {"wizard": ["Courage"]}
    out = camp.end_quest(c, s, QUEST, "won", reward_each=50)
    assert c["heroes"]["dwarf"]["gold"] == 220 and c["heroes"]["elf"]["gold"] == 134
    assert c["heroes"]["barbarian"]["items"] == ["Potion of Healing"] and c["completed"] == [1]
    assert out["outcome"] == "won"
    nxt = new_game(QUEST)
    camp.apply_to_state(nxt, QUEST, c)
    assert nxt["heroes"]["dwarf"]["gold"] == 220 and nxt["items"]["barbarian"] == ["Potion of Healing"]
    assert "spellsUsed" not in nxt or not nxt["spellsUsed"]
    assert camp.carried_treasure(c) == {"Potion of Healing": 1}


def test_a_dead_heros_things_go_to_a_friend_or_to_the_monsters():
    c = camp.new_campaign()
    s = played_state(elf={"alive": False, "body": 0, "gold": 84}, wizard={"alive": False, "body": 0, "gold": 10})
    s["items"] = {"elf": ["Potion of Healing"], "wizard": ["Wand of Magic"]}
    out = camp.end_quest(c, s, QUEST, "won", give={"elf": "dwarf"})
    assert c["heroes"]["dwarf"]["gold"] == 84 and "Shortsword" in c["heroes"]["dwarf"]["items"]
    assert "Potion of Healing" in c["heroes"]["dwarf"]["items"]
    assert c["heroes"]["elf"] == camp.fresh_hero("elf") and c["heroes"]["wizard"]["gold"] == 0
    assert c["lostArtifacts"] == ["Wand of Magic"] and out["heroes"]["wizard"]["artifactsToReturn"] == ["Wand of Magic"]
    with pytest.raises(Illegal, match="not a living hero"):
        camp.end_quest(camp.new_campaign(), played_state(elf={"alive": False}), QUEST, "won", give={"elf": "elf"})


def test_rusted_sword_stays_gone():
    c = camp.new_campaign()
    s = played_state(dwarf={"weapons": [], "weapon": None, "attack": 1})    # Rust takes it off the list too
    s["lostItems"] = {"dwarf": ["Shortsword"]}
    camp.end_quest(c, s, QUEST, "abandoned")
    assert c["heroes"]["dwarf"]["weapons"] == [] and c["heroes"]["dwarf"]["weapon"] is None
    assert camp.hero_stats("dwarf", c["heroes"]["dwarf"])["attack"] == 1 and c["completed"] == []


def test_a_second_weapon_of_the_same_kind_is_kept_at_the_quests_end():
    """Quest 3: the Wizard already has a Staff and finds another in the orcs' armory. He owns two."""
    c = camp.new_campaign()
    c["heroes"]["wizard"].update(weapons=["Staff"], weapon="Staff")
    s = played_state(wizard={"weapons": ["Staff", "Staff"], "weapon": "Staff"})
    camp.end_quest(c, s, QUEST, "won")
    assert c["heroes"]["wizard"]["weapons"] == ["Staff", "Staff"]


def test_throwing_one_of_two_daggers_keeps_the_other():
    c = camp.new_campaign()
    c["heroes"]["wizard"].update(weapons=["Dagger", "Dagger"], weapon="Dagger")
    s = played_state(wizard={"weapons": ["Dagger"], "weapon": "Dagger"})       # one thrown in the quest
    s["lostItems"] = {"wizard": ["Dagger"]}
    camp.end_quest(c, s, QUEST, "won")
    assert c["heroes"]["wizard"]["weapons"] == ["Dagger"]


# ----- the whole loop over the server -----

def test_end_quest_armory_and_next_quest_over_the_server(tmp_path):
    from hqgm import gm_tools as zg
    with TestClient(create_app(tmp_path / "session.json")) as c, c.websocket_connect("/ws") as ws:
        store = c.app.state.store
        c.portal.call(store.merge, "game/state", {"heroes": {"barbarian": {"gold": 300}}})
        ws.send_json({"op": "act", "id": 1, "action": "buy", "hero": "barbarian", "item": "Helmet"})
        assert "between quests" in ws.receive_json()["message"]
        res = c.portal.call(zg.end_quest, store, "won", 0, None)
        assert res["ok"], res
        ws.send_json({"op": "get", "id": 2, "path": "campaign"})
        assert ws.receive_json()["data"]["heroes"]["barbarian"]["gold"] == 300
        ws.send_json({"op": "act", "id": 3, "action": "buy", "hero": "barbarian", "item": "Helmet"})
        bought = ws.receive_json()
        assert bought["op"] == "ok" and bought["data"]["heroes"]["barbarian"]["defend"] == 3
        res = c.portal.call(zg.load_quest, store, 99, False)
        assert res["ok"] is False and "not available" in res["message"]      # no such quest file
        res = c.portal.call(zg.load_quest, store, 2, False)
        assert res["ok"] and res["name"] == "The Rescue of Sir Ragnar", res
        ws.send_json({"op": "get", "id": 4, "path": "game/state"})
        state = ws.receive_json()["data"]
        assert state["quest"] == 2 and state["board"]["stairs"] == {"x": 10, "y": 7}
        assert state["phase"] == "heroes" and state["heroes"]["barbarian"]["gold"] == 175
        assert state["heroes"]["barbarian"]["defend"] == 3 and state["heroes"]["barbarian"]["armor"] == "Helmet"
        # Only the quest in play keeps its map in the save (issue #79).
        assert [p for p in store.paths() if p.startswith("zargon/quest")] == ["zargon/quest2"]
        res = c.portal.call(zg.load_quest, store, 1, False)
        assert res["ok"] is False and "in progress" in res["message"]


def test_armory_sells_only_the_2021_base_game():
    """Expansion cards (2022 and later) wait for M9."""
    c = camp.new_campaign()
    c["heroes"]["barbarian"]["gold"] = 1000
    for later in ("Caltrops", "Smoke Bomb", "Reagent Kit", "Bandolier"):
        with pytest.raises(Illegal, match="no"):
            camp.buy(c, "barbarian", later)
    camp.buy(c, "barbarian", "Potion of Battle")         # 2021 printing exists


def test_armory_screen_lists_only_2021_cards(tmp_path):
    with TestClient(create_app(tmp_path / "session.json")) as c:
        cards_listed = c.get("/api/armory").json()
    names = {x["name"] for x in cards_listed}
    assert "Caltrops" not in names and "Bandolier" not in names and {"Helmet", "Crossbow", "Dagger"} <= names
    assert all(x["year"] == 2021 for x in cards_listed)


def test_restarting_a_quest_reshuffles_the_treasure_deck():
    """Dave's report (24 Nov 2026): Restart quest kept the half-drawn deck. A restart deals a whole new one,
    less the potions carried in from the campaign, like load_quest."""
    import asyncio
    import tempfile

    from hqgm import deck as deckmod
    from hqgm.actions import act
    from hqgm.store import DocStore

    async def go(tmp: Path):
        store = DocStore(tmp / "s.json")
        await act(store, "new_game", {"quest": 1})
        await store.set("zargon/deck", {"quest": 1, "note": "", "remaining": {"Gold (25)": 1}, "drawn": [
            {"card": "Potion of Healing", "hero": "elf", "round": 2}]})
        assert (await act(store, "new_game", {"quest": 1})).data["round"] == 1
        assert store.get("zargon/deck").data == deckmod.new_deck(1)
        c = camp.new_campaign()
        c["heroes"]["elf"]["items"] = ["Potion of Healing"]
        await store.set("campaign", c)
        await act(store, "new_game", {"quest": 1})
        assert store.get("zargon/deck").data == deckmod.new_deck(1, {"Potion of Healing": 1})

    with tempfile.TemporaryDirectory() as d:
        asyncio.run(go(Path(d)))


# ----- weapons are carried as weapons, never as items (Dave, 4 Dec 2026) -----

def test_a_fallen_heros_weapons_join_the_heirs_weapons():
    c = camp.new_campaign()
    c["heroes"]["wizard"].update(weapons=["Dagger", "Staff"], weapon="Staff")
    s = played_state(wizard={"alive": False, "body": 0})
    camp.end_quest(c, s, QUEST, "won", give={"wizard": "dwarf"})
    dwarf = c["heroes"]["dwarf"]
    assert dwarf["weapons"] == ["Shortsword", "Dagger", "Staff"] and "Staff" not in dwarf["items"]


def test_a_weapon_among_the_items_is_carried_as_a_weapon_next_quest():
    """The live save: the Wizard threw his Dagger and was handed a Staff, which ended up in his items."""
    c = camp.new_campaign()
    c["heroes"]["wizard"].update(weapons=[], weapon=None, items=["Staff", "Potion of Dexterity", "Broadsword"])
    s = new_game(QUEST)
    camp.apply_to_state(s, QUEST, c)
    w = s["heroes"]["wizard"]
    assert w["weapons"] == ["Staff"] and w["weapon"] == "Staff" and w["diagonal"] is True
    assert s["items"]["wizard"] == ["Potion of Dexterity", "Broadsword"]     # he may not use a Broadsword
    camp.end_quest(c, s, QUEST, "won")
    assert c["heroes"]["wizard"]["weapons"] == ["Staff"] and "Staff" not in c["heroes"]["wizard"]["items"]
