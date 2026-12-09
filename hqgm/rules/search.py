"""Resolving a hero's request: treasure, secret doors, traps, questions (reference doc section 5).

:func:`resolve_request` takes the open request (the first, or ``index``) and applies it:
* treasure: the quest note in the searcher's room wins (kind "treasure": its gold, once if ``once``, then the
  room is empty; kind "search": flavor text only). With no note, or once it is taken, a room note of kind
  "treasure" means nothing more is found; otherwise a card is drawn from the Treasure deck: gold, jewels and
  gems add gold, potions go to ``items``, Hazard! costs 1 Body and ends the searcher's turn, Wandering Monster
  puts the quest's wandering monster next to the searcher and it attacks at once (a defense is queued).
* secret doors: doors in the quest's ``secretDoors`` on the searcher's room, or in sight down their corridor,
  appear (as "closed" in ``doors``).
* traps: live traps in the quest's ``traps`` in the room or in sight become known (``game/state.traps``, see
  :mod:`hqgm.rules.traps`): the board draws them and offers Jump and Disarm. A chest trap found this way no
  longer springs on a treasure search (p.16: chest traps spring when a room is searched for treasure
  "before searching the room for traps").
* spell: answered with a pointer to cast_spell. other (a question) and ruling: cleared; ``ruling`` is logged.
Every result also shows as a parchment ``note`` on the board (deck draws flip their card instead).

Since 8 Dec 2026 the board's own searches (treasure, secret doors, traps) are resolved the moment the hero
asks (:func:`resolve_now`, called by the ``request`` action): Claude only relayed them, with no decision to
make (Dave: "is it really needed to involve Claude?"). Only a question, a spell request, or a search the
server cannot finish (:data:`AUTO_KINDS`, ``needs_ruling``) waits for Claude as an open request. Claude's
``resolve_request`` tool still resolves any open request, including searches left in old saves.

The deck draw itself is :func:`hqgm.deck.draw`; this module returns the deck patch for the caller to store.
Pure apart from dice.
"""

from __future__ import annotations

from typing import Any

from .. import cards
from .. import deck as deckmod
from ..board import cell_key, door_cells, reg
from ..roster import is_monster_type, monster_name, new_monster
from . import Illegal, events
from . import effects as fx_
from .combat import attack_now, hero_weapons
from .figures import free_squares_around, label
from .reveal import find_secret_door, log, visible_corridor
from .schema import GameState
from .traps import KIND_NAMES, found_by_search
from .turns import end_turn


def _note(state: GameState, rev: int, now: int, title: str, text: str, gold: int, hero: str) -> None:
    state["note"] = {"id": f"n{rev}", "title": title, "text": text, "gold": gold, "hero": hero, "ts": now}


def _room_note(quest: dict[str, Any], x: int, y: int) -> tuple[str, dict[str, Any]] | tuple[None, None]:
    room = reg(x, y)
    if not room:
        return None, None
    for letter, (lx, ly) in (quest.get("letters") or {}).items():
        if reg(lx, ly) == room and letter in (quest.get("notes") or {}):
            return letter, quest["notes"][letter]
    return None, None


def _in_view(state: GameState, quest: dict[str, Any], x: int, y: int) -> set[str]:
    """The searcher's room, or the corridor squares in their sight."""
    room = reg(x, y)
    if room:
        return {f"{cx},{cy}" for cy in range(19) for cx in range(26) if reg(cx, cy) == room}
    return visible_corridor(state, quest, x, y)


# Searches the server resolves by itself, the moment the hero asks.
AUTO_KINDS = frozenset({"treasure", "secret", "traps"})


def resolve_now(state: GameState, quest: dict[str, Any], deck: dict[str, Any] | None, rev: int, now: int,
                fx: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Resolve the request just added (the last one) on the spot. Returns (result, deck patch or None).

    When the server cannot finish it (the quest's wandering monster has no stat card, or no square is free
    next to the searcher) the card stays drawn and a ``ruling`` request takes its place, carrying the reason in
    ``need``: Claude sees it in get_situation (``next`` says resolve) and settles it, typically with
    place_monster, then clears it with resolve_request.
    """
    i = len(state.get("requests") or []) - 1
    result, patch = resolve_request(state, quest, deck, i, None, rev, now, fx)
    if result.get("needs_ruling"):
        r = {"hero": result["hero"], "kind": "ruling", "round": state.get("round"), "need": result["needs_ruling"]}
        h = state["heroes"][result["hero"]]
        r.update(x=h["x"], y=h["y"])
        if result.get("card"):
            r["card"] = result["card"]
        state.setdefault("requests", []).append(r)
        log(state, f"Zargon must rule on the {label(result['hero'])}'s search. Type go in Claude.")
    return result, patch


def resolve_request(state: GameState, quest: dict[str, Any], deck: dict[str, Any] | None,
                    index: int | None, ruling: str | None, rev: int, now: int,
                    fx: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Apply one open request. Returns (result for Claude, patch for zargon/deck or None)."""
    reqs = state.get("requests") or []
    if not reqs:
        raise Illegal("There is no open request.")
    i = 0 if index is None else int(index)
    if not 0 <= i < len(reqs):
        raise Illegal(f"Request index {i} is out of range (there are {len(reqs)}).")
    req = reqs[i]
    # Off the list before anything happens: a card that ends the turn (Hazard!) must find no open request, or
    # turns.end_turn hands an empty board to Claude instead of passing Zargon's turn (Quest 5, 9 Dec 2026).
    state["requests"] = [r for j, r in enumerate(reqs) if j != i]
    hid, kind = req["hero"], req["kind"]
    h = state["heroes"][hid]
    who = label(hid)
    result: dict[str, Any] = {"hero": hid, "kind": kind}
    deck_patch = None

    if kind == "spell":
        raise Illegal("Spell requests are cast with cast_spell (players can also use the board's spell picker).")
    if kind in ("other", "ruling"):
        if ruling:
            log(state, ruling, True)
        result["answered"] = bool(ruling)
    elif kind == "treasure":
        letter, note = _room_note(quest, req["x"], req["y"])
        taken = letter in (state.get("notesTaken") or [])
        waiting = [mid for mid in ((note or {}).get("requires") or {}).get("killed", []) if mid not in (state.get("dead") or [])]
        if note and note.get("noTreasure"):
            # Quest 2's cell, Quest 6's cell: the quest says nothing can be found here.
            text = ruling or note.get("noTreasureText") or "There is no treasure to find here."
            _note(state, rev, now, "Nothing", text, 0, hid)
            log(state, f"The {who} searches, but there is nothing to find here.", True)
            result.update(questNote=letter, noTreasure=True)
        elif note and note.get("kind") == "treasure" and waiting and not taken:
            # Quest 7 (Wardoz), Quest 10 (two Dread warriors): the treasure is found only once they are destroyed.
            _note(state, rev, now, "Nothing yet", ruling or note.get("waitingText") or "You find nothing... yet.", 0, hid)
            log(state, f"The {who} searches but finds nothing yet.", True)
            result.update(questNote=letter, waitingFor=waiting)
        elif note and note.get("kind") == "search":
            _note(state, rev, now, "Search", ruling or note["text"], 0, hid)
            log(state, f"The {who} searches: {ruling or note['text']}", True)
            result.update(questNote=letter, text=note["text"])
        elif note and note.get("kind") == "treasure" and not taken:
            trap = note.get("trap")
            found_first = any(t.get("kind") == "chest" and t.get("furniture") in
                              {f["id"] for f in quest.get("furniture") or [] if f.get("note") == letter}
                              for t in (state.get("traps") or {}).values())
            if trap and letter not in (state.get("trapsDisarmed") or []) and not found_first:
                # A trapped chest (Quest 2, note A): searching before the trap is disarmed springs it. A trap with
                # its own effects (Quest 11's B: the gargoyle wakes and attacks) runs those instead of hurting.
                state["trapsDisarmed"] = (state.get("trapsDisarmed") or []) + [str(letter)]   # sprung: it is spent
                if trap.get("do") is not None:
                    if trap.get("text"):
                        log(state, trap["text"], True)
                    result["trapSprung"] = {"effects": events.apply(state, quest, str(letter), trap["do"], hid, fx, rev, now)}
                else:
                    dmg = fx_.damage_hero(state, hid, int(trap.get("damage") or 1), trap.get("text") or "A trap springs")
                    if trap.get("poison"):
                        h["poisonDamage"] = int(h.get("poisonDamage") or 0) + dmg   # Venom Antidote can heal it
                    result["trapSprung"] = {"damage": dmg, "poison": bool(trap.get("poison"))}
            gold = int(note.get("gold") or 0)
            h["gold"] = (h.get("gold") or 0) + gold
            for item in note.get("items") or []:
                item_card = cards.find(item, "armory") or cards.find(item, "artifacts") or {}
                if item_card.get("slot") == "weapon":
                    # A weapon found (Quest 3's staff) joins the hero's weapons, so they can fight with it at
                    # once (combat picks a weapon per attack) and keep it after the quest.
                    h["weapons"] = hero_weapons(h) + [item]
                else:
                    state.setdefault("items", {}).setdefault(hid, []).append(item)
            if note.get("once"):
                state["notesTaken"] = (state.get("notesTaken") or []) + [str(letter)]
            _note(state, rev, now, "Treasure", ruling or note["text"], gold, hid)
            if note.get("do") is not None:
                # Quest 5's E: Melar's key, and the throne slides aside to reveal a secret door.
                result["effects"] = events.apply(state, quest, str(letter), note["do"], hid, fx, rev, now)
            log(state, f"The {who} finds treasure" + (f": {gold} gold." if gold else "."), True)
            result.update(questNote=letter, gold=gold, items=note.get("items") or [])
        elif note and note.get("kind") == "treasure" and taken:
            _note(state, rev, now, "Nothing", ruling or "Someone has already searched here. You find nothing.", 0, hid)
            log(state, f"The {who} searches but finds nothing more.", True)
            result.update(questNote=letter, alreadyTaken=True)
        else:
            if not deck:
                raise Illegal("zargon/deck does not exist; call reset_deck first.")
            try:
                card, deck_patch = deckmod.draw(deck, hid, state.get("round") or 1)
            except ValueError as e:
                raise Illegal(f"{e}. Reset it with reset_deck.") from None
            ctype = cards.treasure_type(card)
            result["card"] = card
            if ctype == "gold":
                gold = cards.treasure_gold(card)
                h["gold"] = (h.get("gold") or 0) + gold
                log(state, f"The {who} draws {card}: {gold} gold.", True)
                result["gold"] = gold
            elif ctype == "potion":
                state.setdefault("items", {}).setdefault(hid, []).append(card)
                log(state, f"The {who} draws {card} and keeps it.", True)
            elif ctype == "hazard":
                fx_.damage_hero(state, hid, 1, f"{card}")
                if state.get("phase") == "heroes" and state.get("active") == hid:
                    end_turn(state)
                    result["turnEnded"] = True
            elif ctype == "wandering_monster":
                result.update(_wandering(state, quest, hid, fx))
            else:
                log(state, f"The {who} draws {card}.", True)
    elif kind in ("secret", "traps"):
        view = _in_view(state, quest, h["x"], h["y"])
        if kind == "secret":
            found = []
            for d in quest.get("secretDoors") or []:
                if d.get("search") is False:
                    continue        # only a quest event reveals it (Quest 5's throne: Melar's key, note E)
                ax, ay, bx, by = door_cells(d["d"], d["x"], d["y"])
                if (cell_key(ax, ay) in view or cell_key(bx, by) in view) and d["key"] not in (state.get("doors") or {}):
                    find_secret_door(state, d["key"])
                    found.append(d["key"])
            text = ruling or ("You find a secret door!" if found else "You search the walls carefully but find no secret doors.")
            result["found"] = found
        else:
            found = found_by_search(state, quest, view)
            names = [KIND_NAMES.get(t["kind"], t["kind"]) for t in found]
            text = ruling or (f"You find {'a ' + names[0] if len(names) == 1 else str(len(names)) + ' traps'}! "
                              "Jump it, or the Dwarf (or a hero with a Tool Kit) can disarm it."
                              if found else "You search carefully but find no traps.")
            result["found"] = found
        _note(state, rev, now, "Secret doors" if kind == "secret" else "Traps", text, 0, hid)
        log(state, f"The {who} searches for {'secret doors' if kind == 'secret' else 'traps'}: {text}", True)
    else:
        raise Illegal(f"Unknown request kind {kind!r}.")

    return result, deck_patch


def _wandering(state: GameState, quest: dict[str, Any], hid: str, fx: dict[str, Any]) -> dict[str, Any]:
    """The quest's wandering monster appears next to the searcher and attacks at once."""
    kind = quest.get("wandering")
    if kind is None and quest.get("wanderingText"):
        log(state, quest["wanderingText"], True)            # Quest 10: Ollar's ghost chuckles and vanishes
        return {"wanderingText": quest["wanderingText"]}
    if not is_monster_type(kind):
        return {"needs_ruling": f"The quest's wandering monster ({kind!r}) has no stat card here; place it with place_monster."}
    h = state["heroes"][hid]
    squares = free_squares_around(state, quest, h["x"], h["y"], 1)
    if not squares:
        return {"needs_ruling": "No free square near the searcher for the wandering monster."}
    x, y = squares[0]
    used = set(state.get("monsters") or {}) | set(state.get("dead") or []) | {m["id"] for m in quest.get("monsters", [])}
    n = 1
    while f"wm{n}" in used:
        n += 1
    mid = f"wm{n}"
    m = new_monster(str(kind), mid, x, y)
    state.setdefault("monsters", {})[mid] = m
    state.setdefault("seenM", []).append(mid)
    adjacent = abs(x - h["x"]) + abs(y - h["y"]) == 1
    out: dict[str, Any] = {"monster": mid, "at": [x, y]}
    log(state, f"A wandering {monster_name(m)} stalks the {label(hid)}!", True)
    if adjacent:
        out.update(attack_now(state, mid, hid, fx, "w"))
    else:
        out["note"] = "No square right next to the searcher was free, so it could not attack at once."
    return out
