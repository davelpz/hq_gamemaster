"""Hero attacks and hero defense. Ported from web/js/board.js (``attack`` and ``defend``).

* :func:`attack`: the active hero attacks an adjacent monster. Combat dice: skulls hit, the monster
  blocks with black shields. Courage (``bonusAttack``) adds dice once. A monster at 0 Body is removed
  and listed in ``dead``.
* :func:`defend`: a hero rolls defense against the first ``pending`` attack. White shields block. A hero at
  0 Body falls, and the other attacks still queued against them are dropped ("a blow on a fallen foe").

Both write ``fx`` (the battle-panel animation every open board plays once), ``dice`` (the dice tray)
and a log line, with the same shapes as the board did (docs/reference section 4a).

Dice come from hqgm.dice (the only source of randomness). The order of the rolls matches board.js so a
golden game recorded from the old board replays identically.
"""

from __future__ import annotations

from typing import Any

from .. import dice
from ..board import monster_name
from . import Illegal
from .geometry import can_melee
from .reveal import log
from .turns import end_turn, finish_action, label, start_round


def _count(faces: list[str], face: str) -> int:
    return sum(1 for f in faces if f == face)


def _mref(m: dict[str, Any]) -> dict[str, Any]:
    return {"k": "m", "id": m["id"], "t": m["t"], "name": m.get("name"), "x": m["x"], "y": m["y"]}


def attack(state: dict[str, Any], hid: str, mid: str, fx: dict[str, Any]) -> None:
    """``hid`` (the active hero, already checked by the caller) attacks monster ``mid``.

    ``fx`` carries the new fx ``id`` and ``ts``; the caller makes them (rules stay free of clocks).
    """
    turn = state["turn"]
    if turn.get("actionDone"):
        raise Illegal("You have already taken your action this turn.")
    h = state["heroes"][hid]
    m = (state.get("monsters") or {}).get(mid)
    if not m:
        raise Illegal("There is no such monster on the board.")
    if not can_melee(state.get("doors") or {}, h["x"], h["y"], m["x"], m["y"]):
        raise Illegal("Move next to the monster first (no wall or closed door between you).")
    bonus = h.get("bonusAttack") or 0
    atk = dice.roll_combat(h["attack"] + bonus)
    hits = _count(atk, "skull")
    if bonus:
        del h["bonusAttack"]
        log(state, f"{label(hid)} rolls {bonus} extra dice from Courage.", True)
    defence: list[str] = []
    blocks = 0
    if hits > 0:
        defence = dice.roll_combat(m["defend"])
        blocks = _count(defence, "black")
    dmg = max(0, hits - blocks)
    name = monster_name(m)
    ev = {"type": "attack", "a": {"k": "h", "id": hid, "x": h["x"], "y": h["y"]}, "d": _mref(m),
          "atk": atk, "def": defence, "am": "skull", "dm": "black", "hits": hits, "dmg": dmg,
          "kill": dmg > 0 and m["body"] - dmg <= 0, "left": max(0, m["body"] - dmg)}
    state["fx"] = {"id": fx["id"], "ts": fx["ts"], "ev": [ev]}
    m["body"] -= dmg
    state["dice"] = {"label": f"{label(hid)} attacks", "combat": atk, "vs": defence, "mark": "skull", "vsMark": "black"}
    msg = f"{label(hid)} attacks {name}: {hits} skull{'' if hits == 1 else 's'}"
    if hits:
        msg += f", {name} blocks {blocks}"
    if dmg and m["body"] <= 0:
        msg += f". {name} is destroyed!"
        del state["monsters"][mid]
        state.setdefault("dead", []).append(mid)
    elif dmg:
        msg += f". {name} takes {dmg} damage ({m['body']} Body left)."
    else:
        msg += ". No damage."
    log(state, msg)
    finish_action(state)


def defend(state: dict[str, Any], pid: str | None, fx: dict[str, Any]) -> None:
    """Roll defense for pending attack ``pid`` (must be the first one; None means the first one)."""
    pending = state.get("pending") or []
    if not pending:
        raise Illegal("There is no attack to defend against.")
    p = pending[0]
    if pid is not None and pid != p["id"]:
        raise Illegal("Defend against the attacks in order: the first one is waiting.")
    hero = p["hero"]
    h = state["heroes"][hero]
    roll = dice.roll_combat(h["defend"])
    blocks = _count(roll, "white")
    dmg = max(0, p["hits"] - blocks)
    h["body"] = max(0, h["body"] - dmg)
    pm = (state.get("monsters") or {}).get(p.get("mid"))
    state["fx"] = {"id": fx["id"], "ts": fx["ts"], "ev": [{
        "type": "defend", "pid": p["id"], "a": _mref(pm) if pm else None,
        "d": {"k": "h", "id": hero, "x": h["x"], "y": h["y"]}, "hits": p["hits"], "def": roll, "dm": "white",
        "dmg": dmg, "fell": h["body"] <= 0, "left": h["body"]}]}
    state["dice"] = {"label": f"{label(hero)} defends", "combat": roll, "mark": "white"}
    msg = f"{label(hero)} blocks {min(blocks, p['hits'])} of {p['hits']}"
    msg += f" and loses {dmg} Body ({h['body']} left)." if dmg else " and takes no damage."
    if h["body"] <= 0:
        h["alive"] = False
        msg += f" {label(hero)} has fallen!"
    log(state, msg)
    state["pending"] = [x for x in pending if x["id"] != p["id"]]
    if h["body"] <= 0:
        # Later attacks already queued against this hero are wasted: drop them so the turn finishes on its own.
        for v in [x for x in state["pending"] if x["hero"] == hero]:
            vm = (state.get("monsters") or {}).get(v.get("mid"))
            log(state, f"{monster_name(vm) if vm else 'A monster'}'s blow lands on a fallen foe.", True)
        state["pending"] = [x for x in state["pending"] if x["hero"] != hero]
    if not state["pending"] and state.get("phase") == "zargon" and state.get("zargonDone"):
        start_round(state)
    if state.get("phase") == "heroes" and state.get("active") and not state["heroes"][state["active"]].get("alive"):
        end_turn(state)
