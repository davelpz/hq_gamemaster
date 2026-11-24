"""Game rules as pure functions over plain dicts (game/state and the quest map). No I/O in here.

* ``geometry``: walls, doors, melee reach and line of sight.
* ``reveal``: what the heroes discover when they enter a room, look down a corridor or open a door.
* ``intents``: the server-side actions the board (and Claude) can ask for: new game, one hero step,
  open a door. They validate against the full private quest map and raise :class:`Illegal`.

The functions mutate the ``state`` dict they are given. Callers pass a deep copy and store the result
(``hqgm.actions`` does that).
"""


class Illegal(Exception):
    """An action the rules do not allow. The message is shown to the player or to Claude as is."""
