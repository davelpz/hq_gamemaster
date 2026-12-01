"""Card data from data/cards.json, loaded once. Card text and the few fields the rules need.

What it owns: reading the file and simple lookups (by name, by deck, a spell's school, a treasure card's
type), card properties the rules ask for (:func:`flag`: ``passive`` artifacts that work while carried,
``rusts`` for the metal swords the Rust spell destroys, ``atDeath`` for the healing spells a fallen hero may
cast), and one name normalisation (:func:`norm`). What it does not own: what a card does (the handler
registries in hqgm.rules.spells and items, and hqgm.rules.search).

Card names in game/state are the display names exactly as in cards.json, curly apostrophes included
("Wizard’s Cloak"). Lookups accept either apostrophe, so a name typed by Claude or a player still matches.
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


def norm(name: str) -> str:
    """A card name for comparing: curly apostrophes and quotes made straight ("Wizard’s Cloak" and
    "Wizard's Cloak" are the same card)."""
    return name.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"').strip()


def find(name: str, deck: str | None = None) -> dict[str, Any] | None:
    """First card with this name (in ``deck`` if given), apostrophes either way."""
    key = norm(name)
    for d in ([deck] if deck else DECKS):
        for c in all_cards().get(d, []):
            if norm(c.get("name", "")) == key:
                return dict(c, deck=d)
    return None


def flag(name: str | None, prop: str, deck: str | None = None) -> bool:
    """Is this card's ``prop`` set in cards.json (``passive``, ``rusts``, ``atDeath``)? False for no card."""
    c = find(name, deck) if name else None
    return bool(c and c.get(prop))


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
