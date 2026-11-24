"""Spells: the 12 hero spells and the 16 Dread spells in data/cards.json, applied as their cards say.

Hero spells (:func:`cast_hero_spell`), cast by the Wizard (Fire, Water, Air) or the Elf (Earth), the default
split from the reference doc section 6:
* once per quest each (``spellsUsed``); the Spell Ring stores one spell for a second casting
  (``heroes.<id>.spellRing``), the Wand of Magic allows two different spells as one action;
* cast on the caster's turn as their action, with line of sight to the target (centre to centre; walls,
  closed doors and other figures block). Exceptions: the caster themself, and Genie opening a door;
* at the moment of a hero's death (``at_death``): the fallen hero may cast their own healing spell, and the
  Wizard may spend 1 Mind to cast Water of Healing on any fallen ally, even on Zargon's turn (Dave's card).

Dread spells (:func:`cast_dread_spell`), cast by a monster on Zargon's turn, once per spell per caster
(``dreadUsed``). A monster that casts may still move in zargon_turn but not attack (``castRound``).

Every cast writes a card ``reveal``, a log line and ``spellsUsed`` / ``dreadUsed``. Damage, healing and lasting
effects go through hqgm.rules.effects.

Dave's rulings (23 Nov 2026):
* Rust destroys a metal sword (Broadsword, Shortsword, Longsword) or a Helmet for good; artifacts are immune.
  Without a weapon the hero attacks with 1 die; without the helmet, defend goes down by 1.
* Escape needs the quest's ``escapeTo`` [x, y] (marked on the quest map). The caster leaves the board and goes
  back into the private quest map at that square, so it is revealed again when the heroes see it there.
  Without the field it returns ``{"needs_ruling": ...}`` (nothing is changed).
* Summon Specters returns needs_ruling until the Specter stat card is in the game data.
"""

from __future__ import annotations

from typing import Any

from .. import cards, dice
from ..board import HERO_LABELS, MONSTER_STATS, cell_key, in_bounds, monster_name, reg
from . import Illegal
from . import effects as fx_
from .geometry import edge_blocks, los
from .reveal import all_blocked, log, open_door_reveal, visible_corridor
from .turns import end_turn, finish_action

SCHOOLS = {"wizard": ["Fire", "Water", "Air"], "elf": ["Earth"]}
UNDEAD = {"skeleton", "zombie", "mummy"}
RUSTABLE_SWORDS = {"Broadsword", "Shortsword", "Longsword"}   # metal swords from the armory; artifacts are immune
DIRECTIONS = {"N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0), "NE": (1, -1), "NW": (-1, -1), "SE": (1, 1), "SW": (-1, 1)}


def _label(hid: str) -> str:
    return HERO_LABELS.get(hid, hid)


def school_of(spell: str) -> str | None:
    c = cards.find(spell, "spells")
    return c.get("school") if c else None


def _figures(state: dict[str, Any]) -> set[str]:
    out = {cell_key(h["x"], h["y"]) for h in state["heroes"].values() if h.get("alive")}
    out |= {cell_key(m["x"], m["y"]) for m in (state.get("monsters") or {}).values()}
    return out


def can_see(state: dict[str, Any], quest: dict[str, Any], a: tuple[int, int], b: tuple[int, int]) -> bool:
    """Spell line of sight: walls, closed doors, blocked squares and figures in between block it."""
    return a == b or los(state.get("doors") or {}, all_blocked(quest), a[0], a[1], b[0], b[1], _figures(state))


def _reveal(state: dict[str, Any], rev: int, now: int, card: str, deck: str, hero: str | None, caption: str) -> None:
    state["reveal"] = {"id": f"r{rev}", "card": card, "deck": deck, "hero": hero, "caption": caption, "ts": now}


def _reds_5_6(n: int) -> tuple[list[int], int]:
    roll = dice.roll_red(n)
    return roll, sum(1 for v in roll if v >= 5)


# ----- hero spells -----

def cast_hero_spell(state: dict[str, Any], quest: dict[str, Any], caster: str, spell: str, target: str | None,
                    fx: dict[str, Any], *, door: str | None = None, at_death: bool = False) -> dict[str, Any]:
    """Cast ``spell`` by hero ``caster`` on ``target`` (a hero id, a monster id, or None for Genie's door).

    ``fx`` = {"id", "ts"}; the reveal id is "r" + the number in fx["id"]. Returns what happened.
    """
    h = state["heroes"].get(caster)
    if h is None:
        raise Illegal(f"No hero {caster!r}.")
    school = school_of(spell)
    if school is None:
        raise Illegal(f"{spell!r} is not a hero spell. Hero spells: {', '.join(cards.names('spells'))}.")
    if school not in SCHOOLS.get(caster, []):
        raise Illegal(f"The {_label(caster)} does not know {school} spells.")
    used = (state.get("spellsUsed") or {}).get(caster, [])
    ring_second = False
    if spell in used:
        items = (state.get("items") or {}).get(caster, [])
        if "Spell Ring" in items and h.get("spellRing") == spell and used.count(spell) == 1:
            ring_second = True
        else:
            raise Illegal(f"The {_label(caster)} has already cast {spell} this quest.")

    # When may it be cast?
    turn = state.get("turn") or {}
    wand_second = False
    if at_death:
        t = state["heroes"].get(target or "")
        if not t or t.get("alive"):
            raise Illegal("at_death is for a hero who has just fallen: give that hero as the target.")
        if spell not in ("Heal Body", "Water of Healing"):
            raise Illegal("Only a healing spell can be cast at the moment of death.")
        if caster != target:
            if spell != "Water of Healing":
                raise Illegal("Only Water of Healing can save another hero at the moment of death.")
            if not h.get("alive") or h["mind"] < 1:
                raise Illegal(f"The {_label(caster)} needs to be standing with at least 1 Mind to do that.")
    else:
        if not h.get("alive"):
            raise Illegal(f"The {_label(caster)} has fallen.")
        if state.get("phase") != "heroes" or state.get("active") != caster:
            raise Illegal(f"Spells are cast on the caster's own turn (it is not the {_label(caster)}'s turn).")
        if state.get("pending"):
            raise Illegal("Roll defense for the attack first.")
        if turn.get("actionDone"):
            raise Illegal("You have already taken your action this turn.")
        if turn.get("attackRoll"):
            raise Illegal("Finish the attack first: keep the roll or drink the Potion of Battle.")
        if fx_.disabled(h):
            raise Illegal(f"The {_label(caster)} {fx_.disabled(h)}.")
        cast_now = turn.get("spellsCast") or []
        if cast_now:
            if "Wand of Magic" not in (state.get("items") or {}).get(caster, []) or len(cast_now) >= 2 or spell in cast_now:
                raise Illegal("One spell per turn (the Wand of Magic allows two different ones).")
            wand_second = True

    me = (h["x"], h["y"])
    caption = f"The {_label(caster)} casts {spell}"
    result: dict[str, Any] = {"spell": spell, "caster": caster}

    def hero_target() -> tuple[str, dict[str, Any]]:
        t = state["heroes"].get(target or "")
        if not t:
            raise Illegal(f"{spell} needs a hero as the target.")
        if not at_death and not t.get("alive"):
            # Rulebook: a fallen hero is saved only at the moment of death (at_death), not on a later turn.
            raise Illegal(f"The {_label(target)} has fallen. A hero can only be saved at the moment of death (at_death).")
        if not at_death and not can_see(state, quest, me, (t["x"], t["y"])):
            raise Illegal(f"The {_label(caster)} cannot see the {_label(target)}.")
        return target, t

    def monster_target() -> tuple[str, dict[str, Any]]:
        m = (state.get("monsters") or {}).get(target or "")
        if not m:
            raise Illegal(f"{spell} needs a monster on the board as the target.")
        if not can_see(state, quest, me, (m["x"], m["y"])):
            raise Illegal(f"The {_label(caster)} cannot see the {monster_name(m)}.")
        return target, m

    if spell == "Genie":
        if door:
            if not any(d["key"] == door for d in quest.get("doors", []) + quest.get("secretDoors", [])):
                raise Illegal(f"There is no door {door} in this quest.")
            if (state.get("doors") or {}).get(door) == "open":
                raise Illegal("That door is already open.")
            open_door_reveal(state, quest, door, me if h.get("alive") else None)
            caption += " and a door bursts open"
            result["door"] = door
        else:
            mid, m = monster_target()
            atk = dice.roll_combat(5)
            hits = atk.count("skull")
            defence = dice.roll_combat(0 if fx_.has(m, "sleep") else m["defend"]) if hits else []
            dmg = max(0, hits - defence.count("black"))
            left = max(0, m["body"] - dmg)
            ev = {"type": "attack", "a": {"k": "h", "id": caster, "x": h["x"], "y": h["y"]},
                  "d": {"k": "m", "id": mid, "t": m["t"], "name": m.get("name"), "x": m["x"], "y": m["y"]},
                  "atk": atk, "def": defence, "am": "skull", "dm": "black", "hits": hits, "dmg": dmg,
                  "kill": dmg > 0 and left <= 0, "left": left}
            state["fx"] = {"id": fx["id"], "ts": fx["ts"], "ev": [ev]}
            state["dice"] = {"label": "The Genie attacks", "combat": atk, "vs": defence, "mark": "skull", "vsMark": "black"}
            fx_.damage_monster(state, mid, dmg, f"The Genie strikes with 5 dice ({hits} skulls)")
            caption += f" at the {monster_name(m)}"
            result.update(target=mid, roll=atk, defence=defence, damage=dmg)
    elif spell == "Tempest":
        mid, m = monster_target()
        m["skipRound"] = state.get("round")
        log(state, f"A whirlwind envelops the {monster_name(m)}: it misses its next turn.", True)
        caption += f" on the {monster_name(m)}"
        result["target"] = mid
    elif spell in ("Swift Wind", "Pass Through Rock", "Rock Skin", "Courage", "Veil of Mist"):
        tid, t = hero_target()
        if spell == "Swift Wind":
            fx_.add(t, "moveDice", spell, mult=2)
        elif spell == "Pass Through Rock":
            fx_.add(t, "passThroughRock", spell)
        elif spell == "Rock Skin":
            fx_.add(t, "rockSkin", spell, n=1)
        elif spell == "Courage":
            fx_.add(t, "attackDice", spell, n=2, breakNoLos=True)
        else:
            fx_.add(t, "veilOfMist", spell)
        log(state, f"{spell} on the {_label(tid)}.", True)
        caption += f" on the {_label(tid)}" if tid != caster else ""
        result["target"] = tid
    elif spell in ("Heal Body", "Water of Healing"):
        tid, t = hero_target()
        if at_death and caster != tid:
            h["mind"] -= 1
            log(state, f"The {_label(caster)} spends 1 Mind to reach the fallen {_label(tid)}.", True)
        result.update(target=tid, healed=fx_.heal_hero(state, tid, 4, spell))
        caption += f" on the {_label(tid)}" if tid != caster else ""
    elif spell in ("Ball of Flame", "Fire of Wrath"):
        mid, m = monster_target()
        if spell == "Ball of Flame":
            roll, saves = _reds_5_6(2)
            dmg = max(0, 2 - saves)
        else:
            roll, saves = _reds_5_6(1)
            dmg = 0 if saves else 1
        state["dice"] = {"label": f"{monster_name(m)} resists", "red": roll}
        fx_.damage_monster(state, mid, dmg, f"{spell} (the {monster_name(m)} rolls {', '.join(map(str, roll))})")
        caption += f" at the {monster_name(m)}"
        result.update(target=mid, resist=roll, damage=dmg)
    elif spell == "Sleep":
        mid, m = monster_target()
        if m["t"] in UNDEAD:
            raise Illegal("Sleep does not work on mummies, zombies or skeletons.")
        roll, broken = fx_.mind_break_roll(m.get("mind", 0))
        if broken:
            log(state, f"The {monster_name(m)} shakes off the Sleep spell (rolls {', '.join(map(str, roll))}).", True)
        else:
            fx_.add(m, "sleep", spell)
            log(state, f"The {monster_name(m)} falls into a deep sleep (rolls {', '.join(map(str, roll)) or 'nothing'}).", True)
        caption += f" on the {monster_name(m)}"
        result.update(target=mid, resist=roll, asleep=not broken)
    else:   # a card in the spells deck this code does not know
        return {"needs_ruling": f"{spell} is not handled by the server yet. Apply it with gm_adjust."}

    state.setdefault("spellsUsed", {}).setdefault(caster, []).append(spell)
    _reveal(state, int(fx["id"].lstrip("sz") or 0), fx["ts"], spell, "spells", caster, caption)
    log(state, f"{caption}.")
    if not at_death:
        turn = state["turn"]
        turn["spellsCast"] = (turn.get("spellsCast") or []) + [spell]
        has_wand = "Wand of Magic" in (state.get("items") or {}).get(caster, [])
        if not has_wand or wand_second:
            finish_action(state)
    if ring_second:
        result["spellRing"] = True
    return result


# ----- Dread spells -----

def _free_squares_around(state: dict[str, Any], quest: dict[str, Any], x: int, y: int, n: int) -> list[tuple[int, int]]:
    """The ``n`` free squares closest to (x, y), walking out through open edges (for summoned monsters)."""
    from .movement import static_blockers
    from .geometry import step_edge_blocks
    blocked = static_blockers(quest, state) | _figures(state)
    doors = state.get("doors") or {}
    seen, frontier, out = {(x, y)}, [(x, y)], []
    while frontier and len(out) < n:
        nxt = []
        for cx, cy in frontier:
            for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                if (nx, ny) in seen or not in_bounds(nx, ny) or step_edge_blocks(doors, cx, cy, nx, ny):
                    continue
                seen.add((nx, ny))
                if cell_key(nx, ny) in blocked:
                    continue
                out.append((nx, ny))
                nxt.append((nx, ny))
        frontier = nxt
    return out[:n]


SUMMONS = {
    "Summon Undead": lambda r: (["skeleton"] * 4) if r <= 2 else (["skeleton"] * 3 + ["zombie"] * 2) if r <= 4 else (["zombie"] * 2 + ["mummy"] * 2),
    "Summon Orcs": lambda r: ["orc"] * (4 if r <= 3 else 5 if r <= 5 else 6),
}


def _summon(state: dict[str, Any], quest: dict[str, Any], m: dict[str, Any], kinds: list[str]) -> list[str]:
    squares = _free_squares_around(state, quest, m["x"], m["y"], len(kinds))
    used = set(state.get("monsters") or {}) | set(state.get("dead") or []) | {q["id"] for q in quest.get("monsters", [])}
    ids = []
    for kind, (x, y) in zip(kinds, squares):
        n = 1
        while f"sm{n}" in used:
            n += 1
        mid = f"sm{n}"
        used.add(mid)
        st = MONSTER_STATS[kind]
        state["monsters"][mid] = {"id": mid, "t": kind, "x": x, "y": y, "name": None, "body": st["body"],
                                  "maxBody": st["body"], "attack": st["attack"], "defend": st["defend"],
                                  "move": st["move"], "mind": st["mind"]}
        state.setdefault("seenM", []).append(mid)
        ids.append(mid)
    return ids


def cast_dread_spell(state: dict[str, Any], quest: dict[str, Any], caster: str, spell: str, target: str | None,
                     fx: dict[str, Any], *, direction: str | None = None, adjacent_casters: int = 0,
                     item: str | None = None, in_turn: bool = False) -> dict[str, Any]:
    """Cast a Dread spell by monster ``caster``. ``target`` is a hero id for targeted spells.

    ``item`` picks what Rust destroys ("sword" or "helmet"; by default the sword if the hero has one).
    ``in_turn`` is set by zargon_turn (move, then cast): the turn checks there are already done.
    Escape changes the quest map too: the result then holds ``questMonsters`` for the caller to store.
    """
    m = (state.get("monsters") or {}).get(caster)
    if not m:
        raise Illegal(f"No monster {caster!r} on the board casts spells here.")
    card = cards.find(spell, "dreadSpells")
    if not card:
        raise Illegal(f"{spell!r} is not a Dread spell. Dread spells: {', '.join(cards.names('dreadSpells'))}.")
    if not in_turn and (state.get("phase") != "zargon" or state.get("zargonDone")):
        raise Illegal("Dread spells are cast on Zargon's turn, before zargon_turn ends it.")
    if fx_.has(m, "sleep") or m.get("skipRound") == state.get("round"):
        raise Illegal(f"The {monster_name(m)} cannot act this turn.")
    if m.get("castRound") == state.get("round"):
        raise Illegal(f"The {monster_name(m)} already cast a spell this turn.")
    if spell in (state.get("dreadUsed") or {}).get(caster, []):
        raise Illegal(f"The {monster_name(m)} has already cast {spell} this quest.")
    if spell == "Escape" and not quest.get("escapeTo"):
        return {"needs_ruling": "Escape sends the caster to a secret place marked on the quest map, and this quest's "
                "data has no escapeTo. Decide where it goes (add \"escapeTo\": [x, y] to the quest file), or "
                "gm_adjust it (__delete__ until it returns)."}
    if spell == "Summon Specters":
        return {"needs_ruling": "There is no Specter stat card in the game data. Ask Dave for the card, then place them "
                "with place_monster."}

    me = (m["x"], m["y"])
    name = monster_name(m)
    caption = f"{name} casts {spell}"
    result: dict[str, Any] = {"spell": spell, "caster": caster}

    def hero_target() -> tuple[str, dict[str, Any]]:
        t = state["heroes"].get(target or "")
        if not t or not t.get("alive"):
            raise Illegal(f"{spell} needs a living hero as the target.")
        if card.get("lineOfSight") and not can_see(state, quest, me, (t["x"], t["y"])):
            raise Illegal(f"The {name} cannot see the {_label(target)}.")
        return target, t

    if spell in ("Fear", "Tempest", "Sleep", "Command", "Dreadlights"):
        tid, t = hero_target()
        kind = {"Fear": "fear", "Tempest": "missTurn", "Sleep": "sleep", "Command": "commanded", "Dreadlights": "dreadlights"}[spell]
        fx_.add(t, kind, spell)
        log(state, f"{spell} grips the {_label(tid)}.", True)
        if spell in ("Sleep", "Command", "Dreadlights"):     # "can be broken at once" on these cards
            result["brokenAtOnce"] = fx_.try_break(state, tid, kind)
        caption += f" on the {_label(tid)}"
        result["target"] = tid
    elif spell == "Rust":
        tid, t = hero_target()
        hero_items = state.setdefault("items", {}).setdefault(tid, [])
        has_helmet = t.get("armor") == "Helmet" or "Helmet" in hero_items
        sword = t.get("weapon") if t.get("weapon") in RUSTABLE_SWORDS else None
        choice = item or ("sword" if sword else "helmet" if has_helmet else None)
        if choice == "sword":
            if not sword:
                raise Illegal(f"The {_label(tid)} has no metal sword to rust (artifacts are immune).")
            t["weapon"] = None
            t["attack"] = 1
            state.setdefault("lostItems", {}).setdefault(tid, []).append(sword)
            log(state, f"The {_label(tid)}'s {sword} rusts away. Until they find another weapon they attack with 1 die.", True)
            result.update(target=tid, destroyed=sword)
        elif choice == "helmet":
            if not has_helmet:
                raise Illegal(f"The {_label(tid)} wears no helmet.")
            if t.get("armor") == "Helmet":
                t["armor"] = None
            else:
                hero_items.remove("Helmet")
            t["defend"] = max(0, t["defend"] - 1)
            state.setdefault("lostItems", {}).setdefault(tid, []).append("Helmet")
            log(state, f"The {_label(tid)}'s Helmet rusts away (defend {t['defend']}).", True)
            result.update(target=tid, destroyed="Helmet")
        else:
            raise Illegal(f"The {_label(tid)} has no metal sword or helmet; Rust has nothing to destroy.")
        caption += f" on the {_label(tid)}"
    elif spell == "Escape":
        x, y = quest["escapeTo"]
        # Back into the private quest map at the escape square: hidden again until the heroes see it there.
        entry = {k: m[k] for k in ("id", "t", "move", "attack", "defend", "body", "mind") if k in m}
        entry.update(x=int(x), y=int(y))
        if m.get("name"):
            entry["name"] = m["name"]
        qmons = [q for q in quest.get("monsters", []) if q["id"] != caster] + [entry]
        del state["monsters"][caster]
        state["seenM"] = [s_ for s_ in (state.get("seenM") or []) if s_ != caster]
        log(state, f"The {name} vanishes!", True)
        result.update(questMonsters=qmons, escaped=True)
    elif spell == "Ball of Flame":
        tid, t = hero_target()
        roll, saves = _reds_5_6(2)
        state["dice"] = {"label": f"{_label(tid)} resists", "red": roll}
        result.update(target=tid, resist=roll,
                      damage=fx_.damage_hero(state, tid, max(0, 2 - saves), f"Ball of Flame (rolls {', '.join(map(str, roll))})"))
        caption += f" at the {_label(tid)}"
    elif spell == "Channel Dread":
        tid, t = hero_target()
        roll = dice.roll_red(1)
        total = roll[0] + max(0, int(adjacent_casters))
        dmg = 0 if total <= 3 else 1 if total <= 5 else 2
        state["dice"] = {"label": "Channel Dread", "red": roll}
        result.update(target=tid, roll=roll, total=total,
                      damage=fx_.damage_hero(state, tid, dmg, f"Channel Dread (rolls {roll[0]}, total {total})") if dmg else 0)
        if not dmg:
            log(state, f"The {_label(tid)} resists Channel Dread (total {total}).", True)
        caption += f" on the {_label(tid)}"
    elif spell == "Creeping Grasp":
        tid, t = hero_target()
        roll = dice.roll_combat(1)
        if roll[0] == "skull":
            fx_.damage_hero(state, tid, 1, "Creeping Grasp")
            if t.get("alive"):
                fx_.add(t, "restrained", spell)
        else:
            log(state, f"The vines miss the {_label(tid)}.", True)
        result.update(target=tid, roll=roll, held=roll[0] == "skull")
        caption += f" on the {_label(tid)}"
    elif spell == "Firestorm":
        room = reg(*me)
        if not room:
            raise Illegal("Firestorm is not used in corridors.")
        hit = []
        for hid, t in state["heroes"].items():
            if t.get("alive") and reg(t["x"], t["y"]) == room:
                roll, saves = _reds_5_6(2)
                hit.append({"hero": hid, "resist": roll, "damage": fx_.damage_hero(state, hid, max(0, 3 - saves), f"Firestorm (rolls {', '.join(map(str, roll))})")})
        for mid, o in list((state.get("monsters") or {}).items()):
            if mid != caster and reg(o["x"], o["y"]) == room:
                roll, saves = _reds_5_6(2)
                hit.append({"monster": mid, "resist": roll, "damage": fx_.damage_monster(state, mid, max(0, 3 - saves), f"Firestorm (rolls {', '.join(map(str, roll))})")})
        result["victims"] = hit
    elif spell == "Cloud of Dread":
        room = reg(*me)
        area = None if room else visible_corridor(state, quest, *me)
        caught = []
        for hid, t in state["heroes"].items():
            if not t.get("alive"):
                continue
            inside = reg(t["x"], t["y"]) == room if room else (not reg(t["x"], t["y"]) and cell_key(t["x"], t["y"]) in area)
            if inside:
                fx_.add(t, "paralyzed", spell)
                caught.append({"hero": hid, "brokenAtOnce": fx_.try_break(state, hid, "paralyzed")})
        result["victims"] = caught
    elif spell in SUMMONS:
        roll = dice.roll_red(1)
        kinds = SUMMONS[spell](roll[0])
        ids = _summon(state, quest, m, kinds)
        state["dice"] = {"label": spell, "red": roll}
        log(state, f"{spell} (rolls {roll[0]}): {len(ids)} monster(s) appear around the {name}.", True)
        result.update(roll=roll, placed=ids, short=len(kinds) - len(ids))
    elif spell == "Lightning Bolt":
        if direction not in DIRECTIONS:
            raise Illegal(f"Lightning Bolt needs a direction: {', '.join(DIRECTIONS)}.")
        dx, dy = DIRECTIONS[direction]
        doors = state.get("doors") or {}
        x, y = me
        path, struck = [], []
        while True:
            nx, ny = x + dx, y + dy
            if not in_bounds(nx, ny):
                break
            if dx == 0 or dy == 0:
                blocked = edge_blocks(doors, "V", max(x, nx), y) if dx else edge_blocks(doors, "H", x, max(y, ny))
            else:
                # Through a corner: open if at least one of the two ways around is open (as line of sight).
                way_a = edge_blocks(doors, "V", max(x, nx), y) or edge_blocks(doors, "H", nx, max(y, ny))
                way_b = edge_blocks(doors, "H", x, max(y, ny)) or edge_blocks(doors, "V", max(x, nx), ny)
                blocked = way_a and way_b
            if blocked:
                break
            x, y = nx, ny
            path.append([x, y])
            for hid, t in state["heroes"].items():
                if t.get("alive") and (t["x"], t["y"]) == (x, y):
                    struck.append({"hero": hid, "damage": fx_.damage_hero(state, hid, 2, "Lightning Bolt")})
            for mid, o in list((state.get("monsters") or {}).items()):
                if (o["x"], o["y"]) == (x, y):
                    struck.append({"monster": mid, "damage": fx_.damage_monster(state, mid, 2, "Lightning Bolt")})
        result.update(path=path, victims=struck)
        caption += f" to the {direction}"
    else:
        return {"needs_ruling": f"{spell} is not handled by the server yet. Apply it with gm_adjust."}

    state.setdefault("dreadUsed", {}).setdefault(caster, []).append(spell)
    if caster in (state.get("monsters") or {}):
        state["monsters"][caster]["castRound"] = state.get("round")
    _reveal(state, int(fx["id"].lstrip("sz") or 0), fx["ts"], spell, "dreadSpells", None, caption)
    log(state, f"{caption}.", True)
    # A hero who fell during the hero phase (not possible for Dread spells today, kept for safety).
    if state.get("phase") == "heroes" and state.get("active") and not state["heroes"][state["active"]].get("alive"):
        end_turn(state)
    return result
