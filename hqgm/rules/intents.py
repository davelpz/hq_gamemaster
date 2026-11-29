"""Server-side actions ("intents") the board and Claude can ask for. Pure functions, no I/O.

Since M4 every change a player makes on the board is one of these (the browser cannot write game/state):
* :func:`new_game`: the starting ``game/state`` for a quest.
* :func:`roll_move`: 2 red dice for movement.
* :func:`step`: the active hero moves one square. The board sends one step per square so reveals appear
  square by square. Each step is checked against the FULL quest map, so something the heroes cannot see
  yet (a hidden monster, a blocked square) still stops them. ``last`` marks the final square of a move.
* :func:`undo_move`: take the move back (before acting).
* :func:`open_door`: the active hero opens an adjacent door, which reveals what lies beyond.
* attack / defend: :mod:`hqgm.rules.combat`.
* :func:`request`: ask Zargon (searches, spells, questions); Claude resolves it.
* :func:`hero_end_turn`; the round logic itself is in :mod:`hqgm.rules.turns`.
* :func:`adjust_body`: the +1 / -1 Body buttons in the hero popup (a hand fix, allowed any time).

The checks mirror the buttons board.js disabled, so the server refuses what the board never offered.

Every function takes ``state`` (a deep copy of game/state, mutated in place) and ``quest`` (the private
zargon/questN map) and raises :class:`hqgm.rules.Illegal` with a message a player can read.
"""

from __future__ import annotations

from typing import Any

from .. import dice
from ..board import HERO_LABELS, HERO_ORDER, cell_key, door_cells, in_bounds, reg
from . import Illegal
from .geometry import step_edge_blocks
from .reveal import log, open_door_reveal, quest_door, reveal_from, rock_set
from . import effects
from . import traps
from . import allies
from .geometry import los
from .turns import end_turn, finish_action, fresh_turn, label

# Where the four heroes start on the 2 x 2 stairway, in turn order (same as board.js).
STAIR_OFFSETS = [(0, 0), (1, 0), (0, 1), (1, 1)]


def public_board(quest: dict[str, Any]) -> dict[str, Any]:
    """The parts of the quest map the browser needs and the players may know.

    ``rock`` (squares outside this quest) is public on purpose: the browser still computes reachable
    squares itself until M4 and must not offer them. ``parchment`` is the story text the Quest Book says
    to read aloud to all players at the start (Dave, 29 Nov 2026). Doors, furniture, monsters, blocked
    squares, letters, notes and hero stats stay private.
    """
    return {"quest": quest["id"], "name": quest["name"], "goal": quest.get("goal", ""),
            "parchment": quest.get("parchment", ""), "stairs": quest["stairs"], "rock": list(quest.get("rock", []))}


def parchment_note(quest: dict[str, Any], rev: int, now: int) -> dict[str, Any] | None:
    """The quest's parchment as a scroll (game/state.note, ``kind`` "quest"): every open board shows it as
    the quest starts. None when the quest has no parchment text."""
    if not quest.get("parchment"):
        return None
    return {"id": f"q{quest['id']}-{rev}", "kind": "quest", "title": f"Quest {quest['id']}: {quest['name']}",
            "text": quest["parchment"], "gold": 0, "hero": None, "ts": now}


def new_game(quest: dict[str, Any], prev_rev: int = 0, now: int | None = None) -> dict[str, Any]:
    """The starting state for ``quest``: heroes on the stairs, the Barbarian's turn, the stairway revealed.

    ``rev`` continues from the previous state so a board tab that is open accepts the new game. ``now``
    (server time, ms): when given, the quest's parchment is shown as a scroll (:func:`parchment_note`).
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
    note = parchment_note(quest, prev_rev + 1, now) if now is not None else None
    if note:
        state["note"] = note
    reveal_from(state, quest, sx, sy)
    log(state, f"Quest {quest['id']}: {quest['name']}. {quest.get('goal', '')}")
    log(state, "Barbarian's turn.")
    return state


def _active_hero(state: dict[str, Any], hero: str | None, own_turn: bool = True) -> tuple[str, dict[str, Any]]:
    """The hero whose turn it is. ``hero``, when given, must be that hero.

    ``own_turn``: the hero is doing something of their own (move, act). Refused once they have rolled to move
    an ally (Quest 2: the escort takes their own turn first, then moves Sir Ragnar; hqgm.rules.allies).
    """
    if state.get("phase") != "heroes" or not state.get("active") or not state.get("turn"):
        raise Illegal("It is not a hero's turn.")
    if own_turn and state["turn"].get("allyRoll") is not None:
        raise Illegal("Your own turn is over: you are moving your ally now. End the turn when he has moved.")
    active = state["active"]
    if hero and hero != active:
        raise Illegal(f"It is the {HERO_LABELS.get(active, active)}'s turn, not the {HERO_LABELS.get(hero, hero)}'s.")
    h = state["heroes"][active]
    if not h.get("alive", True):
        raise Illegal(f"The {HERO_LABELS.get(active, active)} has fallen.")
    return active, h


def hidden_blocker(state: dict[str, Any], quest: dict[str, Any], x: int, y: int,
                   through_rock: bool = False, through_monsters: bool = False) -> str | None:
    """What stops a hero from stepping onto (x, y), using the full quest map. None when the square is free.

    Heroes may pass over other heroes (the board checks that a move does not END on one). Pass Through Rock
    lets a hero cross rock, Veil of Mist lets them pass monsters (M6 effects).
    """
    key = cell_key(x, y)
    if not in_bounds(x, y):
        return "the edge of the board"
    if key in rock_set(quest) and not through_rock:
        return "solid rock"
    if any((b["x"], b["y"]) == (x, y) for b in quest.get("blocked", [])):
        return "a blocked square"
    if key in traps.rubble(state):
        return "fallen rubble"
    gone = set(state.get("furnitureGone") or [])
    for f in quest.get("furniture", []):
        if f["id"] in gone:
            continue
        if f["x"] <= x < f["x"] + f["w"] and f["y"] <= y < f["y"] + f["h"]:
            return "furniture"
    if through_monsters:
        return None
    if any((m["x"], m["y"]) == (x, y) for m in (state.get("monsters") or {}).values()):
        return "a monster"
    seen = set(state.get("seenM") or [])
    if any((m["x"], m["y"]) == (x, y) and m["id"] not in seen for m in quest.get("monsters", [])):
        return "a monster"   # not revealed yet; the step is refused and the board re-renders
    return None


def monster_in_sight(state: dict[str, Any], quest: dict[str, Any], x: int, y: int) -> bool:
    """Is any monster on the board in line of sight of (x, y)? (Courage ends the moment none is.)"""
    from .reveal import all_blocked
    figs = {cell_key(h["x"], h["y"]) for h in state["heroes"].values() if h.get("alive")}
    figs |= {cell_key(m["x"], m["y"]) for m in (state.get("monsters") or {}).values()}
    doors, blocked = state.get("doors") or {}, all_blocked(quest)
    return any(los(doors, blocked, x, y, m["x"], m["y"], figs) for m in (state.get("monsters") or {}).values())


def active_hero(state: dict[str, Any], hero: str | None = None) -> tuple[str, dict[str, Any]]:
    """Public name for the turn check, used by the combat intents too."""
    return _active_hero(state, hero)


def _no_open_defense(state: dict[str, Any]) -> None:
    # The board hides the hero buttons while a defense is waiting (a wandering monster on a hero turn),
    # and while an attack roll waits for the Potion of Battle choice.
    if state.get("pending"):
        raise Illegal("Roll defense for the attack first.")
    if (state.get("turn") or {}).get("attackRoll"):
        raise Illegal("Finish the attack first: keep the roll or drink the Potion of Battle.")


def roll_move(state: dict[str, Any], hero: str | None = None) -> list[int]:
    hid, _ = _active_hero(state, hero)
    _no_open_defense(state)
    turn = state["turn"]
    if turn.get("moveRoll"):
        raise Illegal("You already rolled to move this turn.")
    if turn.get("actionDone") and turn.get("moved"):
        raise Illegal("You have moved and acted; end your turn.")
    h = state["heroes"][hid]
    mult = max([e.get("mult", 1) for e in effects.get(h, "moveDice")] or [1])     # Swift Wind, Potion of Speed
    bonus = sum(e.get("n", 0) for e in effects.get(h, "moveBonus"))              # Potion of Dexterity
    srcs = [e["src"] for e in effects.get(h, "moveDice") + effects.get(h, "moveBonus")]
    if h.get("carrying"):
        reds = dice.roll_red(1)               # carrying a chest (Quest 4): only 1 red die, whatever else applies
    else:
        reds = dice.roll_red(int(h.get("moveDice", 2)) * mult)                  # plate mail: 1 red die (M7)
    total = sum(reds) + bonus
    effects.remove(h, "moveDice")
    effects.remove(h, "moveBonus")
    turn["moveRoll"] = turn["moveLeft"] = total
    state["dice"] = {"label": f"{label(hid)} moves", "red": reds}
    log(state, f"{label(hid)} rolls {total} for movement.")
    if srcs:
        log(state, f"({', '.join(srcs)}: {len(reds)} red dice" + (f" + {bonus}" if bonus else "") + ")", True)
    return reds


def _stairs(state: dict[str, Any], x: int, y: int) -> bool:
    st = (state.get("board") or {}).get("stairs")
    return bool(st) and st["x"] <= x < st["x"] + 2 and st["y"] <= y < st["y"] + 2


def step(state: dict[str, Any], quest: dict[str, Any], to: list[int] | tuple[int, int],
         hero: str | None = None, last: bool = False, fx: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Move the active hero one square to ``to`` and look around. Returns monsters revealed.

    Heroes may pass over other heroes but not end a move on one (except on the stairway), so the
    ``last`` step of a move is checked for that. After the last step a hero who already acted loses the
    rest of the move. A trap on the square springs (:func:`hqgm.rules.traps.on_step`), which can end the
    move or the turn; the board stops sending steps when it does.
    """
    hid, h = _active_hero(state, hero)
    _no_open_defense(state)
    turn = state["turn"]
    if (turn.get("moveLeft") or 0) <= 0:
        raise Illegal("No movement left. Roll to move first.")
    x, y = int(to[0]), int(to[1])
    if effects.has(h, "restrained"):
        raise Illegal("Held fast by the vines. Free yourself (or have a hero next to you do it) first.")
    if abs(x - h["x"]) + abs(y - h["y"]) != 1:
        raise Illegal("Heroes move one square at a time, never diagonally.")
    rock_walk = effects.has(h, "passThroughRock")
    veil = effects.has(h, "veilOfMist")
    if not rock_walk and step_edge_blocks(state.get("doors") or {}, h["x"], h["y"], x, y):
        raise Illegal("A wall or a closed door is in the way.")
    blocker = hidden_blocker(state, quest, x, y, through_rock=rock_walk, through_monsters=veil and not last)
    if blocker:
        raise Illegal(f"The way is blocked by {blocker}.")
    if last and not _stairs(state, x, y) and any(
            o != hid and oh.get("alive") and (oh["x"], oh["y"]) == (x, y) for o, oh in state["heroes"].items()):
        raise Illegal("A move cannot end on another hero.")
    if last and allies.at(state, x, y):
        raise Illegal(f"A move cannot end on {allies.at(state, x, y)['name']}.")
    if traps.in_pit(state, x, y) and any(
            o != hid and oh.get("alive") and (oh["x"], oh["y"]) == (x, y) for o, oh in state["heroes"].items()):
        raise Illegal("Another hero is down in that pit.")
    leaving_rubble = turn.get("leaveBlock")
    h["x"], h["y"] = x, y
    turn["moveLeft"] = turn["moveLeft"] - 1
    turn["moved"] = True
    found = reveal_from(state, quest, x, y)
    if effects.has(h, "attackDice") and any(e.get("breakNoLos") for e in effects.get(h, "attackDice")) \
            and not monster_in_sight(state, quest, x, y):
        h["effects"] = [e for e in effects.effects(h) if not (e.get("kind") == "attackDice" and e.get("breakNoLos"))]
        if not h["effects"]:
            del h["effects"]
        log(state, f"No monster in sight: the {label(hid)}'s Courage fades.", True)
    if last:
        for kind in effects.MOVE_ONLY:
            effects.remove(h, kind)
        if rock_walk and cell_key(x, y) in rock_set(quest):
            h["alive"] = False
            log(state, f"The {label(hid)} ends the move inside solid rock and is trapped forever!")
            end_turn(state)
            return found
        if turn.get("actionDone"):
            turn["moveLeft"] = 0
    traps.on_step(state, quest, hid, fx)
    if leaving_rubble and state.get("turn") is turn:
        traps.left_block(state, hid)          # stepping off a fallen block ends the turn
    return found


def pick_up(state: dict[str, Any], quest: dict[str, Any], furniture: str, hero: str | None = None) -> None:
    """Lift a piece the quest lets heroes carry (Quest 4's royal chests): the active hero stands next to it
    (side, front or rear, no wall between). Picking things up is not an action (rulebook p.12). A hero carries
    one at a time and rolls only 1 red die for movement while carrying it."""
    from .geometry import can_melee
    hid, h = _active_hero(state, hero)
    _no_open_defense(state)
    f = (state.get("furniture") or {}).get(furniture)
    qf = next((x for x in quest.get("furniture", []) if x["id"] == furniture), None)
    note = ((quest.get("notes") or {}).get((qf or {}).get("note") or "") or {})
    if not f or not qf or note.get("kind") != "carry":
        raise Illegal("There is nothing here the heroes can carry.")
    if h.get("carrying"):
        raise Illegal(f"The {label(hid)} already carries a {h['carrying']}: one at a time.")
    if not can_melee(state.get("doors") or {}, h["x"], h["y"], qf["x"], qf["y"]):
        raise Illegal("Stand right next to it to pick it up.")
    item = note.get("item") or "Chest"
    del state["furniture"][furniture]
    state["furnitureGone"] = (state.get("furnitureGone") or []) + [furniture]
    state.setdefault("items", {}).setdefault(hid, []).append(item)
    h["carrying"] = item
    log(state, f"The {label(hid)} picks up a {item}. Carrying it, they roll only 1 red die to move.")


def free_hero(state: dict[str, Any], target: str, hero: str | None = None) -> None:
    """Creeping Grasp: the vine-held hero, or a hero next to them, spends their action to free them."""
    hid, h = _active_hero(state, hero)
    _no_open_defense(state)
    t = state["heroes"].get(target)
    if not t or not effects.has(t, "restrained"):
        raise Illegal("That hero is not held by vines.")
    if state["turn"].get("actionDone"):
        raise Illegal("You have already taken your action this turn.")
    if target != hid and abs(t["x"] - h["x"]) + abs(t["y"] - h["y"]) != 1:
        raise Illegal("Stand next to the hero to cut them free.")
    effects.remove(t, "restrained")
    log(state, f"The {label(hid)} tears away the vines" + ("." if target == hid else f" holding the {label(target)}."))
    finish_action(state)


def undo_move(state: dict[str, Any], hero: str | None = None) -> None:
    hid, h = _active_hero(state, hero)
    turn = state["turn"]
    if turn.get("actionDone") or not turn.get("moved"):
        raise Illegal("Nothing to take back (or you have already acted).")
    if turn.get("noUndo"):
        raise Illegal("A trap was sprung or dice were rolled on this move: it cannot be taken back.")
    h["x"], h["y"] = turn["sx"], turn["sy"]
    turn["moveLeft"] = turn["moveRoll"]
    turn["moved"] = False
    log(state, f"{label(hid)} takes the move back.")


REQUEST_LABELS = {"treasure": "searches for treasure", "secret": "searches for secret doors",
                  "traps": "searches for traps", "spell": "wants to cast a spell", "other": "asks Zargon something"}
SPELLCASTERS = {"elf", "wizard"}


def request(state: dict[str, Any], kind: str, hero: str | None = None) -> None:
    """Ask Zargon for something only Claude can resolve. Everything but a question uses the action."""
    hid, h = _active_hero(state, hero)
    _no_open_defense(state)
    if kind not in REQUEST_LABELS:
        raise Illegal(f"Unknown request {kind!r}. Use one of: {', '.join(REQUEST_LABELS)}.")
    if kind != "other" and state["turn"].get("actionDone"):
        raise Illegal("You have already taken your action this turn.")
    if kind == "spell" and hid not in SPELLCASTERS:
        raise Illegal("Only the Elf and the Wizard cast spells.")
    if kind == "treasure" and not reg(h["x"], h["y"]):
        raise Illegal("Search for treasure inside a room.")
    state.setdefault("requests", []).append({"hero": hid, "kind": kind, "round": state.get("round"), "x": h["x"], "y": h["y"]})
    log(state, f"{label(hid)} {REQUEST_LABELS[kind]}. Type resolve in Claude.")
    if kind != "other":
        finish_action(state)


def hero_end_turn(state: dict[str, Any], hero: str | None = None) -> None:
    hid, _ = _active_hero(state, hero, own_turn=False)
    _no_open_defense(state)
    if traps.must_leave_block(state, hid):
        raise Illegal("The ceiling has come down on you: step off the rubble first, ahead or back.")
    if allies.must_leave_block(state):
        raise Illegal("The ceiling has come down on your ally: move him off the rubble first, ahead or back.")
    end_turn(state)


def adjust_body(state: dict[str, Any], hero: str, delta: int) -> None:
    """A hand fix from the hero popup: +1 or -1 Body, any time. 0 Body fells the hero, more revives them."""
    h = (state.get("heroes") or {}).get(hero)
    if h is None:
        raise Illegal(f"No hero {hero!r}.")
    if delta not in (-1, 1):
        raise Illegal("Adjust Body by +1 or -1.")
    nb = max(0, min(h["maxBody"], h["body"] + delta))
    if nb == h["body"]:
        raise Illegal("Body is already at its limit.")
    h["body"] = nb
    who = label(hero)
    if nb == 0 and h.get("alive"):
        h["alive"] = False
        log(state, f"{who}'s Body set to 0 by hand. {who} has fallen.")
    elif nb > 0 and not h.get("alive"):
        h["alive"] = True
        log(state, f"{who} restored to {nb} Body by hand.")
    else:
        log(state, f"{who}'s Body adjusted by hand to {nb}.")
    if state.get("phase") == "heroes" and state.get("active") == hero and not h.get("alive"):
        end_turn(state)


def open_door(state: dict[str, Any], quest: dict[str, Any], key: str, hero: str | None = None,
              check_turn: bool = True) -> list[dict[str, Any]]:
    """Open a door and reveal both sides.

    From the board (``check_turn``): the active hero must stand on one side of a door the heroes know
    about. From Claude (Genie spell, a ruling) the turn checks are skipped, and the door need not be
    revealed yet; the active hero, if any, still looks through it.
    """
    door = quest_door(quest, key)          # a found secret door opens like any other (playtest, 28 Nov 2026)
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
