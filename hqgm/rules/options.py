"""What the players may do right now, for the board to draw (issue #7).

Before this module the board re-implemented the rules to decide what to highlight and which buttons to
enable (where the hero can move, whom they can attack and with what, which trap they can jump or disarm).
Every rule change had to be made in Python and in JavaScript. Now the server works it out and the board only
draws it. :func:`hero_options` is added to game/state on the way to the browser (hqgm.server.browser_view),
as ``options``; it is never stored.

It reads **only game/state**, never the private quest map, so it cannot tell the players anything they do not
already know: a hidden monster or blocked square is not avoided here; the server refuses the step when it is
sent and the board re-renders with it revealed, exactly as before. The step, attack, jump and disarm intents
still check everything (hqgm.rules.intents, combat, traps); these options are a guide, not the rules.

Shape (``None`` parts are left out by the board)::

    {"heroes": {hid: {"spells": [{name, school, target, text, used}], "items": [{name, use, target}],
                      "taken": bool}},                       # equipment taken (Quest 6): no spells, no items
     "turn": None | {
         "hero": hid,
         "move": None | {"ends": ["x,y", ...], "prev": {"x,y": "x,y"}},     # paths: follow prev back
         "ally": None | {"id", "ends", "prev"},                             # the escorted ally's move
         "escort": ally id | None,                                          # the ally this hero escorts
         "doors": [door keys the hero can open],
         "jumps": [{"trap": [x, y], "to": [x, y]}],
         "disarm": [{"x", "y", "kind"}],
         "near": [monster ids the hero can attack now, with any weapon carried: the keys of attacks],
         "attacks": {mid: [{"weapon": name | "fists", "how": "melee" | "shoot" | "throw" | "fists"}]},
         "canCast": bool, "searchTreasure": bool,
         "freeVines": [hero ids], "pickUp": [furniture ids]},
     "dying": [{"hero": hid, "choices": [{"label", "action", "args"}]}]}   # see death_saves

What it does not own: whether an action is legal (the intents), and how anything is drawn (web/js/board.js).
"""

from __future__ import annotations

from collections import deque
from typing import Any

from .. import cards, roster
from ..board import cell_key, door_cells, in_bounds, parse_edge
from . import effects as fx_
from . import equipment
from .combat import FISTS, hero_weapons
from .figures import (
    ORTHOGONAL,
    ally_at,
    hero_at,
    known_traps,
    label,
    living_allies,
    monster_squares,
    on_stairs,
    rubble,
    search_refusal,
)
from .geometry import can_melee, can_melee_diagonal, los, step_edge_blocks
from .items import ITEMS, WORN_SLOTS
from .reveal import explored
from .schema import GameState, Hero, Monster

# ----- what the heroes can see of the map -----


def _public_blocked(state: GameState) -> set[str]:
    """Squares the heroes know nobody can enter: rock outside the quest, revealed blocked squares, furniture
    on the board and fallen rubble. Not monsters or heroes (each caller decides about those)."""
    out = set((state.get("board") or {}).get("rock") or [])
    out |= {cell_key(b["x"], b["y"]) for b in (state.get("blocked") or {}).values()}
    for f in (state.get("furniture") or {}).values():
        for dy in range(f.get("h", 1)):
            for dx in range(f.get("w", 1)):
                out.add(cell_key(f["x"] + dx, f["y"] + dy))
    return out | rubble(state)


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

    Vines (Creeping Grasp) hold the hero in place; Pass Through Rock ignores walls (but never ends in solid
    rock); Veil of Mist passes monsters (but never ends on one). A hero may pass over other heroes and allies
    but not stop on them, except on the stairway.
    """
    h = state["heroes"][hid]
    turn = state.get("turn") or {}
    left = 0 if fx_.has(h, "restrained") else int(turn.get("moveLeft") or 0)
    if left <= 0:
        return None
    walls_off, veil = fx_.has(h, "passThroughRock"), fx_.has(h, "veilOfMist")
    doors = state.get("doors") or {}
    rock = set((state.get("board") or {}).get("rock") or [])
    blocked = _public_blocked(state) - (rock if walls_off else set())
    stops, monsters, known = _trap_stops(state), monster_squares(state), explored(state)

    def passable(x: int, y: int, nx: int, ny: int, d: int) -> bool:
        k = cell_key(nx, ny)
        if d > 0 and cell_key(x, y) in stops:
            return False                       # a known trap: step onto it, never through it
        if not walls_off and step_edge_blocks(doors, x, y, nx, ny):
            return False
        if k in blocked or (not veil and k in monsters):
            return False
        return not (known is not None and not walls_off and k not in known)

    dist, prev = _bfs(state, h["x"], h["y"], left, passable)
    ends = []
    for k, d in dist.items():
        if d == 0:
            continue
        x, y = (int(v) for v in k.split(","))
        if (hero_at(state, x, y, except_hero=hid) or ally_at(state, x, y)) and not on_stairs(state, x, y):
            continue
        if k in monsters or k in rock:
            continue
        ends.append(k)
    return {"ends": ends, "prev": prev}


def ally_reach(state: GameState, aid: str) -> dict[str, Any] | None:
    """Where the escorted ally can go with what is left of his roll: like a hero, but he never steps onto a
    known trap and has no spells to help him (hqgm.rules.allies checks every step)."""
    a = (state.get("allies") or {}).get(aid)
    left = int((state.get("turn") or {}).get("allyLeft") or 0)
    if not a or left <= 0:
        return None
    doors = state.get("doors") or {}
    blocked = _public_blocked(state) | _trap_stops(state)
    monsters, known = monster_squares(state), explored(state)
    allies = {cell_key(o["x"], o["y"]) for o in living_allies(state)}

    def passable(x: int, y: int, nx: int, ny: int, d: int) -> bool:
        k = cell_key(nx, ny)
        if step_edge_blocks(doors, x, y, nx, ny) or k in blocked or k in monsters or k in allies:
            return False
        return not (known is not None and k not in known)

    dist, prev = _bfs(state, a["x"], a["y"], left, passable)
    ends = []
    for k, d in dist.items():
        x, y = (int(v) for v in k.split(","))
        if d > 0 and not (hero_at(state, x, y) and not on_stairs(state, x, y)):
            ends.append(k)
    return {"id": aid, "ends": ends, "prev": prev}


# ----- traps -----

def jumps(state: GameState, hid: str) -> list[dict[str, Any]]:
    """Where the hero can land by jumping a known trap next to them (2 squares of movement)."""
    h = state["heroes"][hid]
    if int((state.get("turn") or {}).get("moveLeft") or 0) < 2 or fx_.has(h, "restrained"):
        return []
    doors = state.get("doors") or {}
    blocked, monsters = _public_blocked(state), monster_squares(state)
    out = []
    for t in known_traps(state).values():
        if t.get("kind") == "chest" or (t.get("kind") == "block" and t.get("sprung")):
            continue
        if abs(t["x"] - h["x"]) + abs(t["y"] - h["y"]) != 1 or step_edge_blocks(doors, h["x"], h["y"], t["x"], t["y"]):
            continue
        # No jumping a trap another hero stands on (a hero in a sprung pit): falling short would put two heroes
        # in one pit (Dave, 8 Dec 2026). traps.jump refuses it too; the board must not offer it.
        if hero_at(state, t["x"], t["y"], except_hero=hid):
            continue
        for dx, dy in ORTHOGONAL:
            lx, ly = t["x"] + dx, t["y"] + dy
            k = cell_key(lx, ly)
            if not in_bounds(lx, ly) or (lx, ly) == (h["x"], h["y"]):
                continue
            if step_edge_blocks(doors, t["x"], t["y"], lx, ly) or k in blocked or k in monsters or hero_at(state, lx, ly):
                continue
            out.append({"trap": [t["x"], t["y"]], "to": [lx, ly]})
    return out


def disarmable(state: GameState, hid: str) -> list[dict[str, Any]]:
    """Found, unsprung traps the hero could disarm now: with the ``disarm`` ability (the Dwarf) or a Tool
    Kit, as their action."""
    h = state["heroes"][hid]
    turn = state.get("turn") or {}
    kit = "Tool Kit" in (state.get("items") or {}).get(hid, [])
    if turn.get("actionDone") or not (roster.has_ability(hid, "disarm") or kit):
        return []
    doors = state.get("doors") or {}
    monsters = monster_squares(state)
    out = []
    for t in known_traps(state).values():
        if t.get("sprung"):
            continue
        if t.get("kind") == "chest":
            ok = can_melee(doors, h["x"], h["y"], t["x"], t["y"])
        else:
            ok = (abs(t["x"] - h["x"]) + abs(t["y"] - h["y"]) == 1
                  and not step_edge_blocks(doors, h["x"], h["y"], t["x"], t["y"])
                  and cell_key(t["x"], t["y"]) not in monsters and not hero_at(state, t["x"], t["y"]))
        if ok:
            out.append({"x": t["x"], "y": t["y"], "kind": t.get("kind")})
    return out


# ----- attacks -----

def _weapon_card(name: str) -> dict[str, Any]:
    return cards.find(name, "armory") or cards.find(name, "artifacts") or {}


def _public_sight(state: GameState, a: tuple[int, int], b: tuple[int, int]) -> bool:
    """Line of sight from what the heroes know (walls, doors, revealed blocked squares, figures). The attack
    itself checks against the full map, so a shot past a square nobody has seen yet may still be refused."""
    blocked = {cell_key(o["x"], o["y"]) for o in (state.get("blocked") or {}).values()}
    figures = ({cell_key(h["x"], h["y"]) for h in state["heroes"].values() if h.get("alive")}
               | monster_squares(state) | {cell_key(o["x"], o["y"]) for o in living_allies(state)})
    return los(state.get("doors") or {}, blocked, a[0], a[1], b[0], b[1], figures)


def attacks(state: GameState, h: Hero, m: Monster) -> list[dict[str, str]]:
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
    return out


# ----- the cards each hero holds -----

def spellbook(state: GameState, hid: str) -> list[dict[str, Any]]:
    """The hero's spell cards (every school on their character card), with ``used`` once cast this quest."""
    used = (state.get("spellsUsed") or {}).get(hid, [])
    schools = roster.spell_schools(hid)
    return [{"name": c["name"], "school": c["school"], "target": c.get("target"), "text": c.get("text", ""),
             "used": c["name"] in used}
            for school in schools for c in cards.all_cards().get("spells", [])
            if c.get("school") == school and cards.in_play(c)]


def item_options(state: GameState, hid: str) -> list[dict[str, Any]]:
    """What the hero carries, in order: ``use`` when the card can be drunk or invoked (hqgm.rules.items has a
    handler and it is not a passive or worn card, or it is a quest item, game/state ``questItems``, issue #43), the kind
    of ``target`` it asks for, and ``worn`` when it is an artifact that works by being carried (a ring, a
    cloak, a talisman) and this hero may wear it: the board shows those with the equipment. Nothing can be used
    or worn while the hero's equipment is taken (Quest 6, hqgm.rules.equipment)."""
    out = []
    robbed = equipment.taken(state["heroes"][hid]) if hid in state["heroes"] else False
    for it in (state.get("items") or {}).get(hid, []):
        handler = ITEMS.get(cards.norm(it))
        worn = cards.flag(it, "passive") or (cards.find(it) or {}).get("slot") in WORN_SLOTS
        card = cards.find(it, "artifacts") or {}
        wears = bool(cards.flag(it, "passive")) and card.get("slot") == "misc" and hid not in (card.get("notFor") or [])
        quest_thing = it in (state.get("questItems") or [])  # a quest item: usable, its effect unknown
        out.append({"name": it, "use": (bool(handler) or quest_thing) and not worn and not robbed,
                    "target": handler.target if handler else None, "worn": wears and not robbed})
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
                choices.append({"label": f"The {label(oid)} casts Water of Healing (1 Mind)",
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
    out["doors"] = [k for k, st in doors.items() if st == "closed" and _beside_door(h, k)]
    out["jumps"] = jumps(state, hid)
    out["disarm"] = disarmable(state, hid)
    out["attacks"] = {mid: opts for mid, m in (state.get("monsters") or {}).items() if (opts := attacks(state, h, m))}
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
    return out


def _beside_door(h: Hero, key: str) -> bool:
    """Is the hero on one of the two squares either side of the door?"""
    d, x, y = parse_edge(key)
    ax, ay, bx, by = door_cells(d, x, y)
    return (h["x"], h["y"]) in ((ax, ay), (bx, by))


def hero_options(state: GameState) -> dict[str, Any]:
    """Everything the board offers: each hero's cards, and the active hero's turn options."""
    return {"heroes": {hid: {"spells": spellbook(state, hid), "items": item_options(state, hid),
                             "taken": equipment.taken(state["heroes"][hid])}
                       for hid in state.get("order") or list(state.get("heroes") or {})
                       if hid in (state.get("heroes") or {})},
            "turn": turn_options(state), "dying": death_saves(state)}
