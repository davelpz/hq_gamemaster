"""Treasure deck helpers.

The deck document lives at ``zargon/deck`` and keeps the format the artifact used:

    {"quest": 1, "note": "...", "remaining": {"Gold!": 4, ...}, "drawn": [{"round": 3, "hero": "elf", "card": "Gold!"}]}

Gold, jewels, gems and potions leave the deck when drawn. Hazards and wandering monsters go back in.
The board watches ``drawn`` and flips up every new entry by itself.
"""

from __future__ import annotations

from typing import Any

from . import dice

# The 24-card 2021 treasure deck. The two Hazard! cards are told apart by their art.
FULL_DECK: dict[str, int] = {
    "Gold!": 4,
    "Jewels!": 2,
    "Gem!": 2,
    "Potion of Healing": 3,
    "Potion of Strength": 1,
    "Potion of Defense": 1,
    "Heroic Brew": 1,
    "Hazard! (pit)": 2,
    "Hazard! (arrow)": 2,
    "Wandering Monster": 6,
}

RETURNS_TO_DECK = {"Hazard! (pit)", "Hazard! (arrow)", "Wandering Monster"}

DECK_NOTE = ("Treasure cards still in the deck. Shuffle and draw at random each search. "
             "Gold and potions leave; hazards and wandering monsters go back in.")


def new_deck(quest: int, minus: dict[str, int] | None = None) -> dict[str, Any]:
    """A full deck for ``quest``, less any cards the heroes carry over (for example potions)."""
    remaining = dict(FULL_DECK)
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
    if card not in RETURNS_TO_DECK:
        remaining[card] -= 1
    drawn = list(deck.get("drawn", [])) + [{"round": round_no, "hero": hero, "card": card}]
    return card, {"remaining": remaining, "drawn": drawn}
