"""The quest editor's server side (issue #183, hqgm/editor.py): the quest list, a quest whole, who may open it, and
making, copying, saving and deleting custom quests (phase 2; tests/conftest.py gives each test an empty custom folder).

The editor is the one page that sends a quest's notes and whole map to a browser, so it answers only the computer the
server runs on. The page itself is tested in a browser in tests/ui/test_quest_editor.py.
"""

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hqgm import editor, sets
from hqgm.server import create_app

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
EDITOR_PATHS = ("/editor", "/api/editor/quests", "/api/editor/quest/base/2")


def test_the_list_has_the_quest_book_read_only_then_the_custom_quests():
    books = editor.library()["books"]
    base, custom = books[0], books[-1]
    assert base["id"] == sets.BASE and base["readOnly"] and base["title"] == "The Quest Book"
    assert [q["n"] for q in base["quests"]] == list(range(1, 15))
    assert base["quests"][1] == {"n": 2, "name": "The Rescue of Sir Ragnar", "monsters": 21, "problems": 0}
    assert custom["id"] == editor.CUSTOM and not custom["readOnly"] and custom["title"] == "Custom quests"


def test_a_quest_comes_whole_with_its_notes_and_the_checkers_findings():
    got = editor.read_quest(sets.BASE, 2)
    assert got is not None
    q = got["quest"]
    assert got["readOnly"] and got["bookTitle"] == "The Quest Book" and got["problems"] == []
    assert q["notes"]["X"]["when"] == {"revealed": "X"} and len(q["monsters"]) == 21
    assert "orc" in got["portraits"] and "ulag" in got["portraits"]


@pytest.mark.parametrize("book, n", [("base", 99), ("nope", 1), ("../base", 1), ("custom", 1)])
def test_no_such_quest_is_none(book, n):
    assert editor.read_quest(book, n) is None


@pytest.mark.parametrize("host, local", [("127.0.0.1", True), ("::1", True), ("testclient", True), ("localhost", True),
                                         ("192.168.1.20", False), ("10.0.0.5", False), (None, False), ("", False)])
def test_only_this_computer_counts_as_local(host, local):
    assert editor.is_local(host) is local


def test_the_server_serves_the_editor_to_this_computer(tmp_path):
    c = TestClient(create_app(tmp_path / "session.json"))
    page = c.get("/editor")
    assert page.status_code == 200 and 'src="js/editor/main.js"' in page.text
    assert page.headers["cache-control"] == "no-cache"
    quests = c.get("/api/editor/quests").json()
    assert quests["ok"] and len(quests["books"][0]["quests"]) == 14
    one = c.get("/api/editor/quest/base/2").json()
    assert one["ok"] and one["quest"]["name"] == "The Rescue of Sir Ragnar" and "notes" in one["quest"]
    missing = c.get("/api/editor/quest/base/99")
    assert missing.status_code == 404 and missing.json()["error"] == "no-quest"


@pytest.mark.parametrize("path", EDITOR_PATHS)
def test_a_phone_or_another_computer_is_refused(tmp_path, path):
    """Dave, 22 Dec 2026: the editor is a page of its own that the phones cannot reach. It shows every secret."""
    c = TestClient(create_app(tmp_path / "session.json"), client=("192.168.1.20", 50000))
    r = c.get(path)
    assert r.status_code == 403 and r.json()["error"] == "not-local"
    assert "notes" not in r.text and "Ragnar" not in r.text


IMPORT = re.compile(r"""^\s*import\s[^"']*?["']([^"']+)["']""", re.M)


def test_the_board_and_the_phone_never_load_the_editor():
    """The editor's modules hold nothing secret themselves, but no other page has a reason to load them."""
    for f in (WEB / "js").rglob("*.js"):
        if "editor" in f.parts:
            continue
        for spec in IMPORT.findall(f.read_text(encoding="utf-8")):
            assert "editor/" not in spec, f"{f.relative_to(WEB)} imports {spec}"


# ---------- Custom quests (phase 2) ----------

def custom_file(n):
    return editor.CUSTOM_DIR / f"quest{n}.json"


def test_a_new_quest_is_blank_numbered_and_checks_clean():
    assert editor.new_quest() == 1 and editor.new_quest() == 2
    got = editor.read_quest(editor.CUSTOM, 2)
    assert got is not None and not got["readOnly"] and got["problems"] == []
    assert got["quest"]["id"] == 2 and got["quest"]["monsters"] == [] and got["quest"]["name"] == "A new quest"
    assert [q["n"] for q in editor.library()["books"][-1]["quests"]] == [1, 2]


def test_a_copy_is_the_whole_quest_renamed_with_its_own_number():
    editor.new_quest()
    n = editor.copy_quest(sets.BASE, 2)
    assert n == 2
    q = json.loads(custom_file(2).read_text(encoding="utf-8"))
    original = json.loads(sets.quest_file(sets.BASE, 2).read_text(encoding="utf-8"))
    assert q["name"] == "The Rescue of Sir Ragnar (copy)" and q["id"] == 2
    assert q["_comment"].startswith("Copied in the quest editor from The Quest Book, quest 2.")
    assert {k: v for k, v in q.items() if k not in ("id", "name", "_comment")} == \
        {k: v for k, v in original.items() if k not in ("id", "name", "_comment")}
    assert editor.copy_quest(editor.CUSTOM, 2) == 3        # a custom quest can be copied too
    assert editor.read_quest(editor.CUSTOM, 3)["quest"]["name"] == "The Rescue of Sir Ragnar (copy) (copy)"


@pytest.mark.parametrize("n", range(1, 15))
def test_every_quest_of_the_book_saved_unchanged_reads_back_the_same(n):
    """The round trip of phase 2: a quest the editor saves untouched is the same quest (every field, every value)."""
    original = json.loads(sets.quest_file(sets.BASE, n).read_text(encoding="utf-8"))
    mine = editor.copy_quest(sets.BASE, n)
    assert editor.save_quest(mine, original) == []
    assert json.loads(custom_file(mine).read_text(encoding="utf-8")) == original
    assert editor.read_quest(editor.CUSTOM, mine)["quest"] == original


def test_a_quest_with_problems_is_still_saved_and_the_problems_come_back():
    n = editor.new_quest()
    q = editor.blank(n) | {"monsters": [{"id": "or1", "t": "orc", "x": 99, "y": 1}]}
    problems = editor.save_quest(n, q)
    assert problems and json.loads(custom_file(n).read_text(encoding="utf-8"))["monsters"][0]["x"] == 99


def test_delete_takes_the_file_away():
    n = editor.new_quest()
    editor.delete_quest(n)
    assert not custom_file(n).exists() and editor.read_quest(editor.CUSTOM, n) is None


@pytest.mark.parametrize("n", [0, -1, 1000, True, "1"])
def test_only_plain_quest_numbers_are_written(n):
    with pytest.raises(editor.EditorError):
        editor.save_quest(n, editor.blank(1))


def test_saving_needs_a_quest_that_exists_and_a_json_object():
    with pytest.raises(editor.EditorError, match="no custom quest 5"):
        editor.save_quest(5, editor.blank(5))
    n = editor.new_quest()
    with pytest.raises(editor.EditorError, match="JSON object"):
        editor.save_quest(n, ["not", "a", "quest"])
    with pytest.raises(editor.EditorError):
        editor.copy_quest("../base", 1)


def test_the_server_makes_copies_saves_and_deletes_custom_quests(tmp_path):
    c = TestClient(create_app(tmp_path / "session.json"))
    assert c.post("/api/editor/new").json() == {"ok": True, "book": "custom", "n": 1}
    copied = c.post("/api/editor/copy/base/2").json()
    assert copied == {"ok": True, "book": "custom", "n": 2}
    q = c.get("/api/editor/quest/custom/2").json()["quest"]
    q["name"] = "Ragnar, again"
    saved = c.put("/api/editor/quest/custom/2", json={"quest": q}).json()
    assert saved == {"ok": True, "problems": []}
    assert c.get("/api/editor/quests").json()["books"][-1]["quests"][1]["name"] == "Ragnar, again"
    assert c.delete("/api/editor/quest/custom/1").json() == {"ok": True}
    assert c.delete("/api/editor/quest/custom/1").status_code == 404
    assert c.put("/api/editor/quest/custom/7", json={"quest": q}).status_code == 404
    assert c.post("/api/editor/copy/base/99").json()["error"] == "no-quest"
    bad = c.put("/api/editor/quest/custom/2", content=b"not json", headers={"content-type": "application/json"})
    assert bad.status_code == 400 and bad.json()["error"] == "bad-quest"


WRITES = [("post", "/api/editor/new"), ("post", "/api/editor/copy/base/2"), ("put", "/api/editor/quest/custom/1"),
          ("delete", "/api/editor/quest/custom/1")]


@pytest.mark.parametrize("method, path", WRITES)
def test_a_phone_cannot_change_custom_quests(tmp_path, method, path):
    editor.new_quest()
    c = TestClient(create_app(tmp_path / "session.json"), client=("192.168.1.20", 50000))
    r = c.request(method.upper(), path, json={"quest": editor.blank(1) | {"name": "phone"}})
    assert r.status_code == 403 and r.json()["error"] == "not-local"
    assert [p.name for p in editor.CUSTOM_DIR.iterdir()] == ["quest1.json"]
    assert editor.read_quest(editor.CUSTOM, 1)["quest"]["name"] == "A new quest"


@pytest.mark.parametrize("method, path", WRITES)
def test_another_sites_page_cannot_change_custom_quests(tmp_path, method, path):
    """A page on another site, open in a browser on this computer, is refused by the server's Origin check."""
    editor.new_quest()
    c = TestClient(create_app(tmp_path / "session.json"))
    r = c.request(method.upper(), path, json={"quest": editor.blank(1)}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    assert [p.name for p in editor.CUSTOM_DIR.iterdir()] == ["quest1.json"]


def test_the_catalog_offers_every_furniture_type_and_monster_type_with_its_stats():
    """What the map tools offer (phase 3b) comes from the checker's furniture list and data/monsters.json."""
    from hqgm import quests, roster
    cat = editor.catalog()
    assert set(cat["furniture"]) == quests.FURNITURE and cat["furniture"]["table"] == [3, 2]
    assert set(cat["monsters"]) == set(roster.monster_types())
    assert cat["monsters"]["orc"] == {"name": "Orc", "abbr": "or", **roster.monster_stats("orc")}
    assert cat["monsters"]["dread_warrior"]["abbr"] == "dw"
    assert "Ball of Flame" in cat["dreadSpells"] and "Fire" in cat["schools"]
    assert {"Potion of Healing", "Staff", "Spirit Blade"} <= set(cat["cards"])        # what a note may give or a search find
    assert editor.read_quest(sets.BASE, 1)["catalog"] == cat
