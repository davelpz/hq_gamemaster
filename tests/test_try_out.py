"""Playing a custom quest (issue #183, phase 6a): the quest editor's Try it, the Try-out campaign it plays in, and
the custom quests' book in hqgm.sets that such a campaign plays."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from hqgm import editor, quests, sets
from hqgm.rules import campaign as camp
from hqgm.server import create_app
from hqgm.slots import Slots


def custom_copy_of_quest(n: int, times: int = 1) -> int:
    """Copy Quest Book quest ``n`` into the custom quests ``times`` times; the last copy's number."""
    for _ in range(times):
        last = editor.copy_quest(sets.BASE, n)
    return last


# ----- the custom quests' book (hqgm.sets) -----

def test_the_custom_quests_are_a_quest_book_numbered_by_their_files():
    custom_copy_of_quest(1, 3)
    editor.delete_quest(2)                                       # a gap: quests 1 and 3
    assert sets.quests_ready(sets.CUSTOM) == [1, 3]
    assert sets.quest_book_size(sets.CUSTOM) == 3 and sets.quest_count(sets.CUSTOM) == 2
    assert sets.quest_file(sets.CUSTOM, 3) == sets.CUSTOM_DIR / "quest3.json"
    assert sets.quest_book_title(sets.CUSTOM) == "Custom quests"


def test_the_custom_quests_are_not_a_set_so_the_heroes_sets_bring_the_cards():
    c = camp.new_campaign(sets.CUSTOM, [sets.BASE])
    assert sets.enabled(c) == [sets.BASE]
    assert sets.enabled({"questBook": sets.CUSTOM}) == [sets.BASE]
    assert sets.CUSTOM not in sets.quest_books()                 # the New campaign screen does not offer it (yet)


def test_the_try_out_slot_is_made_once_and_marked(tmp_path):
    s = Slots(tmp_path)
    s.create("Try-out")                                          # the players' own campaign of that name
    first = s.try_out()
    assert first["slug"] == "try-out-2" and first["tryOut"]
    assert s.try_out()["slug"] == "try-out-2" and len(s.slots()) == 2


# ----- Try it (POST /api/editor/try/{n}) -----

def test_try_it_plays_the_quest_in_the_try_out_campaign_and_leaves_the_real_one_alone(tmp_path):
    n = custom_copy_of_quest(2, 3)                               # custom quest 3: a copy of Quest 2
    with TestClient(create_app(saves_dir=tmp_path)) as c:
        c.post("/api/campaigns", json={"name": "Real", "party": ["elf", "wizard"]})
        store = c.app.state.store
        real_save = store.save_path
        tried = c.post(f"/api/editor/try/{n}").json()
        assert tried["ok"] and tried["slot"]["tryOut"]
        state, campaign = store.get("game/state").data, store.get("campaign").data
        assert state["quest"] == n and state["board"]["name"] == "The Rescue of Sir Ragnar (copy)"
        assert campaign["questBook"] == sets.CUSTOM and campaign["party"] == ["barbarian", "dwarf", "elf", "wizard"]
        assert store.get(f"zargon/quest{n}").data["name"] == "The Rescue of Sir Ragnar (copy)"
        real = json.loads(open(real_save, encoding="utf-8").read())["docs"]
        assert real["campaign"]["data"]["party"] == ["elf", "wizard"]        # the real campaign, saved as it was

        # A second try while the Try-out is open starts it over, from the file as saved now.
        q = editor.read_quest(editor.CUSTOM, n)["quest"] | {"name": "Ragnar, tried again"}
        assert editor.save_quest(n, q) == []
        store.get("campaign").data["completed"] = [n]            # something left from the last try
        assert c.post(f"/api/editor/try/{n}").json()["ok"]
        assert store.get("game/state").data["board"]["name"] == "Ragnar, tried again"
        assert store.get("campaign").data["completed"] == []

        # Back to the real campaign and try again: the same Try-out slot, not a new one.
        assert c.post("/api/campaigns/real/open").json()["ok"]
        assert c.post(f"/api/editor/try/{n}").json()["slot"]["slug"] == tried["slot"]["slug"]
        assert sum(1 for s in c.get("/api/campaigns").json()["slots"] if s["name"] == "Try-out") == 1


def test_try_it_refuses_a_quest_with_problems_a_missing_one_and_a_phone(tmp_path):
    n = custom_copy_of_quest(1)
    q = editor.read_quest(editor.CUSTOM, n)["quest"] | {"wandering": "dragon"}
    assert quests.validate(q) and editor.save_quest(n, q)
    with TestClient(create_app(saves_dir=tmp_path)) as c:
        before = c.app.state.store.info["slot"]
        bad = c.post(f"/api/editor/try/{n}")
        assert bad.status_code == 400 and bad.json()["error"] == "quest-problems"
        assert c.post("/api/editor/try/42").status_code == 404
        assert c.app.state.store.info["slot"] == before                     # nothing opened
    with TestClient(create_app(saves_dir=tmp_path), client=("192.168.1.20", 50000)) as phone:
        assert phone.post(f"/api/editor/try/{n}").status_code == 403
    with TestClient(create_app(tmp_path / "one" / "session.json")) as one:
        assert one.post(f"/api/editor/try/{n}").json()["error"] == "no-slots"
