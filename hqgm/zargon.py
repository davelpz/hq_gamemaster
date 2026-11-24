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
from typing import Any, Callable

from .actions import _quest_number, ensure_quest, now_ms
from .rules import Illegal
from .rules import zargon as rz
from .store import DocStore, VersionConflict


def _fail(e: Exception, code: str = "illegal") -> dict[str, Any]:
    return {"ok": False, "error": code, "message": str(e)}


async def _load(store: DocStore) -> tuple[Any, dict[str, Any]]:
    doc = store.get("game/state")
    if doc is None:
        raise Illegal("No game yet: open the board once or ask Dave to restart the quest.")
    quest = await ensure_quest(store, _quest_number(doc.data))
    return store.get("game/state"), quest   # re-read after the await


async def _mutate(store: DocStore, fn: Callable[[dict[str, Any], dict[str, Any], int, dict[str, Any]], Any]) -> dict[str, Any]:
    """Run ``fn(state_copy, quest, new_rev, fx)`` and store the result. Returns {"ok", "version", "rev", "result"}."""
    t0 = time.perf_counter()
    try:
        doc, quest = await _load(store)
        state = copy.deepcopy(doc.data)
        rev = int(state.get("rev") or 0) + 1
        result = fn(state, quest, rev, {"id": f"z{rev}", "ts": now_ms()})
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


async def place_monster(store: DocStore, kind: str, at: list[int], name: str | None = None,
                        monster_id: str | None = None) -> dict[str, Any]:
    out = await _mutate(store, lambda s, q, rev, fx: rz.place_monster(s, q, kind, at, name, monster_id))
    if out["ok"]:
        out["monster"] = out.pop("result")
    return out
