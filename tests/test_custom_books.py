"""Custom quest books (issue #183, phase 6b): custom quests in playing order, which a campaign plays like the Quest
Book (hqgm.sets reads data/quests/custom/books.json, hqgm.editor.save_books writes it, the board starts a campaign
on one)."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from hqgm import editor, sets
from hqgm.rules import campaign as camp
from hqgm.server import create_app


@pytest.fixture
def story() -> str:
    """Custom quests 1 (a copy of Quest 1), 2 (of Quest 2) and 3 (of Quest 3, then deleted), and the book "story":
    2, then 1, then the missing 3. Its campaign questBook."""
    for n in (1, 2, 3):
        editor.copy_quest(sets.BASE, n)
    editor.delete_quest(3)
    editor.save_books([{"id": "story", "title": "  The   Dark Road ", "quests": [2, 1, 3]}])
    return sets.BOOK_PREFIX + "story"


def test_a_books_quests_are_numbered_by_their_place_in_it(story):
    assert sets.custom_books() == [{"id": "story", "title": "The Dark Road", "quests": [2, 1, 3]}]
    assert sets.quest_file(story, 1) == sets.CUSTOM_DIR / "quest2.json"
    assert sets.quest_file(story, 2) == sets.CUSTOM_DIR / "quest1.json"
    assert not sets.quest_file(story, 3).exists() and not sets.quest_file(story, 9).exists()
    assert sets.quest_book_size(story) == 3 and sets.quests_ready(story) == [1, 2] and sets.quest_count(story) == 2
    assert sets.quest_book_title(story) == "The Dark Road"
    assert sets.quest_book_title(sets.BOOK_PREFIX + "gone") == "A deleted custom quest book"
    assert sets.enabled({"questBook": story}) == [sets.BASE]


def test_a_new_campaign_may_play_a_book_whose_first_quest_is_there(story):
    assert story in sets.quest_books()
    offered = {b["id"]: b for b in camp.new_campaign_options()["books"]}
    assert offered[story] == {"id": story, "title": "The Dark Road", "quests": 2}
    assert camp.new_campaign(story)["heroSets"] == [sets.BASE]
    assert camp.party_refusal(story, [sets.BASE], None) is None
    editor.save_books([{"id": "story", "title": "The Dark Road", "quests": [3, 1]}])     # quest 1 is missing now
    assert story not in sets.quest_books() and camp.party_refusal(story, [sets.BASE], None)


@pytest.mark.parametrize("books, why", [
    ("nope", "a list"),
    ([{"id": "Bad Id", "title": "T", "quests": []}], "lower case"),
    ([{"id": "a", "title": "T", "quests": []}, {"id": "a", "title": "U", "quests": []}], "Two books"),
    ([{"id": "a", "title": "   ", "quests": []}], "title"),
    ([{"id": "a", "title": "T", "quests": [0]}], "custom quest numbers"),
    ([{"id": "a", "title": "T", "quests": [True]}], "custom quest numbers"),
])
def test_save_books_refuses_what_a_campaign_could_not_play(books, why):
    with pytest.raises(editor.EditorError, match=why):
        editor.save_books(books)
    assert sets.custom_books() == []


def test_a_campaign_plays_the_book_in_its_order(story, tmp_path):
    with TestClient(create_app(saves_dir=tmp_path)) as c:
        made = c.post("/api/campaigns", json={"name": "Road", "questBook": story})
        assert made.json()["ok"], made.json()
        store = c.app.state.store
        state = store.get("game/state").data
        assert state["quest"] == 1 and state["board"]["name"] == "The Rescue of Sir Ragnar (copy)"
        assert store.get("zargon/quest1").data["id"] == 1                   # numbered by its place, not its file
        assert store.get("campaign").data["party"] == ["barbarian", "dwarf", "elf", "wizard"]
        book = c.get("/api/questbook").json()
        assert book["title"] == "The Dark Road"
        assert [(q["n"], q["name"], q["status"]) for q in book["quests"]] == [
            (1, "The Rescue of Sir Ragnar (copy)", "next"), (2, "The Trial (copy)", "locked"), (3, None, "missing")]
        slot = next(s for s in c.get("/api/campaigns").json()["slots"] if s["slug"] == "road")
        assert slot["questBookTitle"] == "The Dark Road" and slot["questBookSize"] == 3


def test_the_editor_saves_books_and_a_phone_cannot(story, tmp_path):
    c = TestClient(create_app(tmp_path / "session.json"))
    assert c.get("/api/editor/quests").json()["customBooks"][0]["title"] == "The Dark Road"
    saved = c.put("/api/editor/books", json={"books": [{"id": "story", "title": "Renamed", "quests": [1]}]}).json()
    assert saved == {"ok": True, "books": [{"id": "story", "title": "Renamed", "quests": [1]}]}
    bad = c.put("/api/editor/books", json={"books": [{"id": "x"}]})
    assert bad.status_code == 400 and bad.json()["error"] == "bad-books"
    assert c.put("/api/editor/books", content=b"nope", headers={"content-type": "application/json"}).status_code == 400
    phone = TestClient(create_app(tmp_path / "session.json"), client=("192.168.1.20", 50000))
    assert phone.put("/api/editor/books", json={"books": []}).status_code == 403
    on_disk = json.loads((sets.CUSTOM_DIR / sets.BOOKS_FILE).read_text(encoding="utf-8"))
    assert on_disk == {"books": [{"id": "story", "title": "Renamed", "quests": [1]}]}
