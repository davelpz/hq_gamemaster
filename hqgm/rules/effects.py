"""Effects on figures (DESIGN.md 4.3): what spells, potions and Dread spells leave behind on a hero or monster.

Each hero and monster may carry ``effects``: a list of ``{"kind": ..., "src": <card name>, ...}``. Kinds:

Heroes
* ``attackDice`` {n}: n extra combat dice on the next attack (Courage, Potion of Strength). Courage also has
  ``breakNoLos``: it ends the moment no monster is in the hero's line of sight.
* ``defendDice`` {n}: n extra dice on the next defense (Potion of Defense).
* ``rockSkin`` {n}: n extra dice on every defense until the hero loses a Body Point.
* ``extraAttack``: the next attack does not use up the action, so the hero attacks twice (Heroic Brew).
* ``moveDice`` {mult}: the next movement roll uses mult times the red dice (Swift Wind, Potion of Speed).
* ``moveBonus`` {n}: n extra squares on the next movement roll (Potion of Dexterity).
* ``passThroughRock``: the next move may go through walls. Ending it in solid rock traps the hero forever.
* ``veilOfMist``: the next move may pass through squares with monsters (not end on one).
* ``fear``: attacks with 1 die only.
* ``sleep``, ``paralyzed``: no moving, attacking or defending (Dread Sleep, Cloud of Dread).
* ``commanded``: Zargon controls the hero; the hero's own turns are skipped (Command).
* ``missTurn``: the next turn is skipped, then the effect ends (Dread Tempest).
* ``dreadlights``: monsters roll 1 extra die when they attack this hero.
* ``restrained``: cannot move until an action frees them (Creeping Grasp vines).
Monsters
* ``sleep``: no moving, attacking or defending (hero Sleep spell).
* (``skipRound`` stays a plain field on monsters: Tempest, Rod of Telekinesis; zargon_turn reads it.)

Breaking free: Fear, Sleep, Cloud of Dread and Command break on a 6 with 1 red die per Mind Point;
Dreadlights on a 5 or 6 with 1 red die. The cards say "at once or on a future turn": the cast rolls the
first try (where the card allows it), and the server rolls again at the start of each of the hero's turns
(for a sleeping monster, at the start of each Zargon turn).

Pure functions; dice from hqgm.dice. ``bonusAttack`` (the artifact-era Courage field) is still honoured by
combat so old saves keep working.
"""

from __future__ import annotations

from typing import Any

from .. import dice
from ..board import HERO_LABELS, monster_name
from .reveal import log

# Effects that stop a hero from taking their turn, and the words for the log.
DISABLING = {"sleep": "is asleep", "paralyzed": "is paralyzed", "commanded": "is under Zargon's command",
             "missTurn": "misses this turn"}
# Effects that break on a 6 with 1 red die per Mind Point.
MIND_BREAK = {"fear", "sleep", "paralyzed", "commanded"}
MOVE_ONLY = {"passThroughRock", "veilOfMist"}


def effects(fig: dict[str, Any]) -> list[dict[str, Any]]:
    return fig.get("effects") or []


def has(fig: dict[str, Any], kind: str) -> bool:
    return any(e.get("kind") == kind for e in effects(fig))


def get(fig: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    return [e for e in effects(fig) if e.get("kind") == kind]


def add(fig: dict[str, Any], kind: str, src: str, **extra: Any) -> None:
    """Add an effect. The same kind from the same card does not stack (casting Rock Skin twice is one)."""
    lst = fig.setdefault("effects", [])
    if any(e.get("kind") == kind and e.get("src") == src for e in lst):
        return
    lst.append({"kind": kind, "src": src, **extra})


def remove(fig: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    """Remove every effect of ``kind``; returns what was removed."""
    lst = effects(fig)
    gone = [e for e in lst if e.get("kind") == kind]
    if gone:
        fig["effects"] = [e for e in lst if e.get("kind") != kind]
        if not fig["effects"]:
            del fig["effects"]
    return gone


def disabled(fig: dict[str, Any]) -> str | None:
    """Why a hero cannot act this turn, or None."""
    for kind, why in DISABLING.items():
        if has(fig, kind):
            return why
    return None


def cannot_defend(fig: dict[str, Any]) -> bool:
    return has(fig, "sleep") or has(fig, "paralyzed")


def mind_break_roll(mind: int) -> tuple[list[int], bool]:
    """1 red die per Mind Point; a 6 breaks the spell. A figure with no Mind cannot break it this way."""
    roll = dice.roll_red(max(0, mind))
    return roll, 6 in roll


def try_break(state: dict[str, Any], hid: str, kind: str) -> bool:
    """One attempt to throw off ``kind``. Logs the roll. Returns True when the effect is gone."""
    h = state["heroes"][hid]
    who = HERO_LABELS.get(hid, hid)
    src = (get(h, kind) or [{}])[0].get("src", kind)
    if kind in MIND_BREAK:
        roll, broken = mind_break_roll(h["mind"])
    elif kind == "dreadlights":
        roll = dice.roll_red(1)
        broken = roll[0] >= 5
    else:
        return False
    if broken:
        remove(h, kind)
    log(state, f"{who} tries to break {src}: rolls {', '.join(map(str, roll)) or 'nothing'}. "
               + ("The spell is broken!" if broken else "The spell holds."), True)
    return broken


def hero_turn_starts(state: dict[str, Any], hid: str) -> str | None:
    """Start-of-turn effects for the hero whose turn begins. Returns why the turn is skipped, or None.

    Order: break attempts first (Fear, Sleep, paralysis, Command, Dreadlights), then a missed turn from
    Tempest is used up. A hero still disabled after that skips the turn.
    """
    h = state["heroes"][hid]
    if not effects(h):
        return None
    for kind in ("sleep", "paralyzed", "commanded", "fear", "dreadlights"):
        if has(h, kind):
            try_break(state, hid, kind)
    if has(h, "missTurn"):
        remove(h, "missTurn")
        return DISABLING["missTurn"]
    return disabled(h)


def monster_wakes(state: dict[str, Any], m: dict[str, Any]) -> bool:
    """Start of Zargon's turn: a sleeping monster tries to wake (6 on 1 red die per Mind Point). True if awake."""
    if not has(m, "sleep"):
        return True
    roll, broken = mind_break_roll(m.get("mind", 0))
    if broken:
        remove(m, "sleep")
    log(state, f"{monster_name(m)} stirs in its sleep: rolls {', '.join(map(str, roll)) or 'nothing'}. "
               + ("It wakes!" if broken else "It sleeps on."), True)
    return broken


def hero_damaged(state: dict[str, Any], hid: str, amount: int) -> None:
    """Things that end when a hero loses Body: Rock Skin (and the artifact-era ``rockSkin`` field)."""
    if amount <= 0:
        return
    h = state["heroes"][hid]
    if remove(h, "rockSkin"):
        log(state, f"The {HERO_LABELS.get(hid, hid)}'s Rock Skin crumbles.", True)


def damage_hero(state: dict[str, Any], hid: str, amount: int, why: str) -> int:
    """Take ``amount`` Body from a hero (not below 0), fell them at 0. Returns the damage done."""
    h = state["heroes"][hid]
    dmg = max(0, min(amount, h["body"]))
    h["body"] -= dmg
    hero_damaged(state, hid, dmg)
    who = HERO_LABELS.get(hid, hid)
    msg = f"{why}: the {who} loses {dmg} Body ({h['body']} left)." if dmg else f"{why}: the {who} takes no damage."
    if h["body"] <= 0 and h.get("alive"):
        h["alive"] = False
        msg += f" The {who} has fallen!"
    log(state, msg, True)
    return dmg


def damage_monster(state: dict[str, Any], mid: str, amount: int, why: str) -> int:
    """Take ``amount`` Body from a monster; at 0 it is removed and listed in ``dead``."""
    m = state["monsters"][mid]
    dmg = max(0, amount)
    m["body"] -= dmg
    name = monster_name(m)
    if dmg and m["body"] <= 0:
        del state["monsters"][mid]
        state.setdefault("dead", []).append(mid)
        log(state, f"{why}: {name} is destroyed!", True)
    elif dmg:
        log(state, f"{why}: {name} takes {dmg} damage ({m['body']} Body left).", True)
    else:
        log(state, f"{why}: {name} takes no damage.", True)
    return dmg


def heal_hero(state: dict[str, Any], hid: str, amount: int, why: str) -> int:
    """Restore up to ``amount`` Body, not above the starting Body. A fallen hero healed above 0 rises."""
    h = state["heroes"][hid]
    healed = max(0, min(amount, h["maxBody"] - h["body"]))
    h["body"] += healed
    who = HERO_LABELS.get(hid, hid)
    msg = f"{why}: the {who} regains {healed} Body ({h['body']}/{h['maxBody']})."
    if h["body"] > 0 and not h.get("alive"):
        h["alive"] = True
        msg += f" The {who} rises!"
    log(state, msg, True)
    return healed
