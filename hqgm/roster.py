"""Heroes and monsters as data: data/heroes.json and data/monsters.json, loaded once (issues #1 and #2).

What it owns: reading the two files and simple lookups. A hero's character card (label, token, starting
Body, Mind, Attack, Defend and weapon, spell schools, abilities such as disarming traps) and the default
party; a monster type's stat card, display name, token letters and tags (``undead``). Adding a hero or a
monster type is a data change: no rules code names one.

What it does not own: what the numbers mean in play (hqgm.rules), the printed board (hqgm.board), cards
(hqgm.cards), which set a hero or monster type comes from (hqgm.sets), and who is in the current party (the
campaign's ``party``, hqgm.rules.campaign).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import sets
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

def default_party(set_ids: list[str] | None = None) -> list[str]:
    """The heroes a new campaign starts with, in turn order: the first four heroes of ``set_ids`` (default: the
    base game's Barbarian, Dwarf, Elf and Wizard). A party is 1 to 4 different heroes (Dave, 9 Dec 2026)."""
    return [h for h in sets.heroes(set_ids or [sets.BASE]) if h in _heroes()][:4]


def hero(hid: str) -> dict[str, Any]:
    """A hero's character card. Raises KeyError for an unknown id."""
    return _heroes()[hid]


def hero_label(hid: str | None) -> str:
    """"Barbarian" for "barbarian"; an unknown id (an ally such as "ragnar") comes back as is."""
    h = _heroes().get(hid or "")
    return h["label"] if h else (hid or "")


def hero_ids() -> list[str]:
    """Every hero id of every set, in file order (a name may not be one of their types: rules.campaign)."""
    return list(_heroes())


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


def monster_abbr(kind: str) -> str:
    """A monster type's short name as printed ("Or", "DW"); its lower case starts the type's ids in a quest file
    ("or1", "dw2"), which the quest editor follows for a new monster."""
    return str(_monsters()[kind]["abbr"])


SWINGS = ("chop", "slash", "thrust")   # how a figure strikes on the 3D board (issue #195): data, not rules


def monster_swing(kind: str | None) -> str | None:
    """How a monster type strikes on the 3D board ("chop", "slash" or "thrust", data/monsters.json ``swing``);
    None when it has none (the board then slashes). A look only: no rule reads it."""
    swing = (_monsters().get(kind or "") or {}).get("swing")
    return swing if swing in SWINGS else None


def monster_type_name(kind: str) -> str:
    """"Dread Warrior" for "dread_warrior"; an unknown type comes back as is."""
    m = _monsters().get(kind)
    return m["name"] if m else kind


def monster_name(m: Mapping[str, Any]) -> str:
    """A monster on the board: its own name if the quest gave it one (Verag), else its type's name, with its number
    when there are more of its kind ("Goblin 2", issue #180: hqgm.rules.figures.number_monsters)."""
    if m.get("name"):
        return str(m["name"])
    kind = monster_type_name(m.get("t") or "monster")
    return f"{kind} {m['n']}" if m.get("n") else kind


def the_monster(m: Mapping[str, Any]) -> str:
    """A monster in the middle of a sentence: "Balur" for one with a name of its own, "the Orc" for one without,
    "Goblin 2" for a numbered one, and "the Witch Lord" for one whose name is a title (``titled`` in the quest file)."""
    name = monster_name(m)
    if m.get("n") and not m.get("name"):
        return name
    return name if m.get("name") and not m.get("titled") else f"the {name}"


def The_monster(m: Mapping[str, Any]) -> str:  # noqa: N802 (reads as the sentence it starts, like figures.The)
    """A monster at the start of a sentence: "Balur", "The Orc", "The Witch Lord"."""
    text = the_monster(m)
    return text[0].upper() + text[1:]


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


@lru_cache(maxsize=1)
def _tags() -> dict[str, dict[str, str]]:
    data = json.loads((DATA / "monsters.json").read_text(encoding="utf-8"))
    return dict(data["tags"])


def monster_about(kind: str) -> list[dict[str, str]]:
    """What a monster type's tags mean for the players, for its card on the board: [{label, note}] (data/monsters.json
    ``tags``). A tag without an entry there (``orc``) is for the rules only and says nothing."""
    return [dict(_tags()[t]) for t in _monsters()[kind].get("tags") or [] if t in _tags()]


# ----- for the board -----

def public_catalog() -> dict[str, Any]:
    """What the board needs to draw and label figures (/api/roster): no rules numbers it could misuse beyond
    what the cards print, nothing secret."""
    return {
        "heroes": {hid: {k: h.get(k) for k in ("label", "init", "color", "role", "spellSchools", "abilities")}
                   for hid, h in _heroes().items()},
        "monsters": {mid: {"name": m["name"], "abbr": m["abbr"], "about": monster_about(mid)} for mid, m in _monsters().items()},
    }
