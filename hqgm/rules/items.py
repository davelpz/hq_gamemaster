"""Potions and usable artifacts, and handing an item to another hero. Applied as their cards say.

:func:`use_item` (``items.<hero>`` lists what a hero carries; a used one moves to ``itemsUsed``):
* Potion of Healing: 1 red die of Body, any time, also at the moment of death (the hero rises).
* Potion of Strength / Defense: 2 extra dice on the next attack / defense (effects).
* Heroic Brew: drunk before attacking; that hero attacks twice this turn.
* Potion of Restoration: 1 Body and 1 Mind back. Potion of Speed: twice the red dice next move.
  Potion of Dexterity: +5 squares on the next movement roll.
* Holy Water: instead of attacking, kills an adjacent undead monster (skeleton, zombie or mummy).
* Elixir of Life: a fallen hero rises with all Body and Mind.
* Ring of Return: every hero the wearer can see goes back to the stairway; once.
* Rod of Telekinesis: once per quest a monster misses its next turn, unless it rolls a 6 on 1 red die
  per Mind Point.
* Potion of Battle: drunk between the hero's attack roll and the monster's defense, it rerolls all the
  attack dice and the new roll stands (Dave's ruling). Only while an attack roll waits (``turn.attackRoll``).
* Venom Antidote: heals up to 2 Body lost to poison needles or darts. Poison damage is counted per hero in
  ``poisonDamage`` (Claude adds to it with gm_adjust when a poison needle or dart trap hits, until the server
  springs traps itself); the antidote heals min(2, poisonDamage) and lowers the counter by as much.
Items that work all the time (weapons, armor, and the cards marked ``passive`` in cards.json: rings,
Talisman, Wand, Spell Ring, Wizard's Cloak) are not "used".

Quest items (``questItems`` in the quest file, issue #43) are not cards: Quest 7's "Flask of Purple Liquid".
Using one runs its ``do`` list (hqgm.rules.events, with the user as the hero it concerns), which the browser
never sees before then. One that leaves the hero unable to act (turned to stone) on their own turn ends it.

Each card is one handler registered with ``@item("Card Name")`` in :data:`ITEMS`; adding a card is one handler
plus its data, with no change to :func:`use_item`. A card with no handler returns ``needs_ruling``.

:func:`give_item`: on the giver's turn, a hero may hand an item to another hero (reference section 6).

Pure functions; ``state`` is mutated, dice come from hqgm.dice.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .. import cards, dice
from ..roster import has_tag, monster_name
from . import Illegal, combat, equipment, events
from . import effects as fx_
from .figures import The, can_see, label, the
from .geometry import can_melee
from .reveal import log, reveal_from
from .schema import GameState, Hero, Quest, QuestItem
from .turns import end_turn, finish_action

WORN_SLOTS = ("weapon", "armor", "shield", "helmet", "bracers")


def _spend(state: GameState, hero: str, item: str) -> None:
    """Move one copy of ``item`` from the hero's items to itemsUsed."""
    items = state.setdefault("items", {}).setdefault(hero, [])
    items.remove(item)
    state.setdefault("itemsUsed", {}).setdefault(hero, []).append(item)


def _deck_of(item: str) -> str:
    c = cards.find(item)
    return c["deck"] if c else "treasure"


@dataclass
class ItemUse:
    """One use of an item, handed to its handler. A handler changes ``state``, may add to ``caption`` (the card
    reveal's line) and ``result`` (returned to the caller), and raises Illegal when the card says no."""
    state: GameState
    quest: Quest
    hero: str
    item: str
    target: str | None
    rev: int
    now: int
    caption: str = ""
    result: dict[str, Any] = field(default_factory=dict)

    @property
    def h(self) -> Hero:
        return self.state["heroes"][self.hero]

    @property
    def who(self) -> str:
        return label(self.hero, self.state)

    def on_turn(self, action: bool) -> None:
        """Refuse unless it is the hero's own turn (``action``: and they still have their action)."""
        state = self.state
        if state.get("phase") != "heroes" or state.get("active") != self.hero:
            raise Illegal(f"{self.item} is used on {the(self.hero, self.state)}'s own turn.")
        if state.get("pending"):
            raise Illegal("Roll defense for the attack first.")
        if action and state["turn"].get("actionDone"):
            raise Illegal("You have already taken your action this turn.")


Handler = Callable[[ItemUse], "dict[str, Any] | None"]


@dataclass(frozen=True)
class ItemHandler:
    run: Handler           # returning a dict ends use_item early: the handler spent the item itself
    fallen: bool = False   # may be used by a hero at the moment of death
    target: str | None = None   # what the board asks for first: "monster", "fallen" (a fallen hero) or None


# Card name (cards.norm) -> handler. Adding an item card is one handler here plus its card in cards.json.
ITEMS: dict[str, ItemHandler] = {}


def item(*names: str, fallen: bool = False, target: str | None = None) -> Callable[[Handler], Handler]:
    """Register the decorated function as the handler for the item card(s) ``names``. ``target``: the kind of
    target the card needs, so the board can offer the choices (hqgm.rules.options)."""
    def deco(fn: Handler) -> Handler:
        for n in names:
            ITEMS[cards.norm(n)] = ItemHandler(fn, fallen, target)
        return fn
    return deco


def use_item(state: GameState, quest: Quest, hero: str, item: str, target: str | None,
             rev: int, now: int) -> dict[str, Any]:
    """Use (drink, invoke) an item the hero carries, as its card says. Returns what happened, or
    ``{"needs_ruling": ...}`` for a card with no handler (Claude applies it with gm_adjust)."""
    h = state["heroes"].get(hero)
    if h is None:
        raise Illegal(f"No hero {hero!r}.")
    if item not in (state.get("items") or {}).get(hero, []):
        raise Illegal(f"{The(hero, state)} does not carry {item}.")
    if (why := equipment.item_block(h, hero)):
        raise Illegal(why)
    if cards.flag(item, "passive") or (cards.find(item) or {}).get("slot") in WORN_SLOTS:
        raise Illegal(f"{item} works all the time; there is nothing to drink or invoke.")
    handler = ITEMS.get(cards.norm(item))
    if h.get("escaped"):
        raise Illegal(f"{The(hero, state)} has escaped up the stairway and is no longer in the dungeon.")
    if not h.get("alive") and not (handler and handler.fallen):
        raise Illegal(f"{The(hero, state)} has fallen. Only a Potion of Healing works at the moment of death.")
    if handler is None and quest_item(quest, item) is not None:
        return _use_quest_item(state, quest, hero, item, rev, now)
    if handler is None:
        return {"needs_ruling": f"{item} is not handled by the server. Apply it with gm_adjust."}

    c = ItemUse(state, quest, hero, item, target, rev, now, caption=f"{The(hero, state)} uses {item}",
                result={"item": item, "hero": hero})
    early = handler.run(c)
    if early is not None:
        return early
    _spend(state, hero, item)
    state["reveal"] = {"id": f"r{rev}", "card": item, "deck": _deck_of(item), "hero": hero, "caption": c.caption,
                       "ts": now}
    log(state, f"{c.caption}.")
    return c.result


def quest_item(quest: Quest, item: str) -> QuestItem | None:
    """The quest's own item called ``item`` (``questItems``; names compared as card names are), or None."""
    return next((v for k, v in (quest.get("questItems") or {}).items() if cards.norm(k) == cards.norm(item)), None)


def _use_quest_item(state: GameState, quest: Quest, hero: str, item: str, rev: int,
                    now: int) -> dict[str, Any]:
    """Use a quest item: it is spent, then its ``do`` list runs for this hero. A hero it disables on their own
    turn (stone) has their turn end at once; the rest of the turn passes to the next hero."""
    spec = quest_item(quest, item) or {}
    _spend(state, hero, item)
    log(state, f"{The(hero, state)} uses the {item}.")
    out = events.apply(state, quest, item, list(spec.get("do") or []), hero, {"id": f"s{rev}", "ts": now}, rev, now)
    h = state["heroes"][hero]
    if state.get("phase") == "heroes" and state.get("active") == hero and (why := fx_.disabled(h)):
        log(state, f"{The(hero, state)} {why}: their turn ends.")
        end_turn(state)
    return {"item": item, "hero": hero, "effects": out}


# ----- the handlers, one per card -----

@item("Potion of Battle")
def _potion_of_battle(c: ItemUse) -> dict[str, Any]:
    if c.state.get("active") != c.hero or not (c.state.get("turn") or {}).get("attackRoll"):
        raise Illegal("Drink the Potion of Battle right after your attack roll, before the monster defends.")
    combat.finish_attack(c.state, c.hero, True, {"id": f"s{c.rev}", "ts": c.now}, c.rev)   # spends it
    return {"item": c.item, "hero": c.hero, "rerolled": True}


@item("Venom Antidote")
def _venom_antidote(c: ItemUse) -> None:
    owed = int(c.h.get("poisonDamage") or 0)
    if owed <= 0:
        raise Illegal(f"Venom Antidote only heals damage from poison needles or darts, and {the(c.hero, c.state)} has none.")
    healed = fx_.heal_hero(c.state, c.hero, min(2, owed), "Venom Antidote")
    c.h["poisonDamage"] = owed - healed
    c.result["healed"] = healed


@item("Potion of Healing", fallen=True)
def _potion_of_healing(c: ItemUse) -> None:
    roll = dice.roll_red(1)
    c.state["dice"] = {"label": f"{c.who} drinks", "red": roll, "hero": c.hero}
    c.result["healed"] = fx_.heal_hero(c.state, c.hero, roll[0], f"Potion of Healing (rolls {roll[0]})")
    c.caption = f"{The(c.hero, c.state)} drinks a Potion of Healing"


@item("Potion of Strength")
def _potion_of_strength(c: ItemUse) -> None:
    fx_.add(c.h, "attackDice", c.item, n=2)


@item("Potion of Defense")
def _potion_of_defense(c: ItemUse) -> None:
    fx_.add(c.h, "defendDice", c.item, n=2)


@item("Heroic Brew")
def _heroic_brew(c: ItemUse) -> None:
    c.on_turn(action=True)
    fx_.add(c.h, "extraAttack", c.item)


@item("Potion of Restoration")
def _potion_of_restoration(c: ItemUse) -> None:
    h = c.h
    b = min(1, h["maxBody"] - h["body"])
    mnd = min(1, h["maxMind"] - h["mind"])
    h["body"] += b
    h["mind"] += mnd
    log(c.state, f"Potion of Restoration: {the(c.hero, c.state)} regains {b} Body and {mnd} Mind.", True)


@item("Potion of Speed")
def _potion_of_speed(c: ItemUse) -> None:
    fx_.add(c.h, "moveDice", c.item, mult=2)


@item("Potion of Dexterity")
def _potion_of_dexterity(c: ItemUse) -> None:
    fx_.add(c.h, "moveBonus", c.item, n=5)


@item("Holy Water", target="monster")
def _holy_water(c: ItemUse) -> None:
    c.on_turn(action=True)
    m = (c.state.get("monsters") or {}).get(c.target or "")
    if not m or not has_tag(m["t"], "undead"):
        raise Illegal("Holy Water needs an undead monster (skeleton, zombie or mummy) as the target.")
    if not can_melee(c.state.get("doors") or {}, c.h["x"], c.h["y"], m["x"], m["y"]):
        raise Illegal("Holy Water is used instead of attacking: stand next to the monster.")
    fx_.damage_monster(c.state, str(c.target), m["body"], "Holy Water", by=c.hero)
    finish_action(c.state)
    c.caption += f" on the {monster_name(m)}"
    c.result["target"] = c.target


@item("Elixir of Life", target="fallen")
def _elixir_of_life(c: ItemUse) -> None:
    t = c.state["heroes"].get(c.target or "")
    if not t or t.get("alive") or t.get("escaped"):
        raise Illegal("Elixir of Life brings back a fallen hero: give that hero as the target.")
    t["body"], t["mind"], t["alive"] = t["maxBody"], t["maxMind"], True
    log(c.state, f"Elixir of Life: {the(c.target, c.state)} returns with all Body and Mind.", True)
    c.caption += f" on {the(c.target, c.state)}"
    c.result["target"] = c.target


@item("Ring of Return")
def _ring_of_return(c: ItemUse) -> None:
    state, h = c.state, c.h
    st = (state.get("board") or {}).get("stairs") or c.quest["stairs"]
    moved = [hid for hid, t in state["heroes"].items()
             if t.get("alive") and (hid == c.hero or can_see(state, c.quest, (h["x"], h["y"]), (t["x"], t["y"])))]
    for hid in moved:
        state["heroes"][hid]["x"], state["heroes"][hid]["y"] = st["x"], st["y"]
    if moved:
        reveal_from(state, c.quest, st["x"], st["y"])      # they look round (the stairway may be unseen: Quest 9)
    log(state, f"Ring of Return: {', '.join(label(x, state) for x in moved)} vanish and reappear on the stairway.", True)
    c.result["returned"] = moved


@item("Rod of Telekinesis", target="monster")
def _rod_of_telekinesis(c: ItemUse) -> None:
    state = c.state
    m = (state.get("monsters") or {}).get(c.target or "")
    if not m:
        raise Illegal("The Rod of Telekinesis needs a monster on the board as the target.")
    roll, resisted = fx_.mind_break_roll(m.get("mind", 0))
    if resisted:
        log(state, f"The {monster_name(m)} resists the Rod of Telekinesis (rolls {', '.join(map(str, roll))}).", True)
    else:
        m["skipRound"] = state.get("round") if state.get("phase") == "heroes" else (state.get("round") or 0) + 1
        log(state, f"The {monster_name(m)} is trapped by magical force and misses its next turn.", True)
    c.caption += f" on the {monster_name(m)}"
    c.result.update(target=c.target, resist=roll, trapped=not resisted)


# ----- handing items over -----

def give_item(state: GameState, giver: str, to: str, item: str) -> None:
    """Hand an item or a weapon to another hero. Only on the giver's turn; it does not use the action.

    Weapons too (Dave, 12 Dec 2026: Quest 12's Wizard's Staff was found by the Barbarian, who cannot fight with
    it, and nothing could pass it to the Wizard). A weapon leaves the giver's weapons (their hand falls back to
    the next one, hqgm.rules.combat.part_with) and joins the taker's if they can use it, else their items."""
    if state.get("phase") != "heroes" or state.get("active") != giver:
        raise Illegal(f"Items are given on the giver's own turn (it is not {the(giver, state)}'s turn).")
    if state.get("pending"):
        raise Illegal("Roll defense for the attack first.")
    if to == giver or to not in state["heroes"]:
        raise Illegal("Give it to another hero.")
    if not state["heroes"][to].get("alive"):
        raise Illegal(f"{The(to, state)} has fallen.")
    items = (state.get("items") or {}).get(giver, [])
    g, r = state["heroes"][giver], state["heroes"][to]
    weapon = item not in items and item in combat.hero_weapons(g)
    if item not in items and not weapon:
        raise Illegal(f"{The(giver, state)} does not carry {item}.")
    if g.get("carrying") == item:
        # A carried chest (Quest 4) changes hands; the new bearer may carry only one.
        if r.get("carrying"):
            raise Illegal(f"{The(to, state)} already carries a {r['carrying']}.")
        del g["carrying"]
        r["carrying"] = item
    if weapon:
        combat.part_with(g, item)
    else:
        items.remove(item)
    if combat.usable_weapon(to, item):
        r["weapons"] = combat.hero_weapons(r) + [item]     # a weapon handed over is ready to fight with
        if not r.get("weapon"):
            combat.hold(r, item)                           # empty-handed: they take it up
    else:
        state.setdefault("items", {}).setdefault(to, []).append(item)
    log(state, f"{The(giver, state)} gives {item} to {the(to, state)}.")
