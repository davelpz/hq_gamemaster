"""Turn order: whose turn it is, ending a turn, starting a round. Ported from web/js/board.js ("Turn flow").

* :func:`fresh_turn`: reset the per-turn record (``state.turn``) for a hero.
* :func:`end_turn`: pass to the next living hero; after the last one it is Zargon's turn, or, with no
  monsters, requests or pending attacks on the board, the next round starts at once.
* :func:`start_round`: round + 1, first living hero; with every hero fallen the quest is over.
* :func:`settle`: the rule the board used to apply when it received Zargon's write: once Zargon marked his
  turn done (``zargonDone``) and no defense is left to roll, the next round starts. The server now runs it
  after every write to game/state (an intent or Claude's write_doc), so no browser has to.

Pure functions over the ``state`` dict (mutated in place).
"""

from __future__ import annotations

from . import effects
from .figures import The, label
from .reveal import log
from .schema import GameState


def alive_order(state: GameState) -> list[str]:
    return [h for h in state.get("order", []) if state["heroes"][h].get("alive")]


def fresh_turn(state: GameState, hero: str) -> None:
    h = state["heroes"][hero]
    state["turn"] = {"hero": hero, "moveRoll": None, "moveLeft": 0, "moved": False, "actionDone": False,
                     "sx": h["x"], "sy": h["y"]}


def finish_action(state: GameState) -> None:
    """The hero used their action. A hero who already moved loses the rest of the move (HeroQuest: move
    then act, or act then move, but one move)."""
    turn = state["turn"]
    turn["actionDone"] = True
    if turn.get("moved"):
        turn["moveLeft"] = 0


def start_round(state: GameState) -> None:
    state["round"] = (state.get("round") or 1) + 1
    state["phase"] = "heroes"
    state["zargonDone"] = False
    order = alive_order(state)
    if not order:
        # No hero left on the board. The quest is not ended here: Claude ends it (end_quest, its closing words and
        # the ending scroll); hqgm.rules.ending has already set questOver.
        state["phase"] = "over"
        gone = any(h.get("escaped") for h in state["heroes"].values())
        log(state, "Every hero has left the board." if gone else "All heroes have fallen.")
        return
    state["active"] = order[0]
    fresh_turn(state, order[0])
    # The round divider goes in without the log cap, exactly like board.js; the next log() trims.
    state.setdefault("log", []).append({"r": state["round"], "m": f"Zargon's turn is over. Round {state['round']} begins.",
                                        "h": True})
    log(state, f"{label(order[0], state)}'s turn.")
    _turn_begins(state, order[0])


def _turn_begins(state: GameState, hero: str) -> None:
    """Start-of-turn effects (M6): break attempts, and a hero who is asleep, paralyzed, commanded or hit by
    Tempest skips the turn. Without effects this does nothing (no dice are rolled)."""
    why = effects.hero_turn_starts(state, hero)
    if why:
        log(state, f"{The(hero, state)} {why}.")
        end_turn(state)


def end_turn(state: GameState) -> None:
    order = alive_order(state)
    active = state.get("active")
    i = order.index(active) if active in order else -1
    if i < 0 and active in (state.get("order") or []):
        # The active hero fell on their own turn (a trap, a Hazard! card): play passes to the next living
        # hero after them in turn order, not straight to Zargon.
        full = state["order"]
        later = [h for h in full[full.index(active) + 1:] if h in order]
        i = order.index(later[0]) - 1 if later else len(order) - 1
    state["dice"] = None
    # i is the place before the next hero: -1 when the first hero in turn order fell (or escaped) on their own
    # turn and the next living hero is the first in the list (it used to pass straight to Zargon then).
    gone = active in (state.get("order") or []) and active not in order
    if (0 <= i or (gone and i == -1)) and i < len(order) - 1:
        nxt = order[i + 1]
        state["active"] = nxt
        fresh_turn(state, nxt)
        log(state, f"{label(nxt, state)}'s turn.")
        _turn_begins(state, nxt)
    elif not awake(state) and not state.get("requests") and not state.get("pending"):
        # Nothing on the board for Zargon to move: skip his turn without a round trip to Claude. A statue still
        # asleep (Quests 5 and 11) cannot act until something wakes it, so it does not count (Dave, 11 Dec 2026:
        # with only Quest 11's gargoyle on the board, every round asked for "go" and Claude had nothing to do).
        # The words give nothing away about the statue.
        state["turn"] = None  # type: ignore[typeddict-item]  # null between hero turns (schema.GameState.turn)
        log(state, "Nothing stirs. Zargon's turn passes." if state.get("monsters")
            else "No monsters on the board. Zargon's turn passes.")
        state["dice"] = None
        start_round(state)
    else:
        state["phase"] = "zargon"
        state["active"] = None
        state["zargonDone"] = False
        state["turn"] = None  # type: ignore[typeddict-item]  # null between hero turns (schema.GameState.turn)
        log(state, "The heroes have moved. Zargon's turn.")


def awake(state: GameState) -> list[str]:
    """The monsters on the board that can act on Zargon's turn: all but a statue still asleep."""
    return [mid for mid, m in (state.get("monsters") or {}).items() if m.get("statue") != "asleep"]


def settle(state: GameState) -> bool:
    """Start the next round when Zargon is done and every defense is rolled. Returns True if it did."""
    if state.get("phase") == "zargon" and state.get("zargonDone") and not state.get("pending"):
        state["dice"] = None
        start_round(state)
        return True
    return False
