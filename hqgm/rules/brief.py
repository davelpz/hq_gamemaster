"""What Claude is told when he speaks as Zargon, and what his answer may do (issue #105, step 2).

The server moves the monsters (hqgm.rules.tactics); Claude gives Zargon his words, his grudge, a wish for a Dread
spell and his memory, in one answer a turn. This module owns both ends of that, as pure functions over plain dicts:

* :func:`brief`: the report he gets, as text. Only what the players can see on the board goes in, so nothing he
  says can give away a hidden room, a note or a trap. He never needs to be told to keep a secret he was not told.
* :data:`SCHEMA` and :func:`check_answer`: the shape of his answer, and the parts of it that make sense on this
  board. Anything else (a hero who is dead, a spell the monster does not have) is dropped, never an error.
* :func:`remember`: his notebook, the stored document ``zargon/memory``, after an answer. It belongs to the campaign,
  survives from quest to quest and is capped. It never goes to a browser (hqgm.server.BROWSER_READABLE).
* :func:`big_news`: what is worth a word at once, between his turns: a hero falls, a named monster dies.

What it does not own: his character (data/zargon_character.md), the request itself (hqgm.mind), when he is asked
(hqgm.zargon_voice), or the rules: the spell he wishes for is cast only if hqgm.rules.tactics finds it worth casting.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .. import cards
from ..roster import hero_label, monster_name, monster_type_name
from . import effects as fx_
from .figures import can_see, label
from .schema import GameState, Monster, Quest, ZargonMemory
from .zargon import spells_left

NEWS_LINES = 40         # log lines in a report: about two rounds
MEMORY_WORDS = 400      # his notebook's size; past it the oldest notes go
NOTE_WORDS = 40         # one note
NOTES_A_TURN = 2
LINES_KEPT = 8          # his own last lines, so he does not repeat himself
LINE_CHARS = 320        # a line longer than this is cut at a sentence: somebody has to sit through it

# His answer as JSON. Flat, every field always there and "" for none: the schema never changes with the board, so the
# API compiles it once, and no part of it can be a shape the code does not expect.
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "line": {"type": "string", "description": "What Zargon says aloud."},
        "grudge": {"type": "string", "description": "A hero id, or empty."},
        "caster": {"type": "string", "description": "A monster id, or empty."},
        "spell": {"type": "string", "description": "One of that monster's spells left, or empty."},
        "target": {"type": "string", "description": "A hero id, or empty."},
        "remember": {"type": "array", "items": {"type": "string"}, "description": "New notes, at most two."},
        "forget": {"type": "array", "items": {"type": "integer"}, "description": "Numbers of notes to drop."},
    },
    "required": ["line", "grudge", "caster", "spell", "target", "remember", "forget"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class Wish:
    """The Dread spell he would like cast: hqgm.rules.tactics tries it first."""
    monster: str
    spell: str
    target: str | None


@dataclass(frozen=True)
class Answer:
    """His answer with everything that cannot be used taken out."""
    line: str = ""
    grudge: str | None = None
    wish: Wish | None = None
    remember: list[str] = field(default_factory=list)
    forget: list[str] = field(default_factory=list)       # the notes themselves, not their numbers


# ----- the report -----

def brief(state: GameState, quest: Quest, memory: ZargonMemory, news: str = "") -> str:
    """The report for one answer. ``news``: what just happened, when he is asked between his turns
    (:func:`big_news`); empty for his turn."""
    board = state.get("board") or {}
    parts = [f"# Quest {state.get('quest')}: {board.get('name') or 'unnamed'}, round {state.get('round')}",
             f"The heroes' goal: {board.get('goal') or 'unknown'}",
             "## Heroes\n" + "\n".join(_hero_line(state, hid) for hid in state["heroes"]),
             "## Your monsters on the board\n" + ("\n".join(_monster_lines(state, quest)) or "None."),
             "## What just happened, oldest first\n" + "\n".join(_news(state)),
             "## Your notes\n" + _notes(memory)]
    if news:
        parts.append(f"## Now\nIt is not your turn yet, but this cannot pass without a word from you: {news} "
                     "Say one line about it. Leave caster, spell and target empty.")
    else:
        parts.append("## Now\nIt is your turn. Speak, and then your monsters move.")
    return "\n\n".join(parts)


def _hero_line(state: GameState, hid: str) -> str:
    h = state["heroes"][hid]
    who = label(hid, state)
    kind = hero_label(hid)
    text = f"- {who}" + (f" the {kind}" if who != kind else "") + f" (id {hid}): "
    if h.get("escaped"):
        return text + "got away by the stairs"
    if not h.get("alive", True):
        return text + "fallen"
    text += f"Body {h['body']} of {h['maxBody']}"
    spells = sorted({str(e.get("src")) for e in fx_.effects(h) if e.get("src")})
    return text + (f", under {', '.join(spells)}" if spells else "")


def _monster_lines(state: GameState, quest: Quest) -> list[str]:
    """The named ones and the spellcasters one by one, the rest counted: "3 Orcs" says all there is to say."""
    lines: list[str] = []
    crowd: dict[str, int] = {}
    for mid, m in (state.get("monsters") or {}).items():
        spells = _castable(state, mid)
        if not m.get("name") and not spells:
            kind = monster_type_name(m["t"])
            crowd[kind] = crowd.get(kind, 0) + 1
            continue
        text = f"- {monster_name(m)} (id {mid}, {monster_type_name(m['t'])}): Body {m['body']} of {m.get('maxBody', m['body'])}"
        if spells:
            seen = _in_sight(state, quest, m)
            text += f"; spells left: {', '.join(spells)}; sees {', '.join(seen) or 'no hero'}"
        lines.append(text)
    return lines + [f"- {n} x {kind}" for kind, n in crowd.items()]


def _castable(state: GameState, mid: str) -> list[str]:
    """The spells he may wish for: those left, without the ones a monster keeps for its own escape."""
    return [s for s in spells_left(state, mid) if not cards.flag(s, "flees", "dreadSpells")]


def _in_sight(state: GameState, quest: Quest, m: Monster) -> list[str]:
    return [hid for hid, h in state["heroes"].items()
            if h.get("alive", True) and can_see(state, quest, (m["x"], m["y"]), (h["x"], h["y"]))]


def _news(state: GameState) -> list[str]:
    """The game log of this round and the last, which the players read too. His own lines are in it."""
    since = int(state.get("round") or 1) - 1
    return [f"- {e['m']}" for e in state.get("log") or [] if int(e.get("r") or 0) >= since][-NEWS_LINES:] or ["- Nothing yet."]


def _notes(memory: ZargonMemory) -> str:
    notes = memory.get("notes") or []
    text = "\n".join(f"{n}. {note}" for n, note in enumerate(notes, 1)) or "None yet: these heroes are new to you."
    if memory.get("grudge"):
        text += f"\n\nYour grudge since last turn: {memory['grudge']}"
    if memory.get("lines"):
        text += "\n\nThe last things you said, oldest first:\n" + "\n".join(f"- {line}" for line in memory["lines"])
    return text


# ----- his answer -----

def check_answer(state: GameState, raw: Any, memory: ZargonMemory) -> Answer:
    """What can be used of ``raw``, the JSON Claude sent. Never raises: the turn goes on whatever he says."""
    if not isinstance(raw, dict):
        return Answer()
    grudge = _living(state, raw.get("grudge"))
    caster, spell = raw.get("caster"), raw.get("spell")
    wish = None
    if isinstance(caster, str) and caster in (state.get("monsters") or {}) and isinstance(spell, str):
        known = next((s for s in _castable(state, caster) if cards.norm(s).casefold() == cards.norm(spell).casefold()), None)
        if known:
            wish = Wish(caster, known, _living(state, raw.get("target")))
    remember = [_short(n) for n in raw.get("remember") or [] if isinstance(n, str) and n.strip()][:NOTES_A_TURN]
    # The numbers are those of the report he was sent (``memory``). The notebook may change before this answer is noted
    # down, so from here on a note is named by its text.
    notes = memory.get("notes") or []
    forget = [notes[n - 1] for n in raw.get("forget") or [] if type(n) is int and 1 <= n <= len(notes)]
    return Answer(_spoken(raw.get("line")), grudge, wish, remember, forget)


def _living(state: GameState, hid: Any) -> str | None:
    h = state["heroes"].get(hid) if isinstance(hid, str) else None
    return hid if h and h.get("alive", True) else None


def _short(note: str) -> str:
    return " ".join(note.split()[:NOTE_WORDS])


def _spoken(line: Any) -> str:
    """His line, fit to be read aloud and shown: one paragraph, no dashes (the voice trips over them, and the
    table's texts have none), not endless."""
    if not isinstance(line, str):
        return ""
    text = re.sub(r"\s*[\u2013\u2014]\s*", ", ", " ".join(line.split())).strip('"\u201c\u201d ')
    if len(text) <= LINE_CHARS:
        return text
    cut = text[:LINE_CHARS]
    end = max(cut.rfind(c) for c in ".!?")
    return cut[:end + 1] if end > 0 else cut.rsplit(" ", 1)[0] + "."


# ----- his notebook -----

def remember(memory: ZargonMemory, answer: Answer) -> ZargonMemory:
    """The notebook after ``answer``: notes dropped and added, his line, his grudge. A new dict; what he spent
    (``calls``, ``cost``) is kept as it was."""
    notes = [n for n in memory.get("notes") or [] if n not in answer.forget]
    notes += [n for n in answer.remember if n not in notes]
    while len(notes) > 1 and sum(len(n.split()) for n in notes) > MEMORY_WORDS:
        notes.pop(0)
    new: ZargonMemory = {**memory, "notes": notes, "grudge": answer.grudge}
    if answer.line:
        new["lines"] = [*(memory.get("lines") or []), answer.line][-LINES_KEPT:]
    return new


# ----- between his turns -----

def big_news(before: GameState, after: GameState) -> str:
    """What happened from one game/state to the next that he cannot let pass, in a sentence, or "". Both states must be
    of the same quest."""
    fell = [label(hid, after) for hid, h in after["heroes"].items()
            if not h.get("alive", True) and not h.get("escaped") and (before["heroes"].get(hid) or {}).get("alive", True)]
    dead = set(after.get("dead") or []) - set(before.get("dead") or [])
    slain = [monster_name(m) for mid, m in (before.get("monsters") or {}).items() if mid in dead and m.get("name")]
    news = []
    if fell:
        news.append(f"{' and '.join(fell)} just fell.")
    if slain:
        news.append(f"The heroes just destroyed {' and '.join(slain)}, one of your own.")
    return " ".join(news)
