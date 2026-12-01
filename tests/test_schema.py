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
Q1 = json.loads((ROOT / "data" / "quests" / "quest1.json").read_text(encoding="utf-8"))
Q2 = json.loads((ROOT / "data" / "quests" / "quest2.json").read_text(encoding="utf-8"))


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
    letter = next(k for k, n in Q2["notes"].items() if n.get("ally"))
    add_ally(s, Q2["notes"][letter]["ally"], "barbarian")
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
