"""The fixed HeroQuest gameboard: the printed 26 x 19 grid and its rooms, the same for every quest.

Ported from web/js/board.js ("Fixed gameboard" and the edge helpers). What this module owns:
* ``W``, ``H``, ``ROOMS`` and the region lookup ``reg(x, y)`` (room letter, or None for corridor);
* edge keys: ``V:x:y`` is the edge between (x-1, y) and (x, y); ``H:x:y`` is between (x, y-1) and (x, y);
* ``is_wall_edge``: whether the printed board has a wall on an edge (room boundary or board edge);
* display names for monsters and heroes, used in log lines.

What it does not own: anything quest specific (doors, furniture, monsters live in the quest file) and
anything that depends on the game state (open doors, figures). That is ``hqgm.rules``.

Coordinates: x grows to the right (0..25), y grows downwards (0..18). Positions in JSON are ``"x,y"``
strings where a set is needed (``rock``) and ``{x, y}`` objects or ``[x, y]`` pairs elsewhere.
"""

from __future__ import annotations

W, H = 26, 19

# Room letter -> list of inclusive rectangles (x1, y1, x2, y2). Room S is L-shaped, so it has two.
ROOMS: dict[str, list[tuple[int, int, int, int]]] = {
    "A": [(1, 1, 4, 3)], "B": [(5, 1, 8, 3)], "C": [(1, 4, 4, 8)], "D": [(5, 4, 8, 8)], "E": [(9, 1, 11, 5)],
    "F": [(14, 1, 16, 5)], "G": [(17, 1, 20, 4)], "H": [(21, 1, 24, 4)], "I": [(17, 5, 20, 8)], "J": [(21, 5, 24, 8)],
    "K": [(10, 7, 15, 11)],
    "L": [(1, 10, 4, 13)], "M": [(5, 10, 6, 12)], "N": [(7, 10, 8, 12)], "O": [(1, 14, 4, 17)], "P": [(5, 13, 8, 17)],
    "Q": [(9, 13, 11, 17)],
    "R": [(14, 13, 17, 17)], "S": [(17, 10, 20, 12), (18, 13, 20, 13)], "T": [(21, 10, 24, 13)], "U": [(18, 14, 20, 17)],
    "V": [(21, 14, 24, 17)],
}

# REGION[y][x] = room letter or None. Later rectangles win, exactly like the JS loop (R and S overlap at x=17).
REGION: list[list[str | None]] = [[None] * W for _ in range(H)]
for _room, _rects in ROOMS.items():
    for _x1, _y1, _x2, _y2 in _rects:
        for _y in range(_y1, _y2 + 1):
            for _x in range(_x1, _x2 + 1):
                REGION[_y][_x] = _room

MONSTER_NAMES = {
    "goblin": "Goblin", "skeleton": "Skeleton", "zombie": "Zombie", "orc": "Orc", "abomination": "Abomination",
    "mummy": "Mummy", "dread_warrior": "Dread Warrior", "gargoyle": "Gargoyle",
}
# Monster stat cards (docs/reference/heroquest-gm-reference.md section 7, from Dave's 2021 cards).
# Used when Zargon places a monster that is not in the quest map (wandering monsters, summons).
MONSTER_STATS = {
    "goblin": {"move": 10, "attack": 2, "defend": 1, "body": 1, "mind": 1},
    "skeleton": {"move": 6, "attack": 2, "defend": 2, "body": 1, "mind": 0},
    "zombie": {"move": 5, "attack": 2, "defend": 3, "body": 1, "mind": 0},
    "orc": {"move": 8, "attack": 3, "defend": 2, "body": 1, "mind": 2},
    "abomination": {"move": 6, "attack": 3, "defend": 3, "body": 2, "mind": 3},
    "mummy": {"move": 4, "attack": 3, "defend": 4, "body": 2, "mind": 0},
    "dread_warrior": {"move": 7, "attack": 4, "defend": 4, "body": 3, "mind": 3},
    "gargoyle": {"move": 6, "attack": 4, "defend": 5, "body": 3, "mind": 4},
}
HERO_LABELS = {"barbarian": "Barbarian", "dwarf": "Dwarf", "elf": "Elf", "wizard": "Wizard"}
HERO_ORDER = ["barbarian", "dwarf", "elf", "wizard"]


def in_bounds(x: int, y: int) -> bool:
    return 0 <= x < W and 0 <= y < H


def reg(x: int, y: int) -> str | None:
    """Room letter of a square, or None for a corridor square."""
    return REGION[y][x]


def cell_key(x: int, y: int) -> str:
    return f"{x},{y}"


def edge_key(d: str, x: int, y: int) -> str:
    return f"{d}:{x}:{y}"


def edge_between(ax: int, ay: int, bx: int, by: int) -> str:
    """Key of the edge shared by two orthogonally adjacent squares."""
    if ax != bx:
        return edge_key("V", max(ax, bx), ay)
    return edge_key("H", ax, max(ay, by))


def parse_edge(key: str) -> tuple[str, int, int]:
    d, x, y = key.split(":")
    return d, int(x), int(y)


def door_cells(d: str, x: int, y: int) -> tuple[int, int, int, int]:
    """The two squares on either side of a door edge: (ax, ay, bx, by)."""
    return (x - 1, y, x, y) if d == "V" else (x, y - 1, x, y)


def is_wall_edge(d: str, x: int, y: int) -> bool:
    """True if the printed board has a wall on this edge (a room boundary or the board edge)."""
    if d == "V":
        if x <= 0 or x >= W:
            return True
        return reg(x - 1, y) != reg(x, y)
    if y <= 0 or y >= H:
        return True
    return reg(x, y - 1) != reg(x, y)


def monster_name(m: dict) -> str:
    return m.get("name") or MONSTER_NAMES.get(m.get("t", ""), m.get("t", "monster"))
