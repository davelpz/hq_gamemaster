"""What the players may do right now, for the board to draw (issue #7).

Before this module the board re-implemented the rules to decide what to highlight and which buttons to
enable (where the hero can move, whom they can attack and with what, which trap they can jump or disarm).
Every rule change had to be made in Python and in JavaScript. Now the server works it out and the board only
draws it. :func:`hero_options` is added to game/state on the way to the browser (hqgm.server.browser_view),
as ``options``; it is never stored.

It reads **only game/state**, never the private quest map, so it cannot tell the players anything they do not
already know: a hidden monster or blocked square is not avoided here; the server refuses the step when it is
sent and the board re-renders with it revealed, exactly as before.

Where a rule decides both what is offered and what is allowed, both sides call one refusal function (issue #76,
the #62 pattern): a step (:func:`hqgm.rules.figures.hero_step_refusal`, where a move may end), a door, a jump, a
disarm, a search. Each takes what it may know as an argument: here only game/state (``public_blocker_at``,
``_public_sight``), in the intent the full map. A few things stay guide-only, never rules: the planner does not
path through a known trap (step onto it on purpose, or jump it), through fog, or into solid rock at the end of
a Pass Through Rock move (allowed, and fatal).

Shape (``None`` parts are left out by the board)::

    {"heroes": {hid: {"spells": [{name, school, target, text, used, targets}], "items": [{name, use, target, targets}],
                      # targets: {"monsters": [ids], "heroes": [ids], "doors": [keys]}, see card_targets
                      "taken": bool,                         # equipment taken (Quest 6): no spells, no items
                      "armor": [{name, slot, counts}]}},     # armor worn, by gear slot (armor_slots)
     "turn": None | {
         "hero": hid,
         "move": None | {"ends": ["x,y", ...], "prev": {"x,y": "x,y"}},     # paths: follow prev back
         "ally": None | {"id", "ends", "prev"},                             # the escorted ally's move
         "escort": ally id | None,                                          # the ally this hero escorts
         "doors": [door keys the hero can open],
         "jumps": [{"trap": [x, y], "to": [x, y]}],
         "disarm": [{"x", "y", "kind"}],
         "near": [monster ids the hero can attack now, with any weapon carried: the keys of attacks],
         "attacks": {mid: [{"weapon": name | "fists", "how": "melee" | "shoot" | "throw" | "fists",
                            "dice": Attack dice it rolls}]},
         "canCast": bool, "searchTreasure": bool,
         "freeVines": [hero ids], "pickUp": [furniture ids],
         "giveTo": [hero ids this hero may hand an item or a weapon to]},
     "dying": [{"hero": hid, "choices": [{"label", "action", "args"}]}]}   # see death_saves

What it does not own: whether an action is legal (the intents), and how anything is drawn (web/js/board.js).
"""

from __future__ import annotations

from collections import deque
from typing import Any

from .. import cards, roster
from ..board import cell_key, in_bounds, reg
from . import effects as fx_
from . import ending, equipment
from .combat import FISTS, attack_dice, defend_dice, hero_weapons
from .figures import (
    ORTHOGONAL,
    The,
    door_refusal,
    hero_at,
    hero_step_refusal,
    known_traps,
    living_allies,
    monster_squares,
    move_end_refusal,
    on_stairs,
    public_blocker_at,
    search_refusal,
    step_refusal,
)
from .geometry import can_melee, can_melee_diagonal, los
from .items import ITEMS, WORN_SLOTS
from .places import offers as place_offers
from .reveal import explored
from .schema import GameState, Hero, Monster
from .teleport import through_door_refusal
from .traps import disarm_refusal, jump_targets

# ----- what the heroes can see of the map -----


def _trap_stops(state: GameState) -> set[str]:
    """Known traps a planned path must not cross (a found trap or an open pit). A move may still end on one
    (stepping in on purpose); to get past, jump it or disarm it."""
    return {k for k, t in known_traps(state).items()
            if t.get("kind") != "chest" and not (t.get("kind") == "block" and t.get("sprung"))}



def _bfs(state: GameState, x0: int, y0: int, left: int, passable: Any) -> tuple[dict[str, int], dict[str, str]]:
    """Breadth-first over orthogonal steps from (x0, y0), at most ``left`` steps. ``passable(x, y, nx, ny,
    d)`` says whether the step is allowed. Returns (distance per square, previous square per square)."""
    start = cell_key(x0, y0)
    dist, prev = {start: 0}, {}
    q = deque([(x0, y0)])
    while q:
        x, y = q.popleft()
        d = dist[cell_key(x, y)]
        if d >= left:
            continue
        for dx, dy in ORTHOGONAL:      # right, left, down, up: the order the board searched, so paths match
            nx, ny = x + dx, y + dy
            k = cell_key(nx, ny)
            if not in_bounds(nx, ny) or k in dist or not passable(x, y, nx, ny, d):
                continue
            dist[k], prev[k] = d + 1, cell_key(x, y)
            q.append((nx, ny))
    return dist, prev


def hero_reach(state: GameState, hid: str) -> dict[str, Any] | None:
    """Where the active hero can end a move with what is left of their roll, and the path to each square.

    Each step is one the step intent would take from what the heroes know (:func:`figures.hero_step_refusal`):
    vines hold the hero in place, Pass Through Rock ignores walls and rock, Veil of Mist passes monsters, and
    nobody steps into a pit another hero is down in. A move ends where :func:`figures.move_end_refusal` allows
    (not on another hero but on the stairway, not on an ally), and never on a monster or in solid rock.
    """
    h = state["heroes"][hid]
    turn = state.get("turn") or {}
    left = 0 if fx_.has(h, "restrained") else int(turn.get("moveLeft") or 0)
    if left <= 0:
        return None
    walls_off, veil = fx_.has(h, "passThroughRock"), fx_.has(h, "veilOfMist")
    rock = set((state.get("board") or {}).get("rock") or [])
    stops, monsters, known = _trap_stops(state), monster_squares(state), explored(state)

    def blocker(x: int, y: int) -> str | None:
        return public_blocker_at(state, x, y, through_rock=walls_off, through_monsters=veil)

    def passable(x: int, y: int, nx: int, ny: int, d: int) -> bool:
        if d > 0 and cell_key(x, y) in stops:
            return False                       # a known trap: step onto it, never through it (guide only)
        if known is not None and not walls_off and cell_key(nx, ny) not in known:
            return False                       # fog: plan only through what the heroes have explored
        return hero_step_refusal(state, hid, (x, y), (nx, ny), blocker, through_rock=walls_off) is None

    dist, prev = _bfs(state, h["x"], h["y"], left, passable)
    ends = []
    for k, d in dist.items():
        if d == 0 or k in monsters or k in rock:
            continue
        x, y = (int(v) for v in k.split(","))
        if move_end_refusal(state, hid, x, y) is None:
            ends.append(k)
    return {"ends": ends, "prev": prev}


def ally_reach(state: GameState, aid: str) -> dict[str, Any] | None:
    """Where the escorted ally can go with what is left of his roll: like a hero, but he never steps onto a
    known trap and has no spells to help him (hqgm.rules.allies checks every step)."""
    a = (state.get("allies") or {}).get(aid)
    left = int((state.get("turn") or {}).get("allyLeft") or 0)
    if not a or left <= 0:
        return None
    stops, known = _trap_stops(state), explored(state)
    allies = {cell_key(o["x"], o["y"]) for o in living_allies(state)}

    def passable(x: int, y: int, nx: int, ny: int, d: int) -> bool:
        # The step every figure shares (hqgm.rules.allies.step checks the same with the full map), then his own:
        # never onto a known trap or another ally.
        k = cell_key(nx, ny)
        if step_refusal(state, (x, y), (nx, ny), lambda bx, by: public_blocker_at(state, bx, by)) is not None:
            return False
        return k not in stops and k not in allies and not (known is not None and k not in known)

    dist, prev = _bfs(state, a["x"], a["y"], left, passable)
    ends = []
    for k, d in dist.items():
        x, y = (int(v) for v in k.split(","))
        if d > 0 and not (hero_at(state, x, y) and not on_stairs(state, x, y)):
            ends.append(k)
    return {"id": aid, "ends": ends, "prev": prev}


# ----- traps -----

def jumps(state: GameState, hid: str) -> list[dict[str, Any]]:
    """Where the hero can land by jumping a known trap next to them: every jump
    :func:`hqgm.rules.traps.jump_refusal` allows from what the heroes know."""
    return jump_targets(state, hid, lambda x, y: public_blocker_at(state, x, y))


def disarmable(state: GameState, hid: str) -> list[dict[str, Any]]:
    """Found, unsprung traps the hero could disarm now: every one :func:`hqgm.rules.traps.disarm_refusal`
    allows (the Dwarf, or a Tool Kit, as their action)."""
    return [{"x": t["x"], "y": t["y"], "kind": t.get("kind")} for t in known_traps(state).values()
            if disarm_refusal(state, hid, (t["x"], t["y"])) is None]


# ----- attacks -----

def _weapon_card(name: str) -> dict[str, Any]:
    return cards.find(name, "armory") or cards.find(name, "artifacts") or {}


def _public_sight(state: GameState, a: tuple[int, int], b: tuple[int, int]) -> bool:
    """Line of sight from what the heroes know (walls, doors, revealed blocked squares, figures). The attack
    itself checks against the full map, so a shot past a square nobody has seen yet may still be refused."""
    blocked = {cell_key(o["x"], o["y"]) for o in (state.get("blocked") or {}).values()}   # sight: no rock, no furniture
    figures = ({cell_key(h["x"], h["y"]) for h in state["heroes"].values() if h.get("alive")}
               | monster_squares(state) | {cell_key(o["x"], o["y"]) for o in living_allies(state)})
    return los(state.get("doors") or {}, blocked, a[0], a[1], b[0], b[1], figures)


def attacks(state: GameState, h: Hero, m: Monster) -> list[dict[str, Any]]:
    """Every way the hero can attack monster ``m`` now: any weapon they carry next to it (long weapons
    diagonally too), a crossbow from a distance (not the 8 squares around), a dagger or handaxe thrown at a
    monster in sight, or bare hands when nothing else reaches next to it. The weapon in hand comes first."""
    doors = state.get("doors") or {}
    dx, dy = abs(m["x"] - h["x"]), abs(m["y"] - h["y"])
    beside = can_melee(doors, h["x"], h["y"], m["x"], m["y"])
    weapons = hero_weapons(h)
    out: list[dict[str, str]] = []
    for w in weapons:
        if fx_.immune(m, weapon=w):
            continue                    # the Witch Lord ignores everything but the Spirit Blade (issue #6)
        c = _weapon_card(w)
        diagonal = bool(c.get("diagonal") or "diagonally" in c.get("text", ""))
        if c.get("ranged"):
            if max(dx, dy) > 1 and _public_sight(state, (h["x"], h["y"]), (m["x"], m["y"])):
                out.append({"weapon": w, "how": "shoot"})
        elif beside or (diagonal and can_melee_diagonal(doors, h["x"], h["y"], m["x"], m["y"])):
            out.append({"weapon": w, "how": "melee"})
        elif c.get("thrown") and _public_sight(state, (h["x"], h["y"]), (m["x"], m["y"])):
            out.append({"weapon": w, "how": "throw"})
    if beside and not any(o["how"] == "melee" for o in out) and not fx_.immune(m, weapon=FISTS):
        out.append({"weapon": FISTS, "how": "fists"})
    out.sort(key=lambda o: o["weapon"] != h.get("weapon"))
    # How many dice each way rolls (the phone holds that many before the throw: web/js/phone/attack.js).
    return [o | {"dice": attack_dice(state, h, m, o["weapon"])} for o in out]


# ----- the cards each hero holds -----

def card_targets(state: GameState, hid: str, card: dict[str, Any], kind: str | None) -> dict[str, list[str]]:
    """What the hero could use this card on now, for the board to light up (issue #180): ``kind`` is the card's target
    (hero, monster, or any: a monster or a closed door). A card that needs sight (``lineOfSight``) lists only who the
    hero can see; ``vs`` / ``notVs`` name the monster tag it works or does not work on, and ``beside`` means the
    square next to the hero (data/cards.json). As with the attacks, from what the heroes know: the full map may still
    refuse it. An immune monster is listed: that the spell does nothing is for the players to find out."""
    h = state["heroes"][hid]
    me = (h["x"], h["y"])
    out: dict[str, list[str]] = {"monsters": [], "heroes": [], "doors": []}
    if not h.get("alive") or h.get("escaped"):
        return out
    sight, vs, not_vs = card.get("lineOfSight"), card.get("vs"), card.get("notVs")

    def sees(f: Any) -> bool:
        return not sight or me == (f["x"], f["y"]) or _public_sight(state, me, (f["x"], f["y"]))

    if kind in ("monster", "any"):
        for mid, m in (state.get("monsters") or {}).items():
            wrong = (vs and not roster.has_tag(m["t"], vs)) or (not_vs and roster.has_tag(m["t"], not_vs))
            if wrong or m.get("statue") == "asleep" or not sees(m):      # a sleeping statue is stone to the heroes
                continue
            if card.get("beside") and not can_melee(state.get("doors") or {}, *me, m["x"], m["y"]):
                continue
            out["monsters"].append(mid)
    if kind == "hero":
        out["heroes"] = [o for o, t in state["heroes"].items() if t.get("alive") and not t.get("escaped") and sees(t)]
    if kind == "any":
        out["doors"] = [k for k, v in (state.get("doors") or {}).items() if v == "closed"]
    return out

def spellbook(state: GameState, hid: str) -> list[dict[str, Any]]:
    """The hero's spell cards (every school on their character card), with ``used`` once cast this quest."""
    used = (state.get("spellsUsed") or {}).get(hid, [])
    schools = roster.spell_schools(hid)
    return [{"name": c["name"], "school": c["school"], "target": c.get("target"), "text": c.get("text", ""),
             "used": c["name"] in used, "targets": card_targets(state, hid, c, c.get("target"))}
            for school in schools for c in cards.all_cards().get("spells", [])
            if c.get("school") == school and cards.in_play(c)]


def item_options(state: GameState, hid: str) -> list[dict[str, Any]]:
    """What the hero carries, in order: ``use`` when the card can be drunk or invoked (hqgm.rules.items has a
    handler and it is not a passive or worn card, or it is a quest item, game/state ``questItems``, issue #43), the kind
    of ``target`` it asks for, and ``worn`` when it is an artifact that works by being carried (a ring, a
    cloak, a talisman) and this hero may wear it: the board shows those with the equipment. ``wear`` when it is
    armor this hero may put on now (hqgm.rules.equipment.put_on; the board offers it on their own turn). Nothing can be used
    or worn while the hero's equipment is taken (Quest 6, hqgm.rules.equipment)."""
    out = []
    robbed = equipment.taken(state["heroes"][hid]) if hid in state["heroes"] else False
    robbed = robbed or bool((state["heroes"].get(hid) or {}).get("escaped"))   # gone up the stairway
    for it in (state.get("items") or {}).get(hid, []):
        handler = ITEMS.get(cards.norm(it))
        worn = cards.flag(it, "passive") or (cards.find(it) or {}).get("slot") in WORN_SLOTS
        card = cards.find(it, "artifacts") or {}
        wears = bool(cards.flag(it, "passive")) and card.get("slot") == "misc" and hid not in (card.get("notFor") or [])
        quest_thing = it in (state.get("questItems") or [])  # a quest item: usable, its effect unknown
        kind = handler.target if handler else None
        out.append({"name": it, "use": (bool(handler) or quest_thing) and not worn and not robbed, "target": kind,
                    "worn": wears and not robbed,
                    "wear": equipment.wear_refusal(state, hid, it) is None})
        if kind == "monster":
            out[-1]["targets"] = card_targets(state, hid, cards.find(it) or {}, kind)
    return out


# ----- the moment of death -----

def death_saves(state: GameState) -> list[dict[str, Any]]:
    """For each hero at the moment of death (effects.dying), the ways to save them, as ready-made actions the
    board sends when the players pick one (Dave, 3 Dec 2026: the Wizard fell and nobody was offered his own
    Water of Healing). The ways, as the rules are (hqgm.rules.spells, items): an item of their own that works at
    the moment of death (a Potion of Healing), their own healing spell not cast yet, or the Wizard's Water of
    Healing on a fallen ally (he spends 1 Mind; only that spell reaches another hero). A hero with no way is
    left out: there is nothing to ask. The board adds "Let them fall" (the ``let_fall`` action)."""
    out = []
    heroes = state["heroes"]
    for hid in fx_.dying(state):
        choices: list[dict[str, Any]] = []
        robbed = equipment.taken(heroes[hid])                 # Quest 6: no potions, no spells
        for it in [] if robbed else (state.get("items") or {}).get(hid, []):
            handler = ITEMS.get(cards.norm(it))
            if handler and handler.fallen and not handler.target:
                choices.append({"label": f"Drink the {it}", "action": "use_item", "args": {"hero": hid, "item": it}})
        for c in [] if robbed else spellbook(state, hid):
            if not c["used"] and cards.flag(c["name"], "atDeath", "spells"):
                choices.append({"label": f"Cast {c['name']} on themself", "action": "cast_spell",
                                "args": {"hero": hid, "spell": c["name"], "target": hid, "at_death": True}})
        for oid, o in heroes.items():
            if oid == hid or not o.get("alive") or o.get("mind", 0) < 1 or equipment.taken(o):
                continue
            if any(c["name"] == "Water of Healing" and not c["used"] for c in spellbook(state, oid)):
                choices.append({"label": f"{The(oid, state)} casts Water of Healing (1 Mind)",
                                "action": "cast_spell",
                                "args": {"hero": oid, "spell": "Water of Healing", "target": hid, "at_death": True}})
        if choices:
            out.append({"hero": hid, "choices": choices})
    return out


# ----- everything together -----

def turn_options(state: GameState) -> dict[str, Any] | None:
    """The active hero's options, or None when it is not a hero's turn (or a defense roll waits)."""
    hid = state.get("active")
    turn = state.get("turn")
    if state.get("phase") != "heroes" or not hid or not turn or hid not in state["heroes"] or state.get("pending"):
        return None
    h = state["heroes"][hid]
    escort = next((a["id"] for a in living_allies(state) if a.get("escort") == hid), None)
    out: dict[str, Any] = {"hero": hid, "escort": escort}
    if escort and turn.get("allyRoll") is not None:
        # The escort's own turn is over (hqgm.rules.allies): only the ally moves now.
        out["ally"] = ally_reach(state, escort)
        return out
    doors = state.get("doors") or {}
    out["move"] = hero_reach(state, hid)
    out["doors"] = [k for k in doors if door_refusal(state, hid, k) is None]
    out["jumps"] = jumps(state, hid)
    out["disarm"] = disarmable(state, hid)
    out["attacks"] = {mid: opts for mid, m in (state.get("monsters") or {}).items() if (opts := attacks(state, h, m))}
    if h.get("mineGold"):
        out["attacks"] = {}                    # Quest 10: no attacking while carrying the mine's gold
    # The second attack a weapon gives (Orc's Bane against an orc, hqgm.rules.combat): the action is taken, but
    # the board still offers that weapon against monsters of that kind. "again" tells it so.
    again = turn.get("again") if turn.get("actionDone") else None
    out["again"] = again
    if again:
        mons = state.get("monsters") or {}
        out["attacks"] = {mid: [o for o in opts if o["weapon"] == again["weapon"]]
                          for mid, opts in out["attacks"].items() if roster.has_tag(mons[mid]["t"], again["vs"])}
        out["attacks"] = {mid: opts for mid, opts in out["attacks"].items() if opts}
    # Every monster the hero can attack now (a crossbow or a thrown dagger reaches past the sword in hand), so
    # the board rings them all and picks the target when there is only one (Dave, 3 Dec 2026: the Dwarf's
    # crossbow shot did not show, because only monsters next to him were marked).
    out["near"] = list(out["attacks"])
    out["canCast"] = bool(roster.spell_schools(hid)) and not equipment.taken(h)
    # Why each search is not allowed now (None: allowed), in the words the server would refuse with, so the
    # board greys the button out and shows the reason (rulebook pp.15-16, hqgm.rules.figures.search_refusal).
    out["searchWhy"] = {k: search_refusal(state, hid, k, lambda a, b: _public_sight(state, a, b))
                        for k in ("treasure", "secret", "traps")}
    out["searchTreasure"] = out["searchWhy"]["treasure"] is None
    out["freeVines"] = [vid for vid, v in state["heroes"].items() if v.get("alive") and fx_.has(v, "restrained")
                        and (vid == hid or abs(v["x"] - h["x"]) + abs(v["y"] - h["y"]) == 1)]
    out["pickUp"] = [fid for fid, f in (state.get("furniture") or {}).items()
                     if f.get("carry") and not h.get("carrying") and can_melee(doors, h["x"], h["y"], f["x"], f["y"])]
    # A custom quest's places (hqgm.rules.places): put a carried item on one next to the hero, or take it back.
    out.update(place_offers(state, hid))
    # Quest 10: the door the hero can go through (and teleport), and the mine's gold to take or put down.
    out["throughDoor"] = through_door_refusal(state, hid)[0]
    mine = state.get("mine")
    out["takeGold"] = bool(mine and reg(h["x"], h["y"]) == mine.get("room") and not h.get("mineGold"))
    out["dropGold"] = bool(h.get("mineGold"))
    # Who this hero may hand an item or a weapon to now (hqgm.rules.items.give_item: another living hero; it does not
    # use the action). A hero who has left by the stairs is not offered: they are off the board.
    out["giveTo"] = [vid for vid, v in state["heroes"].items() if vid != hid and v.get("alive") and not v.get("escaped")]
    return out


ARMOR_SLOTS = ("helmet", "armor", "shield", "bracers")


def armor_slots(state: GameState, hid: str) -> list[dict[str, Any]]:
    """The armor the hero wears, each piece with the slot it fills on the hero window's gear tab (issue #206):
    its card's ``slot`` in data/cards.json (helmet, armor, shield, bracers; any other counts as body armor), and
    ``counts`` false for a shield that does not count with the weapon in hand (a Battle Axe or Staff, the card's
    ``notWith``). Display only: the Defend dice are hqgm.rules.campaign's."""
    h = state["heroes"][hid]
    weapon = h.get("weapon")
    held = (cards.find(weapon) or {}) if weapon else {}
    out = []
    for a in equipment.armor_pieces(h):
        card = cards.find(a, "armory") or cards.find(a, "artifacts") or {}
        slot = card.get("slot") if card.get("slot") in ARMOR_SLOTS else "armor"
        out.append({"name": a, "slot": slot,
                    "counts": not (slot == "shield" and "Shield" in (held.get("notWith") or []))})
    return out


def hero_options(state: GameState) -> dict[str, Any]:
    """Everything the board offers: each hero's cards, and the active hero's turn options."""
    return {"heroes": {hid: {"spells": spellbook(state, hid), "items": item_options(state, hid),
                             "taken": equipment.taken(state["heroes"][hid]), "armor": armor_slots(state, hid)}
                       for hid in state.get("order") or list(state.get("heroes") or {})
                       if hid in (state.get("heroes") or {})},
            "turn": turn_options(state), "dying": death_saves(state), "ending": ending.view(state),
            # The dice each waiting attack's hero will roll to Defend, by pending id (the board's Defend button).
            "defendDice": {p["id"]: defend_dice(state, state["heroes"][p["hero"]])
                           for p in state.get("pending") or []
                           if not p.get("ally") and p.get("hero") in (state.get("heroes") or {})}}
