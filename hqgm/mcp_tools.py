"""MCP server: the tools Claude (Zargon) uses to run the game.

Milestone M1 ships "compat" tools that mirror the artifact database Claude already knows from
heroquest-gm-reference.md (db_get / db_write merge), plus dice and treasure helpers so Claude never
has to roll in its own sandbox. Later milestones add rule-checked verbs (move_monster, monster_attack,
resolve_search, cast_spell, ...) on top. See docs/DESIGN.md section 6 for the full tool plan.

The tools are served over Streamable HTTP at http://127.0.0.1:8765/mcp by hqgm.server.
Claude Desktop reaches them through a stdio relay (see config/claude_desktop_config.example.json).

Python MCP SDK note: this targets mcp 2.x, where FastMCP was renamed MCPServer
(``from mcp.server.mcpserver import MCPServer``).
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from . import actions
from . import deck as deckmod
from . import dice
from .rules import Illegal, turns
from .store import DocStore, VersionConflict

INSTRUCTIONS = """\
You are Zargon, game master for a HeroQuest (2021) table running on this local server.
The players see the board in a browser tab served by the same process.

Documents (same layout as the old artifact database):
- game/state   the live game. The browser board reads and writes it.
- zargon/questN  the private quest map. Never reveal unrevealed parts to the players.
- zargon/deck  the private treasure deck.

How to write:
- Always get_doc first, then write_doc with op="merge" and if_version set to the version you read.
- Arrays replace wholesale; objects deep-merge; {"__delete__": true} removes a key.
- On game/state the server sets rev = current rev + 1 and by = "zargon" for you.
- Any string value "$now" is replaced with the server time in epoch ms (use it for reveal.ts, note.ts, fx.ts).
- Roll every die with roll_dice and draw treasure with draw_treasure. Never choose results yourself.
- Reveals (rooms, corridor sightlines) happen on the server when heroes move or open doors on the board.
  To open a door yourself (Genie spell), call open_door so the reveal happens too.

Follow heroquest-gm-reference.md in the claude.ai Project for the state schema and procedures.
"""


def _now_ms() -> int:
    return int(time.time() * 1000)


def _fill_now(value: Any, now: int) -> Any:
    """Replace every "$now" string in a JSON value with ``now`` (epoch ms)."""
    if value == "$now":
        return now
    if isinstance(value, dict):
        return {k: _fill_now(v, now) for k, v in value.items()}
    if isinstance(value, list):
        return [_fill_now(v, now) for v in value]
    return value


def _stamp_state(old: dict[str, Any], merged: dict[str, Any]) -> None:
    """Every Zargon write to game/state gets a fresh rev and ``by = "zargon"``, and then the round rule
    runs: when Zargon marks his turn done and no defense is waiting, the next round starts right away
    (the board used to do this when it saw the write; since M4 browsers cannot write)."""
    merged["rev"] = int(old.get("rev") or 0) + 1
    merged["by"] = "zargon"
    turns.settle(merged)


def build_mcp(store: DocStore, cards_path: Path) -> MCPServer:
    """Create the MCP server bound to ``store``."""
    mcp = MCPServer(name="heroquest", title="HeroQuest Table", instructions=INSTRUCTIONS)
    cards = json.loads(cards_path.read_text(encoding="utf-8"))

    @mcp.tool()
    def get_doc(path: str) -> dict[str, Any]:
        """Read one document, for example "game/state", "zargon/quest1" or "zargon/deck".

        Returns {exists, version, data}. Pass the version to write_doc as if_version.
        """
        doc = store.get(path)
        if not doc:
            return {"path": path, "exists": False, "version": 0, "data": None}
        return doc.to_wire(path)

    @mcp.tool()
    async def write_doc(path: str, data: dict[str, Any], op: Literal["merge", "set"] = "merge",
                        if_version: int | None = None) -> dict[str, Any]:
        """Write one document. op="merge" deep-merges (arrays replace, {"__delete__": true} deletes a key);
        op="set" replaces the whole document.

        Pass if_version from your last get_doc. On a conflict you get ok=false with the current version:
        read again and resend. For game/state the server bumps rev and sets by="zargon" itself.
        String values "$now" become the server time in epoch ms.
        """
        data = _fill_now(data, _now_ms())
        try:
            if op == "set":
                if path == "game/state":
                    current = store.get(path)
                    _stamp_state(current.data if current else {}, data)
                doc = await store.set(path, data, if_version)
            else:
                doc = await store.merge(path, data, if_version,
                                        transform=_stamp_state if path == "game/state" else None)
        except VersionConflict as e:
            return {"ok": False, "error": "version_conflict", "message": str(e), "version": e.actual}
        out = {"ok": True, "path": path, "version": doc.version}
        if path == "game/state":
            out["rev"] = doc.data.get("rev")
        return out

    @mcp.tool()
    def list_docs() -> dict[str, Any]:
        """List every stored document path with its version."""
        return {"docs": [{"path": p, "version": store.get(p).version} for p in store.paths()]}

    @mcp.tool()
    def roll_dice(combat: int = 0, red: int = 0) -> dict[str, Any]:
        """Roll dice on the server. combat = number of combat dice (3 skulls, 2 white shields, 1 black shield
        per die), red = number of red d6. Returns the faces plus skull/white/black counts and the red total.
        """
        faces = dice.roll_combat(combat)
        reds = dice.roll_red(red)
        return {"combat": faces, **dice.tally(faces), "red": reds, "redTotal": sum(reds)}

    @mcp.tool()
    async def draw_treasure(hero: str, round: int) -> dict[str, Any]:
        """Draw one Treasure card at random for ``hero`` and record it in zargon/deck.

        Gold, jewels, gems and potions leave the deck; hazards and wandering monsters go back.
        The board flips the card up by itself. You still apply the effect to game/state
        (gold, items, Body loss, wandering monster) in your next write_doc.
        """
        current = store.get("zargon/deck")
        if not current:
            return {"ok": False, "error": "no_deck", "message": "zargon/deck does not exist; call reset_deck first"}
        try:
            card, patch = deckmod.draw(current.data, hero, round)
        except ValueError as e:
            return {"ok": False, "error": "empty", "message": str(e)}
        doc = await store.merge("zargon/deck", patch, current.version)
        text = next((c["text"] for c in cards["treasure"] if c["name"] == card.split(" (")[0]), "")
        if card.startswith("Hazard!"):
            # Two Hazard! cards share a name; pick the text by its kind.
            kind = "hole" if "pit" in card else "arrow"
            text = next((c["text"] for c in cards["treasure"] if c["name"] == "Hazard!" and kind in c["text"]), text)
        return {"ok": True, "card": card, "text": text, "leftInDeck": sum(doc.data["remaining"].values())}

    @mcp.tool()
    async def reset_deck(quest: int, minus: dict[str, int] | None = None) -> dict[str, Any]:
        """Reset zargon/deck to the full 24-card Treasure deck for a new quest.
        ``minus`` removes cards the heroes carry over, for example {"Potion of Healing": 1}.
        """
        doc = await store.set("zargon/deck", deckmod.new_deck(quest, minus))
        return {"ok": True, "version": doc.version, "remaining": doc.data["remaining"]}

    @mcp.tool()
    async def open_door(key: str) -> dict[str, Any]:
        """Open a door as Zargon (Genie spell, a ruling) and reveal what lies beyond, exactly like a hero
        opening it on the board: both rooms show their furniture and monsters, and the active hero looks
        through. ``key`` is the door's edge key from zargon/questN.doors, for example "H:3:18".

        Do not open doors by writing game/state.doors yourself: that skips the reveal.
        Returns the new game/state version and the monsters revealed.
        """
        before = set((store.get("game/state").data.get("seenM") or []) if store.get("game/state") else [])
        try:
            doc = await actions.act(store, "open_door", {"key": key}, from_board=False)
        except Illegal as e:
            return {"ok": False, "error": "illegal", "message": str(e)}
        revealed = [m for m in doc.data.get("monsters", {}).values() if m["id"] not in before]
        return {"ok": True, "version": doc.version, "rev": doc.data.get("rev"),
                "revealed": [{"id": m["id"], "t": m["t"], "x": m["x"], "y": m["y"]} for m in revealed]}

    @mcp.tool()
    def lookup_card(name: str) -> dict[str, Any]:
        """Find card text by name in every deck (treasure, spells, dreadSpells, armory, artifacts).
        Matching ignores case. Returns every match with its deck.
        """
        key = name.lower().strip()
        hits = [dict(card, deck=deck) for deck, items in cards.items() if isinstance(items, list)
                for card in items if card.get("name", "").lower() == key]
        return {"matches": hits}

    return mcp
