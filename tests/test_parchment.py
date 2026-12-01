"""The quest's parchment (Dave, 29 Nov 2026): the Quest Book says to read it aloud to all players at the start.

Every quest's ``parchment`` is public: it goes in game/state.board for the Quest button, and a new game shows
it as a scroll (game/state.note, kind "quest").
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from hqgm import actions, migrations
from hqgm.rules.intents import new_game
from hqgm.store import DocStore

ROOT = Path(__file__).resolve().parent.parent
QUESTS = sorted((ROOT / "data" / "quests").glob("quest*.json"))


@pytest.mark.parametrize("path", QUESTS, ids=lambda p: p.stem)
def test_every_quest_has_parchment_text(path):
    q = json.loads(path.read_text(encoding="utf-8"))
    assert len(q.get("parchment", "")) > 100, f"{path.name}: transcribe the parchment from the Quest Book"


def test_a_new_game_opens_with_the_parchment_scroll():
    q = json.loads(QUESTS[1].read_text(encoding="utf-8"))
    s = new_game(q, 41, now=123)
    assert s["note"] == {"id": "q2-42", "kind": "quest", "title": "Quest 2: The Rescue of Sir Ragnar",
                         "text": q["parchment"], "gold": 0, "hero": None, "ts": 123}
    assert s["board"]["parchment"] == q["parchment"]
    assert "note" not in new_game(q)                     # no clock (golden replays): no scroll


def test_load_quest_and_restart_show_it():
    store = DocStore()

    async def go():
        await actions.act(store, "new_game", {}, clock=5)
        first = store.get("game/state").data["note"]
        await actions.act(store, "new_game", {}, clock=9)
        return first, store.get("game/state").data["note"]
    first, again = asyncio.run(go())
    assert first["kind"] == again["kind"] == "quest" and first["id"] != again["id"]   # a restart shows it again


def test_an_older_save_gets_the_parchment_for_the_quest_button():
    q = json.loads(QUESTS[0].read_text(encoding="utf-8"))
    s = new_game(q)
    del s["board"]["parchment"]
    s["schemaVersion"] = 2          # saved before step 3
    store = DocStore()

    async def go():
        await store.set("game/state", s)
        assert await migrations.migrate_store(store)
        return store.get("game/state").data
    assert asyncio.run(go())["board"]["parchment"] == q["parchment"]
