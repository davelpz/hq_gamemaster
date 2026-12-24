"""The quest editor's server side (issue #183): which quests there are, and a quest file whole, for web/editor.html.

The editor is the one page that shows a quest's secrets: its whole map, its notes, its monsters before anyone has
seen them. Everywhere else the quest map never reaches a browser (hqgm.server's access rules). So the editor is for
the computer the server runs on, not for the table: :func:`is_local` says whether a request comes from this computer,
and the server refuses the editor's page and API to anything else, the phones included (Dave, 22 Dec 2026: "a
separate page, it's ok if phones can't reach it").

Two places hold quests:

* **The Quest Book** (``data/quests/base``, and a later expansion's book from data/sets.json): read-only in the
  editor. These are Dave's transcriptions of the printed book; the editor shows them and can copy one.
* **Custom quest books** (phase 6b, ``data/quests/custom/books.json``, read by hqgm.sets): a title and custom quests in
  playing order, for a campaign with a storyline. :func:`save_books` writes the file whole.
* **Custom quests** (``data/quests/custom``, kept in git like the Quest Book, Dave 22 Dec 2026): the ones made in the
  editor (phase 2): a new blank one (:func:`new_quest`), a copy of any quest (:func:`copy_quest`), saved
  (:func:`save_quest`) and deleted (:func:`delete_quest`). Nothing is ever written outside that folder, and only to
  ``questN.json`` names: a book id or a quest from the browser never becomes a path by itself.

Saving keeps a quest the checker finds problems in: a quest being made is unfinished most of the time, and losing work
is worse than a list of problems on the screen. The problems go back with the answer for the page to show.

What it owns: the list of books and quests (:func:`library`), reading one quest with the checker's findings
(:func:`read_quest`) and writing the custom ones. What it does not own: the file format and its checks
(hqgm.quests), the sets and their folders (hqgm.sets), the routes (hqgm.server), and loading a quest into a game (hqgm.changes).
"""

from __future__ import annotations

import copy
import ipaddress
import json
import os
import re
from pathlib import Path
from typing import Any

from . import cards, roster, sets
from .quests import FURNITURE, validate

CUSTOM = sets.CUSTOM                               # the custom quests' book id and folder name (hqgm.sets.CUSTOM_DIR)
CUSTOM_TITLE = sets.CUSTOM_TITLE
MAX_QUESTS = 999                                   # a guard on the numbers a request may name
# The size a new piece of furniture gets, (w, h) lying long side left to right (the editor's Turn swaps them): the
# size the Quest Book's maps give it most often. Every type the checker knows (hqgm.quests.FURNITURE) has one.
FURNITURE_SIZE: dict[str, tuple[int, int]] = {
    "alchemists_bench": (3, 2), "bookcase": (3, 1), "chest": (1, 1), "cupboard": (3, 1), "fireplace": (3, 1),
    "rack": (3, 2), "sorcerers_table": (3, 2), "table": (3, 2), "throne": (1, 1), "tomb": (3, 2), "weapons_rack": (3, 1),
}
PORTRAITS = Path(__file__).resolve().parent.parent / "web" / "portraits"


def is_local(host: str | None) -> bool:
    """True when a request comes from this computer (127.0.0.1, ::1). The phones, and any other computer at home,
    reach the server by its network address, so they are refused. Starlette's test client calls itself
    "testclient"; it stands for this computer."""
    if host in ("testclient", "localhost"):
        return True
    try:
        return ipaddress.ip_address(host or "").is_loopback
    except ValueError:
        return False


def _summary(path: Path, n: int) -> dict[str, Any]:
    """One quest of a list: its number, name and how many monsters, and whether the checker finds a problem."""
    try:
        q = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return {"n": n, "name": None, "monsters": 0, "problems": 1, "error": f"{type(e).__name__}: {e}"}
    return {"n": n, "name": q.get("name"), "monsters": len(q.get("monsters") or []), "problems": len(validate(q))}


def custom_numbers() -> list[int]:
    """The custom quests on disk (data/quests/custom/questN.json), in order (hqgm.sets, which a campaign playing
    them asks too)."""
    return sets.custom_numbers()


def library() -> dict[str, Any]:
    """Every quest the editor can open: the quest books of data/sets.json (read-only), then the custom quests."""
    books = []
    for s in sets.public():
        if not s.get("questBook"):
            continue
        book = s["id"]
        books.append({"id": book, "title": sets.quest_book_title(book), "readOnly": True,
                      "quests": [_summary(sets.quest_file(book, n), n) for n in sets.quests_ready(book)]})
    books.append({"id": CUSTOM, "title": CUSTOM_TITLE, "readOnly": False,
                  "quests": [_summary(sets.CUSTOM_DIR / f"quest{n}.json", n) for n in custom_numbers()]})
    return {"books": books, "customBooks": sets.custom_books()}


def quest_path(book: str, n: int) -> Path | None:
    """The file of quest ``n`` in ``book``, or None if there is no such book or quest. Only the books the editor
    lists: a book id is never used as a path by itself."""
    if book == CUSTOM:
        path = sets.CUSTOM_DIR / f"quest{int(n)}.json"
    elif any(s["id"] == book and s.get("questBook") for s in sets.public()):
        path = sets.quest_file(book, n)
    else:
        return None
    return path if path.is_file() else None


def read_quest(book: str, n: int) -> dict[str, Any] | None:
    """Quest ``n`` of ``book`` whole (notes, monsters, everything), with the checker's findings; None if there is
    no such quest. ``readOnly``: a Quest Book quest, which the editor shows but does not change. ``portraits``: the
    portrait pictures there are (web/portraits), so a named monster without one is drawn with its type's."""
    path = quest_path(book, n)
    if path is None:
        return None
    q = json.loads(path.read_text(encoding="utf-8"))
    title = CUSTOM_TITLE if book == CUSTOM else sets.quest_book_title(book)
    return {"book": book, "bookTitle": title, "n": int(n), "readOnly": book != CUSTOM, "quest": q,
            "problems": validate(q), "portraits": sorted(p.stem for p in PORTRAITS.glob("*.webp")), "catalog": catalog()}


def catalog() -> dict[str, Any]:
    """What the map tools offer (phase 3b): each furniture type with its size, each monster type with its printed
    stats and id prefix (data/monsters.json, through hqgm.roster), the Dread spells a monster may carry, the
    spell schools it may be immune to, and (phase 5a) the card names a note may give or a search find: treasure,
    armory and artifacts (data/cards.json)."""
    monsters = {t: {"name": roster.monster_type_name(t), "abbr": roster.monster_abbr(t).lower(),
                    **roster.monster_stats(t)} for t in roster.monster_types()}
    schools = sorted({c["school"] for c in cards.all_cards()["spells"] if c.get("school")})
    found = sorted({name for deck in ("treasure", "armory", "artifacts") for name in cards.names(deck)})
    return {"furniture": {t: list(FURNITURE_SIZE[t]) for t in sorted(FURNITURE)}, "monsters": monsters,
            "dreadSpells": cards.names("dreadSpells"), "schools": schools, "cards": found}


# ---------- Writing custom quests (phase 2) ----------

class EditorError(ValueError):
    """A change the editor refuses, with a code for the browser and a message in words."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _custom_file(n: int) -> Path:
    """Custom quest ``n``'s file. Refuses a number that is not a plain quest number."""
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= MAX_QUESTS:
        raise EditorError("bad-number", f"{n!r} is not a quest number (1 to {MAX_QUESTS}).")
    return sets.CUSTOM_DIR / f"quest{n}.json"


def dump(q: dict[str, Any]) -> str:
    """A quest file's text: one space of indent like the Quest Book's files, letters as they are (no \\u escapes)."""
    return json.dumps(q, indent=1, ensure_ascii=False) + "\n"


def _write(n: int, q: dict[str, Any]) -> None:
    """Write custom quest ``n`` whole: to a temporary file first, then put in place, so a crash halfway never leaves
    half a quest."""
    path = _custom_file(n)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(dump(q), encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def next_number() -> int:
    """The number a new custom quest gets: one past the highest there is (a deleted quest's number is not reused
    while a later one exists)."""
    return max(custom_numbers(), default=0) + 1


def blank(n: int) -> dict[str, Any]:
    """A new quest: the board with every room and corridor open, no doors, nobody in it, the stairway where Quest 1
    has it. Every field the checker wants is there, so it checks clean from the start."""
    return {"id": n, "name": "A new quest", "goal": "", "win": {}, "parchment": "", "stairs": {"x": 1, "y": 14},
            "rock": [], "doors": [], "blocked": [], "furniture": [], "monsters": [], "letters": {},
            "wandering": "orc", "secretDoors": [], "traps": [], "notes": {}}


def new_quest() -> int:
    """Make a blank custom quest; its number."""
    n = next_number()
    _write(n, blank(n))
    return n


def copy_quest(book: str, n: int) -> int:
    """Copy quest ``n`` of ``book`` (a Quest Book quest or a custom one) into a new custom quest; its number. The copy
    is the whole quest, notes included, renamed "... (copy)", with its own number as its id."""
    path = quest_path(book, n)
    if path is None:
        raise EditorError("no-quest", f"There is no quest {n} in {book!r}.")
    q = copy.deepcopy(json.loads(path.read_text(encoding="utf-8")))
    title = CUSTOM_TITLE if book == CUSTOM else sets.quest_book_title(book)
    new = next_number()
    q["id"] = new
    q["name"] = f"{q.get('name') or 'Quest'} (copy)"
    q["_comment"] = f"Copied in the quest editor from {title}, quest {n}." + (
        f" The original's comment: {q['_comment']}" if q.get("_comment") else "")
    _write(new, q)
    return new


def save_quest(n: int, q: Any) -> list[str]:
    """Save custom quest ``n`` (which must exist: new_quest or copy_quest makes one). Saved even when the checker
    finds problems (the module docstring says why); gives back those problems."""
    path = _custom_file(n)
    if not path.is_file():
        raise EditorError("no-quest", f"There is no custom quest {n}.")
    if not isinstance(q, dict):
        raise EditorError("bad-quest", "A quest is a JSON object.")
    _write(n, q)
    return validate(q)


BOOK_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
MAX_BOOKS, MAX_BOOK_QUESTS, MAX_TITLE = 50, 100, 80


def save_books(books: Any) -> list[dict[str, Any]]:
    """Write the custom quest books whole (data/quests/custom/books.json, hqgm.sets.custom_books) and return them as
    saved. Each book: an ``id`` (lower case letters, digits and dashes; a campaign names it as "custom:<id>", so it
    never changes), a ``title`` and ``quests``, custom quest numbers in playing order. A number with no quest file is
    kept (the book shows it missing): quests are made and deleted in any order. Refuses anything else, whole."""
    if not isinstance(books, list) or len(books) > MAX_BOOKS:
        raise EditorError("bad-books", f"books must be a list of at most {MAX_BOOKS} books.")
    out: list[dict[str, Any]] = []
    for b in books:
        if not isinstance(b, dict) or not isinstance(b.get("id"), str) or not BOOK_ID.match(b["id"]):
            raise EditorError("bad-books", "Each book needs an id of lower case letters, digits and dashes.")
        if any(o["id"] == b["id"] for o in out):
            raise EditorError("bad-books", f"Two books have the id {b['id']!r}.")
        title = " ".join(str(b.get("title") or "").split())
        if not title or len(title) > MAX_TITLE:
            raise EditorError("bad-books", f"A book needs a title of 1 to {MAX_TITLE} letters.")
        quests = b.get("quests")
        if not isinstance(quests, list) or len(quests) > MAX_BOOK_QUESTS or not all(
                isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= MAX_QUESTS for n in quests):
            raise EditorError("bad-books", f"A book's quests must be at most {MAX_BOOK_QUESTS} custom quest numbers.")
        out.append({"id": b["id"], "title": title, "quests": list(quests)})
    sets.CUSTOM_DIR.mkdir(parents=True, exist_ok=True)
    path = sets.CUSTOM_DIR / sets.BOOKS_FILE
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"books": out}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)
    return out


def delete_quest(n: int) -> None:
    """Delete custom quest ``n``. (data/quests/custom is in git, so a committed quest can still be got back.)"""
    path = _custom_file(n)
    if not path.is_file():
        raise EditorError("no-quest", f"There is no custom quest {n}.")
    path.unlink()
