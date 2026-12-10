"""Figures on the board and the squares they may use: the shared lower layer of the rules (issue #4).

Heroes, allies (Sir Ragnar) and monsters all stand on squares, block squares, step and get hurt by traps.
Before this module each rules module rebuilt "who stands where" and "what blocks this square" for itself,
which had drifted apart in small ways. Everything here is a pure read of ``state`` (game/state) and
``quest`` (the private zargon/questN map); nothing is changed.

What it owns:
* :func:`label`: a hero's display name ("Barbarian"), and :func:`mref`, the monster reference the combat
  animations use.
* Occupancy: :func:`hero_squares`, :func:`monster_squares`, :func:`ally_squares`, :func:`occupied`,
  :func:`hero_at`, :func:`ally_at`, :func:`living_allies`, :func:`on_stairs`.
* Squares nobody may enter: :func:`known_traps`, :func:`rubble`, :func:`furniture_in_place`,
  :func:`static_blockers` (the full quest map) and :func:`blocker_at` (the same, with a reason a player can
  read, plus figures).
* :func:`check_step`: the checks every one-square step shares (orthogonal, no wall or closed door, nothing
  in the way), for heroes and allies alike.
* :func:`free_neighbours`: where a figure standing on fallen rubble may step off to, from what the
  players can see.
* :func:`can_see`: line of sight between two squares (walls, closed doors, blocked squares and figures).
* :func:`free_squares_around`: the nearest free squares to a point (summoned and wandering monsters).

What it does not own: the rules that use these (moving, traps, combat, spells). It imports only the board,
geometry and reveal, so every other rules module can import it at the top without a cycle (issue #5).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..board import cell_key, in_bounds, reg
from ..roster import hero_label
from . import Illegal
from .geometry import los, step_edge_blocks
from .reveal import all_blocked, rock_set
from .schema import Ally, GameState, Monster, Trap

ORTHOGONAL = ((1, 0), (-1, 0), (0, 1), (0, -1))


# ----- names -----

def label(hid: str | None) -> str:
    """A hero's display name for log lines and messages ("Barbarian"); an unknown id comes back as is."""
    return hero_label(hid)


def mref(m: Monster) -> dict[str, Any]:
    """The reference to a monster that combat animations (game/state.fx) carry."""
    return {"k": "m", "id": m["id"], "t": m["t"], "name": m.get("name"), "x": m["x"], "y": m["y"]}


# ----- who stands where -----

def living_allies(state: GameState) -> list[Ally]:
    return [a for a in (state.get("allies") or {}).values() if a.get("alive", True)]


def ally_squares(state: GameState) -> set[str]:
    """Squares holding a living ally."""
    return {cell_key(a["x"], a["y"]) for a in living_allies(state)}


def ally_at(state: GameState, x: int, y: int) -> Ally | None:
    return next((a for a in living_allies(state) if (a["x"], a["y"]) == (x, y)), None)


def hero_squares(state: GameState, except_hero: str | None = None) -> set[str]:
    """Squares holding a living hero (a fallen hero does not block)."""
    return {cell_key(h["x"], h["y"]) for hid, h in state["heroes"].items() if h.get("alive") and hid != except_hero}


def hero_at(state: GameState, x: int, y: int, except_hero: str | None = None) -> str | None:
    """The id of a living hero on (x, y), other than ``except_hero``, or None."""
    return next((hid for hid, h in state["heroes"].items()
                 if hid != except_hero and h.get("alive") and (h["x"], h["y"]) == (x, y)), None)


def monster_squares(state: GameState, except_monster: str | None = None) -> set[str]:
    """Squares holding a monster on the board."""
    return {cell_key(m["x"], m["y"]) for mid, m in (state.get("monsters") or {}).items() if mid != except_monster}


def occupied(state: GameState) -> set[str]:
    """Squares holding any figure: living heroes, monsters and living allies. Used for line of sight, for
    stepping off rubble and for placing new monsters: an ally (Sir Ragnar) counts like a hero everywhere."""
    return hero_squares(state) | monster_squares(state) | ally_squares(state)


def on_stairs(state: GameState, x: int, y: int) -> bool:
    """Is (x, y) on the 2 x 2 stairway? Figures may share it (heroes start there together)."""
    st = (state.get("board") or {}).get("stairs")
    if not st:
        return False
    return bool(st["x"] <= x < st["x"] + 2 and st["y"] <= y < st["y"] + 2)


# ----- squares nobody may enter -----

def known_traps(state: GameState) -> dict[str, Trap]:
    """The traps the heroes know about: game/state.traps, {"x,y": {...}} (hqgm.rules.traps owns them)."""
    return state.get("traps") or {}


def rubble(state: GameState) -> set[str]:
    """Squares under a sprung falling block: blocked for heroes and monsters for the rest of the quest."""
    return {k for k, t in known_traps(state).items() if t.get("kind") == "block" and t.get("sprung")}


def furniture_in_place(quest: dict[str, Any], state: GameState | None = None) -> list[dict[str, Any]]:
    """The quest's furniture minus pieces carried off (Quest 4's chests: game/state.furnitureGone), each where
    it stands now: a piece a quest event slid aside (Quest 5's throne: game/state.furnitureMoved) is at its new
    square, so it blocks there and no longer blocks where the quest map put it."""
    gone = set((state or {}).get("furnitureGone") or [])
    moved = (state or {}).get("furnitureMoved") or {}
    return [{**f, **moved[f["id"]]} if f["id"] in moved else f
            for f in quest.get("furniture", []) if f["id"] not in gone]


def static_blockers(quest: dict[str, Any], state: GameState | None = None) -> set[str]:
    """Squares no figure may enter, from the full quest map: rock, blocked squares, rubble and furniture
    still in place (whole footprint). Figures are not included."""
    out = set(rock_set(quest))
    out |= {cell_key(b["x"], b["y"]) for b in quest.get("blocked", [])}
    if state:
        out |= rubble(state)
    for f in furniture_in_place(quest, state):
        for y in range(f["y"], f["y"] + f["h"]):
            for x in range(f["x"], f["x"] + f["w"]):
                out.add(cell_key(x, y))
    return out


def blocker_at(state: GameState, quest: dict[str, Any], x: int, y: int,
               through_rock: bool = False, through_monsters: bool = False) -> str | None:
    """What stops a hero or an ally from stepping onto (x, y), using the full quest map; None when free.

    Checked against the private map on purpose: something the heroes cannot see yet (a hidden monster, a
    blocked square) still stops them, and the board re-renders with it revealed. Heroes may pass over other
    heroes (whether a move may END on one is the caller's check). Pass Through Rock lets a hero cross rock,
    Veil of Mist lets them pass monsters (M6 effects).
    """
    key = cell_key(x, y)
    if not in_bounds(x, y):
        return "the edge of the board"
    if key in rock_set(quest) and not through_rock:
        return "solid rock"
    if any((b["x"], b["y"]) == (x, y) for b in quest.get("blocked", [])):
        return "a blocked square"
    if key in rubble(state):
        return "fallen rubble"
    for f in furniture_in_place(quest, state):
        if f["x"] <= x < f["x"] + f["w"] and f["y"] <= y < f["y"] + f["h"]:
            return "furniture"
    if through_monsters:
        return None
    if key in monster_squares(state):
        return "a monster"
    seen = set(state.get("seenM") or [])
    if any((m["x"], m["y"]) == (x, y) and m["id"] not in seen for m in quest.get("monsters", [])):
        return "a monster"   # not revealed yet; the step is refused and the board re-renders
    return None


def check_step(state: GameState, quest: dict[str, Any], frm: tuple[int, int], to: tuple[int, int], *,
               through_rock: bool = False, through_monsters: bool = False) -> None:
    """The checks every one-square step shares, for a hero or an ally. Raises :class:`Illegal`.

    Whether the move may END on the square (another hero, an ally, the stairway) differs per mover and is
    checked by the caller.
    """
    (fx, fy), (x, y) = frm, to
    if abs(x - fx) + abs(y - fy) != 1:
        raise Illegal("One square at a time, never diagonally.")
    if not through_rock and step_edge_blocks(state.get("doors") or {}, fx, fy, x, y):
        raise Illegal("A wall or a closed door is in the way.")
    blocker = blocker_at(state, quest, x, y, through_rock=through_rock, through_monsters=through_monsters)
    if blocker:
        raise Illegal(f"The way is blocked by {blocker}.")


def free_neighbours(state: GameState, x: int, y: int) -> list[tuple[int, int]]:
    """Free squares next to (x, y) that the figure standing there may step to: for leaving fallen rubble.

    Uses only what the players can see (rock, revealed blocked squares and furniture, rubble, figures), so
    the board can tell the player the same thing. Another hero, a monster or an ally on a square makes it
    unusable (a move cannot end on them); the figure on (x, y) itself does not count.
    """
    doors = state.get("doors") or {}
    blocked = rubble(state) | set((state.get("board") or {}).get("rock") or [])
    blocked |= {cell_key(b["x"], b["y"]) for b in (state.get("blocked") or {}).values()}
    blocked |= {cell_key(f["x"] + dx, f["y"] + dy) for f in (state.get("furniture") or {}).values()
                for dx in range(f.get("w", 1)) for dy in range(f.get("h", 1))}
    blocked |= occupied(state) - {cell_key(x, y)}
    return [(nx, ny) for nx, ny in ((x + dx, y + dy) for dx, dy in ORTHOGONAL)
            if in_bounds(nx, ny) and cell_key(nx, ny) not in blocked and not step_edge_blocks(doors, x, y, nx, ny)]


# ----- sight and space -----

def search_refusal(state: GameState, hid: str, kind: str,
                   sees: Callable[[tuple[int, int], tuple[int, int]], bool]) -> str | None:
    """Why the hero may not make this search now, or None when they may (rulebook p.15 and p.16):

    * treasure: only inside a room, only "if the room is uninhabited by monsters", and "each individual hero
      may only search the room once";
    * secret doors and traps: only "if there are no monsters visible to you".

    ``sees(a, b)`` is the line of sight to use: the server passes the full map (``can_see``), the board's
    options pass what the heroes know (hqgm.rules.options). Monsters on the board are the ones the heroes
    have seen, so nothing hidden is given away. Shared by the request intent (which refuses) and the options
    (which grey the button out with the same words), so the two never disagree (Dave, 9 Dec 2026: since
    searches resolve on the server nothing checked this; Claude used to, as game master)."""
    h = state["heroes"][hid]
    monsters = list((state.get("monsters") or {}).values())
    if kind == "treasure":
        room = reg(h["x"], h["y"])
        if not room:
            return "Search for treasure inside a room."
        if any(reg(m["x"], m["y"]) == room for m in monsters):
            return "A monster is in this room."
        if hid in (state.get("searched") or {}).get(room, []):
            return "You have already searched this room for treasure."
    elif kind in ("secret", "traps"):
        if any(sees((h["x"], h["y"]), (m["x"], m["y"])) for m in monsters):
            return "A monster is in sight."
    return None


def can_see(state: GameState, quest: dict[str, Any], a: tuple[int, int], b: tuple[int, int]) -> bool:
    """Line of sight from square ``a`` to square ``b`` (centre to centre): walls, closed doors, blocked
    squares and figures in between (heroes, monsters and allies; Dave, 30 Nov 2026) block it. A square
    always sees itself."""
    return a == b or los(state.get("doors") or {}, all_blocked(quest), a[0], a[1], b[0], b[1], occupied(state))


def free_squares_around(state: GameState, quest: dict[str, Any], x: int, y: int, n: int) -> list[tuple[int, int]]:
    """The ``n`` free squares closest to (x, y), walking out through open edges (summoned and wandering
    monsters). Squares with a figure on them, allies included, are skipped."""
    blocked = static_blockers(quest, state) | occupied(state)
    doors = state.get("doors") or {}
    seen, frontier = {(x, y)}, [(x, y)]
    out: list[tuple[int, int]] = []
    while frontier and len(out) < n:
        nxt = []
        for cx, cy in frontier:
            for nx, ny in ((cx + dx, cy + dy) for dx, dy in ORTHOGONAL):
                if (nx, ny) in seen or not in_bounds(nx, ny) or step_edge_blocks(doors, cx, cy, nx, ny):
                    continue
                seen.add((nx, ny))
                if cell_key(nx, ny) in blocked:
                    continue
                out.append((nx, ny))
                nxt.append((nx, ny))
        frontier = nxt
    return out[:n]
