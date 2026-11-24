# CLAUDE.md: working in hq_gamemaster

You are building a local HeroQuest table: a Python server (board + game store + MCP tools) that lets
Claude act as the game master. Read these first, in order:

1. `docs/REQUIREMENTS.md`
2. `docs/DESIGN.md`
3. `docs/MILESTONES.md` (M1 is done; start at the first milestone not marked DONE)
4. `docs/reference/heroquest-gm-reference.md` (the artifact-era schema and GM procedures; the data model
   still follows it)

## Run

```
py -3.12 -m venv .venv          # Windows (any 3.11+, e.g. py -3.11); python3 -m venv .venv elsewhere
.venv\Scripts\pip install -e ".[dev]"
.venv\Scripts\python -m hqgm --open        # board at http://127.0.0.1:8765/  MCP at /mcp
.venv\Scripts\python -m pytest
.venv\Scripts\python scripts\smoke_mcp.py  # with the server running (it seeds game/state itself since M3)
```

For live MCP testing from Claude Code: `claude mcp add --transport http heroquest http://127.0.0.1:8765/mcp`.

## Conventions

- Comment code thoroughly: every module gets a docstring that says what it owns and what it does not;
  every non-obvious function says why, not only what. Dave reads the code.
- No em dashes in docs, comments or UI strings.
- Keep JSON field names from the reference doc (`game/state`, `zargon/questN`, `zargon/deck`). Saves and
  the board depend on them. Add fields; do not rename them without a migration.
- Store semantics are fixed: deep merge, arrays replace, `{"__delete__": true}` deletes, integer versions.
- All randomness goes through `hqgm/dice.py`. Never roll in the browser for anything new.
- Rules code is pure functions over plain dicts or pydantic models, no I/O, unit tested.
- Never send `notes`, deck `remaining` or (from M3) the quest map to a browser. Add a test for every new path.
- UI: plain HTML/CSS/JS, no bundler, no framework. Keep the artifact look. `SLOW` in board.js and `--slow`
  in board.css change together.
- MCP SDK is v2: `from mcp.server.mcpserver import MCPServer` (FastMCP was renamed). Check the installed
  SDK before using an API from memory.
- MCP tool results: return dicts with `ok`, and on failure an `error` code plus a message that tells
  Claude how to fix the call. Tools must be plain functions over the store so a future in-process
  API agent can call them too.
- Card names in state are display names exactly as in `data/cards.json`; the board maps them to
  `web/cards/<deck>/<slug>-<year>.svg` itself.
- Rules questions: Dave's rulebook and quest book win over general HeroQuest knowledge. If something is
  missing (card text, a stat), leave a TODO and ask Dave rather than inventing it.

## Definition of done for a milestone

Tests green, smoke test passes, the board still plays a full hero turn and a Zargon turn, docs updated
(MILESTONES.md status line, DESIGN.md if the design changed, ZARGON_PROJECT_INSTRUCTIONS.md if tools changed).
