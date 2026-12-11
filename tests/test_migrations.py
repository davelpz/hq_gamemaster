"""Save schema versions and ordered migrations (issue #11, hqgm/migrations.py): one test per step, plus the
rules every step list follows."""

from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path

from hqgm import migrations
from hqgm.rules import CAMPAIGN_SCHEMA, STATE_SCHEMA
from hqgm.rules import campaign as camp
from hqgm.rules.intents import new_game
from hqgm.store import DocStore

ROOT = Path(__file__).resolve().parent.parent
Q1 = json.loads((ROOT / "data" / "quests" / "base" / "quest1.json").read_text(encoding="utf-8"))
Q2 = json.loads((ROOT / "data" / "quests" / "base" / "quest2.json").read_text(encoding="utf-8"))


def test_new_documents_are_born_at_the_latest_version():
    assert [s.to for s in migrations.STATE_STEPS] == list(range(1, STATE_SCHEMA + 1))
    assert [s.to for s in migrations.CAMPAIGN_STEPS] == list(range(1, CAMPAIGN_SCHEMA + 1))
    assert new_game(Q1)["schemaVersion"] == STATE_SCHEMA
    assert camp.new_campaign()["schemaVersion"] == CAMPAIGN_SCHEMA


def test_an_up_to_date_document_is_left_alone():
    s = new_game(Q1)
    before = copy.deepcopy(s)
    assert migrations.upgrade(s, Q1, migrations.STATE_STEPS, STATE_SCHEMA) == []
    assert s == before


def test_a_document_from_newer_code_is_refused_not_guessed():
    s = new_game(Q1)
    s["schemaVersion"] = STATE_SCHEMA + 1
    try:
        migrations.upgrade(s, Q1, migrations.STATE_STEPS, STATE_SCHEMA)
    except ValueError as e:
        assert "newer" in str(e)
    else:
        raise AssertionError("expected ValueError")


def test_steps_run_in_order_from_the_saved_version():
    s = new_game(Q1)
    s["schemaVersion"] = 2
    del s["board"]["parchment"]
    done = migrations.upgrade(s, Q1, migrations.STATE_STEPS, STATE_SCHEMA)
    assert done == ["quest parchment added to the public board", "ally tokens (color, letter) stored with the ally",
                    "the stairway hidden until seen in quests that start elsewhere"]
    assert s["board"]["parchment"] == Q1["parchment"] and s["schemaVersion"] == STATE_SCHEMA


def test_step_1_m3_public_board():
    s = {"quest": 1, "furniture": {"f1": {"id": "f1", "t": "chest", "x": 10, "y": 5, "w": 1, "h": 1, "note": "D"}}}
    migrations.STATE_STEPS[0].run(s, Q1)
    assert s["board"]["name"] == Q1["name"] and "note" not in s["furniture"]["f1"]
    migrations.STATE_STEPS[0].run(s, Q1)            # running it twice changes nothing more
    assert "note" not in s["furniture"]["f1"]


def test_step_2_allies_for_ally_events_already_played():
    s = new_game(Q2)
    s["notesTaken"] = ["X"]
    migrations.STATE_STEPS[1].run(s, Q2)
    assert "ragnar" in s["allies"] and s["allies"]["ragnar"]["escort"] == "barbarian"


def test_step_2_reads_a_quest_map_saved_in_the_old_note_format():
    """A save keeps the quest map it started with: Quest 2's X there still has "ally" on the note itself."""
    old = copy.deepcopy(Q2)
    add = next(e for e in Q2["notes"]["X"]["do"] if e["do"] == "addAlly")
    old["notes"]["X"] = {"kind": "event", "text": "Finding Sir Ragnar.", "revealAll": True, "openAllDoors": True,
                         "ally": {k: v for k, v in add["ally"].items() if k not in ("color", "init")}}
    s = new_game(old)
    s["notesTaken"] = ["X"]
    migrations.STATE_STEPS[1].run(s, old)
    assert s["allies"]["ragnar"]["name"] == "Sir Ragnar"


def test_step_3_parchment():
    s = new_game(Q1)
    del s["board"]["parchment"]
    migrations.STATE_STEPS[2].run(s, Q1)
    assert s["board"]["parchment"] == Q1["parchment"]


def test_step_4_ally_tokens_for_sir_ragnar_already_on_the_board():
    s = new_game(Q2)
    s["allies"] = {"ragnar": {"id": "ragnar", "name": "Sir Ragnar", "x": 5, "y": 11, "alive": True}}
    migrations.STATE_STEPS[3].run(s, Q2)
    assert (s["allies"]["ragnar"]["color"], s["allies"]["ragnar"]["init"]) == ("#8a6d1f", "R")


def test_campaign_step_1_party_from_the_stored_heroes():
    c = {"heroes": {"barbarian": {}, "dwarf": {}, "elf": {}, "wizard": {}}, "completed": []}
    migrations.CAMPAIGN_STEPS[0].run(c, {})
    assert c["party"] == ["barbarian", "dwarf", "elf", "wizard"]


def test_campaign_step_2_an_old_campaign_plays_the_base_game():
    """Issue #66: a campaign names its quest book and the sets its party may come from."""
    c = {"party": ["elf"], "heroes": {"elf": {}}, "schemaVersion": 1}
    assert migrations.upgrade(c, {}, migrations.CAMPAIGN_STEPS, CAMPAIGN_SCHEMA) == [migrations.CAMPAIGN_STEPS[1].what]
    assert (c["questBook"], c["heroSets"], c["schemaVersion"]) == ("base", ["base"], 2)


def test_loading_a_save_drops_the_maps_of_quests_no_longer_in_play():
    """Issue #79: saves used to keep every quest map ever loaded (zargon/quest1 to quest6 in Dave's)."""
    store = DocStore()
    state = new_game(Q1)
    state["quest"] = 2

    async def go():
        await store.set("game/state", state)
        for n in (1, 2, 3):
            await store.set(f"zargon/quest{n}", {"id": n})
        return await migrations.migrate_store(store)

    done = asyncio.run(go())
    assert [p for p in store.paths() if p.startswith("zargon/quest")] == ["zargon/quest2"]
    assert any("zargon/quest1: dropped" in d for d in done) and any("zargon/quest3: dropped" in d for d in done)


def test_migrate_store_writes_both_documents_once():
    store = DocStore()
    old_state = new_game(Q1)
    old_state.pop("schemaVersion")
    old_state["rev"] = 40
    old_campaign = camp.new_campaign()
    old_campaign.pop("schemaVersion")
    old_campaign.pop("party")

    async def go():
        await store.set("game/state", old_state)
        await store.set("campaign", old_campaign)
        first = await migrations.migrate_store(store)
        again = await migrations.migrate_store(store)
        return first, again, store.get("game/state").data, store.get("campaign").data
    first, again, state, campaign = asyncio.run(go())
    assert len(first) == STATE_SCHEMA + CAMPAIGN_SCHEMA and again == []
    assert state["schemaVersion"] == STATE_SCHEMA and state["rev"] == 41 and state["by"] == "server"
    assert campaign["schemaVersion"] == CAMPAIGN_SCHEMA and campaign["party"] == list(campaign["heroes"])
