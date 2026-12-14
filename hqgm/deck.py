"""Treasure deck helpers.

The deck document lives at ``zargon/deck`` and keeps the format the artifact used:

    {"quest": 1, "note": "...", "remaining": {"Gold!": 4, ...}, "drawn": [{"round": 3, "hero": "elf", "card": "Gold!"}]}

Gold, jewels, gems and potions leave the deck when drawn. Hazards and wandering monsters go back in.
The board watches ``drawn`` and flips up every new entry by itself.

The deck is content (issue #122): the Treasure cards of the campaign's sets in data/cards.json, each with its
``count`` and ``returnsToDeck``. Two cards that share a name (the 2021 Hazard! cards, told apart by their art) have
a ``variant`` and are named "Hazard! (pit)" and "Hazard! (arrow)" in the deck (:func:`deck_name`).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from . import cards, dice
from . import sets as setsmod


def deck_name(card: dict[str, Any]) -> str:
    """A Treasure card's name in zargon/deck: its name, with its variant in brackets when it has one."""
    return f"{card['name']} ({card['variant']})" if card.get("variant") else str(card["name"])


def treasure_cards(set_ids: Iterable[str] | None = None) -> list[dict[str, Any]]:
    """The Treasure cards of these sets (default: the base game), from data/cards.json."""
    ids = list(set_ids) if set_ids is not None else [setsmod.BASE]
    return [c for c in cards.all_cards().get("treasure", []) if cards.in_play(c, ids)]


def full_deck(set_ids: Iterable[str] | None = None) -> dict[str, int]:
    """The whole Treasure deck of these sets: deck name -> how many (the base game: 24 cards)."""
    out: dict[str, int] = {}
    for c in treasure_cards(set_ids):
        out[deck_name(c)] = out.get(deck_name(c), 0) + int(c.get("count", 1))
    return out


def card_of(name: str) -> dict[str, Any] | None:
    """The card a deck name stands for ("Hazard! (pit)" -> the pit Hazard!), from any set."""
    return next((c for c in cards.all_cards().get("treasure", []) if deck_name(c) == name), None)


def returns_to_deck(name: str) -> bool:
    """Does this card go back into the deck when drawn (hazards, wandering monsters)?"""
    return bool((card_of(name) or {}).get("returnsToDeck"))

DECK_NOTE = ("Treasure cards still in the deck. Shuffle and draw at random each search. "
             "Gold and potions leave; hazards and wandering monsters go back in.")


def new_deck(quest: int, minus: dict[str, int] | None = None, set_ids: Iterable[str] | None = None) -> dict[str, Any]:
    """A full deck for ``quest`` from the cards of ``set_ids`` (the campaign's sets, hqgm.sets.enabled; default the
    base game), less any cards the heroes carry over (for example potions)."""
    remaining = full_deck(set_ids)
    for name, n in (minus or {}).items():
        if name in remaining:
            remaining[name] = max(0, remaining[name] - n)
    return {"quest": quest, "note": DECK_NOTE, "remaining": remaining, "drawn": []}


def draw(deck: dict[str, Any], hero: str, round_no: int) -> tuple[str, dict[str, Any]]:
    """Draw one card at random. Returns (card name, patch for the deck document).

    Raises ValueError when the deck is empty.
    """
    pool = [name for name, n in deck.get("remaining", {}).items() for _ in range(n)]
    if not pool:
        raise ValueError("the treasure deck is empty")
    card = dice.choice(pool)
    remaining = dict(deck["remaining"])
    if not returns_to_deck(card):
        remaining[card] -= 1
    drawn = list(deck.get("drawn", [])) + [{"round": round_no, "hero": hero, "card": card}]
    return card, {"remaining": remaining, "drawn": drawn}
