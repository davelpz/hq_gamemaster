"""The quest editor's server side (issue #183, hqgm/editor.py): the quest list, a quest whole, and who may open it.

The editor is the one page that sends a quest's notes and whole map to a browser, so it answers only the computer the
server runs on. The page itself is tested in a browser in tests/ui/test_quest_editor.py.
"""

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
