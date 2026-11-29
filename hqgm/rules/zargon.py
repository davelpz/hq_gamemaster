"""Zargon's side of the rules: what Claude needs to see, and the checked actions Claude takes (M5).

* :func:`situation`: a compact picture of the game for Claude (heroes, revealed monsters, defenses and
  requests waiting) plus, per monster, whom it can attack this turn and from where. Includes private
  facts the players do not see (which quest note is in the searcher's room), because Claude is the GM.
* :func:`monster_options`: one monster's reachable squares, attack squares and doorways to hold.
* :func:`zargon_turn`: a whole Zargon turn in one call. Every move and attack is checked in order
  against the board as it is after the earlier monsters moved; if any is illegal, nothing is applied.
* :func:`narrate`: a log line, optionally a parchment ``note`` or a card ``reveal``.
* :func:`gm_adjust`: the escape hatch for rulings: a checked partial update of heroes, monsters and a few
  flags, logged with Claude's reason.
* :func:`place_monster`: put a monster on the board (wandering monster, summons).

Pure functions over ``state`` (mutated in place where an action changes it) and ``quest``. Dice come from
hqgm.dice. ``fx`` = {"id", "ts"} and ``now`` (epoch ms) are passed in by the caller.
"""

from __future__ import annotations

from typing import Any

from .. import dice
from ..board import HERO_LABELS, MONSTER_NAMES, MONSTER_STATS, cell_key, in_bounds, monster_name, reg
from . import Illegal
from .geometry import can_melee
from .movement import attack_options, doorway_squares, monster_reach, static_blockers
from .reveal import log
from . import effects as fx_
from .turns import settle


def _label(hid: str) -> str:
    return HERO_LABELS.get(hid, hid)


def _mref(m: dict[str, Any]) -> dict[str, Any]:
    return {"k": "m", "id": m["id"], "t": m["t"], "name": m.get("name"), "x": m["x"], "y": m["y"]}


def _skips(state: dict[str, Any], m: dict[str, Any]) -> bool:
    """Tempest and the like: ``skipRound`` equal to the current round means the monster does nothing."""
    return m.get("skipRound") is not None and m.get("skipRound") == state.get("round")


# ----- looking -----

def _note_here(state: dict[str, Any], quest: dict[str, Any], x: int, y: int) -> dict[str, Any] | None:
    """The quest note whose letter is in the same room as (x, y), for resolving a search."""
    room = reg(x, y)
    if not room:
        return None
    for letter, (lx, ly) in (quest.get("letters") or {}).items():
        if reg(lx, ly) == room and letter in (quest.get("notes") or {}):
            n = quest["notes"][letter]
            return {"letter": letter, "kind": n.get("kind"), "text": n.get("text"),
                    "taken": letter in (state.get("notesTaken") or [])}
    return None


def monster_options(state: dict[str, Any], quest: dict[str, Any], mid: str) -> dict[str, Any]:
    m = (state.get("monsters") or {}).get(mid)
    if not m:
        raise Illegal(f"No monster {mid!r} on the board. Monsters on the board: {', '.join(state.get('monsters') or {}) or 'none'}.")
    reach = monster_reach(state, quest, mid)
    squares = sorted(([int(k.split(',')[0]), int(k.split(',')[1]), d] for k, d in reach.items()), key=lambda t: (t[2], t[0], t[1]))
    return {
        "monster": mid, "name": monster_name(m), "at": [m["x"], m["y"]], "move": m["move"],
        "skipsThisTurn": _skips(state, m),
        "attacks": attack_options(state, quest, mid, reach),
        "doorways": doorway_squares(state, reach),
        "reachable": [[x, y, d] for x, y, d in squares],
    }


def situation(state: dict[str, Any], quest: dict[str, Any]) -> dict[str, Any]:
    """Everything Claude needs for a ZT or a resolve, without the full state blob."""
    blockers = static_blockers(quest, state)
    heroes = []
    for hid in state.get("order", []):
        h = state["heroes"][hid]
        e = {"id": hid, "at": [h["x"], h["y"]], "body": h["body"], "maxBody": h["maxBody"], "mind": h["mind"],
             "attack": h["attack"], "defend": h["defend"], "alive": h.get("alive", True), "gold": h.get("gold", 0)}
        for k in ("bonusAttack", "rockSkin", "armor", "effects", "spellRing", "carrying"):
            if h.get(k):
                e[k] = h[k]
        from .traps import in_pit
        if h.get("alive", True) and in_pit(state, h["x"], h["y"]):
            e["inPit"] = True                   # one fewer combat die to attack and defend
        used = (state.get("spellsUsed") or {}).get(hid)
        if used:
            e["spellsUsed"] = used
        items = (state.get("items") or {}).get(hid)
        if items:
            e["items"] = items
        heroes.append(e)
    monsters = []
    for mid, m in (state.get("monsters") or {}).items():
        reach = monster_reach(state, quest, mid, blockers)
        e = {"id": mid, "name": monster_name(m), "t": m["t"], "at": [m["x"], m["y"]], "body": m["body"],
             "maxBody": m.get("maxBody", m["body"]), "move": m["move"], "attack": m["attack"], "defend": m["defend"],
             "canAttack": [{"hero": o["hero"], "from": o["from"], "steps": o["steps"]} for o in attack_options(state, quest, mid, reach)]}
        if _skips(state, m):
            e["skipsThisTurn"] = True
        if m.get("effects"):
            e["effects"] = m["effects"]
        if (state.get("dreadUsed") or {}).get(mid):
            e["dreadUsed"] = state["dreadUsed"][mid]
        from .traps import in_pit
        if in_pit(state, m["x"], m["y"]):
            e["inPit"] = True
        monsters.append(e)
    requests = []
    for r in state.get("requests") or []:
        e = dict(r)
        note = _note_here(state, quest, r["x"], r["y"])
        if note:
            e["questNote"] = note
        requests.append(e)
    lines = [f"Round {state.get('round')}, phase {state.get('phase')}"
             + (f", {_label(state['active'])}'s turn" if state.get("active") else "")
             + (", Zargon's turn already done" if state.get("phase") == "zargon" and state.get("zargonDone") else "")]
    for h in heroes:
        lines.append(f"{_label(h['id'])} at {h['at'][0]},{h['at'][1]}: Body {h['body']}/{h['maxBody']}"
                     + ("" if h["alive"] else " (fallen)") + (" IN A PIT" if h.get("inPit") else "")
                     + (f" [{', '.join(x['src'] + ' (' + x['kind'] + ')' for x in h['effects'])}]" if h.get("effects") else ""))
    for m in monsters:
        opts = "; ".join(f"can attack {o['hero'] if o.get('ally') else _label(o['hero'])} from {o['from'][0]},{o['from'][1]} ({o['steps']} steps)" for o in m["canAttack"])
        lines.append(f"{m['name']} ({m['id']}) at {m['at'][0]},{m['at'][1]}: Body {m['body']}, Move {m['move']}, "
                     f"Attack {m['attack']}" + (" SKIPS THIS TURN" if m.get("skipsThisTurn") else "")
                     + (f". {opts}" if opts else ". No hero in reach."))
    from .allies import summary_lines
    lines += summary_lines(state)
    known_traps = list((state.get("traps") or {}).values())
    if known_traps:
        lines.append("Traps the heroes know: " + "; ".join(
            f"{t['kind']} at {t['x']},{t['y']}" + (" (sprung)" if t.get("sprung") else "") for t in known_traps))
    if state.get("pending"):
        lines.append(f"{len(state['pending'])} defense(s) waiting on the board.")
    for r in requests:
        lines.append(f"Open request: {_label(r['hero'])} {r['kind']} at {r['x']},{r['y']}"
                     + (f" (quest note {r['questNote']['letter']}{', already taken' if r['questNote']['taken'] else ''})" if r.get("questNote") else ""))
    return {
        "summary": "\n".join(lines),
        "quest": {"id": quest.get("id"), "name": quest.get("name"), "goal": quest.get("goal"), "wandering": quest.get("wandering")},
        "round": state.get("round"), "phase": state.get("phase"), "active": state.get("active"),
        "zargonDone": state.get("zargonDone"), "heroes": heroes, "monsters": monsters,
        "pending": state.get("pending") or [], "requests": requests, "dead": state.get("dead") or [],
        "traps": known_traps, "allies": list((state.get("allies") or {}).values()),
    }


# ----- acting -----

def zargon_turn(state: dict[str, Any], quest: dict[str, Any], actions: list[dict[str, Any]],
                narration: str, fx: dict[str, Any]) -> dict[str, Any]:
    """Run Zargon's whole turn. ``actions`` = [{"monster", "to"?: [x, y], "attack"?: hero}], in order.

    Monsters not listed stay put and do not attack. Raises Illegal (naming the action) on the first
    illegal step; the caller then keeps the old state, so nothing is applied.
    Returns a summary of what happened for Claude to narrate.
    """
    if state.get("phase") != "zargon":
        raise Illegal("It is not Zargon's turn (phase is %r). Wait until the heroes end their turns." % state.get("phase"))
    if state.get("zargonDone"):
        raise Illegal("Zargon's turn is already done this round.")
    if not isinstance(actions, list):
        raise Illegal('actions must be a list like [{"monster": "or2", "to": [8, 9], "attack": "elf"}].')
    blockers = static_blockers(quest, state)
    doors = state.get("doors") or {}
    seen: set[str] = set()
    events, pending, results = [], [], []
    last_roll = None
    # Sleeping monsters try to wake before anything moves (M6 effects).
    asleep = {mid for mid, m in (state.get("monsters") or {}).items() if not fx_.monster_wakes(state, m)}
    for i, a in enumerate(actions):
        where = f"action {i + 1}"
        mid = a.get("monster") if isinstance(a, dict) else None
        m = (state.get("monsters") or {}).get(mid)
        if not m:
            raise Illegal(f"{where}: no monster {mid!r} on the board. On the board: {', '.join(state.get('monsters') or {}) or 'none'}.")
        if mid in seen:
            raise Illegal(f"{where}: {mid} already acted this turn.")
        seen.add(mid)
        where = f"action {i + 1} ({monster_name(m)} {mid})"
        to, target, cast = a.get("to"), a.get("attack"), a.get("cast")
        if target and cast:
            raise Illegal(f"{where}: a monster attacks or casts a spell, not both.")
        if _skips(state, m) and (to and list(to) != [m["x"], m["y"]] or target):
            raise Illegal(f"{where}: it misses this turn (skipRound {m['skipRound']}); leave it out or give no move or attack.")
        if mid in asleep and (to and list(to) != [m["x"], m["y"]] or target):
            raise Illegal(f"{where}: it is asleep and cannot move or attack; leave it out.")
        if target and m.get("castRound") == state.get("round"):
            raise Illegal(f"{where}: it cast a Dread spell this turn instead of attacking (it may still move).")
        steps = 0
        if to is not None and list(to) != [m["x"], m["y"]]:
            if not (isinstance(to, (list, tuple)) and len(to) == 2):
                raise Illegal(f'{where}: "to" must be [x, y].')
            reach = monster_reach(state, quest, mid, blockers)
            k = cell_key(int(to[0]), int(to[1]))
            if k not in reach:
                raise Illegal(f"{where}: cannot reach {to[0]},{to[1]} with Move {m['move']} (walls, closed doors, "
                              f"furniture and figures block). Call monster_options('{mid}') for the squares it can reach.")
            steps = reach[k]
            m["x"], m["y"] = int(to[0]), int(to[1])
        res = {"monster": mid, "to": [m["x"], m["y"]], "steps": steps}
        if cast:
            # Move, then cast (rulebook p.20: move then act). Casting first is cast_spell before zargon_turn.
            if not isinstance(cast, dict) or not cast.get("spell"):
                raise Illegal(f'{where}: "cast" must be like {{"spell": "Fear", "target": "elf"}}.')
            from .spells import cast_dread_spell
            out = cast_dread_spell(state, quest, mid, cast["spell"], cast.get("target"), fx,
                                   direction=cast.get("direction"), adjacent_casters=int(cast.get("adjacent_casters") or 0),
                                   item=cast.get("item"), in_turn=True)
            if out.get("needs_ruling"):
                raise Illegal(f"{where}: {out['needs_ruling']}")
            if out.get("questMonsters") is not None:
                raise Illegal(f"{where}: cast Escape with cast_spell, not inside zargon_turn.")
            res["cast"] = out
        if target:
            from .allies import target as ally_target
            ally = ally_target(state, target)
            h = state["heroes"].get(target) or ally
            if not h:
                raise Illegal(f"{where}: no hero or ally {target!r}.")
            if not h.get("alive", True):
                raise Illegal(f"{where}: {h['name'] if ally else 'the ' + _label(target)} has already fallen.")
            if not can_melee(doors, m["x"], m["y"], h["x"], h["y"]):
                raise Illegal(f"{where}: {h['name'] if ally else 'the ' + _label(target)} at {h['x']},{h['y']} is not next to {m['x']},{m['y']} "
                              "(or a wall or closed door is between them).")
            from .traps import monster_dice
            roll = dice.roll_combat(monster_dice(state, m, m["attack"]) + (1 if fx_.has(h, "dreadlights") else 0))   # Dreadlights: +1 die
            hits = sum(1 for f in roll if f == "skull")
            last_roll = roll
            d = {"k": "a", "id": target, "name": ally["name"], "x": h["x"], "y": h["y"]} if ally \
                else {"k": "h", "id": target, "x": h["x"], "y": h["y"]}
            ev = {"type": "mattack", "a": _mref(m), "d": d, "atk": roll, "hits": hits}
            if hits:
                pid = f"{fx['id']}_{len(pending) + 1}"
                pending.append({"id": pid, "mid": mid, "hero": target, "hits": hits} | ({"ally": True} if ally else {}))
                ev["pid"] = pid
            events.append(ev)
            res.update(attack=target, roll=roll, skulls=hits)
        results.append(res)
    # Tempest and similar last one Zargon turn.
    for m in (state.get("monsters") or {}).values():
        if _skips(state, m):
            del m["skipRound"]
    if narration:
        log(state, narration, True)
    for r in results:
        if "attack" in r:
            n = r["skulls"]
            who = (state.get("allies") or {}).get(r["attack"], {}).get("name") or "the " + _label(r["attack"])
            log(state, f"{monster_name(state['monsters'][r['monster']])} attacks {who}: "
                       + (f"{n} skull{'' if n == 1 else 's'}." if n else "no skulls."), True)
    state["pending"] = (state.get("pending") or []) + pending
    if events:
        state["fx"] = {"id": fx["id"], "ts": fx["ts"], "ev": events}
    if last_roll is not None:
        state["dice"] = {"label": "Zargon attacks", "combat": last_roll, "mark": "skull"}
    state["zargonDone"] = True
    next_round = settle(state)
    return {"results": results, "defensesWaiting": [{"id": p["id"], "hero": p["hero"], "hits": p["hits"]} for p in pending],
            "nextRoundStarted": next_round}


def _card_deck(cards: dict[str, Any], name: str, deck: str | None) -> str:
    decks = [deck] if deck else [d for d, items in cards.items() if isinstance(items, list)]
    for d in decks:
        if any(c.get("name") == name for c in cards.get(d, [])):
            return d
    raise Illegal(f"No card named {name!r}{' in ' + deck if deck else ''}. Use lookup_card to find the exact name.")


def narrate(state: dict[str, Any], text: str, rev: int, now: int, cards: dict[str, Any],
            note: dict[str, Any] | None = None, card: dict[str, Any] | None = None) -> None:
    """Log line (Zargon voice), plus optionally a parchment note and/or a card shown big on the board.

    Every key of ``note`` / ``reveal`` is written, so nothing is left over from the previous one (deep merge
    keeps old keys; see reference section 3).
    """
    if not text and not note and not card:
        raise Illegal("Give text, a note or a card.")
    if text:
        log(state, text, True)
    if note:
        if not note.get("text"):
            raise Illegal('note needs "text" (and optionally "title", "gold", "hero").')
        state["note"] = {"id": f"n{rev}", "title": note.get("title") or "", "text": note["text"],
                         "gold": int(note.get("gold") or 0), "hero": note.get("hero"), "ts": now}
    if card:
        name = card.get("card")
        if not name:
            raise Illegal('card needs "card" (the exact card name), optionally "deck", "hero", "caption".')
        state["reveal"] = {"id": f"r{rev}", "card": name, "deck": _card_deck(cards, name, card.get("deck")),
                           "hero": card.get("hero"), "caption": card.get("caption") or "", "ts": now}


HERO_FIELDS = {"x": int, "y": int, "body": int, "maxBody": int, "mind": int, "maxMind": int, "attack": int,
               "defend": int, "gold": int, "alive": bool, "bonusAttack": int, "rockSkin": int, "weapon": str, "armor": str,
               "poisonDamage": int, "spellRing": str}
MONSTER_FIELDS = {"x": int, "y": int, "body": int, "maxBody": int, "attack": int, "defend": int, "move": int,
                  "mind": int, "name": str, "skipRound": int}
TOP_FIELDS = {"won", "items", "itemsUsed", "spellsUsed", "notesTaken", "requests", "doors", "trapsDisarmed",
              "traps", "trapsGone"}
ALLY_FIELDS = {"x": int, "y": int, "body": int, "alive": bool, "escort": str, "safe": bool}


def _check_square(state: dict[str, Any], quest: dict[str, Any], x: Any, y: Any, what: str) -> None:
    if not (isinstance(x, int) and isinstance(y, int) and in_bounds(x, y)):
        raise Illegal(f"{what}: {x},{y} is not on the board.")
    if cell_key(x, y) in static_blockers(quest, state):
        raise Illegal(f"{what}: {x},{y} is rock, a blocked square or furniture.")


def gm_adjust(state: dict[str, Any], quest: dict[str, Any], patch: dict[str, Any], reason: str) -> list[str]:
    """Apply a GM ruling. Returns what changed. Raises Illegal for unknown ids, fields or bad values.

    * ``heroes``: {id: {field: value}} with fields from HERO_FIELDS. Setting body without alive also sets
      alive (0 fells the hero, above 0 revives). Body is kept between 0 and maxBody.
    * ``monsters``: {id: {field: value}} for monsters on the board, or {id: {"__delete__": true}} to remove
      one (it is listed in ``dead``). Body 0 or less also removes it.
    * ``allies``: {id: {field: value}} with fields from ALLY_FIELDS, e.g. a new ``escort`` when the old one fell.
    * top level: won, items, itemsUsed, spellsUsed, notesTaken, requests, doors (doors only as "open" or
      "closed" for doors that exist in the quest; to open a door with its reveal use open_door instead).
    """
    if not reason or not reason.strip():
        raise Illegal("Give a reason; it goes in the log so the players see why.")
    if not isinstance(patch, dict) or not patch:
        raise Illegal('patch must be an object, e.g. {"heroes": {"elf": {"body": 5}}}.')
    unknown = set(patch) - {"heroes", "monsters", "allies"} - TOP_FIELDS
    if unknown:
        raise Illegal(f"Cannot adjust {', '.join(sorted(unknown))}. Allowed: heroes, monsters, allies, {', '.join(sorted(TOP_FIELDS))}.")
    changed: list[str] = []
    for aid, fields in (patch.get("allies") or {}).items():
        a = (state.get("allies") or {}).get(aid)
        if a is None:
            raise Illegal(f"No ally {aid!r}. Allies appear with trigger_event (Quest 2's X).")
        for k, v in fields.items():
            if k not in ALLY_FIELDS:
                raise Illegal(f"Ally field {k!r} cannot be adjusted. Allowed: {', '.join(ALLY_FIELDS)}.")
            if v is not None and not isinstance(v, ALLY_FIELDS[k]):
                raise Illegal(f"Ally {aid}.{k} must be {ALLY_FIELDS[k].__name__}.")
        if fields.get("escort") is not None and fields["escort"] not in state["heroes"]:
            raise Illegal(f"escort must be a hero: {', '.join(state['heroes'])}.")
        if "x" in fields or "y" in fields:
            _check_square(state, quest, fields.get("x", a["x"]), fields.get("y", a["y"]), f"ally {aid}")
        a.update(fields)
        if "body" in fields:
            a["body"] = max(0, min(a["maxBody"], a["body"]))
            if "alive" not in fields:
                a["alive"] = a["body"] > 0
        changed.append(f"{aid}: {fields}")
    for hid, fields in (patch.get("heroes") or {}).items():
        h = state["heroes"].get(hid)
        if h is None:
            raise Illegal(f"No hero {hid!r}. Heroes: {', '.join(state['heroes'])}.")
        for k, v in fields.items():
            if k not in HERO_FIELDS:
                raise Illegal(f"Hero field {k!r} cannot be adjusted. Allowed: {', '.join(HERO_FIELDS)}.")
            if v is not None and not isinstance(v, HERO_FIELDS[k]):
                raise Illegal(f"Hero {hid}.{k} must be {HERO_FIELDS[k].__name__}.")
        if "x" in fields or "y" in fields:
            _check_square(state, quest, fields.get("x", h["x"]), fields.get("y", h["y"]), f"hero {hid}")
        for k, v in fields.items():
            if v is None:
                h.pop(k, None)
            else:
                h[k] = v
        if "body" in fields:
            h["body"] = max(0, min(h["maxBody"], h["body"]))
            if "alive" not in fields:
                h["alive"] = h["body"] > 0
        changed.append(f"{hid}: {fields}")
    for mid, fields in (patch.get("monsters") or {}).items():
        m = (state.get("monsters") or {}).get(mid)
        if m is None:
            raise Illegal(f"No monster {mid!r} on the board (use place_monster to add one).")
        if isinstance(fields, dict) and fields.get("__delete__") is True:
            del state["monsters"][mid]
            state.setdefault("dead", []).append(mid)
            changed.append(f"{mid} removed")
            continue
        for k, v in fields.items():
            if k not in MONSTER_FIELDS:
                raise Illegal(f"Monster field {k!r} cannot be adjusted. Allowed: {', '.join(MONSTER_FIELDS)}.")
            if v is not None and not isinstance(v, MONSTER_FIELDS[k]):
                raise Illegal(f"Monster {mid}.{k} must be {MONSTER_FIELDS[k].__name__}.")
        if "x" in fields or "y" in fields:
            _check_square(state, quest, fields.get("x", m["x"]), fields.get("y", m["y"]), f"monster {mid}")
        for k, v in fields.items():
            if v is None:
                m.pop(k, None)
            else:
                m[k] = v
        if m["body"] <= 0:
            del state["monsters"][mid]
            state.setdefault("dead", []).append(mid)
            changed.append(f"{mid} destroyed")
        else:
            changed.append(f"{mid}: {fields}")
    quest_doors = {d["key"] for d in quest.get("doors", []) + quest.get("secretDoors", [])}
    for k in TOP_FIELDS & set(patch):
        v = patch[k]
        if k == "doors":
            for key, st in v.items():
                if key not in quest_doors or st not in ("open", "closed"):
                    raise Illegal(f'doors: {key!r} must be a door of this quest set to "open" or "closed".')
                state.setdefault("doors", {})[key] = st
        else:
            state[k] = v
        changed.append(f"{k} set")
    log(state, f"Zargon rules: {reason.strip()}", True)
    settle(state)
    return changed


def trigger_event(state: dict[str, Any], quest: dict[str, Any], letter: str, rev: int, now: int,
                  escort: str | None = None) -> dict[str, Any]:
    """Play a quest note of kind "event" (Quest 2: finding Sir Ragnar sounds the alarm): reveal the whole map
    and open every door when the note says so, and show the note as a scroll. An "ally" in the note (Sir
    Ragnar) is put on the board, moved by ``escort`` (default: the hero whose turn it is, who opened the cell)."""
    from .reveal import reveal_all
    note = (quest.get("notes") or {}).get(letter)
    if not note or note.get("kind") != "event":
        events = [k for k, n in (quest.get("notes") or {}).items() if n.get("kind") == "event"]
        raise Illegal(f"Note {letter!r} is not an event. Events in this quest: {', '.join(events) or 'none'}.")
    if letter in (state.get("notesTaken") or []):
        raise Illegal(f"Event {letter} has already happened.")
    if escort is not None and escort not in state["heroes"]:
        raise Illegal(f"escort must be a hero: {', '.join(state['heroes'])}.")
    found = reveal_all(state, quest, bool(note.get("openAllDoors"))) if note.get("revealAll") else []
    state["notesTaken"] = (state.get("notesTaken") or []) + [letter]
    # What the players read on the scroll: the note's own "scroll" text when it has one (the full note text
    # can hold instructions meant for Zargon only).
    state["note"] = {"id": f"n{rev}", "title": note.get("title") or "Event", "text": note.get("scroll") or note["text"],
                     "gold": 0, "hero": None, "ts": now}
    log(state, note["text"].split(".")[0] + ".", True)
    if note.get("ally"):
        from .allies import add_ally
        add_ally(state, note["ally"], escort or (state.get("active") if state.get("phase") == "heroes" else None))
    return {"event": letter, "revealed": [m["id"] for m in found], "doorsOpened": bool(note.get("openAllDoors")),
            "ally": (state.get("allies") or {}).get((note.get("ally") or {}).get("id"))}


def place_monster(state: dict[str, Any], quest: dict[str, Any], kind: str, at: list[int],
                  name: str | None = None, mid: str | None = None) -> dict[str, Any]:
    """Put a monster on a free square, with the stats from its card (quest stats if the quest has that type)."""
    if kind not in MONSTER_STATS:
        raise Illegal(f"Unknown monster type {kind!r}. Types: {', '.join(MONSTER_STATS)}.")
    if not (isinstance(at, (list, tuple)) and len(at) == 2):
        raise Illegal('"at" must be [x, y].')
    x, y = int(at[0]), int(at[1])
    _check_square(state, quest, x, y, "place_monster")
    occupied = {cell_key(h["x"], h["y"]) for h in state["heroes"].values() if h.get("alive")}
    occupied |= {cell_key(m["x"], m["y"]) for m in (state.get("monsters") or {}).values()}
    from .allies import squares as ally_squares
    occupied |= ally_squares(state)
    if cell_key(x, y) in occupied:
        raise Illegal(f"{x},{y} is taken by another figure.")
    used = set(state.get("monsters") or {}) | set(state.get("dead") or []) | {m["id"] for m in quest.get("monsters", [])}
    if mid is None:
        n = 1
        while f"wm{n}" in used:
            n += 1
        mid = f"wm{n}"
    elif mid in used:
        raise Illegal(f"Monster id {mid!r} is already used.")
    st = MONSTER_STATS[kind]
    m = {"id": mid, "t": kind, "x": x, "y": y, "name": name, "body": st["body"], "maxBody": st["body"],
         "attack": st["attack"], "defend": st["defend"], "move": st["move"], "mind": st["mind"]}
    state.setdefault("monsters", {})[mid] = m
    state.setdefault("seenM", []).append(mid)
    log(state, f"{name or MONSTER_NAMES[kind]} appears!", True)
    return m
