"""The shape of game/state and the campaign, as TypedDicts (issue #10).

These are type hints only: at run time every record is still the plain dict that goes to JSON, the saves and
the board, with the field names from the reference doc. The point is that mypy (and an editor) knows the
keys, so ``state["zargonDnoe"]`` or ``hero["maxbody"]`` is an error before it is a bug. DESIGN.md section 4.1
describes the same documents in prose.

``total=False``: most keys are optional (added by later milestones, or only present in some phases), which
matches how the code reads them (``state.get("traps") or {}``). A field added to a document goes here too,
with a migration step if old saves need it (hqgm/migrations.py).

What it does not own: the quest map (zargon/questN, read-only data checked by hqgm.quests) and the deck.
"""

from __future__ import annotations

from typing import Any, TypedDict

# A lasting effect on a figure (hqgm.rules.effects): {"kind", "src", ...}. Each kind adds its own fields
# (``n`` extra dice, ``mult``, ``breakNoLos``, the round it began), so it stays an open dict.
Effect = dict[str, Any]


class Hero(TypedDict, total=False):
    x: int
    y: int
    body: int
    maxBody: int
    mind: int
    maxMind: int
    attack: int
    defend: int
    gold: int
    alive: bool
    name: str | None
    weapon: str | None        # the weapon in use
    weapons: list[str]        # every weapon carried
    armor: str | None         # worn armor, for display ("Helmet, Shield")
    moveDice: int             # plate mail: 1 red die
    diagonal: bool            # a long weapon attacks diagonally
    effects: list[Effect]
    bonusAttack: int
    spellRing: str            # the spell stored in the Spell Ring
    poisonDamage: int         # Body lost to poison, for the Venom Antidote
    carrying: str             # a chest carried off (Quest 4)
    titles: list[str]         # from the campaign, for display (Quest 14: "Champion")
    escaped: bool             # left by the stairs in an escape quest (hqgm.rules.ending): not alive, but survives
    rockSkin: int
    worn: dict[str, int]      # artifact bonuses already counted (defend, body, mind; hqgm.rules.equipment.wear)
    taken: dict[str, Any]     # equipment taken until found (Quest 6, hqgm.rules.equipment): the kit, put back on collecting


class Monster(TypedDict, total=False):
    id: str
    t: str                    # monster type (data/monsters.json)
    x: int
    y: int
    name: str | None          # a named monster (Verag)
    body: int
    maxBody: int
    attack: int
    defend: int
    move: int
    mind: int
    effects: list[Effect]
    skipRound: int | None     # misses its turn in this round (Tempest, Rod of Telekinesis)
    castRound: int | None     # cast a Dread spell this round, so it may not attack
    # Quest monster fields (hqgm/rules/events.py and the quest file, issue #6):
    statue: str               # "asleep": cannot act or be harmed; "awake": cannot be harmed until it acts
    immune: list[str]         # spell schools ("Fire"), or "spells" / "weapons"
    harmedOnlyBy: str         # the one weapon that can harm it ("Spirit Blade"); every spell is blocked
    spells: dict[str, int]    # the Dread spells it knows, and how often each may be cast this quest


class Ally(TypedDict, total=False):
    """A figure on the heroes' side that is not a hero (Quest 2's Sir Ragnar, hqgm.rules.allies)."""
    id: str
    name: str
    x: int
    y: int
    body: int
    maxBody: int
    defend: int
    moveDice: int
    escort: str | None        # the hero who moves him after their own turn
    alive: bool
    safe: bool                # reached the stairway
    color: str                # the board token, from the quest file (issue #6)
    init: str
    effects: list[Effect]


class Turn(TypedDict, total=False):
    """The active hero's turn (hqgm.rules.turns.fresh_turn)."""
    hero: str
    moveRoll: int | None
    moveLeft: int
    moved: bool
    actionDone: bool
    sx: int                   # where the move started, for undo
    sy: int
    noUndo: bool
    attackRoll: dict[str, Any] | None   # an attack roll waiting for the Potion of Battle choice
    spellsCast: list[str]
    leaveBlock: str           # "x,y" of the fallen rubble the hero stands on: must step off
    allyRoll: int | None      # the escort rolled for their ally
    allyLeft: int
    allyLeaveBlock: str       # the same for the escorted ally


class Trap(TypedDict, total=False):
    """A trap the heroes know about (game/state.traps["x,y"], hqgm.rules.traps)."""
    x: int
    y: int
    kind: str                 # pit, spear, block, chest
    sprung: bool
    furniture: str


class PublicBoard(TypedDict, total=False):
    """The public part of the quest map (hqgm.rules.intents.public_board)."""
    quest: int
    name: str
    goal: str
    parchment: str
    stairs: dict[str, int]
    rock: list[str]


# Any figure: effects (hqgm.rules.effects) work on all three.
Figure = Hero | Monster | Ally


class GameState(TypedDict, total=False):
    """The game/state document."""
    schemaVersion: int
    quest: int
    board: PublicBoard
    round: int
    phase: str                # heroes, zargon, armory, over
    order: list[str]          # hero ids in turn order
    active: str | None
    turn: Turn                # null outside the heroes phase; read only on a hero's turn
    heroes: dict[str, Hero]
    monsters: dict[str, Monster]
    allies: dict[str, Ally]
    doors: dict[str, str]     # door key -> "open" | "closed"
    secretFound: list[str]    # door keys of the secret doors found (also in doors): drawn as stone doors
    furniture: dict[str, dict[str, Any]]
    furnitureGone: list[str]
    furnitureMoved: dict[str, dict[str, int]]   # furniture id -> {x, y}: a quest event slid it (Quest 5's throne)
    blocked: dict[str, dict[str, Any]]
    rooms: dict[str, bool]
    seenCells: list[str]
    seenM: list[str]
    dead: list[str]
    questOver: dict[str, str]  # {"outcome": "won" | "failed", "why"} while the quest can be ended (rules.ending)
    dying: list[str]          # heroes at the moment of death (effects.fall): saved, or let fall (let_fall)
    killedBy: dict[str, str]  # monster id -> the hero who destroyed it (a prize for the killer)
    killedType: dict[str, str]  # monster id -> its type, for those in killedBy (a bounty by type, Quest 11)
    pending: list[dict[str, Any]]    # defenses waiting to be rolled
    requests: list[dict[str, Any]]   # requests for Zargon
    searched: dict[str, list[str]]   # room letter -> heroes who have searched it for treasure (p.15: once each)
    items: dict[str, list[str]]      # hero id -> items carried
    itemsUsed: dict[str, list[str]]
    lostItems: dict[str, list[str]]  # destroyed for good (Rust, thrown)
    spellsUsed: dict[str, list[str]]
    dreadUsed: dict[str, list[str]]
    traps: dict[str, Trap]
    trapsGone: list[str]
    trapsDisarmed: list[str]
    notesTaken: list[str]
    reveal: dict[str, Any] | None    # the card being shown
    note: dict[str, Any] | None      # the parchment scroll being shown
    speech: dict[str, Any] | None    # Zargon's last spoken line {id, text, ts}; boards with voice on say it once
    fx: dict[str, Any] | None        # combat animation events
    dice: dict[str, Any] | None
    log: list[dict[str, Any]]
    rev: int
    by: str
    zargonDone: bool
    won: bool
    questItems: list[str]     # names of quest items handed out (Quest 7's flask); what they do stays in the quest
    equipmentRoom: str        # the room where the taken equipment was found (Quest 6, hqgm.rules.equipment)


class CampaignHero(TypedDict, total=False):
    name: str | None
    gold: int
    items: list[str]
    weapons: list[str]
    weapon: str | None
    armor: list[str]
    titles: list[str]         # earned in a quest (Quest 14: "Champion"); a new character starts without


class Campaign(TypedDict, total=False):
    """The campaign document (hqgm.rules.campaign)."""
    schemaVersion: int
    party: list[str]
    heroes: dict[str, CampaignHero]
    completed: list[int]
    lostArtifacts: list[str]
    history: list[dict[str, Any]]
