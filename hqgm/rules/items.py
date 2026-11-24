"""Potions and usable artifacts, and handing an item to another hero. Applied as their cards say.

:func:`use_item` (``items.<hero>`` lists what a hero carries; a used one moves to ``itemsUsed``):
* Potion of Healing: 1 red die of Body, any time, also at the moment of death (the hero rises).
* Potion of Strength / Defense: 2 extra dice on the next attack / defense (effects).
* Heroic Brew: drunk before attacking; that hero attacks twice this turn.
* Potion of Restoration: 1 Body and 1 Mind back. Potion of Speed: twice the red dice next move.
  Potion of Dexterity: +5 squares on the next movement roll.
* Holy Water: instead of attacking, kills an adjacent skeleton, zombie or mummy.
* Elixir of Life: a fallen hero rises with all Body and Mind.
* Ring of Return: every hero the wearer can see goes back to the stairway; once.
* Rod of Telekinesis: once per quest a monster misses its next turn, unless it rolls a 6 on 1 red die
  per Mind Point.
* Potion of Battle: drunk between the hero's attack roll and the monster's defense, it rerolls all the
  attack dice and the new roll stands (Dave's ruling). Only while an attack roll waits (``turn.attackRoll``).
* Venom Antidote: heals up to 2 Body lost to poison needles or darts. Poison damage is counted per hero in
  ``poisonDamage`` (Claude adds to it with gm_adjust when a poison needle or dart trap hits, until the server
  springs traps itself); the antidote heals min(2, poisonDamage) and lowers the counter by as much.
Items that work all the time (weapons, armor, rings, Talisman, Wand, Spell Ring) are not "used".

:func:`give_item`: on the giver's turn, a hero may hand an item to another hero (reference section 6).

Pure functions; ``state`` is mutated, dice come from hqgm.dice.
"""

from __future__ import annotations

from typing import Any

from .. import cards, dice
from ..board import HERO_LABELS, monster_name
from . import Illegal
from . import effects as fx_
from .geometry import can_melee
from .reveal import log
from .spells import UNDEAD, can_see
from .turns import finish_action
from . import combat

PASSIVE = {"Talisman of Lore", "Ring of Fortitude", "Wizard's Cloak", "Wizard’s Cloak", "Wand of Magic", "Spell Ring"}
RULING: dict[str, str] = {}
ONCE_PER_QUEST = {"Ring of Return", "Rod of Telekinesis"}   # kept, but spent for this quest (itemsUsed)


def _label(hid: str) -> str:
    return HERO_LABELS.get(hid, hid)


def _spend(state: dict[str, Any], hero: str, item: str) -> None:
    """Move one copy of ``item`` from the hero's items to itemsUsed."""
    items = state.setdefault("items", {}).setdefault(hero, [])
    items.remove(item)
    state.setdefault("itemsUsed", {}).setdefault(hero, []).append(item)


def _deck_of(item: str) -> str:
    c = cards.find(item)
    return c["deck"] if c else "treasure"


def use_item(state: dict[str, Any], quest: dict[str, Any], hero: str, item: str, target: str | None,
             rev: int, now: int) -> dict[str, Any]:
    h = state["heroes"].get(hero)
    if h is None:
        raise Illegal(f"No hero {hero!r}.")
    if item not in (state.get("items") or {}).get(hero, []):
        raise Illegal(f"The {_label(hero)} does not carry {item}.")
    if item in RULING:
        return {"needs_ruling": RULING[item]}
    if item in PASSIVE or (cards.find(item) or {}).get("slot") in ("weapon", "armor", "shield", "helmet", "bracers"):
        raise Illegal(f"{item} works all the time; there is nothing to drink or invoke.")
    if not h.get("alive") and item != "Potion of Healing":
        raise Illegal(f"The {_label(hero)} has fallen. Only a Potion of Healing works at the moment of death.")

    def on_turn(action: bool) -> None:
        if state.get("phase") != "heroes" or state.get("active") != hero:
            raise Illegal(f"{item} is used on the {_label(hero)}'s own turn.")
        if state.get("pending"):
            raise Illegal("Roll defense for the attack first.")
        if action and state["turn"].get("actionDone"):
            raise Illegal("You have already taken your action this turn.")

    who = _label(hero)
    caption = f"The {who} uses {item}"
    result: dict[str, Any] = {"item": item, "hero": hero}
    if item == "Potion of Battle":
        if state.get("active") != hero or not (state.get("turn") or {}).get("attackRoll"):
            raise Illegal("Drink the Potion of Battle right after your attack roll, before the monster defends.")
        combat.finish_attack(state, hero, True, {"id": f"s{rev}", "ts": now}, rev)
        return {"item": item, "hero": hero, "rerolled": True}
    if item == "Venom Antidote":
        owed = int(h.get("poisonDamage") or 0)
        if owed <= 0:
            raise Illegal("Venom Antidote only heals damage from poison needles or darts, and the "
                          f"{who} has none.")
        healed = fx_.heal_hero(state, hero, min(2, owed), "Venom Antidote")
        h["poisonDamage"] = owed - healed
        result["healed"] = healed
    elif item == "Potion of Healing":
        roll = dice.roll_red(1)
        state["dice"] = {"label": f"{who} drinks", "red": roll}
        result["healed"] = fx_.heal_hero(state, hero, roll[0], f"Potion of Healing (rolls {roll[0]})")
        caption = f"The {who} drinks a Potion of Healing"
    elif item == "Potion of Strength":
        fx_.add(h, "attackDice", item, n=2)
    elif item == "Potion of Defense":
        fx_.add(h, "defendDice", item, n=2)
    elif item == "Heroic Brew":
        on_turn(action=True)
        fx_.add(h, "extraAttack", item)
    elif item == "Potion of Restoration":
        b = min(1, h["maxBody"] - h["body"])
        mnd = min(1, h["maxMind"] - h["mind"])
        h["body"] += b
        h["mind"] += mnd
        log(state, f"Potion of Restoration: the {who} regains {b} Body and {mnd} Mind.", True)
    elif item == "Potion of Speed":
        fx_.add(h, "moveDice", item, mult=2)
    elif item == "Potion of Dexterity":
        fx_.add(h, "moveBonus", item, n=5)
    elif item == "Holy Water":
        on_turn(action=True)
        m = (state.get("monsters") or {}).get(target or "")
        if not m or m["t"] not in UNDEAD:
            raise Illegal("Holy Water needs an undead monster (skeleton, zombie or mummy) as the target.")
        if not can_melee(state.get("doors") or {}, h["x"], h["y"], m["x"], m["y"]):
            raise Illegal("Holy Water is used instead of attacking: stand next to the monster.")
        fx_.damage_monster(state, target, m["body"], "Holy Water")
        finish_action(state)
        caption += f" on the {monster_name(m)}"
        result["target"] = target
    elif item == "Elixir of Life":
        t = state["heroes"].get(target or "")
        if not t or t.get("alive"):
            raise Illegal("Elixir of Life brings back a fallen hero: give that hero as the target.")
        t["body"], t["mind"], t["alive"] = t["maxBody"], t["maxMind"], True
        log(state, f"Elixir of Life: the {_label(target)} returns with all Body and Mind.", True)
        caption += f" on the {_label(target)}"
        result["target"] = target
    elif item == "Ring of Return":
        st = (state.get("board") or {}).get("stairs") or quest["stairs"]
        moved = []
        for hid, t in state["heroes"].items():
            if t.get("alive") and (hid == hero or can_see(state, quest, (h["x"], h["y"]), (t["x"], t["y"]))):
                moved.append(hid)
        for hid in moved:
            state["heroes"][hid]["x"], state["heroes"][hid]["y"] = st["x"], st["y"]
        log(state, f"Ring of Return: {', '.join(_label(x) for x in moved)} vanish and reappear on the stairway.", True)
        result["returned"] = moved
    elif item == "Rod of Telekinesis":
        m = (state.get("monsters") or {}).get(target or "")
        if not m:
            raise Illegal("The Rod of Telekinesis needs a monster on the board as the target.")
        roll, resisted = fx_.mind_break_roll(m.get("mind", 0))
        if resisted:
            log(state, f"The {monster_name(m)} resists the Rod of Telekinesis (rolls {', '.join(map(str, roll))}).", True)
        else:
            m["skipRound"] = state.get("round") if state.get("phase") == "heroes" else (state.get("round") or 0) + 1
            log(state, f"The {monster_name(m)} is trapped by magical force and misses its next turn.", True)
        caption += f" on the {monster_name(m)}"
        result.update(target=target, resist=roll, trapped=not resisted)
    else:
        return {"needs_ruling": f"{item} is not handled by the server. Apply it with gm_adjust."}

    _spend(state, hero, item)
    state["reveal"] = {"id": f"r{rev}", "card": item, "deck": _deck_of(item), "hero": hero, "caption": caption, "ts": now}
    log(state, f"{caption}.")
    return result


def give_item(state: dict[str, Any], giver: str, to: str, item: str) -> None:
    """Hand an item to another hero. Only on the giver's turn; it does not use the action."""
    if state.get("phase") != "heroes" or state.get("active") != giver:
        raise Illegal(f"Items are given on the giver's own turn (it is not the {_label(giver)}'s turn).")
    if state.get("pending"):
        raise Illegal("Roll defense for the attack first.")
    if to == giver or to not in state["heroes"]:
        raise Illegal("Give it to another hero.")
    if not state["heroes"][to].get("alive"):
        raise Illegal(f"The {_label(to)} has fallen.")
    items = (state.get("items") or {}).get(giver, [])
    if item not in items:
        raise Illegal(f"The {_label(giver)} does not carry {item}.")
    g, r = state["heroes"][giver], state["heroes"][to]
    if g.get("carrying") == item:
        # A carried chest (Quest 4) changes hands; the new bearer may carry only one.
        if r.get("carrying"):
            raise Illegal(f"The {_label(to)} already carries a {r['carrying']}.")
        del g["carrying"]
        r["carrying"] = item
    items.remove(item)
    state.setdefault("items", {}).setdefault(to, []).append(item)
    log(state, f"The {_label(giver)} gives {item} to the {_label(to)}.")
