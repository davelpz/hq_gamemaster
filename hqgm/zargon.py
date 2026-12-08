"""Zargon's tools as plain functions over the store (M5). mcp_tools.py wraps them for Claude; a future
in-process API agent (DESIGN.md section 10) can call them directly.

Every function returns a dict with ``ok``. On failure: ``error`` (a short code) and ``message`` (what to
change in the call). Writes to game/state are stamped ``by = "zargon"`` with ``rev = old + 1``, exactly like
write_doc, and are all-or-nothing: the rules work on a copy, which is stored only if every step was legal.

What it owns: loading game/state and the quest, the copy-apply-store cycle, timing. What it does not own:
the rules (hqgm.rules.zargon, hqgm.rules.movement).
"""

from __future__ import annotations

import copy
import time
from collections.abc import Callable
from typing import Any

from . import deck as deckmod
from .actions import ensure_quest, now_ms, quest_number
from .rules import Illegal, ending, events, items, search, spells
from .rules import campaign as camp
from .rules import zargon as rz
from .rules.intents import new_game
from .rules.reveal import log
from .store import DocStore, VersionConflict


def _fail(e: Exception, code: str = "illegal") -> dict[str, Any]:
    return {"ok": False, "error": code, "message": str(e)}


async def _load(store: DocStore) -> tuple[Any, dict[str, Any]]:
    doc = store.get("game/state")
    if doc is None:
        raise Illegal("No game yet: open the board once or ask Dave to restart the quest.")
    quest = await ensure_quest(store, quest_number(doc.data))
    return store.get("game/state"), quest   # re-read after the await


async def _mutate(store: DocStore, fn: Callable[[dict[str, Any], dict[str, Any], int, dict[str, Any]], Any]) -> dict[str, Any]:
    """Run ``fn(state_copy, quest, new_rev, fx)`` and store the result. Returns {"ok", "version", "rev", "result"}."""
    t0 = time.perf_counter()
    try:
        doc, quest = await _load(store)
        state = copy.deepcopy(doc.data)
        rev = int(state.get("rev") or 0) + 1
        fx = {"id": f"z{rev}", "ts": now_ms()}
        result = fn(state, quest, rev, fx)
        if isinstance(result, dict) and result.get("needs_ruling"):
            return {"ok": True, "result": result}          # nothing applied; the caller reports the ruling
        played = events.check(state, quest, fx, rev, fx["ts"])     # a Zargon move can set off a quest note too
        if played and isinstance(result, dict):
            result = {**result, "events": played}
        ending.check(state, quest)                                 # won or lost now? (issue #38)
        state["rev"], state["by"] = rev, "zargon"
        new = await store.set("game/state", state, doc.version)
    except Illegal as e:
        return _fail(e)
    except VersionConflict as e:
        return _fail(e, "version_conflict") | {"message": f"{e}. The board changed at the same moment: call again."}
    return {"ok": True, "version": new.version, "rev": rev, "result": result,
            "serverMs": round((time.perf_counter() - t0) * 1000, 1)}


async def get_situation(store: DocStore) -> dict[str, Any]:
    try:
        doc, quest = await _load(store)
    except Illegal as e:
        return _fail(e)
    return {"ok": True, "version": doc.version, **rz.situation(doc.data, quest)}


async def monster_options(store: DocStore, monster: str) -> dict[str, Any]:
    try:
        doc, quest = await _load(store)
        return {"ok": True, **rz.monster_options(doc.data, quest, monster)}
    except Illegal as e:
        return _fail(e)


async def zargon_turn(store: DocStore, actions: list[dict[str, Any]], narration: str = "") -> dict[str, Any]:
    out = await _mutate(store, lambda s, q, rev, fx: rz.zargon_turn(s, q, actions, narration, fx))
    if out["ok"]:
        out.update(out.pop("result"))
    return out


async def narrate(store: DocStore, cards: dict[str, Any], text: str = "", note: dict[str, Any] | None = None,
                  card: dict[str, Any] | None = None) -> dict[str, Any]:
    out = await _mutate(store, lambda s, q, rev, fx: rz.narrate(s, text, rev, fx["ts"], cards, note, card))
    out.pop("result", None)
    return out


async def gm_adjust(store: DocStore, patch: dict[str, Any], reason: str) -> dict[str, Any]:
    out = await _mutate(store, lambda s, q, rev, fx: rz.gm_adjust(s, q, patch, reason))
    if out["ok"]:
        out["changed"] = out.pop("result")
    return out


async def resolve_request(store: DocStore, index: int | None = None, ruling: str | None = None) -> dict[str, Any]:
    """Apply an open request. A treasure draw also updates zargon/deck (stored first, then game/state)."""
    deck_doc = store.get("zargon/deck")
    patch_box: dict[str, Any] = {}

    def run(s, q, rev, fx):
        res, patch = search.resolve_request(s, q, deck_doc.data if deck_doc else None, index, ruling, rev, fx["ts"], fx)
        patch_box["patch"] = patch
        return res

    # Work out the result on copies first; store the deck draw only when game/state is stored too.
    t0 = time.perf_counter()
    try:
        doc, quest = await _load(store)
        state = copy.deepcopy(doc.data)
        rev = int(state.get("rev") or 0) + 1
        result = run(state, quest, rev, {"id": f"z{rev}", "ts": now_ms()})
        state["rev"], state["by"] = rev, "zargon"
        if patch_box.get("patch"):
            await store.merge("zargon/deck", patch_box["patch"], deck_doc.version)
        new = await store.set("game/state", state, doc.version)
    except Illegal as e:
        return _fail(e)
    except VersionConflict as e:
        return _fail(e, "version_conflict") | {"message": f"{e}. Something changed at the same moment: call again."}
    return {"ok": True, "version": new.version, "rev": rev, **result,
            "serverMs": round((time.perf_counter() - t0) * 1000, 1)}


async def cast_spell(store: DocStore, caster: str, spell: str, target: str | None = None, door: str | None = None,
                     at_death: bool = False, direction: str | None = None, adjacent_casters: int = 0,
                     item: str | None = None) -> dict[str, Any]:
    """A hero spell (caster = a hero id) or a Dread spell (caster = a monster id)."""
    def run(s, q, rev, fx):
        if caster in s["heroes"]:
            return spells.cast_hero_spell(s, q, caster, spell, target, fx, door=door, at_death=at_death)
        return spells.cast_dread_spell(s, q, caster, spell, target, fx, direction=direction,
                                       adjacent_casters=adjacent_casters, item=item)
    out = await _mutate(store, run)
    if out["ok"]:
        res = out.pop("result")
        if res.get("needs_ruling"):
            return {"ok": False, "error": "needs_ruling", "message": res["needs_ruling"]}
        qmons = res.pop("questMonsters", None)
        if qmons is not None:
            # Escape: the caster went back into the private quest map at its escape square.
            doc = store.get("game/state")
            qpath = f"zargon/quest{quest_number(doc.data)}"
            await store.merge(qpath, {"monsters": qmons})
        out.update(res)
    return out


async def use_item(store: DocStore, hero: str, item: str, target: str | None = None) -> dict[str, Any]:
    out = await _mutate(store, lambda s, q, rev, fx: items.use_item(s, q, hero, item, target, rev, fx["ts"]))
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
    words), the rewards paid and what became of the fallen."""
    try:
        doc, quest = await _load(store)
        if doc.data.get("phase") == "armory":
            raise Illegal("The quest is already over; the armory is open. Next: load_quest.")
        cdoc = store.get("campaign")
        campaign = copy.deepcopy(cdoc.data) if cdoc else camp.new_campaign()
        summary = camp.end_quest(campaign, doc.data, quest, outcome, reward_each, give)
        state = copy.deepcopy(doc.data)
        camp.to_armory(state, quest, campaign)
        for line in summary["rewards"]:
            log(state, line, True)
        log(state, f"Quest {quest['id']} is over ({outcome}). Body, Mind and spells are restored. The armory is open.", True)
        state["rev"], state["by"] = int(state.get("rev") or 0) + 1, "zargon"
        state["note"] = camp.ending_note(quest, outcome, summary, epilogue, f"end{quest['id']}-{state['rev']}", now_ms())
        await store.set("campaign", campaign, cdoc.version if cdoc else None)
        new = await store.set("game/state", state, doc.version)
    except Illegal as e:
        return _fail(e)
    except VersionConflict as e:
        return _fail(e, "version_conflict")
    return {"ok": True, "version": new.version, **summary, "lostArtifacts": campaign.get("lostArtifacts", [])}


async def load_quest(store: DocStore, quest_no: int, force: bool = False) -> dict[str, Any]:
    """Start quest ``quest_no`` with the campaign heroes: fresh map, full Body and Mind, a new Treasure deck
    without the potions the heroes carry. Normally after end_quest; ``force`` replaces a quest in progress."""
    try:
        doc = store.get("game/state")
        if doc and doc.data.get("phase") not in ("armory", "over") and not force:
            raise Illegal("A quest is in progress. End it first with end_quest (or pass force=true to throw it away).")
        quest = await ensure_quest(store, int(quest_no), fresh=True)     # the quest file as it is now
        cdoc = store.get("campaign")
        campaign = cdoc.data if cdoc else camp.new_campaign()
        doc = store.get("game/state")
        state = new_game(quest, int((doc.data.get("rev") if doc else 0) or 0), now_ms(), camp.party(campaign))
        camp.apply_to_state(state, quest, campaign)
        state["rev"] += 1
        state["by"] = "zargon"
        minus = camp.carried_treasure(campaign)
        await store.set("zargon/deck", deckmod.new_deck(quest["id"], minus))
        if not cdoc:
            await store.set("campaign", campaign)
        new = await store.set("game/state", state, doc.version if doc else None)
    except Illegal as e:
        return _fail(e)
    except VersionConflict as e:
        return _fail(e, "version_conflict")
    return {"ok": True, "version": new.version, "quest": quest["id"], "name": quest["name"], "goal": quest.get("goal"),
            "deckWithout": minus, "lostArtifacts": campaign.get("lostArtifacts", [])}


async def trigger_event(store: DocStore, letter: str, escort: str | None = None) -> dict[str, Any]:
    out = await _mutate(store, lambda s, q, rev, fx: rz.trigger_event(s, q, letter, rev, fx["ts"], escort))
    if out["ok"]:
        out.update(out.pop("result"))
    return out


async def place_monster(store: DocStore, kind: str, at: list[int], name: str | None = None,
                        monster_id: str | None = None) -> dict[str, Any]:
    out = await _mutate(store, lambda s, q, rev, fx: rz.place_monster(s, q, kind, at, name, monster_id))
    if out["ok"]:
        out["monster"] = out.pop("result")
    return out
