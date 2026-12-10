"""Run a rules intent against the store: load the documents, apply it, write the result.

This is the I/O shell around :mod:`hqgm.rules`. The WebSocket ``act`` op (server.py) and the MCP tools
(mcp_tools.py) both call :func:`act`, so the board and Claude go through the same code. Since M4 it is
the only way a browser changes the game.

What it owns:
* finding the quest: ``game/state.quest`` names it (default 1); ``zargon/quest<N>`` is loaded from
  ``data/quests/quest<N>.json`` into the store the first time it is needed;
* :data:`REGISTRY`: every action a browser or Claude may send, with its argument help and the function that
  parses the arguments and calls the rules; :func:`apply_action` runs one (golden-game replays call it
  directly, without a store). Adding an action is one handler plus one ``REGISTRY`` line;
* stamping every server write to game/state with ``rev = old rev + 1`` and ``by = "server"``, and giving
  new ``fx`` events a deterministic id ``s<rev>`` plus the server time;
* running :func:`hqgm.rules.turns.settle` after every write (here and in :func:`zargon_merge`), so the
  next round starts as soon as Zargon is done and the last defense is rolled;

What it does not own: the rules themselves (hqgm.rules) and who may call what (server.py, mcp_tools.py).
"""

from __future__ import annotations

import copy
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from . import deck as deckmod
from .rules import Illegal, allies, combat, ending, events, fx_rev, intents, items, search, spells, traps, turns
from .rules import campaign as camp
from .rules import effects as fx_
from .rules.figures import label
from .rules.reveal import log
from .rules.schema import Campaign, GameState
from .store import Doc, DocStore

DATA = Path(__file__).resolve().parent.parent / "data"
def quest_path(n: int) -> str:
    return f"zargon/quest{n}"


async def ensure_quest(store: DocStore, n: int, fresh: bool = False) -> dict[str, Any]:
    """The private map of quest ``n``, loading it from data/quests/ into the store when missing.

    During a quest the stored copy is used, so the map cannot change under a game in progress. ``fresh``
    (load_quest, when a quest starts) reads the file again: otherwise a copy stored long ago would hide every
    later fix to the quest file (Dave, 7 Dec 2026: Quest 3 replayed from a copy stored before quests had a
    ``win`` rule, so the quest never noticed it was won)."""
    doc = store.get(quest_path(n))
    if doc and not fresh:
        return doc.data
    f = DATA / "quests" / f"quest{n}.json"
    if not f.exists():
        raise Illegal(f"Quest {n} is not available (no {f.name}).")
    quest = json.loads(f.read_text(encoding="utf-8"))
    await store.set(quest_path(n), quest)
    return quest


def quest_number(state: dict[str, Any] | None, requested: Any = None) -> int:
    if requested is not None:
        try:
            return int(requested)
        except (TypeError, ValueError):
            raise Illegal(f'"quest" must be a quest number such as 1, not {requested!r}.') from None
    return int((state or {}).get("quest") or 1)


def now_ms() -> int:
    return int(time.time() * 1000)


# ----- argument parsing shared by the handlers -----

def _xy(args: dict[str, Any], field: str, action: str, what: str = "") -> list[int]:
    """``args[field]`` as an [x, y] pair, or Illegal with a message that shows the right shape."""
    v = args.get(field)
    if not (isinstance(v, (list, tuple)) and len(v) == 2):
        raise Illegal(f'{action} needs "{field}": [x, y]{what}.')
    # A pair of the wrong kind (["a", 1]) is the caller's mistake too: say so instead of crashing (issue #72).
    try:
        return [int(v[0]), int(v[1])]
    except (TypeError, ValueError):
        raise Illegal(f'{action} needs "{field}": [x, y] with whole numbers{what}, not {v!r}.') from None


def game_state(doc: Doc) -> GameState:
    """A private copy of a stored game/state, typed for the rules. The store holds plain JSON dicts; the
    rules take :class:`hqgm.rules.schema.GameState`, which is the same dict with its keys known to mypy."""
    return cast(GameState, copy.deepcopy(doc.data))


def campaign_of(doc: Doc | None) -> Campaign | None:
    """A private copy of the stored campaign, typed for the rules (None: no campaign yet)."""
    return cast(Campaign, copy.deepcopy(doc.data)) if doc else None


def _hero_turn(state: GameState, args: dict[str, Any], check_defense: bool = False) -> str:
    """The active hero's id (``args.hero``, when given, must be them). ``check_defense``: also refuse while a
    defense roll or the Potion of Battle choice is waiting."""
    hid, _ = intents.active_hero(state, args.get("hero"))
    if check_defense:
        intents.no_open_defense(state)
    return hid


@dataclass(frozen=True)
class Ctx:
    """Everything a handler may need for one action. ``state`` is mutated in place."""
    state: GameState
    quest: dict[str, Any]
    args: dict[str, Any]
    fx: dict[str, Any]
    from_board: bool
    deck: dict[str, Any] | None = None            # zargon/deck, for a treasure search's draw
    out: dict[str, Any] = field(default_factory=dict)   # what a handler hands back to act(): "deck" (a patch)

    @property
    def hero(self) -> Any:
        return self.args.get("hero")


# ----- one handler per action: parse the arguments, call the rules -----

def _roll_move(c: Ctx) -> None:
    intents.roll_move(c.state, c.hero)


def _step(c: Ctx) -> None:
    intents.step(c.state, c.quest, _xy(c.args, "to", "step"), c.hero, last=bool(c.args.get("last")), fx=c.fx)


def _undo_move(c: Ctx) -> None:
    intents.undo_move(c.state, c.hero)


def _open_door(c: Ctx) -> None:
    key = c.args.get("key")
    if not isinstance(key, str):
        raise Illegal('open_door needs "key", for example "H:3:18".')
    intents.open_door(c.state, c.quest, key, c.hero, check_turn=c.from_board)


def _attack(c: Ctx) -> None:
    hid = _hero_turn(c.state, c.args, check_defense=True)
    combat.attack(c.state, hid, str(c.args.get("monster")), c.fx, c.args.get("weapon"), c.quest)


def _defend(c: Ctx) -> None:
    combat.defend(c.state, c.args.get("pid"), c.fx)


def _request(c: Ctx) -> None:
    """A search resolves on the spot (no "go" in Claude); a spell request or a question stays open."""
    kind = str(c.args.get("kind"))
    intents.request(c.state, kind, c.hero, c.quest)
    if kind in search.AUTO_KINDS:
        _, patch = search.resolve_now(c.state, c.quest, c.deck, fx_rev(c.fx), int(c.fx["ts"]), c.fx)
        if patch:
            c.out["deck"] = patch


def _end_turn(c: Ctx) -> None:
    intents.hero_end_turn(c.state, c.hero)


def _adjust_body(c: Ctx) -> None:
    try:
        delta = int(c.args.get("delta"))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise Illegal('adjust_body needs "delta": +1 or -1.') from None
    intents.adjust_body(c.state, str(c.hero), delta)


def _cast_spell(c: Ctx) -> None:
    if c.args.get("at_death"):
        # The moment of death (the board's "save them" choice): not the caster's turn, and only while the
        # target is still dying (effects.fall), so a hero who fell earlier is not saved on a later turn.
        target = c.args.get("target")
        if target not in fx_.dying(c.state):
            raise Illegal(f"The moment of the {label(str(target))}'s death has passed.")
        hid = str(c.hero)
    else:
        hid = _hero_turn(c.state, c.args)
    res = spells.cast_hero_spell(c.state, c.quest, hid, str(c.args.get("spell")), c.args.get("target"), c.fx,
                                 door=c.args.get("door"), at_death=bool(c.args.get("at_death")))
    if res.get("needs_ruling"):
        raise Illegal(res["needs_ruling"])


def _let_fall(c: Ctx) -> None:
    hid = str(c.hero)
    if hid not in fx_.dying(c.state):
        raise Illegal(f"The {label(hid)} is not at the moment of death.")
    c.state["dying"] = [h for h in c.state.get("dying") or [] if h != hid]
    log(c.state, f"No one can save the {label(hid)}. They stay where they fell.")


def _use_item(c: Ctx) -> None:
    who = str(c.hero or c.state.get("active"))
    fallen = who in c.state["heroes"] and not c.state["heroes"][who].get("alive")
    if c.from_board and fallen and who not in fx_.dying(c.state):
        raise Illegal(f"The moment of the {label(who)}'s death has passed.")
    res = items.use_item(c.state, c.quest, str(c.hero or c.state.get("active")), str(c.args.get("item")),
                         c.args.get("target"), fx_rev(c.fx), c.fx["ts"])
    if res.get("needs_ruling"):
        raise Illegal("Ask Zargon: " + res["needs_ruling"])


def _give_item(c: Ctx) -> None:
    hid = _hero_turn(c.state, c.args)
    items.give_item(c.state, hid, str(c.args.get("to")), str(c.args.get("item")))


def _finish_attack(c: Ctx) -> None:
    hid = _hero_turn(c.state, c.args)
    combat.finish_attack(c.state, hid, bool(c.args.get("reroll")), c.fx)


def _jump(c: Ctx) -> None:
    hid = _hero_turn(c.state, c.args, check_defense=True)
    trap = _xy(c.args, "trap", "jump")
    to = _xy(c.args, "to", "jump", ", the landing square")
    traps.jump(c.state, c.quest, trap, to, hid, c.fx)


def _disarm(c: Ctx) -> None:
    hid = _hero_turn(c.state, c.args, check_defense=True)
    traps.disarm(c.state, c.quest, _xy(c.args, "trap", "disarm"), hid, c.fx)


def _ally_roll(c: Ctx) -> None:
    allies.roll(c.state, str(c.args.get("ally")), c.hero)


def _ally_step(c: Ctx) -> None:
    aid = str(c.args.get("ally"))
    allies.step(c.state, c.quest, aid, _xy(c.args, "to", "ally_step"), c.hero, last=bool(c.args.get("last")), fx=c.fx)


def _pick_up(c: Ctx) -> None:
    intents.pick_up(c.state, c.quest, str(c.args.get("furniture")), c.hero)


def _free_hero(c: Ctx) -> None:
    intents.free_hero(c.state, str(c.args.get("target")), c.hero)


@dataclass(frozen=True)
class Action:
    """One action: what to send (shown to Claude and in errors) and the handler. ``run`` is None for the
    actions :func:`act` handles itself because they do more than change game/state (new_game builds a new
    state and deck; buy and equip change the campaign)."""
    help: str
    run: Callable[[Ctx], None] | None


# Every action a browser may send with {"op": "act", "action": ...} (and Claude through the MCP tools).
REGISTRY: dict[str, Action] = {
    "new_game": Action("", None),
    "roll_move": Action("", _roll_move),
    "step": Action('"to": [x, y], optional "last": true on the final square of a move', _step),
    "undo_move": Action("", _undo_move),
    "open_door": Action('"key", for example "H:3:18"', _open_door),
    "attack": Action('"monster": a monster id; optional "weapon": any weapon the hero carries, or "fists"', _attack),
    "defend": Action('optional "pid": the first entry of game/state.pending', _defend),
    "request": Action('"kind": treasure, secret, traps, spell or other', _request),
    "end_turn": Action("", _end_turn),
    "adjust_body": Action('"hero" and "delta": +1 or -1', _adjust_body),
    "cast_spell": Action('"spell", "target" (hero or monster id), or "door" for Genie opening a door', _cast_spell),
    "let_fall": Action('"hero": a hero at the moment of death (game/state.dying) who is not saved', _let_fall),
    "use_item": Action('"item", optional "target" (Holy Water, Elixir of Life, Rod of Telekinesis)', _use_item),
    "give_item": Action('"item" and "to" (another hero), on the giver\'s turn', _give_item),
    "free_hero": Action('"target": the hero held by vines (yourself or a hero next to you)', _free_hero),
    "pick_up": Action('"furniture": the id of a piece the quest lets heroes carry (Quest 4\'s chests)', _pick_up),
    "jump": Action('"trap": [x, y] of a known trap next to the hero, "to": [x, y] the landing square beyond it', _jump),
    "disarm": Action('"trap": [x, y] of a found, unsprung trap next to the hero (the Dwarf, or a Tool Kit)', _disarm),
    "ally_roll": Action('"ally": the ally id (Sir Ragnar: "ragnar"); his escort rolls his movement after their own turn',
                        _ally_roll),
    "ally_step": Action('"ally" and "to": [x, y], one square; optional "last": true on the final square', _ally_step),
    "finish_attack": Action('"reroll": true to drink the Potion of Battle and reroll, false to keep the roll',
                            _finish_attack),
    "buy": Action('"hero" and "item" (an armory card), between quests', None),
    "equip": Action('"hero" and "item" (a weapon they own, or armor they carry), between quests', None),
}
# Action name -> argument help, as before the registry (server.py and the docs refer to it).
ACTIONS: dict[str, str] = {name: a.help for name, a in REGISTRY.items()}


def apply_action(state: GameState, quest: dict[str, Any], action: str, args: dict[str, Any],
                 fx: dict[str, Any], from_board: bool = True, deck: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run one action on ``state`` (mutated in place). Pure apart from dice. ``new_game``, ``buy`` and
    ``equip`` are not here (see :class:`Action`).

    ``fx`` = {"id", "ts"} for any combat animation the action writes. After every action the round may
    move on (:func:`hqgm.rules.turns.settle`).

    ``deck`` is zargon/deck's data (a treasure search draws from it). Returns what the action hands back
    besides game/state: ``{"deck": patch}`` when a card was drawn, else ``{}``.
    """
    entry = REGISTRY.get(action)
    if entry is None or entry.run is None:
        raise Illegal(f"Unknown action {action!r}.")
    ctx = Ctx(state, quest, args, fx, from_board, deck)
    entry.run(ctx)
    events.check(state, quest, fx, fx_rev(fx), int(fx["ts"]))      # quest notes with a "when" that came true
    turns.settle(state)
    ending.check(state, quest)                                     # won or lost now? (issue #38)
    return ctx.out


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
    # A new game (the board's restart) starts from the quest file as it is now, like load_quest.
    quest = await ensure_quest(store, quest_number(current.data if current else None, args.get("quest")),
                               fresh=action == "new_game")
    # Re-read after the await above: another write may have landed while the quest loaded.
    current = store.get("game/state")
    prev_rev = int((current.data.get("rev") if current else 0) or 0)
    fx: dict[str, Any] = {"id": f"s{prev_rev + 1}", "ts": clock if clock is not None else now_ms()}

    if action in ("buy", "equip"):
        assert current is not None                 # checked above: only new_game runs without a game
        return await _armory(store, quest, current, action, args, prev_rev)
    if action == "new_game":
        campaign = campaign_of(store.get("campaign"))
        state = intents.new_game(quest, prev_rev, int(fx["ts"]), camp.party(campaign))
        if campaign:
            # Restarting a quest mid-campaign: the heroes come in with their campaign kit, not the starter kit.
            camp.apply_to_state(state, quest, campaign)
        # A restart is a new attempt: the Treasure deck is shuffled whole again, less the potions the heroes
        # bring in from the campaign (the same deck load_quest deals). Cards drawn in the abandoned attempt
        # are not kept.
        minus = camp.carried_treasure(campaign) if campaign else None
        await store.set("zargon/deck", deckmod.new_deck(quest["id"], minus))
    else:
        assert current is not None
        state = game_state(current)
        deck_doc = store.get("zargon/deck")
        out = apply_action(state, quest, action, args, fx, from_board, deck_doc.data if deck_doc else None)
        if out.get("deck") and deck_doc:
            # A treasure search drew a card: the deck first, then game/state (as resolve_request does), so a
            # board flipping the card up never sees a state that has not drawn it.
            await store.merge("zargon/deck", out["deck"], deck_doc.version)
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
    campaign = campaign_of(cdoc) or camp.new_campaign()
    item = str(args.get("item"))
    line = camp.buy(campaign, hero, item) if action == "buy" else camp.equip(campaign, hero, item)
    state = game_state(current)
    camp.apply_to_state(state, quest, campaign)
    log(state, line)
    state["rev"], state["by"] = prev_rev + 1, "server"
    await store.set("campaign", campaign, cdoc.version if cdoc else None)
    return await store.set("game/state", state, current.version)
