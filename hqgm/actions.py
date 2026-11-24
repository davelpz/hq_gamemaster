"""Run a rules intent against the store: load the documents, apply it, write the result.

This is the I/O shell around :mod:`hqgm.rules.intents`. The WebSocket ``act`` op (server.py) and the
MCP tools (mcp_tools.py) both call :func:`act`, so the board and Claude go through the same code.

What it owns:
* finding the quest: ``game/state.quest`` names it (default 1); ``zargon/quest<N>`` is loaded from
  ``data/quests/quest<N>.json`` into the store the first time it is needed;
* stamping every server write to game/state with ``rev = old rev + 1`` and ``by = "server"``, so open
  boards accept it (board.js ignores only its own ``by == "board"`` echoes);
* :func:`migrate`: adding ``game/state.board`` to saves made before M3.

What it does not own: the rules themselves (hqgm.rules) and who may call what (server.py, mcp_tools.py).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from .rules import Illegal, intents
from .store import Doc, DocStore

DATA = Path(__file__).resolve().parent.parent / "data"
ACTIONS = ("new_game", "step", "open_door")


def quest_path(n: int) -> str:
    return f"zargon/quest{n}"


async def ensure_quest(store: DocStore, n: int) -> dict[str, Any]:
    """The private map of quest ``n``, loading it from data/quests/ into the store when missing."""
    doc = store.get(quest_path(n))
    if doc:
        return doc.data
    f = DATA / "quests" / f"quest{n}.json"
    if not f.exists():
        raise Illegal(f"Quest {n} is not available (no {f.name}).")
    quest = json.loads(f.read_text(encoding="utf-8"))
    await store.set(quest_path(n), quest)
    return quest


def _quest_number(state: dict[str, Any] | None, requested: Any = None) -> int:
    if requested is not None:
        return int(requested)
    return int((state or {}).get("quest") or 1)


async def act(store: DocStore, action: str, args: dict[str, Any], *, from_board: bool = True) -> Doc:
    """Apply one action and store the new game/state. Raises Illegal when the rules say no.

    ``from_board`` keeps the player-turn checks on. Claude's tools pass False where the action is a GM
    power rather than a player move (opening a door with a Genie spell).
    """
    if action not in ACTIONS:
        raise Illegal(f"Unknown action {action!r}. Known: {', '.join(ACTIONS)}.")
    current = store.get("game/state")
    if action != "new_game" and current is None:
        raise Illegal("No game yet. Start one with new_game.")
    quest = await ensure_quest(store, _quest_number(current.data if current else None, args.get("quest")))
    # Re-read after the await above: another write may have landed while the quest loaded.
    current = store.get("game/state")
    prev_rev = int((current.data.get("rev") if current else 0) or 0)

    if action == "new_game":
        state = intents.new_game(quest, prev_rev)
    else:
        state = copy.deepcopy(current.data)
        if action == "step":
            to = args.get("to")
            if not (isinstance(to, (list, tuple)) and len(to) == 2):
                raise Illegal('step needs "to": [x, y].')
            intents.step(state, quest, to, args.get("hero"))
        elif action == "open_door":
            key = args.get("key")
            if not isinstance(key, str):
                raise Illegal('open_door needs "key", for example "H:3:18".')
            intents.open_door(state, quest, key, args.get("hero"), check_turn=from_board)
    state["rev"] = prev_rev + 1
    state["by"] = "server"
    return await store.set("game/state", state, current.version if current else None)


async def migrate(store: DocStore) -> bool:
    """Bring a save from before M3 up to date. Returns True when it changed anything.

    * add ``game/state.board`` (the public part of the quest map the browser used to read from zargon/questN);
    * drop furniture ``note`` letters, which the old board copied into public state and which tell the
      players which room holds a quest note.
    """
    current = store.get("game/state")
    if current is None:
        return False
    quest = await ensure_quest(store, _quest_number(current.data))
    current = store.get("game/state")   # re-read after the await
    state = copy.deepcopy(current.data)
    changed = False
    if "board" not in state:
        state["board"] = intents.public_board(quest)
        changed = True
    for f in (state.get("furniture") or {}).values():
        if isinstance(f, dict) and "note" in f:
            del f["note"]
            changed = True
    if not changed:
        return False
    state["rev"] = int(current.data.get("rev") or 0) + 1
    state["by"] = "server"
    await store.set("game/state", state, current.version)
    return True
