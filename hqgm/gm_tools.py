"""Zargon's tools as plain functions over the store (M5). mcp_tools.py wraps them for Claude; a future
in-process API agent (DESIGN.md section 10) can call them directly. (Named hqgm/zargon.py before issue #73;
the rules behind them are hqgm.rules.zargon.)

Every function returns a dict with ``ok``. On failure: ``error`` (a short code) and ``message`` (what to
change in the call). Every change goes through :func:`hqgm.changes.change`, the one write path: the rules
work on a copy, the after-change checks run, and game/state (stamped ``by = "zargon"``, ``rev = old + 1``) is
stored with any other document the change touches, all or nothing.

What it owns: calling the rules for each tool and shaping what Claude gets back, timing. What it does not
own: the rules (hqgm.rules.zargon, hqgm.rules.search, spells, items, campaign), loading and storing
(hqgm.changes).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from . import sets
from .changes import Draft, change, ensure_quest, quest_number, start_quest
from .rules import Illegal, items, search, spells
from .rules import campaign as camp
from .rules import zargon as rz
from .rules.reveal import log
from .rules.schema import Campaign, Quest
from .store import DocStore, VersionConflict
from .version import build_label


def _fail(e: Exception, code: str = "illegal") -> dict[str, Any]:
    return {"ok": False, "error": code, "message": str(e)}


def _conflict(e: VersionConflict) -> dict[str, Any]:
    return _fail(e, "version_conflict") | {"message": f"{e}. The board changed at the same moment: call again."}


async def _load(store: DocStore) -> tuple[Any, Quest]:
    """game/state and the quest map, for the tools that only read."""
    doc = store.get("game/state")
    if doc is None:
        raise Illegal("No game yet: open the board once or ask Dave to restart the quest.")
    quest = await ensure_quest(store, quest_number(doc.data))
    return store.get("game/state"), quest   # re-read after the await


async def _mutate(store: DocStore, fn: Callable[[Draft], Any], stop_on_ruling: bool = True) -> dict[str, Any]:
    """Run ``fn(draft)`` as one change by Zargon. Returns {"ok", "version", "rev", "result"} (plus "events"
    in the result when quest notes played), or {"ok", "result"} with nothing stored when the result asks for
    a ruling (unless ``stop_on_ruling`` is False: see :func:`hqgm.changes.change`)."""
    t0 = time.perf_counter()
    try:
        doc, result, played = await change(store, "zargon", fn, stop_on_ruling=stop_on_ruling)
    except Illegal as e:
        return _fail(e)
    except VersionConflict as e:
        return _conflict(e)
    if doc is None:
        return {"ok": True, "result": result}          # nothing applied; the caller reports the ruling
    if played and isinstance(result, dict):
        result = {**result, "events": played}
    return {"ok": True, "version": doc.version, "rev": doc.data.get("rev"), "result": result,
            "serverMs": round((time.perf_counter() - t0) * 1000, 1)}


async def get_situation(store: DocStore) -> dict[str, Any]:
    try:
        doc, quest = await _load(store)
    except Illegal as e:
        return _fail(e)
    # "build": which code the server runs (hqgm.version), so a session can tell a server not restarted since a
    # change from one that has it. "campaign": which campaign is open and the quest book it plays (issue #66).
    return {"ok": True, "version": doc.version, "build": build_label(), "campaign": campaign_info(store),
            **rz.situation(doc.data, quest)}


def campaign_info(store: DocStore) -> dict[str, Any]:
    """The open campaign for Claude: its save slot's name (None for a single save file), the quest book played
    and the sets turned on. Claude cannot switch campaigns; the players do that on the board."""
    cdoc = store.get("campaign")
    book = (cdoc.data.get("questBook") if cdoc else None) or sets.BASE
    return {"name": store.info.get("name"), "slot": store.info.get("slot"), "questBook": book,
            "questBookTitle": sets.quest_book_title(book), "sets": sets.enabled(cdoc.data if cdoc else None)}


async def monster_options(store: DocStore, monster: str) -> dict[str, Any]:
    try:
        doc, quest = await _load(store)
        return {"ok": True, **rz.monster_options(doc.data, quest, monster)}
    except Illegal as e:
        return _fail(e)


async def zargon_turn(store: DocStore, actions: list[dict[str, Any]], narration: str = "") -> dict[str, Any]:
    out = await _mutate(store, lambda d: rz.zargon_turn(d.state, d.quest, actions, narration, d.fx))
    if out["ok"]:
        out.update(out.pop("result"))
    return out


async def narrate(store: DocStore, cards: dict[str, Any], text: str = "", note: dict[str, Any] | None = None,
                  card: dict[str, Any] | None = None) -> dict[str, Any]:
    out = await _mutate(store, lambda d: rz.narrate(d.state, text, d.rev, d.fx["ts"], cards, note, card))
    out.pop("result", None)
    return out


async def gm_adjust(store: DocStore, patch: dict[str, Any], reason: str) -> dict[str, Any]:
    out = await _mutate(store, lambda d: rz.gm_adjust(d.state, d.quest, patch, reason))
    if out["ok"]:
        out["changed"] = out.pop("result")
    return out


async def resolve_request(store: DocStore, index: int | None = None, ruling: str | None = None) -> dict[str, Any]:
    """Apply an open request. A treasure draw also updates zargon/deck, stored with game/state."""
    def run(d: Draft) -> dict[str, Any]:
        res, patch = search.resolve_request(d.state, d.quest, d.read("zargon/deck"), index, ruling, d.rev,
                                            d.fx["ts"], d.fx)
        if patch:
            d.write("zargon/deck", patch)
        return res
    out = await _mutate(store, run, stop_on_ruling=False)   # the draw is kept even when Claude must place the monster
    if out["ok"]:
        out.update(out.pop("result"))
    return out


async def cast_spell(store: DocStore, caster: str, spell: str, target: str | None = None, door: str | None = None,
                     at_death: bool = False, direction: str | None = None, adjacent_casters: int = 0,
                     item: str | None = None) -> dict[str, Any]:
    """A hero spell (caster = a hero id) or a Dread spell (caster = a monster id)."""
    def run(d: Draft) -> dict[str, Any]:
        if caster in d.state["heroes"]:
            return spells.cast_hero_spell(d.state, d.quest, caster, spell, target, d.fx, door=door, at_death=at_death)
        res = spells.cast_dread_spell(d.state, d.quest, caster, spell, target, d.fx, direction=direction,
                                      adjacent_casters=adjacent_casters, item=item)
        qmons = res.pop("questMonsters", None)
        if qmons is not None:
            # Escape: the caster goes back into the private quest map at its escape square, stored with
            # game/state (before #73 it was written afterwards, without a version check).
            d.write(f"zargon/quest{d.quest['id']}", {"monsters": qmons})
        return res
    out = await _mutate(store, run)
    if out["ok"]:
        res = out.pop("result")
        if res.get("needs_ruling"):
            return {"ok": False, "error": "needs_ruling", "message": res["needs_ruling"]}
        out.update(res)
    return out


async def use_item(store: DocStore, hero: str, item: str, target: str | None = None) -> dict[str, Any]:
    out = await _mutate(store, lambda d: items.use_item(d.state, d.quest, hero, item, target, d.rev, d.fx["ts"]))
    if out["ok"]:
        res = out.pop("result")
        if res.get("needs_ruling"):
            return {"ok": False, "error": "needs_ruling", "message": res["needs_ruling"]}
        out.update(res)
    return out


async def get_campaign(store: DocStore) -> dict[str, Any]:
    doc = store.get("campaign")
    if not doc:
        return {"ok": True, "exists": False, "message": "No campaign yet: it starts when the first quest ends (end_quest)."}
    return {"ok": True, "exists": True, "version": doc.version, **doc.data}


async def end_quest(store: DocStore, outcome: str, reward_each: int = 0,
                    give: dict[str, str | None] | None = None, epilogue: str | None = None) -> dict[str, Any]:
    """Close the current quest into the campaign and open the armory (game/state phase "armory"). Every board
    shows the ending scroll (game/state.note, kind "ending"): the outcome, ``epilogue`` (Claude's closing
    words), the rewards paid and what became of the fallen. Campaign and game/state are stored together."""
    box: dict[str, Any] = {}

    def run(d: Draft) -> None:
        if d.state.get("phase") == "armory":
            raise Illegal("The quest is already over; the armory is open. Next: load_quest.")
        campaign: Campaign = d.read("campaign") or camp.new_campaign()  # type: ignore[assignment]
        summary = camp.end_quest(campaign, d.state, d.quest, outcome, reward_each, give)
        camp.to_armory(d.state, d.quest, campaign)
        for line in summary["rewards"]:
            log(d.state, line, True)
        log(d.state, f"Quest {d.quest['id']} is over ({outcome}). Body, Mind and spells are restored. The armory is open.",
            True)
        d.state["note"] = camp.ending_note(d.quest, outcome, summary, epilogue, f"end{d.quest['id']}-{d.rev}", d.fx["ts"],
                                        d.state)
        d.write("campaign", campaign, "set")
        box.update(summary=summary, campaign=campaign)
    try:
        doc, _, _ = await change(store, "zargon", run)
    except Illegal as e:
        return _fail(e)
    except VersionConflict as e:
        return _fail(e, "version_conflict")
    assert doc is not None
    return {"ok": True, "version": doc.version, **box["summary"], "lostArtifacts": box["campaign"].get("lostArtifacts", [])}


async def load_quest(store: DocStore, quest_no: int, force: bool = False) -> dict[str, Any]:
    """Start quest ``quest_no`` with the campaign heroes: fresh map, full Body and Mind, a new Treasure deck
    without the potions the heroes carry. Normally after end_quest; ``force`` replaces a quest in progress."""
    try:
        doc, quest, minus, campaign = await start_quest(store, int(quest_no), "zargon", force=force)
    except Illegal as e:
        return _fail(e)
    except VersionConflict as e:
        return _fail(e, "version_conflict")
    return {"ok": True, "version": doc.version, "quest": quest["id"], "name": quest["name"], "goal": quest.get("goal"),
            "deckWithout": minus, "lostArtifacts": (campaign or {}).get("lostArtifacts", [])}


async def trigger_event(store: DocStore, letter: str, escort: str | None = None) -> dict[str, Any]:
    out = await _mutate(store, lambda d: rz.trigger_event(d.state, d.quest, letter, d.rev, d.fx["ts"], escort))
    if out["ok"]:
        out.update(out.pop("result"))
    return out


async def place_monster(store: DocStore, kind: str, at: list[int], name: str | None = None,
                        monster_id: str | None = None) -> dict[str, Any]:
    out = await _mutate(store, lambda d: rz.place_monster(d.state, d.quest, kind, at, name, monster_id))
    if out["ok"]:
        out["monster"] = out.pop("result")
    return out
