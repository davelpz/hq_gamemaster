"""Dice for the game server. Zargon never picks results: every roll comes from here.

A HeroQuest combat die has 6 faces: 3 skulls, 2 white shields, 1 black shield.
Heroes block with white shields, monsters block with black shields.
Red dice are ordinary d6 (movement, spell resists, potions).
"""

from __future__ import annotations

import random

COMBAT_FACES = ("skull", "skull", "skull", "white", "white", "black")

# SystemRandom draws from the OS entropy pool, so nobody can predict or replay a roll from a seed.
_rng = random.SystemRandom()


def set_rng(rng):
    """Swap the random source and return the previous one. FOR TESTS ONLY (golden-game replays feed a
    fixed stream of dice). Anything with ``choice(seq)`` and ``randint(a, b)`` works. The game server
    never calls this."""
    global _rng
    previous, _rng = _rng, rng
    return previous


def roll_combat(n: int) -> list[str]:
    """Roll ``n`` combat dice and return the faces in roll order."""
    return [_rng.choice(COMBAT_FACES) for _ in range(max(0, n))]


def roll_red(n: int) -> list[int]:
    """Roll ``n`` red dice (d6)."""
    return [_rng.randint(1, 6) for _ in range(max(0, n))]


def tally(faces: list[str]) -> dict[str, int]:
    """Count skulls, white shields and black shields in a combat roll."""
    return {f: faces.count(f) for f in ("skull", "white", "black")}


def choice(items: list):
    """Pick one item uniformly at random (used for treasure draws)."""
    return _rng.choice(items)
