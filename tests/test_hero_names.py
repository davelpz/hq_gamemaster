"""Hero names (issue #98): a name the players give a hero on the New campaign screen or in the armory.

Covers: how a hero is called in messages (figures.label / the / The / full_label), what Claude is shown, the checks
on a name, the campaign keeping it and game/state showing it, renaming in the armory, and the Load screen summary.
Without names everything reads as before (the rest of the suite checks the old text)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hqgm import gm_tools as zg
from hqgm import slots as slotmod
from hqgm.rules import Illegal, ending
from hqgm.rules import campaign as camp
from hqgm.rules import zargon as rz
from hqgm.rules.figures import The, full_label, label, the
from hqgm.rules.intents import new_game, roll_move
from hqgm.server import create_app

ROOT = Path(__file__).resolve().parent.parent
Q1 = json.loads((ROOT / "data" / "quests" / "base" / "quest1.json").read_text(encoding="utf-8"))


def named_game() -> dict:
    s = new_game(Q1)
    s["heroes"]["dwarf"]["name"] = "Borin"
    s["heroes"]["barbarian"]["name"] = "Conan"
    return s


# ----- how a hero is called -----

def test_a_named_hero_is_called_by_name_and_a_hero_without_one_by_type():
    s = named_game()
    assert (label("dwarf", s), the("dwarf", s), The("dwarf", s), full_label("dwarf", s)) == \
        ("Borin", "Borin", "Borin", "Borin (Dwarf)")
    assert (label("elf", s), the("elf", s), The("elf", s), full_label("elf", s)) == ("Elf", "the Elf", "The Elf", "Elf")
    assert label("dwarf") == "Dwarf" and label("ragnar", s) == "ragnar"        # no game given; an ally id as is
    s["heroes"]["dwarf"]["name"] = "   "
    assert the("dwarf", s) == "the Dwarf"                                     # a blank name is no name


def test_the_game_says_borin_not_the_borin():
    s = named_game()
    with pytest.raises(Illegal) as e:
        roll_move(s, "dwarf")                                                 # the Barbarian (Conan) goes first
    assert str(e.value) == "It is Conan's turn, not Borin's."
    ending.escape(s, "dwarf")
    assert s["log"][-1]["m"] == "Borin climbs the stairway and escapes!"
    ending.escape(s, "elf")
    assert s["log"][-1]["m"] == "The Elf climbs the stairway and escapes!"


def test_claude_is_told_each_name_with_the_type_beside_it():
    s = named_game()
    sit = rz.situation(s, Q1)
    dwarf = next(h for h in sit["heroes"] if h["id"] == "dwarf")
    assert dwarf["name"] == "Borin" and "name" not in next(h for h in sit["heroes"] if h["id"] == "elf")
    assert "Borin (Dwarf) at " in sit["summary"] and "\nElf at " in sit["summary"]
    assert "Conan's turn" in sit["summary"]


# ----- the checks on a name -----

@pytest.mark.parametrize("name,why", [
    ("A" * 21, "at most 20"),
    ("Bo<rin>", "letters, digits"),
    ("Elf", "is a hero type"),
    ("conan", "already called Conan"),
    (7, "must be text"),
])
def test_a_name_that_would_confuse_the_table_is_refused(name, why):
    assert why in (camp.name_refusal("dwarf", name, {"barbarian": "Conan"}) or "")


def test_a_good_name_or_none_is_accepted_and_tidied():
    assert camp.name_refusal("dwarf", "  Borin  Ironfoot ", {"barbarian": "Conan"}) is None
    assert camp.name_refusal("dwarf", "Dwarf", {}) is None                  # their own type: no confusion
    assert camp.name_refusal("dwarf", "", {}) is None and camp.clean_name("  ") is None
    assert camp.clean_name("  Borin  Ironfoot ") == "Borin Ironfoot"
    assert camp.names_refusal(["dwarf"], {"elf": "Lin"}) == "elf is not in the party."
    assert "already called" in (camp.names_refusal(["dwarf", "elf"], {"dwarf": "Lin", "elf": "lin"}) or "")


# ----- the campaign keeps the name; game/state shows it -----

def test_a_new_campaign_keeps_the_names_and_every_quest_shows_them():
    c = camp.new_campaign(party=["dwarf", "elf"], names={"dwarf": " Borin "})
    assert c["heroes"]["dwarf"]["name"] == "Borin" and c["heroes"]["elf"]["name"] is None
    s = new_game(Q1, party=c["party"])
    camp.apply_to_state(s, Q1, c)
    assert s["heroes"]["dwarf"]["name"] == "Borin" and not s["heroes"]["elf"].get("name")
    assert camp.new_campaign_options()["nameMax"] == camp.NAME_MAX == 20


def test_renaming_in_the_armory_changes_the_campaign_and_clearing_goes_back_to_the_type():
    c = camp.new_campaign(names={"dwarf": "Borin"})
    assert camp.rename(c, "dwarf", "Gimrik") == "Borin is now called Gimrik."
    s = new_game(Q1)
    camp.apply_to_state(s, Q1, c)
    assert s["heroes"]["dwarf"]["name"] == "Gimrik"
    assert camp.rename(c, "dwarf", "") == "Gimrik goes by Dwarf again."
    camp.apply_to_state(s, Q1, c)
    assert "name" not in s["heroes"]["dwarf"] and label("dwarf", s) == "Dwarf"
    with pytest.raises(Illegal, match="hero type"):
        camp.rename(c, "dwarf", "Wizard")
    with pytest.raises(Illegal, match="not in the party"):
        camp.rename(c, "rogue", "Kit")


# ----- over the server: the New campaign screen, the armory, the Load list -----

def test_names_from_the_new_campaign_screen_reach_the_game_the_armory_and_the_load_list(tmp_path):
    with TestClient(create_app(saves_dir=tmp_path)) as c, c.websocket_connect("/ws") as ws:
        bad = c.post("/api/campaigns", json={"name": "Bad", "party": ["dwarf", "elf"], "names": {"dwarf": "Elf"}})
        assert bad.status_code == 400 and "hero type" in bad.json()["message"]
        made = c.post("/api/campaigns", json={"name": "Named", "party": ["dwarf", "elf"], "names": {"dwarf": "Borin"}})
        assert made.json()["ok"], made.json()
        store = c.app.state.store
        state = store.get("game/state").data
        assert state["heroes"]["dwarf"]["name"] == "Borin"
        listing = {s["slug"]: s for s in c.get("/api/campaigns").json()["slots"]}
        assert listing["named"]["names"] == {"dwarf": "Borin"}

        ws.send_json({"op": "act", "id": 1, "action": "rename_hero", "hero": "dwarf", "name": "Gimrik"})
        assert "between quests" in ws.receive_json()["message"]             # only in the armory
        assert c.portal.call(zg.end_quest, store, "won", 0, None)["ok"]
        ws.send_json({"op": "act", "id": 2, "action": "rename_hero", "hero": "dwarf", "name": "Gimrik"})
        done = ws.receive_json()
        while done.get("op") not in ("ok", "error"):                        # skip any pushed frames
            done = ws.receive_json()
        assert done["op"] == "ok" and done["data"]["heroes"]["dwarf"]["name"] == "Gimrik"
        assert done["data"]["log"][-1]["m"] == "Borin is now called Gimrik."
        assert store.get("campaign").data["heroes"]["dwarf"]["name"] == "Gimrik"


def test_the_load_summary_lists_only_the_names_given():
    out = slotmod.summary({"campaign": {"party": ["dwarf", "elf"],
                                        "heroes": {"dwarf": {"name": "Borin"}, "elf": {"name": None}}}})
    assert out["names"] == {"dwarf": "Borin"}
