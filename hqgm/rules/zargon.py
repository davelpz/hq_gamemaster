"""Zargon's side of the rules: what Claude needs to see, and the checked actions Claude takes (M5).

* :func:`situation`: a compact picture of the game for Claude (heroes, revealed monsters, defenses and
  requests waiting) plus, per monster, whom it can attack this turn and from where. Includes private
  facts the players do not see (which quest note is in the searcher's room), because Claude is the GM.
* :func:`monster_options`: one monster's reachable squares, attack squares and doorways to hold.
* :func:`zargon_turn`: a whole Zargon turn in one call. Every move and attack is checked in order
  against the board as it is after the earlier monsters moved; if any is illegal, nothing is applied.
* :func:`begin_turn` and :class:`TurnInPlay`: the same turn one action at a time, for the built-in Zargon
  (hqgm.rules.tactics), who decides each monster after seeing what the one before did.
* :func:`narrate`: a log line, optionally a parchment ``note`` or a card ``reveal``.
* :func:`gm_adjust`: the escape hatch for rulings: a checked partial update of heroes, monsters and a few
  flags, logged with Claude's reason.
* :func:`place_monster`: put a monster on the board (wandering monster, summons).

Pure functions over ``state`` (mutated in place where an action changes it) and ``quest``. Dice come from
hqgm.dice. ``fx`` = {"id", "ts"} and ``now`` (epoch ms) are passed in by the caller.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, cast

from .. import dice
from ..board import cell_key, in_bounds, reg
from ..roster import is_monster_type, monster_name, monster_types, new_monster
from . import Illegal, events
from . import effects as fx_
from .allies import summary_lines
from .allies import target as ally_target
from .ask import answers_questions, waiting_question
from .ending import ends_alone
from .figures import The, blocked_squares, full_label, hero_name, label, mref, occupied, striker, the
from .geometry import can_melee
from .movement import attack_options, doorway_squares, monster_reach, monster_route
from .options import death_saves
from .reveal import explored, find_secret_door, log, speak
from .schema import GameState, Monster, Quest
from .spells import cast_dread_spell
from .traps import in_pit, monster_dice
from .turns import settle


def _skips(state: GameState, m: Monster) -> bool:
    """Tempest and the like: ``skipRound`` equal to the current round means the monster does nothing."""
    return m.get("skipRound") is not None and m.get("skipRound") == state.get("round")


# ----- looking -----

def spells_left(state: GameState, mid: str) -> list[str]:
    """The Dread spells a quest monster with its own spell list can still cast this quest (each as often as its
    list says, less what ``dreadUsed`` holds). Empty for a monster without a list."""
    m = (state.get("monsters") or {}).get(mid) or {}
    used = (state.get("dreadUsed") or {}).get(mid) or []
    return [s for s, n in (m.get("spells") or {}).items() if used.count(s) < int(n)]


def _monster_note(quest: Quest, mid: str) -> dict[str, Any] | None:
    """The quest note about one monster (kind "monster", e.g. Quest 8's B for Balur), for Claude only."""
    for letter, n in (quest.get("notes") or {}).items():
        if n.get("kind") == "monster" and n.get("monster") == mid:
            return {"letter": letter, "text": n.get("text")}
    return None


def _note_here(state: GameState, quest: Quest, x: int, y: int) -> dict[str, Any] | None:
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


def monster_options(state: GameState, quest: Quest, mid: str) -> dict[str, Any]:
    m = (state.get("monsters") or {}).get(mid)
    if not m:
        on_board = ", ".join(state.get("monsters") or {}) or "none"
        raise Illegal(f"No monster {mid!r} on the board. Monsters on the board: {on_board}.")
    reach = monster_reach(state, quest, mid)
    squares = sorted(([int(k.split(',')[0]), int(k.split(',')[1]), d] for k, d in reach.items()),
                     key=lambda t: (t[2], t[0], t[1]))
    return {
        "monster": mid, "name": monster_name(m), "at": [m["x"], m["y"]], "move": m["move"],
        "skipsThisTurn": _skips(state, m),
        "attacks": attack_options(state, quest, mid, reach),
        "doorways": doorway_squares(state, reach),
        "reachable": [[x, y, d] for x, y, d in squares],
    }


def situation(state: GameState, quest: Quest) -> dict[str, Any]:
    """Everything Claude needs for a ZT or a resolve, without the full state blob.

    One builder per section (issue #128: this was one function with 55 branches): the heroes, the monsters with
    whom each can attack, the open requests with the quest note of their room, and the summary lines Claude reads
    first, which end with the next step."""
    heroes = [_hero_view(state, hid) for hid in state.get("order", [])]
    blockers = blocked_squares(state, quest)
    monsters = [_monster_view(state, quest, mid, blockers) for mid in (state.get("monsters") or {})]
    requests = [_request_view(state, quest, r) for r in state.get("requests") or []]
    known_traps = list((state.get("traps") or {}).values())
    nxt = next_step(state)
    lines = _summary(state, heroes, monsters, requests, known_traps, nxt)
    return {
        "summary": "\n".join(lines),
        "next": nxt,
        "quest": {"id": quest.get("id"), "name": quest.get("name"), "goal": quest.get("goal"),
                  "wandering": quest.get("wandering")},
        # rev: what a tool's expect_rev compares with, to retry safely after a call whose reply was lost (#118).
        "rev": state.get("rev"),
        "round": state.get("round"), "phase": state.get("phase"), "active": state.get("active"),
        "zargonDone": state.get("zargonDone"), "heroes": heroes, "monsters": monsters,
        "pending": state.get("pending") or [], "requests": requests, "dead": state.get("dead") or [],
        "traps": known_traps, "allies": list((state.get("allies") or {}).values()),
    }


# What situation copies from a hero when it is set: rolls and powers Claude rules on.
_HERO_EXTRAS = ("bonusAttack", "rockSkin", "armor", "effects", "spellRing", "carrying", "mineGold")


def _hero_view(state: GameState, hid: str) -> dict[str, Any]:
    """One hero for situation: where they are, their stats, and what is on them only when it is there."""
    h = state["heroes"][hid]
    e: dict[str, Any] = {"id": hid, "at": [h["x"], h["y"]], "body": h["body"], "maxBody": h["maxBody"], "mind": h["mind"],
                         "attack": h["attack"], "defend": h["defend"], "alive": h.get("alive", True),
                         "gold": h.get("gold", 0)}
    if h.get("escaped"):
        e["escaped"] = True                 # left by the stairs (escape quests): off the board, not fallen
    if hero_name(hid, state):
        e["name"] = hero_name(hid, state)   # the players' name for them (issue #98); "id" stays the type
    hd = cast(dict[str, Any], h)
    e.update({k: hd[k] for k in _HERO_EXTRAS if hd.get(k)})
    if h.get("alive", True) and in_pit(state, h["x"], h["y"]):
        e["inPit"] = True                   # one fewer combat die to attack and defend
    used = (state.get("spellsUsed") or {}).get(hid)
    if used:
        e["spellsUsed"] = used
    items = (state.get("items") or {}).get(hid)
    if items:
        e["items"] = items
    return e


def _monster_view(state: GameState, quest: Quest, mid: str, blockers: Any) -> dict[str, Any]:
    """One monster for situation: its stats, whom it can attack from where, and what Claude must know to play it."""
    m = state["monsters"][mid]
    reach = monster_reach(state, quest, mid, blockers)
    e: dict[str, Any] = {
        "id": mid, "name": monster_name(m), "t": m["t"], "at": [m["x"], m["y"]], "body": m["body"],
        "maxBody": m.get("maxBody", m["body"]), "move": m["move"], "attack": m["attack"], "defend": m["defend"],
        "canAttack": [{"hero": o["hero"], "from": o["from"], "steps": o["steps"]}
                      for o in attack_options(state, quest, mid, reach)]}
    if _skips(state, m):
        e["skipsThisTurn"] = True
    if m.get("effects"):
        e["effects"] = m["effects"]
    if (state.get("dreadUsed") or {}).get(mid):
        e["dreadUsed"] = state["dreadUsed"][mid]
    # A quest monster's own spells and powers (Balur, Grak, the Witch Lord): what it can still cast, what
    # cannot harm it, and its quest note, so Claude plays it as the Quest Book means without having to
    # remember the quest map (Quest 8 playtest, 10 Dec 2026: Balur never cast a spell, Escape included).
    left = spells_left(state, mid)
    if left:
        e["spellsLeft"] = left
    if m.get("immune"):
        e["immune"] = list(m["immune"])
    note = _monster_note(quest, mid)
    if note:
        e["questNote"] = note
    if in_pit(state, m["x"], m["y"]):
        e["inPit"] = True
    return e


def _request_view(state: GameState, quest: Quest, r: Any) -> dict[str, Any]:
    """One open request for situation, with the quest note of the room it was made in (if any)."""
    e = dict(r)
    note = _note_here(state, quest, r["x"], r["y"])
    if note:
        e["questNote"] = note
    return e


def _hero_line(state: GameState, hv: dict[str, Any]) -> str:
    return (f"{full_label(hv['id'], state)} at {hv['at'][0]},{hv['at'][1]}: Body {hv['body']}/{hv['maxBody']}"
            + ("" if hv["alive"] else " (escaped: off the board, not fallen)" if hv.get("escaped") else " (fallen)")
            + (" IN A PIT" if hv.get("inPit") else "")
            + (f" [{', '.join(x['src'] + ' (' + x['kind'] + ')' for x in hv['effects'])}]" if hv.get("effects") else ""))


def _monster_line(state: GameState, mv: dict[str, Any]) -> str:
    opts = "; ".join(f"can attack {o['hero'] if o.get('ally') else label(o['hero'], state)} "
                     f"from {o['from'][0]},{o['from'][1]} ({o['steps']} steps)" for o in mv["canAttack"])
    return (f"{mv['name']} ({mv['id']}) at {mv['at'][0]},{mv['at'][1]}: Body {mv['body']}, Move {mv['move']}, "
            f"Attack {mv['attack']}" + (" SKIPS THIS TURN" if mv.get("skipsThisTurn") else "")
            + (f". {opts}" if opts else ". No hero in reach.")
            + (f" Dread spells left: {', '.join(mv['spellsLeft'])} (cast_spell before zargon_turn)."
               if mv.get("spellsLeft") else "")
            + (f" Quest note {mv['questNote']['letter']}: {mv['questNote']['text']}" if mv.get("questNote") else ""))


def _summary(state: GameState, heroes: list[dict[str, Any]], monsters: list[dict[str, Any]],
             requests: list[dict[str, Any]], known_traps: list[Any], nxt: dict[str, Any]) -> list[str]:
    """The lines situation's ``summary`` is made of, in the order Claude reads them; the last is the next step."""
    lines = [f"Round {state.get('round')}, phase {state.get('phase')}"
             + (f", {label(state['active'], state)}'s turn" if state.get("active") else "")
             + (", Zargon's turn already done" if state.get("phase") == "zargon" and state.get("zargonDone") else "")]
    lines += [_hero_line(state, hv) for hv in heroes]
    lines += [_monster_line(state, mv) for mv in monsters]
    lines += summary_lines(state)
    if known_traps:
        lines.append("Traps the heroes know: " + "; ".join(
            f"{t['kind']} at {t['x']},{t['y']}" + (" (sprung)" if t.get("sprung") else "") for t in known_traps))
    if state.get("pending"):
        lines.append(f"{len(state['pending'])} defense(s) waiting on the board.")
    for r in requests:
        qn = r.get("questNote")
        lines.append(f"Open request: {label(r['hero'], state)} {r['kind']} at {r['x']},{r['y']}"
                     + (f" (quest note {qn['letter']}{', already taken' if qn['taken'] else ''})" if qn else ""))
    for d in death_saves(state):
        lines.append(f"{The(d['hero'], state)} is at the moment of death: the board asks the players whether to save "
                     f"them ({'; '.join(c['label'] for c in d['choices'])}) or let them fall. Wait for their choice.")
    lines.append(f"Next: {nxt['do']} ({nxt['why']})")
    return lines


REQUEST_WORDS = {"treasure": "treasure search", "secret": "secret door search", "traps": "trap search",
                 "spell": "spell", "other": "question", "ruling": "search that needs your ruling"}


def next_step(state: GameState) -> dict[str, str]:
    """What Zargon should do now, for the player command "go" (one word instead of ZT and resolve): ``do`` is
    "resolve" (a request is open: a search, a trap check, a question), "zargon_turn" (Zargon's phase and the
    monsters have not moved yet), "end_quest" (the quest is won or lost, hqgm.rules.ending; with ``outcome``)
    or "wait" (nothing for Zargon: a hero's turn, defenses to roll on the board,
    between quests), with ``why`` in a few words for the players. Requests come first: they arise during a
    hero's turn, and that hero waits on them."""
    saving = death_saves(state)
    if saving:
        return {"do": "wait", "why": f"the players decide whether to save {the(saving[0]['hero'], state)}"}
    over = state.get("questOver")
    if over and ends_alone(state):
        return {"do": "wait", "auto": "end_quest", "outcome": over["outcome"],
                "why": f"the server ends the quest by itself in a moment ({over['why']})"}
    if over and state.get("phase") != "armory":
        return {"do": "end_quest", "outcome": over["outcome"], "why": over["why"]}
    if waiting_question(state):
        return {"do": "wait", "auto": "answer", "why": "the server has Zargon answer a question by itself in a moment"}
    # A question nobody could answer keeps nobody waiting when the server plays the monsters (it stays open for "go").
    skip = state.get("phase") == "zargon" and state.get("autoZargon")
    open_ = [r for r in state.get("requests") or [] if not (skip and r["kind"] == "other")]
    if open_:
        r = open_[0]
        return {"do": "resolve", "why": f"{the(r['hero'], state)}'s {REQUEST_WORDS.get(r['kind'], r['kind'])} is waiting"}
    phase = state.get("phase")
    if phase == "armory":
        return {"do": "wait", "why": "between quests: the players shop at the armory and start the next quest from "
                                    "the board's quest book (load_quest only if they ask you to)"}
    if state.get("pending"):
        return {"do": "wait", "why": "the players roll Defend on the board first"}
    if phase == "zargon":
        if state.get("zargonDone"):
            return {"do": "wait", "why": "Zargon's turn is done; the next round starts on the board"}
        if state.get("autoZargon"):
            # ``auto`` names what the server is about to do by itself (plays_alone); for Claude it is a "wait".
            return {"do": "wait", "auto": "zargon_turn",
                    "why": 'the server plays the monsters by itself in a moment (Settings, Who plays Zargon: "The table")'}
        return {"do": "zargon_turn", "why": "it is Zargon's turn"}
    active = state.get("active")
    return {"do": "wait", "why": f"it is {the(active, state)}'s turn" if active else "nothing to do yet"}


def does_alone(state: GameState) -> str | None:
    """What the server should do for Zargon by itself now: "zargon_turn", "end_quest" (the players pressed End the
    quest, or it ends by itself: hqgm.rules.ending.ends_alone), "answer" (a question) or None. hqgm.auto_zargon does
    it. An old save may lack parts, so a state that cannot have anything to do is not looked into."""
    if not state.get("autoZargon") and state.get("ending") is None:
        return None
    return next_step(state).get("auto")


def board_notes(state: GameState) -> dict[str, bool]:
    """For the board's texts: whether the server plays the monsters in a moment, and whether a question is answered
    here or waits for "go" in Claude."""
    return {"zargonPlays": plays_alone(state), "zargonAnswers": answers_questions(state)}


def plays_alone(state: GameState) -> bool:
    """Is it Zargon's turn and the server's to play (the campaign's setting "Zargon plays by himself",
    ``autoZargon``)? hqgm.auto_zargon then plays it, and the board says so instead of asking for "go".
    The setting is read first: with it off, nothing else about the state matters (a very old save may lack parts)."""
    return bool(state.get("autoZargon")) and next_step(state).get("auto") == "zargon_turn"


# ----- acting -----

def zargon_turn(state: GameState, quest: Quest, actions: list[dict[str, Any]],
                narration: str, fx: dict[str, Any], set_ids: list[str] | None = None) -> dict[str, Any]:
    """Run Zargon's whole turn. ``actions`` = [{"monster", "to"?: [x, y], "attack"?: hero}], in order.

    Monsters not listed stay put and do not attack. Raises Illegal (naming the action) on the first
    illegal step; the caller then keeps the old state, so nothing is applied.
    Returns a summary of what happened for Claude to narrate.
    """
    _check_turn(state)
    if not isinstance(actions, list):
        raise Illegal('actions must be a list like [{"monster": "or2", "to": [8, 9], "attack": "elf"}].')
    turn = begin_turn(state, quest, fx, set_ids)
    for a in actions:
        turn.act(a)
    return turn.finish(narration)


def _check_turn(state: GameState) -> None:
    """Refuse a Zargon turn that is not due."""
    if state.get("phase") != "zargon":
        raise Illegal(f"It is not Zargon's turn (phase is {state.get('phase')!r}). Wait until the heroes end their turns.")
    if state.get("zargonDone"):
        raise Illegal("Zargon's turn is already done this round.")


def begin_turn(state: GameState, quest: Quest, fx: dict[str, Any], set_ids: list[str] | None = None) -> TurnInPlay:
    """Start Zargon's turn: the sleeping monsters try to wake before anything moves (M6 effects). Then call
    ``act`` once per monster that does something, and ``finish``. Raises Illegal when it is not his turn.
    ``set_ids``: the campaign's game sets, for the spells cast in the turn (issue #155)."""
    _check_turn(state)
    asleep = {mid for mid, m in (state.get("monsters") or {}).items() if not fx_.monster_wakes(state, m)}
    return TurnInPlay(state, quest, fx, blocked_squares(state, quest), asleep, set_ids=set_ids)


@dataclass
class TurnInPlay:
    """Zargon's turn in progress (:func:`begin_turn`): what it collects while the monsters act one by one."""

    state: GameState
    quest: Quest
    fx: dict[str, Any]
    blockers: set[str]
    asleep: set[str]                                              # the monsters that did not wake this turn
    seen: set[str] = field(default_factory=set)                   # the monsters that acted already
    events: list[dict[str, Any]] = field(default_factory=list)    # the board's animations, in order
    pending: list[dict[str, Any]] = field(default_factory=list)   # defenses the heroes roll
    results: list[dict[str, Any]] = field(default_factory=list)   # the summary for Claude
    last_roll: list[str] | None = None
    set_ids: list[str] | None = None                              # the campaign's game sets (issue #155)

    def can_act(self, mid: str) -> bool:
        """May this monster do anything this turn (awake, not missing the turn, not still a statue)? The same
        conditions :func:`_check_may_act` refuses on, for a caller that picks the actions itself."""
        m = self.state["monsters"][mid]
        return mid not in self.asleep and not _skips(self.state, m) and m.get("statue") != "asleep"

    def act(self, a: Any) -> None:
        """One monster's action: checked, then its move, its Dread spell and its attack, in that order."""
        state = self.state
        n = len(self.seen) + 1                     # every action that gets through adds one monster to ``seen``
        where = f"action {n}"
        mid = a.get("monster") if isinstance(a, dict) else None
        m = (state.get("monsters") or {}).get(str(mid))
        if not m or mid is None:
            on_board = ", ".join(state.get("monsters") or {}) or "none"
            raise Illegal(f"{where}: no monster {mid!r} on the board. On the board: {on_board}.")
        if mid in self.seen:
            raise Illegal(f"{where}: {mid} already acted this turn.")
        self.seen.add(mid)
        where = f"action {n} ({monster_name(m)} {mid})"
        to, target, spell = a.get("to"), a.get("attack"), a.get("cast")
        _check_may_act(state, m, mid in self.asleep, to, target, spell, where)
        steps = self.move(mid, m, to, where) if to is not None and list(to) != [m["x"], m["y"]] else 0
        res: dict[str, Any] = {"monster": mid, "to": [m["x"], m["y"]], "steps": steps}
        if m.get("statue") == "awake" and (steps or target or spell):
            del m["statue"]       # it has moved or attacked: from now on it can be harmed (Quests 5 and 11)
        if spell:
            res["cast"] = self.cast(mid, spell, where)
        if target:
            res.update(self.attack(mid, m, target, where))
        self.results.append(res)

    def move(self, mid: str, m: Monster, to: Any, where: str) -> int:
        """Move ``m`` to ``to`` if it can reach it this turn. Returns the squares it went."""
        state, quest = self.state, self.quest
        if not (isinstance(to, (list, tuple)) and len(to) == 2):
            raise Illegal(f'{where}: "to" must be [x, y].')
        reach = monster_reach(state, quest, mid, self.blockers)
        k = cell_key(int(to[0]), int(to[1]))
        if k not in reach:
            raise Illegal(f"{where}: cannot reach {to[0]},{to[1]} with Move {m['move']} (walls, closed doors, "
                          f"furniture and figures block). Call monster_options('{mid}') for the squares it can reach.")
        # The way it went, for the board to animate (3D board, phase 5). Only over squares the heroes have
        # explored, so the route gives nothing of the hidden map away; otherwise the board just hops it.
        route = monster_route(state, quest, mid, (int(to[0]), int(to[1])), self.blockers)
        known = explored(state)
        move_ev: dict[str, Any] = {"type": "move", "a": mref(m)}
        if route and (known is None or all(cell_key(x, y) in known for x, y in route)):
            move_ev["path"] = route
        m["x"], m["y"] = int(to[0]), int(to[1])
        move_ev["to"] = [m["x"], m["y"]]
        self.events.append(move_ev)
        return reach[k]

    def cast(self, mid: str, spell: Any, where: str) -> dict[str, Any]:
        """A Dread spell after the move (rulebook p.20: move then act). Casting first is cast_spell before
        zargon_turn."""
        if not isinstance(spell, dict) or not spell.get("spell"):
            raise Illegal(f'{where}: "cast" must be like {{"spell": "Fear", "target": "elf"}}.')
        out = cast_dread_spell(self.state, self.quest, mid, spell["spell"], spell.get("target"), self.fx,
                               direction=spell.get("direction"), adjacent_casters=int(spell.get("adjacent_casters") or 0),
                               item=spell.get("item"), in_turn=True, set_ids=self.set_ids)
        if out.get("needs_ruling"):
            raise Illegal(f"{where}: {out['needs_ruling']}")
        if out.get("questMonsters") is not None:
            raise Illegal(f"{where}: cast Escape with cast_spell, not inside zargon_turn.")
        ev = out.pop("fxEvent", None)
        if ev:
            self.events.append(ev)            # the spell's animation, after this monster's move (spells._spell_event)
        return out

    def attack(self, mid: str, m: Monster, target: str, where: str) -> dict[str, Any]:
        """``m`` attacks a hero or ally next to it. The dice are rolled now; a hit queues a defense roll for
        the players (``pending``). Returns what goes into this monster's result."""
        state = self.state
        ally = ally_target(state, target)
        h = state["heroes"].get(target) or ally
        if not h:
            raise Illegal(f"{where}: no hero or ally {target!r}.")
        if not h.get("alive", True):
            raise Illegal(f"{where}: {h['name'] if ally else the(target, state)} has already fallen.")
        if not ally and (why := fx_.stone_block(state, target)):
            raise Illegal(f"{where}: {why} Attack someone else or leave the attack out.")
        if not can_melee(state.get("doors") or {}, m["x"], m["y"], h["x"], h["y"]):
            raise Illegal(f"{where}: {h['name'] if ally else the(target, state)} at {h['x']},{h['y']} is not next to "
                          f"{m['x']},{m['y']} (or a wall or closed door is between them).")
        dread = 1 if fx_.has(h, "dreadlights") else 0                    # Dreadlights: +1 die
        roll = dice.roll_combat(monster_dice(state, m, m["attack"]) + dread)
        hits = sum(1 for f in roll if f == "skull")
        self.last_roll = roll
        d = {"k": "a", "id": target, "name": ally["name"], "x": h["x"], "y": h["y"]} if ally \
            else {"k": "h", "id": target, "x": h["x"], "y": h["y"]}
        ev = {"type": "mattack", "a": striker(m), "d": d, "atk": roll, "hits": hits}
        if hits:
            pid = f"{self.fx['id']}_{len(self.pending) + 1}"
            self.pending.append({"id": pid, "mid": mid, "hero": target, "hits": hits} | ({"ally": True} if ally else {}))
            ev["pid"] = pid
        self.events.append(ev)
        return {"attack": target, "roll": roll, "skulls": hits}

    def finish(self, narration: str) -> dict[str, Any]:
        """After the last monster: narration, the attack lines in the log, the queued defenses and the
        animations, then the turn ends. Returns the summary for Claude."""
        state, fx = self.state, self.fx
        # Tempest and similar last one Zargon turn.
        for m in (state.get("monsters") or {}).values():
            if _skips(state, m):
                del m["skipRound"]
        if narration:
            log(state, narration, True)
            speak(state, narration, fx["id"], fx["ts"])
        for r in self.results:
            if "attack" in r:
                n = r["skulls"]
                who = (state.get("allies") or {}).get(r["attack"], {}).get("name") or the(str(r["attack"]), state)
                log(state, f"{monster_name(state['monsters'][r['monster']])} attacks {who}: "
                           + (f"{n} skull{'' if n == 1 else 's'}." if n else "no skulls."), True)
        state["pending"] = (state.get("pending") or []) + self.pending
        if self.events:
            state["fx"] = {"id": fx["id"], "ts": fx["ts"], "ev": self.events}
        if self.last_roll is not None:
            state["dice"] = {"label": "Zargon attacks", "combat": self.last_roll, "mark": "skull"}
        state["zargonDone"] = True
        next_round = settle(state)
        return {"results": self.results,
                "defensesWaiting": [{"id": p["id"], "hero": p["hero"], "hits": p["hits"]} for p in self.pending],
                "nextRoundStarted": next_round}


def _check_may_act(state: GameState, m: Monster, asleep: bool, to: Any, target: Any, spell: Any, where: str) -> None:
    """Refuse what this monster may not do this turn: attack and cast both, act while it misses a turn, is
    asleep or is still a statue, or attack after casting a Dread spell this turn."""
    moves = bool(to and list(to) != [m["x"], m["y"]])
    if target and spell:
        raise Illegal(f"{where}: a monster attacks or casts a spell, not both.")
    if _skips(state, m) and (moves or target):
        raise Illegal(f"{where}: it misses this turn (skipRound {m['skipRound']}); leave it out or give no move or attack.")
    if asleep and (moves or target):
        raise Illegal(f"{where}: it is asleep and cannot move or attack; leave it out.")
    if m.get("statue") == "asleep" and (moves or target or spell):
        raise Illegal(f"{where}: it is still a stone statue and cannot act until the quest wakes it; leave it out.")
    if target and m.get("castRound") == state.get("round"):
        raise Illegal(f"{where}: it cast a Dread spell this turn instead of attacking (it may still move).")


def _card_deck(cards: dict[str, Any], name: str, deck: str | None) -> str:
    decks = [deck] if deck else [d for d, items in cards.items() if isinstance(items, list)]
    for d in decks:
        if any(c.get("name") == name for c in cards.get(d, [])):
            return d
    raise Illegal(f"No card named {name!r}{' in ' + deck if deck else ''}. Use lookup_card to find the exact name.")


def narrate(state: GameState, text: str, rev: int, now: int, cards: dict[str, Any],
            note: dict[str, Any] | None = None, card: dict[str, Any] | None = None) -> None:
    """Log line (Zargon voice), plus optionally a parchment note and/or a card shown big on the board.

    Every key of ``note`` / ``reveal`` is written, so nothing is left over from the previous one (deep merge
    keeps old keys; see reference section 3).
    """
    if not text and not note and not card:
        raise Illegal("Give text, a note or a card.")
    if text:
        log(state, text, True)
        speak(state, text, f"z{rev}", now)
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
# Fields every record of that kind needs: the rules read them without a default, so null may not clear them
# (issue #119: heroes.elf.body = null removed the Body and the next line failed with a KeyError).
REQUIRED_FIELDS = {"x", "y", "body", "maxBody", "mind", "maxMind", "attack", "defend", "move", "alive"}
# The least a number field may be. Body itself may go below 0 (it is kept between 0 and maxBody, and a monster at
# 0 or less is removed); a maximum of 0 Body is no figure at all.
LEAST = {"maxBody": 1, "mind": 0, "maxMind": 0, "attack": 0, "defend": 0, "gold": 0, "move": 0, "bonusAttack": 0,
         "rockSkin": 0, "poisonDamage": 0, "skipRound": 0}


def _check_square(state: GameState, quest: Quest, x: Any, y: Any, what: str) -> None:
    if not (isinstance(x, int) and isinstance(y, int) and in_bounds(x, y)):
        raise Illegal(f"{what}: {x},{y} is not on the board.")
    if cell_key(x, y) in blocked_squares(state, quest):
        raise Illegal(f"{what}: {x},{y} is rock, a blocked square or furniture.")


def gm_adjust(state: GameState, quest: Quest, patch: dict[str, Any], reason: str) -> list[str]:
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
        raise Illegal(f"Cannot adjust {', '.join(sorted(unknown))}. "
                      f"Allowed: heroes, monsters, allies, {', '.join(sorted(TOP_FIELDS))}.")
    for section in ("heroes", "monsters", "allies"):
        if patch.get(section) is not None and not isinstance(patch[section], dict):
            raise Illegal(f'{section} must be an object of ids, e.g. {{"{section}": {{"<id>": {{"body": 3}}}}}}.')
    if patch.get("doors") is not None and not isinstance(patch["doors"], dict):
        raise Illegal('doors must be an object of door keys, e.g. {"doors": {"H:3:18": "open"}}.')
    changed: list[str] = []
    changed += _adjust_allies(state, quest, patch.get("allies") or {})
    changed += _adjust_heroes(state, quest, patch.get("heroes") or {})
    changed += _adjust_monsters(state, quest, patch.get("monsters") or {})
    changed += _adjust_top(state, quest, patch)
    log(state, f"Zargon rules: {reason.strip()}", True)
    settle(state)
    return changed


def _check_fields(fields: Any, allowed: dict[str, type], what: str, fid: str) -> None:
    """Every field of a gm_adjust patch must be one ``allowed`` names, with a value of its type (or None,
    which removes the field, except a field in REQUIRED_FIELDS), and a number no less than LEAST allows.
    ``what`` is "Hero", "Monster" or "Ally" for the message.

    True and False are not numbers here, although Python counts them as int: Body True was stored as is
    (issue #119)."""
    if not isinstance(fields, dict):
        raise Illegal(f'{what} {fid} must be an object of fields, e.g. {{"body": 3}}.')
    for k, v in fields.items():
        if k not in allowed:
            raise Illegal(f"{what} field {k!r} cannot be adjusted. Allowed: {', '.join(allowed)}.")
        want = allowed[k]
        if v is None:
            if k in REQUIRED_FIELDS:
                raise Illegal(f"{what} {fid}.{k} cannot be cleared: give a value.")
            continue
        if not isinstance(v, want) or (want is int and isinstance(v, bool)):
            raise Illegal(f"{what} {fid}.{k} must be {'a whole number' if want is int else want.__name__}, not {v!r}.")
        if k in LEAST and isinstance(v, int) and v < LEAST[k]:
            raise Illegal(f"{what} {fid}.{k} must be at least {LEAST[k]}, not {v}.")


def _apply_fields(record: Any, fields: dict[str, Any]) -> None:
    """Write checked fields into a hero or monster record; None removes the field."""
    rd = cast(dict[str, Any], record)       # field names from the patch, checked by _check_fields
    for k, v in fields.items():
        if v is None:
            rd.pop(k, None)
        else:
            rd[k] = v


def _adjust_allies(state: GameState, quest: Quest, patch: dict[str, Any]) -> list[str]:
    changed = []
    for aid, fields in patch.items():
        a = (state.get("allies") or {}).get(aid)
        if a is None:
            raise Illegal(f"No ally {aid!r}. Allies appear with trigger_event (Quest 2's X).")
        _check_fields(fields, ALLY_FIELDS, "Ally", aid)
        if fields.get("escort") is not None and fields["escort"] not in state["heroes"]:
            raise Illegal(f"escort must be a hero: {', '.join(state['heroes'])}.")
        if "x" in fields or "y" in fields:
            _check_square(state, quest, fields.get("x", a["x"]), fields.get("y", a["y"]), f"ally {aid}")
        _apply_fields(a, fields)                # null removes a field, as for heroes (was stored as None)
        if "body" in fields:
            a["body"] = max(0, min(a["maxBody"], a["body"]))
            if "alive" not in fields:
                a["alive"] = a["body"] > 0
        changed.append(f"{aid}: {fields}")
    return changed


def _adjust_heroes(state: GameState, quest: Quest, patch: dict[str, Any]) -> list[str]:
    changed = []
    for hid, fields in patch.items():
        h = state["heroes"].get(hid)
        if h is None:
            raise Illegal(f"No hero {hid!r}. Heroes: {', '.join(state['heroes'])}.")
        _check_fields(fields, HERO_FIELDS, "Hero", hid)
        if "x" in fields or "y" in fields:
            _check_square(state, quest, fields.get("x", h["x"]), fields.get("y", h["y"]), f"hero {hid}")
        _apply_fields(h, fields)
        if "body" in fields:
            h["body"] = max(0, min(h["maxBody"], h["body"]))
            if "alive" not in fields:
                if h["body"] <= 0 and h.get("alive"):
                    fx_.fall(state, hid)            # the moment of death: the board offers the ways to save them
                h["alive"] = h["body"] > 0
        changed.append(f"{hid}: {fields}")
    return changed


def _adjust_monsters(state: GameState, quest: Quest, patch: dict[str, Any]) -> list[str]:
    changed = []
    for mid, fields in patch.items():
        m = (state.get("monsters") or {}).get(mid)
        if m is None:
            raise Illegal(f"No monster {mid!r} on the board (use place_monster to add one).")
        if isinstance(fields, dict) and fields.get("__delete__") is True:
            del state["monsters"][mid]
            state.setdefault("dead", []).append(mid)
            changed.append(f"{mid} removed")
            continue
        _check_fields(fields, MONSTER_FIELDS, "Monster", mid)
        if "x" in fields or "y" in fields:
            _check_square(state, quest, fields.get("x", m["x"]), fields.get("y", m["y"]), f"monster {mid}")
        _apply_fields(m, fields)
        if m["body"] <= 0:
            del state["monsters"][mid]
            state.setdefault("dead", []).append(mid)
            changed.append(f"{mid} destroyed")
        else:
            changed.append(f"{mid}: {fields}")
    return changed


def _adjust_top(state: GameState, quest: Quest, patch: dict[str, Any]) -> list[str]:
    """The top-level fields (TOP_FIELDS). Doors only open or close a door the quest has; a secret door set
    this way is found first."""
    changed = []
    secret_doors = {d["key"] for d in quest.get("secretDoors", [])}
    quest_doors = {d["key"] for d in quest.get("doors", [])} | secret_doors
    for k in TOP_FIELDS & set(patch):
        v = patch[k]
        if k == "doors":
            for key, st in v.items():
                if key not in quest_doors or st not in ("open", "closed"):
                    raise Illegal(f'doors: {key!r} must be a door of this quest set to "open" or "closed".')
                if key in secret_doors:
                    find_secret_door(state, key)        # Zargon reveals a secret door by hand: still stone
                state.setdefault("doors", {})[key] = st
        else:
            cast(dict[str, Any], state)[k] = v   # one of TOP_FIELDS
        changed.append(f"{k} set")
    return changed


def trigger_event(state: GameState, quest: Quest, letter: str, rev: int, now: int,
                  escort: str | None = None, fx: dict[str, Any] | None = None) -> dict[str, Any]:
    """Play a quest note's effects now (hqgm.rules.events), for a moment the quest leaves to Zargon or to
    replay one the server did not catch. ``escort``: the hero the note concerns (default: the hero whose turn
    it is), who moves an ally it adds (Quest 2: whoever opened Sir Ragnar's cell).

    Notes with a ``when`` play by themselves after the action that makes them true (events.check)."""
    note = (quest.get("notes") or {}).get(letter)
    if not note or not (note.get("kind") == "event" or note.get("do") is not None):
        playable = [k for k, n in (quest.get("notes") or {}).items() if n.get("kind") == "event" or n.get("do") is not None]
        raise Illegal(f"Note {letter!r} is not an event. Events in this quest: {', '.join(playable) or 'none'}.")
    if escort is not None and escort not in state["heroes"]:
        raise Illegal(f"escort must be a hero: {', '.join(state['heroes'])}.")
    hero = escort or (state.get("active") if state.get("phase") == "heroes" else None)
    out = events.play(state, quest, letter, hero, fx or {"id": f"z{rev}", "ts": now}, rev, now)
    # The older result shape, which Claude's instructions and the tests read.
    for e in out["effects"]:
        if e["do"] == "revealAll":
            out.update(revealed=e["revealed"], doorsOpened=e["doorsOpened"])
        elif e["do"] == "addAlly":
            out["ally"] = e["ally"]
    return out


def place_monster(state: GameState, quest: Quest, kind: str, at: list[int],
                  name: str | None = None, mid: str | None = None) -> Monster:
    """Put a monster on a free square, with the stats from its card (quest stats if the quest has that type)."""
    if not is_monster_type(kind):
        raise Illegal(f"Unknown monster type {kind!r}. Types: {', '.join(monster_types())}.")
    if not (isinstance(at, (list, tuple)) and len(at) == 2):
        raise Illegal('"at" must be [x, y].')
    x, y = int(at[0]), int(at[1])
    _check_square(state, quest, x, y, "place_monster")
    if cell_key(x, y) in occupied(state):
        raise Illegal(f"{x},{y} is taken by another figure.")
    used = set(state.get("monsters") or {}) | set(state.get("dead") or []) | {m["id"] for m in quest.get("monsters", [])}
    if mid is None:
        n = 1
        while f"wm{n}" in used:
            n += 1
        mid = f"wm{n}"
    elif mid in used:
        raise Illegal(f"Monster id {mid!r} is already used.")
    m = new_monster(kind, mid, x, y, name)
    state.setdefault("monsters", {})[mid] = m
    state.setdefault("seenM", []).append(mid)
    log(state, f"{monster_name(m)} appears!", True)
    return m
