"""Quest files (data/quests/questN.json): checking a transcription and drawing it for a visual check (M7).

Transcribing a quest from the Quest Book (docs/DESIGN.md section 4.2 has the format):
1. Read the quest page (parchment text, map, notes).
2. Write data/quests/questN.json: doors, blocked squares, furniture (with footprint), monsters, letters and
   their notes, rock (the shaded squares), stairs, wandering monster, and optional secretDoors, traps and
   escapeTo.
3. ``python scripts/quest_check.py N``: :func:`validate` lists every mistake it can find (a door not on a
   wall, a monster on rock, a letter without a note, ...).
4. ``python scripts/quest_overlay.py N``: :func:`overlay_svg` draws the transcription over the board grid as
   an SVG; open it next to the printed map and compare square by square.
5. ``load_quest`` (MCP) when it is right.

What it does not own: loading quests into the store (hqgm.actions.ensure_quest) and the rules.
"""

from __future__ import annotations

from typing import Any

from .board import H, MONSTER_STATS, ROOMS, W, cell_key, door_cells, in_bounds, is_wall_edge, parse_edge, reg

REQUIRED = ("id", "name", "goal", "stairs", "rock", "doors", "blocked", "furniture", "monsters", "letters",
            "heroStats", "wandering", "notes")
NOTE_KINDS = {"treasure", "search", "monster", "trap", "secret", "event", "carry"}   # event: a scripted moment (Sir Ragnar found)
FURNITURE = {"tomb", "chest", "table", "sorcerers_table", "fireplace", "throne", "rack", "bookcase",
             "alchemists_bench", "weapons_rack", "cupboard"}


def validate(q: dict[str, Any]) -> list[str]:
    """Every problem found in a quest file, as readable sentences. An empty list means it looks right."""
    out: list[str] = []
    for k in REQUIRED:
        if k not in q:
            out.append(f"missing field {k!r}")
    if out:
        return out
    rock = set(q["rock"])
    for k in rock:
        x, y = map(int, k.split(","))
        if not in_bounds(x, y):
            out.append(f"rock square {k} is off the board")

    def square(where: str, x: Any, y: Any, may_be_rock: bool = False) -> bool:
        if not (isinstance(x, int) and isinstance(y, int) and in_bounds(x, y)):
            out.append(f"{where}: {x},{y} is off the board")
            return False
        if not may_be_rock and cell_key(x, y) in rock:
            out.append(f"{where}: {x},{y} is solid rock")
        return True

    st = q["stairs"]
    for dx in (0, 1):
        for dy in (0, 1):
            square("stairs", st["x"] + dx, st["y"] + dy)

    ids: set[str] = set()

    def unique(where: str, i: str) -> None:
        if i in ids:
            out.append(f"{where}: id {i!r} is used twice")
        ids.add(i)

    occupied: dict[str, str] = {}

    def occupy(where: str, x: int, y: int) -> None:
        k = cell_key(x, y)
        if k in occupied:
            out.append(f"{where} at {k} overlaps {occupied[k]}")
        occupied[k] = where

    for group in ("doors", "secretDoors"):
        for d in q.get(group, []):
            where = f"{group[:-1]} {d.get('key')}"
            if d.get("key") != f"{d.get('d')}:{d.get('x')}:{d.get('y')}":
                out.append(f"{where}: key does not match d/x/y ({d.get('d')}:{d.get('x')}:{d.get('y')})")
                continue
            dd, x, y = parse_edge(d["key"])
            if dd not in ("V", "H"):
                out.append(f"{where}: d must be V or H")
                continue
            ax, ay, bx, by = door_cells(dd, x, y)
            if not (in_bounds(ax, ay) and in_bounds(bx, by)):
                out.append(f"{where}: on the edge of the board")
            elif not is_wall_edge(dd, x, y):
                out.append(f"{where}: not on a wall (both sides are the same room or corridor)")
            elif cell_key(ax, ay) in rock and cell_key(bx, by) in rock:
                out.append(f"{where}: rock on both sides")
    for b in q["blocked"]:
        unique("blocked", b["id"])
        if square(f"blocked {b['id']}", b["x"], b["y"]):
            occupy(f"blocked {b['id']}", b["x"], b["y"])
    for f in q["furniture"]:
        unique("furniture", f["id"])
        where = f"furniture {f['id']} ({f.get('t')})"
        if f.get("t") not in FURNITURE:
            out.append(f"{where}: unknown type (known: {', '.join(sorted(FURNITURE))})")
        rooms = set()
        for y in range(f["y"], f["y"] + f.get("h", 1)):
            for x in range(f["x"], f["x"] + f.get("w", 1)):
                if square(where, x, y):
                    occupy(where, x, y)
                    rooms.add(reg(x, y))
        if len(rooms) > 1 or None in rooms:
            out.append(f"{where}: must sit inside one room (covers {sorted(r or 'corridor' for r in rooms)})")
        if f.get("note") and f["note"] not in q["letters"]:
            out.append(f"{where}: note {f['note']!r} has no letter on the map")
    for m in q["monsters"]:
        unique("monster", m["id"])
        where = f"monster {m['id']} ({m.get('t')})"
        if m.get("t") not in MONSTER_STATS:
            out.append(f"{where}: unknown type (known: {', '.join(MONSTER_STATS)})")
        for k in ("move", "attack", "defend", "body", "mind"):
            if not isinstance(m.get(k), int):
                out.append(f"{where}: {k} must be a number")
        if square(where, m["x"], m["y"]):
            occupy(where, m["x"], m["y"])
    for letter, pos in q["letters"].items():
        square(f"letter {letter}", pos[0], pos[1])
        if letter not in q["notes"]:
            out.append(f"letter {letter} has no note")
    for letter, n in q["notes"].items():
        if letter not in q["letters"]:
            out.append(f"note {letter} has no letter on the map")
        if n.get("kind") not in NOTE_KINDS:
            out.append(f"note {letter}: kind must be one of {', '.join(sorted(NOTE_KINDS))}")
        if not n.get("text"):
            out.append(f"note {letter}: no text")
        if n.get("kind") == "monster" and n.get("monster") not in {m["id"] for m in q["monsters"]}:
            out.append(f"note {letter}: monster {n.get('monster')!r} is not in the monster list")
    for t in q.get("traps", []):
        square(f"trap {t}", t.get("x"), t.get("y"))
        # A square trap is a pit, spear or falling block; a trap with a note is a chest/furniture trap, which
        # sits on that note's furniture (hqgm/rules/traps.py).
        if t.get("note"):
            on = [f for f in q.get("furniture", []) if f.get("note") == t["note"]
                  and f["x"] <= t["x"] < f["x"] + f["w"] and f["y"] <= t["y"] < f["y"] + f["h"]]
            if not on:
                out.append(f"trap {t}: a chest trap must sit on the furniture carrying note {t['note']}")
        elif t.get("kind") not in ("pit", "spear", "block"):
            out.append(f"trap {t}: kind must be pit, spear or block (or give a note for a chest trap)")
    if q.get("escapeTo") is not None:
        e = q["escapeTo"]
        square("escapeTo", e[0], e[1])
    if q["wandering"] not in MONSTER_STATS:
        out.append(f"wandering monster {q['wandering']!r} is not a known type")
    for hid in ("barbarian", "dwarf", "elf", "wizard"):
        if hid not in q["heroStats"]:
            out.append(f"heroStats: missing {hid}")
    return out


def overlay_svg(q: dict[str, Any], cs: int = 32) -> str:
    """The quest drawn on the fixed board, for comparing with the printed quest map."""
    rock = set(q.get("rock", []))
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W * cs}" height="{H * cs + 30}" '
             f'font-family="Arial, sans-serif" font-size="{cs // 3}">',
             f'<rect width="100%" height="100%" fill="#fff"/>',
             f'<text x="6" y="{H * cs + 20}" font-size="14">Quest {q.get("id")}: {q.get("name", "")} '
             f'(rock shaded, doors brown, blocked X, monsters red, letters blue)</text>']
    for y in range(H):
        for x in range(W):
            fill = "#555" if cell_key(x, y) in rock else ("#efe6cf" if reg(x, y) else "#cfcac0")
            parts.append(f'<rect x="{x * cs}" y="{y * cs}" width="{cs}" height="{cs}" fill="{fill}" stroke="#999" stroke-width=".5"/>')
    for room, rects in ROOMS.items():
        x1, y1, x2, y2 = rects[0]
        parts.append(f'<text x="{x1 * cs + 3}" y="{y1 * cs + 11}" fill="#a99" font-size="10">{room}</text>')
    for y in range(H):
        for x in range(W + 1):
            if is_wall_edge("V", x, y):
                parts.append(f'<line x1="{x * cs}" y1="{y * cs}" x2="{x * cs}" y2="{(y + 1) * cs}" stroke="#7e1d2a" stroke-width="3"/>')
    for y in range(H + 1):
        for x in range(W):
            if is_wall_edge("H", x, y):
                parts.append(f'<line x1="{x * cs}" y1="{y * cs}" x2="{(x + 1) * cs}" y2="{y * cs}" stroke="#7e1d2a" stroke-width="3"/>')
    st = q.get("stairs")
    if st:
        parts.append(f'<rect x="{st["x"] * cs + 2}" y="{st["y"] * cs + 2}" width="{2 * cs - 4}" height="{2 * cs - 4}" fill="none" stroke="#333" stroke-width="2" stroke-dasharray="4 2"/>')
        parts.append(f'<text x="{st["x"] * cs + 6}" y="{st["y"] * cs + cs}">stairs</text>')
    for f in q.get("furniture", []):
        parts.append(f'<rect x="{f["x"] * cs + 3}" y="{f["y"] * cs + 3}" width="{f.get("w", 1) * cs - 6}" height="{f.get("h", 1) * cs - 6}" fill="#8b5a2b" opacity=".8"/>')
        parts.append(f'<text x="{f["x"] * cs + 5}" y="{f["y"] * cs + cs // 2 + 4}" fill="#fff">{f.get("t", "")[:8]}</text>')
    for b in q.get("blocked", []):
        x, y = b["x"] * cs, b["y"] * cs
        parts.append(f'<path d="M{x + 4} {y + 4}L{x + cs - 4} {y + cs - 4}M{x + cs - 4} {y + 4}L{x + 4} {y + cs - 4}" stroke="#222" stroke-width="3"/>')
    for group, color in (("doors", "#8b5a2b"), ("secretDoors", "#2b6a8b")):
        for d in q.get(group, []):
            if d.get("d") == "V":
                parts.append(f'<rect x="{d["x"] * cs - 5}" y="{d["y"] * cs + 6}" width="10" height="{cs - 12}" fill="{color}"/>')
            else:
                parts.append(f'<rect x="{d["x"] * cs + 6}" y="{d["y"] * cs - 5}" width="{cs - 12}" height="10" fill="{color}"/>')
    for m in q.get("monsters", []):
        cx, cy = m["x"] * cs + cs / 2, m["y"] * cs + cs / 2
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{cs * .4}" fill="#c33"/>')
        parts.append(f'<text x="{cx}" y="{cy + 4}" fill="#fff" text-anchor="middle" font-size="{cs // 3.2:.0f}">{m["id"]}</text>')
    for letter, (x, y) in q.get("letters", {}).items():
        parts.append(f'<text x="{x * cs + cs - 9}" y="{y * cs + 12}" fill="#1d4fd1" font-weight="bold" font-size="13">{letter}</text>')
    for t in q.get("traps", []):
        parts.append(f'<text x="{t["x"] * cs + 4}" y="{t["y"] * cs + cs - 4}" fill="#d17a1d" font-weight="bold">T</text>')
    parts.append("</svg>")
    return "\n".join(parts)
