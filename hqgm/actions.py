"""Run a rules intent against the store: load the documents, apply it, write the result.

This is the I/O shell around :mod:`hqgm.rules`. The WebSocket ``act`` op (server.py) and the MCP tools
(mcp_tools.py) both call :func:`act`, so the board and Claude go through the same code. Since M4 it is
the only way a browser changes the game.

What it owns:
* finding the quest: ``game/state.quest`` names it (default 1); ``zargon/quest<N>`` is loaded from
  ``data/quests/quest<N>.json`` into the store the first time it is needed;
* :func:`apply_action`: the pure dispatch from an action name to the rules function (golden-game replays
  call it directly, without a store);
* stamping every server write to game/state with ``rev = old rev + 1`` and ``by = "server"``, and giving
  new ``fx`` events a deterministic id ``s<rev>`` plus the server time;
* running :func:`hqgm.rules.turns.settle` after every write (here and in :func:`zargon_merge`), so the
  next round starts as soon as Zargon is done and the last defense is rolled;
* :func:`migrate`: bringing saves from before M3 up to date.

What it does not own: the rules themselves (hqgm.rules) and who may call what (server.py, mcp_tools.py).
"""

from __future__ import annotations

import copy
import json
import time
from pathlib import Path
from typing import Any

from . import deck as deckmod
from .rules import Illegal, campaign as camp, combat, intents, items, spells, turns
from .store import Doc, DocStore

DATA = Path(__file__).resolve().parent.parent / "data"
# Every action a browser may send with {"op": "act", "action": ...}, and what each needs.
ACTIONS = {
    "new_game": "",
    "roll_move": "",
    "step": '"to": [x, y], optional "last": true on the final square of a move',
    "undo_move": "",
    "open_door": '"key", for example "H:3:18"',
    "attack": '"monster": a monster id; optional "weapon": any weapon the hero carries, or "fists"',
    "defend": 'optional "pid": the first entry of game/state.pending',
    "request": '"kind": treasure, secret, traps, spell or other',
    "end_turn": "",
    "adjust_body": '"hero" and "delta": +1 or -1',
    "cast_spell": '"spell", "target" (hero or monster id), or "door" for Genie opening a door',
    "use_item": '"item", optional "target" (Holy Water, Elixir of Life, Rod of Telekinesis)',
    "give_item": '"item" and "to" (another hero), on the giver\'s turn',
    "free_hero": '"target": the hero held by vines (yourself or a hero next to you)',
    "pick_up": '"furniture": the id of a piece the quest lets heroes carry (Quest 4\'s chests)',
    "jump": '"trap": [x, y] of a known trap next to the hero, "to": [x, y] the landing square beyond it',
    "disarm": '"trap": [x, y] of a found, unsprung trap next to the hero (the Dwarf, or a Tool Kit)',
    "ally_roll": '"ally": the ally id (Sir Ragnar: "ragnar"); his escort rolls his movement after their own turn',
    "ally_step": '"ally" and "to": [x, y], one square; optional "last": true on the final square',
    "finish_attack": '"reroll": true to drink the Potion of Battle and reroll, false to keep the roll',
    "buy": '"hero" and "item" (an armory card), between quests',
    "equip": '"hero" and "item" (a weapon they own, or armor they carry), between quests',
}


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


def now_ms() -> int:
    return int(time.time() * 1000)


def apply_action(state: dict[str, Any], quest: dict[str, Any], action: str, args: dict[str, Any],
                 fx: dict[str, Any], from_board: bool = True) -> None:
    """Run one action on ``state`` (mutated in place). Pure apart from dice. ``new_game`` is not here
    because it builds a new state instead of changing one.

    ``fx`` = {"id", "ts"} for any combat animation the action writes.
    """
    hero = args.get("hero")
    if action == "roll_move":
        intents.roll_move(state, hero)
    elif action == "step":
        to = args.get("to")
        if not (isinstance(to, (list, tuple)) and len(to) == 2):
            raise Illegal('step needs "to": [x, y].')
        intents.step(state, quest, to, hero, last=bool(args.get("last")), fx=fx)
    elif action == "undo_move":
        intents.undo_move(state, hero)
    elif action == "open_door":
        key = args.get("key")
        if not isinstance(key, str):
            raise Illegal('open_door needs "key", for example "H:3:18".')
        intents.open_door(state, quest, key, hero, check_turn=from_board)
    elif action == "attack":
        hid, _ = intents.active_hero(state, hero)
        intents._no_open_defense(state)
        combat.attack(state, hid, str(args.get("monster")), fx, args.get("weapon"), quest)
    elif action == "defend":
        combat.defend(state, args.get("pid"), fx)
    elif action == "request":
        intents.request(state, str(args.get("kind")), hero)
    elif action == "end_turn":
        intents.hero_end_turn(state, hero)
    elif action == "adjust_body":
        try:
            delta = int(args.get("delta"))
        except (TypeError, ValueError):
            raise Illegal('adjust_body needs "delta": +1 or -1.') from None
        intents.adjust_body(state, str(hero), delta)
    elif action == "cast_spell":
        hid, _ = intents.active_hero(state, hero)
        res = spells.cast_hero_spell(state, quest, hid, str(args.get("spell")), args.get("target"), fx,
                                     door=args.get("door"))
        if res.get("needs_ruling"):
            raise Illegal(res["needs_ruling"])
    elif action == "use_item":
        res = items.use_item(state, quest, str(hero or state.get("active")), str(args.get("item")), args.get("target"),
                             int(fx["id"].lstrip("sz") or 0), fx["ts"])
        if res.get("needs_ruling"):
            raise Illegal("Ask Zargon: " + res["needs_ruling"])
    elif action == "give_item":
        hid, _ = intents.active_hero(state, hero)
        items.give_item(state, hid, str(args.get("to")), str(args.get("item")))
    elif action == "finish_attack":
        hid, _ = intents.active_hero(state, hero)
        combat.finish_attack(state, hid, bool(args.get("reroll")), fx)
    elif action in ("jump", "disarm"):
        from .rules import traps
        hid, _ = intents.active_hero(state, hero)
        intents._no_open_defense(state)
        trap = args.get("trap")
        if not (isinstance(trap, (list, tuple)) and len(trap) == 2):
            raise Illegal(f'{action} needs "trap": [x, y].')
        if action == "jump":
            to = args.get("to")
            if not (isinstance(to, (list, tuple)) and len(to) == 2):
                raise Illegal('jump needs "to": [x, y], the landing square.')
            traps.jump(state, quest, trap, to, hid, fx)
        else:
            traps.disarm(state, quest, trap, hid, fx)
    elif action in ("ally_roll", "ally_step"):
        from .rules import allies
        aid = str(args.get("ally"))
        if action == "ally_roll":
            allies.roll(state, aid, hero)
        else:
            to = args.get("to")
            if not (isinstance(to, (list, tuple)) and len(to) == 2):
                raise Illegal('ally_step needs "to": [x, y].')
            allies.step(state, quest, aid, to, hero, last=bool(args.get("last")), fx=fx)
    elif action == "pick_up":
        intents.pick_up(state, quest, str(args.get("furniture")), hero)
    elif action == "free_hero":
        intents.free_hero(state, str(args.get("target")), hero)
    else:
        raise Illegal(f"Unknown action {action!r}.")
    turns.settle(state)


async def act(store: DocStore, action: str, args: dict[str, Any], *, from_board: bool = True,
              clock: int | None = None) -> Doc:
    """Apply one action and store the new game/state. Raises Illegal when the rules say no.

    ``from_board`` keeps the player-turn checks on. Claude's tools pass False where the action is a GM
    power rather than a player move (opening a door with a Genie spell). ``clock`` fixes the fx time
    (tests); by default it is the server time.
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
    fx = {"id": f"s{prev_rev + 1}", "ts": clock if clock is not None else now_ms()}

    if action in ("buy", "equip"):
        return await _armory(store, quest, current, action, args, prev_rev)
    if action == "new_game":
        state = intents.new_game(quest, prev_rev, fx["ts"])
        cdoc = store.get("campaign")
        if cdoc:
            # Restarting a quest mid-campaign: the heroes come in with their campaign kit, not the starter kit.
            camp.apply_to_state(state, quest, cdoc.data)
        # A restart is a new attempt: the Treasure deck is shuffled whole again, less the potions the heroes
        # bring in from the campaign (the same deck load_quest deals). Cards drawn in the abandoned attempt
        # are not kept.
        minus = camp.carried_treasure(cdoc.data) if cdoc else None
        await store.set("zargon/deck", deckmod.new_deck(quest["id"], minus))
    else:
        state = copy.deepcopy(current.data)
        apply_action(state, quest, action, args, fx, from_board)
    state["rev"] = prev_rev + 1
    state["by"] = "server"
    return await store.set("game/state", state, current.version if current else None)


async def _armory(store: DocStore, quest: dict[str, Any], current: Doc, action: str, args: dict[str, Any],
                  prev_rev: int) -> Doc:
    """Buying and equipping between quests: change the campaign, then show the new stats in game/state."""
    if current.data.get("phase") != "armory":
        raise Illegal("The armory is open between quests only.")
    hero = str(args.get("hero"))
    if hero not in current.data["heroes"]:
        raise Illegal(f"No hero {hero!r}.")
    cdoc = store.get("campaign")
    campaign = copy.deepcopy(cdoc.data) if cdoc else camp.new_campaign(quest)
    item = str(args.get("item"))
    line = camp.buy(campaign, hero, item) if action == "buy" else camp.equip(campaign, hero, item)
    state = copy.deepcopy(current.data)
    camp.apply_to_state(state, quest, campaign)
    from .rules.reveal import log
    log(state, line)
    state["rev"], state["by"] = prev_rev + 1, "server"
    await store.set("campaign", campaign, cdoc.version if cdoc else None)
    return await store.set("game/state", state, current.version)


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
    elif quest.get("parchment") and not state["board"].get("parchment"):
        state["board"]["parchment"] = quest["parchment"]     # 29 Nov 2026: the board can show it again
        changed = True
    for f in (state.get("furniture") or {}).values():
        if isinstance(f, dict) and "note" in f:
            del f["note"]
            changed = True
    # Playtest, 28 Nov 2026: an event with an ally (Quest 2's X) played before allies were drawn. Put him on
    # the board where the note says, escorted by the hero whose turn it is (gm_adjust can change both).
    from .rules.allies import add_ally
    for letter in state.get("notesTaken") or []:
        ally = ((quest.get("notes") or {}).get(letter) or {}).get("ally")
        if ally and ally["id"] not in (state.get("allies") or {}):
            add_ally(state, ally, state.get("active") if state.get("phase") == "heroes" else None)
            changed = True
    if not changed:
        return False
    state["rev"] = int(current.data.get("rev") or 0) + 1
    state["by"] = "server"
    await store.set("game/state", state, current.version)
    return True
