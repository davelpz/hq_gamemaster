"""Round backups (saves/history/) and restoring from them."""

from __future__ import annotations

import asyncio
import json

from hqgm import backups
from hqgm.store import DocStore


def run(coro):
    return asyncio.run(coro)


def make_store(tmp_path, keep=50):
    store = DocStore(tmp_path / "session.json")
    rb = backups.RoundBackups(store, keep=keep)
    store.add_listener(rb)
    return store, rb


def test_backup_written_once_per_round(tmp_path):
    store, _ = make_store(tmp_path)

    async def go():
        await store.set("game/state", {"round": 1, "rev": 1})        # new game counts as a round start
        await store.merge("game/state", {"phase": "zargon"})         # same round: no backup
        await store.merge("game/state", {"round": 2})
        await store.merge("zargon/deck", {"note": "x"})              # other docs never trigger one
        await store.merge("game/state", {"round": 1})                # quest restart

    run(go())
    names = [p.name for p in backups.list_backups(store.save_path)]
    assert len(names) == 3
    assert [n.rsplit("-", 1)[-1] for n in names] == ["r1.json", "r2.json", "r1.json"]
    # The r2 backup holds the state as it was at the start of round 2.
    r2 = json.loads((backups.history_dir(store.save_path) / names[1]).read_text(encoding="utf-8"))
    assert r2["docs"]["game/state"]["data"]["round"] == 2


def test_restart_does_not_duplicate_the_round_in_progress(tmp_path):
    store, _ = make_store(tmp_path)
    run(store.set("game/state", {"round": 4}))
    assert len(backups.list_backups(store.save_path)) == 1

    again = DocStore(tmp_path / "session.json")
    assert again.load()
    again.add_listener(backups.RoundBackups(again))
    run(again.merge("game/state", {"phase": "zargon"}))
    assert len(backups.list_backups(store.save_path)) == 1


def test_only_the_newest_backups_are_kept(tmp_path):
    store, rb = make_store(tmp_path, keep=3)
    for i in range(6):
        rb.write(f"r{i}")
    names = [p.name for p in backups.list_backups(store.save_path)]
    assert len(names) == 3 and names[-1].endswith("r5.json")


def test_restore_replaces_save_keeps_safety_copy_and_bumps_rev(tmp_path):
    store, _ = make_store(tmp_path)

    async def go():
        await store.set("game/state", {"round": 2, "rev": 10, "by": "board"})
        await store.merge("game/state", {"round": 3, "rev": 40})

    run(go())
    r2 = backups.list_backups(store.save_path)[0]
    safety = backups.restore(backups.resolve_backup(r2.name, store.save_path), store.save_path)
    assert safety is not None and safety.name.endswith("prerestore.json")

    restored = DocStore(store.save_path)
    assert restored.load()
    state = restored.get("game/state").data
    # Round 2 is back, and an open board (rev 40) will accept it because rev moved past 40.
    assert state["round"] == 2 and state["rev"] == 41 and state["by"] == "restore"
    assert json.loads(safety.read_text(encoding="utf-8"))["docs"]["game/state"]["data"]["round"] == 3


def test_restore_rejects_a_file_that_is_not_a_save(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{}", encoding="utf-8")
    try:
        backups.restore(bad, tmp_path / "session.json")
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")
