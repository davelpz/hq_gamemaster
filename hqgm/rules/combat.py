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

from typing import Any, cast

from .. import cards, dice
from ..roster import SWINGS, has_tag, monster_name, the_monster
from . import Illegal, fx_rev
from . import effects as fx_
from .allies import fall as ally_fall
from .figures import The, can_see, label, mref, striker, the
from .geometry import can_melee, can_melee_diagonal
from .reveal import log
from .schema import GameState, Hero, Monster, Quest
from .traps import hero_dice, monster_dice
from .turns import end_turn, finish_action, start_round


def _count(faces: list[str], face: str) -> int:
    return sum(1 for f in faces if f == face)


FISTS = "fists"        # no usable weapon: 1 die, next to the monster only (Dave's ruling)


def hero_weapons(h: Hero) -> list[str]:
    """The weapons a hero carries in this quest (the campaign's list; at least the one in hand)."""
    if h.get("weapons") is not None:
        return list(h["weapons"])
    w = h.get("weapon")
    return [w] if w else []


def _weapon_card(name: str) -> dict[str, Any]:
    return cards.find(name, "armory") or cards.find(name, "artifacts") or {}


def hero_swing(h: Hero) -> str | None:
    """How a hero's figure strikes on the 3D board with the weapon in hand (issue #195): the card's ``swing`` ("chop",
    "slash" or "thrust", data/cards.json); None bare-handed or for a card without one (the board then slashes). A look
    only: no rule reads it."""
    weapon = h.get("weapon")
    swing = _weapon_card(weapon).get("swing") if weapon else None
    return swing if swing in SWINGS else None


def usable_weapon(hid: str, name: str) -> bool:
    """Is ``name`` a weapon card that hero ``hid`` may fight with? Such a weapon belongs in the hero's
    ``weapons``, never in their items, where nothing can pick it up for an attack (Dave, 4 Dec 2026: the
    Wizard was given the fallen Wizard's Staff and could only fight bare-handed)."""
    card = _weapon_card(name)
    return card.get("slot") == "weapon" and hid not in (card.get("notFor") or [])


def hold(h: Hero, name: str) -> None:
    """Put weapon ``name`` in the hero's hand: their Attack dice and diagonal reach follow its card."""
    card = _weapon_card(name)
    h["weapon"] = name
    h["attack"] = int(card.get("attack") or 1)
    if card.get("diagonal") or "diagonally" in card.get("text", ""):
        h["diagonal"] = True
    else:
        h.pop("diagonal", None)


def part_with(h: Hero, name: str) -> None:
    """Take one copy of weapon ``name`` out of the hero's weapons: thrown (lost) or handed to a friend
    (hqgm.rules.items.give_item). If it was the one in hand and no second copy is left, the hand falls back to
    their next weapon, or to bare hands (1 die) when none is left."""
    left = hero_weapons(h)
    left.remove(name)
    h["weapons"] = left
    if h.get("weapon") == name and name not in left:
        if left:
            hold(h, left[0])
        else:
            h["weapon"] = None
            h["attack"] = 1
            h.pop("diagonal", None)


def _take_up(state: GameState, hid: str, m: Monster, weapon: str,
             quest: Quest) -> tuple[int, bool]:
    """Ready ``weapon`` against monster ``m``: check it can reach, put it in the hero's hand, and return
    (attack dice, ranged?). A thrown weapon is gone for good once thrown.

    Dave's rulings (24 Nov 2026): a hero may switch weapons mid-quest, one weapon per attack; the crossbow
    cannot shoot at any of the 8 squares around the hero (diagonals count as adjacent), and a hero with no
    other weapon then fights with 1 die; a thrown dagger or handaxe is lost (rulebook p.13-14, cards).
    """
    h = state["heroes"][hid]
    doors = state.get("doors") or {}
    dx, dy = abs(m["x"] - h["x"]), abs(m["y"] - h["y"])
    beside = can_melee(doors, h["x"], h["y"], m["x"], m["y"])
    if weapon == FISTS:
        if not beside:
            raise Illegal("Bare-handed you must stand right next to the monster.")
        h["attack"] = 1
        h.pop("diagonal", None)
        return 1, False
    if weapon not in hero_weapons(h):
        raise Illegal(f"{The(hid, state)} does not carry a {weapon}. Weapons: {', '.join(hero_weapons(h)) or 'none'}.")
    card = _weapon_card(weapon)
    dice_n = int(card.get("attack") or 1)
    diagonal = bool(card.get("diagonal") or "diagonally" in card.get("text", ""))
    if card.get("ranged"):
        if max(dx, dy) <= 1:
            raise Illegal(f"Too close for the {weapon}: it cannot shoot at a monster next to you, diagonals "
                          "included. Use another weapon, or fight with 1 die.")
        if not can_see(state, quest,
                       (h["x"], h["y"]), (m["x"], m["y"])):
            raise Illegal(f"{The(hid, state)} cannot see {the_monster(m)}.")
        ranged = True
    elif beside or (diagonal and can_melee_diagonal(doors, h["x"], h["y"], m["x"], m["y"])):
        ranged = False
    elif card.get("thrown"):
        if not can_see(state, quest,
                       (h["x"], h["y"]), (m["x"], m["y"])):
            raise Illegal(f"{The(hid, state)} cannot see {the_monster(m)}.")
        # Thrown: gone for good. The hero's hand falls back to another weapon, or to bare hands.
        part_with(h, weapon)
        h.pop("diagonal", None)              # the throw is this attack's reach, whatever comes to hand next
        state.setdefault("lostItems", {}).setdefault(hid, []).append(weapon)
        log(state, f"{The(hid, state)} throws the {weapon}.", True)
        return dice_n, True
    else:
        raise Illegal(f"The {weapon} cannot reach {the_monster(m)} from here: move next to it"
                      + (" (or throw a dagger or handaxe, or use a crossbow)." if not card.get("thrown") else "."))
    h["weapon"] = weapon
    h["attack"] = dice_n
    if diagonal:
        h["diagonal"] = True
    else:
        h.pop("diagonal", None)
    return dice_n, ranged


def _attack_vs(weapon: str | None, m: Monster) -> int:
    """Extra Attack dice a weapon rolls against a kind of monster: cards.json ``attackVs`` {tag: dice} (the
    Spirit Blade: 4 dice instead of 3 against undead, a skeleton, zombie or mummy). 0 for any other weapon."""
    c = _weapon_card(weapon or FISTS)
    for tag, n in (c.get("attackVs") or {}).items():
        if has_tag(m["t"], tag):
            return max(0, int(n) - int(c.get("attack") or 0))
    return 0


def attack_dice(state: GameState, h: Hero, m: Monster, weapon: str) -> int:
    """How many Attack dice hero ``h`` rolls at monster ``m`` with ``weapon`` (one they carry, or FISTS): the
    weapon's dice, more against a kind it is made for, then Courage and potions, one fewer in a pit, and only 1
    when afraid. For the options (hqgm/rules/options.py: the phone holds this many dice before the throw); an
    attack counts with :func:`_dice_total` too, so the two never disagree."""
    base = 1 if weapon == FISTS else int(_weapon_card(weapon).get("attack") or 1)
    return _dice_total(state, h, base + _attack_vs(weapon, m))


def _dice_total(state: GameState, h: Hero, base: int) -> int:
    """The dice an attack rolls from its weapon's ``base`` (vs bonus included): plus Courage (bonusAttack) and
    the attackDice effects, one fewer in a pit (never below 1), and 1 die for a hero in Fear."""
    if fx_.has(h, "fear"):
        return 1                                             # Fear: only 1 Attack die
    extra = sum(e.get("n", 0) for e in fx_.get(h, "attackDice"))
    return hero_dice(state, h, base + (h.get("bonusAttack") or 0) + extra)


def _a(word: str) -> str:
    """"an orc", "a goblin": a monster tag in a sentence."""
    return ("an " if word[:1] in "aeiou" else "a ") + word.replace("_", " ")


def attack(state: GameState, hid: str, mid: str, fx: dict[str, Any], weapon: str | None = None,
           quest: Quest | None = None) -> None:
    """``hid`` (the active hero, already checked by the caller) attacks monster ``mid``.

    ``fx`` carries the new fx ``id`` and ``ts``; the caller makes them (rules stay free of clocks).
    ``weapon`` names the weapon to use (any the hero carries, or "fists"); without it the weapon in hand is
    used next to the monster, exactly as before. Crossbows shoot and daggers or handaxes can be thrown at a
    monster the hero can see.

    A hero carrying a Potion of Battle may reroll the attack dice before the monster defends (rulebook: a
    hit monster "immediately defends", so the reroll comes in between). For that hero the attack stops after
    the roll and waits in ``turn.attackRoll``; :func:`finish_attack` then rerolls or keeps it. Every other
    attack resolves at once, exactly as before.

    May the hero attack (:func:`_attack_check`), with how many dice and from how far (:func:`_attack_profile`),
    then roll and apply (issue #128: separate, so a new weapon or card changes one of them).
    """
    turn = state["turn"]
    h = state["heroes"][hid]
    again = _attack_check(state, hid, mid, weapon)
    m = state["monsters"][mid]
    base, ranged = _attack_profile(state, hid, m, weapon, quest)
    thrown = ranged and weapon is not None and bool(_weapon_card(weapon).get("thrown"))   # the 3D board throws (#195)
    bonus = h.get("bonusAttack") or 0                       # artifact-era Courage field
    extra_fx = fx_.get(h, "attackDice")                      # Courage, Potion of Strength (M6)
    extra = sum(e.get("n", 0) for e in extra_fx)
    n_dice = _dice_total(state, h, base)                     # the same count the options show (attack_dice)
    atk = dice.roll_combat(n_dice)
    if again:
        del turn["again"]
        turn["twiceUsed"] = True             # one second attack a turn
    if bonus:
        del h["bonusAttack"]
        log(state, f"{label(hid, state)} rolls {bonus} extra dice from Courage.", True)
    if extra:
        fx_.remove(h, "attackDice")
        if not fx_.has(h, "fear"):
            log(state, f"{label(hid, state)} rolls {extra} extra dice ({', '.join(e['src'] for e in extra_fx)}).", True)
    if fx_.has(h, "fear"):
        log(state, f"{label(hid, state)} is afraid and rolls only 1 die.", True)
    if "Potion of Battle" in (state.get("items") or {}).get(hid, []):
        turn["attackRoll"] = {"monster": mid, "atk": atk, "n": n_dice, "ranged": ranged, "thrown": thrown}
        state["dice"] = {"label": f"{label(hid, state)} attacks", "combat": atk, "mark": "skull"}
        log(state, f"{label(hid, state)} rolls {_count(atk, 'skull')} skull{'' if _count(atk, 'skull') == 1 else 's'} "
                   f"against {the_monster(m)}. Keep the roll, or drink the Potion of Battle to reroll?", True)
        return
    _resolve_attack(state, hid, mid, atk, fx, ranged, thrown)


def _attack_check(state: GameState, hid: str, mid: str, weapon: str | None) -> dict[str, Any] | None:
    """Refuse an attack the hero may not make now: a second action, a second attack that is not the one its
    weapon allows, while carrying the mine's gold, at no monster, or at a monster this weapon cannot harm.
    Returns ``turn.again`` when this is a weapon's second attack (Orc's Bane), else None."""
    turn = state["turn"]
    h = state["heroes"][hid]
    again = turn.get("again") if turn.get("actionDone") else None
    if turn.get("actionDone") and not again:
        raise Illegal("You have already taken your action this turn.")
    if again:
        # The second attack a weapon gives (Orc's Bane: "You may attack twice if attacking an orc"): with that
        # weapon, at a monster of that kind.
        tm = (state.get("monsters") or {}).get(mid)
        used = weapon if weapon is not None else h.get("weapon")
        if not tm or not has_tag(tm["t"], again["vs"]) or used != again["weapon"]:
            raise Illegal(f"The second attack must be with {again['weapon']}, at {_a(again['vs'])}.")
    if h.get("mineGold"):
        raise Illegal("Carrying the mine's gold, a hero may not attack. Put it down first (it vanishes).")
    m = (state.get("monsters") or {}).get(mid)
    if not m:
        raise Illegal("There is no such monster on the board.")
    blocked = fx_.immune(m, weapon=weapon if weapon is not None else (h.get("weapon") or FISTS))
    if blocked:
        raise Illegal(blocked)
    return cast("dict[str, Any] | None", again)


def _attack_profile(state: GameState, hid: str, m: Monster, weapon: str | None,
                    quest: Quest | None) -> tuple[int, bool]:
    """The hero's attack dice before bonuses, and whether the attack is ranged: the named ``weapon`` taken up
    (it may shoot or be thrown), or the one in hand next to the monster; plus the dice a weapon adds against
    this kind of monster (logged). Refuses a melee attack out of reach, or a ranged weapon in hand used up close."""
    h = state["heroes"][hid]
    doors = state.get("doors") or {}
    ranged = False
    base = h["attack"]
    if weapon is not None:
        base, ranged = _take_up(state, hid, m, weapon, quest or {})
    elif not (can_melee(doors, h["x"], h["y"], m["x"], m["y"])
              or (h.get("diagonal") and can_melee_diagonal(doors, h["x"], h["y"], m["x"], m["y"]))):
        raise Illegal("Move next to the monster first (no wall or closed door between you).")
    in_hand = h.get("weapon")
    if weapon is None and in_hand and _weapon_card(in_hand).get("ranged"):
        raise Illegal(f"The {h['weapon']} cannot shoot at a monster next to you. Pick another weapon, or fight with 1 die.")
    vs = _attack_vs(weapon if weapon is not None else in_hand, m)
    if vs:
        base += vs
        log(state, f"{label(hid, state)} rolls {vs} more die against {the_monster(m)} "
                   f"({weapon if weapon is not None else in_hand}).", True)
    return base, ranged


def finish_attack(state: GameState, hid: str, reroll: bool, fx: dict[str, Any], rev: int | None = None) -> None:
    """Finish an attack that waited for the Potion of Battle choice: reroll all the attack dice (the new roll
    stands and the potion is used up) or keep the first roll. Then the monster defends."""
    turn = state.get("turn") or {}
    pend = turn.get("attackRoll")
    if not pend:
        raise Illegal("There is no attack roll waiting.")
    atk = pend["atk"]
    if reroll:
        items = state.setdefault("items", {}).setdefault(hid, [])
        if "Potion of Battle" not in items:
            raise Illegal("No Potion of Battle to drink.")
        items.remove("Potion of Battle")
        state.setdefault("itemsUsed", {}).setdefault(hid, []).append("Potion of Battle")
        atk = dice.roll_combat(pend["n"])
        log(state, f"{The(hid, state)} drinks the Potion of Battle and rerolls the attack.", True)
        state["reveal"] = {"id": f"r{rev if rev is not None else fx_rev(fx)}", "card": "Potion of Battle",
                           "deck": "armory", "hero": hid, "caption": f"{The(hid, state)} drinks a Potion of Battle",
                           "ts": fx["ts"]}
    del turn["attackRoll"]
    if pend["monster"] not in (state.get("monsters") or {}):
        raise Illegal("The monster is gone.")
    _resolve_attack(state, hid, pend["monster"], atk, fx, bool(pend.get("ranged")), bool(pend.get("thrown")))


def _resolve_attack(state: GameState, hid: str, mid: str, atk: list[str], fx: dict[str, Any],
                    ranged: bool = False, thrown: bool = False) -> None:
    """The monster defends against ``atk``; damage, fx, dice tray, log and the action are applied. ``thrown``: a
    ranged attack that was a throw (a dagger or handaxe), which the 3D board acts out differently from a shot."""
    h = state["heroes"][hid]
    m = state["monsters"][mid]
    hits = _count(atk, "skull")
    defence: list[str] = []
    blocks = 0
    if hits > 0:
        defence = dice.roll_combat(0 if fx_.has(m, "sleep") else monster_dice(state, m, m["defend"]))   # asleep: none
        blocks = _count(defence, "black")
    dmg = 0 if m.get("statue") else max(0, hits - blocks)     # a statue takes no damage until it acts
    name = monster_name(m)
    a_ref: dict[str, Any] = {"k": "h", "id": hid, "x": h["x"], "y": h["y"]}
    if ranged:
        a_ref["ranged"] = True          # the board skips the lunge: nobody steps forward to shoot or throw
        if thrown:
            a_ref["thrown"] = True      # the 3D board throws rather than shoots (issue #195)
    elif swing := hero_swing(h):
        a_ref["swing"] = swing          # how the figure strikes on the 3D board (issue #195)
    ev = {"type": "attack", "a": a_ref, "d": mref(m),
          "atk": atk, "def": defence, "am": "skull", "dm": "black", "hits": hits, "dmg": dmg,
          "kill": dmg > 0 and m["body"] - dmg <= 0, "left": max(0, m["body"] - dmg)}
    state["fx"] = {"id": fx["id"], "ts": fx["ts"], "ev": [ev]}
    m["body"] -= dmg
    state["dice"] = {"label": f"{label(hid, state)} attacks", "combat": atk, "vs": defence, "mark": "skull", "vsMark": "black"}
    msg = f"{label(hid, state)} attacks {name}: {hits} skull{'' if hits == 1 else 's'}"
    if hits:
        msg += f", {name} blocks {blocks}"
    if dmg and m["body"] <= 0:
        msg += f". {name} is destroyed!"
        fx_.record_kill(state, mid, m, hid)
    elif dmg:
        msg += f". {name} takes {dmg} damage ({m['body']} Body left)."
    else:
        msg += ". It is stone: no damage." if m.get("statue") and hits > blocks else ". No damage."
    log(state, msg)
    if fx_.remove(h, "extraAttack"):
        # Heroic Brew: this attack does not use up the action, so the hero may attack once more.
        log(state, f"Heroic Brew: {the(hid, state)} may attack again.", True)
        return
    finish_action(state)
    turn = state["turn"]
    vs = _weapon_card(h.get("weapon") or FISTS).get("twiceVs")
    if vs and has_tag(m["t"], vs) and not turn.get("twiceUsed") and not turn.get("again"):
        # A weapon that attacks twice against one kind of monster (Orc's Bane against orcs, Dave, 11 Dec 2026):
        # the action is taken, so the hero cannot search or cast as well, but one more attack with the same
        # weapon at a monster of that kind is allowed (:func:`attack`, and the board's options).
        turn["again"] = {"vs": vs, "weapon": str(h["weapon"])}
        log(state, f"{h['weapon']}: {the(hid, state)} may attack {_a(vs)} again.", True)


def attack_now(state: GameState, mid: str, hid: str, fx: dict[str, Any], tag: str = "w") -> dict[str, Any]:
    """Monster ``mid`` attacks hero ``hid`` straight away, outside Zargon's turn: a wandering monster that
    appears next to a searcher, or a statue a trapped chest wakes (Quest 11). The roll is shown and a defense is
    queued (``pending``) when it hits. Returns {"roll", "skulls"}; the caller checks it stands next to the hero."""
    m, h = state["monsters"][mid], state["heroes"][hid]
    roll = dice.roll_combat(monster_dice(state, m, m["attack"]) + (1 if fx_.has(h, "dreadlights") else 0))
    hits = roll.count("skull")
    ev = {"type": "mattack", "a": striker(m), "d": {"k": "h", "id": hid, "x": h["x"], "y": h["y"]}, "atk": roll, "hits": hits}
    if hits:
        pid = f"{fx['id']}_{tag}"
        state["pending"] = (state.get("pending") or []) + [{"id": pid, "mid": mid, "hero": hid, "hits": hits}]
        ev["pid"] = pid
    state["fx"] = {"id": fx["id"], "ts": fx["ts"], "ev": [ev]}
    state["dice"] = {"label": f"{monster_name(m)} attacks", "combat": roll, "mark": "skull"}
    log(state, f"{monster_name(m)} attacks {the(hid, state)}: {hits} skull{'' if hits == 1 else 's'}.", True)
    return {"roll": roll, "skulls": hits}


def defend_dice(state: GameState, h: Hero) -> int:
    """The Defend dice hero ``h`` rolls now: their Defend, plus a Potion of Defense (once) or Rock Skin (until
    hurt), one fewer in a pit; none when asleep or paralyzed, or carrying the mine's gold (Quest 10). The board's
    Defend button shows this number (hqgm.rules.options ``defendDice``)."""
    extra_fx = fx_.get(h, "defendDice") + fx_.get(h, "rockSkin")
    if fx_.cannot_defend(h) or h.get("mineGold"):
        return 0
    return hero_dice(state, h, h["defend"] + sum(e.get("n", 0) for e in extra_fx))


def defend(state: GameState, pid: str | None, fx: dict[str, Any]) -> None:
    """Roll defense for pending attack ``pid`` (must be the first one; None means the first one)."""
    pending = state.get("pending") or []
    if not pending:
        raise Illegal("There is no attack to defend against.")
    p = pending[0]
    if pid is not None and pid != p["id"]:
        raise Illegal("Defend against the attacks in order: the first one is waiting.")
    hero = p["hero"]
    if p.get("ally"):
        return _ally_defends(state, p, fx)
    h = state["heroes"][hero]
    roll = dice.roll_combat(defend_dice(state, h))
    fx_.remove(h, "defendDice")
    blocks = _count(roll, "white")
    dmg = 0 if fx_.stone(h) else max(0, p["hits"] - blocks)        # a stone statue cannot be harmed (Quest 7)
    h["body"] = max(0, h["body"] - dmg)
    fx_.hero_damaged(state, hero, dmg)
    pm = (state.get("monsters") or {}).get(p.get("mid") or "")
    state["fx"] = {"id": fx["id"], "ts": fx["ts"], "ev": [{
        "type": "defend", "pid": p["id"], "a": mref(pm) if pm else None,
        "d": {"k": "h", "id": hero, "x": h["x"], "y": h["y"]}, "hits": p["hits"], "def": roll, "dm": "white",
        "dmg": dmg, "fell": h["body"] <= 0, "left": h["body"]}]}
    state["dice"] = {"label": f"{label(hero, state)} defends", "combat": roll, "mark": "white"}
    msg = f"{label(hero, state)} blocks {min(blocks, p['hits'])} of {p['hits']}"
    msg += f" and loses {dmg} Body ({h['body']} left)." if dmg else " and takes no damage."
    if h["body"] <= 0:
        fx_.fall(state, hero)
        msg += f" {label(hero, state)} has fallen!"
    log(state, msg)
    state["pending"] = [x for x in pending if x["id"] != p["id"]]
    if h["body"] <= 0:
        # Later attacks already queued against this hero are wasted: drop them so the turn finishes on its own.
        for v in [x for x in state["pending"] if x["hero"] == hero]:
            vm = (state.get("monsters") or {}).get(v.get("mid") or "")
            log(state, f"{monster_name(vm) if vm else 'A monster'}'s blow lands on a fallen foe.", True)
        state["pending"] = [x for x in state["pending"] if x["hero"] != hero]
    if not state["pending"] and state.get("phase") == "zargon" and state.get("zargonDone"):
        start_round(state)
    if state.get("phase") == "heroes" and state.get("active") and not state["heroes"][state["active"] or ""].get("alive"):
        end_turn(state)


def _ally_defends(state: GameState, p: dict[str, Any], fx: dict[str, Any]) -> None:
    """An ally (Sir Ragnar) rolls defense: his Defend dice, white shields block, as a hero would."""
    a = state["allies"][p["hero"]]
    roll = dice.roll_combat(hero_dice(state, a, a["defend"]))
    blocks = _count(roll, "white")
    dmg = max(0, p["hits"] - blocks)
    a["body"] = max(0, a["body"] - dmg)
    pm = (state.get("monsters") or {}).get(p.get("mid") or "")
    state["fx"] = {"id": fx["id"], "ts": fx["ts"], "ev": [{
        "type": "defend", "pid": p["id"], "a": mref(pm) if pm else None,
        "d": {"k": "a", "id": a["id"], "name": a["name"], "x": a["x"], "y": a["y"]}, "hits": p["hits"], "def": roll,
        "dm": "white", "dmg": dmg, "fell": a["body"] <= 0, "left": a["body"]}]}
    state["dice"] = {"label": f"{a['name']} defends", "combat": roll, "mark": "white"}
    msg = f"{a['name']} blocks {min(blocks, p['hits'])} of {p['hits']}"
    log(state, msg + (f" and loses {dmg} Body ({a['body']} left)." if dmg else " and takes no damage."))
    state["pending"] = [x for x in state["pending"] if x["id"] != p["id"]]
    if a["body"] <= 0:
        ally_fall(state, a)
        for v in [x for x in state["pending"] if x["hero"] == a["id"]]:
            vm = (state.get("monsters") or {}).get(v.get("mid") or "")
            log(state, f"{monster_name(vm) if vm else 'A monster'}'s blow lands on a fallen foe.", True)
        state["pending"] = [x for x in state["pending"] if x["hero"] != a["id"]]
    if not state["pending"] and state.get("phase") == "zargon" and state.get("zargonDone"):
        start_round(state)
