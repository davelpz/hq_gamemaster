# HeroQuest Game Master (hq_gamemaster)

A local HeroQuest table for Dave's group. One Python process serves the board to a browser tab, keeps
the game state, and exposes MCP tools so Claude can be Zargon from the Claude desktop app.

- Board: http://127.0.0.1:8765/ (`#zargon` only shades rock now: since M3 hidden rooms and monsters
  never reach the browser, so ask Claude when you need to know what is where)
- MCP endpoint: http://127.0.0.1:8765/mcp
- Status: milestones M1 to M4 done (compat tools, Claude Desktop hookup, round backups, reveals on the
  server, every hero action checked and rolled by the server, Zargon's turn in two checked tool calls, and
  searches, spells and items applied as their cards say).
  See `docs/MILESTONES.md`.

## Quick start (Windows, PowerShell)

```powershell
cd C:\Users\davel\Dev\hq_gamemaster
py -3.12 -m venv .venv            # any Python 3.11+ works: py -3.11 if 3.12 is not installed
.\.venv\Scripts\pip install -e ".[dev]"
.\scripts\run.ps1                 # or double-click scripts\run.cmd (a .ps1 opens in Notepad)
```

Open the board once so it creates `game/state`, then check the MCP side:

```powershell
.\.venv\Scripts\python scripts\smoke_mcp.py
```

A red "Zargon stirs (smoke test)." line should appear in the board's log.

## Connect Claude

**Claude Desktop:** in Claude Desktop open Settings > Developer > Edit Config. That opens the right
`claude_desktop_config.json` (the Microsoft Store build keeps it under
`%LOCALAPPDATA%\Packages\Claude_...\LocalCache\Roaming\Claude\`, not `%APPDATA%\Claude\`). Add a
top-level `mcpServers` entry (next to `preferences`, not inside it) copied from
`config/claude_desktop_config.relay.example.json`. It runs `python -m hqgm.relay` from the venv (fix the
path if the repo lives elsewhere). Start the game server first, then fully quit (tray > Quit) and
reopen Claude Desktop. If Desktop starts while the game server is down, the relay reports no tools until
Desktop is restarted. The tools show under the **+** menu in a chat, not in Settings.
Then update the Project instructions with `docs/ZARGON_PROJECT_INSTRUCTIONS.md`.

`config/claude_desktop_config.example.json` (`npx mcp-remote`) is the alternative for Macs or other PCs
with a working Node. On Dave's Windows PC it does not work: Nodist's `npx.exe` shim exits at once,
with no output, when the Microsoft Store build of Desktop launches it.

**Claude Code:** `claude mcp add --transport http heroquest http://127.0.0.1:8765/mcp`

## Playing

Players click on the board for hero turns. When it's Zargon's turn, type `ZT` in the Claude chat.
For searches and questions, type `resolve`. Claude rolls with `roll_dice` and draws treasure with
`draw_treasure`, so all randomness comes from the server.

The game saves after every change to `saves/session.json` and resumes on restart.
Delete that file (with the server stopped) for a fresh start, or use "Restart quest" on the board.

At the start of every round (and when a quest starts) a backup goes to `saves/history/`; the newest 50
are kept. To go back, stop the server and run:

```powershell
.\.venv\Scripts\python -m hqgm --list-backups
.\scripts\run.ps1 --restore session-20261123-201500-123456-r4.json    # starts the server afterwards
```

The save you replaced is kept in `saves/history/` as `...-prerestore.json`, so a restore can be undone.

Between quests: tell Claude the quest is over. It calls `end_quest`, the board opens the armory (gold and
treasure carry over), and `load_quest(N)` starts the next one. New quests are transcribed into
`data/quests/questN.json`; check one with `python scripts/quest_check.py N` and draw it with
`python scripts/quest_overlay.py N` to compare with the printed map.

## Layout

| Path | What |
|---|---|
| `hqgm/` | server, store, MCP tools, dice, deck, round backups, stdio relay, `board.py` + `rules/` |
| `web/` | the board (ported from the claude.ai artifact) and 83 card SVGs |
| `data/` | `cards.json`, `quests/quest1.json` (private map + notes) |
| `docs/` | requirements, design, milestones, Zargon instructions, artifact-era reference |
| `tests/` | pytest suite (MCP over real HTTP, stdio relay, Playwright UI smoke in Edge/Chrome) |
| `CLAUDE.md` | instructions for Claude Code |
