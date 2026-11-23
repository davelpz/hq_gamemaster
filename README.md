# HeroQuest Game Master (hq_gamemaster)

A local HeroQuest table for Dave's group. One Python process serves the board to a browser tab, keeps
the game state, and exposes MCP tools so Claude can be Zargon from the Claude desktop app.

- Board: http://127.0.0.1:8765/ (owner peek view: `#zargon`)
- MCP endpoint: http://127.0.0.1:8765/mcp
- Status: milestone M1 done (playable with compat tools). See `docs/MILESTONES.md`.

## Quick start (Windows, PowerShell)

```powershell
cd C:\Users\davel\Dev\hq_gamemaster
py -3.12 -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"
.\scripts\run.ps1                 # or: .\.venv\Scripts\python -m hqgm --open
```

Open the board once so it creates `game/state`, then check the MCP side:

```powershell
.\.venv\Scripts\python scripts\smoke_mcp.py
```

A red "Zargon stirs (smoke test)." line should appear in the board's log.

## Connect Claude

**Claude Desktop:** merge `config/claude_desktop_config.example.json` into
`%APPDATA%\Claude\claude_desktop_config.json`, restart Claude Desktop, and start the game server before
opening a chat. The example uses `npx mcp-remote` (needs Node.js). Then update the Project instructions
with `docs/ZARGON_PROJECT_INSTRUCTIONS.md`.

**Claude Code:** `claude mcp add --transport http heroquest http://127.0.0.1:8765/mcp`

## Playing

Players click on the board for hero turns. When it's Zargon's turn, type `ZT` in the Claude chat.
For searches and questions, type `resolve`. Claude rolls with `roll_dice` and draws treasure with
`draw_treasure`, so all randomness comes from the server.

The game saves after every change to `saves/session.json` and resumes on restart.
Delete that file (with the server stopped) for a fresh start, or use "Restart quest" on the board.

## Layout

| Path | What |
|---|---|
| `hqgm/` | server, store, MCP tools, dice, deck |
| `web/` | the board (ported from the claude.ai artifact) and 83 card SVGs |
| `data/` | `cards.json`, `quests/quest1.json` (private map + notes) |
| `docs/` | requirements, design, milestones, Zargon instructions, artifact-era reference |
| `tests/` | pytest suite |
| `CLAUDE.md` | instructions for Claude Code |
