"""Places for items (custom quests, issue #183, phase 5c): a piece of furniture a hero can put an item on.

A quest's furniture may carry a ``place``: ``{"name": "the east altar", "wants": "Red Gem", "hidden": true}``. The
piece is drawn as usual (a tomb, a throne, a table: no new model). What the place wants is the puzzle's answer and
stays in the quest map; the board learns only the place's name, put on the piece's public entry in game/state
``furniture`` when the heroes know of it: when its room is revealed (hqgm.rules.reveal), or, with ``hidden`` (Dave,
22 Dec 2026: "found by a search" is a setting), when a hero searches the room for treasure (:func:`find_hidden`).

game/state ``placed`` ({furniture id: item}) is what lies on each place; it is public, as the heroes put it there.
A hero beside a known place puts any item they carry on an empty one (hqgm.rules.intents.place_item) or takes back
what lies there (take_item); neither is an action, like picking up a chest (rulebook p.12). The conditions that
read it ({"on": id}, {"notOn": id}, {"allPlaced": true}) and the ``when`` {"placed": id} are in hqgm.rules.conditions
and hqgm.rules.events.

What it owns: finding places, who stands beside one, what the board may offer there (:func:`offers`). What it does
not own: the two intents, the conditions, drawing.
"""

from __future__ import annotations

from typing import Any

from ..board import reg
from .geometry import can_melee
from .reveal import log
from .schema import GameState, Quest


def quest_place(quest: Quest, fid: str) -> dict[str, Any] | None:
    """The quest's place on furniture ``fid`` (its ``place`` object), or None."""
    f = next((x for x in quest.get("furniture") or [] if x["id"] == fid), None)
    place = (f or {}).get("place")
    return dict(place) if isinstance(place, dict) else None


def known(state: GameState, fid: str) -> dict[str, Any] | None:
    """The public furniture entry of a place the heroes know of, or None."""
    f = (state.get("furniture") or {}).get(fid)
    return f if f and f.get("place") else None


def beside(state: GameState, f: dict[str, Any], x: int, y: int) -> bool:
    """Is (x, y) next to any square of piece ``f`` (side, front or rear, no wall or closed door between)?"""
    doors = state.get("doors") or {}
    return any(can_melee(doors, x, y, fx, fy)
               for fx in range(f["x"], f["x"] + f.get("w", 1)) for fy in range(f["y"], f["y"] + f.get("h", 1)))


def find_hidden(state: GameState, quest: Quest, x: int, y: int) -> list[str]:
    """A treasure search from (x, y): every hidden place in that room, on furniture already seen, becomes known.
    Returns the names found."""
    room = reg(x, y)
    out = []
    for qf in quest.get("furniture") or []:
        place = qf.get("place")
        pub = (state.get("furniture") or {}).get(qf["id"])
        if isinstance(place, dict) and pub and not pub.get("place") and reg(qf["x"], qf["y"]) == room:
            pub["place"] = place.get("name") or "a hollow"
            out.append(pub["place"])
            log(state, f"A search finds a place for something on the {qf['t'].replace('_', ' ')}: {pub['place']}.", True)
    return out


def offers(state: GameState, hid: str) -> dict[str, list[dict[str, Any]]]:
    """What the board offers the active hero at places next to them, from game/state alone: put an item they
    carry on an empty place ({"furniture", "name", "items"}), or take back what lies on one ({"furniture",
    "name", "item"}). Any carried item may go on any place: what a place wants is not the board's to know."""
    h = state["heroes"][hid]
    items = [i for i in (state.get("items") or {}).get(hid, []) if i != h.get("carrying")]
    put, take = [], []
    for fid, f in (state.get("furniture") or {}).items():
        if not f.get("place") or not beside(state, f, h["x"], h["y"]):
            continue
        on = (state.get("placed") or {}).get(fid)
        if on:
            take.append({"furniture": fid, "name": f["place"], "item": on})
        elif items:
            put.append({"furniture": fid, "name": f["place"], "items": items})
    return {"placeItem": put, "takeItem": take}
