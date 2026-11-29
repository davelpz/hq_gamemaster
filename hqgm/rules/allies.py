"""Allies: figures on the heroes' side that are not heroes (Quest 2's Sir Ragnar). Playtest, 28 Nov 2026.

What it owns:
* ``game/state.allies`` = {id: {"id", "name", "x", "y", "body", "maxBody", "defend", "moveDice", "escort",
  "alive", "safe"?}}. ``escort`` is the hero who moves the ally (the one who opened Sir Ragnar's cell);
  ``safe`` is set once the ally stands on the stairway.
* :func:`add_ally`: put an ally on the board, from a quest event note's ``ally`` (Quest 2's X).
* :func:`roll`, :func:`step`: the escort, after their own turn, rolls the ally's movement (Sir Ragnar:
  1 red die) and moves him square by square. Once the escort has rolled for the ally their own turn is over:
  only the ally's move and End turn are left (intents._active_hero enforces it with ``turn.allyRoll``).
* :func:`squares`: where living allies stand, for monster movement (they block monsters like heroes do).
* :func:`target`: an ally as the target of a monster attack (zargon_turn). The defense roll is in combat.defend.

Quest 2's rules (Quest Book p.7, quest note X): Sir Ragnar may not attack, rolls 2 Defend dice and has 2 Body
Points. He must reach the stairs alive for the reward.

Dave's rulings (28 Nov 2026): when the escort falls, Zargon picks a new one (gm_adjust, or the players ask
Claude). Hidden traps spring under an ally as under a hero (:func:`_spring`): a pit costs 1 Body and ends
his move; a spear rolls 1 die, a skull costs 1 Body and ends his move, and the spear is spent either way; a
falling block rolls 3 dice and he must step off the rubble (1 square) before the escort ends the turn. An
ally never steps onto a known trap on purpose.

What it does not own: allies are not hero spell or potion targets.
"""

from __future__ import annotations

from typing import Any

from .. import dice
from ..board import HERO_LABELS, cell_key
from . import Illegal
from .geometry import step_edge_blocks
from .reveal import log


def allies(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return state.get("allies") or {}


def living(state: dict[str, Any]) -> list[dict[str, Any]]:
    return [a for a in allies(state).values() if a.get("alive", True)]


def squares(state: dict[str, Any]) -> set[str]:
    """Squares holding a living ally."""
    return {cell_key(a["x"], a["y"]) for a in living(state)}


def at(state: dict[str, Any], x: int, y: int) -> dict[str, Any] | None:
    return next((a for a in living(state) if (a["x"], a["y"]) == (x, y)), None)


def add_ally(state: dict[str, Any], spec: dict[str, Any], escort: str | None) -> dict[str, Any]:
    """Put the ally from a quest note on the board. ``escort``: the hero who moves them (None: Zargon picks)."""
    aid = spec["id"]
    dice_n = int(str(spec.get("move") or "1").split()[0]) if str(spec.get("move") or "1")[0].isdigit() else 1
    a = {"id": aid, "name": spec.get("name") or aid, "x": int(spec["x"]), "y": int(spec["y"]),
         "body": int(spec.get("body", 2)), "maxBody": int(spec.get("maxBody", spec.get("body", 2))),
         "defend": int(spec.get("defend", 2)), "moveDice": dice_n, "escort": escort, "alive": True}
    state.setdefault("allies", {})[aid] = a
    who = f" The {HERO_LABELS.get(escort, escort)} escorts him." if escort else ""
    log(state, f"{a['name']} joins the heroes (Body {a['body']}, Defend {a['defend']}, cannot attack).{who}", True)
    return a


def _escorted(state: dict[str, Any], aid: str, hero: str | None) -> tuple[str, dict[str, Any]]:
    """The ally ``aid`` and the active hero, who must be their escort, on a hero turn with no defense waiting."""
    a = allies(state).get(aid)
    if not a:
        raise Illegal(f"No ally {aid!r}.")
    if not a.get("alive", True):
        raise Illegal(f"{a['name']} has fallen.")
    if state.get("phase") != "heroes" or not state.get("turn"):
        raise Illegal("It is not a hero's turn.")
    hid = state.get("active")
    if hero and hero != hid:
        raise Illegal(f"It is the {HERO_LABELS.get(hid, hid)}'s turn.")
    if a.get("escort") != hid:
        esc = a.get("escort")
        raise Illegal(f"{a['name']} is moved by the {HERO_LABELS.get(esc, esc)}." if esc
                      else f"Nobody escorts {a['name']} yet: ask Zargon.")
    if state.get("pending"):
        raise Illegal("Roll defense for the attack first.")
    if (state["turn"] or {}).get("attackRoll"):
        raise Illegal("Finish the attack first: keep the roll or drink the Potion of Battle.")
    return hid, a


def roll(state: dict[str, Any], aid: str, hero: str | None = None) -> list[int]:
    """The escort rolls the ally's movement. This ends the escort's own turn (they move him after it)."""
    hid, a = _escorted(state, aid, hero)
    turn = state["turn"]
    if turn.get("allyRoll") is not None:
        raise Illegal(f"You have already rolled for {a['name']} this turn.")
    reds = dice.roll_red(a.get("moveDice", 1))
    turn["allyRoll"] = turn["allyLeft"] = sum(reds)
    turn["moveLeft"] = 0                     # the escort's own turn is over
    state["dice"] = {"label": f"{a['name']} moves", "red": reds}
    log(state, f"The {HERO_LABELS.get(hid, hid)} rolls {sum(reds)} to move {a['name']}.")
    return reds


def step(state: dict[str, Any], quest: dict[str, Any], aid: str, to: list[int] | tuple[int, int],
         hero: str | None = None, last: bool = False, fx: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Move the ally one square. He may pass over heroes but not end on one (the stairway excepted), and is
    stopped by walls, closed doors, furniture, rock, monsters and known traps. A hidden trap on the square
    springs (returned, as from hqgm.rules.traps.spring)."""
    from .intents import _stairs, hidden_blocker
    from .traps import known
    hid, a = _escorted(state, aid, hero)
    turn = state["turn"]
    if turn.get("allyRoll") is None:
        raise Illegal(f"Roll to move {a['name']} first.")
    if (turn.get("allyLeft") or 0) <= 0:
        raise Illegal(f"{a['name']} has no movement left.")
    x, y = int(to[0]), int(to[1])
    if abs(x - a["x"]) + abs(y - a["y"]) != 1:
        raise Illegal("One square at a time, never diagonally.")
    if step_edge_blocks(state.get("doors") or {}, a["x"], a["y"], x, y):
        raise Illegal("A wall or a closed door is in the way.")
    blocker = hidden_blocker(state, quest, x, y)
    if blocker:
        raise Illegal(f"The way is blocked by {blocker}.")
    t = known(state).get(cell_key(x, y))
    if t and t.get("kind") != "chest":
        raise Illegal(f"{a['name']} will not step onto a known trap.")
    if at(state, x, y):
        raise Illegal("Another ally stands there.")
    if last and not _stairs(state, x, y) and any(
            h.get("alive") and (h["x"], h["y"]) == (x, y) for h in state["heroes"].values()):
        raise Illegal(f"{a['name']} cannot end his move on a hero.")
    leaving_rubble = turn.get("allyLeaveBlock")
    a["x"], a["y"] = x, y
    turn["allyLeft"] -= 1
    if leaving_rubble:
        del turn["allyLeaveBlock"]               # off the fallen block: his move is over
        turn["allyLeft"] = 0
    if _stairs(state, x, y) and not a.get("safe"):
        a["safe"] = True
        log(state, f"{a['name']} reaches the stairway!", True)
    if last:
        turn["allyLeft"] = 0
    return _spring(state, quest, a, hid, fx)


def _damage(state: dict[str, Any], a: dict[str, Any], n: int, src: str) -> int:
    a["body"] = max(0, a["body"] - n)
    if n:
        log(state, f"{src}: {a['name']} loses {n} Body ({a['body']} left).", True)
    if a["body"] <= 0:
        fall(state, a)
    return n


def _spring(state: dict[str, Any], quest: dict[str, Any], a: dict[str, Any], hid: str,
            fx: dict[str, Any] | None) -> dict[str, Any] | None:
    """A hidden trap under the ally springs (known ones he never steps on). His move ends; the escort's turn
    does not (their own turn is already over; they still click End turn)."""
    from .traps import _gone, _mark, _note, square_trap
    t = square_trap(state, quest, a["x"], a["y"])
    if not t or t["known"]:
        return None
    turn = state["turn"]
    key, name = cell_key(a["x"], a["y"]), a["name"]
    out: dict[str, Any] = {"trap": t["kind"], "at": [a["x"], a["y"]], "ally": a["id"]}
    turn["allyLeft"] = 0
    if t["kind"] == "pit":
        _mark(state, key, "pit", True)
        _note(state, fx, "A pit!", f"{name} stumbles into a pit and loses 1 Body Point.", hid)
        out["damage"] = _damage(state, a, 1, "A pit trap")
    elif t["kind"] == "spear":
        _gone(state, key)
        roll = dice.roll_combat(1)
        state["dice"] = {"label": "Spear trap", "combat": roll, "mark": "skull"}
        out["roll"] = roll
        if roll[0] == "skull":
            _note(state, fx, "A spear trap!", f"A spear thrusts out at {name}!", hid)
            out["damage"] = _damage(state, a, 1, "A spear trap")
        else:
            _note(state, fx, "A spear trap!", f"A spear thrusts out, but {name} dodges it.", hid)
            log(state, f"A spear trap: {name} dodges the spear.", True)
            out["damage"] = 0
    elif t["kind"] == "block":
        _mark(state, key, "block", True)
        roll = dice.roll_combat(3)
        state["dice"] = {"label": "Falling block", "combat": roll, "mark": "skull"}
        out["roll"] = roll
        _note(state, fx, "A falling block!", f"The ceiling is caving in on {name}! Move him off the rubble, "
              "ahead or back.", hid)
        out["damage"] = _damage(state, a, roll.count("skull"), "A falling block trap")
        if a.get("alive", True) and _way_off(state, a):
            turn["allyLeaveBlock"] = key
            turn["allyLeft"] = 1
            out["mustLeave"] = True
    return out


def _way_off(state: dict[str, Any], a: dict[str, Any]) -> bool:
    """Whether a free square next to the ally lets him leave fallen rubble."""
    from .traps import rubble
    doors = state.get("doors") or {}
    rock = set((state.get("board") or {}).get("rock") or [])
    figs = {cell_key(h["x"], h["y"]) for h in state["heroes"].values() if h.get("alive")}
    figs |= {cell_key(m["x"], m["y"]) for m in (state.get("monsters") or {}).values()}
    furn = {cell_key(f["x"] + dx, f["y"] + dy) for f in (state.get("furniture") or {}).values()
            for dx in range(f.get("w", 1)) for dy in range(f.get("h", 1))}
    blocked = rubble(state) | rock | figs | furn | {cell_key(b["x"], b["y"]) for b in (state.get("blocked") or {}).values()}
    return any(cell_key(nx, ny) not in blocked and not step_edge_blocks(doors, a["x"], a["y"], nx, ny)
               for nx, ny in ((a["x"] + 1, a["y"]), (a["x"] - 1, a["y"]), (a["x"], a["y"] + 1), (a["x"], a["y"] - 1)))


def must_leave_block(state: dict[str, Any]) -> bool:
    return bool((state.get("turn") or {}).get("allyLeaveBlock"))


def target(state: dict[str, Any], tid: str) -> dict[str, Any] | None:
    """A living or fallen ally as a monster's target, or None when ``tid`` is not an ally."""
    return allies(state).get(tid)


def fall(state: dict[str, Any], a: dict[str, Any]) -> None:
    a["alive"] = False
    log(state, f"{a['name']} has fallen! The quest reward is lost.", True)


def summary_lines(state: dict[str, Any]) -> list[str]:
    out = []
    for a in allies(state).values():
        esc = a.get("escort")
        alive_esc = esc and state["heroes"].get(esc, {}).get("alive")
        out.append(f"Ally {a['name']} ({a['id']}) at {a['x']},{a['y']}: Body {a['body']}/{a['maxBody']}, Defend "
                   f"{a['defend']}" + ("" if a.get("alive", True) else " (FALLEN: no reward)")
                   + (" ON THE STAIRWAY" if a.get("safe") else "")
                   + (f", escorted by the {HERO_LABELS.get(esc, esc)}" if alive_esc else
                      ". NO LIVING ESCORT: set one with gm_adjust {\"allies\": {\"" + a["id"] + "\": {\"escort\": hero}}}"))
    return out
