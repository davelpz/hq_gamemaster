# Milestones

Each milestone ends with: tests green (`pytest`), a short note in the "Status" line below, and the board
still playable end to end. Keep the wire format and saves backward compatible unless a milestone says otherwise.

## M1. Local board + compat store + MCP basics  (DONE, 23 Nov 2026)

Delivered with the docs. Verified headless: board loads and creates `game/state`, MCP client lists 7 tools,
`write_doc` updates the open board live, version conflicts reported, `draw_treasure` flips the card up on
the board, browser cannot read notes or deck contents or write `zargon/*`. 10 pytest tests pass.

- `hqgm/store.py`, `server.py`, `mcp_tools.py`, `dice.py`, `deck.py`, `__main__.py`
- `web/` port of the artifact (split into html/css/js), `js/hqdb.js` WebSocket client
- `data/cards.json`, `data/quests/quest1.json` (map + notes), 83 card SVGs
- Status: playable with Claude using the compat tools and the existing reference doc.

## M2. Developer comfort and Claude Desktop hookup  (DONE, 23 Nov 2026)

1. Verify on Windows: venv, `pip install -e ".[dev]"`, `.\scripts\run.ps1`, board in Chrome/Edge.
2. Claude Desktop: add the config from `config/`, confirm the 7 tools appear, run one ZT with the compat tools.
3. (Turned out to be required: Nodist's npx fails under the Store build of Claude Desktop.) `hqgm/relay.py`: stdio MCP server that proxies to `http://127.0.0.1:8765/mcp` (for no-Node setups).
   Uses the SDK client + low-level server; forwards list_tools and call_tool. Config example for it.
4. Rolling backups per round in `saves/history/`, CLI `python -m hqgm --restore <file>`.
5. Board: banner during phase "zargon" says "Zargon's turn. Type ZT in Claude." and pending requests say
   "Type resolve in Claude".
6. pytest MCP test using the SDK client against the app (start uvicorn on a free port in a fixture).
7. Playwright UI smoke test (`tests/test_ui_smoke.py`, now `tests/ui/`; skipped when Playwright is not installed).

- Status: 19 pytest tests pass. Verified on Windows 11 with Python 3.11 (3.12 is not installed; the docs
  now allow any 3.11+): `run.ps1` starts the server, the board loads in Edge and Chrome, `smoke_mcp.py`
  passes. Both Claude Desktop configs (`npx mcp-remote` and `python -m hqgm.relay`) were driven from an
  MCP stdio client: 7 tools listed, tools callable. In Claude Desktop itself (Microsoft Store build)
  `npx mcp-remote` exits at once (Nodist shim), while the Python relay works: 7 tools show in Desktop.
  Dave played a ZT in Desktop with the new Project instructions: the monster moved and attacked, the
  hero rolled Defend on the board and combat completed.
  The MCP `undo_to(round)` from DESIGN.md section 9 is deferred; restore is CLI only.

## M3. Server-side board geometry and reveals (secrets stay on the server)  (DONE, 23 Nov 2026)

1. `hqgm/board.py` and `rules/geometry.py`, `rules/reveal.py`: port from board.js with unit tests that
   reproduce Quest 1 situations (stairway room reveal, opening door H:3:18, corridor sightlines).
2. New `act` ops for `open_door` and hero moves that trigger reveals: the server reveals rooms, monsters,
   furniture and blocked squares into `game/state`.
3. Remove browser access to `zargon/questN`. board.js stops loading `Q`; anything it used from `Q`
   (stairs, rock, heroStats) moves into public state (`game/state.board` or similar).
4. Quest number read from `game/state.quest` (no more hard-coded quest1).

- Status: 331 pytest tests pass, including 297 golden cases that hold the Python geometry and reveals to
  the original board.js output on every Quest 1 square and door (recorded in Node, `tests/golden/`).
  `act` ops `new_game`, `step` (one square, checked against the full quest map), `open_door`; MCP tool
  `open_door` for Genie and rulings. The browser cannot read `zargon/questN`; `game/state.board` holds
  name, goal, stairs and rock. The server seeds a game on first run, and old saves are migrated on startup
  (board added, furniture `note` letters removed; tried on a copy of Dave's real save). The UI smoke test
  walks the Barbarian out of the stairway and opens H:3:18 through the server.
  Trade-offs: `rock` is public because board.js still computes reachable squares (until M4); the `#zargon`
  peek view lost its hidden layers; `zargon/deck` stays readable (`quest` + `drawn`) for card flips.

## M4. Hero actions as intents  (DONE, 23 Nov 2026)

Move `rollMove`, `moveHero`, `undoMove`, `openDoor`, `attack`, `defend`, `request`, `endTurn`, `startRound`
to `rules/` and expose them as `act` actions. board.js sends intents and renders what comes back.
Browser write access to `game/state` is removed at the end of this milestone. Golden-game replay tests.

- Status: 345 pytest tests pass. `hqgm/rules/turns.py`, `combat.py` and the rest of `intents.py` hold every
  hero action; `act` intents: new_game, roll_move, step, undo_move, open_door, attack, defend, request,
  end_turn, adjust_body. Browsers can no longer set or merge any document. The next round starts on the
  server (`turns.settle`, also after Claude's write_doc). Golden game: a bot game of 175 actions over 16
  rounds recorded from the M2 board.js replays identically in Python, state checked after every action;
  three deliberate rule bugs were each caught at the exact action. The UI smoke test now defends through the
  battle panel and checks that the page cannot write.

## M5. Zargon tools v2  (DONE, 23 Nov 2026)

`get_situation`, `monster_options`, `zargon_turn`, `narrate`, `gm_adjust`, `place_monster`
(see DESIGN.md 6.2). Update `docs/ZARGON_PROJECT_INSTRUCTIONS.md` to prefer them. Target: one ZT in at
most 2 tool calls, under 3 seconds of server time.

- Status: 365 pytest tests pass. Six new MCP tools (14 in all). A ZT is `get_situation` + `zargon_turn`
  (tested over real MCP; server time is milliseconds). `zargon_turn` checks every monster move (Move,
  walls, closed doors, furniture, blocked squares, rock, figures) and attack in order, rolls, queues the
  defenses with their animations and ends the turn; any illegal action rejects the whole batch with the
  action number and reason. `gm_adjust` only accepts listed fields and logs the reason. Monster stats for
  `place_monster` come from the reference doc's stat table. The UI smoke test plays its Zargon turn with
  `zargon_turn` (fixed dice) and defends from the battle panel. Project instructions rewritten: ZT in two
  calls, resolve via get_situation + narrate + gm_adjust.
  Open question for Dave: monsters are blocked by other monsters (the reference doc's rule). If the 2021
  rulebook lets monsters pass through each other, change `figure_squares` in rules/movement.py.

## M6. Searches, spells, items  (DONE, 23 Nov 2026)

`resolve_request` (quest notes, deck, hazards, wandering monster placement and attack), `cast_spell`
for all hero and Dread spells in `data/cards.json`, `use_item` for potions and artifacts, board UI for
spell picker, potion button and give-item action. Effects list on figures (DESIGN.md 4.3).

- Status: 398 pytest tests pass. New: `rules/effects.py`, `spells.py`, `items.py`, `search.py`; MCP tools
  `resolve_request`, `cast_spell`, `use_item` (17 in all); board intents `cast_spell`, `use_item`,
  `give_item`, `free_hero`; spell picker, Use / Give buttons and effect badges on the board. Every card
  effect has a test with fixed dice; the golden game still replays exactly (effects change nothing when
  absent). Browser test: the Wizard casts Tempest from the picker, drinks a potion and gives one away.
- Dave's rulings (23 Nov 2026), all implemented and tested:
  1. Rust destroys a Broadsword, Shortsword or Longsword (attack 1 die until a new weapon; listed in
     `lostItems` for campaign carry-over) or a Helmet (defend -1). Artifacts are immune.
  2. Summon Specters stays `needs_ruling` until the Specter card is in the data (not needed for Quest 1).
  3. Escape uses the quest file's optional `"escapeTo": [x, y]`: the caster goes back into the private
     quest map there and is revealed again when seen. Without it, `needs_ruling`.
  4. Potion of Battle: an attack by a hero holding it pauses after the roll (`turn.attackRoll`); the board
     offers "Reroll (Potion of Battle)" or "Keep the roll", then the monster defends.
  5. Venom Antidote heals min(2, `poisonDamage`) and lowers the counter. Until the server springs traps,
     Claude adds poison needle or dart damage to `poisonDamage` with gm_adjust.
  Confirmed: spell schools (Wizard Fire, Water, Air; Elf Earth); automatic break rolls at turn start plus
  one at once for Sleep, Command, Cloud of Dread, Dreadlights and the hero Sleep spell (Fear: later turns
  only; Rod of Telekinesis: one immediate resist); casting replaces the monster's attack, before or after
  its move (zargon_turn takes "cast" in place of "attack"); Lightning Bolt corner rule; Holy Water adjacent.

## M7. Campaign and new quests

`load_quest`, campaign document (gold, items, armory), armory shop screen, quest transcription workflow
(PDF page -> JSON -> overlay check image -> load). Scope: the 2021 base game only (Quests 1 to 14).

- Status (in progress, 12 Dec 2026): campaign, armory and all 14 quests transcribed (Quests 5 to 14 in the
  sections below); Quests 12 to 14 still to be played through. Artifact weapon powers: Orc's Bane and the Spirit
  Blade are built; Phantom Blade and Fortune's Longsword (which no quest gives out) are left to Claude.
  Armor found or handed over mid-quest (Quest 7's Borin's Armor) is put on from the hero popup on the hero's own
  turn, without using the action, as Quest 6's heroes put theirs back on (Dave, 10 Dec 2026; `wear_armor`).
- Log (24 Nov 2026): campaign, armory and Quest 2 done. 423 pytest tests pass.
  Rulebook read from docs/F3649_en-us_heroquest-game-instructions-rulebook.pdf (p.13 armory, p.21 dead heroes,
  p.22 between quests). `campaign` document; MCP `end_quest`, `load_quest`, `get_campaign` (20 tools);
  board armory screen (buy, choose weapon, equip carried armor) with `buy` / `equip` intents; stats from
  equipment (weapon dice, armor, plate mail movement, diagonal long weapons, Talisman and Ring of Fortitude);
  dead heroes' things to a friend or the monsters (stolen artifacts listed to bring back); Restart quest keeps
  the campaign kit. Quest tools: `hqgm/quests.py`, `scripts/quest_check.py`, `scripts/quest_overlay.py`.
  Quest 2 (The Rescue of Sir Ragnar) transcribed from the Quest Book in the same PDF (PDF page 17; the quests
  run one per page from PDF page 16, the symbol legend is on PDF page 30) and checked against the printed map
  with the overlay; trapped chests and quest events (`trigger_event`, reveal-all) added for it.
  Dave's rulings (24 Nov 2026): Claude tracks Sir Ragnar in chat for now (no ally figure yet); Quest 2's
  potion follows the Potion of Healing card (1 red die); the permissive reading of the rulebook conflicts:
  a fallen hero can still be saved by another hero's Water of Healing, monsters may pass through other
  monsters (not stop on them), and treasure searches stay unrestricted.
  Ranged and thrown weapons (24 Nov 2026, Dave's rulings): heroes carry all their weapons and switch per
  attack; the crossbow shoots monsters in sight but not in the 8 squares around the hero; daggers and
  handaxes can be thrown and are lost for good (campaign too); with no usable weapon a hero fights with 1 die.
  Board shows one button per usable weapon. 428 pytest tests pass.
  Quest 3 (Lair of the Orc Warlord, PDF page 18) transcribed and checked against the map; weapons found in a
  quest join the hero's weapons and the campaign. 432 pytest tests pass.
  Quest 4 (Prince Magnus' Gold, PDF page 19) transcribed and checked; carried chests added (pick up, one per
  hero, 1 red die to move, hand over, not kept after the quest). 435 pytest tests pass.
  Traps on the server (rulebook p.16-20): `hqgm/rules/traps.py`. Stepping on a hidden pit, spear or falling
  block springs it; a search for traps puts the found traps on the board; `jump` and `disarm` intents with
  board buttons (blue landing squares, Disarm for the Dwarf or a Tool Kit); one fewer combat die in a pit
  (heroes never below 1); rubble blocks everyone; monsters never spring traps. Chest traps found by a search
  no longer spring on the treasure search (p.16) and can be disarmed. Fixed on the way: a hero who fell on
  their own turn sent play straight to Zargon, skipping the heroes after them. 451 pytest tests pass.
  Playtest fixes (24 Nov 2026, Dave playing Quests 1 to 4): Restart quest reshuffles the Treasure deck; fog
  of war (the board covers every square not yet explored, walls included, until a hero enters the room or
  sees the corridor square; `game/state.seenCells`; move highlights never reach into the fog); the hero panel shows every weapon
  a hero owns, not only the one in use; a secret door, once found, opens like any other door; Sir Ragnar
  on the board (28 Nov 2026: `game/state.allies`, hqgm/rules/allies.py; trigger_event puts him in his cell,
  escorted by the hero whose turn it is; the escort rolls 1 red die after their own turn and clicks his
  squares; monsters cannot pass him and may attack him, and he rolls his own 2 Defend dice; a save from
  before gets him on load); the quest's parchment text opens every new quest as a scroll (the Quest Book:
  read aloud to all players), and a Quest button shows it again (29 Nov 2026; Quest 1's parchment
  transcribed); the armory shop filters by use (Attack, Defend, Potions, Tools) and can hide what the hero
  cannot buy; the board files are sent with no-cache so a reload picks up updates; a Voice toggle (off by
  default, per browser) reads the story whenever its scroll opens and speaks short call-outs for attacks,
  kills, falls, traps and wandering monsters as the dice land, with the browser's own voice (29 Nov 2026). 489 pytest tests pass.
  Dave's rulings (28 Nov 2026): if the escort falls, Claude picks a new one (gm_adjust; players can ask);
  hidden traps spring under Sir Ragnar as under a hero (his move ends; a falling block makes him step off).
  The Rogue moved to M9 (2022 expansion).

## Refactoring (between M7 playtests, 30 Nov 2026)

Code review before Quests 5 to 14 and the expansions; findings are GitHub issues labelled `refactor` (#1 to #13).
- Status: #12 (ruff and mypy, both clean), #4 (shared `hqgm/rules/figures.py`: one copy of occupancy, step
  checks, trap springing for heroes and allies, stepping off rubble, labels), #5 (no function-level imports
  left in `hqgm/`) and #9 (action registry in `hqgm/actions.py`) done. Two small rule fixes came with the
  merge: an ally now counts as taken when a hero steps off rubble, and summoned or wandering monsters are no
  longer placed on an ally's square, and (Dave's ruling) Sir Ragnar now blocks line of sight like a hero or
  a monster. Merged as PR #14.
- Content as data (second batch): #2 (monster stat cards in `data/monsters.json`, `undead` as a tag), #1
  (hero cards in `data/heroes.json`, the party and turn order from the campaign's `party`, `heroStats` gone
  from the quest files, the board reads names and colors from `/api/roster`), #3 (item and spell handler
  registries, card properties `passive`, `rusts`, `atDeath` in cards.json, one apostrophe-safe name match)
  and #13 (tests named by topic) done. 527 pytest tests pass.
  Left on the board for #7: spell school per card, spell texts and item targets in board.js. Merged as PR #15.
- Saves (third batch): #11 (`schemaVersion` on game/state and the campaign, ordered migration steps in
  `hqgm/migrations.py` with a test each; the old ad hoc patches are steps 1 to 3, the campaign `party` is
  campaign step 1) and #10 (TypedDicts for game/state, heroes, monsters, allies, turn, traps and the campaign
  in `hqgm/rules/schema.py`; mypy checks the rules and actions against them) done. Merged as PR #16.
- #7 (the board stops computing rules): `hqgm/rules/options.py` works out reachable squares and paths, the
  escorted ally's move, doors, jumps, disarms, attacks per monster and weapon, spells and usable items, from
  game/state alone, and the server adds it to the game/state it sends browsers (`options`, not stored).
  board.js lost `reachable`, `allyReachable`, `jumpLandings`, `disarmable`, `canMelee`, `attackOptions`,
  `hasToolKit` and its copies of the spell cards, spell targets and usable items. Small gains: a ranged
  or thrown attack is offered only at a monster in sight (from what the heroes know), and no moves are
  offered while a defense roll waits. Still on the board: the fog drawing (`exploredSet`) and the armory's
  list of equippable artifacts. Merged as PR #17.
- #8 merged as PR #18. Quest Book text transcribed to `docs/reference/questbook.md` (PR #19).
- #6 (quest event vocabulary, `hqgm/rules/events.py`): notes can say when they play by themselves (a door
  opened, a room revealed or entered, monsters killed) and what they do (reveal everything, scroll, add an
  ally, place a monster, wake a statue, attack at once, reveal a secret door, give a prize). Quest and
  monster fields for start squares, rooms without treasure, false doors, treasure that waits for kills,
  statues, immunities (Fire; everything but the Spirit Blade, Dave's Rod of Telekinesis ruling) and spell
  lists with counts; no wandering monster (Quest 10). Quest 2's alarm moved onto it and now plays by itself
  when the cell is revealed; Sir Ragnar's token comes from the quest file (save step 4 for allies already on
  the board). The quest checker knows every field. Still to build, each its own piece: escaping by the
  stairs and quest-end rules (Quests 6, 9, 10), rewards and bounties (7, 8, 11, 12), the Quest 12 and 13
  falling-block variants, equipment taken (6), teleporting doors (10), the stone potion (7).
- Quest 5 (Melar's Maze, PDF page 20) transcribed and checked against the printed map with the overlay: the
  first quest built only from the event vocabulary (the statue gargoyle woken by the door to room O, Melar's
  key revealing the throne's secret door, which a secret door search never finds: new secret door field
  `search: false`; the gas chest; the Talisman of Lore). Note A's half-filled flask follows the Potion of
  Healing card (1 red die), as Dave ruled for Quest 2.
- #38 (escape and quest-end rules, `hqgm/rules/ending.py`): the quest file's `win` (monsters killed, an item
  carried, chests carried, an ally home) and everyone home on the stairway mark the quest won
  (`game/state.questOver`, a "Quest complete!" banner); every hero fallen marks it lost. `go` then has
  Claude end it with its closing words. Escape quests (`escape: true`): a hero who reaches the stairway leaves
  the board as `escaped` and counts as a survivor. Quests 1 to 5 have their `win`. Found on the way: when the
  first hero in turn order fell on their own turn, play skipped to Zargon; fixed.
- One command for Claude (3 Dec 2026): the players type **go** instead of ZT or resolve. `get_situation`
  says what is waiting (`next`: resolve, zargon_turn or wait, with a reason), and the board's hints say
  "Type go in Claude". ZT and resolve still work.
- The moment of death (3 Dec 2026: the Wizard fell and nobody was offered his own Water of Healing): a hero
  who falls joins `game/state.dying`; the options list each way to save them (a Potion of Healing, their own
  healing spell, the Wizard's Water of Healing on an ally) and every board asks the players in a popup, with
  "Let them fall" (`let_fall`). After the choice the moment has passed. `go` waits while they decide.
- #39 (rewards and bounties as quest data): `end_quest` pays the quest file's `reward` (per hero or
  shared, for winning or for a kill, or a title such as Quest 14's Champion) and `bounty` (gold by monster
  type to the killer, Quest 11; kills now record the monster type, `killedType`) to the surviving heroes,
  logs it and returns it. Quests 2 to 4 already had the reward written down for Claude; Quest 3's now says
  "when Ulag is killed". Titles live on the campaign hero and show in the hero popup. The end of a quest
  now has a scroll on every board (Dave, 3 Dec 2026: Quest 1 ended with only a log line): the outcome,
  Claude's closing words (`end_quest`'s `epilogue`; the Quest Book has none), the rewards and the fallen.
- #8 (board.js split into ES modules): `web/js/board/` core, turn, view, cards, voice, hero, armory,
  spells, fx and main, loaded as a module with no bundler. A mechanical move: whole statements by section,
  every top-level name exported and imported where used, the state several modules change on `ui`
  (core.js). The board looks and plays the same.
- #41 (equipment taken until found, `hqgm/rules/equipment.py`): quest `equipmentTaken` starts every hero
  robbed (1 Attack, 2 Defend, no items, no spells); a `findEquipment` note finds the kit and each hero
  collects theirs on entering that room. Found on the way (PR #47): weapons given or inherited went into
  items, where no attack could use them; worn armor showed as one card.
- Quest 6 (Legacy of the Orc Warlord, PDF page 21) transcribed and checked with the overlay: the heroes start
  robbed in the cell (`start`, `equipmentTaken`, the cell's `noTreasure`), note A's cupboard finds the kit,
  the stairway is the way out (`escape`, `win: {}`), Grak with his three Dread spells, and his Wizard's Cloak
  for the Wizard when he dies (letter G, `when: killed`). Letters C and G are not printed; they carry notes.
  Found playing it (PR #49): an artifact picked up mid-quest (the cloak) is worn at once
  (`equipment.wear`) and shows under Equipment on the hero card.
- #43 (quest items and the stone potion, PR #50): quest `questItems` (items that are not cards; their `do`
  list stays in the quest file until used) and the `stone` effect (skips five of the hero's own turns, nothing
  can harm them; grey figure).
- Quest 7 (The Lost Wizard, PDF page 22) transcribed and checked with the overlay: four stone Dread warriors
  (each `defend` 5), Borin's Armor in the weapons room (B), the trapped chest with the purple flask (C, a quest
  item), Wardoz's 144 gold only after he is destroyed (D, `requires`), won when Wardoz is destroyed and the
  heroes are home, 100 gold each.
- Quest 8 (The Fire Mage, PDF page 23) transcribed and checked with the overlay: Balur on the printed X, a new
  `dread_sorcerer` monster type (the Quest Book's Dread sorcerer figure; no card, so its defaults are Balur's
  stats, Dave 10 Dec 2026), immune to Fire spells, six Dread spells once each, Escape to the XX square in the
  middle room (`escapeTo`); 150 gold and the Wand of Magic in the chest (A); won when Balur is destroyed and the
  heroes are home, 100 gold each. Escape now keeps the caster's spell list, immunities and wounds, and a caster
  escaping into a room the heroes have already revealed appears there at once (a room is revealed only once).
- Quest 9 (Race Against Time, PDF page 24) transcribed and checked with the overlay: the heroes start in the
  room with three doors (A), not on the stairway; two secret doors; 200 gold in two chests (B) and the Elixir of
  Life in the chest with the poison gas trap (C); won when every surviving hero has escaped down the stairway
  (`escape`), with no reward of its own.
- Quest 10 (Castle of Mystery, PDF page 25) transcribed and checked with the overlay: no corridors, ten rooms with
  one door each, and every door teleports (`teleport` in the quest file, `hqgm/rules/teleport.py`). Dave's rulings
  (11 Dec 2026): a Through the door button (a step of movement, the move ends there, one door per turn), only heroes
  use the doors, and a roll of the hero's own square is rolled again; a figure landed on loses 1 Body and teleports
  in turn. Note A's Ring of Return waits for both Dread warriors in its room; note B, the mine, is a new `mine`
  effect: a hero in its room may take 5,000 gold (`mineGold`), may not attack or defend while carrying it, and it
  vanishes when put down and is never paid. Won when every monster is dead or every hero has left by the stairs.
  From Dave's playtest the same day: a hero who acted first and stops beside a door may still go through it (the
  rest of that move); the mine entrance is drawn on its square once seen; the battle panel's Defend button names
  the dice the server rolls (none while carrying the gold); on Zargon's turn the 3D camera glides to each monster
  that moves or attacks off screen (Settings: "Camera follows the action"); a new `escaped` win condition (the
  heroes start on the stairway, so "every hero home" held at once); an escaped hero is never fallen or dying, cannot
  be healed or use items, and Claude's situation says "escaped".
- Quest 11 (Bastion of Dread, PDF page 26) transcribed and checked with the overlay: 9 goblins, 7 orcs, 4 Dread
  warriors, 2 abominations and a gargoyle; a bounty by monster type (10/20/30/50 gold a goblin/orc/abomination/Dread
  warrior) to whoever destroys each; the armory's Shield in the weapons room (A); Orc's Bane to whoever kills the
  Dread warrior by the throne (C). Note B: the gargoyle behind the secret door is a sleeping statue, and searching
  its trapped chest wakes it; it steps up to the searcher and attacks at once (the `attack` effect's new
  `approach`). A failed disarm does the same instead of hurting; a disarmed one tells the hero what it would have
  done (the chest trap's new `disarmText`). Won when every monster is dead and the heroes are home; a statue that
  never woke does not count as a monster to kill (`killed: "all"`). Fixed while Dave played it (11 Dec 2026): a
  sleeping statue no longer stops a search in its room (Quests 5 and 11), Zargon's turn passes by itself when only
  sleeping statues are on the board ("Nothing stirs"), and Orc's Bane's power is built: attacking an orc with it
  allows one more attack, with Orc's Bane, at an orc (cards.json `twiceVs`, the orc's new `orc` tag, the options'
  `again`).
- #40 (the falling-block variants, 12 Dec 2026, `hqgm/rules/traps.py`): a block with `auto` is not sprung by
  stepping on it; the server notes each hero who passes it (`game/state.trapWatch`, stripped before the board sees
  it) and brings it down as rubble for good once every hero on the board has passed and the square is clear
  (`drop_behind`, run after every action). A quest with `"fallingBlocks": "hurt"` makes every block square loose
  ceiling: 1 red die on stepping onto one, 4 to 6 costs 1 Body (a 6 with a helmet worn), every time, and the move
  goes on (`loose_ceiling`). Searches find neither. The Spirit Blade rolls 4 Attack dice against undead
  (cards.json `attackVs`, `hqgm/rules/combat.py`). Also: a quest item with no `do` list is only carried and is
  handed in at the quest's end, and the `carried` win condition counts a weapon (a found weapon goes among the
  hero's weapons, not their items).
- Quest 12 (Barak Tor, PDF page 27) transcribed and checked with the overlay: three false doors (A), the Star of
  the West (a quest item) for whoever kills the zombie in the central room (B), the corner block that drops once
  every hero has passed it (C), the Witch Lord woken at X when a hero enters his tomb (D: Move 1, Attack 2, Quest
  14's Defend, Body and Mind; only the Spirit Blade harms him), the Wizard's Staff behind the bookcase (E). Won when
  the Star is carried back to the stairway; 200 gold split among the survivors.
- Quest 13 (Quest for the Spirit Blade, PDF page 28) transcribed and checked with the overlay: six loose-ceiling
  squares (`fallingBlocks: "hurt"`), the Spirit Blade in the far room (A), 200 gold in the chest (B). Won when the
  Spirit Blade is carried back to the stairway.
- Quest 14 (Return to Barak Tor, PDF page 29) transcribed and checked with the overlay: the Witch Lord beside his
  throne with his own stats (Move 10, Attack 5, Defend 6, Body 4, Mind 6), Fear twice and four more Dread spells;
  the Spell Ring for whoever destroys him (X); the tomb is empty (A). Won when he is destroyed and the heroes are
  home; every survivor is named Champion. With it the base Quest Book is transcribed.
- Playing Quest 12 (12 Dec 2026): red dice rolls are thrown across the screen with sound (`web/js/board/diceroll.js`),
  and in 3D the dice tray sits beside the card of the hero who rolled (`game/state.dice.hero`). Weapons can be given
  to another hero like items (`give_item`, `combat.part_with`). The board no longer tells an outcome before its
  animation: a hero being struck is drawn as they were until the Defend result shows (`ui.heldHeroes`), and quest
  scrolls and the round banners wait for the battle; Zargon's narration is spoken before his monsters act, and a
  call-out that would come late is dropped (`voice.js narrationDone`). A wandering monster appears past heroes
  around the searcher instead of needing a ruling (`figures.free_squares_around`). Quest 12's staff had a mangled
  apostrophe; `quests.py` now checks that a treasure item is a card or a quest item. Quest 12 played through; its
  false doors and the Witch Lord's immunity are still to be tried in play.
- Playing Quest 13 (12 Dec 2026): in 3D the thrown dice land just under the turn banner. The loose-ceiling roll is
  told in a scroll, hit or miss, and no longer replaces the movement roll in the dice tray; a loose-ceiling square
  a hero has stepped onto is marked on the floor (`game/state.looseCeiling`: cracks and stones, not the
  falling-block tile). Quest 13 played through.
- Playing Quest 14 (12 Dec 2026): in 3D a monster in a battle turns to the hero it fights when the battle panel
  opens, and keeps facing them while they stand next to it (`board3d/figures.js aims`), instead of always facing
  the nearest hero. Quest 14 played through: all fourteen base quests have now been played.
- A hero who acted first keeps walking until the roll is spent or the turn ends (12 Dec 2026): the end of one click
  no longer ends the move, which cost Karl 4 squares when he stopped at a door to open it. Moving first and then
  acting still ends the move. Quest 10's `turn.doorStep` is no longer needed (kept for old saves).

## 3D board (tracking issue #30, 1 to 2 Dec 2026)

A real 3D view of the board (three.js), the default since phase 8; the 2D board stays one click away.
- Status: phase 1 prototype and every model (PR #31); phase 2, the 2D / 3D switch (PR #32); phase 3, playing
  from 3D (PR #33); phase 5, movement and combat animation (PR #34); phase 4, reveals (PR #35); phase 8, 3D by
  default with a fallback to 2D, the Settings panel, models as data (`web/models/models.json`,
  `scripts/shrink_model.py`), the prototype page removed. Phases 6 and 7 (figures, environment art) were
  done with the models in PR #31; their leftovers are optional (own models for Gulthor and Verag, painted
  floor and wall textures, a stone look for found secret doors, dressing props).
- Rigged heroes (28 Dec 2026): the four base heroes are rigged models with idle, attack, hit and cast clips
  (`board3d/rigged.js`, models.json `rigged`); attacks, hits and spells play them, the hit lands on the attack's
  impact and the spell leaves on the cast's release. The plain models stay as the fallback and the portraits.

## Server voice (7 Dec 2026)

The board's voice is made on the server with Kokoro (local, CPU, `hqgm/tts.py`, DESIGN.md section 3.2)
instead of the browser's text-to-speech, which falls back in when the engine is not installed. Three voices:
the story (parchment and ending), the combat call-outs, and Zargon, who now speaks Claude's narration
(`game/state.speech`, set by `narrate` and `zargon_turn`). Long text is read a sentence at a time, call-outs
are made while the dice roll, and every clip is cached. `data/voices.json` sets the voices and respells names;
`scripts/get_voice.py` downloads the model, `scripts/try_voice.py` plays a line.

## Searches resolve themselves (8 Dec 2026)

Dave asked during Quest 4 whether searches need Claude at all: they did not, Claude only relayed them to the
server. The `request` action now resolves treasure, trap and secret door searches at once
(`hqgm/rules/search.resolve_now`, the same code as `resolve_request`); the deck draw is stored by
`actions.act`. A search the server cannot finish (no stat card for the wandering monster, no free square)
becomes a `ruling` request for Claude. Questions and spell requests still wait for **go**.

Found in the same playtest (Quest 5): Melar's key revealed the secret door, but the throne in front of it stayed
put and blocked the way. New quest effect `moveFurniture` (`hqgm/rules/events.py`): the throne slides to 4,8
(4,6 if a hero stands there); game/state `furnitureMoved` keeps its new square for the blocking checks.

## Game HUD (8 Dec 2026, issue #57)

Dave wanted the 3D board to feel more like a video game. In 3D the board fills the window and the controls
float over it: a portrait rail (pictures taken from the 3D models), Zargon's card, an icon action bar, a turn
banner that sweeps in, big dice and a log drawer. The 2D view keeps the sidebar. Next: atmosphere (#58),
game feel (#59).

## Game HUD frames (30 Dec 2026, issue #200)

Dave: the 3D HUD looked like part of a web page. Mockup approved 30 Dec; five phases. Phase 1: iron frames with
rivets, arched portraits (gold for the active hero), Zargon's medallion, shield-shaped monster cards, a parchment
quest plaque, the turn banner and the middle call-out as gold lettering with no box, and a vignette (0.7.67).
Phase 2: Body pips and Mind diamonds on the hero cards, a lost point flashing as it goes, and round Attack and
Defend badges (0.7.68). Phase 3: the hotbar, square slots with short captions and a click, and End turn as a round
button beside it (0.7.69). Phase 4: round corner and camera buttons, the status only when the connection drops, the
floating log with coloured names that fades when quiet, and the dice tray kept off the banner (0.7.70). Phase 5:
drawn cursors (gauntlet, sword over a monster), badges and the round pop when they change, red Body pips on the
monster cards, and the monster rail moved below the round corner buttons (0.7.71).
Found in play on 30 Dec: a hero now turns to the monster it attacks (it faced the nearest one listed first) and
keeps facing it through a killing blow; the badge numbers moved off the ring; the Abomination, Barbarian and Dwarf
portraits re-centred (models.json `portrait.dx`). Issue #200 done.

## Hero window as a drawer (30 Dec 2026, issue #206)

Dave: the hero window (click a portrait) still looked like a web dialog. Of four mockups he picked D: a drawer
beside the hero rail with gear slots around the portrait. Body and Mind as pips, Attack, Defend and Gold as
medallions, tabs for Gear, Items and Spells, the hand fixes (-1 and +1 Body) in a quiet "Table fix" row. The Gear tab
puts each card in its slot (helmet, weapon, bracers; armor, shield, worn artifacts), a second weapon or ring as a
small slot under it, and the chosen card below with its buttons. The board's options gained `heroes[id].armor`
(each worn piece's slot). The Abomination portrait framed again (0.7.72).

## Monster details as a drawer (31 Dec 2026, issue #208)

Dave: the monster details (click a monster card) looked like a web page too. Of three mockups he picked E, the mirror
of the hero drawer: in 3D it slides out from the monster rail, level with the clicked card, which glows. The name in
Cinzel, an arched portrait beside Attack, Defend, Mind and Move as medallions, and "On the board": a row per monster
with its Body as pips, its effects and a round crosshair that selects it. Another card switches the drawer, the open
one closes it. In 2D a centred window with the same look (0.7.73).

## Title screen panels in the game's look (31 Dec 2026, issue #210)

Dave: the title screen's panels (Load, Settings, Credits and the rest) still looked like web pages next to the
restyled HUD. From a mockup he approved them all: a forged iron frame with a plaque and a round Back (Esc); Load as
save slots with arched portraits, quests won as pips, a "Playing now" seal, a round red Delete and a New campaign slot;
the quest book as seals beside the parchment of the quest in play (between quests, the party); New campaign with
medallion steps and arched hero cards with Body and Mind pips; Settings with iron tabs, gold pickers and switches;
Credits as a scroll. The drawn cursor and the click sound on the title screen too (0.7.74). Then the Armory, which
had only the frame: its name on the plaque with a round Back, the party as framed tabs, the hero's stats as
medallions, gold filters and Buy buttons, and the card pictures without the button frame (0.7.75).

## Minimap and big map; retiring the 2D view (31 Dec 2026, issue #214)

Dave never plays in the 2D view. From a mockup (option A) the 3D HUD got a round minimap in the top-right corner, the
board drawn flat in dark stone and gold around the spot the camera looks at with a wedge for what it sees, the round
buttons on the ring's arc; a click or M opens the big map in the game's frame, and a click on a square sends the
camera there; voice and sound effects moved onto the ring. Phase 2 removed the 2D view: the board is always 3D
and needs WebGL 2 (Dave, 31 Dec 2026), with a notice in its place when it has none; the 2D board's drawing, clicks
and effects, the View setting and the 2D version label are gone. The browser tests not about 3D run the same HUD
with no 3D loaded (`hq.no3d`), so they stay fast (0.7.76).

## Game feel (9 Dec 2026, issue #59)

Figures already walked square by square, numbers floated and slain monsters sank (phase 5). Added: a red
flash on the hit figure, a camera shake on big blows, the camera following the active hero (a setting), and
sound effects with an Effects volume button beside the voice. The sounds are synthesised by
scripts/make_sfx.py (the CC0 packs could not be downloaded from here); recorded ones can replace them by name.

## Opening screens and expansions (plan issue #71, from 10 Dec 2026)

Dave's decisions (9 Dec 2026): one quest book per campaign, heroes from every set turned on, a party of 1 to 4
different heroes, several campaigns saved side by side, and Claude plays Zargon in whichever is open but never
switches or deletes one. Steps: #66 sets and save slots, #67 title screen, #68 new campaign, #69 quest book
between quests, #70 settings.
- #66 (no new screens): `data/sets.json` and `hqgm/sets.py` (the base game is set `base`; quests moved to
  `data/quests/base/`); the campaign's `questBook` and `heroSets` (campaign schema 2, a migration step); save slots
  in `saves/campaigns/` (`hqgm/slots.py`; the first start moves the old save and its backups into `my-campaign`);
  `/api/campaigns` lists, creates and opens them, and an open board follows (`DocStore.switch`); `get_situation`
  names the open campaign. The board no longer names base-game content: its card pictures come with
  `/api/roster` (the open campaign's sets), the 3D view turns any hero, the armory opens on the party's first hero.
- #67 title screen (`web/js/board/title.js`): Continue, New campaign (#68), Load
  campaign (one card per slot: portraits, quest book, quests completed, the quest in play, last played; Delete asks
  twice and moves the slot to `saves/deleted/`; the open campaign cannot be deleted), Credits, and a Menu button
  on the board. It shows in a new tab; a reload in the same tab goes straight back to the game; `#zargon` skips it.
  Opening another campaign reloads every open board, so nothing of the old game replays and the new parchment
  opens.
- #68 New campaign (`web/js/board/newcampaign.js`): quest book (with its quest count), party (hero cards with their
  card stats from the sets turned on, 1 to 4, turn order with up and down), name, Start. What it offers comes from
  `GET /api/campaigns/new` (`rules/campaign.new_campaign_options`); `POST /api/campaigns` checks it again.
- Hero names (issue #98, Dave 10 Dec 2026: the name in the log and the banner, the type beside it on the hero's
  card and for Claude; named on the New campaign screen and renamed in the armory): the name lives on the
  campaign's hero and is copied into game/state at each quest's start. `rules/figures.label(hid, state)` gives the
  name or the type; `the()` / `The()` write "Borin" or "the Dwarf" in a sentence; `full_label()` gives Claude
  "Borin (Dwarf)". A name is up to 20 letters, not a hero type and not another hero's name
  (`rules/campaign.name_refusal`); the armory's `rename_hero` action changes it, an empty name clears it. A new
  character after a death starts without one. On the board `HERO_META[id].label` reads the name (the type is
  `.type`) and `theHero()` writes the sentence form.
- #69 quest book between quests (`web/js/board/questbook.js`): opens by itself once the ending scroll is read, from
  the sidebar between quests and from the title menu. Each quest's status from `rules/campaign.quest_book_status`
  (done, next, lost and replayable, locked, not transcribed); the next quest follows the highest one won: a lost
  one has to be won first (changed 19 Dec 2026). Start is the board's `start_quest` action (refused unless between quests and offered; Claude's load_quest
  is not held to it). The party's gold and kit, and the armory, are on the same screen. `data/sets.json` gives the
  book's size (14).
- #70 Settings screen (`web/js/board/settings.js`, a panel of the title screen; also from the in-game 3D panel's
  All settings): view, voice on or off and (when the server has Kokoro) server or browser voice, sound effects,
  and every 3D option. Each setting is still stored and applied by the module that owns it (`view3d.js`,
  `voice.js`, `sfx.js`), under the same localStorage keys; the one new key is `hq.voiceSource`.

## M9. Expansions (after the 2021 base game is complete)

Dave's plan (24 Nov 2026): play and finish the 2021 base game first, then add expansions one at a time.
First up, The Rogue Heir of Elethorn (2022): the Rogue hero (token, color, character card, turn order, choosing
which four heroes play) and its quests, with rules taken from Dave's own cards and booklet. Cards from 2022
and later that are already in data/cards.json (Bandolier, Caltrops, Smoke Bomb, Reagent Kit, Channel Dread,
Creeping Grasp, Dreadlights, Summon Specters) belong to those expansions.

## M8. Polish (pick and choose)

Spell animations for Ball of Flame and Fire of Wrath, LAN play with a
token, fullscreen "table mode", optional paid-API "Zargon's Turn" button (DESIGN.md section 10).
