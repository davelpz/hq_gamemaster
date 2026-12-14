"""Save schema versions and the ordered steps that bring an old save up to date (issue #11).

Saves outlive the code that wrote them: a session file from last week must still load after the game
grows. Each document that changes shape carries ``schemaVersion`` (an int; a save written before versions
existed has none, which counts as 0). On startup :func:`migrate_store` runs, in order, every step above the
document's version, then stamps the new version. Each step takes the document from version N-1 to N.

What it owns: the step lists (:data:`STATE_STEPS` for game/state, :data:`CAMPAIGN_STEPS` for the campaign),
running them on a store, and the rule that a save from a newer version of the code is never played: it is
refused before it is opened (:func:`check_save`, :class:`SaveTooNew`), so nothing writes to it (issue #125).
Before a migration changes anything, the whole save is backed up as ``...-premigrate.json`` in its history
folder, which ``--restore`` takes like any round backup.
What it does not own: the version numbers new documents are born with (``STATE_SCHEMA`` and
``CAMPAIGN_SCHEMA`` in hqgm.rules, used by new_game and new_campaign; a test checks they match the number of
steps here) and the rules the steps call.

Changing the shape of game/state or the campaign:
1. write a step function here (pure: it changes the dict in place, given the quest map),
2. append it to the list with a one-line description,
3. bump ``STATE_SCHEMA`` / ``CAMPAIGN_SCHEMA`` in hqgm/rules/__init__.py,
4. add a test that an old document comes out right (tests/test_migrations.py).
A step must not fail on a document that already has the change: saves from before versions existed may
have had some of the early patches applied by the old ad hoc migration.
"""

from __future__ import annotations

import copy
import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from . import sets
from .changes import drop_other_quest_maps, ensure_quest, quest_number
from .rules import CAMPAIGN_SCHEMA, STATE_SCHEMA, events, intents, reveal
from .rules.allies import add_ally
from .rules.schema import GameState, Quest
from .store import DocStore, read_save

log = logging.getLogger("hqgm")


@dataclass(frozen=True)
class Step:
    """One migration: takes a document from version ``to - 1`` to ``to``."""
    to: int
    what: str
    run: Callable[[dict[str, Any], Quest], None]   # (document, quest map)


# ----- game/state -----

def _m3_public_board(state: dict[str, Any], quest: Quest) -> None:
    """M3: the board stops reading the private quest map. game/state gets ``board`` (the public part of the
    map), and furniture ``note`` letters, which the old board copied into public state and which tell the
    players which room holds a quest note, are removed."""
    if "board" not in state:
        state["board"] = intents.public_board(quest)
    for f in (state.get("furniture") or {}).values():
        if isinstance(f, dict):
            f.pop("note", None)


def _allies_from_events(state: dict[str, Any], quest: Quest) -> None:
    """Playtest, 28 Nov 2026: an event with an ally (Quest 2's X) played before allies were drawn. Put him on
    the board where the note says, escorted by the hero whose turn it is (gm_adjust can change both)."""
    for letter in state.get("notesTaken") or []:
        note = (quest.get("notes") or {}).get(letter) or {}
        if note.get("kind") != "event":
            continue
        for e in events.effects_of(note):      # the note's addAlly, old format or new (issue #6)
            ally = e.get("ally") if e.get("do") == "addAlly" else None
            if ally and ally["id"] not in (state.get("allies") or {}):
                add_ally(cast(GameState, state), ally, state.get("active") if state.get("phase") == "heroes" else None)


def _parchment(state: dict[str, Any], quest: Quest) -> None:
    """29 Nov 2026: the quest's parchment text joins ``board``, so the board can show it again."""
    board = state.setdefault("board", intents.public_board(quest))
    if quest.get("parchment") and not board.get("parchment"):
        board["parchment"] = quest["parchment"]


# The board drew these allies from its own table before the quest file carried a token (issue #6).
LEGACY_ALLY_TOKENS = {"ragnar": ("#8a6d1f", "R")}


def _ally_tokens(state: dict[str, Any], quest: Quest) -> None:
    """Issue #6: an ally's token color and letter come from the quest file, not from board.js. Allies already on
    the board in a save get the ones the board used to draw."""
    for aid, a in (state.get("allies") or {}).items():
        color, init = LEGACY_ALLY_TOKENS.get(aid, (None, None))
        if color and not a.get("color"):
            a["color"] = color
        if init and not a.get("init"):
            a["init"] = init


def _hidden_stairs(state: dict[str, Any], quest: Quest) -> None:
    """A quest that starts the heroes away from the stairway (Quests 6 and 9) hides it until a hero sees it.
    A game in progress hides it now unless one of its squares is already explored."""
    board = state.get("board")
    if quest.get("start") and isinstance(board, dict) and "stairsHidden" not in board:
        board["stairsHidden"] = True
        reveal.stairs_check(cast(GameState, state))


STATE_STEPS: list[Step] = [
    Step(1, "public board info added, furniture notes removed (M3)", _m3_public_board),
    Step(2, "allies placed for ally events already played", _allies_from_events),
    Step(3, "quest parchment added to the public board", _parchment),
    Step(4, "ally tokens (color, letter) stored with the ally", _ally_tokens),
    Step(5, "the stairway hidden until seen in quests that start elsewhere", _hidden_stairs),
]


# ----- campaign -----

def _party(campaign: dict[str, Any], quest: Quest) -> None:
    """Issue #1: the campaign names who plays and in what order (``party``). Before, the heroes were the four
    2021 heroes, stored in turn order."""
    campaign.setdefault("party", list(campaign.get("heroes") or {}))


def _sets(campaign: dict[str, Any], quest: Quest) -> None:
    """Issue #66: a campaign names the quest book it plays and the sets its party may come from. Every campaign
    from before sets plays the base game."""
    campaign.setdefault("questBook", sets.BASE)
    campaign.setdefault("heroSets", [sets.BASE])


CAMPAIGN_STEPS: list[Step] = [
    Step(1, "party (who plays, in turn order) added", _party),
    Step(2, "quest book and hero sets (the base game) added", _sets),
]


# ----- running them -----

def upgrade(doc: dict[str, Any], quest: Quest, steps: list[Step], latest: int) -> list[str]:
    """Run the steps ``doc`` has not had, in place. Returns what was done (empty: already up to date).

    A document from a newer version of the code is left as it is: guessing what it means could lose data.
    Raises ValueError for it, so the caller can say so.
    """
    have = int(doc.get("schemaVersion") or 0)
    if have > latest:
        raise ValueError(f"schemaVersion {have} is newer than this code knows ({latest}); update the code")
    done = []
    for step in steps:
        if step.to > have:
            step.run(doc, quest)
            done.append(step.what)
    doc["schemaVersion"] = latest
    return done if have < latest else []


class SaveTooNew(Exception):
    """A save written by a newer version of the code than this one (issue #125): a document's ``schemaVersion``
    is higher than this code knows. It is never opened: playing it would write it back in a shape neither
    version expects (an older branch checked out to look at a pull request, run against the live saves/)."""

    def __init__(self, path: Path | None, what: str, have: int, know: int, build: str | None):
        written = f"by version {build}" if build else "by a newer version of the game"
        super().__init__(f"the save {path} was written {written}: its {what} has schema {have}, and this version "
                         f"knows up to {know}. It was not opened, so it is unchanged. Update this copy of the game "
                         f"(git pull on main) and start it again.")
        self.path, self.what, self.have, self.know, self.build = path, what, have, know, build


def too_new(docs: Mapping[str, Any]) -> tuple[str, int, int] | None:
    """(document, its schema, the newest this code knows) for the first document of a save (path -> data) that a
    newer version of the code wrote, or None."""
    for path, latest in (("game/state", STATE_SCHEMA), ("campaign", CAMPAIGN_SCHEMA)):
        data = docs.get(path)
        have = int(data.get("schemaVersion") or 0) if isinstance(data, dict) else 0
        if have > latest:
            return path, have, latest
    return None


def check_save(path: Path) -> None:
    """Refuse a save file this code must not open, before anything opens it: raises SaveUnreadable (hqgm.store)
    for one that cannot be read, SaveTooNew for one a newer version wrote. A missing file is fine (a new slot)."""
    docs = read_save(path)
    if docs is None:
        return
    newer = too_new({p: d.data for p, d in docs.items()})
    if newer:
        try:
            build = json.loads(path.read_text(encoding="utf-8")).get("build")
        except (OSError, ValueError, AttributeError):
            build = None
        raise SaveTooNew(path, *newer, build=build if isinstance(build, str) else None)


async def migrate_store(store: DocStore, backup: Callable[[str], Any] | None = None) -> list[str]:
    """Bring game/state and the campaign in ``store`` up to date. Returns a line per step run, for the log.

    game/state gets ``rev + 1`` and ``by = "server"`` like any server write, so an open board takes it.
    The maps of quests no longer in play are dropped too (issue #79): saves from before kept every quest map
    ever loaded. That is no schema step: nothing in game/state changes shape.

    Every change is worked out on copies first. If there is any, ``backup("premigrate")`` (the server's
    RoundBackups.write) saves the whole store as it was before anything is written, so a step with a bug costs
    nothing (issue #125). A document too new for this code raises SaveTooNew with nothing written; the server
    refuses such a save before opening it (:func:`check_save`), so that is a last guard.
    """
    newer = too_new({p: d.data for p in ("game/state", "campaign") if (d := store.get(p)) is not None})
    if newer:
        raise SaveTooNew(store.save_path, *newer, build=None)
    out: list[str] = []
    current = store.get("game/state")
    quest: Quest | None = None
    state = campaign = None
    state_done: list[str] = []
    campaign_done: list[str] = []
    if current is not None:
        quest = await ensure_quest(store, quest_number(current.data))      # only adds the map when missing
        current = store.get("game/state")   # re-read after the await
    if current is not None and quest is not None:
        state = copy.deepcopy(current.data)
        state_done = upgrade(state, quest, STATE_STEPS, STATE_SCHEMA)
    cdoc = store.get("campaign")
    if cdoc is not None:
        campaign = copy.deepcopy(cdoc.data)
        campaign_done = upgrade(campaign, {}, CAMPAIGN_STEPS, CAMPAIGN_SCHEMA)
    keep = quest_number(current.data) if current is not None else None
    stale = [p for p in store.paths() if p.startswith("zargon/quest") and keep is not None and p != f"zargon/quest{keep}"]
    if (state_done or campaign_done or stale) and backup is not None:
        written = backup("premigrate")
        log.info("before migrating, the save was backed up%s", f" as {written.name}" if written else "")
    if current is not None and keep is not None:
        out += [f"{p}: dropped (only the quest in play keeps its map)"
                for p in await drop_other_quest_maps(store, keep)]
    if current is not None and state is not None and state_done:
        state["rev"] = int(current.data.get("rev") or 0) + 1
        state["by"] = "server"
        await store.set("game/state", state, current.version)
        out += [f"game/state: {d}" for d in state_done]
    if cdoc is not None and campaign is not None and campaign_done:
        await store.set("campaign", campaign, cdoc.version)
        out += [f"campaign: {d}" for d in campaign_done]
    return out
