"""Server-side actions ("intents") the board and Claude can ask for. Pure functions, no I/O.

Since M4 every change a player makes on the board is one of these (the browser cannot write game/state):
* :func:`new_game`: the starting ``game/state`` for a quest.
* :func:`roll_move`: 2 red dice for movement.
* :func:`step`: the active hero moves one square. The board sends one step per square so reveals appear
  square by square. Each step is checked against the FULL quest map, so something the heroes cannot see
  yet (a hidden monster, a blocked square) still stops them. ``last`` marks the final square of a move.
* :func:`undo_move`: take the move back (before acting).
* :func:`open_door`: the active hero opens an adjacent door, which reveals what lies beyond. A locked door (a
  custom quest's ``lock``, issue #183) opens only for a hero carrying its key, or after a note unlocks it.
* attack / defend: :mod:`hqgm.rules.combat`.
* :func:`request`: ask Zargon (searches, spells, questions); Claude resolves it.
* :func:`hero_end_turn`; the round logic itself is in :mod:`hqgm.rules.turns`.
* :func:`adjust_body`: the +1 / -1 Body buttons in the hero popup (a hand fix, allowed any time).

The checks mirror the buttons board.js disabled, so the server refuses what the board never offered.

Every function takes ``state`` (a deep copy of game/state, mutated in place) and ``quest`` (the private
zargon/questN map) and raises :class:`hqgm.rules.Illegal` with a message a player can read.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .. import dice, roster
from ..board import cell_key, reg
from . import STATE_SCHEMA, Illegal, allies, ask, effects, ending, equipment, places, traps
from .figures import The, blocker_at, can_see, door_refusal, hero_step_refusal, label, on_stairs, search_refusal, the
from .geometry import can_melee
from .reveal import log, open_door_reveal, quest_door, reveal_from, rock_set
from .schema import GameState, Hero, PublicBoard, Quest, QuestMonster
from .turns import end_turn, finish_action, fresh_turn

# Where the four heroes start on the 2 x 2 stairway, in turn order (same as board.js).
STAIR_OFFSETS = [(0, 0), (1, 0), (0, 1), (1, 1)]


def public_board(quest: Quest) -> PublicBoard:
    """The parts of the quest map the browser needs and the players may know.

    ``rock`` (squares outside this quest) is public on purpose: the browser still computes reachable
    squares itself until M4 and must not offer them. ``parchment`` is the story text the Quest Book says
    to read aloud to all players at the start (Dave, 29 Nov 2026). Doors, furniture, monsters, blocked
    squares, letters, notes and hero stats stay private.
    """
    board: PublicBoard = {"quest": quest["id"], "name": quest["name"], "goal": quest.get("goal", ""),
                          "parchment": quest.get("parchment", ""), "stairs": quest["stairs"],
                          "rock": list(quest.get("rock", []))}
    if quest.get("teleport"):
        board["teleport"] = True              # Quest 10: the doors teleport (the numbered squares stay private)
    return board


def parchment_note(quest: Quest, rev: int, now: int) -> dict[str, Any] | None:
    """The quest's parchment as a scroll (game/state.note, ``kind`` "quest"): every open board shows it as
    the quest starts. None when the quest has no parchment text."""
    if not quest.get("parchment"):
        return None
    return {"id": f"q{quest['id']}-{rev}", "kind": "quest", "title": f"Quest {quest['id']}: {quest['name']}",
            "text": quest["parchment"], "gold": 0, "hero": None, "ts": now}


def new_game(quest: Quest, prev_rev: int = 0, now: int | None = None,
             party: list[str] | None = None) -> GameState:
    """The starting state for ``quest``: heroes on the stairs, the first hero's turn, the stairway revealed
    (a quest with its own ``start`` puts them there instead, and the stairway stays hidden until seen).

    ``party``: the hero ids in turn order (the campaign's, hqgm.rules.campaign.party); the default party when
    None. Stats come from the character cards (data/heroes.json); the campaign's kit goes on top
    (hqgm.rules.campaign.apply_to_state).

    ``rev`` continues from the previous state so a board tab that is open accepts the new game. ``now``
    (server time, ms): when given, the quest's parchment is shown as a scroll (:func:`parchment_note`).
    """
    order = list(roster.default_party() if party is None else party)
    if not 1 <= len(order) <= len(STAIR_OFFSETS) or len(set(order)) != len(order):
        raise Illegal(f"A party has 1 to {len(STAIR_OFFSETS)} different heroes (the stairway holds four), not {order}.")
    sx, sy = quest["stairs"]["x"], quest["stairs"]["y"]
    # Quests 6 and 9 start in a room, not on the stairway: the quest's "start" lists the squares in party order.
    starts = [tuple(p) for p in quest.get("start") or []] or [(sx + ox, sy + oy) for ox, oy in STAIR_OFFSETS]
    if len(starts) < len(order):
        raise Illegal(f"Quest {quest['id']} has start squares for {len(starts)} heroes, not {len(order)}.")
    heroes: dict[str, Hero] = {}
    for hid, (hx, hy) in zip(order, starts, strict=False):
        st = roster.hero(hid)
        heroes[hid] = {"x": int(hx), "y": int(hy), "body": st["body"], "maxBody": st["body"], "mind": st["mind"],
                       "maxMind": st["mind"], "attack": st["attack"], "defend": st["defend"], "gold": 0,
                       "alive": True, "weapon": st.get("weapon")}
    state: GameState = {
        "quest": quest["id"], "board": public_board(quest), "round": 1, "phase": "heroes", "order": order,
        "heroes": heroes, "active": order[0], "monsters": {}, "furniture": {}, "blocked": {}, "doors": {},
        "rooms": {}, "seenM": [], "dead": [], "pending": [], "requests": [], "log": [], "dice": None,
        "zargonDone": False, "rev": prev_rev, "notesTaken": [], "schemaVersion": STATE_SCHEMA,
    }
    fresh_turn(state, order[0])
    equipment.take(state, quest)              # Quest 6: the heroes start in a cell, robbed
    note = parchment_note(quest, prev_rev + 1, now) if now is not None else None
    if note:
        state["note"] = note
    if quest.get("start"):
        state["board"]["stairsHidden"] = True    # the heroes start away from it: unseen until a hero sees it
    reveal_from(state, quest, int(starts[0][0]), int(starts[0][1]))
    log(state, f"Quest {quest['id']}: {quest['name']}. {quest.get('goal', '')}")
    log(state, f"{label(order[0], state)}'s turn.")
    return state


def _active_hero(state: GameState, hero: str | None, own_turn: bool = True) -> tuple[str, Hero]:
    """The hero whose turn it is. ``hero``, when given, must be that hero.

    ``own_turn``: the hero is doing something of their own (move, act). Refused once they have rolled to move
    an ally (Quest 2: the escort takes their own turn first, then moves Sir Ragnar; hqgm.rules.allies).
    """
    if state.get("phase") != "heroes" or not state.get("active") or not state.get("turn"):
        raise Illegal("It is not a hero's turn.")
    if own_turn and state["turn"].get("allyRoll") is not None:
        raise Illegal("Your own turn is over: you are moving your ally now. End the turn when he has moved.")
    active = state["active"] or ""
    if hero and hero != active:
        raise Illegal(f"It is {the(active, state)}'s turn, not {the(hero, state)}'s.")
    h = state["heroes"][active]
    if not h.get("alive", True):
        raise Illegal(f"{The(active, state)} has fallen.")
    return active, h


def sight(state: GameState, quest: Quest) -> Callable[[tuple[int, int], tuple[int, int]], bool]:
    """Line of sight between two squares on the full private map, as the ``sees`` that
    :func:`hqgm.rules.figures.search_refusal` takes. The board's options use the public map instead
    (options._public_sight), so they never hint at what the heroes have not found."""
    return lambda a, b: can_see(state, quest, a, b)


def monster_in_sight(state: GameState, quest: Quest, x: int, y: int) -> bool:
    """Is any monster on the board in line of sight of (x, y)? (Courage ends the moment none is.)"""
    sees = sight(state, quest)
    return any(sees((x, y), (m["x"], m["y"])) for m in (state.get("monsters") or {}).values())


def active_hero(state: GameState, hero: str | None = None) -> tuple[str, Hero]:
    """Public name for the turn check, used by the combat intents too."""
    return _active_hero(state, hero)


def no_open_defense(state: GameState) -> None:
    """Refuse a hero action while a defense roll is waiting (a wandering monster on a hero turn) or an attack
    roll waits for the Potion of Battle choice. The board hides the hero buttons then too."""
    if state.get("pending"):
        raise Illegal("Roll defense for the attack first.")
    if (state.get("turn") or {}).get("attackRoll"):
        raise Illegal("Finish the attack first: keep the roll or drink the Potion of Battle.")


def roll_move(state: GameState, hero: str | None = None) -> list[int]:
    hid, _ = _active_hero(state, hero)
    no_open_defense(state)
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
    state["dice"] = {"label": f"{label(hid, state)} moves", "red": reds, "hero": hid}
    log(state, f"{label(hid, state)} rolls {total} for movement.")
    if srcs:
        log(state, f"({', '.join(srcs)}: {len(reds)} red dice" + (f" + {bonus}" if bonus else "") + ")", True)
    return reds


def step(state: GameState, quest: Quest, to: list[int] | tuple[int, int],
         hero: str | None = None, last: bool = False, fx: dict[str, Any] | None = None) -> list[QuestMonster]:
    """Move the active hero one square to ``to`` and look around. Returns monsters revealed.

    Heroes may pass over other heroes but not end a move on one (except on the stairway), so the
    ``last`` step of a move is checked for that. A hero who already acted keeps walking until the roll is spent
    or the turn ends: there is nothing left to split the move around, so stopping at a door (or anywhere) to look
    does not cost the rest of it (Dave, 12 Dec 2026). Moving first and then acting still ends the move
    (:func:`hqgm.rules.turns.finish_action`). A trap on the square springs (:func:`hqgm.rules.traps.on_step`), which can end the
    move or the turn; the board stops sending steps when it does.
    """
    hid, h = _active_hero(state, hero)
    no_open_defense(state)
    turn = state["turn"]
    if (turn.get("moveLeft") or 0) <= 0:
        raise Illegal("No movement left. Roll to move first.")
    x, y = int(to[0]), int(to[1])
    if effects.has(h, "restrained"):
        raise Illegal("Held fast by the vines. Free yourself (or have a hero next to you do it) first.")
    rock_walk = effects.has(h, "passThroughRock")
    veil = effects.has(h, "veilOfMist")
    # The same check the board's movement planner uses (hqgm.rules.options.hero_reach), here against the full map.
    why = hero_step_refusal(state, hid, (h["x"], h["y"]), (x, y),
                            lambda bx, by: blocker_at(state, quest, bx, by, rock_walk, veil and not last),
                            last=last, through_rock=rock_walk)
    if why:
        raise Illegal(why)
    leaving_rubble = turn.get("leaveBlock")
    came_from_stairs = on_stairs(state, h["x"], h["y"])
    h["x"], h["y"] = x, y
    turn["moveLeft"] = turn["moveLeft"] - 1
    turn["moved"] = True
    found = reveal_from(state, quest, x, y)
    if any(e.get("breakNoLos") for e in effects.get(h, "attackDice")) and not monster_in_sight(state, quest, x, y):
        h["effects"] = [e for e in effects.effects(h) if not (e.get("kind") == "attackDice" and e.get("breakNoLos"))]
        if not h["effects"]:
            del h["effects"]
        log(state, f"No monster in sight: {the(hid, state)}'s Courage fades.", True)
    if last:
        for kind in effects.MOVE_ONLY:
            effects.remove(h, kind)
        if rock_walk and cell_key(x, y) in rock_set(quest):
            h["alive"] = False
            log(state, f"{The(hid, state)} ends the move inside solid rock and is trapped forever!")
            end_turn(state)
            return found
    if quest.get("escape") and on_stairs(state, x, y) and not came_from_stairs:
        # An escape quest (6, 9, 10): reaching the stairway takes the hero off the board (hqgm.rules.ending).
        ending.escape(state, hid)
        end_turn(state)
        return found
    traps.on_step(state, quest, hid, fx)
    if leaving_rubble and state.get("turn") is turn:
        traps.left_block(state, hid)          # stepping off a fallen block ends the turn
    return found


def take_gold(state: GameState, hero: str | None = None) -> None:
    """Quest 10's mine (note B, played as the "mine" event when a hero enters its room): the active hero standing in
    the room takes the gold. While carrying it they may not attack or defend (hqgm.rules.combat). No action used."""
    hid, h = _active_hero(state, hero)
    mine = state.get("mine")
    if not mine or reg(h["x"], h["y"]) != mine.get("room"):
        raise Illegal("There is no gold to take here.")
    if h.get("mineGold"):
        raise Illegal(f"{The(hid, state)} already carries the gold.")
    h["mineGold"] = int(mine.get("gold") or 0)
    log(state, f"{The(hid, state)} takes {h['mineGold']:,} gold coins from the mine. Carrying them, "
               f"{the(hid, state)} may not attack or defend.")


def drop_gold(state: GameState, hero: str | None = None) -> None:
    """Put the mine's gold down: it disappears back into the mine (Quest 10, note B). No action used."""
    hid, h = _active_hero(state, hero)
    if not h.get("mineGold"):
        raise Illegal(f"{The(hid, state)} carries no gold from the mine.")
    del h["mineGold"]
    log(state, f"{The(hid, state)} puts the gold down, and it vanishes back into the mine.")


def pick_up(state: GameState, quest: Quest, furniture: str, hero: str | None = None) -> None:
    """Lift a piece the quest lets heroes carry (Quest 4's royal chests): the active hero stands next to it
    (side, front or rear, no wall between). Picking things up is not an action (rulebook p.12). A hero carries
    one at a time and rolls only 1 red die for movement while carrying it."""
    hid, h = _active_hero(state, hero)
    no_open_defense(state)
    f = (state.get("furniture") or {}).get(furniture)
    qf = next((x for x in quest.get("furniture", []) if x["id"] == furniture), None)
    note = ((quest.get("notes") or {}).get((qf or {}).get("note") or "") or {})
    if not f or not qf or note.get("kind") != "carry":
        raise Illegal("There is nothing here the heroes can carry.")
    if h.get("carrying"):
        raise Illegal(f"{The(hid, state)} already carries a {h['carrying']}: one at a time.")
    if not can_melee(state.get("doors") or {}, h["x"], h["y"], qf["x"], qf["y"]):
        raise Illegal("Stand right next to it to pick it up.")
    item = note.get("item") or "Chest"
    del state["furniture"][furniture]
    state["furnitureGone"] = (state.get("furnitureGone") or []) + [furniture]
    state.setdefault("items", {}).setdefault(hid, []).append(item)
    h["carrying"] = item
    log(state, f"{The(hid, state)} picks up a {item}. Carrying it, they roll only 1 red die to move.")


def place_item(state: GameState, furniture: str, item: str, hero: str | None = None) -> None:
    """Put an item the active hero carries on a place next to them (a custom quest's altar or pedestal,
    hqgm.rules.places). Not an action. Any item goes on any empty place; whether it is the right one is for the
    quest's notes to say (hqgm.rules.conditions)."""
    hid, h = _active_hero(state, hero)
    no_open_defense(state)
    f = places.known(state, furniture)
    if not f:
        raise Illegal("There is no place to put anything there.")
    if not places.beside(state, f, h["x"], h["y"]):
        raise Illegal(f"Stand right next to {f['place']} to put something on it.")
    if (state.get("placed") or {}).get(furniture):
        raise Illegal(f"Something already lies on {f['place']}: take it back first.")
    held = (state.get("items") or {}).get(hid, [])
    if item not in held or item == h.get("carrying"):
        raise Illegal(f"{The(hid, state)} does not carry {item}.")
    held.remove(item)
    state["placed"] = {**(state.get("placed") or {}), furniture: item}
    state["turn"]["noUndo"] = True
    log(state, f"{The(hid, state)} puts the {item} on {f['place']}.", True)


def take_item(state: GameState, furniture: str, hero: str | None = None) -> None:
    """Take back what lies on a place next to the active hero. Not an action. What a note did when it was put
    there stays done (a note plays once)."""
    hid, h = _active_hero(state, hero)
    no_open_defense(state)
    f = places.known(state, furniture)
    item = (state.get("placed") or {}).get(furniture)
    if not f or not item:
        raise Illegal("Nothing lies there to take.")
    if not places.beside(state, f, h["x"], h["y"]):
        raise Illegal(f"Stand right next to {f['place']} to take the {item}.")
    state["placed"] = {k: v for k, v in (state.get("placed") or {}).items() if k != furniture}
    state.setdefault("items", {}).setdefault(hid, []).append(item)
    state["turn"]["noUndo"] = True
    log(state, f"{The(hid, state)} takes the {item} from {f['place']}.", True)


def free_hero(state: GameState, target: str, hero: str | None = None) -> None:
    """Creeping Grasp: the vine-held hero, or a hero next to them, spends their action to free them."""
    hid, h = _active_hero(state, hero)
    no_open_defense(state)
    t = state["heroes"].get(target)
    if not t or not effects.has(t, "restrained"):
        raise Illegal("That hero is not held by vines.")
    if state["turn"].get("actionDone"):
        raise Illegal("You have already taken your action this turn.")
    if target != hid and abs(t["x"] - h["x"]) + abs(t["y"] - h["y"]) != 1:
        raise Illegal("Stand next to the hero to cut them free.")
    effects.remove(t, "restrained")
    log(state, f"{The(hid, state)} tears away the vines" + ("." if target == hid else f" holding {the(target, state)}."))
    finish_action(state)


def undo_move(state: GameState, hero: str | None = None) -> None:
    hid, h = _active_hero(state, hero)
    turn = state["turn"]
    if turn.get("actionDone") or not turn.get("moved"):
        raise Illegal("Nothing to take back (or you have already acted).")
    if turn.get("noUndo"):
        raise Illegal("A trap was sprung or dice were rolled on this move: it cannot be taken back.")
    h["x"], h["y"] = turn["sx"], turn["sy"]
    turn["moveLeft"] = turn["moveRoll"] or 0
    turn["moved"] = False
    traps.unwatch(state, hid)                 # Quest 12: a self-dropping block they stepped onto is not passed
    log(state, f"{label(hid, state)} takes the move back.")


REQUEST_LABELS = {"treasure": "searches for treasure", "secret": "searches for secret doors",
                  "traps": "searches for traps", "spell": "wants to cast a spell", "other": "asks Zargon something"}


def no_treasure_here(quest: Quest | None, x: int, y: int) -> bool:
    """Does a quest note forbid treasure searches in the room holding (x, y)? (Quest 2's and Quest 6's cells.)
    Only the room's own letters count; a note's ``noTreasure`` says so."""
    room = reg(x, y)
    if not quest or not room:
        return False
    return any(reg(int(at[0]), int(at[1])) == room and ((quest.get("notes") or {}).get(letter) or {}).get("noTreasure")
               for letter, at in (quest.get("letters") or {}).items())


def request(state: GameState, kind: str, hero: str | None = None, *, quest: Quest, text: Any = "") -> None:
    """A hero asks for a search, a spell or a question. Everything but a question uses the action. The
    request action then resolves searches on the spot (hqgm.rules.search.resolve_now); spells and questions
    stay open for Claude (hqgm.rules.ask has the questions; ``text`` is what the player asks).
    ``quest`` is the private map: line of sight for the monsters-in-sight check, and the treasure search a
    quest forbids, refused before the action is spent; nothing about the room is given away beyond what the
    Quest Book tells the players."""
    hid, h = _active_hero(state, hero)
    no_open_defense(state)
    if kind not in REQUEST_LABELS:
        raise Illegal(f"Unknown request {kind!r}. Use one of: {', '.join(REQUEST_LABELS)}.")
    if kind == "other":
        ask.put(state, hid, ask.question(text))
        return
    if state["turn"].get("actionDone"):
        raise Illegal("You have already taken your action this turn.")
    if kind == "spell" and not roster.spell_schools(hid):
        casters = [label(h, state) for h in state.get("order") or [] if roster.spell_schools(h)]
        raise Illegal(f"{The(hid, state)} casts no spells" + (f" (spellcasters: {', '.join(casters)})." if casters else "."))
    if kind in ("treasure", "secret", "traps"):
        # Monsters in the room or in sight, and a second treasure search of the same room (rulebook pp.15-16).
        if why := search_refusal(state, hid, kind, sight(state, quest)):
            raise Illegal(why)
    if kind == "treasure" and no_treasure_here(quest, h["x"], h["y"]):
        raise Illegal("Heroes cannot search for treasure in this room.")
    if kind == "treasure":
        room = reg(h["x"], h["y"])
        assert room   # search_refusal checked it
        state.setdefault("searched", {}).setdefault(room, []).append(hid)
    state.setdefault("requests", []).append({"hero": hid, "kind": kind, "round": state.get("round"), "x": h["x"], "y": h["y"]})
    # Searches resolve at once (hqgm.rules.search.resolve_now, run by the request action); only a spell
    # request or a question waits for Claude.
    log(state, f"{label(hid, state)} {REQUEST_LABELS[kind]}." + (" Type go in Claude." if kind == "spell" else ""))
    finish_action(state)


def hero_end_turn(state: GameState, hero: str | None = None) -> None:
    hid, _ = _active_hero(state, hero, own_turn=False)
    no_open_defense(state)
    if traps.must_leave_block(state, hid):
        raise Illegal("The ceiling has come down on you: step off the rubble first, ahead or back.")
    if allies.must_leave_block(state):
        raise Illegal("The ceiling has come down on your ally: move him off the rubble first, ahead or back.")
    end_turn(state)


def adjust_body(state: GameState, hero: str, delta: int) -> None:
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
    who = label(hero, state)
    if nb == 0 and h.get("alive"):
        effects.fall(state, hero)
        log(state, f"{who}'s Body set to 0 by hand. {who} has fallen.")
    elif nb > 0 and not h.get("alive"):
        h["alive"] = True
        log(state, f"{who} restored to {nb} Body by hand.")
    else:
        log(state, f"{who}'s Body adjusted by hand to {nb}.")
    if state.get("phase") == "heroes" and state.get("active") == hero and not h.get("alive"):
        end_turn(state)


def _unlock(state: GameState, door: Any, key: str, hid: str) -> None:
    """A locked door (``lock``: {"item": key name or none, "keep": bool}, issue #183) and the hero opening it from the
    board: refused without the key (a lock with no key opens only when a note's unlockDoor has run); with it, the
    door is unlocked for good and the key is used up unless ``keep``. Claude's open_door (the Genie spell, a ruling)
    does not come here: Zargon may open any door."""
    lock = door.get("lock")
    if lock is None or key in (state.get("unlocked") or []):        # {} is a lock too: one with no keyhole
        return
    item = lock.get("item")
    held = (state.get("items") or {}).get(hid, [])
    if not item:
        raise Illegal("The door is locked, and there is no keyhole. Something else must open it.")
    if item not in held:
        raise Illegal(f"The door is locked. It needs the {item}.")
    state["unlocked"] = (state.get("unlocked") or []) + [key]
    if not lock.get("keep"):
        held.remove(item)
        log(state, f"{label(hid, state)} unlocks the door with the {item}; the key stays in the lock.", True)
    else:
        log(state, f"{label(hid, state)} unlocks the door with the {item}.", True)


def open_door(state: GameState, quest: Quest, key: str, hero: str | None = None,
              check_turn: bool = True) -> list[QuestMonster]:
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
        why = door_refusal(state, hid, key)        # what the board's options offer (hqgm.rules.options)
        if why:
            raise Illegal(why)
        viewer = (h["x"], h["y"])
    if door.get("false"):
        raise Illegal("This door is false: it cannot be opened at all.")      # Quest 12's A
    if check_turn:
        _unlock(state, door, key, hid)
        log(state, f"{label(hid, state)} opens a door.")
    else:
        active = state.get("active")
        if active and state.get("heroes", {}).get(active, {}).get("alive"):
            viewer = (state["heroes"][active]["x"], state["heroes"][active]["y"])
    return open_door_reveal(state, quest, key, viewer)
