"""Server-side actions ("intents") the board and Claude can ask for. Pure functions, no I/O.

M3 moves only the actions that need the private quest map to the server:
* :func:`new_game`: the starting ``game/state`` for a quest (was ``initialState`` in board.js).
* :func:`step`: the active hero moves one square. The board sends one step per square so reveals still
  appear square by square, as before. The step is checked against the FULL quest map, so something the
  heroes cannot see yet (a hidden monster, a blocked square) still stops them.
* :func:`open_door`: the active hero opens an adjacent door, which reveals what lies beyond.

Rolling for movement, attacks, defense, requests and turn order stay in board.js until M4.

Every function takes ``state`` (a deep copy of game/state, mutated in place) and ``quest`` (the private
zargon/questN map) and raises :class:`hqgm.rules.Illegal` with a message a player can read.
"""

from __future__ import annotations

from typing import Any

from ..board import HERO_LABELS, HERO_ORDER, cell_key, door_cells, in_bounds
from . import Illegal
from .geometry import step_edge_blocks
from .reveal import log, open_door_reveal, reveal_from, rock_set

# Where the four heroes start on the 2 x 2 stairway, in turn order (same as board.js).
STAIR_OFFSETS = [(0, 0), (1, 0), (0, 1), (1, 1)]


def public_board(quest: dict[str, Any]) -> dict[str, Any]:
    """The parts of the quest map the browser needs and the players may know.

    ``rock`` (squares outside this quest) is public on purpose: the browser still computes reachable
    squares itself until M4 and must not offer them. Doors, furniture, monsters, blocked squares,
    letters, notes and hero stats stay private.
    """
    return {"quest": quest["id"], "name": quest["name"], "goal": quest.get("goal", ""),
            "stairs": quest["stairs"], "rock": list(quest.get("rock", []))}


def fresh_turn(state: dict[str, Any], hero: str) -> None:
    h = state["heroes"][hero]
    state["turn"] = {"hero": hero, "moveRoll": None, "moveLeft": 0, "moved": False, "actionDone": False,
                     "sx": h["x"], "sy": h["y"]}


def new_game(quest: dict[str, Any], prev_rev: int = 0) -> dict[str, Any]:
    """The starting state for ``quest``: heroes on the stairs, the Barbarian's turn, the stairway revealed.

    ``rev`` continues from the previous state so a board tab that is open accepts the new game.
    """
    sx, sy = quest["stairs"]["x"], quest["stairs"]["y"]
    heroes = {}
    for hid, (ox, oy) in zip(HERO_ORDER, STAIR_OFFSETS):
        st = quest["heroStats"][hid]
        heroes[hid] = {"x": sx + ox, "y": sy + oy, "body": st["body"], "maxBody": st["body"], "mind": st["mind"],
                       "maxMind": st["mind"], "attack": st["attack"], "defend": st["defend"], "gold": 0,
                       "alive": True, "weapon": st.get("weapon")}
    state: dict[str, Any] = {
        "quest": quest["id"], "board": public_board(quest), "round": 1, "phase": "heroes", "order": list(HERO_ORDER),
        "heroes": heroes, "active": "barbarian", "monsters": {}, "furniture": {}, "blocked": {}, "doors": {},
        "rooms": {}, "seenM": [], "dead": [], "pending": [], "requests": [], "log": [], "dice": None,
        "zargonDone": False, "rev": prev_rev, "notesTaken": [],
    }
    fresh_turn(state, "barbarian")
    reveal_from(state, quest, sx, sy)
    log(state, f"Quest {quest['id']}: {quest['name']}. {quest.get('goal', '')}")
    log(state, "Barbarian's turn.")
    return state


def _active_hero(state: dict[str, Any], hero: str | None) -> tuple[str, dict[str, Any]]:
    """The hero whose turn it is. ``hero``, when given, must be that hero."""
    if state.get("phase") != "heroes" or not state.get("active") or not state.get("turn"):
        raise Illegal("It is not a hero's turn.")
    active = state["active"]
    if hero and hero != active:
        raise Illegal(f"It is the {HERO_LABELS.get(active, active)}'s turn, not the {HERO_LABELS.get(hero, hero)}'s.")
    h = state["heroes"][active]
    if not h.get("alive", True):
        raise Illegal(f"The {HERO_LABELS.get(active, active)} has fallen.")
    return active, h


def hidden_blocker(state: dict[str, Any], quest: dict[str, Any], x: int, y: int) -> str | None:
    """What stops a hero from stepping onto (x, y), using the full quest map. None when the square is free.

    Heroes may pass over other heroes (the board checks that a move does not END on one).
    """
    key = cell_key(x, y)
    if not in_bounds(x, y):
        return "the edge of the board"
    if key in rock_set(quest):
        return "solid rock"
    if any((b["x"], b["y"]) == (x, y) for b in quest.get("blocked", [])):
        return "a blocked square"
    for f in quest.get("furniture", []):
        if f["x"] <= x < f["x"] + f["w"] and f["y"] <= y < f["y"] + f["h"]:
            return "furniture"
    if any((m["x"], m["y"]) == (x, y) for m in (state.get("monsters") or {}).values()):
        return "a monster"
    seen = set(state.get("seenM") or [])
    if any((m["x"], m["y"]) == (x, y) and m["id"] not in seen for m in quest.get("monsters", [])):
        return "a monster"   # not revealed yet; the step is refused and the board re-renders
    return None


def step(state: dict[str, Any], quest: dict[str, Any], to: list[int] | tuple[int, int],
         hero: str | None = None) -> list[dict[str, Any]]:
    """Move the active hero one square to ``to`` and look around. Returns monsters revealed."""
    hid, h = _active_hero(state, hero)
    turn = state["turn"]
    if (turn.get("moveLeft") or 0) <= 0:
        raise Illegal("No movement left. Roll to move first.")
    x, y = int(to[0]), int(to[1])
    if abs(x - h["x"]) + abs(y - h["y"]) != 1:
        raise Illegal("Heroes move one square at a time, never diagonally.")
    if step_edge_blocks(state.get("doors") or {}, h["x"], h["y"], x, y):
        raise Illegal("A wall or a closed door is in the way.")
    blocker = hidden_blocker(state, quest, x, y)
    if blocker:
        raise Illegal(f"The way is blocked by {blocker}.")
    h["x"], h["y"] = x, y
    turn["moveLeft"] = turn["moveLeft"] - 1
    turn["moved"] = True
    return reveal_from(state, quest, x, y)


def open_door(state: dict[str, Any], quest: dict[str, Any], key: str, hero: str | None = None,
              check_turn: bool = True) -> list[dict[str, Any]]:
    """Open a door and reveal both sides.

    From the board (``check_turn``): the active hero must stand on one side of a door the heroes know
    about. From Claude (Genie spell, a ruling) the turn checks are skipped, and the door need not be
    revealed yet; the active hero, if any, still looks through it.
    """
    door = next((d for d in quest.get("doors", []) if d["key"] == key), None)
    if door is None:
        raise Illegal(f"There is no door {key} in this quest.")
    doors = state.setdefault("doors", {})
    if doors.get(key) == "open":
        raise Illegal("That door is already open.")
    viewer = None
    if check_turn:
        hid, h = _active_hero(state, hero)
        if key not in doors:
            raise Illegal("No known door there.")
        ax, ay, bx, by = door_cells(door["d"], door["x"], door["y"])
        if (h["x"], h["y"]) not in ((ax, ay), (bx, by)):
            raise Illegal("Stand next to the door to open it.")
        viewer = (h["x"], h["y"])
        log(state, f"{HERO_LABELS.get(hid, hid)} opens a door.")
    else:
        active = state.get("active")
        if active and state.get("heroes", {}).get(active, {}).get("alive"):
            viewer = (state["heroes"][active]["x"], state["heroes"][active]["y"])
    return open_door_reveal(state, quest, key, viewer)
