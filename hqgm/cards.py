"""Card data from data/cards.json, loaded once. Card text and the few fields the rules need.

What it owns: reading the file and simple lookups (by name, by deck, a spell's school, a treasure card's
type). What it does not own: what a card does (hqgm.rules.spells, items, search).
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

CARDS_FILE = Path(__file__).resolve().parent.parent / "data" / "cards.json"
DECKS = ("treasure", "spells", "dreadSpells", "armory", "artifacts")
# The game in play: the 2021 base game until it is complete (Dave, 24 Nov 2026). Expansion cards (2022 and
# later) stay in cards.json for M9 but are not sold in the armory. Add years here when an expansion joins.
EDITIONS = {2021}


def in_play(card: dict[str, Any]) -> bool:
    """Is this printing part of the editions being played?"""
    return int(card.get("year") or 2021) in EDITIONS


@lru_cache(maxsize=1)
def all_cards() -> dict[str, Any]:
    return json.loads(CARDS_FILE.read_text(encoding="utf-8"))


def find(name: str, deck: str | None = None) -> dict[str, Any] | None:
    """First card with this exact name (in ``deck`` if given)."""
    for d in ([deck] if deck else DECKS):
        for c in all_cards().get(d, []):
            if c.get("name") == name:
                return dict(c, deck=d)
    return None


def names(deck: str) -> list[str]:
    seen: list[str] = []
    for c in all_cards().get(deck, []):
        if c["name"] not in seen:
            seen.append(c["name"])
    return seen


def treasure_type(card_name: str) -> str | None:
    """gold, potion, hazard or wandering_monster. Accepts the deck's "Hazard! (pit)" style names."""
    c = find(card_name.split(" (")[0], "treasure")
    return c.get("type") if c else None


def treasure_gold(card_name: str) -> int:
    c = find(card_name, "treasure")
    return int((c or {}).get("gold") or 0)
