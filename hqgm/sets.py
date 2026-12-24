"""Game sets: the base game and the expansions, from data/sets.json (issue #66).

A set brings heroes, monster types, card printings and a quest book. A campaign plays one quest book
(``campaign.questBook``, a set id) and may take its party from every set it turns on (``campaign.heroSets``).

What it owns: reading data/sets.json and the lookups on it: which set a hero, monster type or card belongs to,
the sets a campaign has turned on, and where a quest book's files are (data/quests/<folder>/questN.json).

Custom quests (issue #183, phase 6): the quests made in the quest editor live in data/quests/custom/. A campaign may
name that folder as its quest book (``questBook: "custom"``, :data:`CUSTOM`; the editor's Try it does). It is a
quest book but not a set: it brings no heroes, monsters or cards, so :func:`enabled` leaves it out, and its quests are
numbered by their files (a deleted quest leaves a gap), not by a printed book.

Custom quest books (phase 6b, Dave 23 Dec 2026: "custom campaigns that have quests in a certain order so that there
is a storyline"): data/quests/custom/books.json lists books, each a title and custom quest numbers in playing order.
A campaign plays one as ``questBook: "custom:<id>"``. Its quests are numbered by their place in the book (1, 2, 3, ...),
so the quest book's rules (each quest won before the next opens, ``completed``, the history) work as for the Quest
Book; :func:`quest_file` finds the custom quest at that place. A place whose quest was deleted is "missing", like a
Quest Book quest not transcribed yet. Changing a book's order while a campaign plays it changes what comes next.

What it does not own: the heroes, monsters and cards themselves (hqgm.roster, hqgm.cards, which ask this module
what is in play) and the campaign document (hqgm.rules.campaign). Lookups by id (a hero's card, a monster's
stats, a card's text) never depend on the sets: a save always finds what it names. Only what is *offered* (the
default party, the armory, the card pictures the board loads) is filtered by a campaign's sets.

It sits at the bottom with hqgm.board: it imports nothing from the package.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

DATA = Path(__file__).resolve().parent.parent / "data"
QUESTS = DATA / "quests"
BASE = "base"          # the set every campaign from before sets existed plays
CUSTOM = "custom"      # the custom quests' quest book (not a set): data/quests/custom/
CUSTOM_TITLE = "Custom quests"
CUSTOM_DIR = QUESTS / CUSTOM   # read at call time: the tests point it at a folder of their own
BOOKS_FILE = "books.json"      # the custom quest books, in CUSTOM_DIR
BOOK_PREFIX = CUSTOM + ":"     # a campaign's questBook for custom book <id>: "custom:<id>"
_QUEST_FILE = re.compile(r"^quest(\d+)\.json$")


@lru_cache(maxsize=1)
def _sets() -> dict[str, dict[str, Any]]:
    raw = json.loads((DATA / "sets.json").read_text(encoding="utf-8"))
    return {s["id"]: s for s in raw["sets"]}


def ids() -> list[str]:
    """Every set, in the order of data/sets.json (the base game first)."""
    return list(_sets())


def get(set_id: str) -> dict[str, Any]:
    """One set. Raises KeyError for an unknown id."""
    return _sets()[set_id]


def is_set(set_id: Any) -> bool:
    return isinstance(set_id, str) and set_id in _sets()


def quest_books() -> list[str]:
    """The quest books a new campaign may play: the sets that have one, then the custom quest books whose first
    quest is there (a campaign starts at quest 1)."""
    out = [sid for sid, s in _sets().items() if s.get("questBook")]
    return out + [book for b in custom_books() if quest_file(book := BOOK_PREFIX + b["id"], 1).exists()]


def heroes(set_ids: Iterable[str]) -> list[str]:
    """The heroes of these sets, set by set, in data order (unknown ids are skipped)."""
    out: list[str] = []
    for sid in set_ids:
        out += [h for h in (_sets().get(sid) or {}).get("heroes", []) if h not in out]
    return out


def set_of_hero(hid: str) -> str | None:
    return next((sid for sid, s in _sets().items() if hid in s.get("heroes", [])), None)


def set_of_monster(kind: str) -> str | None:
    return next((sid for sid, s in _sets().items() if kind in s.get("monsters", [])), None)


def set_of_card(card: Mapping[str, Any]) -> str | None:
    """The set a card printing belongs to, by its year (a card without one is a 2021 base card)."""
    year = int(card.get("year") or 2021)
    return next((sid for sid, s in _sets().items() if year in s.get("cardYears", [])), None)


def enabled(campaign: Mapping[str, Any] | None) -> list[str]:
    """The sets a campaign has turned on: its quest book's set, then its hero sets. No campaign (or one from
    before sets) plays the base game. The custom quests' book is not a set (it brings nothing), so a campaign
    playing it has only its hero sets."""
    c = campaign or {}
    book = c.get("questBook") or BASE
    out = [] if is_custom(book) else [book]
    for sid in c.get("heroSets") or [BASE]:
        if sid not in out:
            out.append(sid)
    return out


def is_custom(book: Any) -> bool:
    """Whether a campaign's quest book is made of custom quests (data/quests/custom/): all of them, or a book."""
    return book == CUSTOM or (isinstance(book, str) and book.startswith(BOOK_PREFIX))


def custom_books() -> list[dict[str, Any]]:
    """The custom quest books (data/quests/custom/books.json): [{"id", "title", "quests": [custom quest numbers in
    playing order]}]. Missing or unreadable: none (the editor writes it whole, hqgm.editor.save_books)."""
    try:
        raw = json.loads((CUSTOM_DIR / BOOKS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    books = raw.get("books") if isinstance(raw, dict) else None
    return [b for b in books or [] if isinstance(b, dict) and isinstance(b.get("id"), str)
            and isinstance(b.get("quests"), list)]


def _book_quests(book: str) -> list[int] | None:
    """The custom quest numbers of custom book ``book`` ("custom:<id>") in order; None when there is no such book."""
    found = next((b for b in custom_books() if BOOK_PREFIX + b["id"] == book), None)
    return [int(n) for n in found["quests"] if isinstance(n, int)] if found else None


def custom_numbers() -> list[int]:
    """The custom quests there are, by number (quest<n>.json in data/quests/custom/), in order."""
    if not CUSTOM_DIR.is_dir():
        return []
    return sorted(int(m.group(1)) for f in CUSTOM_DIR.iterdir() if (m := _QUEST_FILE.match(f.name)))


def quest_file(book: str | None, n: int) -> Path:
    """Where quest ``n`` of a quest book is: data/quests/<folder>/quest<n>.json (it may not exist yet). The custom
    quests' book is the folder data/quests/custom/."""
    if book == CUSTOM:
        return CUSTOM_DIR / f"quest{int(n)}.json"
    if is_custom(book):
        order = _book_quests(str(book)) or []
        if 1 <= int(n) <= len(order):
            return CUSTOM_DIR / f"quest{order[int(n) - 1]}.json"
        return CUSTOM_DIR / "no such place in the book"
    qb = (_sets().get(book or BASE) or {}).get("questBook") or {}
    return QUESTS / str(qb.get("folder") or book or BASE) / f"quest{int(n)}.json"


def quest_count(book: str | None) -> int:
    """How many quests of a quest book are transcribed (quest1.json, quest2.json, ... in its folder)."""
    if is_custom(book):
        return len(quests_ready(book))
    folder = quest_file(book, 1).parent
    return len(list(folder.glob("quest*.json"))) if folder.is_dir() else 0


def quest_book_size(book: str | None) -> int:
    """How many quests the printed quest book has (data/sets.json questBook.quests; else the ones transcribed). The
    custom quests' book runs to its highest number."""
    if book == CUSTOM:
        return max(custom_numbers(), default=0)
    if is_custom(book):
        return len(_book_quests(str(book)) or [])
    qb = (_sets().get(book or BASE) or {}).get("questBook") or {}
    return int(qb.get("quests") or quest_count(book))


def quests_ready(book: str | None) -> list[int]:
    """The quests of a book that are transcribed and can be played, in order."""
    if book == CUSTOM:
        return custom_numbers()
    return [n for n in range(1, quest_book_size(book) + 1) if quest_file(book, n).exists()]


def quest_book_title(book: str | None) -> str:
    if book == CUSTOM:
        return CUSTOM_TITLE
    if is_custom(book):
        found = next((b for b in custom_books() if BOOK_PREFIX + b["id"] == book), None)
        return str(found.get("title") or "A custom quest book") if found else "A deleted custom quest book"
    s = _sets().get(book or BASE) or {}
    return str((s.get("questBook") or {}).get("title") or s.get("title") or book)


def public() -> list[dict[str, Any]]:
    """The sets for the board's screens: titles, heroes, whether it has a quest book (nothing secret)."""
    return [{"id": sid, "title": s["title"], "heroes": list(s.get("heroes", [])),
             "questBook": (s.get("questBook") or {}).get("title")} for sid, s in _sets().items()]
