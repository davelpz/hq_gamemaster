"""Monster movement: where a monster can go this turn and whom it can attack from there.

Rules (docs/reference/heroquest-gm-reference.md section 4, step 2, Dave's procedure):
* orthogonal steps only, up to the monster's Move;
* blocked by walls and closed doors (an edge with no open door), furniture, blocked squares, rock and
  living heroes; a fallen hero does not block;
* a monster may pass through another monster's square but not stop on it (rulebook p.20 forbids passing
  over heroes only; Dave's ruling, 24 Nov 2026);
* a monster attacks one orthogonally adjacent hero with no wall or closed door on the shared edge.

Monsters only move where the board shows them, but the server knows the whole map, so furniture,
blocked squares and rock come from the private quest map (a monster cannot walk through a table the
heroes have not seen yet either).

Pure functions over ``state`` (game/state) and ``quest`` (zargon/questN). Nothing is mutated here.
"""

from __future__ import annotations

from collections import deque
from typing import Any

from ..board import cell_key, door_cells, in_bounds
from .figures import ally_squares, hero_squares, living_allies, monster_squares, static_blockers
from .geometry import can_melee, step_edge_blocks
from .schema import GameState


def monster_reach(state: GameState, quest: dict[str, Any], mid: str,
                  blockers: set[str] | None = None) -> dict[str, int]:
    """Every square monster ``mid`` can end its move on, with the number of steps (0 = stay put)."""
    m = state["monsters"][mid]
    doors = state.get("doors") or {}
    heroes = hero_squares(state) | ally_squares(state)    # an ally (Sir Ragnar) blocks monsters like a hero
    others = monster_squares(state, mid)                  # other monsters: pass through, never stop on
    blocked = (blockers if blockers is not None else static_blockers(quest, state)) | heroes
    start = (m["x"], m["y"])
    dist = {cell_key(*start): 0}
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        d = dist[cell_key(x, y)]
        if d >= m["move"]:
            continue
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            k = cell_key(nx, ny)
            if not in_bounds(nx, ny) or k in dist or k in blocked:
                continue
            if step_edge_blocks(doors, x, y, nx, ny):
                continue
            dist[k] = d + 1
            queue.append((nx, ny))
    return {k: d for k, d in dist.items() if k not in others}


def attack_options(state: GameState, quest: dict[str, Any], mid: str,
                   reach: dict[str, int] | None = None) -> list[dict[str, Any]]:
    """For each living hero the monster can attack this turn: the closest square to attack from.

    Sorted by the hero's Body (weakest first, the default tactic), then by steps. Living allies (Sir Ragnar)
    are listed too, with ``"ally": true``; attack them the same way, by id.
    """
    reach = reach if reach is not None else monster_reach(state, quest, mid)
    doors = state.get("doors") or {}
    out = []
    targets = [(hid, h, False) for hid, h in state["heroes"].items()] + [(a["id"], a, True) for a in living_allies(state)]
    for hid, h, is_ally in targets:
        if not h.get("alive", True):
            continue
        best = None
        for nx, ny in ((h["x"] + 1, h["y"]), (h["x"] - 1, h["y"]), (h["x"], h["y"] + 1), (h["x"], h["y"] - 1)):
            k = cell_key(nx, ny)
            if k in reach and can_melee(doors, nx, ny, h["x"], h["y"]):
                if best is None or reach[k] < best[1] or (reach[k] == best[1] and (nx, ny) < tuple(best[0])):
                    best = ([nx, ny], reach[k])
        if best:
            out.append({"hero": hid, "from": best[0], "steps": best[1], "heroBody": h["body"]}
                       | ({"ally": True} if is_ally else {}))
    out.sort(key=lambda o: (o["heroBody"], o["steps"], o["hero"]))
    return out


def doorway_squares(state: GameState, reach: dict[str, int]) -> list[list[int]]:
    """Reachable squares right next to an open door: the choke points a monster can hold."""
    out = []
    for key, st in (state.get("doors") or {}).items():
        if st != "open":
            continue
        d, x, y = key.split(":")
        ax, ay, bx, by = door_cells(d, int(x), int(y))
        for cx, cy in ((ax, ay), (bx, by)):
            if cell_key(cx, cy) in reach and [cx, cy] not in out:
                out.append([cx, cy])
    return out

