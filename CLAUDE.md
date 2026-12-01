# CLAUDE.md: working in hq_gamemaster

You are building a local HeroQuest table: a Python server (board + game store + MCP tools) that lets
Claude act as the game master. Read these first, in order:

1. `docs/REQUIREMENTS.md`
2. `docs/DESIGN.md`
3. `docs/MILESTONES.md` (M1 is done; start at the first milestone not marked DONE)
4. `docs/reference/heroquest-gm-reference.md` (the artifact-era schema and GM procedures; the data model
   still follows it)
5. `docs/reference/questbook.md` when working on a quest: the text of all 14 quests (parchment, notes,
   special monsters, wandering monster) transcribed from the Quest Book, with the PDF page of each map. Use it
   instead of re-reading the PDF; the maps are transcribed into `data/quests/questN.json` one quest at a time.

## Run

```
py -3.12 -m venv .venv          # Windows (any 3.11+, e.g. py -3.11); python3 -m venv .venv elsewhere
.venv\Scripts\pip install -e ".[dev]"
.venv\Scripts\python -m hqgm --open        # board at http://127.0.0.1:8765/  MCP at /mcp
.venv\Scripts\python -m pytest
.venv\Scripts\ruff check hqgm tests scripts  # lint (config in pyproject.toml)
.venv\Scripts\mypy                           # type check the rules, actions, roster (pyproject.toml)
.venv\Scripts\python scripts\smoke_mcp.py  # with the server running (it seeds game/state itself since M3)
```

For live MCP testing from Claude Code: `claude mcp add --transport http heroquest http://127.0.0.1:8765/mcp`.

## Git and GitHub

The repo is on GitHub (private): https://github.com/davelpz/hq_gamemaster, default branch `main`.

- Every change goes on a feature branch off an up-to-date `main` (`git checkout main; git pull; git checkout
  -b <topic>`, e.g. `refactor/figures-module`, `fix/spear-trap-reroll`). Never commit to `main` directly.
- Commit only when Dave says so. Then push the branch and open a pull request with `gh pr create`; say what
  changed and how it was checked, and close the issue it fixes (`Closes #4`).
- Dave merges pull requests. Do not merge one unless he asks.
- Refactoring work is tracked as GitHub issues labelled `refactor`.

## Conventions

- Comment code thoroughly: every module gets a docstring that says what it owns and what it does not;
  every non-obvious function says why, not only what. Dave reads the code.
- No em dashes in docs, comments or UI strings.
- Keep JSON field names from the reference doc (`game/state`, `zargon/questN`, `zargon/deck`). Saves and
  the board depend on them. Add fields; do not rename them without a migration.
- A new field in game/state or the campaign goes into `hqgm/rules/schema.py` (the TypedDicts mypy checks the
  rules against). If old saves need it, add a step to `hqgm/migrations.py`, bump `STATE_SCHEMA` /
  `CAMPAIGN_SCHEMA` in `hqgm/rules/__init__.py`, and test the step (`tests/test_migrations.py`).
- Store semantics are fixed: deep merge, arrays replace, `{"__delete__": true}` deletes, integer versions.
- All randomness goes through `hqgm/dice.py`. Never roll in the browser for anything new.
- Rules code is pure functions over plain dicts or pydantic models, no I/O, unit tested.
- Rules layering: `hqgm/rules/figures.py` (who stands where, what blocks a square, one-square step checks,
  line of sight, `label()`) sits at the bottom with `geometry` and `reveal`, below every other rules module.
  Import at the top of the module; a function-level import means a cycle, so fix the layering instead.
  Never import another module's `_private` name: make it public if it is shared.
- A new action is one handler and one line in `REGISTRY` (`hqgm/actions.py`).
- Content is data. Heroes (`data/heroes.json`) and monster types (`data/monsters.json`) are read through
  `hqgm/roster.py`; rules code never names a hero or monster id (ask `roster.has_ability`, `spell_schools`,
  `has_tag`). Card properties live in `data/cards.json` (`cards.flag`); a card's behaviour is one handler
  registered by name (`@item` in `rules/items.py`, `@hero_spell` / `@dread_spell` in `rules/spells.py`).
  Compare card names with `cards.norm` (curly or straight apostrophes).
- Tests are named by topic (`test_spells.py`, `test_search.py`), not by milestone. Shared helpers for the
  rules tests are in `tests/rigs.py`; the `rig` fixture (scripted dice) is in `tests/conftest.py`.
- Never send `notes`, deck `remaining` or (from M3) the quest map to a browser. Add a test for every new path.
- The board computes no rules. What it highlights and enables comes from `S.options` (`hqgm/rules/options.py`,
  built from game/state alone and added on the way to the browser). A new action or card that the board
  offers gets its option there, with a test in `tests/test_options.py`.
- UI: plain HTML/CSS/JS, no bundler, no framework. The board is ES modules in `web/js/board/` (`main.js` is
  the entry; `core.js` holds the shared state). State more than one module changes lives on `ui` in core.js
  (a module cannot assign another module's exported `let`). Keep the artifact look. `SLOW` in
  `web/js/board/core.js` and `--slow` in board.css change together.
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

Tests green, `ruff check` and `mypy` clean, smoke test passes, the board still plays a full hero turn and a
Zargon turn, docs updated
(MILESTONES.md status line, DESIGN.md if the design changed, ZARGON_PROJECT_INSTRUCTIONS.md if tools changed).
