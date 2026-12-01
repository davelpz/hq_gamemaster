"""Heroes and monsters as data: data/heroes.json and data/monsters.json, loaded once (issues #1 and #2).

What it owns: reading the two files and simple lookups. A hero's character card (label, token, starting
Body, Mind, Attack, Defend and weapon, spell schools, abilities such as disarming traps) and the default
party; a monster type's stat card, display name, token letters and tags (``undead``). Adding a hero or a
monster type is a data change: no rules code names one.

What it does not own: what the numbers mean in play (hqgm.rules), the printed board (hqgm.board), cards
(hqgm.cards), and who is in the current party (the campaign's ``party``, hqgm.rules.campaign).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

from .cards import EDITIONS
from .rules.schema import Monster

DATA = Path(__file__).resolve().parent.parent / "data"
# The fields of a hero card the rules read (the rest is for the board).
STAT_KEYS = ("attack", "defend", "body", "mind")


@lru_cache(maxsize=1)
def _heroes() -> dict[str, dict[str, Any]]:
    data = json.loads((DATA / "heroes.json").read_text(encoding="utf-8"))
    return {h["id"]: h for h in data["heroes"]}


@lru_cache(maxsize=1)
def _monsters() -> dict[str, dict[str, Any]]:
    data = json.loads((DATA / "monsters.json").read_text(encoding="utf-8"))
    return {m["id"]: m for m in data["monsters"]}


# ----- heroes -----

def hero_ids() -> list[str]:
    """Every hero in heroes.json, in turn order."""
    return list(_heroes())


def default_party() -> list[str]:
    """The heroes a new campaign starts with, in turn order: every hero whose year is in play."""
    return [hid for hid, h in _heroes().items() if int(h.get("year") or 2021) in EDITIONS]


def hero(hid: str) -> dict[str, Any]:
    """A hero's character card. Raises KeyError for an unknown id."""
    return _heroes()[hid]


def hero_label(hid: str | None) -> str:
    """"Barbarian" for "barbarian"; an unknown id (an ally such as "ragnar") comes back as is."""
    h = _heroes().get(hid or "")
    return h["label"] if h else (hid or "")


def spell_schools(hid: str) -> list[str]:
    """The Spell card schools a hero draws from; empty for a hero who casts no spells."""
    h = _heroes().get(hid)
    return list(h.get("spellSchools") or []) if h else []


def has_ability(hid: str, ability: str) -> bool:
    """Does the hero's card give them this rule (``disarm``)?"""
    h = _heroes().get(hid)
    return h is not None and ability in (h.get("abilities") or [])


# ----- monsters -----

def monster_types() -> list[str]:
    return list(_monsters())


def is_monster_type(kind: str | None) -> bool:
    return (kind or "") in _monsters()


def monster_stats(kind: str) -> dict[str, int]:
    """move, attack, defend, body and mind from the monster's stat card. Raises KeyError for an unknown type."""
    m = _monsters()[kind]
    return {k: int(m[k]) for k in ("move", "attack", "defend", "body", "mind")}


def monster_type_name(kind: str) -> str:
    """"Dread Warrior" for "dread_warrior"; an unknown type comes back as is."""
    m = _monsters().get(kind)
    return m["name"] if m else kind


def monster_name(m: Mapping[str, Any]) -> str:
    """A monster on the board: its own name if the quest gave it one (Verag), else its type's name."""
    return m.get("name") or monster_type_name(m.get("t") or "monster")


def new_monster(kind: str, mid: str, x: int, y: int, name: str | None = None) -> Monster:
    """A game/state monster record from its stat card, for monsters the quest map does not hold (wandering
    monsters, summons, place_monster). Raises KeyError for an unknown type."""
    st = monster_stats(kind)
    return {"id": mid, "t": kind, "x": x, "y": y, "name": name, "body": st["body"], "maxBody": st["body"],
            "attack": st["attack"], "defend": st["defend"], "move": st["move"], "mind": st["mind"]}


def has_tag(kind: str | None, tag: str) -> bool:
    """Is this monster type tagged ``tag`` (``undead``)?"""
    m = _monsters().get(kind or "")
    return m is not None and tag in (m.get("tags") or [])


# ----- for the board -----

def public_catalog() -> dict[str, Any]:
    """What the board needs to draw and label figures (/api/roster): no rules numbers it could misuse beyond
    what the cards print, nothing secret."""
    return {
        "heroes": {hid: {k: h.get(k) for k in ("label", "init", "color", "role", "spellSchools", "abilities")}
                   for hid, h in _heroes().items()},
        "monsters": {mid: {"name": m["name"], "abbr": m["abbr"]} for mid, m in _monsters().items()},
    }
