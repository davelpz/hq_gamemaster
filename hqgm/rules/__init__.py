"""Game rules as pure functions over plain dicts (game/state and the quest map). No I/O in here.

* ``geometry``: walls, doors, melee reach and line of sight.
* ``reveal``: what the heroes discover when they enter a room, look down a corridor or open a door.
* ``intents``: the server-side actions the board (and Claude) can ask for: new game, one hero step,
  open a door. They validate against the full private quest map and raise :class:`Illegal`.

The functions mutate the ``state`` dict they are given. Callers pass a deep copy and store the result
(``hqgm.actions`` does that).
"""


# The schemaVersion new documents are born with. Bump one together with a new step in hqgm/migrations.py
# (tests/test_migrations.py checks they match).
STATE_SCHEMA = 4       # game/state
CAMPAIGN_SCHEMA = 1    # campaign


def fx_rev(fx: dict) -> int:
    """The game/state rev a write will get, from its fx id: ``s12`` (an intent, hqgm.actions) or ``z12`` (a
    Zargon tool, hqgm.gm_tools). Card reveals and scrolls use it for their own ids (``r12``)."""
    return int(str(fx["id"]).lstrip("sz") or 0)


class Illegal(Exception):
    """An action the rules do not allow. The message is shown to the player or to Claude as is."""
