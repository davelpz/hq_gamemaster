"""What runs after every change to game/state, whoever made it (issue #73).

The board's actions, Claude's checked tools, Claude resolving a request and Claude's raw write_doc all
call :func:`after_change` once, after their own rules and before the state is stored. Before #73 each path
ran a different subset of these, so a quest note could stay unplayed or a won quest go unnoticed depending
on who made the change.

What it owns: the order of the checks. What it does not own: the checks themselves (``events.check``,
``turns.settle``, ``ending.check``), or storing the result (hqgm.changes).

It sits at the top of the rules: no other rules module imports it.
"""

from __future__ import annotations

from typing import Any

from . import ending, events, fx_rev, turns
from .schema import GameState


def after_change(state: GameState, quest: dict[str, Any], fx: dict[str, Any]) -> list[dict[str, Any]]:
    """Bring ``state`` (mutated in place) up to date after a change, in this order:

    1. quest notes whose ``when`` came true play (an event can move figures or reveal rooms, which the
       next two checks must see);
    2. the next round starts if Zargon is done and every defense is rolled;
    3. ``questOver`` is set or cleared (won, or every hero fallen).

    ``fx`` = {"id", "ts"} of the change, for any animation an event writes. Returns the events played.
    Between quests (the armory) nothing runs: there is no dungeon to check.
    """
    if state.get("phase") == "armory":
        return []
    played = events.check(state, quest, fx, fx_rev(fx), int(fx["ts"]))
    turns.settle(state)
    ending.check(state, quest)
    return played
