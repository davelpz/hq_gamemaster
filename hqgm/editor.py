"""The quest editor's server side (issue #183): which quests there are, and a quest file whole, for web/editor.html.

The editor is the one page that shows a quest's secrets: its whole map, its notes, its monsters before anyone has
seen them. Everywhere else the quest map never reaches a browser (hqgm.server's access rules). So the editor is for
the computer the server runs on, not for the table: :func:`is_local` says whether a request comes from this computer,
and the server refuses the editor's page and API to anything else, the phones included (Dave, 22 Dec 2026: "a
separate page, it's ok if phones can't reach it").

Two places hold quests:

* **The Quest Book** (``data/quests/base``, and a later expansion's book from data/sets.json): read-only in the
  editor. These are Dave's transcriptions of the printed quests; the editor shows them and can copy one.
* **Custom quests** (``data/quests/custom``, kept in git like the Quest Book, Dave 22 Dec 2026): the ones made in the
  editor. Phase 1 only lists them; making, copying and saving them is phase 2.

What it owns: the list of books and quests (:func:`library`) and reading one quest with the checker's findings
(:func:`read_quest`). What it does not own: the file format and its checks (hqgm.quests), the sets and their folders
(hqgm.sets), the routes (hqgm.server), and loading a quest into a game (hqgm.changes).
"""

from __future__ import annotations

import ipaddress
import json
import re
from pathlib import Path
from typing import Any

from . import sets
from .quests import validate

CUSTOM = "custom"                                  # the custom quests' book id and folder name
CUSTOM_DIR = sets.QUESTS / CUSTOM
CUSTOM_TITLE = "Custom quests"
_NAME = re.compile(r"^quest(\d+)\.json$")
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
    """The custom quests on disk (data/quests/custom/questN.json), in order."""
    if not CUSTOM_DIR.is_dir():
        return []
    return sorted(int(m.group(1)) for f in CUSTOM_DIR.iterdir() if (m := _NAME.match(f.name)))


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
                  "quests": [_summary(CUSTOM_DIR / f"quest{n}.json", n) for n in custom_numbers()]})
    return {"books": books}


def quest_path(book: str, n: int) -> Path | None:
    """The file of quest ``n`` in ``book``, or None if there is no such book or quest. Only the books the editor
    lists: a book id is never used as a path by itself."""
    if book == CUSTOM:
        path = CUSTOM_DIR / f"quest{int(n)}.json"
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
            "problems": validate(q), "portraits": sorted(p.stem for p in PORTRAITS.glob("*.webp"))}
