"""Store semantics must match the artifact database the board and Zargon procedures were written for."""

import asyncio

import pytest

from hqgm.store import DocStore, VersionConflict, deep_merge


def run(coro):
    return asyncio.run(coro)


def test_deep_merge_objects_merge_arrays_replace_delete_removes():
    dst = {"a": {"x": 1, "y": 2}, "log": [1, 2], "monsters": {"or3": {"x": 1}, "go1": {"x": 2}}}
    deep_merge(dst, {"a": {"y": 3}, "log": [9], "monsters": {"or3": {"__delete__": True}}})
    assert dst == {"a": {"x": 1, "y": 3}, "log": [9], "monsters": {"go1": {"x": 2}}}


def test_versions_and_conflicts(tmp_path):
    store = DocStore(tmp_path / "s.json")

    async def go():
        d1 = await store.set("game/state", {"rev": 1})
        assert d1.version == 1
        d2 = await store.merge("game/state", {"round": 2}, if_version=1)
        assert d2.version == 2 and d2.data == {"rev": 1, "round": 2}
        with pytest.raises(VersionConflict):
            await store.merge("game/state", {"round": 3}, if_version=1)

    run(go())


def test_persistence_round_trip(tmp_path):
    path = tmp_path / "s.json"
    store = DocStore(path)
    run(store.set("zargon/deck", {"remaining": {"Gold!": 4}}))
    again = DocStore(path)
    assert again.load()
    assert again.get("zargon/deck").data == {"remaining": {"Gold!": 4}}
    assert again.get("zargon/deck").version == 1


def test_listeners_fire_after_write(tmp_path):
    store = DocStore(None)
    seen = []

    async def listener(path, doc):
        seen.append((path, doc.version))

    store.add_listener(listener)
    run(store.set("game/state", {}))
    assert seen == [("game/state", 1)]
