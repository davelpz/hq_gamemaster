"""The one write path (issue #73): store transactions, the after-change checks on every path, one start_quest.

Before #73 the board's actions, Claude's tools, resolve_request and write_doc each loaded, stamped and stored
game/state their own way, ran a different subset of the after-change checks, and wrote two documents one after
the other, so a conflict on the second left the first applied.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from hqgm import actions, changes
from hqgm import gm_tools as zg
from hqgm.store import DocStore, VersionConflict, Write


def run(coro):
    return asyncio.run(coro)


def game(tmp_path=None) -> DocStore:
    """A store with Quest 1 started the way the board starts it."""
    store = DocStore(tmp_path / "save.json" if tmp_path else None)
    run(actions.act(store, "new_game", {}))
    return store


async def _gm_merge(store: DocStore, patch: dict[str, Any]) -> None:
    """Set a scene behind the rules' back (a test's ruling), straight into the store."""
    await store.merge("game/state", patch)


# ----- the store transaction -----

def test_a_transaction_writes_every_document_or_none(tmp_path):
    store = DocStore(tmp_path / "save.json")
    run(store.set("a", {"n": 1}))
    run(store.set("b", {"n": 1}))
    with pytest.raises(VersionConflict):
        run(store.transaction([Write("a", {"n": 2}, "set", 1), Write("b", {"n": 2}, "set", 7)]))
    assert store.get("a").data == {"n": 1} and store.get("b").data == {"n": 1}     # "a" was not written
    docs = run(store.transaction([Write("a", {"m": 2}, "merge", 1), Write("b", {"n": 3}, "set", 1)]))
    assert docs["a"].data == {"n": 1, "m": 2} and docs["a"].version == 2 and docs["b"].version == 2
    reloaded = DocStore(tmp_path / "save.json")
    assert reloaded.load() and reloaded.get("a").data == {"n": 1, "m": 2}           # saved


def test_a_transaction_tells_listeners_after_every_write_in_order():
    store = DocStore()
    heard: list[tuple[str, Any]] = []

    async def listen(path, doc):
        # By the time anyone hears, every document of the transaction is in place.
        heard.append((path, store.get("a").version, store.get("b").version))
    store.add_listener(listen)
    run(store.transaction([Write("b", {"n": 1}), Write("a", {"n": 1}), Write("b", {"n": 2}, "merge")]))
    assert heard == [("b", 1, 2), ("a", 1, 2)]


# ----- the change cycle -----

def test_a_conflict_on_game_state_leaves_the_deck_alone():
    """A treasure search writes zargon/deck and game/state together; if game/state moved on, neither is written."""
    store = game()
    deck_before = store.get("zargon/deck").version

    def search_then_lose_the_race(d: changes.Draft) -> None:
        d.write("zargon/deck", {"drawn": [{"card": "Gold!"}]})
        run_beside = store.get("game/state")
        # Another tab writes game/state while this change is being worked out.
        store._docs["game/state"] = type(run_beside)(dict(run_beside.data), run_beside.version + 1)
    with pytest.raises(VersionConflict):
        run(changes.change(store, "server", search_then_lose_the_race))
    assert store.get("zargon/deck").version == deck_before


def test_a_stale_deck_write_leaves_game_state_alone():
    store = game()
    state_before = store.get("game/state").version

    def draw(d: changes.Draft) -> None:
        d.read("zargon/deck")
        d.state["round"] = 5
        d.write("zargon/deck", {"drawn": []})
        run_beside = store.get("zargon/deck")
        store._docs["zargon/deck"] = type(run_beside)(dict(run_beside.data), run_beside.version + 1)
    with pytest.raises(VersionConflict):
        run(changes.change(store, "zargon", draw))
    assert store.get("game/state").version == state_before


def test_every_change_is_stamped_once():
    store = game()
    rev = store.get("game/state").data["rev"]
    doc, _, _ = run(changes.change(store, "zargon", lambda d: None))
    assert doc.data["rev"] == rev + 1 and doc.data["by"] == "zargon"
    doc = run(actions.act(store, "roll_move", {}))
    assert doc.data["rev"] == rev + 2 and doc.data["by"] == "server"


# ----- the after-change checks run on every path -----

def _everyone_falls(store: DocStore) -> None:
    heroes = store.get("game/state").data["heroes"]
    run(_gm_merge(store, {"heroes": {h: {"alive": False, "body": 0} for h in heroes}}))


def test_claude_resolving_a_request_notices_the_quest_is_lost():
    """resolve_request ran none of the checks before #73: a quest lost on that write went unnoticed."""
    store = game()
    _everyone_falls(store)
    run(_gm_merge(store, {"requests": [{"hero": "barbarian", "kind": "other", "round": 1}]}))
    out = run(zg.resolve_request(store, ruling="So be it."))
    assert out["ok"], out
    assert store.get("game/state").data["questOver"]["outcome"] == "failed"


def test_a_raw_write_doc_merge_notices_the_quest_is_lost():
    """write_doc only settled the round before #73."""
    from hqgm.mcp_tools import _raw_merge
    store = game()
    heroes = store.get("game/state").data["heroes"]
    run(changes.change(store, "zargon", _raw_merge({"heroes": {h: {"alive": False, "body": 0} for h in heroes}})))
    assert store.get("game/state").data["questOver"]["outcome"] == "failed"


def test_a_raw_write_doc_merge_still_starts_the_next_round():
    from hqgm.mcp_tools import _raw_merge
    store = game()
    run(_gm_merge(store, {"phase": "zargon", "active": None, "turn": None}))
    round_before = store.get("game/state").data["round"]
    run(changes.change(store, "zargon", _raw_merge({"zargonDone": True, "pending": []})))
    after = store.get("game/state").data
    assert after["phase"] == "heroes" and after["round"] == round_before + 1


def test_nothing_runs_in_the_armory():
    """Between quests there is no dungeon: a state in the armory comes back from the checks untouched."""
    from hqgm.rules.after_change import after_change
    state = {"phase": "armory", "heroes": {}}
    assert after_change(state, {"notes": {}}, {"id": "s1", "ts": 0}) == [] and state == {"phase": "armory", "heroes": {}}


# ----- starting a quest -----

def test_the_board_restart_and_load_quest_start_the_same_way():
    """One start_quest (M5 in the review): mid-campaign, the same state and deck either way, apart from who
    stamped it. (Before any campaign the restart plays the starter kit and load_quest starts a campaign.)"""
    a, b = game(), game()
    assert run(zg.load_quest(a, 1, force=True))["ok"]                    # a campaign exists from here
    run(actions.act(a, "new_game", {}))
    out = run(zg.load_quest(b, 1, force=True))
    assert out["ok"], out
    sa, sb = a.get("game/state").data, b.get("game/state").data
    assert sa["by"] == "server" and sb["by"] == "zargon"
    keep = lambda s: {k: v for k, v in s.items() if k not in ("by", "rev", "log", "ts", "note")}  # noqa: E731
    assert keep(sa).keys() == keep(sb).keys() and sa["heroes"] == sb["heroes"]
    assert a.get("zargon/deck").data["remaining"] == b.get("zargon/deck").data["remaining"]
    assert a.get("campaign").version == 1                                  # the restart left the campaign alone


def test_the_board_restart_before_any_campaign_stores_none():
    store = game()
    run(actions.act(store, "new_game", {}))
    assert store.get("campaign") is None


def test_load_quest_refuses_a_quest_in_progress_without_force():
    store = game()
    version = store.get("game/state").version
    out = run(zg.load_quest(store, 2))
    assert out["ok"] is False and "in progress" in out["message"]
    assert store.get("game/state").version == version and store.get("campaign") is None
