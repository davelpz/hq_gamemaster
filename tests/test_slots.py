"""Campaign save slots (hqgm/slots.py, DocStore.switch, the server's /api/campaigns; issue #66): the index, the
first start that moves the old save into a slot, switching the one store between saves, and that the boards,
the backups and Claude's get_situation follow the campaign that is open."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi.testclient import TestClient

from hqgm import backups
from hqgm import gm_tools as zg
from hqgm.rules.intents import new_game
from hqgm.server import create_app
from hqgm.slots import Slots, slugify
from hqgm.store import DocStore, SaveUnreadable, read_save

Q1 = json.loads((Path(__file__).resolve().parents[1] / "data" / "quests" / "base" / "quest1.json").read_text(encoding="utf-8"))


def old_save(root: Path, gold: int = 77) -> None:
    """A save from before slots: saves/session.json with a game in Quest 1 (round 3) and one backup."""
    store = DocStore(root / "session.json")
    state = new_game(Q1)
    state.update(round=3, marker=gold)      # type: ignore[typeddict-unknown-key]

    async def build():
        await store.set("game/state", state)
        await store.set("zargon/quest1", Q1)
    asyncio.run(build())
    (root / "history").mkdir()
    (root / "history" / "session-20261201-r2.json").write_text("{}", encoding="utf-8")


# ----- the index -----

def test_slugs_are_folder_names_and_unique(tmp_path):
    assert slugify("Dave's Quest 1!") == "daves-quest-1" and slugify("  ") == "campaign"
    slots = Slots(tmp_path)
    a, b = slots.create("Friday Night"), slots.create("Friday night")
    assert (a["slug"], b["slug"]) == ("friday-night", "friday-night-2")
    assert slots.folder("friday-night-2").is_dir()
    slots.played("friday-night")
    assert slots.index()["last"] == "friday-night" and slots.slots()[0]["slug"] == "friday-night"


def test_the_first_start_moves_the_old_save_and_its_backups_into_a_slot(tmp_path):
    old_save(tmp_path)
    slots = Slots(tmp_path)
    slug = slots.to_open()
    assert slug == "my-campaign" and not (tmp_path / "session.json").exists()
    moved = slots.save_file(slug)
    assert json.loads(moved.read_text(encoding="utf-8"))["docs"]["game/state"]["data"]["marker"] == 77
    assert (slots.folder(slug) / "history" / "session-20261201-r2.json").exists()
    assert not (tmp_path / "history").exists()
    assert slots.first_start() is None and slots.to_open() == slug          # once only


def test_a_brand_new_table_gets_one_empty_slot(tmp_path):
    slots = Slots(tmp_path)
    slug = slots.to_open()
    assert slots.find(slug) and not slots.save_file(slug).exists()


# ----- the store -----

def test_switching_the_store_tells_every_listener_about_both_saves(tmp_path):
    heard: list[tuple[str, object]] = []

    async def run():
        a = DocStore(tmp_path / "a.json")
        await a.set("game/state", {"quest": 1})
        await a.set("zargon/quest1", {"secret": True})
        b = DocStore(tmp_path / "b.json")
        await b.set("game/state", {"quest": 2})

        async def listen(path, doc):
            heard.append((path, doc.data if doc else None))
        a.add_listener(listen)
        loaded = await a.switch(tmp_path / "b.json")
        assert loaded and a.get("game/state").data == {"quest": 2} and a.save_path == tmp_path / "b.json"
        assert not await a.switch(tmp_path / "new.json")       # a new slot: nothing to load
    asyncio.run(run())
    assert ("game/state", {"quest": 2}) in heard and ("zargon/quest1", None) in heard


def test_backups_follow_the_open_save_and_switching_is_no_new_round(tmp_path):
    async def run():
        store = DocStore(tmp_path / "a" / "session.json")
        await store.set("game/state", {"round": 4})
        other = DocStore(tmp_path / "b" / "session.json")
        await other.set("game/state", {"round": 9})
        store.add_listener(backups.RoundBackups(store))
        await store.switch(tmp_path / "b" / "session.json")
        assert backups.list_backups(tmp_path / "b" / "session.json") == []
        await store.merge("game/state", {"round": 10})
    asyncio.run(run())
    assert len(backups.list_backups(tmp_path / "b" / "session.json")) == 1
    assert backups.list_backups(tmp_path / "a" / "session.json") == []


# ----- the server -----

def test_the_server_opens_the_old_save_on_the_first_start_and_switches_campaigns(tmp_path):
    old_save(tmp_path)
    with TestClient(create_app(saves_dir=tmp_path)) as c, c.websocket_connect("/ws") as ws:
        store = c.app.state.store
        assert store.get("game/state").data["marker"] == 77                 # the old game, in slot my-campaign
        listing = c.get("/api/campaigns").json()
        assert listing["current"] == "my-campaign" and [s["name"] for s in listing["slots"]] == ["My campaign"]
        ws.send_json({"op": "sub", "path": "game/state"})
        assert ws.receive_json()["data"]["marker"] == 77

        made = c.post("/api/campaigns", json={"name": "Two heroes", "party": ["elf", "wizard"]}).json()
        assert made["ok"] and made["slot"]["slug"] == "two-heroes"
        first = ws.receive_json()                                             # the old game goes: an empty slot
        assert first["path"] == "game/state" and first["exists"] is False
        pushed = ws.receive_json()                                            # then the board is sent the new game
        assert pushed["path"] == "game/state" and pushed["data"]["order"] == ["elf", "wizard"]
        assert store.get("campaign").data["questBook"] == "base"
        assert Path(store.save_path).parent.name == "two-heroes"
        assert (tmp_path / "campaigns" / "two-heroes" / "history").is_dir()  # round 1's backup, in its own slot

        situation = c.portal.call(zg.get_situation, store)
        assert situation["campaign"]["name"] == "Two heroes" and situation["campaign"]["questBook"] == "base"

        back = c.post("/api/campaigns/my-campaign/open").json()
        assert back["ok"] and store.get("game/state").data["marker"] == 77
        frames = []
        while not frames or frames[-1]["exists"] is False:        # the new game goes, then the old one returns
            frames.append(ws.receive_json())
        assert [f["exists"] for f in frames] == [False, True] and frames[-1]["data"]["marker"] == 77
        assert c.get("/api/campaigns").json()["slots"][0]["slug"] == "my-campaign"   # played most recently


def test_a_campaign_that_cannot_be_played_or_found_is_refused(tmp_path):
    with TestClient(create_app(saves_dir=tmp_path)) as c:
        bad = c.post("/api/campaigns", json={"party": ["elf", "elf"]})
        assert bad.status_code == 400 and "1 to 4" in bad.json()["message"]
        assert c.post("/api/campaigns/nope/open").status_code == 404
        assert len(c.get("/api/campaigns").json()["slots"]) == 1             # nothing made by the refusals


def test_one_save_file_has_no_slots(tmp_path):
    with TestClient(create_app(tmp_path / "session.json")) as c:
        assert c.get("/api/campaigns").status_code == 409
        assert c.post("/api/campaigns", json={}).status_code == 409
        assert c.get("/api/sets").json()[0]["id"] == "base"


def test_nothing_hidden_reaches_the_browser_through_the_campaign_screens(tmp_path):
    with TestClient(create_app(saves_dir=tmp_path)) as c, c.websocket_connect("/ws") as ws:
        made = c.post("/api/campaigns", json={"name": "Secret test"}).json()
        listing = c.get("/api/campaigns").json()
        text = json.dumps([made, listing, c.get("/api/sets").json()])
        for secret in ("zargon/", "remaining", "notes", "monsters", "game/state"):
            assert secret not in text, secret
        assert set(made["slot"]) == {"slug", "name", "created", "lastPlayed"}
        ws.send_json({"op": "sub", "id": 1, "path": "zargon/quest1"})        # the quest map stays private
        assert ws.receive_json()["code"] == "permission-denied"


# ----- the Load screen and delete (issue #67) -----

def test_the_load_list_shows_each_campaigns_party_and_progress_and_nothing_secret(tmp_path):
    old_save(tmp_path)
    with TestClient(create_app(saves_dir=tmp_path)) as c:
        c.post("/api/campaigns", json={"name": "Pair", "party": ["elf", "wizard"]})
        slots = {s["slug"]: s for s in c.get("/api/campaigns").json()["slots"]}
        assert slots["pair"]["party"] == ["elf", "wizard"] and slots["pair"]["completed"] == 0
        assert slots["my-campaign"]["quest"] == {"n": 1, "name": "The Trial"}       # from its save file
        assert slots["my-campaign"]["questBookTitle"] == "The Quest Book"
        assert slots["my-campaign"]["questBookSize"] == 14                         # the slot's pips (issue #210)
        assert set(slots["pair"]) == {"slug", "name", "created", "lastPlayed", "party", "names", "questBook",
                                      "completed", "quest", "questBookTitle", "questBookSize"}
        text = json.dumps(slots)
        for secret in ("notes", "remaining", "monsters", "parchment"):
            assert secret not in text, secret


def test_a_deleted_campaign_is_moved_aside_and_the_open_one_is_kept(tmp_path):
    with TestClient(create_app(saves_dir=tmp_path)) as c:
        c.post("/api/campaigns", json={"name": "Spare"})            # open now
        refused = c.delete("/api/campaigns/spare")
        assert refused.status_code == 409 and "Load another" in refused.json()["message"]
        assert c.delete("/api/campaigns/nope").status_code == 404
        c.post("/api/campaigns/my-campaign/open")
        assert c.delete("/api/campaigns/spare").json()["ok"]
        assert [s["slug"] for s in c.get("/api/campaigns").json()["slots"]] == ["my-campaign"]
    kept = list((tmp_path / "deleted").glob("spare-*"))
    assert len(kept) == 1 and (kept[0] / "session.json").exists()
    assert not (tmp_path / "campaigns" / "spare").exists()


def test_deleting_the_slot_played_last_forgets_it(tmp_path):
    slots = Slots(tmp_path)
    a = slots.create("A")
    slots.played(a["slug"])
    assert slots.delete(a["slug"]) and slots.index()["last"] is None and slots.delete(a["slug"]) is None


def test_a_new_campaign_is_set_up_from_the_screens_choices(tmp_path):
    """Issue #68: GET /api/campaigns/new offers the choices; POST /api/campaigns makes the campaign document from
    them and sets up the quest book's first quest in that turn order, ready for Claude."""
    with TestClient(create_app(saves_dir=tmp_path)) as c:
        opts = c.get("/api/campaigns/new").json()
        assert opts["ok"] and opts["books"][0]["id"] == "base"
        made = c.post("/api/campaigns", json={"name": "Duo", "questBook": "base", "heroSets": ["base"],
                                              "party": ["wizard", "dwarf"]}).json()
        assert made["ok"]
        store = c.app.state.store
        campaign, state = store.get("campaign").data, store.get("game/state").data
        assert campaign["party"] == ["wizard", "dwarf"] and set(campaign["heroes"]) == {"wizard", "dwarf"}
        assert (campaign["questBook"], campaign["heroSets"]) == ("base", ["base"])
        assert state["quest"] == 1 and state["order"] == ["wizard", "dwarf"] and state["active"] == "wizard"
        assert store.get("zargon/quest1") is not None                     # the map, for Claude
        situation = c.portal.call(zg.get_situation, store)
        assert situation["campaign"]["name"] == "Duo" and situation["next"]["do"] == "wait"
        for bad in ({"party": []}, {"party": ["wizard", "wizard"]}, {"party": ["rogue"]}, {"questBook": "nope"}):
            assert c.post("/api/campaigns", json=bad).status_code == 400, bad
    with TestClient(create_app(tmp_path / "one.json")) as c:
        assert c.get("/api/campaigns/new").status_code == 409



# ----- a save that cannot be read (issue #114) -----

BAD = b'{"format": 1, "docs": {"game/state": {"data": {"rou'          # a truncated save


def test_switching_to_an_unreadable_save_changes_nothing_and_never_writes_it(tmp_path):
    heard: list[str] = []
    bad = tmp_path / "b.json"
    bad.write_bytes(BAD)

    async def run():
        a = DocStore(tmp_path / "a.json")
        await a.set("game/state", {"quest": 1})

        async def listen(path, doc):
            heard.append(path)
        a.add_listener(listen)
        try:
            await a.switch(bad)
        except SaveUnreadable as e:
            assert e.path == bad
        else:
            raise AssertionError("an unreadable save was opened")
        assert a.save_path == tmp_path / "a.json" and a.get("game/state").data == {"quest": 1}
        await a.merge("game/state", {"round": 2})                 # the next write goes to the save that is open
    asyncio.run(run())
    assert heard == ["game/state"]                                 # the write only: the switch told no one
    assert bad.read_bytes() == BAD
    assert json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))["docs"]["game/state"]["data"]["round"] == 2


def test_a_save_that_is_json_but_not_a_save_is_unreadable_too(tmp_path):
    for text in ('[]', '{"docs": {"game/state": {"version": 1}}}', '{"docs": {"game/state": {"data": {}, "version": "x"}}}'):
        (tmp_path / "s.json").write_text(text, encoding="utf-8")
        try:
            read_save(tmp_path / "s.json")
        except SaveUnreadable:
            continue
        raise AssertionError(f"{text} was read as a save")
    assert read_save(tmp_path / "none.json") is None


def test_the_server_refuses_an_unreadable_campaign_and_keeps_the_open_one(tmp_path):
    old_save(tmp_path)
    with TestClient(create_app(saves_dir=tmp_path)) as c:
        store = c.app.state.store
        made = c.post("/api/campaigns", json={"name": "Broken"}).json()
        assert made["ok"]
        c.post("/api/campaigns/my-campaign/open")
        broken = tmp_path / "campaigns" / "broken" / "session.json"
        history = broken.parent / "history"
        newest = sorted(history.glob("session-*.json"))[-1].name
        broken.write_bytes(BAD)

        res = c.post("/api/campaigns/broken/open")
        body = res.json()
        assert res.status_code == 409 and body["error"] == "save-unreadable"
        assert f"--campaign broken --restore {newest}" in body["message"]
        assert store.info["slot"] == "my-campaign" and store.get("game/state").data["marker"] == 77
        assert c.get("/api/campaigns").json()["current"] == "my-campaign"
        c.post("/api/campaigns/my-campaign/open")                   # writes go on to the open campaign
    assert broken.read_bytes() == BAD


def test_a_backup_restores_over_an_unreadable_save(tmp_path):
    save = tmp_path / "session.json"
    store = DocStore(save)
    asyncio.run(store.set("game/state", {"round": 1, "rev": 3}))
    backup = backups.RoundBackups(store).write("r1")
    save.write_bytes(BAD)
    safety = backups.restore(backup, save)
    assert safety is not None and safety.read_bytes() == BAD        # the bad file kept, byte for byte
    assert read_save(save)["game/state"].data["round"] == 1
    assert "--restore " + backup.name in backups.unreadable_advice(save)


def test_an_unreadable_index_is_set_aside_and_rebuilt_from_the_folders(tmp_path):
    slots = Slots(tmp_path)
    a = slots.create("Friday Night")
    slots.save_file(a["slug"]).write_text('{"format": 1, "docs": {}}', encoding="utf-8")
    slots.create("Empty")                                          # a folder with no save yet: no slot
    slots.index_path.write_text("{not json", encoding="utf-8")

    index = slots.index()
    assert [s["slug"] for s in index["slots"]] == ["friday-night"] and index["last"] == "friday-night"
    aside = list(tmp_path.glob("campaigns.corrupt-*.json"))
    assert len(aside) == 1 and aside[0].read_text(encoding="utf-8") == "{not json"
    assert slots.to_open() == "friday-night"


def test_loading_a_campaign_saved_by_newer_code_is_refused_and_it_is_not_touched(tmp_path):
    """Issue #125: an older copy of the game (a branch checked out to look at a pull request) must not play a save
    a newer one wrote, and write it back in a shape neither expects."""
    from hqgm.rules import STATE_SCHEMA
    old_save(tmp_path)
    with TestClient(create_app(saves_dir=tmp_path)) as c:
        store = c.app.state.store
        assert c.post("/api/campaigns", json={"name": "Newer"}).json()["ok"]
        c.post("/api/campaigns/my-campaign/open")
        newer = tmp_path / "campaigns" / "newer" / "session.json"
        raw = json.loads(newer.read_text(encoding="utf-8"))
        raw["docs"]["game/state"]["data"]["schemaVersion"] = STATE_SCHEMA + 1
        raw["build"] = "9.9.0 (abc1234)"
        newer.write_text(json.dumps(raw), encoding="utf-8")
        before = newer.read_bytes()

        res = c.post("/api/campaigns/newer/open")
        assert res.status_code == 409 and res.json()["error"] == "save-too-new"
        assert "9.9.0 (abc1234)" in res.json()["message"]
        assert store.info["slot"] == "my-campaign" and store.get("game/state").data["marker"] == 77
    assert newer.read_bytes() == before
