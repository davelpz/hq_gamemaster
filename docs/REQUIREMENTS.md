# HeroQuest Game Master: Requirements

Version 0.1, 23 Nov 2026. Owner: Dave.

## 1. Purpose

Run HeroQuest (2021 Avalon Hill edition) at Dave's table with Claude as the game master (Zargon).
The players sit in one room around one monitor. A local program on Dave's Windows PC shows the board
in a browser tab and owns the game state. Claude talks to that program through MCP tools and runs
everything the board can't: monster turns, searches, spells, treasure, quest notes and rule calls.

This replaces the claude.ai artifact board (HeroQuest Table) while keeping its look and its
proven game flow. Quest 1 (The Trial) was played to the end twice on the artifact, so the flow works.

## 2. Users

- **Players (2 to 4 people):** click on the shared board to move heroes, open doors, attack, defend
  and ask Zargon for searches.
- **Dave (host):** starts the program, talks to Claude in the Claude desktop app, types `ZT` when it is
  Zargon's turn, fixes mistakes.
- **Claude (Zargon):** reads and changes the game only through the MCP tools.

## 3. Constraints

- C1. No paid Claude API access. Claude is reached through Dave's claude.ai plan in the Claude desktop
  app (or Claude Code), so Claude acts only when someone sends it a chat message (`ZT`, `resolve`, ...).
- C2. Runs on Dave's Windows PC. Python 3.11+. Must also run on macOS and Linux (Dave has a Mac too).
- C3. Local only: binds to 127.0.0.1 by default. No accounts, no cloud services.
- C4. Must be buildable step by step by Claude Code from these docs (see MILESTONES.md).
- C5. Dave's own rulebook, quest book and card photos win over general HeroQuest knowledge.

## 4. Functional requirements

### 4.1 Board and UI (browser)
- FR-1 Show the fixed 26 x 19 board, rooms, walls, doors, furniture, revealed monsters and hero tokens,
  using the existing artifact look (ported in `web/`).
- FR-2 Hero turn flow on the board: roll 2 red dice to move, pick a square, take back a move, open
  doors, melee attack, defend, request searches (treasure, secret doors, traps), ask Zargon, end turn.
- FR-3 Live updates: every open tab shows changes from Claude or other tabs within 1 second.
- FR-4 Dice tray, combat animations (`fx`), card reveals (`reveal`), quest-note scrolls (`note`),
  hero popups with weapon, armor, items and spell cards, game log.
- FR-5 Card art from `web/cards/<deck>/<slug>-<year>.svg` (83 SVGs Dave made).
- FR-6 "Restart quest" with a double-click guard.
- FR-7 Show clearly whose turn it is, including "Zargon's turn: type ZT in Claude".

### 4.2 Game server
- FR-10 Hold the authoritative game state and the private quest data in one process.
- FR-11 Save after every change and resume after a restart or crash (one save per campaign in saves/campaigns/).
- FR-12 Roll every die on the server with a cryptographic RNG. Neither the browser nor Claude picks results.
- FR-13 Keep secrets: unrevealed rooms, monsters, quest notes and the treasure deck contents never reach
  the browser. (Since M3 the quest map stays on the server; only `rock`, stairs, name and goal are public.)
- FR-14 (heroes: done in M4; monsters: done in M5) Enforce HeroQuest movement and combat rules for heroes and monsters (walls, closed doors,
  furniture, blocked squares, rock, figures, orthogonal moves, melee adjacency, line of sight).
- FR-15 Reveal rooms and corridors automatically as heroes see them, from the private quest map.
- FR-16 Load quests from the campaign's quest book, `data/quests/<book>/questN.json` (the base game: `base`).
- FR-17 (done in M7) Carry gold, items and potions from one quest to the next (campaign state).

### 4.3 MCP interface for Claude
- FR-20 Serve MCP over Streamable HTTP at `http://127.0.0.1:8765/mcp`.
- FR-21 Usable from Claude Desktop (through a stdio relay) and from Claude Code (http transport).
- FR-22 M1: generic document tools that match the artifact database, so Claude's existing procedures
  (heroquest-gm-reference.md) work on day one.
- FR-23 Later: rule-checked verbs so one `ZT` becomes one or two tool calls with no rule mistakes
  (see DESIGN.md section 6.2).
- FR-24 A compact situation summary for Claude (positions, Body, reachable targets) to save tokens.
- FR-25 Every tool result says what changed, and errors explain how to fix the call.
- FR-26 GM overrides: Claude can adjust Body, Mind, gold, items, positions and flags when a ruling needs it.

### 4.4 Cards and spells
- FR-30 Card text for treasure, spells, Dread spells, armory and artifacts from `data/cards.json`.
- FR-31 Treasure deck: 24 cards; gold, jewels, gems and potions leave the deck, hazards and wandering
  monsters return.
- FR-32 (done in M6) Hero spells and Dread spells: once per quest each, with line-of-sight checks; effects applied by
  the server where they are mechanical (Courage, Tempest, Rock Skin, Heal Body, Ball of Flame, ...).
- FR-33 (done in M6) Potions and items usable from the board (drink, give on the giver's turn).

## 5. Non-functional requirements

- NFR-1 One command to start: `python -m hqgm --open`.
- NFR-2 A state change reaches every tab in under 1 s on localhost.
- NFR-3 No build step for the UI: plain HTML, CSS and JavaScript served as static files.
- NFR-4 Code thoroughly commented (Dave's convention). Docs and comments avoid em dashes.
- NFR-5 Automated tests for the store, rules and access control; a smoke test for MCP.
- NFR-6 The server keeps running if a browser or Claude disconnects; clients reconnect by themselves.

## 6. Out of scope for now

- Paid Claude API "Zargon's Turn" button (planned later, see DESIGN.md section 10).
- Remote players on other networks (LAN play is a later milestone).
- A native window (pygame or similar). The browser page is the UI.
- Quest editor UI. Quests are transcribed to JSON with Claude's help.

## 7. Open questions

- Q1 (Answered 23 Nov 2026) Claude Desktop uses the Python relay (`python -m hqgm.relay`). Dave has npx
  (Nodist), but its shim exits immediately when the Microsoft Store build of Desktop launches it.
- Q2 (Answered 24 Nov 2026) Scope is the 2021 base game until it is complete. The Rogue (The Rogue Heir of
  Elethorn, 2022) and other expansions come after that (MILESTONES M9), with rules from Dave's own cards.
- Q3 (Partly answered 24 Nov 2026) Gold carries over from the Quest 1 games played. Which quest next: Quest 2
  once the Quest Book is available to transcribe.
