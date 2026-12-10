"""The TypedDicts in hqgm/rules/schema.py match what the code builds (issue #10).

TypedDicts are not checked at run time, so a field the code adds but the schema does not declare would
only be caught where mypy sees a literal key. These walk real documents, including a whole golden game,
and check every key is declared.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, get_type_hints

from hqgm.rules import campaign as camp
from hqgm.rules import schema
from hqgm.rules.allies import add_ally
from hqgm.rules.intents import new_game

ROOT = Path(__file__).resolve().parent.parent
Q1 = json.loads((ROOT / "data" / "quests" / "base" / "quest1.json").read_text(encoding="utf-8"))
Q2 = json.loads((ROOT / "data" / "quests" / "base" / "quest2.json").read_text(encoding="utf-8"))


def keys(td: Any) -> set[str]:
    return set(get_type_hints(td))


def undeclared(state: dict[str, Any]) -> list[str]:
    """Every key in ``state`` and its hero, monster, ally, turn and trap records that the schema lacks."""
    out = [f"state.{k}" for k in set(state) - keys(schema.GameState)]
    for kind, td in (("heroes", schema.Hero), ("monsters", schema.Monster), ("allies", schema.Ally),
                     ("traps", schema.Trap)):
        for rid, rec in (state.get(kind) or {}).items():
            out += [f"{kind}.{rid}.{k}" for k in set(rec) - keys(td)]
    out += [f"turn.{k}" for k in set(state.get("turn") or {}) - keys(schema.Turn)]
    out += [f"board.{k}" for k in set(state.get("board") or {}) - keys(schema.PublicBoard)]
    return out


def test_a_new_game_uses_only_declared_keys():
    s = new_game(Q1)
    assert undeclared(s) == []


def test_a_campaign_quest_uses_only_declared_keys():
    s = new_game(Q2)
    c = camp.new_campaign()
    camp.apply_to_state(s, Q2, c)
    add_ally(s, next(e["ally"] for e in Q2["notes"]["X"]["do"] if e["do"] == "addAlly"), "barbarian")
    assert undeclared(s) == []
    assert set(c) <= keys(schema.Campaign)
    for ch in c["heroes"].values():
        assert set(ch) <= keys(schema.CampaignHero)


def test_every_state_in_the_golden_game_uses_only_declared_keys():
    """The recorded Quest 1 game (tests/golden): moves, fights, searches and Zargon's turns."""
    game = json.loads((ROOT / "tests" / "golden" / "game1.json").read_text(encoding="utf-8"))
    seen: set[str] = set()
    for rec in [game["initial"]] + [r.get("after") or r.get("state") or {} for r in game["records"]]:
        seen.update(undeclared(rec))
    assert seen == set()


# ----- the quest map (issue #74) -----

def quest_undeclared(q: dict[str, Any]) -> list[str]:
    """Every key in a quest file, and in its doors, furniture, monsters, traps, notes, rewards, win conditions
    and quest items, that the Quest TypedDicts lack. (Effects in a ``do`` list are open dicts: events.py owns
    their fields and hqgm.quests checks them.)"""
    out = [f"quest.{k}" for k in set(q) - keys(schema.Quest)]
    for group, td in (("doors", schema.Door), ("secretDoors", schema.Door), ("blocked", schema.Blocked),
                      ("furniture", schema.QuestFurniture), ("monsters", schema.QuestMonster),
                      ("traps", schema.QuestTrap)):
        for rec in q.get(group) or []:
            out += [f"{group}.{rec.get('id') or rec.get('key') or rec.get('x')}.{k}" for k in set(rec) - keys(td)]
    for letter, note in (q.get("notes") or {}).items():
        out += [f"notes.{letter}.{k}" for k in set(note) - keys(schema.Note)]
        for part, td in (("when", schema.Condition), ("requires", schema.Condition), ("trap", schema.NoteTrap)):
            out += [f"notes.{letter}.{part}.{k}" for k in set(note.get(part) or {}) - keys(td)]
    for kind, td in (("reward", schema.Reward), ("win", schema.WinCondition)):
        raw = q.get(kind) or []
        for i, rec in enumerate(raw if isinstance(raw, list) else [raw]):
            out += [f"{kind}[{i}].{k}" for k in set(rec) - keys(td)]
            if isinstance(rec.get("when"), dict):
                out += [f"{kind}[{i}].when.{k}" for k in set(rec["when"]) - keys(schema.Condition)]
            out += [f"{kind}[{i}].carrying.{k}" for k in set(rec.get("carrying") or {}) - keys(schema.Carrying)]
    for name, item in (q.get("questItems") or {}).items():
        out += [f"questItems.{name}.{k}" for k in set(item) - keys(schema.QuestItem)]
    return out


def test_every_quest_file_uses_only_declared_keys():
    """A field added to a quest file must be added to the Quest TypedDict too (and to hqgm.quests' checks)."""
    files = sorted((ROOT / "data" / "quests" / "base").glob("quest*.json"))
    assert files
    bad = {f.name: quest_undeclared(json.loads(f.read_text(encoding="utf-8"))) for f in files}
    assert {k: v for k, v in bad.items() if v} == {}


def test_an_undeclared_quest_field_is_caught():
    assert quest_undeclared({**Q1, "wanderng": "orc"}) == ["quest.wanderng"]
    assert quest_undeclared({**Q1, "notes": {"A": {"txt": "typo"}}}) == ["notes.A.txt"]
