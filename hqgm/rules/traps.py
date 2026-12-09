"""Traps on the map: springing, jumping, disarming, finding them, and fighting from a pit (rulebook p.16-20).

What it owns:
* The public trap list ``game/state.traps``: {"x,y": {"x", "y", "kind", "sprung"[, "furniture"]}}. Only traps
  the heroes know about are there (found by a search, or sprung). Hidden ones stay in the private quest map
  (``zargon/questN.traps``). ``game/state.trapsGone`` lists the squares whose trap is spent for good (a spear
  that has thrust, any trap disarmed).
* Kinds on a square: ``pit``, ``spear``, ``block`` (falling block). A trap with a ``note`` is a chest or
  furniture trap (Quest 2's poison needle): its square is the furniture's square and its damage is in the
  quest note's ``trap`` (springing it on a treasure search lives in :mod:`hqgm.rules.search`).
* :func:`on_step`: what happens when a hero moves onto a square (the step itself is
  :func:`hqgm.rules.intents.step`).
* :func:`jump` and :func:`disarm`: the two hero intents.
* :func:`in_pit`, :func:`hero_dice`, :func:`monster_dice`: one fewer combat die in a pit.
* :func:`spring_square`: what a trap does to whoever stands on it, hero or ally (the parts both share);
  :func:`spring` adds the hero's side (turn ends, step off rubble). Allies use it from hqgm.rules.allies.

The trap list lookups (:func:`hqgm.rules.figures.known_traps`, :func:`hqgm.rules.figures.rubble`) live in the
figures module, because movement and every figure need them.

What it does not own: monsters never spring traps (p.20) and jump pits freely (p.19); monster movement just
treats rubble as blocked (:func:`hqgm.rules.movement.static_blockers`).

The rules as written (p.16-20), and the readings taken where the book is loose:
* Pit: 1 Body, the pit tile goes down, the turn ends. In a pit a figure rolls one fewer combat die to attack
  and defend (a hero never below 1; a monster can drop to 0, the book gives the floor to heroes only). Climbing
  out next turn is a normal step. Stepping into a pit already sprung (to fight a monster beyond it, p.19
  diagram) costs 1 Body and ends the move, but the hero may still act.
* Spear: roll 1 combat die; a skull is 1 Body and ends the turn, a shield lets the hero carry on moving.
  Either way the spear is spent and the square is safe. There is no tile.
* Falling block: 3 combat dice, 1 Body per skull, no defense; the rubble tile goes down under the hero, who
  must then step to an adjacent free square, ahead or back, which ends the turn (``turn.leaveBlock``).
* Jump: needs 2 squares of movement left; 1 combat die, anything but a skull lands the hero on a free square
  next to the trap (not the one they came from) and costs 2 moves. A skull springs the trap with the hero on
  it and ends the turn. Unsprung traps the heroes know about and sprung pits can be jumped; rubble cannot.
  Reading: when a failed jump or disarm springs a spear, the hero takes its 1 Body without a second roll.
* Disarm (an action): a hero with a Tool Kit, or the Dwarf, next to a trap they know about. A square trap:
  the hero moves onto it and rolls 1 combat die; the Tool Kit fails on a skull, the Dwarf only on a black
  shield. Success removes the trap and the hero may go on moving. Failure springs it. A chest trap: the same
  roll from next to the chest.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from .. import dice
from ..board import cell_key
from ..roster import has_ability
from . import Illegal
from . import effects as fx_
from .figures import blocker_at, free_neighbours, hero_at, known_traps, label, monster_squares, rubble
from .geometry import can_melee, step_edge_blocks
from .reveal import log, reveal_from
from .schema import Ally, GameState, Hero, Monster, Trap
from .turns import end_turn, finish_action

SQUARE_KINDS = ("pit", "spear", "block")
KIND_NAMES = {"pit": "pit trap", "spear": "spear trap", "block": "falling block trap", "chest": "trapped chest"}
TOOL_KIT = "Tool Kit"


# ----- lookups -----


def _quest_trap(quest: dict[str, Any], key: str) -> dict[str, Any] | None:
    for t in quest.get("traps") or []:
        if cell_key(t["x"], t["y"]) == key:
            return t
    return None


def square_trap(state: GameState, quest: dict[str, Any], x: int, y: int) -> dict[str, Any] | None:
    """The live trap on (x, y) that a hero can step on: {"kind", "known", "sprung"}, or None (no trap, spent,
    or a chest trap, which is under furniture)."""
    key = cell_key(x, y)
    if key in (state.get("trapsGone") or []):
        return None
    t = _quest_trap(quest, key)
    if not t or t.get("note") or t.get("kind") not in SQUARE_KINDS:
        return None
    k = known_traps(state).get(key)
    return {"kind": t["kind"], "known": bool(k), "sprung": bool(k and k.get("sprung"))}


def in_pit(state: GameState, x: int, y: int) -> bool:
    t = known_traps(state).get(cell_key(x, y))
    return bool(t and t.get("kind") == "pit" and t.get("sprung"))


def hero_dice(state: GameState, h: Hero | Ally, n: int) -> int:
    """Combat dice for a hero, one fewer in a pit but never below 1 (p.17). Dice already at 0 stay 0
    (a sleeping hero rolls none)."""
    if n > 0 and in_pit(state, h["x"], h["y"]):
        return max(1, n - 1)
    return n


def monster_dice(state: GameState, m: Monster, n: int) -> int:
    """Combat dice for a monster, one fewer in a pit (p.17). The floor of 1 is for heroes only."""
    if in_pit(state, m["x"], m["y"]):
        return max(0, n - 1)
    return n


def _has_tool_kit(state: GameState, hid: str) -> bool:
    return TOOL_KIT in ((state.get("items") or {}).get(hid) or [])


# ----- changing the trap list -----

def _mark(state: GameState, key: str, kind: str, sprung: bool, **extra: Any) -> None:
    x, y = (int(v) for v in key.split(","))
    state.setdefault("traps", {})[key] = cast(Trap, {"x": x, "y": y, "kind": kind, "sprung": sprung, **extra})


def _gone(state: GameState, key: str) -> None:
    (state.get("traps") or {}).pop(key, None)
    if key not in (state.get("trapsGone") or []):
        state["trapsGone"] = (state.get("trapsGone") or []) + [key]


def found_by_search(state: GameState, quest: dict[str, Any], view: set[str]) -> list[Trap]:
    """A search for traps: every live trap in ``view`` becomes known (shown on the board, not sprung).
    Returns the newly found ones, as they appear in ``game/state.traps``."""
    out = []
    gone = set(state.get("trapsGone") or [])
    for t in quest.get("traps") or []:
        key = cell_key(t["x"], t["y"])
        if key not in view or key in gone or key in known_traps(state):
            continue
        if t.get("note"):
            if t["note"] in (state.get("trapsDisarmed") or []):
                continue                                   # sprung on an earlier treasure search
            fid = next((f["id"] for f in quest.get("furniture") or [] if f.get("note") == t["note"]), None)
            _mark(state, key, "chest", False, furniture=fid)
        else:
            _mark(state, key, t["kind"], False)
        out.append(known_traps(state)[key])
    return out


# ----- springing -----

def note(state: GameState, fx: dict[str, Any] | None, title: str, text: str, hid: str) -> None:
    """The trap scroll every open board shows (game/state.note, kind "trap"). Only with an ``fx`` id: rules
    replays without one (tests, golden games) write no scroll."""
    if fx:
        state["note"] = {"id": "n" + str(fx["id"]), "kind": "trap", "title": title, "text": text, "gold": 0, "hero": hid,
                         "ts": fx.get("ts", 0)}


@dataclass
class Victim:
    """Whoever a trap springs on, as :func:`spring_square` needs it.

    ``obj``: how the text names them ("the Barbarian", "Sir Ragnar"). ``damage(n, why)``: take ``n`` Body
    and return what was taken. ``alive()``: still standing. The two tails finish the scroll text, because a
    hero carries on moving after dodging a spear and an ally does not.
    """
    obj: str
    damage: Callable[[int, str], int]
    alive: Callable[[], bool]
    dodge_tail: str
    block_tail: str


def spring_square(state: GameState, key: str, kind: str, v: Victim, hid: str, fx: dict[str, Any] | None,
                  spear_rolls: bool = True) -> dict[str, Any]:
    """What a square trap does to the figure on ``key`` (rulebook p.16-18), the part heroes and allies share:
    mark or spend the trap, roll, write the scroll and log, and take the damage.

    ``spear_rolls``: a spear rolls 1 die to hit when walked onto; after a failed jump or disarm it simply hits
    (the reading in the module docstring). Returns {"trap", "damage", "roll"?, "hit"?}. Turn and move
    bookkeeping (what ends, stepping off rubble) is the caller's.
    """
    out: dict[str, Any] = {"trap": kind}
    obj = v.obj
    cap = obj[0].upper() + obj[1:]
    if kind == "pit":
        _mark(state, key, "pit", True)
        note(state, fx, "A pit!", f"{cap} has stumbled into a pit and loses 1 Body Point.", hid)
        out["damage"] = v.damage(1, "A pit trap")
    elif kind == "spear":
        _gone(state, key)
        hit = True
        if spear_rolls:
            roll = dice.roll_combat(1)
            state["dice"] = {"label": "Spear trap", "combat": roll, "mark": "skull"}
            out["roll"] = roll
            hit = roll[0] == "skull"
        out["hit"] = hit
        if hit:
            note(state, fx, "A spear trap!", f"A spear thrusts out at {obj}!", hid)
            out["damage"] = v.damage(1, "A spear trap")
        else:
            note(state, fx, "A spear trap!", f"A spear thrusts out, but {obj} dodges it{v.dodge_tail}.", hid)
            log(state, f"A spear trap: {obj} dodges the spear.", True)
            out["damage"] = 0
    elif kind == "block":
        _mark(state, key, "block", True)
        roll = dice.roll_combat(3)
        state["dice"] = {"label": "Falling block", "combat": roll, "mark": "skull"}
        out["roll"] = roll
        note(state, fx, "A falling block!", f"The ceiling is caving in on {obj}! {v.block_tail}", hid)
        out["damage"] = v.damage(roll.count("skull"), "A falling block trap")
    else:
        raise Illegal(f"Unknown trap kind {kind!r}.")
    return out


def spring(state: GameState, hid: str, key: str, kind: str, how: str,
           fx: dict[str, Any] | None = None) -> dict[str, Any]:
    """The hero on ``key`` springs the trap. ``how``: "step" (walked onto it), "jump" or "disarm" (a failed
    roll). Returns what happened. Ends the turn where the book says so."""
    h = state["heroes"][hid]
    turn = state.get("turn") or {}
    turn["noUndo"] = True
    v = Victim(obj=f"the {label(hid)}", damage=lambda n, why: fx_.damage_hero(state, hid, n, why),
               alive=lambda: bool(h.get("alive")), dodge_tail=" and carries on",
               block_tail="Step off the rubble, ahead or back: that ends the turn.")
    out: dict[str, Any] = {"trap": kind, "at": [h["x"], h["y"]]}
    res = spring_square(state, key, kind, v, hid, fx, spear_rolls=how == "step")
    hit = res.pop("hit", True)
    out.update(res)
    if kind == "block" and v.alive() and free_neighbours(state, h["x"], h["y"]):
        turn["leaveBlock"] = key
        turn["moveLeft"] = 1
        out["mustLeave"] = True
        return out
    if kind != "spear" or hit:
        out["turnEnded"] = True
    if out.get("turnEnded") and state.get("phase") == "heroes" and state.get("active") == hid:
        end_turn(state)
    return out


def on_step(state: GameState, quest: dict[str, Any], hid: str, fx: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """The hero has just moved onto their square. Spring a live trap there, or fall into a sprung pit."""
    h = state["heroes"][hid]
    turn = state.get("turn") or {}
    t = square_trap(state, quest, h["x"], h["y"])
    if not t:
        return None
    if t["sprung"]:
        if t["kind"] != "pit":
            return None
        # Into a pit that is already open (p.19: to reach a monster on the far side). The move ends here.
        turn["noUndo"] = True
        turn["moveLeft"] = 0
        dmg = fx_.damage_hero(state, hid, 1, f"The {label(hid)} drops into the pit")
        if not h.get("alive") and state.get("active") == hid:
            end_turn(state)
        return {"trap": "pit", "at": [h["x"], h["y"]], "damage": dmg, "moveEnded": True}
    return spring(state, hid, cell_key(h["x"], h["y"]), t["kind"], "step", fx)


def left_block(state: GameState, hid: str) -> None:
    """After the step off fallen rubble: that step ends the turn (p.18)."""
    turn = state.get("turn") or {}
    if turn.get("leaveBlock"):
        log(state, f"The {label(hid)} scrambles clear of the rubble.", True)
        end_turn(state)


def must_leave_block(state: GameState, hid: str) -> bool:
    """True while a hero on fresh rubble still has a square to step to (so may not just end the turn)."""
    turn = state.get("turn") or {}
    h = state["heroes"][hid]
    return bool(turn.get("leaveBlock")) and bool(free_neighbours(state, h["x"], h["y"]))


# ----- the two intents -----

def _adjacent_trap(state: GameState, quest: dict[str, Any], h: Hero, x: int, y: int) -> None:
    if abs(x - h["x"]) + abs(y - h["y"]) != 1:
        raise Illegal("Stand right next to the trap (not diagonally).")
    if step_edge_blocks(state.get("doors") or {}, h["x"], h["y"], x, y):
        raise Illegal("A wall or a closed door is between you and the trap.")


def jump(state: GameState, quest: dict[str, Any], trap: list[int], to: list[int], hid: str,
         fx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Jump over the trap on ``trap`` (next to the hero) to land on ``to`` (next to the trap)."""
    h = state["heroes"][hid]
    turn = state["turn"]
    tx, ty, lx, ly = int(trap[0]), int(trap[1]), int(to[0]), int(to[1])
    if fx_.has(h, "restrained"):
        raise Illegal("Held fast by the vines. Free yourself first.")
    if (turn.get("moveLeft") or 0) < 2:
        raise Illegal("Jumping a trap takes 2 squares of movement.")
    t = square_trap(state, quest, tx, ty)
    if not t or not t["known"]:
        raise Illegal("There is no trap you know of on that square.")
    if t["kind"] == "block" and t["sprung"]:
        raise Illegal("Fallen rubble cannot be jumped.")
    _adjacent_trap(state, quest, h, tx, ty)
    if abs(lx - tx) + abs(ly - ty) != 1 or (lx, ly) == (h["x"], h["y"]):
        raise Illegal("Land on a square right next to the trap, on another side than the one you jump from.")
    if step_edge_blocks(state.get("doors") or {}, tx, ty, lx, ly):
        raise Illegal("A wall or a closed door is in the way of that landing square.")
    blocker = blocker_at(state, quest, lx, ly)
    if blocker or cell_key(lx, ly) in rubble(state):
        raise Illegal(f"You cannot land there: {blocker or 'fallen rubble'}.")
    if hero_at(state, lx, ly):
        raise Illegal("You cannot land on another hero.")
    if hero_at(state, tx, ty, except_hero=hid):
        raise Illegal("Another hero is on that square.")
    roll = dice.roll_combat(1)
    state["dice"] = {"label": f"{label(hid)} jumps", "combat": roll, "mark": "skull"}
    turn["noUndo"] = True
    turn["moved"] = True
    who = label(hid)
    if roll[0] == "skull":
        log(state, f"The {who} tries to jump the {KIND_NAMES[t['kind']]} and falls short!", True)
        h["x"], h["y"] = tx, ty
        reveal_from(state, quest, tx, ty)
        if t["sprung"]:   # an open pit: in it, and that ends the turn
            dmg = fx_.damage_hero(state, hid, 1, "A pit trap")
            # The scroll every board shows, and the voice's call-out with it (it was missing here: Quest 5
            # playtest, 8 Dec 2026, the Dwarf fell short of the open pit in silence).
            note(state, fx, "A pit!", f"The {who} falls short and tumbles into the pit, losing {dmg} Body Point"
                 f"{'' if dmg == 1 else 's'}.", hid)
            if state.get("active") == hid:
                end_turn(state)
            return {"jumped": False, "roll": roll, "trap": "pit", "damage": dmg, "turnEnded": True}
        res = spring(state, hid, cell_key(tx, ty), t["kind"], "jump", fx)
        if state.get("active") == hid and not res.get("mustLeave"):
            end_turn(state)
            res["turnEnded"] = True
        return {"jumped": False, "roll": roll, **res}
    h["x"], h["y"] = lx, ly
    turn["moveLeft"] -= 2
    reveal_from(state, quest, lx, ly)
    log(state, f"The {who} leaps over the {KIND_NAMES[t['kind']]}.", True)
    return {"jumped": True, "roll": roll, "at": [lx, ly]}


def disarm(state: GameState, quest: dict[str, Any], trap: list[int], hid: str,
           fx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Disarm a trap the heroes know about (an action). A hero with the ``disarm`` ability (the Dwarf)
    needs no Tool Kit and fails only on a black shield; with a Tool Kit a skull fails."""
    h = state["heroes"][hid]
    turn = state["turn"]
    who = label(hid)
    if turn.get("actionDone"):
        raise Illegal("You have already taken your action this turn.")
    natural = has_ability(hid, "disarm")
    if not natural and not _has_tool_kit(state, hid):
        raise Illegal("Only the Dwarf, or a hero with a Tool Kit, can disarm traps.")
    tx, ty = int(trap[0]), int(trap[1])
    key = cell_key(tx, ty)
    k = known_traps(state).get(key)
    if not k or k.get("sprung"):
        raise Illegal("You can only disarm a trap you have found and that has not been sprung.")
    if fx_.has(h, "restrained"):
        raise Illegal("Held fast by the vines. Free yourself first.")
    if k["kind"] == "chest":
        if not can_melee(state.get("doors") or {}, h["x"], h["y"], tx, ty):
            raise Illegal("Stand right next to the chest to disarm it.")
    else:
        _adjacent_trap(state, quest, h, tx, ty)
        if hero_at(state, tx, ty) or cell_key(tx, ty) in monster_squares(state):
            raise Illegal("Someone is standing on that trap.")
    roll = dice.roll_combat(1)
    state["dice"] = {"label": f"{who} disarms", "combat": roll, "mark": "black" if natural else "skull"}
    turn["noUndo"] = True
    failed = roll[0] == ("black" if natural else "skull")
    name = KIND_NAMES[k["kind"]]
    out: dict[str, Any] = {"roll": roll, "trap": k["kind"]}
    if k["kind"] == "chest":
        qt = _quest_trap(quest, key) or {}
        letter = qt.get("note")
        _gone(state, key)
        state["trapsDisarmed"] = (state.get("trapsDisarmed") or []) + ([letter] if letter else [])
        if failed:
            trap_def = ((quest.get("notes") or {}).get(letter or "") or {}).get("trap") or {}
            dmg = fx_.damage_hero(state, hid, int(trap_def.get("damage") or 1), trap_def.get("text") or "The trap springs")
            if trap_def.get("poison"):
                h["poisonDamage"] = int(h.get("poisonDamage") or 0) + dmg
            out.update(disarmed=False, damage=dmg)
        else:
            log(state, f"The {who} disarms the {name}.", True)
            out["disarmed"] = True
        finish_action(state)
        if state.get("active") == hid and not h.get("alive"):
            end_turn(state)
        return out
    # A square trap: the hero moves onto it to work on it. That step is part of the action. Before rolling
    # to move it costs nothing and the hero may still roll and move afterwards; during a move it costs 1.
    h["x"], h["y"] = tx, ty
    if turn.get("moveRoll"):
        turn["moved"] = True
    if turn.get("moveLeft"):
        turn["moveLeft"] -= 1
    reveal_from(state, quest, tx, ty)
    if failed:
        log(state, f"The {who} fumbles the {name}!", True)
        out.update(disarmed=False, **spring(state, hid, key, k["kind"], "disarm", fx))
        if state.get("active") == hid and not out.get("mustLeave"):
            end_turn(state)
            out["turnEnded"] = True
        elif state.get("active") == hid:
            turn["actionDone"] = True
        return out
    _gone(state, key)
    log(state, f"The {who} disarms the {name}. The square is safe now.", True)
    out["disarmed"] = True
    # Disarming is the action, but the book lets the hero carry on with the move afterwards (p.19).
    turn["actionDone"] = True
    return out
