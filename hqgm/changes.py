"""The one write path: every change to the game goes through here (issue #73).

The board's actions (hqgm.actions), Claude's tools (hqgm.gm_tools) and Claude's raw write_doc
(hqgm.mcp_tools) used to load, stamp and store game/state each in their own way. Now they all call
:func:`change`, which:

1. reads game/state and the quest map, and hands the rules a :class:`Draft`: a private copy of the state,
   the quest, ``fx`` = {"id", "ts"} for animations, and room for writes to other documents;
2. runs the caller's rules on the draft;
3. runs :func:`hqgm.rules.after_change.after_change` (quest events, the next round, won or lost);
4. stores the new game/state with ``rev = old + 1`` and ``by``, together with the draft's other writes, in
   one store transaction (:meth:`hqgm.store.DocStore.transaction`): all of them or none.

Starting a quest (Claude's load_quest and the board's restart) is :func:`start_quest`, for the same reason.

What it owns: finding the quest in the campaign's quest book (``ensure_quest``), the change cycle, stamping,
starting a quest, keeping only the map of the quest in play (``drop_other_quest_maps``). What it
does not own: the rules (hqgm.rules), parsing arguments (hqgm.actions), what each tool returns
(hqgm.gm_tools), or who may call what (server.py, mcp_tools.py).
"""

from __future__ import annotations

import copy
import json
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, cast

from . import deck as deckmod
from . import sets
from .rules import Illegal, intents
from .rules import campaign as camp
from .rules.after_change import after_change
from .rules.schema import Campaign, GameState, Quest
from .store import Doc, DocStore, VersionConflict, Write

# Who made a change, stamped into game/state.by; the first letter is the prefix of the change's fx ids
# (s12, z12: hqgm.rules.fx_rev reads the rev back from them).
By = Literal["server", "zargon"]


class RevMoved(Exception):
    """A change with ``expect_rev`` found game/state at another rev: something changed since the caller last
    looked, maybe this very change, sent before and applied, whose reply was lost on the way (issue #118)."""

    def __init__(self, expected: int, actual: int):
        super().__init__(f"game/state is at rev {actual}, not {expected}: it changed since you read it")
        self.expected = expected
        self.actual = actual


def quest_path(n: int) -> str:
    return f"zargon/quest{n}"


def quest_number(state: dict[str, Any] | None, requested: Any = None) -> int:
    """The quest to use: ``requested`` when given, else the one game/state names (default 1)."""
    if requested is not None:
        try:
            return int(requested)
        except (TypeError, ValueError):
            raise Illegal(f'"quest" must be a quest number such as 1, not {requested!r}.') from None
    return int((state or {}).get("quest") or 1)


def now_ms() -> int:
    return int(time.time() * 1000)


def game_state(doc: Doc) -> GameState:
    """A private copy of a stored game/state, typed for the rules. The store holds plain JSON dicts; the
    rules take :class:`hqgm.rules.schema.GameState`, which is the same dict with its keys known to mypy."""
    return cast(GameState, copy.deepcopy(doc.data))


def campaign_of(doc: Doc | None) -> Campaign | None:
    """A private copy of the stored campaign, typed for the rules (None: no campaign yet)."""
    return cast(Campaign, copy.deepcopy(doc.data)) if doc else None


async def ensure_quest(store: DocStore, n: int, fresh: bool = False, generation: int | None = None) -> Quest:
    """The private map of quest ``n``, loading it from the campaign's quest book (data/quests/<book>/, base
    without a campaign) into the store when missing.

    During a quest the stored copy is used, so the map cannot change under a game in progress. ``fresh``
    (when a quest starts) reads the file again: otherwise a copy stored long ago would hide every later fix to
    the quest file (Dave, 7 Dec 2026: Quest 3 replayed from a copy stored before quests had a ``win`` rule, so
    the quest never noticed it was won). Loading the map is its own write, outside any change: it only puts
    the quest file in the store. This is where the quest map's JSON becomes a typed :class:`Quest`: the file
    is trusted to have that shape (hqgm.quests checks it, ``scripts/quest_check.py``). ``generation``: the store
    generation the caller began in, so a map read for one campaign never lands in another (issue #120)."""
    doc = store.get(quest_path(n))
    if doc and not fresh:
        return cast(Quest, doc.data)
    cdoc = store.get("campaign")
    book = (cdoc.data.get("questBook") if cdoc else None) or sets.BASE
    f = sets.quest_file(book, n)
    if not f.exists():
        raise Illegal(f"Quest {n} is not available in {sets.quest_book_title(book)} (no {f.name}).")
    quest = cast(Quest, json.loads(f.read_text(encoding="utf-8")))
    if sets.is_custom(book):
        # A custom quest is numbered by its place in the campaign's book (hqgm.sets): game/state, completed and the
        # stored map all go by that number, whatever number the file has among the custom quests.
        quest["id"] = int(n)
    await store.transaction([Write(quest_path(n), quest)], generation=generation)
    return quest


@dataclass
class Draft:
    """One change in the making. The rules mutate ``state`` (a private copy) and may read and write other
    documents through :meth:`read` and :meth:`write`; nothing is stored until :func:`change` commits."""

    state: GameState
    quest: Quest
    fx: dict[str, Any]                     # {"id", "ts"} for animations this change writes
    rev: int                               # the rev game/state will have once this change is stored
    store: DocStore
    writes: list[Write] = field(default_factory=list)
    _versions: dict[str, int] = field(default_factory=dict)

    def read(self, path: str) -> dict[str, Any] | None:
        """A private copy of another document (None: missing). Its version is remembered, so a later
        :meth:`write` to it is refused if someone else wrote it in between."""
        doc = self.store.get(path)
        self._versions.setdefault(path, doc.version if doc else 0)
        return copy.deepcopy(doc.data) if doc else None

    def write(self, path: str, data: Mapping[str, Any], op: Literal["set", "merge"] = "merge") -> None:
        """Queue a write to another document, stored with game/state. Checked against the version seen by
        :meth:`read` (a document never read is written without a check)."""
        self.writes.append(Write(path, data, op, self._versions.get(path)))


async def commit(store: DocStore, base: Doc | None, state: GameState, by: By, also: list[Write] | None = None,
                 generation: int | None = None) -> Doc:
    """Store ``state`` as the next game/state after ``base`` (None: there is none yet), stamped ``rev = base's
    rev + 1`` and ``by``, together with ``also`` in one transaction. Raises VersionConflict, with nothing
    written, if game/state is no longer ``base`` or any other write is out of date, or (SaveSwitched) another
    campaign was opened since ``generation``."""
    state["rev"] = int((base.data.get("rev") if base else 0) or 0) + 1
    state["by"] = by
    writes = [*(also or []), Write("game/state", state, "set", base.version if base else 0)]
    return (await store.transaction(writes, generation=generation))["game/state"]


async def change(store: DocStore, by: By, fn: Callable[[Draft], Any], *, if_version: int | None = None,
                 clock: int | None = None, stop_on_ruling: bool = False,
                 expect_rev: int | None = None) -> tuple[Doc | None, Any, list[dict[str, Any]]]:
    """Apply one change to game/state. Returns (new game/state doc, what ``fn`` returned, events played).

    ``fn(draft)`` applies the rules to ``draft.state`` and may queue writes to other documents. It raises
    Illegal when the rules say no (nothing is stored). ``stop_on_ruling``: if ``fn`` returns a dict with
    ``needs_ruling``, nothing is stored either and the doc is None (Claude decides and calls again). Without
    it a ``needs_ruling`` is stored like any result: resolving a search draws the card and then asks Claude to
    place the monster, and the draw must stay. ``if_version``: refuse unless
    game/state is still at that version (write_doc's check). ``expect_rev``: refuse with :class:`RevMoved` unless
    game/state's rev is still that (Claude's tools, so a call repeated after a lost reply is not applied twice,
    issue #118). ``clock`` fixes the fx time (tests).
    """
    # The save this change reads. Loading the quest map awaits, and a campaign may be opened meanwhile: then the
    # writes are refused (SaveSwitched) instead of landing in the other campaign's save (issue #120).
    generation = store.generation
    current = store.get("game/state")
    if current is None:
        raise Illegal("No game yet: open the board once, or start a quest (load_quest).")
    qpath = quest_path(quest_number(current.data))
    quest = await ensure_quest(store, quest_number(current.data), generation=generation)
    current = store.get("game/state")              # re-read: another write may have landed during the await
    assert current is not None
    if if_version is not None and current.version != if_version:
        raise VersionConflict("game/state", if_version, current.version)
    if expect_rev is not None and int(current.data.get("rev") or 0) != expect_rev:
        raise RevMoved(expect_rev, int(current.data.get("rev") or 0))
    state = game_state(current)
    rev = int(state.get("rev") or 0) + 1
    fx: dict[str, Any] = {"id": f"{by[0]}{rev}", "ts": clock if clock is not None else now_ms()}
    qdoc = store.get(qpath)
    # The map's version is remembered as if read, so a write to it (Escape) is checked like any other.
    draft = Draft(state, quest, fx, rev, store, _versions={qpath: qdoc.version if qdoc else 0})
    result = fn(draft)
    if stop_on_ruling and isinstance(result, dict) and result.get("needs_ruling"):
        return None, result, []
    played = after_change(state, quest, fx)
    doc = await commit(store, current, state, by, draft.writes, generation)
    return doc, result, played


async def start_quest(store: DocStore, n: int, by: By, *, force: bool = True, create_campaign: bool = True,
                      clock: int | None = None) -> tuple[Doc, Quest, dict[str, int] | None, Campaign | None]:
    """Start quest ``n``: a fresh map from the quest file, the party with full Body and Mind and their
    campaign kit, and a new Treasure deck without the potions the heroes carry. Returns (game/state doc,
    quest, cards left out of the deck, campaign).

    Claude's load_quest and the board's restart both call it. ``force`` False refuses while a quest is in
    progress (load_quest without force). ``create_campaign`` stores a new campaign when there is none
    (load_quest); the board's restart before any campaign plays the starter kit and stores none.

    Deck, campaign and game/state are stored in one transaction. The after-change checks do not run here: a
    quest starts with nothing done yet, and its first action runs them.
    """
    generation = store.generation                  # as in change(): never start a quest in another campaign
    current = store.get("game/state")
    if current and current.data.get("phase") not in ("armory", "over") and not force:
        raise Illegal("A quest is in progress. End it first with end_quest (or pass force=true to throw it away).")
    quest = await ensure_quest(store, int(n), fresh=True, generation=generation)
    cdoc = store.get("campaign")
    campaign = campaign_of(cdoc)
    created: Campaign | None = None
    if campaign is None and create_campaign:
        campaign = created = camp.new_campaign()
    current = store.get("game/state")              # re-read after the await
    prev_rev = int((current.data.get("rev") if current else 0) or 0)
    state = intents.new_game(quest, prev_rev, clock if clock is not None else now_ms(), camp.party(campaign))
    if current and current.data.get("autoZargon"):
        state["autoZargon"] = True                 # the campaign's settings outlive the quest (issue #105)
    if current and current.data.get("zargonVoice"):
        state["zargonVoice"] = current.data["zargonVoice"]
    minus = None
    if campaign:
        # Mid-campaign the heroes come in with their campaign kit, not the starter kit.
        camp.apply_to_state(state, quest, campaign)
        minus = camp.carried_treasure(campaign)
    # A new attempt shuffles the whole Treasure deck again, less the potions the heroes bring in. Cards drawn
    # in an abandoned attempt are not kept.
    also = [Write("zargon/deck", deckmod.new_deck(quest["id"], minus, sets.enabled(campaign)))]
    if created is not None:
        also.append(Write("campaign", created, "set", 0))
    doc = await commit(store, current, state, by, also, generation)
    await drop_other_quest_maps(store, int(n))
    return doc, quest, minus, campaign


async def drop_other_quest_maps(store: DocStore, keep: int) -> list[str]:
    """Delete every stored quest map but quest ``keep``'s, and return the paths deleted (issue #79).

    Only the quest in play is ever read (game/state names it), and a quest that starts again reads its file
    afresh (:func:`ensure_quest`), so older maps were dead weight in every save. Run after a quest's start is
    committed, so a refused start leaves the map of the quest still in play, and when a save is loaded."""
    gone = [p for p in store.paths() if re.fullmatch(r"zargon/quest\d+", p) and p != quest_path(keep)]
    for p in gone:
        await store.delete(p)
    return gone
